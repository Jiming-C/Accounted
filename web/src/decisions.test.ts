import { describe, expect, it } from "vitest";
import { applyDecisions, describeDecision, undoDecision, type Decision } from "./decisions";
import { buildTimeline } from "./replay";
import type { Case, CaseStatus, ReportRecord, ReviewItem } from "./types";

const empty = { value: null, sources: [] };

function makeCase(id: string, mention: string, status: CaseStatus, name: string, age: number | null): Case {
  return {
    case_id: id,
    status,
    mention_ids: [mention],
    fields: {
      name: { value: name, sources: [mention] },
      aliases: empty,
      age: age === null ? empty : { value: age, sources: [mention] },
      person_phone: empty,
      address: empty,
      last_seen: empty,
      needs: { value: [], sources: [] },
    },
    conflicts: [],
    confidence: 0.8,
    history: [{ at: "2026-09-14T10:00:00-05:00", action: "create", by: "system" }],
  };
}

function record(n: number, claim: string, hour: number): ReportRecord {
  return {
    report_id: `r-${n}`,
    channel: "hotline",
    received_at: `2026-09-14T${String(hour).padStart(2, "0")}:00:00-05:00`,
    raw_text: "",
    reporter: { name: null, relationship: "unknown", knows_person: true, phone: null },
    mentions: [{ mention_id: `m${n}`, name: null, claim }],
  };
}

function pair(id: string, a: string, b: string, hard = false): ReviewItem {
  return {
    review_id: id,
    kind: "possible_match",
    case_ids: [a, b],
    mention_ids: [],
    score: 0.6,
    reasons: ["same name"],
    hard_block: hard,
    suggested: hard ? "keep_apart" : "merge",
    status: "open",
    decision: null,
  };
}

const at = "2026-09-15T09:00:00-05:00";
const decide = (review_id: string, action: Decision["action"]): Decision => ({ review_id, action, at });
const timeline = buildTimeline([record(1, "missing", 10), record(2, "needs_rescue", 11), record(3, "found_safe", 12)]);

describe("applyDecisions", () => {
  it("merge unions mentions and sources, records a conflict and resolves the item", () => {
    const a = makeCase("c-1", "m1", "missing", "Ana Ortiz", 9);
    const b = makeCase("c-2", "m2", "needs_rescue", "Ana Ortiz", 10);
    const out = applyDecisions([a, b], [pair("rv-1", "c-1", "c-2")], [decide("rv-1", "merge")], timeline);

    expect(out.cases).toHaveLength(1);
    const merged = out.cases[0];
    expect(merged.case_id).toBe("c-1");
    expect(merged.mention_ids).toEqual(["m1", "m2"]);
    expect(merged.fields.name.sources).toEqual(["m1", "m2"]);
    expect(merged.fields.age.value).toBe(9);
    expect(merged.conflicts).toEqual([
      { field: "age", values: [{ value: 9, sources: ["m1"] }, { value: 10, sources: ["m2"] }] },
    ]);
    expect(merged.status).toBe("needs_rescue");
    expect(merged.history.slice(-1)[0]).toMatchObject({ action: "merge", by: "reviewer" });
    expect(out.queue[0]).toMatchObject({ status: "resolved", decision: { action: "merge", at } });
  });

  it("a merge takes the latest claim, so an older rescue call can't outrank a newer safe post", () => {
    const a = makeCase("c-1", "m2", "needs_rescue", "Ana", null);
    const b = makeCase("c-2", "m3", "pending_confirmation", "Ana", null);
    const out = applyDecisions([a, b], [pair("rv-1", "c-1", "c-2")], [decide("rv-1", "merge")], timeline);
    expect(out.cases[0].status).toBe("pending_confirmation");
  });

  it("keep apart leaves fields and status alone and logs it on both cases", () => {
    const a = makeCase("c-1", "m1", "missing", "Maria", 71);
    const b = makeCase("c-2", "m2", "missing", "Maria", 34);
    const out = applyDecisions([a, b], [pair("rv-1", "c-1", "c-2", true)], [decide("rv-1", "keep_apart")], timeline);
    expect(out.cases.map((c) => c.fields)).toEqual([a.fields, b.fields]);
    expect(out.cases.map((c) => c.status)).toEqual(["missing", "missing"]);
    expect(out.cases[0].history.slice(-1)[0].detail).toBe("kept apart from c-2 via rv-1");
    expect(out.cases[1].history.slice(-1)[0].by).toBe("reviewer");
  });

  it("refuses to merge a hard-blocked pair", () => {
    const a = makeCase("c-1", "m1", "missing", "Maria", 71);
    const b = makeCase("c-2", "m2", "missing", "Maria", 34);
    const out = applyDecisions([a, b], [pair("rv-1", "c-1", "c-2", true)], [decide("rv-1", "merge")], timeline);
    expect(out.cases).toHaveLength(2);
    expect(out.queue[0].status).toBe("open");
  });

  it("repoints later items at the merged case and closes ones that became the same case", () => {
    const cs = [
      makeCase("c-1", "m1", "missing", "Ana", null),
      makeCase("c-2", "m2", "missing", "Ana", null),
      makeCase("c-3", "m3", "missing", "Ana", null),
    ];
    const queue = [pair("rv-1", "c-1", "c-2"), pair("rv-2", "c-2", "c-3"), pair("rv-3", "c-1", "c-2")];
    const out = applyDecisions(cs, queue, [decide("rv-1", "merge")], timeline);
    expect(out.queue[1].case_ids).toEqual(["c-1", "c-3"]);
    expect(out.queue[2]).toMatchObject({ status: "resolved", decision: { action: "already_merged" } });
  });

  it("a pair kept apart can't be joined through a third case", () => {
    const cs = [
      makeCase("c-1", "m1", "missing", "Ana", null),
      makeCase("c-2", "m2", "missing", "Ana", null),
      makeCase("c-3", "m3", "missing", "Ana", null),
    ];
    const queue = [pair("rv-1", "c-1", "c-3"), pair("rv-2", "c-1", "c-2"), pair("rv-3", "c-2", "c-3")];
    const out = applyDecisions(
      cs,
      queue,
      [decide("rv-1", "keep_apart"), decide("rv-2", "merge"), decide("rv-3", "merge")],
      timeline,
    );
    expect(out.cases.map((c) => c.case_id)).toEqual(["c-1", "c-3"]);
    expect(out.queue[2]).toMatchObject({ status: "open", hard_block: true, suggested: "keep_apart" });
  });

  it("confirm safe closes the case with a reviewer entry", () => {
    const c = makeCase("c-1", "m3", "pending_confirmation", "Kayla", 16);
    const item: ReviewItem = { ...pair("rv-1", "c-1", "c-1"), kind: "confirm_safe", case_ids: ["c-1"], suggested: "confirm_safe" };
    const out = applyDecisions([c], [item], [decide("rv-1", "confirm_safe")], timeline);
    expect(out.cases[0].status).toBe("confirmed_safe");
    expect(out.cases[0].history.slice(-1)[0]).toMatchObject({ action: "status", by: "reviewer" });
  });

  it("does not mutate its inputs", () => {
    const cs = [makeCase("c-1", "m1", "missing", "Ana", 9), makeCase("c-2", "m2", "missing", "Ana", 10)];
    const queue = [pair("rv-1", "c-1", "c-2")];
    const before = JSON.stringify({ cs, queue });
    applyDecisions(cs, queue, [decide("rv-1", "merge")], timeline);
    expect(JSON.stringify({ cs, queue })).toBe(before);
  });
});

