import { fold } from "./data";
import type { Case, CaseStatus, ReportRecord, Sourced } from "./types";

export interface Timeline {
  records: ReportRecord[];
  arrival: Map<string, number>;
  claim: Map<string, string | null>;
  name: Map<string, string | null>;
}

export function buildTimeline(records: ReportRecord[]): Timeline {
  const sorted = [...records].sort(
    (a, b) => Date.parse(a.received_at) - Date.parse(b.received_at) || a.report_id.localeCompare(b.report_id),
  );
  const arrival = new Map<string, number>();
  const claim = new Map<string, string | null>();
  const name = new Map<string, string | null>();
  for (const r of sorted) {
    const at = Date.parse(r.received_at);
    for (const m of r.mentions) {
      arrival.set(m.mention_id, at);
      claim.set(m.mention_id, m.claim);
      name.set(m.mention_id, m.name);
    }
  }
  return { records: sorted, arrival, claim, name };
}

// The moment the first `step` reports (in arrival order) are in.
export function cutoffAt(tl: Timeline, step: number): number {
  if (step <= 0) return -Infinity;
  return Date.parse(tl.records[Math.min(step, tl.records.length) - 1].received_at);
}

// What a list would show if every report were counted as its own person.
// A found-safe report doesn't add anyone.
export function countSeparately(tl: Timeline, cutoff: number): number {
  let n = 0;
  for (const [id, at] of tl.arrival) {
    if (at <= cutoff && tl.claim.get(id) !== "found_safe") n += 1;
  }
  return n;
}

// Rebuilds each case as it stood at `cutoff`. Field values stay the final
// merged ones; a field is blanked only when none of its sources has arrived.
export function casesAt(cases: Case[], tl: Timeline, cutoff: number): Case[] {
  const out: Case[] = [];
  for (const c of cases) {
    const replayed = caseAt(c, tl, cutoff);
    if (replayed) out.push(replayed);
  }
  return out;
}

function caseAt(c: Case, tl: Timeline, cutoff: number): Case | null {
  const arrived = (id: string) => (tl.arrival.get(id) ?? Infinity) <= cutoff;
  const mentionIds = c.mention_ids.filter(arrived);
  if (mentionIds.length === 0) return null;

  function keep<T>(field: Sourced<T>, empty: T): Sourced<T> {
    const sources = field.sources.filter(arrived);
    if (field.sources.length > 0 && sources.length === 0) return { value: empty, sources };
    return { value: field.value, sources };
  }

  const f = c.fields;
  return {
    ...c,
    status: statusAt(c, mentionIds, tl, cutoff),
    mention_ids: mentionIds,
    fields: {
      name: keep(f.name, null),
      aliases: aliasesAt(keep(f.aliases, null), f.aliases.sources.length, tl),
      age: keep(f.age, null),
      person_phone: keep(f.person_phone, null),
      address: keep(f.address, null),
      last_seen: keep(f.last_seen, null),
      needs: keep(f.needs, []),
    },
    conflicts: c.conflicts
      .map((k) => ({ ...k, values: k.values.filter((v) => v.sources.some(arrived)) }))
      .filter((k) => k.values.length > 1),
    history: c.history.filter((h) => Date.parse(h.at) <= cutoff),
  };
}

// Aliases share one source list, so while some of those reports are still to
// come, keep the aliases an arrived report used as the name. If none matches,
// the extractor rewrote them and there's no way to tell, so keep them all.
function aliasesAt(
  field: Sourced<string[] | null>,
  allSources: number,
  tl: Timeline,
): Sourced<string[] | null> {
  if (!field.value || field.sources.length === allSources) return field;
  const said = new Set(field.sources.map((id) => fold(tl.name.get(id) ?? "")));
  const seen = field.value.filter((a) => said.has(fold(a)));
  return seen.length ? { ...field, value: seen } : field;
}

// Only a reviewer closes a case, so confirmed_safe needs the reviewer's
// status entry to have happened by the cutoff. Otherwise the latest claim by
// arrival time decides, as case_status in eval/baselines.py does.
function statusAt(c: Case, mentionIds: string[], tl: Timeline, cutoff: number): CaseStatus {
  const confirmed = c.history.some(
    (h) => h.action === "status" && h.by === "reviewer" && Date.parse(h.at) <= cutoff,
  );
  if (c.status === "confirmed_safe" && confirmed) return "confirmed_safe";
  return latestClaimStatus(mentionIds, tl) ?? "missing";
}

// Null when none of the mentions makes a claim.
export function latestClaimStatus(mentionIds: string[], tl: Timeline): CaseStatus | null {
  let latestAt = -Infinity;
  let latest: string | null = null;
  for (const id of mentionIds) {
    const claim = tl.claim.get(id);
    if (!claim || claim === "unknown") continue;
    const at = tl.arrival.get(id)!;
    if (at > latestAt) {
      latestAt = at;
      latest = claim;
    }
  }
  if (latest === null) return null;
  if (latest === "found_safe") return "pending_confirmation";
  return latest === "needs_rescue" ? "needs_rescue" : "missing";
}
