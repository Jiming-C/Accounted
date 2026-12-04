import { describe, expect, it } from "vitest";
import {
  NO_FILTER,
  countStillMissing,
  filterCases,
  locate,
  mentionIndex,
  nameOnlySources,
  parseRecords,
  reviewOrder,
  sourcesFor,
} from "./data";
import { fixtureDataset } from "./fixtures";
import type { Case, CaseStatus, StreetEntry } from "./types";

const streets: StreetEntry[] = [
  { town: "riverbend", street: "oak st", lat: 1, lon: 1 },
  { town: "riverbend", street: "mill st", lat: 2, lon: 2 },
  { town: "cedar hollow", street: "mill st", lat: 3, lon: 3 },
];

function withStatus(status: CaseStatus): Case {
  return { ...fixtureDataset.cases[0], status };
}

describe("countStillMissing", () => {
  it("counts missing and needs rescue, and returns pending apart", () => {
    const cases = ["missing", "needs_rescue", "pending_confirmation", "confirmed_safe"].map((s) =>
      withStatus(s as CaseStatus),
    );
    expect(countStillMissing(cases)).toEqual({ total: 2, pending: 1 });
  });

  it("matches the fixture: 9 cases, 1 confirmed safe, 1 pending", () => {
    expect(countStillMissing(fixtureDataset.cases)).toEqual({ total: 7, pending: 1 });
  });
});

describe("locate", () => {
  it("uses town and street when both are known", () => {
    expect(locate("mill st", "cedar hollow", streets)?.lat).toBe(3);
  });

  it("falls back to the street alone when it is unique", () => {
    expect(locate("oak st", null, streets)?.lat).toBe(1);
  });

  it("gives no pin when the street is in more than one town", () => {
    expect(locate("mill st", null, streets)).toBeNull();
  });

  it("gives no pin without a street", () => {
    expect(locate(null, "riverbend", streets)).toBeNull();
  });

  it("matches a misspelled street within the town", () => {
    expect(locate("mil st", "cedar hollow", streets)?.lat).toBe(3);
  });

  it("gives no pin for a misspelling in another town or far off", () => {
    expect(locate("mil st", null, streets)).toBeNull();
    expect(locate("maple ave", "cedar hollow", streets)).toBeNull();
  });
});

describe("sources", () => {
  it("finds the report behind every mention in every fixture case", () => {
    const index = mentionIndex(fixtureDataset.records);
    for (const c of fixtureDataset.cases) {
      const ids = new Set([
        ...c.mention_ids,
        ...Object.values(c.fields).flatMap((f) => f.sources),
      ]);
      expect(sourcesFor([...ids], index)).toHaveLength(ids.size);
    }
  });

  it("maps both mentions of a two-person report to the same record", () => {
    const index = mentionIndex(fixtureDataset.records);
    expect(index.get("r-000007#1")?.report_id).toBe("r-000007");
    expect(index.get("r-000007#2")?.report_id).toBe("r-000007");
  });

  it("skips blank lines in records.jsonl", () => {
    const line = JSON.stringify(fixtureDataset.records[0]);
    expect(parseRecords(`${line}\n\n${line}\n`)).toHaveLength(2);
  });
});

describe("filterCases", () => {
  const ids = (f: Partial<typeof NO_FILTER>) =>
    filterCases(fixtureDataset.cases, { ...NO_FILTER, ...f }).map((c) => c.case_id);

  it("returns everything with no filter", () => {
    expect(ids({})).toHaveLength(fixtureDataset.cases.length);
  });

  it("ignores accents and case, and searches aliases", () => {
    expect(ids({ text: "RAMIREZ" })).toEqual(["c-0001"]);
    expect(ids({ text: "bobby" })).toEqual(["c-0001"]);
    expect(ids({ text: "tomas" })).toEqual(["c-0007"]);
  });

  it("needs every word to match", () => {
    expect(ids({ text: "maria riverbend" })).toEqual(["c-0002", "c-0003"]);
    expect(ids({ text: "maria cedar" })).toEqual([]);
  });

  it("filters by status and by need", () => {
    expect(ids({ status: "needs_rescue" })).toEqual(["c-0003", "c-0004"]);
    expect(ids({ need: "oxygen" })).toEqual(["c-0003"]);
    expect(ids({ text: "maria", need: "oxygen" })).toEqual(["c-0003"]);
  });
});

describe("reviewOrder", () => {
  it("lists hard blocks first and keeps the file order otherwise", () => {
    const base = fixtureDataset.reviewQueue.items[0];
    const items = [
      { ...base, review_id: "a", hard_block: false },
      { ...base, review_id: "b", hard_block: true },
      { ...base, review_id: "c", hard_block: false },
      { ...base, review_id: "d", hard_block: true },
    ];
    expect(reviewOrder(items).map((i) => i.review_id)).toEqual(["b", "d", "a", "c"]);
    expect(items.map((i) => i.review_id)).toEqual(["a", "b", "c", "d"]);
  });
});

describe("nameOnlySources", () => {
  it("returns reports that support the name and nothing else", () => {
    const base = fixtureDataset.cases[0];
    const empty = { value: null, sources: [] as string[] };
    const c: Case = {
      ...base,
      mention_ids: ["m1", "m2", "m3"],
      fields: {
        ...base.fields,
        name: { value: "A", sources: ["m1", "m2", "m3"] },
        aliases: { value: [], sources: [] },
        age: { value: 17, sources: ["m1", "m2"] },
        person_phone: { ...empty },
        address: { ...empty },
        last_seen: { value: null, sources: ["m2"] },
        needs: { value: [], sources: [] },
      },
    };
    expect(nameOnlySources(c)).toEqual(["m3"]);
  });
});
