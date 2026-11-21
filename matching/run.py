"""
matching/run.py

Entry point:
    python -m matching.run --dataset generator/data/<dataset> --mode oracle
    python -m matching.run --dataset generator/data/<dataset> --mode end_to_end

Oracle mode: reads answer_key.json for mention stated-fields,
             reads reports.jsonl for channel and received_at.
             Never reads person_id, people, or map_table.json.

End-to-end mode: reads only the extracted records, out/<dataset>/records.jsonl
             by default (--records to point elsewhere). Never reads
             answer_key.json or map_table.json, so it runs on the blind set.
             Case and review mention IDs are the records' own mention IDs,
             so every source the dashboard shows resolves to a record.

Writes:
    out/<dataset>/cases.json
    out/<dataset>/review_queue.json

Prints the candidate pair count.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .blocking import build_candidate_pairs
from .cluster import cluster_mentions
from .cases import build_cases
from .review import build_review_queue
from .pair import decide_pair


def _load_oracle_mentions(
    dataset_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
    """
    Load mention dicts from answer_key.json (stated fields only).
    Load channel and received_at from reports.jsonl.
    Load reporter_phone from answer_key.json reporters[].stated.phone (stated only).

    Returns
    -------
    mentions        : list of mention dicts with mention_id, stated, and report_context
    claims_map      : mention_id -> claim string
    received_at_map : mention_id -> ISO-8601 timestamp
    """
    ak_path = dataset_dir / "answer_key.json"
    with open(ak_path) as f:
        answer_key = json.load(f)

    # Build received_at and channel from reports.jsonl
    report_received_at: dict[str, str] = {}
    reports_path = dataset_dir / "reports.jsonl"
    if reports_path.exists():
        with open(reports_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                rid = rec.get("report_id", "")
                ts = rec.get("received_at", "")
                if rid and ts:
                    report_received_at[rid] = ts

    # Build reporter_phone from answer_key reporters (stated data only, never person_id)
    report_reporter_phone: dict[str, str | None] = {}
    for reporter in answer_key.get("reporters", []):
        rid = reporter.get("report_id", "")
        phone = reporter.get("stated", {}).get("phone")  # stated only
        if rid:
            report_reporter_phone[rid] = phone

    mentions: list[dict[str, Any]] = []
    claims_map: dict[str, str] = {}
    received_at_map: dict[str, str] = {}

    for m in answer_key["mentions"]:
        report_id = m["report_id"]
        n = m["n"]
        mid = f"{report_id}#{n}"

        # stated fields: everything except person_id (we never use it)
        stated = dict(m.get("stated", {}))

        mention_dict = {
            "mention_id": mid,
            "stated": stated,
            "report_context": {
                "channel": "",
                "received_at": report_received_at.get(report_id, ""),
                "reporter_phone": report_reporter_phone.get(report_id),
            },
        }
        mentions.append(mention_dict)
        claims_map[mid] = stated.get("claim", "missing")
        received_at_map[mid] = report_received_at.get(report_id, "")

    return mentions, claims_map, received_at_map


def _load_record_mentions(
    records_path: Path,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
    """
    Load mention dicts from extracted records (contracts/report_record.schema.json).

    Same return shape as _load_oracle_mentions. The mention's own fields become
    "stated"; channel, received_at and the reporter's phone come from its record.
    """
    mentions: list[dict[str, Any]] = []
    claims_map: dict[str, str] = {}
    received_at_map: dict[str, str] = {}

    with open(records_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            received_at = rec.get("received_at", "")
            context = {
                "channel": rec.get("channel", ""),
                "received_at": received_at,
                "reporter_phone": (rec.get("reporter") or {}).get("phone"),
            }
            for m in rec.get("mentions", []):
                mid = m["mention_id"]
                stated = {k: v for k, v in m.items() if k != "mention_id"}
                mentions.append({
                    "mention_id": mid,
                    "stated": stated,
                    "report_context": dict(context),
                })
                claims_map[mid] = stated.get("claim") or "unknown"
                received_at_map[mid] = received_at

    return mentions, claims_map, received_at_map


def run(
    dataset_dir: Path,
    mode: str,
    out_dir: Path,
    records_path: Path | None = None,
) -> int:
    """
    Run the matcher on a dataset.

    mode is "oracle" (answer-key stated fields) or "end_to_end" (extracted
    records; records_path defaults to out_dir/<dataset>/records.jsonl).

    Returns the candidate pair count.
    """
    dataset_name = dataset_dir.name

    if mode == "oracle":
        mentions, claims_map, received_at_map = _load_oracle_mentions(dataset_dir)
    elif mode == "end_to_end":
        if records_path is None:
            records_path = out_dir / dataset_name / "records.jsonl"
        if not records_path.exists():
            raise FileNotFoundError(
                f"{records_path} not found. Run extraction first: "
                f"python -m extract.run --dataset {dataset_dir} --client <client>"
            )
        mentions, claims_map, received_at_map = _load_record_mentions(records_path)
    else:
        raise ValueError(f"Unknown mode {mode!r}. Use 'oracle' or 'end_to_end'.")

    # Blocking
    candidate_pairs, pair_count = build_candidate_pairs(mentions)
    print(f"Candidate pairs: {pair_count}")

    # Cluster
    clusters, blocked, review_pairs = cluster_mentions(mentions, candidate_pairs)

    # Build pair_scores for confidence computation
    mention_index = {m["mention_id"]: m for m in mentions}

    # Collect scores from pair decisions (recompute for all pairs in final clusters)
    pair_scores: dict[tuple[str, str], float] = {}
    for mid_a, mid_b in candidate_pairs:
        a = mention_index.get(mid_a)
        b = mention_index.get(mid_b)
        if a and b:
            result = decide_pair(a, b)
            key = (mid_a, mid_b) if mid_a < mid_b else (mid_b, mid_a)
            pair_scores[key] = result["score"]

    # Build cases.json
    cases_data = build_cases(
        clusters=clusters,
        mention_index=mention_index,
        pair_scores=pair_scores,
        claims_map=claims_map,
        received_at_map=received_at_map,
        dataset=dataset_name,
    )

    # Build review_queue.json
    review_queue = build_review_queue(
        review_pairs=review_pairs,
        blocked_pairs=blocked,
        cases_data=cases_data,
        mention_index=mention_index,
        dataset=dataset_name,
    )

    # Write outputs
    out_dataset_dir = out_dir / dataset_name
    out_dataset_dir.mkdir(parents=True, exist_ok=True)

    cases_path = out_dataset_dir / "cases.json"
    with open(cases_path, "w") as f:
        json.dump(cases_data, f, indent=2)
    print(f"Written: {cases_path}")

    review_path = out_dataset_dir / "review_queue.json"
    with open(review_path, "w") as f:
        json.dump(review_queue, f, indent=2)
    print(f"Written: {review_path}")

    return pair_count


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run matcher v1 on a dataset."
    )
    parser.add_argument(
        "--dataset", required=True,
        help="Path to dataset directory (e.g. generator/data/dev-clean).",
    )
    parser.add_argument(
        "--mode", default="oracle", choices=["oracle", "end_to_end"],
        help="oracle: answer-key stated fields. end_to_end: extracted records.",
    )
    parser.add_argument(
        "--records", default=None,
        help="end_to_end only: records.jsonl to match "
             "(default: <out-dir>/<dataset>/records.jsonl).",
    )
    parser.add_argument(
        "--out-dir", default="out",
        help="Base output directory (default: out/).",
    )
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset)
    out_dir = Path(args.out_dir)
    if args.records and args.mode != "end_to_end":
        parser.error("--records only applies to --mode end_to_end")

    pair_count = run(
        dataset_dir=dataset_dir,
        mode=args.mode,
        out_dir=out_dir,
        records_path=Path(args.records) if args.records else None,
    )
    print(f"\nTotal candidate pairs: {pair_count}")


if __name__ == "__main__":
    main()
