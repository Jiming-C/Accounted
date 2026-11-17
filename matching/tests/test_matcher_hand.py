"""
matching/tests/test_matcher_hand.py

Tests that run the matcher on eval/fixtures/hand and check:
  - 0 wrong merges
  - Two Maria Garcias are kept apart
  - Roberto Ramirez and Robert Ramirez Jr are kept apart
  - Thomas Reed's three mentions are merged (p-09)
  - Kevin Liu's two mentions are merged (p-11)
  - Output is valid cases.json and review_queue.json

test_hard_blocks.py is left to @Wie111.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# Allow importing from workspace root
import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from matching.run import run


FIXTURE_DIR = Path(__file__).parent.parent.parent / "eval" / "fixtures" / "hand"
OUT_DIR = Path(__file__).parent.parent.parent / "out" / "test-hand"


@pytest.fixture(scope="module")
def matcher_output():
    """Run the matcher on the hand fixture once and return (cases_data, review_queue)."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    run(dataset_dir=FIXTURE_DIR, mode="oracle", out_dir=OUT_DIR.parent)
    with open(OUT_DIR.parent / "hand" / "cases.json") as f:
        cases_data = json.load(f)
    with open(OUT_DIR.parent / "hand" / "review_queue.json") as f:
        review_queue = json.load(f)
    return cases_data, review_queue


@pytest.fixture(scope="module")
def answer_key():
    with open(FIXTURE_DIR / "answer_key.json") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Helper: build mention -> person_id index from answer key
# ---------------------------------------------------------------------------

def _mid_to_person(answer_key):
    result = {}
    for m in answer_key["mentions"]:
        mid = f"{m['report_id']}#{m['n']}"
        result[mid] = m["person_id"]
    return result


# ---------------------------------------------------------------------------
# Test: 0 wrong merges
# ---------------------------------------------------------------------------

def test_zero_wrong_merges(matcher_output, answer_key):
    """The matcher must not put two different people in the same case."""
    cases_data, _ = matcher_output
    mid_to_person = _mid_to_person(answer_key)

    wrong_merges = 0
    for case in cases_data["cases"]:
        persons = {
            mid_to_person[mid]
            for mid in case["mention_ids"]
            if mid in mid_to_person
        }
        if len(persons) >= 2:
            wrong_merges += 1
            # Print for debugging
            print(
                f"Wrong merge in case {case['case_id']}: "
                f"persons={persons}, mids={case['mention_ids']}"
            )

    assert wrong_merges == 0, f"Got {wrong_merges} wrong merge(s)"


# ---------------------------------------------------------------------------
# Test: Two Maria Garcias kept apart  (p-02 and p-03)
# ---------------------------------------------------------------------------

def test_maria_garcia_kept_apart(matcher_output, answer_key):
    """
    r-000006#1 (p-02 Maria Garcia, 34, 18 Elm Ct) and
    r-000008#1 (p-03 Maria Garcia, 71, 22 Elm Ct)
    must be in different cases.
    """
    cases_data, _ = matcher_output

    mid_p02 = "r-000006#1"
    mid_p03 = "r-000008#1"

    case_for_p02 = None
    case_for_p03 = None
    for case in cases_data["cases"]:
        if mid_p02 in case["mention_ids"]:
            case_for_p02 = case["case_id"]
        if mid_p03 in case["mention_ids"]:
            case_for_p03 = case["case_id"]

    assert case_for_p02 is not None, "Maria Garcia (p-02) has no case"
    assert case_for_p03 is not None, "Maria Garcia (p-03) has no case"
    assert case_for_p02 != case_for_p03, (
        "Two Maria Garcias are in the same case "
        f"(case_id={case_for_p02})"
    )


# ---------------------------------------------------------------------------
# Test: Roberto Ramirez (p-01) and Robert Ramirez Jr (p-08) kept apart
# ---------------------------------------------------------------------------

def test_ramirez_jr_kept_apart(matcher_output, answer_key):
    """
    p-01 Roberto Ramirez (72) and p-08 Robert Ramirez Jr (40) must be
    in different cases.  Hard block: ages 32 years apart AND different phones.
    """
    cases_data, _ = matcher_output

    # r-000001#1, r-000002#1, r-000003#1, r-000004#1 -> p-01
    # r-000005#1 -> p-08
    p01_mids = {"r-000001#1", "r-000002#1", "r-000003#1", "r-000004#1"}
    p08_mid = "r-000005#1"

    p01_case = None
    p08_case = None
    for case in cases_data["cases"]:
        mids_set = set(case["mention_ids"])
        if p01_mids & mids_set:
            p01_case = case["case_id"]
        if p08_mid in mids_set:
            p08_case = case["case_id"]

    assert p01_case is not None, "p-01 Ramirez has no case"
    assert p08_case is not None, "p-08 Ramirez Jr has no case"
    assert p01_case != p08_case, (
        "Roberto Ramirez and Robert Ramirez Jr are in the same case "
        f"(case_id={p01_case})"
    )


