import { displayName, fold } from "./data";
import { latestClaimStatus, type Timeline } from "./replay";
import type { Case, CaseStatus, Conflict, ReviewItem, Sourced } from "./types";

export interface Decision {
  review_id: string;
  action: "merge" | "keep_apart" | "confirm_safe";
  at: string;
}

const URGENCY: CaseStatus[] = ["needs_rescue", "missing", "pending_confirmation", "confirmed_safe"];

const union = (a: string[], b: string[]) => [...new Set([...a, ...b])];
const same = (a: unknown, b: unknown) => fold(JSON.stringify(a)) === fold(JSON.stringify(b));

function addConflict(out: Conflict[], field: string, values: Conflict["values"]) {
  let entry = out.find((k) => k.field === field);
  if (!entry) {
    entry = { field, values: [] };
    out.push(entry);
  }
  for (const v of values) {
    const hit = entry.values.find((x) => same(x.value, v.value));
    if (hit) hit.sources = union(hit.sources, v.sources);
    else entry.values.push({ value: v.value, sources: [...v.sources] });
  }
}

function pick<T>(field: string, a: Sourced<T>, b: Sourced<T>, conflicts: Conflict[]): Sourced<T> {
  if (a.value === null) return { value: b.value, sources: [...b.sources] };
  if (b.value === null) return { value: a.value, sources: [...a.sources] };
  if (same(a.value, b.value)) return { value: a.value, sources: union(a.sources, b.sources) };
  addConflict(conflicts, field, [
    { value: a.value, sources: a.sources },
    { value: b.value, sources: b.sources },
  ]);
  return { value: a.value, sources: [...a.sources] };
}

