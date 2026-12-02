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

    # Case pairs with a hard-blocked mention pair between them. The card may
    # show a different, better-looking pair, but it must not suggest a merge.
    blocked_case_pairs = {
        frozenset(mid_to_case.get(mid, "") for mid in bp["pair"]) - {""}
        for bp in blocked_pairs
    }

    items: list[dict[str, Any]] = []
    counter = 1

    # -- possible_match items for review-band pairs across different cases --
    # Deduplicate by case pair: keep the strongest-scoring mention pair per case pair.
    # Key: frozenset of two case_ids -> best {score, reasons, mention_ids}
    best_per_case_pair: dict[frozenset, dict[str, Any]] = {}

    for rp in review_pairs:
        mid_a, mid_b = rp["pair"]
        case_a = mid_to_case.get(mid_a, "")
        case_b = mid_to_case.get(mid_b, "")

        # Only emit if in different cases (or one is unknown)
        if case_a and case_b and case_a == case_b:
            continue

        result = rp["result"]
        case_ids = tuple(sorted(x for x in [case_a, case_b] if x))
        key = frozenset(case_ids)

        current = best_per_case_pair.get(key)
        if current is None or result.get("score", 0.0) > current["score"]:
            best_per_case_pair[key] = {
                "score": result.get("score", 0.0),
                "reasons": result.get("reasons", []),
                "suggest_merge": result.get("suggest_merge", False),
                "mention_ids": [mid_a, mid_b],
                "case_ids": list(case_ids),
            }

    for key, data in best_per_case_pair.items():
        suggest_merge = data["suggest_merge"] and key not in blocked_case_pairs
        items.append({
            "review_id": f"rv-{counter:04d}",
            "kind": "possible_match",
            "case_ids": data["case_ids"],
            "mention_ids": data["mention_ids"],
            "score": data["score"],
            "reasons": data["reasons"],
            "hard_block": False,
            "suggested": "merge" if suggest_merge else "keep_apart",
            "status": "open",
            "decision": None,
        })
        counter += 1

    # -- keep_apart items for hard-blocked pairs --
    # Only emit when the full normalized names match (like two Maria Garcias).
    # Deduplicate by case pair.
    from .normalize import normalize_name

    seen_blocked_case_pairs: set[frozenset] = set()
    for bp in blocked_pairs:
        mid_a, mid_b = bp["pair"]
        case_a = mid_to_case.get(mid_a, "")
        case_b = mid_to_case.get(mid_b, "")
        case_ids = tuple(sorted(x for x in [case_a, case_b] if x))
        key = frozenset(case_ids)
        if key in seen_blocked_case_pairs:
            continue

        # Only emit keep_apart when full normalized names match
        m_a = mention_index.get(mid_a, {})
        m_b = mention_index.get(mid_b, {})
        stated_a = m_a.get("stated", m_a)
        stated_b = m_b.get("stated", m_b)
        name_a = stated_a.get("name") or ""
        name_b = stated_b.get("name") or ""
        nm_a = normalize_name(name_a)
        nm_b = normalize_name(name_b)

        # Names match when both first and family are equal (e.g. two Maria Garcias)
        names_match = (
            nm_a.first and nm_b.first
            and nm_a.first == nm_b.first
            and nm_a.family and nm_b.family
            and nm_a.family == nm_b.family
        )
        if not names_match:
            continue

        seen_blocked_case_pairs.add(key)
        result = bp["result"]
        items.append({
            "review_id": f"rv-{counter:04d}",
            "kind": "possible_match",
            "case_ids": list(case_ids),
            "mention_ids": [mid_a, mid_b],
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

    possible_match_count = sum(1 for it in items if it["kind"] == "possible_match")
    keep_apart_count = sum(1 for it in items if it.get("hard_block"))
    confirm_safe_count = sum(1 for it in items if it["kind"] == "confirm_safe")
    print(
        f"Review queue: {len(items)} total — "
        f"{possible_match_count} possible_match "
        f"({keep_apart_count} hard-blocked keep_apart), "
        f"{confirm_safe_count} confirm_safe"
    )

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "items": items,
    }