describe("undo", () => {
  const cs = [
    makeCase("c-1", "m1", "missing", "Ana", 9),
    makeCase("c-2", "m2", "missing", "Ana", 9),
    makeCase("c-3", "m3", "pending_confirmation", "Ana", 40),
  ];
  const confirm: ReviewItem = { ...pair("rv-3", "c-3", "c-3"), kind: "confirm_safe", case_ids: ["c-3"], suggested: "confirm_safe" };
  const queue = [pair("rv-1", "c-1", "c-2"), pair("rv-2", "c-2", "c-3"), confirm];
  const all = [decide("rv-1", "merge"), decide("rv-2", "keep_apart"), decide("rv-3", "confirm_safe")];

  it("undoing every decision, in any order, restores the cases and queue exactly", () => {
    const start = applyDecisions(cs, queue, [], timeline);
    let ds = all;
    for (const id of ["rv-2", "rv-1", "rv-3"]) ds = undoDecision(ds, id);
    expect(ds).toEqual([]);
    expect(applyDecisions(cs, queue, ds, timeline)).toEqual(start);
  });

  it("undoing a merge brings the case back and re-applies later decisions to it", () => {
    const out = applyDecisions(cs, queue, undoDecision(all, "rv-1"), timeline);
    expect(out.cases.map((c) => c.case_id).sort()).toEqual(["c-1", "c-2", "c-3"]);
    expect(out.cases.find((c) => c.case_id === "c-1")!.mention_ids).toEqual(["m1"]);
    expect(out.queue.find((i) => i.review_id === "rv-1")).toMatchObject({ status: "open", decision: null });
    expect(out.cases.find((c) => c.case_id === "c-2")!.history.slice(-1)[0].detail).toContain("kept apart from c-3");
    expect(out).toEqual(applyDecisions(cs, queue, [all[1], all[2]], timeline));
  });

  it("names the cases in the confirmation text", () => {
    expect(describeDecision(queue[0], "keep_apart", cs)).toBe("Kept Ana (c-1) and Ana (c-2) apart");
    expect(describeDecision(queue[0], "merge", cs)).toBe("Merged Ana (c-1) and Ana (c-2)");
    expect(describeDecision(confirm, "confirm_safe", cs)).toBe("Confirmed Ana (c-3) safe");
  });
});
