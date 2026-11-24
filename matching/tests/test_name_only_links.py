"""
matching/tests/test_name_only_links.py

A link backed by the name alone (exact name, one report states an age, nothing
else) used to merge at exactly 0.50. On the dev sets it caused 15 of 17 wrong
merges: a name-only "found safe" post bridged two different people with the
same name. Such links now join cases only when none of the cases they connect
disagree (#29).
"""

from __future__ import annotations

from matching.cluster import NAME_ONLY_NOTE, cluster_mentions
from matching.pair import decide_pair


def _m(mid: str, **stated) -> dict:
    return {
        "mention_id": mid,
        "stated": stated,
        "report_context": {"channel": "", "received_at": "", "reporter_phone": None},
    }


def _run(mentions: list[dict]):
    ids = sorted(m["mention_id"] for m in mentions)
    pairs = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]
    clusters, _, review = cluster_mentions(mentions, pairs)
    return sorted(sorted(c) for c in clusters), review


TREVOR_23 = [
    _m("r-1#1", name="Trevor Barry", age_min=23, age_max=23, address_text="7958 Morris Shore, Cedarford"),
    _m("r-2#1", name="Trevor Barry", age_min=23, age_max=23, address_text="7958 Morris Shore, Cedarford"),
]
TREVOR_10 = [
    _m("r-3#1", name="Trevor Barry", age_min=10, age_max=10, address_text="2851 Ward Brook, Cedarford"),
    _m("r-4#1", name="Trevor Barry", age_min=10, age_max=10, address_text="2851 Ward Brook, Cedarford"),
]


# -- the corroborated flag ----------------------------------------------------

def test_name_and_a_one_sided_age_is_not_corroborated():
    r = decide_pair(_m("a#1", name="Ryan Ward", age_min=40, age_max=40), _m("b#1", name="Ryan Ward"))
    assert r["decision"] == "merge" and r["corroborated"] is False


def test_a_shared_town_is_not_corroboration():
    r = decide_pair(
        _m("a#1", name="Ryan Ward", address_text="Hollow Rd, Mapleridge"),
        _m("b#1", name="Ryan Ward", address_text="Main St, Mapleridge"),
    )
    assert r["corroborated"] is False


def test_phone_both_ages_or_street_corroborate():
    name = {"name": "Ryan Ward"}
    assert decide_pair(_m("a#1", **name, person_phone="202-555-0109"),
                       _m("b#1", **name, person_phone="(202) 555-0109"))["corroborated"]
    assert decide_pair(_m("a#1", **name, age_min=40, age_max=40),
                       _m("b#1", **name, age_min=38, age_max=42))["corroborated"]
    assert decide_pair(_m("a#1", **name, address_text="5875 Johnston Hollow"),
                       _m("b#1", **name, address_text="Johnston Hollow"))["corroborated"]


# -- clustering ---------------------------------------------------------------

def test_name_only_post_does_not_bridge_two_people_with_that_name():
    post = _m("r-9#1", name="Trevor Barry", claim="found_safe")
    clusters, review = _run(TREVOR_23 + TREVOR_10 + [post])
    assert clusters == [["r-1#1", "r-2#1"], ["r-3#1", "r-4#1"], ["r-9#1"]]
    flagged = {rp["pair"] for rp in review if NAME_ONLY_NOTE in rp["result"]["reasons"]}
    assert flagged == {("r-1#1", "r-9#1"), ("r-2#1", "r-9#1"), ("r-3#1", "r-9#1"), ("r-4#1", "r-9#1")}
    assert all(rp["result"]["decision"] == "review" for rp in review if rp["pair"] in flagged)


def test_name_only_post_joins_the_only_case_with_that_name():
    post = _m("r-9#1", name="Trevor Barry", claim="found_safe")
    clusters, review = _run(TREVOR_23 + [post])
    assert clusters == [["r-1#1", "r-2#1", "r-9#1"]]
    assert review == []


def test_a_post_with_a_matching_phone_still_joins_its_case():
    t23 = [_m(m["mention_id"], **m["stated"], person_phone="(269) 555-0100") for m in TREVOR_23]
    post = _m("r-9#1", name="Trevor Barry", person_phone="269-555-0100", claim="found_safe")
    clusters, _ = _run(t23 + TREVOR_10 + [post])
    assert ["r-1#1", "r-2#1", "r-9#1"] in clusters


def test_a_misspelled_street_is_not_a_disagreement():
    a = [_m("r-1#1", name="Wayne Gibson", age_min=32, age_max=32, address_text="8731 Teresa Key, Mapleridge"),
         _m("r-2#1", name="Wayne Gibson", age_min=32, age_max=32, address_text="8731 Teresa Key, Mapleridge")]
    b = [_m("r-3#1", name="Wayne Gibson", age_min=31, age_max=33, address_text="8731 teresa ky"),
         _m("r-4#1", name="Wayne Gibson", age_min=31, age_max=33, address_text="8731 teresa ky")]
    post = _m("r-9#1", name="Wayne Gibson")
    clusters, _ = _run(a + b + [post])
    assert len(clusters) == 1


def test_different_house_numbers_are_a_disagreement():
    a = [_m("r-1#1", name="Kristi Morris", address_text="5761 Teresa Key, Birchgrove")]
    b = [_m("r-2#1", name="Kristi Morris", address_text="6797 Duston Turnpike, Birchgrove")]
    assert not decide_pair(a[0], b[0])["hard_block"]   # only the house number tells them apart
    post = _m("r-9#1", name="Kristi Morris", age_min=66, age_max=66)
    clusters, _ = _run(a + b + [post])
    assert ["r-9#1"] in clusters
