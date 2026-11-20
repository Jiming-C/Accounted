"""
matching/run.py

Entry point:
    python -m matching.run --dataset generator/data/<dataset> --mode oracle

Oracle mode: reads answer_key.json for mention stated-fields,
             reads reports.jsonl for channel and received_at.
             Never reads person_id, people, or map_table.json.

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


def run(
    dataset_dir: Path,
    mode: str,
    out_dir: Path,
) -> int:
    """
    Run the matcher on a dataset.

    Returns the candidate pair count.
    """
    if mode != "oracle":
        raise NotImplementedError(f"Mode {mode!r} not supported yet. Use 'oracle'.")

    dataset_name = dataset_dir.name
    mentions, claims_map, received_at_map = _load_oracle_mentions(dataset_dir)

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
        "--mode", default="oracle", choices=["oracle"],
        help="Evaluation mode (only oracle supported now).",
    )
    parser.add_argument(
        "--out-dir", default="out",
        help="Base output directory (default: out/).",
    )
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset)
    out_dir = Path(args.out_dir)

    pair_count = run(dataset_dir=dataset_dir, mode=args.mode, out_dir=out_dir)
    print(f"\nTotal candidate pairs: {pair_count}")


if __name__ == "__main__":
    main()
