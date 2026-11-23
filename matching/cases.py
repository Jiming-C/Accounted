"""
matching/cases.py

Build cases.json valid against contracts/case.schema.json.

Every field cites every mention that supports its value.
Real disagreements go in conflicts (two phone numbers, ages 5+ years apart),
not formatting differences.
Confidence is the weakest merge score in the case.
Needs is the union.
History records each merge.
Status uses case_status() from eval/baselines.py (the latest claim by received_at wins).
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Optional

# Import case_status from eval so the same rule is used in both places.
# This avoids drift.
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent))
from eval.baselines import case_status

from .normalize import (
    _clean,
    age_gap,
    is_reporter_phone,
    normalize_address,
    normalize_phone,
    phones_match,
)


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
    merge_notes: Optional[dict[str, list[str]]] = None,
) -> dict[str, Any]:
    """
    Build a cases.json dict from clusters of mention IDs.

    merge_notes maps a mention_id to history details for merges that weren't
    the matcher's own (the model tie-break). Each case gets one "merge"
    history entry per note on any of its mentions.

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
        notes: list[str] = []
        for mid in sorted(mids):
            for note in (merge_notes or {}).get(mid, []):
                if note not in notes:
                    notes.append(note)
        for note in notes:
            case["history"].append(
                {"at": _now_iso(), "action": "merge", "by": "system", "detail": note}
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
    order = {mid: i for i, mid in enumerate(mention_ids)}
    stated_by_mid: dict[str, dict[str, Any]] = {}
    reporter_phone_by_mid: dict[str, Optional[str]] = {}
    for mid in mention_ids:
        m = mention_index.get(mid)
        if m is None:
            continue
        stated_by_mid[mid] = m.get("stated", {})
        ctx = m.get("report_context") or {}
        reporter_phone_by_mid[mid] = ctx.get("reporter_phone")

    name_value, name_sources, alias_values, alias_sources = _pick_name(stated_by_mid, order)
    age_value, age_sources, age_conflict = _pick_age(stated_by_mid)
    phone_value, phone_sources, phone_conflict = _pick_phone(
        stated_by_mid, reporter_phone_by_mid, order
    )
    addr_value, addr_sources = _pick_address(stated_by_mid, order)

    # -- Last seen field: use latest by received_at --
    last_seen_value = None
    last_seen_sources: list[str] = []
    last_seens = [
        (s["last_seen_text"], mid) for mid, s in stated_by_mid.items() if s.get("last_seen_text")
    ]
    if last_seens:
        best_ls = max(last_seens, key=lambda x: received_at_map.get(x[1], ""))
        last_seen_value = best_ls[0]
        last_seen_sources = [best_ls[1]]

    # -- Needs: union, each mention cited once --
    needs_union: list[str] = []
    needs_sources_all: list[str] = []
    for mid, s in stated_by_mid.items():
        needs = s.get("needs") or []
        for need in needs:
            if need not in needs_union:
                needs_union.append(need)
        if needs and mid not in needs_sources_all:
            needs_sources_all.append(mid)

    # -- Conflicts --
    conflicts: list[dict] = []
    if phone_conflict:
        conflicts.append({"field": "person_phone", "values": phone_conflict})
    if age_conflict:
        conflicts.append({"field": "age", "values": age_conflict})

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

# ---------------------------------------------------------------------------
# Field pickers
#
# Each picker returns the case's value plus every mention that supports it,
# so the dashboard can show all the reports behind a fact, not just one.
# ---------------------------------------------------------------------------

# Two stated age ranges this many years apart are shown as a conflict.
# (15+ is a hard block and never reaches a case.)
_AGE_CONFLICT_GAP = 5


def _display_form(raws: list[str]) -> str:
    """Most common spelling; ties go to the one with capitals, then accents."""
    counts = Counter(r.strip() for r in raws)
    return max(
        counts,
        key=lambda r: (counts[r], any(c.isupper() for c in r), sum(ord(c) > 127 for c in r)),
    )


def _pick_name(
    stated_by_mid: dict[str, dict[str, Any]],
    order: dict[str, int],
) -> tuple[Optional[str], list[str], list[str], list[str]]:
    """
    Group stated names by their folded form (case, accents, spacing).
    The case name is the group with a first name, then the most mentions,
    then the most words. Other names and stated aliases become aliases.
    No stated name gives None.
    """
    groups: dict[str, list[tuple[str, str]]] = {}
    for mid, s in stated_by_mid.items():
        raw = s.get("name")
        if raw and _clean(raw):
            groups.setdefault(_clean(raw), []).append((raw, mid))

    if not groups:
        name_value, name_sources, chosen = None, [], None
    else:
        def rank(key: str) -> tuple:
            words = len(key.split())
            return (min(words, 2), len(groups[key]), words, -order[groups[key][0][1]])

        chosen = max(groups, key=rank)
        name_value = _display_form([raw for raw, _ in groups[chosen]])
        name_sources = [mid for _, mid in groups[chosen]]

    alias_raws: dict[str, list[str]] = {}
    alias_sources: list[str] = []
    for key, members in groups.items():
        if key != chosen:
            alias_raws.setdefault(key, []).extend(raw for raw, _ in members)
            alias_sources.extend(mid for _, mid in members)
    for mid, s in stated_by_mid.items():
        for raw in s.get("aliases") or []:
            key = _clean(raw) if raw else ""
            if key and key != chosen:
                alias_raws.setdefault(key, []).append(raw)
                alias_sources.append(mid)

    alias_values = [_display_form(raws) for raws in alias_raws.values()]
    alias_sources = sorted(set(alias_sources), key=lambda m: order[m])
    return name_value, name_sources, alias_values, alias_sources


def _pick_phone(
    stated_by_mid: dict[str, dict[str, Any]],
    reporter_phone_by_mid: dict[str, Optional[str]],
    order: dict[str, int],
) -> tuple[Optional[str], list[str], list[dict[str, Any]]]:
    """
    Group person phones that are the same number (phones_match), skipping a
    phone that is the reporter's own number, the same rule as the hard block.
    Formatting differences are not conflicts; two numbers are.
    """
    groups: list[list[tuple[str, str]]] = []
    for mid, s in stated_by_mid.items():
        raw = s.get("person_phone")
        if not raw or is_reporter_phone(raw, reporter_phone_by_mid.get(mid)):
            continue
        for g in groups:
            if phones_match(g[0][0], raw):
                g.append((raw, mid))
                break
        else:
            groups.append([(raw, mid)])

    if not groups:
        return None, [], []

    def display(g: list[tuple[str, str]]) -> str:
        # Prefer the form with the area code.
        most_digits = max(len(normalize_phone(raw) or "") for raw, _ in g)
        return _display_form(
            [raw for raw, _ in g if len(normalize_phone(raw) or "") == most_digits]
        )

    best = max(groups, key=lambda g: (len(g), -order[g[0][1]]))
    conflict = []
    if len(groups) > 1:
        conflict = [{"value": display(g), "sources": [mid for _, mid in g]} for g in groups]
    return display(best), [mid for _, mid in best], conflict


def _contains(outer: tuple, inner: tuple) -> bool:
    """True when age range outer contains inner (None is an open bound)."""
    o_lo, o_hi = outer
    i_lo, i_hi = inner
    lo_ok = o_lo is None or (i_lo is not None and o_lo <= i_lo)
    hi_ok = o_hi is None or (i_hi is not None and i_hi <= o_hi)
    return lo_ok and hi_ok


def _age_value(age_min: Optional[int], age_max: Optional[int], age_text: Optional[str]) -> Any:
    """
    An age as contracts/examples/case.json writes it: a number when exact
    (72), otherwise the stated words with the range ("70ish (67..73)").
    """
    if age_min is not None and age_min == age_max:
        return age_min
    if age_max is None:
        rng = f"{age_min}+"
    elif age_min is None:
        rng = f"up to {age_max}"
    else:
        rng = f"{age_min}..{age_max}"
    text = (age_text or "").strip()
    return f"{text} ({rng})" if text and text != rng else rng


def _pick_age(
    stated_by_mid: dict[str, dict[str, Any]],
) -> tuple[Any, list[str], list[dict[str, Any]]]:
    """
    The narrowest stated range, cited by every mention whose range contains it
    ("70ish" supports "72"). A conflict is two ranges at least
    _AGE_CONFLICT_GAP years apart, not two ranges that overlap.
    """
    ages: list[tuple[tuple, str]] = []
    age_texts: dict[tuple, Optional[str]] = {}
    for mid, s in stated_by_mid.items():
        mn, mx = s.get("age_min"), s.get("age_max")
        if mn is not None or mx is not None:
            ages.append(((mn, mx), mid))
            age_texts.setdefault((mn, mx), s.get("age_text"))
    if not ages:
        return None, [], []

    def width(entry: tuple[tuple, str]) -> int:
        mn, mx = entry[0]
        if mn is None:
            return 999
        if mx is None:
            return 500   # open-ended but has a floor (e.g. elderly 65+)
        return mx - mn

    best_range, _ = min(ages, key=width)
    sources = [mid for rng, mid in ages if _contains(rng, best_range)]

    distinct: dict[tuple, list[str]] = {}
    for rng, mid in ages:
        distinct.setdefault(rng, []).append(mid)
    ranges = list(distinct)
    far_apart = any(
        (age_gap(*a, *b) or 0) >= _AGE_CONFLICT_GAP
        for i, a in enumerate(ranges)
        for b in ranges[i + 1:]
    )
    conflict = []
    if far_apart:
        conflict = [
            {"value": _age_value(*rng, age_texts.get(rng)), "sources": mids}
            for rng, mids in distinct.items()
        ]
    return _age_value(*best_range, age_texts.get(best_range)), sources, conflict


def _pick_address(
    stated_by_mid: dict[str, dict[str, Any]],
    order: dict[str, int],
) -> tuple[Optional[dict[str, Any]], list[str]]:
    """
    The (street, town) stated by the most mentions. A mention with the same
    street and no town supports it too. Ties go to an address with a town,
    then one with a house number, then the earliest mention.
    Never reads map_table.json: this is a vote among the reports only.
    """
    addresses = []
    for mid, s in stated_by_mid.items():
        na = normalize_address(s.get("address_text")) if s.get("address_text") else None
        if na:
            addresses.append((na, mid))
    if not addresses:
        return None, []

    with_street = [(na, mid) for na, mid in addresses if na.street_name]
    if not with_street:
        with_house = [(na, mid) for na, mid in addresses if na.house_number]
        na, mid = (with_house or addresses)[0]
        return {"text": na.raw, "street": None, "town": na.town or None}, [mid]

    def supports(na, street: str, town: str) -> bool:
        return na.street_name == street and (na.town == town or not na.town)

    def rank(key: tuple[str, str]) -> tuple:
        street, town = key
        support = [mid for na, mid in with_street if supports(na, street, town)]
        exact = [(na, mid) for na, mid in with_street if (na.street_name, na.town) == key]
        has_house = any(na.house_number for na, _ in exact)
        return (len(support), bool(town), has_house, -min(order[mid] for _, mid in exact))

    keys = {(na.street_name, na.town) for na, _ in with_street}
    street, town = max(keys, key=rank)
    exact = [(na, mid) for na, mid in with_street if (na.street_name, na.town) == (street, town)]
    rep = next((na for na, _ in exact if na.house_number), exact[0][0])
    sources = [mid for na, mid in with_street if supports(na, street, town)]
    return {"text": rep.raw, "street": street, "town": town or None}, sources
