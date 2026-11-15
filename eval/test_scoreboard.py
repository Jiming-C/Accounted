"""
eval/test_scoreboard.py

Tests:
1. For every file in eval/fixtures/hand/predictions/, the scoreboard output
   matches eval/fixtures/hand/expected_scores.json exactly, and validates
   against contracts/scoreboard.schema.json.
2. Both baselines (exact-name, fuzzy-name) produce valid cases.json on the
   hand fixture (validates against contracts/case.schema.json).
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import jsonschema
import pytest

from eval.scoreboard import score
from eval.baselines import baseline_exact_name, baseline_fuzzy_name, case_status


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent.parent
HAND_DIR = REPO_ROOT / "eval" / "fixtures" / "hand"
PRED_DIR = HAND_DIR / "predictions"
ANSWER_KEY_PATH = HAND_DIR / "answer_key.json"
EXPECTED_PATH = HAND_DIR / "expected_scores.json"
SCOREBOARD_SCHEMA_PATH = REPO_ROOT / "contracts" / "scoreboard.schema.json"
CASE_SCHEMA_PATH = REPO_ROOT / "contracts" / "case.schema.json"


# ---------------------------------------------------------------------------
# Fixtures (pytest fixtures, not test fixtures in the data sense)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def answer_key() -> dict:
    with open(ANSWER_KEY_PATH) as f:
        return json.load(f)


@pytest.fixture(scope="module")
def expected_scores() -> dict:
    with open(EXPECTED_PATH) as f:
        return json.load(f)


@pytest.fixture(scope="module")
def scoreboard_schema() -> dict:
    with open(SCOREBOARD_SCHEMA_PATH) as f:
        return json.load(f)


@pytest.fixture(scope="module")
def case_schema() -> dict:
    with open(CASE_SCHEMA_PATH) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _score_metrics(sb: dict) -> dict:
    """Extract the subset of fields that appear in expected_scores.json."""
    return {
        "counts": sb["counts"],
        "wrong_merges": sb["wrong_merges"],
        "wrong_merge_pairs": sb["wrong_merge_pairs"],
        "missed_duplicate_pairs": sb["missed_duplicate_pairs"],
        "pairwise": sb["pairwise"],
        "bcubed": sb["bcubed"],
        "still_missing": sb["still_missing"],
    }


# ---------------------------------------------------------------------------
# Parameterised prediction tests
# ---------------------------------------------------------------------------

_PREDICTION_NAMES = [
    fname.replace(".cases.json", "")
    for fname in sorted(os.listdir(PRED_DIR))
    if fname.endswith(".cases.json")
]


@pytest.mark.parametrize("pred_name", _PREDICTION_NAMES)
def test_scoreboard_matches_expected(
    pred_name: str,
    answer_key: dict,
    expected_scores: dict,
    scoreboard_schema: dict,
) -> None:
    """Scoreboard output for each prediction must match expected_scores.json."""
    pred_path = PRED_DIR / f"{pred_name}.cases.json"
    with open(pred_path) as f:
        cases_data = json.load(f)

    sb = score(
        cases_data=cases_data,
        answer_key=answer_key,
        system="baseline-exact-name",  # system value doesn't affect metrics
        mode="oracle",
        dataset_name="hand",
    )

    # Validate against scoreboard schema
    jsonschema.validate(instance=sb, schema=scoreboard_schema)

    # Compare metrics to expected
    got = _score_metrics(sb)
    want_raw = expected_scores[pred_name]
    want = {k: want_raw[k] for k in got}

    assert got == want, (
        f"Prediction '{pred_name}' mismatch:\n"
        f"  got : {json.dumps(got, indent=2)}\n"
        f"  want: {json.dumps(want, indent=2)}"
    )


# ---------------------------------------------------------------------------
# Baseline validity tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("baseline_fn,system_name", [
    (baseline_exact_name, "baseline-exact-name"),
    (baseline_fuzzy_name, "baseline-fuzzy-name"),
])
def test_baseline_produces_valid_cases(
    baseline_fn,
    system_name: str,
    answer_key: dict,
    case_schema: dict,
) -> None:
    """Both baselines must produce a cases.json that validates against the schema."""
    cases_data = baseline_fn(answer_key)
    # Validate against case schema
    jsonschema.validate(instance=cases_data, schema=case_schema)
    # Basic sanity: every mention appears exactly once
    all_mention_ids = [
        mid
        for case in cases_data["cases"]
        for mid in case["mention_ids"]
    ]
    assert len(all_mention_ids) == len(answer_key["mentions"]), (
        f"{system_name}: expected {len(answer_key['mentions'])} mentions, "
        f"got {len(all_mention_ids)}"
    )
    assert len(set(all_mention_ids)) == len(all_mention_ids), (
        f"{system_name}: duplicate mention_ids in output"
    )


# ---------------------------------------------------------------------------
# Helpers shared by new tests
# ---------------------------------------------------------------------------

def _load_one_wrong_merge() -> dict:
    """Return a copy of the one_wrong_merge fixture (never mutate the original)."""
    with open(PRED_DIR / "one_wrong_merge.cases.json") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Mention coverage tests (oracle mode)
# ---------------------------------------------------------------------------

def test_oracle_raises_on_missed_mention(answer_key: dict) -> None:
    """Dropping a mention from one case makes oracle raise."""
    cases_data = _load_one_wrong_merge()
    # Remove p-03's mention (r-000008#1) from c-0003 — that case merges p-02 and p-03
    # In one_wrong_merge c-0003 holds r-000006#1, r-000007#1, r-000008#1
    for case in cases_data["cases"]:
        if case["case_id"] == "c-0003":
            case["mention_ids"] = [
                m for m in case["mention_ids"] if m != "r-000008#1"
            ]
            break

    with pytest.raises(ValueError, match="missed.*answer-key mention"):
        score(
            cases_data=cases_data,
            answer_key=answer_key,
            system="test",
            mode="oracle",
            dataset_name="hand",
        )


def test_oracle_raises_on_duplicate_mention(answer_key: dict) -> None:
    """Putting the same mention in two cases makes oracle raise."""
    cases_data = _load_one_wrong_merge()
    # Duplicate r-000005#1 — add it to c-0003 as well
    for case in cases_data["cases"]:
        if case["case_id"] == "c-0003":
            case["mention_ids"].append("r-000005#1")
            break

    with pytest.raises(ValueError, match="appear in more than one case"):
        score(
            cases_data=cases_data,
            answer_key=answer_key,
            system="test",
            mode="oracle",
            dataset_name="hand",
        )


def test_oracle_raises_on_unknown_mention(answer_key: dict) -> None:
    """Adding a mention ID that isn't in the answer key makes oracle raise."""
    cases_data = _load_one_wrong_merge()
    # Inject a bogus mention ID into c-0001
    for case in cases_data["cases"]:
        if case["case_id"] == "c-0001":
            case["mention_ids"].append("r-UNKNOWN#99")
            break

    with pytest.raises(ValueError, match="not in answer key"):
        score(
            cases_data=cases_data,
            answer_key=answer_key,
            system="test",
            mode="oracle",
            dataset_name="hand",
        )


