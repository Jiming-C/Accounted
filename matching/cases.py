"""
matching/cases.py

Build cases.json valid against contracts/case.schema.json.

Every field cites its source mention_ids.
Disagreements go in conflicts.
Confidence is the weakest merge score in the case.
Needs is the union.
History records each merge.
Status uses case_status() from eval/baselines.py (the latest claim by received_at wins).
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from typing import Any, Optional

# Import case_status from eval so the same rule is used in both places.
# This avoids drift.
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent))
from eval.baselines import case_status

from .normalize import normalize_address


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mention_id_parts(mid: str) -> tuple[str, int]:
    """Split 'r-000001#1' into ('r-000001', 1)."""
    report_id, n_str = mid.rsplit("#", 1)
    return report_id, int(n_str)


def build_cases(
    clusters: list[list[str]],
    mention_index: dict[str, dict[str, Any]],
    pair_scores: dict[tuple[str, str], float],
    claims_map: dict[str, str],
    received_at_map: dict[str, str],
    dataset: str,
) -> dict[str, Any]:
    """
    Build a cases.json dict from clusters of mention IDs.

    Parameters
    ----------
    clusters        : list of mention-ID lists (one per case)
    mention_index   : mention_id -> mention dict (with "stated" key)
    pair_scores     : (mid_a, mid_b) -> score from decide_pair  (for confidence)
    claims_map      : mention_id -> claim string
    received_at_map : mention_id -> ISO-8601 timestamp
    dataset         : dataset name string
    """
    cases = []
    for idx, mids in enumerate(
        sorted(clusters, key=lambda g: min(g)), start=1
    ):
        case_id = f"c-{idx:04d}"
        case = _build_one_case(
            case_id=case_id,
            mention_ids=sorted(mids),
            mention_index=mention_index,
            pair_scores=pair_scores,
            claims_map=claims_map,
            received_at_map=received_at_map,
            dataset=dataset,
        )
        cases.append(case)

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "cases": cases,
    }


def _build_one_case(
    case_id: str,
    mention_ids: list[str],
    mention_index: dict[str, dict[str, Any]],
    pair_scores: dict[tuple[str, str], float],
    claims_map: dict[str, str],
    received_at_map: dict[str, str],
    dataset: str,
) -> dict[str, Any]:
    # Gather stated values per field across mentions
    names: list[tuple[str, str]] = []          # (value, mid)
    ages: list[tuple[Any, str]] = []
    phones: list[tuple[str, str]] = []
    addresses: list[tuple[Any, str]] = []
    last_seens: list[tuple[str, str]] = []
    needs_items: list[tuple[list[str], str]] = []

    for mid in mention_ids:
        m = mention_index.get(mid)
        if m is None:
            continue
        stated = m.get("stated", {})

        name = stated.get("name")
        if name:
            names.append((name, mid))

        # Age: store as (min, max) tuple tagged with mid
        age_min = stated.get("age_min")
        age_max = stated.get("age_max")
        if age_min is not None or age_max is not None:
            ages.append(((age_min, age_max), mid))

        phone = stated.get("person_phone")
        if phone:
            phones.append((phone, mid))

        addr = stated.get("address_text")
        if addr:
            na = normalize_address(addr)
            addresses.append((na, mid))

        last_seen = stated.get("last_seen_text")
        if last_seen:
            last_seens.append((last_seen, mid))

        needs = stated.get("needs", [])
        if needs:
            needs_items.append((needs, mid))

    # -- Name field: use first stated name as primary, rest as aliases --
    name_value = names[0][0] if names else ""
    name_sources = [names[0][1]] if names else (mention_ids[:1] if mention_ids else [])

    alias_values: list[str] = []
    alias_sources: list[str] = []
    seen_names = {name_value}
    for name, mid in names[1:]:
        if name not in seen_names:
            seen_names.add(name)
            alias_values.append(name)
            alias_sources.append(mid)

    # -- Age field: use most specific (narrowest) range --
    age_value = None
    age_sources: list[str] = []
    if ages:
        # Pick the entry with smallest range (most precise)
        def _range_width(entry):
            (mn, mx), _ = entry
            if mn is None and mx is None:
                return 9999
            if mn is None:
                return 999
            if mx is None:
                return 500   # open-ended but has a floor (e.g. elderly 65+)
            return mx - mn
        best = min(ages, key=_range_width)
        (age_min_v, age_max_v), best_mid = best
        age_value = {"age_min": age_min_v, "age_max": age_max_v}
        age_sources = [best_mid]

    # -- Phone field: use first stated phone --
    phone_value = phones[0][0] if phones else None
    phone_sources = [phones[0][1]] if phones else []

    # -- Address field: use most specific (has house number) --
    addr_value = None
    addr_sources: list[str] = []
    if addresses:
        # Prefer address with house number
        with_house = [(na, mid) for na, mid in addresses if na and na.house_number]
        chosen = with_house[0] if with_house else addresses[0]
        na, mid = chosen
        addr_value = {
            "text": na.raw if na else None,
            "street": na.street_name if na and na.street_name else None,
            "town": na.town if na and na.town else None,
        }
        addr_sources = [mid]

    # -- Last seen field: use latest by received_at --
    last_seen_value = None
    last_seen_sources: list[str] = []
    if last_seens:
        # Pick the one from the latest received_at
        def _ts(mid):
            return received_at_map.get(mid, "")
        best_ls = max(last_seens, key=lambda x: _ts(x[1]))
        last_seen_value = best_ls[0]
        last_seen_sources = [best_ls[1]]

    # -- Needs: union --
    needs_union: list[str] = []
    needs_sources_all: list[str] = []
    seen_needs: set[str] = set()
    for needs_list, mid in needs_items:
        for need in needs_list:
            if need not in seen_needs:
                seen_needs.add(need)
                needs_union.append(need)
            needs_sources_all.append(mid)

    # -- Conflicts --
    conflicts: list[dict] = []

    # Phone conflict: if more than one distinct phone
    distinct_phones = {}
    for phone, mid in phones:
        if phone not in distinct_phones:
            distinct_phones[phone] = []
        distinct_phones[phone].append(mid)
    if len(distinct_phones) > 1:
        conflicts.append({
            "field": "person_phone",
            "values": [
                {"value": ph, "sources": srcs}
                for ph, srcs in distinct_phones.items()
            ],
        })

    # Age conflict: if min possible gap >= 5 years across mentions
    if len(ages) > 1:
        mins = [mn for (mn, mx), _ in ages if mn is not None]
        maxs = [mx for (mn, mx), _ in ages if mx is not None]
        if mins and maxs:
            overall_min = min(mins)
            overall_max = max(maxs)
            if overall_max - overall_min >= 5:
                conflicts.append({
                    "field": "age",
                    "values": [
                        {"value": {"age_min": mn, "age_max": mx}, "sources": [mid]}
                        for (mn, mx), mid in ages
                    ],
                })

    # -- Confidence: weakest merge score in this case --
    confidence = 1.0
    if len(mention_ids) > 1:
        mids_sorted = sorted(mention_ids)
        for i in range(len(mids_sorted)):
            for j in range(i + 1, len(mids_sorted)):
                a, b = mids_sorted[i], mids_sorted[j]
                key = (a, b) if a < b else (b, a)
                sc = pair_scores.get(key)
                if sc is not None:
                    confidence = min(confidence, sc)
    # Singleton: confidence = 1.0

    # -- Status --
    status = case_status(mention_ids, claims_map, received_at_map)

    # -- History --
    history: list[dict] = [
        {
            "at": _now_iso(),
            "action": "create",
            "by": "system",
            "detail": "matcher v1",
        }
    ]
    if len(mention_ids) > 1:
        history.append({
            "at": _now_iso(),
            "action": "merge",
            "by": "system",
            "detail": f"merged {len(mention_ids)} mentions",
        })

    return {
        "case_id": case_id,
        "status": status,
        "mention_ids": sorted(mention_ids),
        "fields": {
            "name": {
                "value": name_value,
                "sources": name_sources,
            },
            "aliases": {
                "value": alias_values,
                "sources": alias_sources,
            },
            "age": {
                "value": age_value,
                "sources": age_sources,
            },
            "person_phone": {
                "value": phone_value,
                "sources": phone_sources,
            },
            "address": {
                "value": addr_value,
                "sources": addr_sources,
            },
            "last_seen": {
                "value": last_seen_value,
                "sources": last_seen_sources,
            },
            "needs": {
                "value": needs_union,
                "sources": needs_sources_all,
            },
        },
        "conflicts": conflicts,
        "confidence": round(confidence, 4),
        "history": history,
    }
