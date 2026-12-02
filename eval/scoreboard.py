"""
eval/scoreboard.py

Score a cases.json against an answer_key.json and return a dict that
validates against contracts/scoreboard.schema.json.

Usage:
    python -m eval.scoreboard \\
        --dataset <dataset dir> \\
        --cases <cases.json> \\
        --system <system> \\
        --mode oracle
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _r4(x: float) -> float:
    """Round to 4 decimal places."""
    return round(x, 4)


def _git_sha() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return result.stdout.strip()
    except Exception:
        return "unknown"


def _mention_id(report_id: str, n: int) -> str:
    return f"{report_id}#{n}"


# ---------------------------------------------------------------------------
# Core scoring
# ---------------------------------------------------------------------------

def score(
    cases_data: dict,
    answer_key: dict,
    system: str,
    mode: str,
    review_queue: dict | None = None,
    dataset_name: str | None = None,
    candidate_pairs: int | None = None,
    mention_id_map: dict[str, str | None] | None = None,
) -> dict:
    """Compute metrics, optionally aligning extracted IDs for end_to_end.

    The map uses extracted IDs as keys, answer-key IDs as values, and None
    for spurious mentions. Without a map, API callers must already use
    answer-key IDs. The CLI always obtains a map for end_to_end scoring.
    Alignment changes evaluation clusters only, never the supplied cases.

    Every extracted mention in the map must be in a case, the same way oracle
    mode needs every answer-key mention. Otherwise leaving bad cases out of
    the file would score as fewer wrong merges.
    """
    if mode != "end_to_end" and mention_id_map is not None:
        raise ValueError("Mention ID maps only apply to end_to_end scoring")

    # Build mention -> person_id mapping from answer key
    mention_to_person: dict[str, str] = {}
    for m in answer_key["mentions"]:
        mid = _mention_id(m["report_id"], m["n"])
        mention_to_person[mid] = m["person_id"]

    answer_key_mentions: set[str] = set(mention_to_person.keys())

    # Collect unique report_ids for count
    report_ids: set[str] = {m["report_id"] for m in answer_key["mentions"]}

    cases = cases_data["cases"]
    total_mentions = len(answer_key["mentions"])
    true_people = len(answer_key["people"])

    # Build predicted clusters: list of frozensets of mention_ids
    predicted_clusters: list[frozenset] = []
    for case in cases:
        cluster = frozenset(case["mention_ids"])
        predicted_clusters.append(cluster)

    # -----------------------------------------------------------------
    # Mention coverage check
    # -----------------------------------------------------------------
    all_predicted_mids: list[str] = [
        mid for cluster in predicted_clusters for mid in cluster
    ]
    predicted_mid_set: set[str] = set(all_predicted_mids)
    duplicated_mids: list[str] = [
        mid for mid in predicted_mid_set
        if all_predicted_mids.count(mid) > 1
    ]
    missed_mentions: list[str] = sorted(answer_key_mentions - predicted_mid_set)
    spurious_mentions: list[str] = sorted(predicted_mid_set - answer_key_mentions)

    if mode == "oracle":
        errors = []
        if missed_mentions:
            errors.append(
                f"missed {len(missed_mentions)} answer-key mention(s): "
                f"{missed_mentions[:5]}"
            )
        if duplicated_mids:
            errors.append(
                f"{len(duplicated_mids)} mention(s) appear in more than one case: "
                f"{sorted(duplicated_mids)[:5]}"
            )
        if spurious_mentions:
            errors.append(
                f"{len(spurious_mentions)} mention ID(s) not in answer key: "
                f"{spurious_mentions[:5]}"
            )
        if errors:
            raise ValueError(
                "Mention coverage error(s): " + "; ".join(errors)
            )

    if mode == "end_to_end":
        # Unknown IDs in the legacy, already-aligned API are spurious. When
        # a map is supplied, even an ID identical to a gold ID can be spurious.
        id_map = mention_id_map if mention_id_map is not None else {
            mid: mid if mid in answer_key_mentions else None
            for mid in predicted_mid_set
        }
        dropped = sorted(set(id_map) - predicted_mid_set)
        if dropped:
            raise ValueError(
                f"Incomplete cases file: {len(dropped)} extracted mention(s) "
                f"are in no case: {dropped[:5]}"
            )
        for mid in predicted_mid_set:
            if mid not in id_map:
                raise ValueError(f"Mention {mid!r} is missing from the ID map")
            target = id_map[mid]
            if target is not None and (
                not isinstance(target, str) or target not in answer_key_mentions
            ):
                raise ValueError(f"Mention {mid!r} maps to unknown answer-key ID {target!r}")

        mapped_ids = [id_map[mid] for mid in all_predicted_mids if id_map[mid] is not None]
        if len(mapped_ids) != len(set(mapped_ids)):
            raise ValueError("Multiple predicted mentions map to the same answer-key mention")
        missed_mentions = sorted(answer_key_mentions - set(mapped_ids))
        spurious_mentions = sorted(mid for mid in predicted_mid_set if id_map[mid] is None)
        predicted_clusters = [
            frozenset(id_map[mid] for mid in cluster if id_map[mid] is not None)
            for cluster in predicted_clusters
        ]
        # A spurious-only case has no scored mentions, but remains a real
        # output case for counts, still_missing and the human review load.
        predicted_clusters = [cluster for cluster in predicted_clusters if cluster]

    # Build true clusters: mention_id -> person_id grouping
    from collections import defaultdict
    true_clusters_map: dict[str, list[str]] = defaultdict(list)
    for m in answer_key["mentions"]:
        mid = _mention_id(m["report_id"], m["n"])
        true_clusters_map[m["person_id"]].append(mid)
    true_clusters: list[frozenset] = [
        frozenset(v) for v in true_clusters_map.values()
    ]

    # -----------------------------------------------------------------
    # Wrong merges and wrong-merge pairs
    # -----------------------------------------------------------------
    wrong_merges = 0
    wrong_merge_pairs = 0

    for cluster in predicted_clusters:
        persons_in_cluster = {
            mention_to_person[mid]
            for mid in cluster
            if mid in mention_to_person
        }
        if len(persons_in_cluster) >= 2:
            wrong_merges += 1
            # Count cross-person pairs within this cluster
            mention_list = [
                mid for mid in cluster if mid in mention_to_person
            ]
            for i in range(len(mention_list)):
                for j in range(i + 1, len(mention_list)):
                    if (
                        mention_to_person[mention_list[i]]
                        != mention_to_person[mention_list[j]]
                    ):
                        wrong_merge_pairs += 1

    # -----------------------------------------------------------------
    # Pairwise precision / recall / F1
    # -----------------------------------------------------------------
    # True positive pairs: same person AND same predicted cluster
    # False positive pairs: different person but same predicted cluster
    # False negative pairs: same person but different predicted cluster

    # Build mention -> predicted cluster index for fast lookup
    mention_to_pred_cluster: dict[str, int] = {}
    for idx, cluster in enumerate(predicted_clusters):
        for mid in cluster:
            mention_to_pred_cluster[mid] = idx

    # True pairs (same person, from answer key)
    true_pairs: set[frozenset] = set()
    for person_id, mids in true_clusters_map.items():
        mids_list = list(mids)
        for i in range(len(mids_list)):
            for j in range(i + 1, len(mids_list)):
                true_pairs.add(frozenset([mids_list[i], mids_list[j]]))

    # Predicted pairs (same predicted cluster)
    predicted_pairs: set[frozenset] = set()
    for cluster in predicted_clusters:
        mids_list = list(cluster)
        for i in range(len(mids_list)):
            for j in range(i + 1, len(mids_list)):
                predicted_pairs.add(frozenset([mids_list[i], mids_list[j]]))

    tp_pairs = len(true_pairs & predicted_pairs)
    fp_pairs = len(predicted_pairs - true_pairs)
    fn_pairs = len(true_pairs - predicted_pairs)

    missed_duplicate_pairs = fn_pairs

    # Precision: if no predicted pairs, precision is 1.0 (nothing merged wrongly)
    if len(predicted_pairs) == 0:
        pw_precision = 1.0
    else:
        pw_precision = tp_pairs / (tp_pairs + fp_pairs)

    if len(true_pairs) == 0:
        pw_recall = 1.0
    else:
        pw_recall = tp_pairs / (tp_pairs + fn_pairs)

    if (pw_precision + pw_recall) == 0:
        pw_f1 = 0.0
    else:
        pw_f1 = 2 * pw_precision * pw_recall / (pw_precision + pw_recall)

    # -----------------------------------------------------------------
    # B-cubed precision / recall
    # -----------------------------------------------------------------
    # For each mention:
    #   bcubed_prec(m) = |C_pred(m) ∩ C_true(m)| / |C_pred(m)|
    #   bcubed_rec(m)  = |C_pred(m) ∩ C_true(m)| / |C_true(m)|
    # Average over all mentions.

    # Build true cluster for each mention
    mention_to_true_cluster: dict[str, frozenset] = {}
    for person_id, mids in true_clusters_map.items():
        fc = frozenset(mids)
        for mid in mids:
            mention_to_true_cluster[mid] = fc

    mention_to_pred_cluster_set: dict[str, frozenset] = {}
    for cluster in predicted_clusters:
        for mid in cluster:
            mention_to_pred_cluster_set[mid] = cluster

    bc_prec_sum = 0.0
    bc_rec_sum = 0.0
    mention_count = 0

    for m in answer_key["mentions"]:
        mid = _mention_id(m["report_id"], m["n"])
        pred_cluster = mention_to_pred_cluster_set.get(mid, frozenset([mid]))
        true_cluster = mention_to_true_cluster.get(mid, frozenset([mid]))

        intersection = pred_cluster & true_cluster

        bc_prec_sum += len(intersection) / len(pred_cluster)
        bc_rec_sum += len(intersection) / len(true_cluster)
        mention_count += 1

    bc_precision = bc_prec_sum / mention_count if mention_count > 0 else 1.0
    bc_recall = bc_rec_sum / mention_count if mention_count > 0 else 1.0

    if (bc_precision + bc_recall) == 0:
        bc_f1 = 0.0
    else:
        bc_f1 = 2 * bc_precision * bc_recall / (bc_precision + bc_recall)

    # -----------------------------------------------------------------
    # Still missing
    # -----------------------------------------------------------------
    predicted_still_missing = sum(
        1 for c in cases if c["status"] in ("missing", "needs_rescue")
    )
    true_still_missing = sum(
        1 for p in answer_key["people"] if p["final_status"] == "missing"
    )
    still_missing_error = predicted_still_missing - true_still_missing

    # -----------------------------------------------------------------
    # Review load
    # -----------------------------------------------------------------
    open_items = 0
    share_of_candidate_pairs = 0.0

    if review_queue is not None:
        open_items = sum(
            1 for item in review_queue.get("items", [])
            if item.get("status") == "open"
        )
        if candidate_pairs is not None and candidate_pairs > 0:
            share_of_candidate_pairs = _r4(open_items / candidate_pairs)

    # -----------------------------------------------------------------
    # Assemble output
    # -----------------------------------------------------------------
    result: dict[str, Any] = {
        "contract_version": "1.0",
        "dataset": dataset_name or cases_data.get("dataset", "unknown"),
        "system": system,
        "mode": mode,
        "git_sha": _git_sha(),
        "counts": {
            "reports": len(report_ids),
            "mentions": total_mentions,
            "true_people": true_people,
            "cases": len(cases),
        },
        "wrong_merges": wrong_merges,
        "wrong_merge_pairs": wrong_merge_pairs,
        "missed_duplicate_pairs": missed_duplicate_pairs,
        "pairwise": {
            "precision": _r4(pw_precision),
            "recall": _r4(pw_recall),
            "f1": _r4(pw_f1),
        },
        "bcubed": {
            "precision": _r4(bc_precision),
            "recall": _r4(bc_recall),
            "f1": _r4(bc_f1),
        },
        "still_missing": {
            "predicted": predicted_still_missing,
            "true": true_still_missing,
            "error": still_missing_error,
        },
        "review_load": {
            "open_items": open_items,
            "share_of_candidate_pairs": share_of_candidate_pairs,
        },
        "extraction": {
            "missed_mentions": len(missed_mentions),
            "spurious_mentions": len(spurious_mentions),
        } if mode == "end_to_end" else None,
    }
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_table(sb: dict) -> None:
    print(f"\nDataset  : {sb['dataset']}")
    print(f"System   : {sb['system']}")
    print(f"Mode     : {sb['mode']}")
    print(f"Git SHA  : {sb['git_sha']}")
    print()
    c = sb["counts"]
    print(f"  Reports : {c['reports']}   Mentions: {c['mentions']}   "
          f"True people: {c['true_people']}   Cases: {c['cases']}")
    print()
    print(f"  Wrong merges      : {sb['wrong_merges']}")
    print(f"  Wrong-merge pairs : {sb['wrong_merge_pairs']}")
    print(f"  Missed dup pairs  : {sb['missed_duplicate_pairs']}")
    pw = sb["pairwise"]
    print(f"  Pairwise P/R/F1   : {pw['precision']} / {pw['recall']} / {pw['f1']}")
    bc = sb["bcubed"]
    print(f"  B-cubed  P/R/F1   : {bc['precision']} / {bc['recall']} / {bc['f1']}")
    sm = sb["still_missing"]
    print(f"  Still missing     : predicted={sm['predicted']}  "
          f"true={sm['true']}  error={sm['error']}")
    if sb["extraction"] is not None:
        ex = sb["extraction"]
        print(f"  Extraction        : missed={ex['missed_mentions']}  "
              f"spurious={ex['spurious_mentions']}")
    print()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Score a cases.json against an answer key."
    )
    parser.add_argument(
        "--dataset", required=True,
        help="Path to dataset directory (must contain answer_key.json).",
    )
    parser.add_argument(
        "--cases", required=True,
        help="Path to cases.json to evaluate.",
    )
    parser.add_argument(
        "--system", required=True,
        help="System name (e.g. baseline-exact-name).",
    )
    parser.add_argument(
        "--mode", default="oracle",
        choices=["oracle", "end_to_end"],
        help="Evaluation mode.",
    )
    parser.add_argument(
        "--review-queue",
        help="Optional path to review_queue.json.",
    )
    parser.add_argument(
        "--candidate-pairs",
        type=int,
        default=None,
        help="Number of candidate pairs the matcher considered. "
             "Required to compute share_of_candidate_pairs.",
    )
    parser.add_argument(
        "--out-dir",
        help="Base output directory (default: out/). "
             "Output: <out>/<dataset>/scoreboard.<system>.<mode>.json",
    )
    alignment = parser.add_mutually_exclusive_group()
    alignment.add_argument(
        "--id-map", type=Path,
        help="end_to_end: extracted-ID to answer-key-ID JSON from extract.measure --id-map.",
    )
    alignment.add_argument(
        "--records", type=Path,
        help="end_to_end: extracted records to align with extract.measure.mention_id_map "
             "(default: <out-dir>/<dataset>/records.jsonl).",
    )
    args = parser.parse_args(argv)
    if args.mode != "end_to_end" and (args.id_map is not None or args.records is not None):
        parser.error("--id-map and --records only apply to --mode end_to_end")

    dataset_dir = Path(args.dataset)
    answer_key_path = dataset_dir / "answer_key.json"

    with open(answer_key_path) as f:
        answer_key = json.load(f)

    with open(args.cases) as f:
        cases_data = json.load(f)

    review_queue = None
    if args.review_queue:
        with open(args.review_queue) as f:
            review_queue = json.load(f)

    if review_queue is not None and args.candidate_pairs is None:
        print(
            "Note: share_of_candidate_pairs is 0.0 because --candidate-pairs "
            "was not supplied. Pass --candidate-pairs <n> to compute it."
        )

    dataset_name = answer_key.get("dataset") or dataset_dir.name

    id_map = None
    if args.mode == "end_to_end":
        if args.id_map is not None:
            with args.id_map.open() as f:
                id_map = json.load(f)
            if not isinstance(id_map, dict):
                parser.error("--id-map must contain a JSON object")
        else:
            records_path = args.records or Path(args.out_dir or "out") / dataset_name / "records.jsonl"
            if not records_path.exists():
                parser.error(f"end_to_end needs --id-map or extracted records; {records_path} not found")
            from extract.measure import mention_id_map as align_mention_ids

            with records_path.open() as f:
                records = [json.loads(line) for line in f if line.strip()]
            id_map = align_mention_ids(records, answer_key)

    sb = score(
        cases_data=cases_data,
        answer_key=answer_key,
        system=args.system,
        mode=args.mode,
        review_queue=review_queue,
        dataset_name=dataset_name,
        candidate_pairs=args.candidate_pairs,
        mention_id_map=id_map,
    )

    _print_table(sb)

    # Write output
    out_base = Path(args.out_dir) if args.out_dir else Path("out")
    out_dir = out_base / dataset_name
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"scoreboard.{args.system}.{args.mode}.json"
    with open(out_path, "w") as f:
        json.dump(sb, f, indent=2)
    print(f"  Written: {out_path}")


if __name__ == "__main__":
    main()
