"""
matching/tests/test_case_fields.py

How a case picks each field's value and which mentions it cites.
Every field cites every mention that supports it (AGENTS.md section 7), and
conflicts are real disagreements, not formatting.
"""

from __future__ import annotations

from typing import Any, Optional

from matching.cases import build_cases


def _case(*mentions: dict[str, Any], reporter_phones: Optional[dict[str, str]] = None) -> dict:
    """Build one case from mention dicts given as {"id": ..., **stated}."""
    reporter_phones = reporter_phones or {}
    index = {}
    for m in mentions:
        mid = m["id"]
        stated = {k: v for k, v in m.items() if k != "id"}
        index[mid] = {
            "mention_id": mid,
            "stated": stated,
            "report_context": {"channel": "", "received_at": "", "reporter_phone": reporter_phones.get(mid)},
        }
    mids = sorted(index)
    out = build_cases(
        clusters=[mids],
        mention_index=index,
        pair_scores={},
        claims_map={mid: "missing" for mid in mids},
        received_at_map={mid: f"2026-09-12T0{i}:00:00-05:00" for i, mid in enumerate(mids)},
        dataset="test",
    )
    return out["cases"][0]


def _conflict(case: dict, field: str) -> Optional[list]:
    for cf in case["conflicts"]:
        if cf["field"] == field:
            return cf["values"]
    return None


# -- name -------------------------------------------------------------------

def test_name_prefers_a_full_name_over_a_family_name():
    c = _case(
        {"id": "r-1#1", "name": "Weaver"},
        {"id": "r-2#1", "name": "Helen Weaver"},
        {"id": "r-3#1", "name": "weaver"},
    )
    assert c["fields"]["name"] == {"value": "Helen Weaver", "sources": ["r-2#1"]}
    assert c["fields"]["aliases"]["value"] == ["Weaver"]
    assert c["fields"]["aliases"]["sources"] == ["r-1#1", "r-3#1"]


def test_name_cites_every_spelling_of_the_same_name():
    c = _case(
        {"id": "r-1#1", "name": "roberto ramirez"},
        {"id": "r-2#1", "name": "Roberto Ramírez"},
        {"id": "r-3#1", "name": "Roberto  Ramírez"},
        {"id": "r-4#1", "name": "Bobby Ramirez"},
    )
    assert c["fields"]["name"]["value"] == "Roberto Ramírez"
    assert c["fields"]["name"]["sources"] == ["r-1#1", "r-2#1", "r-3#1"]
    assert c["fields"]["aliases"]["value"] == ["Bobby Ramirez"]


def test_stated_aliases_are_kept():
    c = _case({"id": "r-1#1", "name": "Robert Ramirez", "aliases": ["Bobby", "robert ramirez"]})
    assert c["fields"]["aliases"] == {"value": ["Bobby"], "sources": ["r-1#1"]}


def test_no_stated_name_is_null_not_blank():
    c = _case({"id": "r-1#1", "age_min": 40, "age_max": 40})
    assert c["fields"]["name"] == {"value": None, "sources": []}


# -- phone ------------------------------------------------------------------

def test_phone_formats_of_one_number_are_not_a_conflict():
    c = _case(
        {"id": "r-1#1", "person_phone": "555-0130"},
        {"id": "r-2#1", "person_phone": "(304) 555-0130"},
        {"id": "r-3#1", "person_phone": "304-555-0130"},
    )
    assert c["fields"]["person_phone"]["value"] in ("(304) 555-0130", "304-555-0130")
    assert c["fields"]["person_phone"]["sources"] == ["r-1#1", "r-2#1", "r-3#1"]
    assert _conflict(c, "person_phone") is None


def test_reporters_own_number_is_not_the_persons_phone():
    c = _case(
        {"id": "r-1#1", "person_phone": "304-555-0130"},
        {"id": "r-2#1", "person_phone": "682-555-0142"},
        reporter_phones={"r-2#1": "(682) 555-0142"},
    )
    assert c["fields"]["person_phone"] == {"value": "304-555-0130", "sources": ["r-1#1"]}
    assert _conflict(c, "person_phone") is None


