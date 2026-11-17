"""
matching/review.py

Build review_queue.json valid against contracts/review_item.schema.json.

Three kinds of review items:
  possible_match  : review-band pairs across different cases
  keep_apart      : hard-blocked pairs with the same normalized name
  confirm_safe    : pending_confirmation cases
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_review_queue(
    review_pairs: list[dict[str, Any]],
    blocked_pairs: list[dict[str, Any]],
    cases_data: dict[str, Any],
    mention_index: dict[str, dict[str, Any]],
    dataset: str,
) -> dict[str, Any]:
    """
    Build review_queue.json.

    Parameters
    ----------
    review_pairs  : list of {"pair": (mid_a, mid_b), "result": decide_pair result}
                    These are pairs in the review band (different cases).
    blocked_pairs : list of {"pair": (mid_a, mid_b), "result": decide_pair result}
                    Hard-blocked pairs.
    cases_data    : the cases.json dict (already built)
    mention_index : mention_id -> mention dict
    dataset       : dataset name string
    """
    # Build mention -> case_id index
    mid_to_case: dict[str, str] = {}
    for case in cases_data["cases"]:
        for mid in case["mention_ids"]:
            mid_to_case[mid] = case["case_id"]

    items: list[dict[str, Any]] = []
    counter = 1

    # -- possible_match items for review-band pairs across different cases --
    seen_pairs: set[tuple[str, str]] = set()
    for rp in review_pairs:
        mid_a, mid_b = rp["pair"]
        key = (mid_a, mid_b) if mid_a < mid_b else (mid_b, mid_a)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)

        case_a = mid_to_case.get(mid_a, "")
        case_b = mid_to_case.get(mid_b, "")

        # Only emit if in different cases (or one is unknown)
        if case_a and case_b and case_a == case_b:
            continue

        result = rp["result"]
        case_ids = sorted(set(x for x in [case_a, case_b] if x))

        items.append({
            "review_id": f"rv-{counter:04d}",
            "kind": "possible_match",
            "case_ids": case_ids,
            "mention_ids": list(key),
            "score": result.get("score", 0.0),
            "reasons": result.get("reasons", []),
            "hard_block": False,
            "suggested": "merge",
            "status": "open",
            "decision": None,
        })
        counter += 1

    # -- keep_apart items for hard-blocked pairs --
    seen_blocked: set[tuple[str, str]] = set()
    for bp in blocked_pairs:
        mid_a, mid_b = bp["pair"]
        key = (mid_a, mid_b) if mid_a < mid_b else (mid_b, mid_a)
        if key in seen_blocked:
            continue
        seen_blocked.add(key)

        case_a = mid_to_case.get(mid_a, "")
        case_b = mid_to_case.get(mid_b, "")
        case_ids = sorted(set(x for x in [case_a, case_b] if x))

        result = bp["result"]
        items.append({
            "review_id": f"rv-{counter:04d}",
            "kind": "possible_match",
            "case_ids": case_ids,
            "mention_ids": list(key),
            "score": result.get("score", 0.0),
            "reasons": result.get("reasons", []),
            "hard_block": True,
            "suggested": "keep_apart",
            "status": "open",
            "decision": None,
        })
        counter += 1

    # -- confirm_safe items for pending_confirmation cases --
    for case in cases_data["cases"]:
        if case["status"] == "pending_confirmation":
            items.append({
                "review_id": f"rv-{counter:04d}",
                "kind": "confirm_safe",
                "case_ids": [case["case_id"]],
                "mention_ids": case["mention_ids"],
                "score": 1.0,
                "reasons": ["Case has a found_safe claim that needs human confirmation."],
                "hard_block": False,
                "suggested": "confirm_safe",
                "status": "open",
                "decision": None,
            })
            counter += 1

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "items": items,
    }
