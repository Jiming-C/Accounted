import type {
  Case,
  CaseStatus,
  CasesFile,
  MapTable,
  Need,
  ReportRecord,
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
export function locate(
  street: string | null,
  town: string | null,
  table: StreetEntry[],
): StreetEntry | null {
  if (!street) return null;
  if (town) return table.find((e) => e.street === street && e.town === town) ?? null;
  const hits = table.filter((e) => e.street === street);
  return hits.length === 1 ? hits[0] : null;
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
