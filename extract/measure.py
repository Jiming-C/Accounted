"""Measure extraction quality against an answer key."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Optional

from extract.schema import age_range

FIELDS = ("name", "age", "age_text", "person_phone", "address_text", "last_seen_text", "needs", "claim")
REPORTER_FIELDS = ("name", "relationship", "knows_person", "phone")
CONTAINED_FIELDS = ("name", "age_text", "address_text", "last_seen_text")


def _contains(p: str, t: str) -> bool:
    """True when both are non-empty strings and one casefold-contains the other."""
    return bool(p and t and (p.casefold() in t.casefold() or t.casefold() in p.casefold()))


def align(
    pred: list[dict],
    true: list[dict],
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """
    Align predicted mentions to true (answer-key) mentions.

    Returns:
        (pairs, unmatched_pred_indices, unmatched_true_indices)
        pairs is a list of (pred_idx, true_idx) in 0-based indices into pred/true.
    """
    n_pred = len(pred)
    n_true = len(true)

    def score_pair(pi: int, ti: int) -> int:
        p = pred[pi]
        t = true[ti]
        s = 0
        p_name = p.get("name")
        t_name = t["stated"].get("name")
        if p_name is not None and t_name is not None and p_name.casefold() == t_name.casefold():
            s += 2
        elif p_name is not None and t_name is not None and _contains(p_name, t_name):
            s += 1
        p_phone = p.get("person_phone")
        t_phone = t["stated"].get("person_phone")
        if p_phone is not None and t_phone is not None and p_phone == t_phone:
            s += 1
        p_addr = p.get("address_text")
        t_addr = t["stated"].get("address_text")
        if p_addr is not None and t_addr is not None and p_addr == t_addr:
            s += 1
        return s

    # Build score matrix
    scores = [[score_pair(pi, ti) for ti in range(n_true)] for pi in range(n_pred)]

    # Collect all candidate pairs sorted by score desc, then |i-j| asc, then i asc
    candidates = []
    for pi in range(n_pred):
        for ti in range(n_true):
            s = scores[pi][ti]
            candidates.append((s, -abs(pi - ti), -pi, pi, ti))
    # sort: score desc, then |i-j| asc (we stored -|i-j| so larger = closer), then i asc (-pi so larger = smaller i)
    candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)

    matched_pred: set[int] = set()
    matched_true: set[int] = set()
    pairs: list[tuple[int, int]] = []

    for s, neg_dist, neg_pi, pi, ti in candidates:
        if pi in matched_pred or ti in matched_true:
            continue
        # Score-0 pairs only taken if both have no partner and i == j
        if s == 0 and pi != ti:
            continue
        pairs.append((pi, ti))
        matched_pred.add(pi)
        matched_true.add(ti)

    unmatched_pred = [pi for pi in range(n_pred) if pi not in matched_pred]
    unmatched_true = [ti for ti in range(n_true) if ti not in matched_true]

    return pairs, unmatched_pred, unmatched_true


def mention_id_map(records: list[dict], answer_key: dict) -> dict[str, str | None]:
    """Extracted mention_id -> answer-key mention id "<report_id>#<n>", using align().
    Extracted mentions with no partner (spurious) map to None. Answer-key mentions with no
    partner are simply absent from the values. Reports with no answer-key mentions map all
    their mentions to None."""
    true_by_report: dict[str, list[dict]] = defaultdict(list)
    for m in answer_key.get("mentions", []):
        true_by_report[m["report_id"]].append(m)
    for rid in true_by_report:
        true_by_report[rid].sort(key=lambda x: x["n"])

    result: dict[str, str | None] = {}
    for record in records:
        pred_mentions = record.get("mentions", [])
        true_list = true_by_report.get(record["report_id"], [])
        pairs, unmatched_pred, _ = align(pred_mentions, true_list)
        for pi, ti in pairs:
            mid = pred_mentions[pi].get("mention_id")
            if mid is not None:
                result[mid] = f'{true_list[ti]["report_id"]}#{true_list[ti]["n"]}'
        for pi in unmatched_pred:
            mid = pred_mentions[pi].get("mention_id")
            if mid is not None:
                result[mid] = None
    return result


def _field_correct(field: str, pred_mention: dict, true_stated: dict) -> bool:
    """Check if a field is correct for a matched pair."""
    if field == "age":
        p_min = pred_mention.get("age_min")
        p_max = pred_mention.get("age_max")
        t_min = true_stated.get("age_min")
        t_max = true_stated.get("age_max")
        return p_min == t_min and p_max == t_max
    elif field == "needs":
        return set(pred_mention.get("needs", [])) == set(true_stated.get("needs", []))
    else:
        pv = pred_mention.get(field)
        tv = true_stated.get(field)
        return pv == tv


def _empty_field_stats() -> dict:
    base = {f: {"correct": 0, "total": 0, "nonnull_correct": 0, "nonnull_total": 0} for f in FIELDS}
    for f in CONTAINED_FIELDS:
        base[f]["contained_correct"] = 0
    return base


def _empty_reporter_stats() -> dict:
    return {f: {"correct": 0, "total": 0, "nonnull_correct": 0, "nonnull_total": 0} for f in REPORTER_FIELDS}


def _accumulate_pair(
    field_stats: dict,
    pred_mention: dict,
    true_stated: dict,
) -> None:
    for field in FIELDS:
        correct = _field_correct(field, pred_mention, true_stated)
        field_stats[field]["correct"] += int(correct)
        field_stats[field]["total"] += 1
        # nonnull: true value is non-null
        if field == "age":
            tv_nonnull = true_stated.get("age_min") is not None or true_stated.get("age_max") is not None
        elif field == "needs":
            tv_nonnull = bool(true_stated.get("needs"))
        else:
            tv_nonnull = true_stated.get(field) is not None
        if tv_nonnull:
            field_stats[field]["nonnull_correct"] += int(correct)
            field_stats[field]["nonnull_total"] += 1
        # contained metric for selected fields
        if field in CONTAINED_FIELDS and tv_nonnull:
            pv = pred_mention.get(field)
            tv = true_stated.get(field)
            field_stats[field]["contained_correct"] += int(pv == tv or _contains(pv or "", tv or ""))


def _finalize_field_stats(field_stats: dict, n_aligned: int) -> dict:
    result = {}
    for field, s in field_stats.items():
        if s["total"] > 0:
            accuracy = round(s["correct"] / s["total"], 4)
        else:
            accuracy = None
        if s["nonnull_total"] > 0:
            recall_nonnull = round(s["nonnull_correct"] / s["nonnull_total"], 4)
        else:
            recall_nonnull = None
        if field in CONTAINED_FIELDS and s["nonnull_total"] > 0:
            contained_nonnull = round(s["contained_correct"] / s["nonnull_total"], 4)
        else:
            contained_nonnull = None
        result[field] = {"accuracy": accuracy, "recall_nonnull": recall_nonnull, "contained_nonnull": contained_nonnull, "n": s["total"]}
    return result


def _finalize_reporter_stats(reporter_stats: dict) -> dict:
    result = {}
    for field, s in reporter_stats.items():
        if s["total"] > 0:
            accuracy = round(s["correct"] / s["total"], 4)
        else:
            accuracy = None
        if s["nonnull_total"] > 0:
            recall_nonnull = round(s["nonnull_correct"] / s["nonnull_total"], 4)
        else:
            recall_nonnull = None
        result[field] = {"accuracy": accuracy, "recall_nonnull": recall_nonnull, "n": s["total"]}
    return result


def _accumulate_reporter(reporter_stats: dict, pred_reporter: dict, true_reporter_stated: dict) -> None:
    for field in REPORTER_FIELDS:
        pv = pred_reporter.get(field)
        tv = true_reporter_stated.get(field)
        correct = pv == tv
        reporter_stats[field]["correct"] += int(correct)
        reporter_stats[field]["total"] += 1
        if tv is not None:
            reporter_stats[field]["nonnull_correct"] += int(correct)
            reporter_stats[field]["nonnull_total"] += 1


class _GroupAccum:
    def __init__(self) -> None:
        self.true_mentions = 0
        self.predicted_mentions = 0
        self.aligned_mentions = 0
        self.missed_mentions = 0
        self.spurious_mentions = 0
        self.field_stats = _empty_field_stats()
        self.reporter_stats = _empty_reporter_stats()

    def add_alignment(
        self,
        pairs: list[tuple[int, int]],
        unmatched_pred: list[int],
        unmatched_true: list[int],
        pred_mentions: list[dict],
        true_mentions: list[dict],
    ) -> None:
        self.aligned_mentions += len(pairs)
        self.missed_mentions += len(unmatched_true)
        self.spurious_mentions += len(unmatched_pred)
        self.true_mentions += len(true_mentions)
        self.predicted_mentions += len(pred_mentions)
        for pi, ti in pairs:
            _accumulate_pair(self.field_stats, pred_mentions[pi], true_mentions[ti]["stated"])

    def add_missing_report(self, n_true: int) -> None:
        self.true_mentions += n_true
        self.missed_mentions += n_true

    def add_reporter(self, pred_reporter: dict, true_reporter_stated: dict) -> None:
        _accumulate_reporter(self.reporter_stats, pred_reporter, true_reporter_stated)

    def to_dict(self) -> dict:
        return {
            "mentions": {
                "true": self.true_mentions,
                "predicted": self.predicted_mentions,
                "aligned": self.aligned_mentions,
                "missed": self.missed_mentions,
                "spurious": self.spurious_mentions,
            },
            "fields": _finalize_field_stats(self.field_stats, self.aligned_mentions),
            "reporter": _finalize_reporter_stats(self.reporter_stats),
        }


def measure(records: list[dict], answer_key: dict, only_records: bool = False) -> dict:
    # Build lookup structures from answer_key
    true_mentions_by_report: dict[str, list[dict]] = defaultdict(list)
    for m in answer_key.get("mentions", []):
        true_mentions_by_report[m["report_id"]].append(m)
    # sort each by n
    for rid in true_mentions_by_report:
        true_mentions_by_report[rid].sort(key=lambda x: x["n"])

    true_reporters_by_report: dict[str, dict] = {}
    for r in answer_key.get("reporters", []):
        true_reporters_by_report[r["report_id"]] = r

    # Build record lookup by report_id
    records_by_id: dict[str, dict] = {r["report_id"]: r for r in records}

    # Overall + method + channel groups
    overall = _GroupAccum()
    method_groups: dict[str, _GroupAccum] = {}
    channel_groups: dict[str, _GroupAccum] = {}

    # All report IDs in the answer key (use set of reports with mentions + reporters)
    all_report_ids: set[str] = set(true_mentions_by_report.keys()) | set(true_reporters_by_report.keys())
    # Also include reports that only appear in records
    for r in records:
        all_report_ids.add(r["report_id"])

    # Count answer-key reports that have no record
    reports_without_record = sum(
        1 for rid in (set(true_mentions_by_report.keys()) | set(true_reporters_by_report.keys()))
        if rid not in records_by_id
    )

    for rid in all_report_ids:
        true_m = true_mentions_by_report.get(rid, [])
        record = records_by_id.get(rid)

        if record is None:
            # In key but no record
            if only_records:
                # Don't count these as missed when scoring only present records
                continue
            # Default: all mentions missed
            overall.add_missing_report(len(true_m))
            continue

        pred_m = record.get("mentions", [])
        channel = record.get("channel", "unknown")
        method = record["extraction"]["method"]

        # Align
        pairs, unmatched_pred, unmatched_true = align(pred_m, true_m)

        # Accumulate
        for grp in [overall]:
            grp.add_alignment(pairs, unmatched_pred, unmatched_true, pred_m, true_m)

        if method not in method_groups:
            method_groups[method] = _GroupAccum()
        method_groups[method].add_alignment(pairs, unmatched_pred, unmatched_true, pred_m, true_m)

        if channel not in channel_groups:
            channel_groups[channel] = _GroupAccum()
        channel_groups[channel].add_alignment(pairs, unmatched_pred, unmatched_true, pred_m, true_m)

        # Reporter comparison
        true_rep_entry = true_reporters_by_report.get(rid)
        if true_rep_entry is not None:
            pred_reporter = record.get("reporter", {})
            true_reporter_stated = true_rep_entry["stated"]
            overall.add_reporter(pred_reporter, true_reporter_stated)
            method_groups[method].add_reporter(pred_reporter, true_reporter_stated)
            channel_groups[channel].add_reporter(pred_reporter, true_reporter_stated)

    result = overall.to_dict()
    result["reports_without_record"] = reports_without_record
    result["by_method"] = {m: g.to_dict() for m, g in method_groups.items()}
    result["by_channel"] = {c: g.to_dict() for c, g in channel_groups.items()}
    return result


def main(argv=None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Measure extraction quality.")
    parser.add_argument("--dataset", required=True, help="Directory with answer_key.json")
    parser.add_argument("--records", required=True, help="Path to records.jsonl")
    parser.add_argument("--out", default=None, help="Write JSON result here")
    parser.add_argument("--only-records", action="store_true", help="Score only reports that have a record")
    parser.add_argument("--id-map", default=None, metavar="PATH", help="Write mention_id_map JSON here")
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset)
    answer_key_path = dataset_dir / "answer_key.json"
    with answer_key_path.open(encoding="utf-8") as fh:
        answer_key = json.load(fh)

    records_path = Path(args.records)
    records = [
        json.loads(line)
        for line in records_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    result = measure(records, answer_key, only_records=args.only_records)

    # Print table
    print(f"{'Field':<20} {'accuracy':>10} {'recall_nn':>10} {'contained':>10}  {'llm_acc':>10} {'llm_rnn':>10}  {'fb_acc':>10} {'fb_rnn':>10}")
    print("-" * 100)
    llm_fields = result.get("by_method", {}).get("llm", {}).get("fields", {})
    fb_fields = result.get("by_method", {}).get("fallback", {}).get("fields", {})
    for field in FIELDS:
        overall_f = result["fields"].get(field, {})
        acc = overall_f.get("accuracy")
        rnn = overall_f.get("recall_nonnull")
        contained = overall_f.get("contained_nonnull")
        llm_acc = llm_fields.get(field, {}).get("accuracy")
        llm_rnn = llm_fields.get(field, {}).get("recall_nonnull")
        fb_acc = fb_fields.get(field, {}).get("accuracy")
        fb_rnn = fb_fields.get(field, {}).get("recall_nonnull")

        def fmt(v):
            return f"{v:.4f}" if v is not None else "     -"

        print(f"{field:<20} {fmt(acc):>10} {fmt(rnn):>10} {fmt(contained):>10}  {fmt(llm_acc):>10} {fmt(llm_rnn):>10}  {fmt(fb_acc):>10} {fmt(fb_rnn):>10}")

    m = result["mentions"]
    print(f"\nMentions: true={m['true']} predicted={m['predicted']} aligned={m['aligned']} missed={m['missed']} spurious={m['spurious']}")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)
        print(f"JSON written to {out_path}")

    if args.id_map:
        id_map = mention_id_map(records, answer_key)
        id_map_path = Path(args.id_map)
        id_map_path.parent.mkdir(parents=True, exist_ok=True)
        with id_map_path.open("w", encoding="utf-8") as fh:
            json.dump(id_map, fh, indent=2, sort_keys=True, ensure_ascii=False)
        total = len(id_map)
        none_count = sum(1 for v in id_map.values() if v is None)
        differ_count = sum(1 for k, v in id_map.items() if v is not None and k != v)
        print(f"id-map: {total} mentions mapped, {none_count} spurious (None), {differ_count} id differs from mapped")


if __name__ == "__main__":
    main()
