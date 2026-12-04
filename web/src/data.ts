import type {
  Case,
  CaseStatus,
  CasesFile,
  MapTable,
  Need,
  ReportRecord,
  ReviewItem,
  ReviewQueueFile,
  StreetEntry,
} from "./types";

export interface Dataset {
  name: string;
  generatedAt: string;
  cases: Case[];
  reviewQueue: ReviewQueueFile;
  records: ReportRecord[];
  mapTable: MapTable;
}

export interface SourceReport {
  mentionId: string;
  record: ReportRecord;
}

export function parseRecords(jsonl: string): ReportRecord[] {
  return jsonl
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => JSON.parse(line) as ReportRecord);
}

export function buildDataset(
  casesFile: CasesFile,
  reviewQueue: ReviewQueueFile,
  recordsJsonl: string,
  mapTable: MapTable,
): Dataset {
  return {
    name: casesFile.dataset,
    generatedAt: casesFile.generated_at,
    cases: casesFile.cases,
    reviewQueue,
    records: parseRecords(recordsJsonl),
    mapTable,
  };
}

// Same rule as still_missing.predicted in contracts/scoreboard.schema.json:
// missing plus needs_rescue. Pending cases are returned apart, not counted.
export function countStillMissing(cases: Case[]): { total: number; pending: number } {
  let total = 0;
  let pending = 0;
  for (const c of cases) {
    if (c.status === "missing" || c.status === "needs_rescue") total += 1;
    else if (c.status === "pending_confirmation") pending += 1;
  }
  return { total, pending };
}

export function mentionIndex(records: ReportRecord[]): Map<string, ReportRecord> {
  const index = new Map<string, ReportRecord>();
  for (const record of records) {
    for (const mention of record.mentions) index.set(mention.mention_id, record);
  }
  return index;
}

export function sourcesFor(
  mentionIds: string[],
  index: Map<string, ReportRecord>,
): SourceReport[] {
  const out: SourceReport[] = [];
  for (const mentionId of mentionIds) {
    const record = index.get(mentionId);
    if (record) out.push({ mentionId, record });
  }
  return out;
}

// The map table is keyed by town and street. When a case has no town, fall
// back to the street alone, but only if exactly one town has that street.
// Reports misspell streets ("Tyler Viw"), so within a known town a street one
// or two letters off still counts. The table lists spellings of one street
// ("terry lake", "terry lk") at the same spot, so several hits at one spot count.
export function locate(
  street: string | null,
  town: string | null,
  table: StreetEntry[],
): StreetEntry | null {
  if (!street) return null;
  if (town) {
    const exact = table.find((e) => e.street === street && e.town === town);
    if (exact) return exact;
    return oneSpot(table.filter((e) => e.town === town && editDistance(e.street, street) <= 2));
  }
  return oneSpot(table.filter((e) => e.street === street));
}

function oneSpot(hits: StreetEntry[]): StreetEntry | null {
  if (hits.length === 0) return null;
  return hits.every((e) => e.lat === hits[0].lat && e.lon === hits[0].lon) ? hits[0] : null;
}

function editDistance(a: string, b: string): number {
  if (Math.abs(a.length - b.length) > 2) return 3;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = row;
  }
  return prev[b.length];
}

// Cases on one street share its point. Spread them a little (up to about
// 120 m, fixed per case) so they don't stack into one light.
export function spread(id: string, lat: number, lon: number): [number, number] {
  let h = 2166136261;
  for (const ch of id) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  const angle = ((h >>> 0) % 360) * (Math.PI / 180);
  const r = 0.0011 * Math.sqrt(((h >>> 9) % 1000) / 1000);
  return [lat + r * Math.sin(angle), lon + r * Math.cos(angle)];
}

// A hard block is a pair the matcher refused to merge, such as a child and a
// grandparent with one name: quick to confirm and the most costly to get wrong.
export function reviewOrder(items: ReviewItem[]): ReviewItem[] {
  return [...items].sort((a, b) => Number(b.hard_block) - Number(a.hard_block));
}

// A report that gives only a name can be matched on the name alone, which
// caps the case's confidence (the matcher keeps its weakest pair).
export function nameOnlySources(c: Case): string[] {
  const f = c.fields;
  const named = new Set([...f.name.sources, ...f.aliases.sources]);
  const other = new Set(
    [f.age, f.person_phone, f.address, f.last_seen, f.needs].flatMap((x) => x.sources),
  );
  return c.mention_ids.filter((m) => named.has(m) && !other.has(m));
}

export function displayName(c: Case): string {
  return c.fields.name.value ?? c.fields.aliases.value?.[0] ?? "Unknown name";
}

export interface CaseFilter {
  text: string;
  status: CaseStatus | "all";
  need: Need | "all";
}

export const NO_FILTER: CaseFilter = { text: "", status: "all", need: "all" };

// Reports drop accents and mix case, so "ramirez" has to find "Ramírez".
export function fold(s: string): string {
  return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

export function filterCases(cases: Case[], filter: CaseFilter): Case[] {
  const words = fold(filter.text).split(/\s+/).filter(Boolean);
  return cases.filter((c) => {
    if (filter.status !== "all" && c.status !== filter.status) return false;
    if (filter.need !== "all" && !c.fields.needs.value.includes(filter.need)) return false;
    if (words.length === 0) return true;
    const f = c.fields;
    const a = f.address.value;
    const text = fold(
      [c.case_id, f.name.value, ...(f.aliases.value ?? []), a?.text, a?.street, a?.town, f.person_phone.value]
        .filter(Boolean)
        .join(" "),
    );
    return words.every((w) => text.includes(w));
  });
}
