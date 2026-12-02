"""
matching/tests/test_review_suggestion.py

Which button a review card highlights (#129). Every undecided pair used to say
"merge", and on the dev sets most of those were two different people. A card
now suggests a merge only when the whole name matches and nothing known about
the two cases disagrees. Everything else suggests keep apart.
"""

from __future__ import annotations

import pytest

from matching.cluster import NAME_ONLY_NOTE, cluster_mentions
from matching.review import build_review_queue

HOME = "8121 Tyler View, Cedarford"
PHONE = "(304) 555-0130"


def _m(mid: str, **stated) -> dict:
    return {
        "mention_id": mid,
        "stated": stated,
        "report_context": {"channel": "", "received_at": "", "reporter_phone": None},
    }


def _cards(*mentions: dict) -> list[dict]:
    """Cluster the mentions and return the cards that aren't hard blocks."""
    ids = sorted(m["mention_id"] for m in mentions)
    pairs = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]
    clusters, blocked, review = cluster_mentions(list(mentions), pairs)
    queue = build_review_queue(
        review_pairs=review,
        blocked_pairs=blocked,
        cases_data={"cases": [
            {"case_id": f"c-{i}", "mention_ids": sorted(c), "status": "missing"}
            for i, c in enumerate(sorted(sorted(c) for c in clusters))
        ]},
        mention_index={m["mention_id"]: m for m in mentions},
        dataset="test",
    )
    return [it for it in queue["items"] if not it["hard_block"]]


@pytest.mark.parametrize("a, b", [
    ({"name": "Helen Weaver"}, {"name": "Helen Weaver"}),
    ({"name": "Roberto Ramirez", "age_min": 72, "age_max": 72}, {"name": "Bobby Ramirez"}),
    ({"name": "Emiliano Malave", "age_min": 34, "age_max": 34}, {"name": "Emiliano Mapave"}),
], ids=["exact", "nickname", "typo"])
def test_a_full_name_match_suggests_a_merge(a, b):
    (card,) = _cards(_m("r-1#1", **a), _m("r-2#1", **b))
    assert card["suggested"] == "merge"


@pytest.mark.parametrize("a, b", [
    ({"name": "Mr. Weaver"}, {"name": "Helen Weaver", "age_min": 17, "age_max": 17}),
    ({"name": "Mr. Weaver", "address_text": HOME}, {"name": "Helen Weaver", "address_text": HOME}),
    ({"name": "Devin Weaver", "address_text": HOME, "person_phone": PHONE, "age_min": 3, "age_max": 3},
     {"name": "Helen Weaver", "address_text": HOME, "person_phone": PHONE}),
    ({"name": "Peter Weaver Sr.", "address_text": HOME, "age_min": 60, "age_max": 60},
     {"name": "Peter Weaver Jr.", "address_text": HOME}),
], ids=["family name", "family name, same home", "two first names, same home and phone", "Sr. and Jr."])
def test_a_shared_family_name_home_or_phone_suggests_keep_apart(a, b):
    (card,) = _cards(_m("r-1#1", **a), _m("r-2#1", **b))
    assert card["suggested"] == "keep_apart"


def test_ages_that_disagree_suggest_keep_apart():
    """23 and 10 are under the 15-year hard block, but still not one person."""
    (card,) = _cards(
        _m("r-1#1", name="Trevor Barry", age_min=23, age_max=23),
        _m("r-2#1", name="Trevor Barry", age_min=10, age_max=10),
    )
    assert card["suggested"] == "keep_apart"


def test_a_bare_name_that_fits_two_cases_suggests_keep_apart_for_both():
    cards = _cards(
        _m("r-1#1", name="Trevor Barry", age_min=23, age_max=23),
        _m("r-2#1", name="Trevor Barry", age_min=10, age_max=10),
        _m("r-9#1", name="Trevor Barry"),
    )
    bare = [c for c in cards if NAME_ONLY_NOTE in c["reasons"]]
    assert len(bare) == 2
    assert all(c["suggested"] == "keep_apart" for c in bare)


def test_a_hard_block_between_the_cases_overrules_a_matching_pair():
    """The card shows the best pair, but another pair has two different phones."""
    result = {"decision": "review", "hard_block": False, "score": 0.45,
              "reasons": ["Exact name match."], "suggest_merge": True}
    kwargs = dict(
        review_pairs=[{"pair": ("r-1#1", "r-3#1"), "result": result}],
        cases_data={"cases": [
            {"case_id": "c-1", "mention_ids": ["r-1#1", "r-2#1"], "status": "missing"},
            {"case_id": "c-2", "mention_ids": ["r-3#1"], "status": "missing"},
        ]},
        mention_index={},
        dataset="test",
    )
    block = {"pair": ("r-2#1", "r-3#1"), "result": {"hard_block": True, "score": 0.0, "reasons": ["Phones"]}}

    assert build_review_queue(blocked_pairs=[], **kwargs)["items"][0]["suggested"] == "merge"
    assert build_review_queue(blocked_pairs=[block], **kwargs)["items"][0]["suggested"] == "keep_apart"
