"""
matching/tests/test_rules.py

Unit tests for each matcher improvement step (steps 1-5).
Tests are for matching/pair.py, matching/normalize.py, and matching/review.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from matching.pair import decide_pair, REVIEW_THRESHOLD, MERGE_THRESHOLD
from matching.normalize import (
    fuzzy_tokens_match,
    fuzzy_family_match,
    fuzzy_street_match,
    normalize_address,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mention(name: str, **kwargs) -> dict:
    """Build a minimal mention dict for decide_pair."""
    stated: dict = {"name": name}
    stated.update(kwargs)
    return {"stated": stated}


def _mention_with_ctx(name: str, reporter_phone: str | None = None, **kwargs) -> dict:
    """Build a mention dict that includes report_context with reporter_phone."""
    stated: dict = {"name": name}
    stated.update(kwargs)
    return {
        "stated": stated,
        "report_context": {
            "channel": "",
            "received_at": "",
            "reporter_phone": reporter_phone,
        },
    }


# ---------------------------------------------------------------------------
# Step 1: Reporter phone
# ---------------------------------------------------------------------------

class TestReporterPhone:
    def test_reporter_phone_does_not_trigger_hard_block(self):
        """
        If mention A's person_phone is actually the reporter's phone (same last-7),
        it should NOT hard-block against a mention B with a different person_phone.
        """
        # A's person_phone matches A's reporter_phone → treat as absent
        a = _mention_with_ctx(
            "Maria Garcia",
            reporter_phone="(555) 555-1234",
            person_phone="555-1234",   # same last 7 as reporter
        )
        b = _mention_with_ctx(
            "Maria Garcia",
            reporter_phone=None,
            person_phone="(555) 555-9999",  # different
        )
        result = decide_pair(a, b)
        # Should NOT be a hard block since A's phone is effectively absent
        assert not result["hard_block"], (
            "Should not hard-block when A's person_phone equals A's reporter_phone"
        )

    def test_reporter_phone_does_not_boost_same_phone_match(self):
        """
        If person_phone equals reporter_phone on both sides (coincidence),
        it should NOT give a phone-match bonus.
        """
        a = _mention_with_ctx(
            "John Smith",
            reporter_phone="555-1111",
            person_phone="555-1111",
        )
        b = _mention_with_ctx(
            "John Smith",
            reporter_phone="555-1111",
            person_phone="555-1111",
        )
        result = decide_pair(a, b)
        # Phone match bonus should NOT apply since both person_phones equal their own reporter phones
        assert not any("Same person phone" in r for r in result["reasons"]), (
            "Should not give phone-match bonus when person_phone == reporter_phone"
        )

    def test_distinct_person_phones_still_hard_block(self):
        """
        Two genuine different person phones (neither equals reporter's) still hard-block.
        """
        a = _mention_with_ctx(
            "Ana Lopez",
            reporter_phone="(555) 555-0001",
            person_phone="(555) 555-1000",
        )
        b = _mention_with_ctx(
            "Ana Lopez",
            reporter_phone="(555) 555-0002",
            person_phone="(555) 555-2000",
        )
        result = decide_pair(a, b)
        assert result["hard_block"], "Two different genuine person phones should hard-block"
        assert result["decision"] == "keep_apart"


# ---------------------------------------------------------------------------
# Step 2: Different first names
# ---------------------------------------------------------------------------

class TestDifferentFirstNames:
    def test_nathan_vs_vanessa_mendoza(self):
        """'Nathan Mendoza' vs 'Vanessa Mendoza' must end up keep_apart."""
        a = _mention("Nathan Mendoza")
        b = _mention("Vanessa Mendoza")
        result = decide_pair(a, b)
        assert result["decision"] == "keep_apart", (
            f"Nathan vs Vanessa Mendoza should be keep_apart, got {result['decision']} "
            f"(score={result['score']})"
        )
        assert not result["hard_block"]

    def test_mark_vs_tiffany_johnson_same_address(self):
        """'Mark Johnson' vs 'Tiffany Johnson' at same address must be keep_apart."""
        a = _mention("Mark Johnson", address_text="123 Main St, Springfield")
        b = _mention("Tiffany Johnson", address_text="123 Main St, Springfield")
        result = decide_pair(a, b)
        assert result["decision"] == "keep_apart", (
            f"Mark vs Tiffany Johnson should be keep_apart, got {result['decision']} "
            f"(score={result['score']})"
        )

    def test_initial_plus_family_not_penalised(self):
        """'R. Ramirez' vs 'Roberto Ramirez': initial match, no diff-first penalty."""
        a = _mention("R. Ramirez")
        b = _mention("Roberto Ramirez")
        result = decide_pair(a, b)
        # Should NOT be keep_apart due to initial match
        assert result["decision"] != "keep_apart", (
            f"R. Ramirez vs Roberto Ramirez should not be keep_apart, "
            f"got {result['decision']} (score={result['score']})"
        )

    def test_family_only_not_penalised(self):
        """
        'mr ramirez' vs 'Roberto Ramirez': family-only mention should not get
        the different-first-names penalty (only family-only match score, not negative).
        """
        a = _mention("mr ramirez")
        b = _mention("Roberto Ramirez")
        result = decide_pair(a, b)
        # Score must be >= 0 — no negative penalty from different-first logic
        assert result["score"] >= 0.0, (
            f"mr ramirez vs Roberto Ramirez should have non-negative score, "
            f"got {result['score']}"
        )
        # The name score reason should NOT mention 'different first names'
        assert not any("Different first names" in r for r in result["reasons"]), (
            f"Family-only mention should not trigger diff-first penalty, "
            f"reasons={result['reasons']}"
        )

    def test_nickname_match_not_penalised(self):
        """'Bob Smith' vs 'Robert Smith': nickname equivalence, no diff-first penalty."""
        a = _mention("Bob Smith")
        b = _mention("Robert Smith")
        result = decide_pair(a, b)
        # Nickname match; should NOT trigger different-first penalty
        assert result["decision"] != "keep_apart", (
            f"Bob vs Robert Smith should not be keep_apart, "
            f"got {result['decision']} (score={result['score']})"
        )

    def test_diff_first_score_below_review_threshold(self):
        """Score for different real first names should be below REVIEW_THRESHOLD."""
        a = _mention("Nathan Mendoza")
        b = _mention("Vanessa Mendoza")
        result = decide_pair(a, b)
        assert result["score"] < REVIEW_THRESHOLD, (
            f"Score for different real first names should be < {REVIEW_THRESHOLD}, "
            f"got {result['score']}"
        )


# ---------------------------------------------------------------------------
# Step 3: Typos
# ---------------------------------------------------------------------------

class TestFuzzyMatching:
    # --- normalize.fuzzy_tokens_match ---

    def test_fuzzy_exact_match(self):
        assert fuzzy_tokens_match("ramirez", "ramirez")

    def test_fuzzy_one_typo(self):
        assert fuzzy_tokens_match("ramirez", "ramires")

    def test_fuzzy_short_token_no_match(self):
        """Tokens shorter than 5 chars don't fuzzy-match."""
        assert not fuzzy_tokens_match("abc", "abd")

    def test_fuzzy_very_different_no_match(self):
        assert not fuzzy_tokens_match("ramirez", "johnson")

    # --- normalize.fuzzy_street_match ---

    def test_street_exact(self):
        assert fuzzy_street_match("thompson path", "thompson path")

    def test_street_typo(self):
        """'thompson path' vs 'thompsob path' — one character typo."""
        assert fuzzy_street_match("thompson path", "thompsob path")

    def test_street_abbrev_mismatch_no_fuzzy(self):
        """Different number of tokens don't match."""
        assert not fuzzy_street_match("ward brk", "ward brook cedarford")

    # --- Street suffix abbreviation expansion ---

    def test_canyon_abbrev(self):
        a = normalize_address("1242 Hanna Canyon, Mapleridge")
        b = normalize_address("1242 hanna cyn")
        assert a is not None and b is not None
        assert a.house_number == b.house_number
        assert a.street_name == b.street_name, (
            f"Canyon/cyn abbreviation: {a.street_name!r} != {b.street_name!r}"
        )

    def test_brook_abbrev(self):
        a = normalize_address("1439 Ward Brook, Mapleridge")
        b = normalize_address("1439 ward brk")
        assert a is not None and b is not None
        assert a.street_name == b.street_name, (
            f"Brook/brk abbreviation: {a.street_name!r} != {b.street_name!r}"
        )

    def test_ville_abbrev(self):
        a = normalize_address("2685 Hunter Ville, Cedarford")
        b = normalize_address("2685 hunter vl")
        assert a is not None and b is not None
        assert a.street_name == b.street_name, (
            f"Ville/vl abbreviation: {a.street_name!r} != {b.street_name!r}"
        )

    def test_turnpike_abbrev(self):
        a = normalize_address("1517 Dustin Turnpike, Birchgrove")
        b = normalize_address("1517 dustin tpke")
        assert a is not None and b is not None
        assert a.street_name == b.street_name, (
            f"Turnpike/tpke: {a.street_name!r} != {b.street_name!r}"
        )

    def test_decide_pair_fuzzy_street(self):
        """decide_pair gives fuzzy credit for a one-typo street name (5+ char token)."""
        # "thompson path" vs "thompsob path" — "thompsob" is 8 chars, one typo
        a = _mention("Helen Weaver", address_text="1288 Thompson Path, Pinehollow")
        b = _mention("Helen Weaver", address_text="1288 thompsob path")
        result = decide_pair(a, b)
        # Should get fuzzy street + house-number credit (or exact name brings to merge)
        assert any(
            "fuzzy" in r.lower() or "house number and" in r.lower()
            for r in result["reasons"]
        ), (
            f"Expected fuzzy/house-number address credit, reasons={result['reasons']}"
        )
        assert result["score"] >= MERGE_THRESHOLD, (
            f"Exact name + fuzzy address should merge, score={result['score']}"
        )


# ---------------------------------------------------------------------------
# Step 4: Two-part family names
# ---------------------------------------------------------------------------

class TestTwoPartFamilyNames:
    def test_griego_vs_griego_arellano(self):
        """'Bruno Griego' and 'Bruno Griego Arellano' must merge or be in review (not keep_apart)."""
        a = _mention("Bruno Griego")
        b = _mention("Bruno Griego Arellano")
        result = decide_pair(a, b)
        assert result["decision"] != "keep_apart", (
            f"Bruno Griego vs Bruno Griego Arellano should not be keep_apart, "
            f"got {result['decision']} (score={result['score']})"
        )

    def test_griego_vs_griego_arellano_merges(self):
        """With the same age and house number (street typo), the two-part name should merge.

        Names alone stay in review, which is the safe call. This pair is from dev-messy.
        """
        a = _mention("Bruno Griego", age_text="2", age_min=2, age_max=2,
                     address_text="2110 marcjs spurs")
        b = _mention("Bruno Griego Arellano", age_text="2", age_min=2, age_max=2,
                     address_text="2110 marcus spurs")
        result = decide_pair(a, b)
        assert result["decision"] == "merge", (
            f"Bruno Griego vs Bruno Griego Arellano should merge, "
            f"got {result['decision']} (score={result['score']})"
        )

    def test_different_first_with_compound_family(self):
        """'Elena Griego' vs 'Bruno Griego Arellano' — different first names should penalise."""
        a = _mention("Elena Griego")
        b = _mention("Bruno Griego Arellano")
        result = decide_pair(a, b)
        assert result["decision"] == "keep_apart", (
            f"Elena Griego vs Bruno Griego Arellano should be keep_apart, "
            f"got {result['decision']} (score={result['score']})"
        )


# ---------------------------------------------------------------------------
# Step 5: Review queue dedup by case pair
# ---------------------------------------------------------------------------

class TestReviewQueueDedup:
    def test_one_item_per_case_pair(self):
        """
        Multiple mention pairs from the same case pair should produce only one
        possible_match item, keeping the highest score.
        """
        from matching.review import build_review_queue

        # Two cases with two mentions each
        cases_data = {
            "cases": [
                {"case_id": "c-001", "mention_ids": ["r-001#1", "r-002#1"], "status": "missing"},
                {"case_id": "c-002", "mention_ids": ["r-003#1", "r-004#1"], "status": "missing"},
            ]
        }
        mention_index = {
            "r-001#1": {"stated": {"name": "Maria Garcia"}},
            "r-002#1": {"stated": {"name": "Maria Garcia"}},
            "r-003#1": {"stated": {"name": "Maria Garcia"}},
            "r-004#1": {"stated": {"name": "Maria Garcia"}},
        }

        # Three mention pairs all bridging c-001 and c-002
        review_pairs = [
            {"pair": ("r-001#1", "r-003#1"), "result": {"score": 0.30, "reasons": ["A"]}},
            {"pair": ("r-001#1", "r-004#1"), "result": {"score": 0.40, "reasons": ["B"]}},  # best
            {"pair": ("r-002#1", "r-003#1"), "result": {"score": 0.28, "reasons": ["C"]}},
        ]

        rq = build_review_queue(
            review_pairs=review_pairs,
            blocked_pairs=[],
            cases_data=cases_data,
            mention_index=mention_index,
            dataset="test",
        )

        pm_items = [it for it in rq["items"] if it["kind"] == "possible_match"]
        assert len(pm_items) == 1, (
            f"Expected 1 possible_match item for the case pair, got {len(pm_items)}"
        )
        assert pm_items[0]["score"] == 0.40, (
            f"Expected strongest score 0.40, got {pm_items[0]['score']}"
        )

    def test_keep_apart_only_when_names_match(self):
        """
        Hard-blocked keep_apart items appear only when the normalized names match.
        """
        from matching.review import build_review_queue

        cases_data = {
            "cases": [
                {"case_id": "c-001", "mention_ids": ["r-001#1"], "status": "missing"},
                {"case_id": "c-002", "mention_ids": ["r-002#1"], "status": "missing"},
                {"case_id": "c-003", "mention_ids": ["r-003#1"], "status": "missing"},
            ]
        }
        mention_index = {
            "r-001#1": {"stated": {"name": "Maria Garcia"}},
            "r-002#1": {"stated": {"name": "Maria Garcia"}},
            "r-003#1": {"stated": {"name": "John Smith"}},
        }

        blocked_pairs = [
            # Same name: should emit keep_apart
            {
                "pair": ("r-001#1", "r-002#1"),
                "result": {"hard_block": True, "score": 0.0, "reasons": ["Age block"]},
            },
            # Different names: should NOT emit keep_apart
            {
                "pair": ("r-001#1", "r-003#1"),
                "result": {"hard_block": True, "score": 0.0, "reasons": ["Age block"]},
            },
        ]

        rq = build_review_queue(
            review_pairs=[],
            blocked_pairs=blocked_pairs,
            cases_data=cases_data,
            mention_index=mention_index,
            dataset="test",
        )

        ka_items = [it for it in rq["items"] if it.get("hard_block")]
        assert len(ka_items) == 1, (
            f"Expected 1 keep_apart item (names match), got {len(ka_items)}"
        )
        assert set(ka_items[0]["case_ids"]) == {"c-001", "c-002"}

    def test_keeps_apart_deduped_by_case_pair(self):
        """
        Multiple hard-blocked mention pairs from the same case pair emit only one item.
        """
        from matching.review import build_review_queue

        cases_data = {
            "cases": [
                {"case_id": "c-001", "mention_ids": ["r-001#1", "r-001#2"], "status": "missing"},
                {"case_id": "c-002", "mention_ids": ["r-002#1", "r-002#2"], "status": "missing"},
            ]
        }
        mention_index = {
            "r-001#1": {"stated": {"name": "Maria Garcia"}},
            "r-001#2": {"stated": {"name": "Maria Garcia"}},
            "r-002#1": {"stated": {"name": "Maria Garcia"}},
            "r-002#2": {"stated": {"name": "Maria Garcia"}},
        }

        blocked_pairs = [
            {"pair": ("r-001#1", "r-002#1"), "result": {"score": 0.0, "reasons": ["Age block"]}},
            {"pair": ("r-001#2", "r-002#2"), "result": {"score": 0.0, "reasons": ["Age block"]}},
        ]

        rq = build_review_queue(
            review_pairs=[],
            blocked_pairs=blocked_pairs,
            cases_data=cases_data,
            mention_index=mention_index,
            dataset="test",
        )

        ka_items = [it for it in rq["items"] if it.get("hard_block")]
        assert len(ka_items) == 1, (
            f"Expected 1 keep_apart item (deduped by case pair), got {len(ka_items)}"
        )


# ---------------------------------------------------------------------------
# Review reasons read as plain ages (the dashboard shows them as written)
# ---------------------------------------------------------------------------

class TestAgeReasonText:
    def test_overlap_uses_plain_ages(self):
        r = decide_pair(
            _mention("Bobby Ramirez", age_min=67, age_max=73),
            _mention("Bobby Ramirez", age_min=72, age_max=72),
        )
        assert "Age ranges overlap (67-73 vs 72)." in r["reasons"]

    def test_one_side_unstated_says_so(self):
        r = decide_pair(
            _mention("Bobby Ramirez", age_min=65, age_max=None),
            _mention("Bobby Ramirez"),
        )
        assert "Age stated in only one report (65+ vs not stated)." in r["reasons"]
        assert not any("None" in reason for reason in r["reasons"])

    def test_hard_block_uses_plain_ages(self):
        r = decide_pair(
            _mention("Roberto Ramirez", age_min=72, age_max=72),
            _mention("Robert Ramirez Jr", age_min=40, age_max=40),
        )
        assert r["hard_block"]
        assert any("(72 vs 40)" in reason for reason in r["reasons"])


# ---------------------------------------------------------------------------
# First-name typos (#29): one typo isn't a different person
# ---------------------------------------------------------------------------

class TestFirstNameTypos:
    def test_swapped_letters_with_matching_address_merge(self):
        r = decide_pair(
            _mention("Frank Herrera", age_min=40, age_max=49, address_text="8674 Hollow Rd, Elmhaven"),
            _mention("Farnk Herrera", age_min=41, age_max=41, address_text="8674 Hollow Rd, Elmhaven"),
        )
        assert r["decision"] == "merge"
        assert any("Fuzzy first name match" in x for x in r["reasons"])

    def test_one_wrong_letter_with_the_same_phone_merges(self):
        r = decide_pair(
            _mention("Alvaro Trujillo", person_phone="317-555-0102"),
            _mention("Alvado Trujillo", person_phone="(317) 555-0102"),
        )
        assert r["decision"] == "merge"

    def test_typo_alone_is_not_enough_to_merge(self):
        r = decide_pair(_mention("Nancy Forbes", age_min=14, age_max=14), _mention("Nanxy Forbes"))
        assert r["decision"] == "review"

    @pytest.mark.parametrize("a, b", [("Mario", "Maria"), ("Diana", "Diane"), ("Paulo", "Paula")])
    def test_gendered_name_pairs_stay_different(self, a, b):
        r = decide_pair(_mention(f"{a} Garcia", address_text="22 Elm Ct"), _mention(f"{b} Garcia", address_text="22 Elm Ct"))
        assert r["decision"] != "merge"
        assert any("Different first names" in x for x in r["reasons"])

    def test_short_names_need_more_than_an_address(self):
        r = decide_pair(_mention("Jon Reed", address_text="5 Oak St"), _mention("Jan Reed", address_text="5 Oak St"))
        assert r["decision"] != "merge"

    @pytest.mark.parametrize("a, b", [("Daniel", "Daniela"), ("Juan", "Juana"), ("Gabriel", "Gabriela"), ("Adrian", "Adriana")])
    def test_an_added_final_vowel_is_a_different_person(self, a, b):
        r = decide_pair(_mention(f"{a} Ruiz", address_text="22 Elm Ct"), _mention(f"{b} Ruiz", address_text="22 Elm Ct"))
        assert r["decision"] != "merge"
        assert any("Different first names" in x for x in r["reasons"])

    @pytest.mark.parametrize("a, b", [("Mark", "Mary"), ("Eric", "Erin"), ("Jon", "Joan"), ("Tim", "Tom"), ("Sam", "Pam")])
    def test_a_household_with_short_names_stays_apart(self, a, b):
        """A couple or siblings: same family name, address, landline and similar age (Sida, #101)."""
        r = decide_pair(
            _mention(f"{a} Hale", age_min=40, age_max=49, address_text="5 Oak St, Elmhaven", person_phone="301-555-0111"),
            _mention(f"{b} Hale", age_min=42, age_max=42, address_text="5 Oak St, Elmhaven", person_phone="301-555-0111"),
        )
        assert r["decision"] != "merge"

    def test_the_penalty_shows_in_the_reasons(self):
        r = decide_pair(_mention("Robert Lee"), _mention("Thomas Lee"))
        assert any("Different first names" in x for x in r["reasons"])


# ---------------------------------------------------------------------------
# Nicknames and blocking (#29)
# ---------------------------------------------------------------------------

class TestNicknames:
    @pytest.mark.parametrize("a, b", [
        ("elizabeth", "lisa"), ("richard", "rich"), ("katherine", "kathy"), ("catherine", "kay"),
        ("francisco", "pancho"), ("patricia", "trish"), ("susan", "susie"), ("nicholas", "nicky"),
        ("christopher", "topher"), ("manuel", "manolo"), ("matthew", "matty"),
    ])
    def test_common_nicknames_match(self, a, b):
        from matching.normalize import _same_nickname_group
        assert _same_nickname_group(a, b)

    def test_a_nickname_in_two_groups_matches_both_without_chaining(self):
        from matching.normalize import _same_nickname_group
        assert _same_nickname_group("jose", "joe") and _same_nickname_group("joseph", "joe")
        assert _same_nickname_group("antonio", "tony") and _same_nickname_group("anthony", "tony")
        assert not _same_nickname_group("jose", "joseph")
        assert not _same_nickname_group("antonio", "anthony")


class TestFirstNameBlocking:
    def test_a_family_name_typo_is_still_compared(self):
        from matching.blocking import build_candidate_pairs
        ms = [
            {"mention_id": "r-1#1", "stated": {"name": "Mitchell Mendez"}},
            {"mention_id": "r-2#1", "stated": {"name": "Mitchell Menxez"}},
            {"mention_id": "r-3#1", "stated": {"name": "Danny Edwards"}},
            {"mention_id": "r-4#1", "stated": {"name": "Daniel Edwatds"}},
        ]
        pairs, _ = build_candidate_pairs(ms)
        assert ("r-1#1", "r-2#1") in pairs
        assert ("r-3#1", "r-4#1") in pairs
