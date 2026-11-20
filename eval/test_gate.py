"""
eval/test_gate.py

Tests for the scoreboard gate (eval/gate.py):
1. compare() blocks only when wrong merges go up, and flags changed numbers.
2. A dataset that fails to score blocks the PR.
3. The comment marks worse numbers in bold.
4. run_dataset() on the hand fixture gives a valid scoreboard.
5. eval/baseline_score.json validates against the scoreboard contract and
   only lists dev sets that exist.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from eval.gate import compare, render_comment, run_dataset

REPO = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((REPO / "contracts" / "scoreboard.schema.json").read_text())
BASELINE = json.loads((REPO / "eval" / "baseline_score.json").read_text())


def _sb(wrong=4, missed=9, f1=0.99, err=2, review=10) -> dict:
    return {
        "wrong_merges": wrong,
        "missed_duplicate_pairs": missed,
        "pairwise": {"precision": 1.0, "recall": 1.0, "f1": f1},
        "still_missing": {"predicted": 0, "true": 0, "error": err},
        "review_load": {"open_items": review, "share_of_candidate_pairs": 0.0},
    }


def test_same_numbers_pass():
    result = compare({"a": _sb()}, {"a": _sb()}, {})
    assert result["blocked"] == []
    assert result["changed"] is False
    assert "Same numbers" in render_comment(result)


def test_more_wrong_merges_block():
    result = compare({"a": _sb(wrong=4), "b": _sb()}, {"a": _sb(wrong=5), "b": _sb()}, {})
    assert len(result["blocked"]) == 1
    assert "`a`" in result["blocked"][0] and "4 → 5" in result["blocked"][0]
    comment = render_comment(result)
    assert comment.splitlines()[2].startswith("**Blocked.**")
    assert "**4 → 5**" in comment


def test_fewer_wrong_merges_pass_and_ask_for_baseline_update():
    result = compare({"a": _sb(wrong=4)}, {"a": _sb(wrong=3)}, {})
    assert result["blocked"] == []
    assert result["changed"] is True
    comment = render_comment(result)
    assert "--write-baseline" in comment
    assert "| 4 → 3 |" in comment  # better, so not bold


def test_worse_recall_does_not_block():
    result = compare({"a": _sb(missed=9, f1=0.99)}, {"a": _sb(missed=20, f1=0.95)}, {})
    assert result["blocked"] == []
    comment = render_comment(result)
    assert "**9 → 20**" in comment and "**0.99 → 0.95**" in comment


def test_still_missing_error_is_judged_by_distance_from_zero():
    result = compare({"a": _sb(err=-6)}, {"a": _sb(err=3)}, {})
    assert "| -6 → 3 |" in render_comment(result)


def test_dataset_that_fails_to_score_blocks():
    result = compare({"a": _sb(), "b": _sb()}, {"a": _sb()}, {"b": "ValueError: boom"})
    assert len(result["blocked"]) == 1 and "`b`" in result["blocked"][0]
    assert "| b | error |" in render_comment(result)


def test_baseline_change_is_called_out():
    result = compare({"a": _sb()}, {"a": _sb()}, {})
    assert "eval owners check" in render_comment(result, baseline_changed=True)


def test_run_dataset_on_hand_fixture(tmp_path):
    sb = run_dataset(REPO / "eval" / "fixtures" / "hand", tmp_path)
    jsonschema.validate(sb, SCHEMA)
    assert sb["system"] == "matcher" and sb["mode"] == "oracle"


@pytest.mark.parametrize("name", sorted(BASELINE["datasets"]))
def test_baseline_entries_are_valid_scoreboards(name):
    sb = BASELINE["datasets"][name]
    jsonschema.validate(sb, SCHEMA)
    assert sb["system"] == "matcher" and sb["mode"] == "oracle"
    assert name.startswith("dev-"), "the gate only scores dev sets"
    assert (REPO / "generator" / "data" / name / "answer_key.json").exists()


def test_compare_does_not_mutate_inputs():
    base, now = {"a": _sb()}, {"a": _sb(wrong=9)}
    before = copy.deepcopy((base, now))
    compare(base, now, {})
    assert (base, now) == before
