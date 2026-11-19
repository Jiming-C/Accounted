import { describe, expect, it } from "vitest";
import { countStillMissing, displayName } from "./data";
import { fixtureDataset } from "./fixtures";
import { buildTimeline, casesAt, countSeparately, cutoffAt } from "./replay";

const { cases, records } = fixtureDataset;
const tl = buildTimeline(records);
const at = (step: number) => casesAt(cases, tl, cutoffAt(tl, step));
const status = (step: number, id: string) => at(step).find((c) => c.case_id === id)?.status;

describe("replay", () => {
  it("orders reports by arrival time", () => {
    expect(tl.records.map((r) => r.report_id).slice(0, 5)).toEqual([
      "r-000001",
      "r-000002",
      "r-000005",
      "r-000011",
      "r-000003",
    ]);
  });

  it("shows nothing before the first report", () => {
    expect(at(0)).toEqual([]);
    expect(countSeparately(tl, cutoffAt(tl, 0))).toBe(0);
  });

  it("ends exactly where the live data is", () => {
    expect(at(records.length)).toEqual(cases);
  });

  it("counts people once while separate counting keeps climbing", () => {
    expect(countStillMissing(at(5)).total).toBe(4);
    expect(countSeparately(tl, cutoffAt(tl, 5))).toBe(6);
    expect(countStillMissing(at(records.length))).toEqual({ total: 7, pending: 1 });
    expect(countSeparately(tl, cutoffAt(tl, records.length))).toBe(14);
  });

  it("only shows sources that have arrived, and blanks fields with none", () => {
    const bobby = at(1).find((c) => c.case_id === "c-0001")!;
    expect(bobby.mention_ids).toEqual(["r-000001#1"]);
    for (const field of Object.values(bobby.fields) as { sources: string[] }[]) {
      expect(field.sources.every((s) => s === "r-000001#1")).toBe(true);
    }
    expect(bobby.fields.name.value).toBeNull();
    expect(bobby.fields.age.value).toBeNull();
    expect(displayName(bobby)).toBe("Bobby Ramirez");
    expect(bobby.fields.aliases.value).toEqual(["Bobby Ramirez"]);
    const later = at(2).find((c) => c.case_id === "c-0001")!;
    expect(displayName(later)).toBe("Roberto Ramírez");
    expect(later.fields.age.value).toBe(72);
  });

  it("moves a case to pending on a found-safe report, and to safe only after the reviewer", () => {
    expect(status(8, "c-0007")).toBe("missing");
    expect(status(11, "c-0007")).toBe("pending_confirmation");
    expect(status(13, "c-0007")).toBe("pending_confirmation");
    expect(status(14, "c-0007")).toBe("confirmed_safe");
    expect(status(13, "c-0006")).toBe("missing");
    expect(status(14, "c-0006")).toBe("pending_confirmation");
  });

  it("takes the latest claim by arrival time", () => {
    const base = records.find((r) => r.report_id === "r-000009")!;
    const report = (id: string, at: string, claim: string | null) => ({
      ...base,
      report_id: id,
      received_at: at,
      mentions: [{ mention_id: `${id}#1`, name: "Kayla Brooks", claim }],
    });
    const rows = [
      report("r-1", "2026-11-01T10:00:00Z", "needs_rescue"),
      report("r-2", "2026-11-01T12:00:00Z", "found_safe"),
      report("r-3", "2026-11-01T14:00:00Z", "unknown"),
      report("r-4", "2026-11-01T16:00:00Z", "missing"),
    ];
    const kayla = { ...cases.find((c) => c.case_id === "c-0006")!, history: [] };
    const statusAfter = (n: number) => {
      const t = buildTimeline(rows.slice(0, n));
      const c = { ...kayla, mention_ids: rows.slice(0, n).map((r) => `${r.report_id}#1`) };
      return casesAt([c], t, cutoffAt(t, n))[0].status;
    };
    expect(statusAfter(1)).toBe("needs_rescue");
    expect(statusAfter(2)).toBe("pending_confirmation");
    expect(statusAfter(3)).toBe("pending_confirmation");
    // A stale sheet row repeating "missing" after the found-safe post wins.
    expect(statusAfter(4)).toBe("missing");
  });
});