def test_end_to_end_fills_missed_and_spurious(answer_key: dict) -> None:
    """In end_to_end mode, coverage gaps fill extraction fields instead of raising."""
    cases_data = _load_one_wrong_merge()
    # Drop r-000008#1 (missed) and add r-UNKNOWN#99 (spurious)
    for case in cases_data["cases"]:
        if case["case_id"] == "c-0003":
            case["mention_ids"] = [
                m for m in case["mention_ids"] if m != "r-000008#1"
            ]
            case["mention_ids"].append("r-UNKNOWN#99")
            break

    sb = score(
        cases_data=cases_data,
        answer_key=answer_key,
        system="test",
        mode="end_to_end",
        dataset_name="hand",
    )

    assert sb["extraction"] is not None
    assert "r-000008#1" in sb["extraction"]["missed_mentions"]
    assert "r-UNKNOWN#99" in sb["extraction"]["spurious_mentions"]


# ---------------------------------------------------------------------------
# Review load tests
# ---------------------------------------------------------------------------

def test_review_load_open_items_and_share() -> None:
    """2 open + 1 resolved items, candidate_pairs=40 → open_items=2, share=0.05."""
    review_queue = {
        "contract_version": "1.0",
        "dataset": "test",
        "generated_at": "2026-01-01T00:00:00Z",
        "items": [
            {
                "review_id": "rv-0001",
                "kind": "possible_match",
                "case_ids": ["c-0001", "c-0002"],
                "mention_ids": ["r-000001#1"],
                "score": 0.8,
                "reasons": ["name"],
                "hard_block": False,
                "suggested": "merge",
                "status": "open",
                "decision": None,
            },
            {
                "review_id": "rv-0002",
                "kind": "possible_match",
                "case_ids": ["c-0003", "c-0004"],
                "mention_ids": ["r-000002#1"],
                "score": 0.7,
                "reasons": ["name"],
                "hard_block": False,
                "suggested": "merge",
                "status": "open",
                "decision": None,
            },
            {
                "review_id": "rv-0003",
                "kind": "possible_match",
                "case_ids": ["c-0005", "c-0006"],
                "mention_ids": ["r-000003#1"],
                "score": 0.6,
                "reasons": ["name"],
                "hard_block": False,
                "suggested": "keep_apart",
                "status": "resolved",
                "decision": {"action": "keep_apart", "at": "2026-01-02T00:00:00Z"},
            },
        ],
    }

    with open(ANSWER_KEY_PATH) as f:
        answer_key = json.load(f)
    with open(PRED_DIR / "perfect.cases.json") as f:
        cases_data = json.load(f)

    sb = score(
        cases_data=cases_data,
        answer_key=answer_key,
        system="test",
        mode="oracle",
        review_queue=review_queue,
        dataset_name="hand",
        candidate_pairs=40,
    )

    assert sb["review_load"]["open_items"] == 2
    assert sb["review_load"]["share_of_candidate_pairs"] == 0.05


# ---------------------------------------------------------------------------
# case_status tests
# ---------------------------------------------------------------------------

def test_case_status_latest_found_safe_wins() -> None:
    """needs_rescue first, then found_safe later -> pending_confirmation."""
    mention_ids = ["m-01", "m-02"]
    claims = {"m-01": "needs_rescue", "m-02": "found_safe"}
    received_at = {
        "m-01": "2026-09-12T08:00:00-05:00",
        "m-02": "2026-09-12T16:00:00-05:00",  # later
    }
    assert case_status(mention_ids, claims, received_at) == "pending_confirmation"


def test_case_status_stale_missing_sheet_does_not_override_found_safe() -> None:
    """found_safe then a later stale missing sheet row -> missing (latest wins)."""
    mention_ids = ["m-01", "m-02"]
    claims = {"m-01": "found_safe", "m-02": "missing"}
    received_at = {
        "m-01": "2026-09-12T16:00:00-05:00",  # found_safe (earlier)
        "m-02": "2026-09-13T09:00:00-05:00",   # missing sheet row (later)
    }
    # The later claim is "missing", so latest wins -> missing
    assert case_status(mention_ids, claims, received_at) == "missing"