# ---------------------------------------------------------------------------
# Test: Thomas Reed's three mentions are merged  (p-09)
# ---------------------------------------------------------------------------

def test_thomas_reed_merged(matcher_output):
    """
    r-000015#1 (Tom Reed), r-000016#1 (Thomas Reed), r-000017#1 (Tommy Reed)
    must all be in the same case.
    """
    cases_data, _ = matcher_output

    reed_mids = {"r-000015#1", "r-000016#1", "r-000017#1"}

    case_id_set = set()
    for case in cases_data["cases"]:
        mids_set = set(case["mention_ids"])
        if reed_mids & mids_set:
            case_id_set.add(case["case_id"])

    assert len(case_id_set) == 1, (
        f"Thomas Reed's mentions are split across cases: {case_id_set}. "
        "All three mentions must be in one case."
    )

    # Check all three are in that case
    target_case_id = next(iter(case_id_set))
    target_case = next(c for c in cases_data["cases"] if c["case_id"] == target_case_id)
    for mid in reed_mids:
        assert mid in target_case["mention_ids"], (
            f"Reed mention {mid} is not in case {target_case_id}"
        )


# ---------------------------------------------------------------------------
# Test: Kevin Liu's two mentions are merged  (p-11)
# ---------------------------------------------------------------------------

def test_kevin_liu_merged(matcher_output):
    """
    r-000019#1 (Kevin Liu, (555) 555-0177) and
    r-000020#1 (K. Liu, 555-0177) must be in the same case.
    Phone normalization: 7-digit vs 10-digit comparison.
    """
    cases_data, _ = matcher_output

    liu_mids = {"r-000019#1", "r-000020#1"}

    case_id_set = set()
    for case in cases_data["cases"]:
        mids_set = set(case["mention_ids"])
        if liu_mids & mids_set:
            case_id_set.add(case["case_id"])

    assert len(case_id_set) == 1, (
        f"Kevin Liu's mentions are split across cases: {case_id_set}."
    )

    target_case_id = next(iter(case_id_set))
    target_case = next(c for c in cases_data["cases"] if c["case_id"] == target_case_id)
    for mid in liu_mids:
        assert mid in target_case["mention_ids"], (
            f"Liu mention {mid} is not in case {target_case_id}"
        )


# ---------------------------------------------------------------------------
# Test: cases.json is valid against the schema
# ---------------------------------------------------------------------------

def test_cases_json_valid(matcher_output):
    """cases.json must pass the case.schema.json contract."""
    import jsonschema

    schema_path = (
        Path(__file__).parent.parent.parent / "contracts" / "case.schema.json"
    )
    with open(schema_path) as f:
        schema = json.load(f)

    cases_data, _ = matcher_output

    # jsonschema.validate raises on failure
    jsonschema.validate(
        instance=cases_data,
        schema=schema,
        format_checker=jsonschema.FormatChecker(),
    )


# ---------------------------------------------------------------------------
# Test: review_queue.json is valid against the schema
# ---------------------------------------------------------------------------

def test_review_queue_valid(matcher_output):
    """review_queue.json must pass the review_item.schema.json contract."""
    import jsonschema

    schema_path = (
        Path(__file__).parent.parent.parent / "contracts" / "review_item.schema.json"
    )
    with open(schema_path) as f:
        schema = json.load(f)

    _, review_queue = matcher_output

    jsonschema.validate(
        instance=review_queue,
        schema=schema,
        format_checker=jsonschema.FormatChecker(),
    )


# ---------------------------------------------------------------------------
# Test: every answer-key mention is in exactly one case (oracle coverage)
# ---------------------------------------------------------------------------

def test_mention_coverage(matcher_output, answer_key):
    """Every mention from the answer key must appear in exactly one case."""
    cases_data, _ = matcher_output

    expected_mids = {
        f"{m['report_id']}#{m['n']}" for m in answer_key["mentions"]
    }

    all_predicted_mids: list[str] = []
    for case in cases_data["cases"]:
        all_predicted_mids.extend(case["mention_ids"])

    predicted_set = set(all_predicted_mids)
    duplicated = [mid for mid in predicted_set if all_predicted_mids.count(mid) > 1]
    missed = expected_mids - predicted_set
    spurious = predicted_set - expected_mids

    assert not missed, f"Missed mentions: {sorted(missed)}"
    assert not duplicated, f"Duplicate mentions: {sorted(duplicated)}"
    assert not spurious, f"Spurious mentions: {sorted(spurious)}"
