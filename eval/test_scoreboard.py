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

import json
import os
from pathlib import Path

import jsonschema
import pytest

from eval.scoreboard import score
from eval.baselines import baseline_exact_name, baseline_fuzzy_name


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