def test_two_numbers_are_a_conflict():
    c = _case(
        {"id": "r-1#1", "person_phone": "304-555-0130"},
        {"id": "r-2#1", "person_phone": "304-555-0130"},
        {"id": "r-3#1", "person_phone": "304-555-0199"},
    )
    assert c["fields"]["person_phone"]["sources"] == ["r-1#1", "r-2#1"]
    assert _conflict(c, "person_phone") == [
        {"value": "304-555-0130", "sources": ["r-1#1", "r-2#1"]},
        {"value": "304-555-0199", "sources": ["r-3#1"]},
    ]


# -- age --------------------------------------------------------------------

def test_overlapping_ages_support_the_narrowest_one():
    c = _case(
        {"id": "r-1#1", "age_text": "70ish", "age_min": 67, "age_max": 73},
        {"id": "r-2#1", "age_text": "72", "age_min": 72, "age_max": 72},
        {"id": "r-3#1", "age_text": "elderly", "age_min": 65, "age_max": None},
    )
    assert c["fields"]["age"] == {"value": 72, "sources": ["r-1#1", "r-2#1", "r-3#1"]}
    assert _conflict(c, "age") is None


def test_age_range_reads_like_the_contract_example():
    """contracts/examples/case.json: 72, or "70ish (67..73)"."""
    c = _case({"id": "r-1#1", "age_text": "70ish", "age_min": 67, "age_max": 73})
    assert c["fields"]["age"]["value"] == "70ish (67..73)"
    c = _case({"id": "r-1#1", "age_text": "elderly", "age_min": 65, "age_max": None})
    assert c["fields"]["age"]["value"] == "elderly (65+)"
    c = _case({"id": "r-1#1", "age_min": 70, "age_max": 79})
    assert c["fields"]["age"]["value"] == "70..79"


def test_ages_five_years_apart_are_a_conflict():
    c = _case(
        {"id": "r-1#1", "age_text": "about 30", "age_min": 27, "age_max": 33},
        {"id": "r-2#1", "age_text": "40", "age_min": 40, "age_max": 40},
    )
    assert _conflict(c, "age") == [
        {"value": "about 30 (27..33)", "sources": ["r-1#1"]},
        {"value": 40, "sources": ["r-2#1"]},
    ]


# -- address ----------------------------------------------------------------

def test_address_is_the_one_most_reports_give():
    c = _case(
        {"id": "r-1#1", "address_text": "9 Elm Ct, Riverbend"},
        {"id": "r-2#1", "address_text": "412 Oak St, Riverbend"},
        {"id": "r-3#1", "address_text": "412 oak street, riverbend"},
        {"id": "r-4#1", "address_text": "Oak Street"},
    )
    addr = c["fields"]["address"]
    assert addr["value"]["street"] == "oak st"
    assert addr["value"]["town"] == "riverbend"
    assert addr["value"]["text"] in ("412 Oak St, Riverbend", "412 oak street, riverbend")
    assert addr["sources"] == ["r-2#1", "r-3#1", "r-4#1"]


def test_same_street_in_another_town_does_not_support_it():
    c = _case(
        {"id": "r-1#1", "address_text": "412 Oak St, Riverbend"},
        {"id": "r-2#1", "address_text": "412 Oak St, Riverbend"},
        {"id": "r-3#1", "address_text": "412 Oak St, Millbrook"},
    )
    assert c["fields"]["address"]["value"]["town"] == "riverbend"
    assert c["fields"]["address"]["sources"] == ["r-1#1", "r-2#1"]


# -- needs ------------------------------------------------------------------

def test_needs_cite_each_mention_once():
    c = _case(
        {"id": "r-1#1", "needs": ["oxygen", "walker"]},
        {"id": "r-2#1", "needs": ["oxygen"]},
        {"id": "r-3#1"},
    )
    assert c["fields"]["needs"] == {"value": ["oxygen", "walker"], "sources": ["r-1#1", "r-2#1"]}