function mergedAliases(a: Case, b: Case): Sourced<string[] | null> {
  const fa = a.fields;
  const fb = b.fields;
  const names = [...(fa.aliases.value ?? []), ...(fb.aliases.value ?? [])];
  let sources = union(fa.aliases.sources, fb.aliases.sources);
  if (fa.name.value && fb.name.value && !same(fa.name.value, fb.name.value)) {
    names.push(fb.name.value);
    sources = union(sources, fb.name.sources);
  }
  const seen = new Set<string>();
  const value = names.filter((n) => {
    const key = fold(n);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return { value: value.length ? value : null, sources };
}

// Same rule as a replayed case: the latest claim decides. A reviewer's
// confirmation survives only if that claim is still "found safe".
function mergedStatus(a: Case, b: Case, mentionIds: string[], tl: Timeline): CaseStatus {
  const latest = latestClaimStatus(mentionIds, tl);
  if (latest === null) return URGENCY.find((s) => s === a.status || s === b.status)!;
  const confirmed = a.status === "confirmed_safe" || b.status === "confirmed_safe";
  return latest === "pending_confirmation" && confirmed ? "confirmed_safe" : latest;
}

function mergeCases(a: Case, b: Case, d: Decision, tl: Timeline): Case {
  const conflicts: Conflict[] = [];
  for (const k of [...a.conflicts, ...b.conflicts]) addConflict(conflicts, k.field, k.values);
  const mentionIds = union(a.mention_ids, b.mention_ids);
  const fa = a.fields;
  const fb = b.fields;
  return {
    ...a,
    status: mergedStatus(a, b, mentionIds, tl),
    mention_ids: mentionIds,
    fields: {
      name: pick("name", fa.name, fb.name, conflicts),
      aliases: mergedAliases(a, b),
      age: pick("age", fa.age, fb.age, conflicts),
      person_phone: pick("person_phone", fa.person_phone, fb.person_phone, conflicts),
      address: pick("address", fa.address, fb.address, conflicts),
      last_seen: pick("last_seen", fa.last_seen, fb.last_seen, conflicts),
      needs: {
        value: [...new Set([...fa.needs.value, ...fb.needs.value])],
        sources: union(fa.needs.sources, fb.needs.sources),
      },
    },
    conflicts,
    confidence: Math.min(a.confidence, b.confidence),
    history: [
      ...a.history,
      ...b.history,
      { at: d.at, action: "merge", by: "reviewer", detail: `merged ${b.case_id} via ${d.review_id}` },
    ],
  };
}

// Decisions are replayed from the original cases, so undoing one is just
// dropping it; the rest re-apply on their own.
export function undoDecision(decisions: Decision[], reviewId: string): Decision[] {
  return decisions.filter((d) => d.review_id !== reviewId);
}

export function describeDecision(item: ReviewItem, action: Decision["action"], cases: Case[]): string {
  const [a, b] = item.case_ids.map((id) => {
    const c = cases.find((x) => x.case_id === id);
    return c ? `${displayName(c)} (${id})` : id;
  });
  if (action === "confirm_safe") return `Confirmed ${a} safe`;
  if (action === "merge") return `Merged ${a} and ${b}`;
  return `Kept ${a} and ${b} apart`;
}

// Decisions are replayed from the original cases, so undo can remove one.
// A pair kept apart stays apart through later merges of either side.
export function applyDecisions(
  cases: Case[],
  queue: ReviewItem[],
  decisions: Decision[],
  timeline: Timeline,
): { cases: Case[]; queue: ReviewItem[] } {
  const live = new Map(cases.map((c) => [c.case_id, c]));
  const items = queue.map((item) => ({ ...item, case_ids: [...item.case_ids] }));
  const mergedInto = new Map<string, string>();
  const apart: [string, string][] = queue
    .filter((i) => i.kind === "possible_match" && i.hard_block && i.case_ids.length === 2)
    .map((i) => [i.case_ids[0], i.case_ids[1]]);

  const current = (id: string) => {
    while (mergedInto.has(id)) id = mergedInto.get(id)!;
    return id;
  };
  const isApart = (x: string, y: string) =>
    apart.some(([p, q]) => {
      const [cp, cq] = [current(p), current(q)];
      return (cp === x && cq === y) || (cp === y && cq === x);
    });

  for (const d of decisions) {
    const item = items.find((i) => i.review_id === d.review_id);
    if (!item || item.status !== "open") continue;
    const ids = item.case_ids.map(current);

    if (d.action === "confirm_safe") {
      const c = live.get(ids[0]);
      if (item.kind !== "confirm_safe" || !c) continue;
      live.set(c.case_id, {
        ...c,
        status: "confirmed_safe",
        history: [
          ...c.history,
          { at: d.at, action: "status", by: "reviewer", detail: `confirmed safe via ${d.review_id}` },
        ],
      });
    } else {
      const [a, b] = [live.get(ids[0]), live.get(ids[1])];
      if (item.kind !== "possible_match" || !a || !b || a === b) continue;
      if (d.action === "merge") {
        if (isApart(a.case_id, b.case_id)) continue;
        live.set(a.case_id, mergeCases(a, b, d, timeline));
        live.delete(b.case_id);
        mergedInto.set(b.case_id, a.case_id);
      } else {
        apart.push([a.case_id, b.case_id]);
        for (const [c, other] of [[a, b], [b, a]]) {
          live.set(c.case_id, {
            ...c,
            history: [
              ...c.history,
              {
                at: d.at,
                action: "split",
                by: "reviewer",
                detail: `kept apart from ${other.case_id} via ${d.review_id}`,
              },
            ],
          });
        }
      }
    }
    item.status = "resolved";
    item.decision = { action: d.action, at: d.at };
  }

  const lastAt = decisions[decisions.length - 1]?.at;
  const finished = items.map((item): ReviewItem => {
    if (item.status !== "open") return item;
    const ids = [...new Set(item.case_ids.map(current))];
    if (item.kind === "possible_match" && ids.length < 2 && lastAt) {
      return { ...item, status: "resolved", decision: { action: "already_merged", at: lastAt } };
    }
    if (item.kind === "possible_match" && !item.hard_block && isApart(ids[0], ids[1])) {
      return {
        ...item,
        case_ids: ids,
        hard_block: true,
        suggested: "keep_apart",
        reasons: [...item.reasons, "a merged report is already kept apart from the other case"],
      };
    }
    return { ...item, case_ids: ids };
  });

  return { cases: [...live.values()], queue: finished };
}
