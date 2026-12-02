"""End-to-end evaluation aligns content, rather than trusting extracted IDs."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from eval.scoreboard import main, score
from extract.measure import mention_id_map


@pytest.fixture
def sample():
    key = {
        "dataset": "sample",
        "people": [
            {"person_id": "alice", "final_status": "missing"},
            {"person_id": "bob", "final_status": "missing"},
        ],
        "mentions": [
            {"report_id": "r-1", "n": 1, "person_id": "alice", "stated": {"name": "Alice"}},
            {"report_id": "r-1", "n": 2, "person_id": "bob", "stated": {"name": "Bob"}},
            {"report_id": "r-2", "n": 1, "person_id": "alice", "stated": {"name": "Alice"}},
        ],
    }
    records = [
        {"report_id": "r-1", "mentions": [
            {"mention_id": "r-1#1", "name": "Alice"},
            {"mention_id": "r-1#2", "name": "Bob"},
        ]},
        {"report_id": "r-2", "mentions": [{"mention_id": "r-2#1", "name": "Alice"}]},
    ]
    cases = {"dataset": "sample", "cases": [
        {"case_id": "a", "status": "missing", "mention_ids": ["r-1#1", "r-2#1"]},
        {"case_id": "b", "status": "missing", "mention_ids": ["r-1#2"]},
    ]}
    return key, records, cases


def evaluate(key, cases, mapping):
    return score(cases, key, "matcher", "end_to_end", mention_id_map=mapping)


def test_reordered_and_renumbered_mentions_score_identically(sample):
    key, records, cases = sample
    before = copy.deepcopy((key, records, cases))
    expected = evaluate(key, cases, mention_id_map(records, key))
    reordered = copy.deepcopy(records)
    reordered[0]["mentions"].reverse()
    for n, mention in enumerate(reordered[0]["mentions"], 1):
        mention["mention_id"] = f"r-1#{n}"
    renumbered_cases = copy.deepcopy(cases)
    renumbered_cases["cases"][0]["mention_ids"][0] = "r-1#2"
    renumbered_cases["cases"][1]["mention_ids"][0] = "r-1#1"

    result = evaluate(key, renumbered_cases, mention_id_map(reordered, key))

    assert result == expected
    assert result["pairwise"] == {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    assert result["wrong_merges"] == 0
    assert (key, records, cases) == before
    assert renumbered_cases["cases"][0]["mention_ids"][0] == "r-1#2"


def test_spurious_mentions_do_not_change_pair_or_bcubed_metrics(sample):
    key, records, cases = sample
    mapping = mention_id_map(records, key)
    expected = evaluate(key, cases, mapping)
    cases["cases"][0]["mention_ids"].append("invented#1")
    cases["cases"].append({"case_id": "spurious", "status": "missing", "mention_ids": ["invented#2"]})
    mapping.update({"invented#1": None, "invented#2": None})

    result = evaluate(key, cases, mapping)

    assert result["extraction"] == {"missed_mentions": 0, "spurious_mentions": 2}
    for field in ("wrong_merges", "wrong_merge_pairs", "missed_duplicate_pairs", "pairwise", "bcubed"):
        assert result[field] == expected[field]
    # Product counts still describe the actual matcher output, including the extra case.
    assert result["counts"]["cases"] == 3
    assert result["still_missing"]["predicted"] == 3


def test_missing_mentions_stay_in_recall_denominator_and_counts_are_integers(sample):
    key, records, cases = sample
    # The extractor never found r-2#1, so it's in neither the records nor the cases.
    records.pop()
    cases["cases"][0]["mention_ids"] = ["r-1#1", "invented#1"]
    mapping = mention_id_map(records, key)
    mapping["invented#1"] = None

    result = evaluate(key, cases, mapping)

    assert result["extraction"] == {"missed_mentions": 1, "spurious_mentions": 1}
    assert all(type(v) is int for v in result["extraction"].values())
    assert result["missed_duplicate_pairs"] == 1
    assert result["pairwise"] == {"precision": 1.0, "recall": 0.0, "f1": 0.0}
    schema = json.loads((Path(__file__).parents[1] / "contracts/scoreboard.schema.json").read_text())
    jsonschema.validate(result, schema)


def test_spurious_id_that_matches_a_gold_id_is_still_spurious(sample):
    key, _, _ = sample
    cases = {"cases": [{"status": "missing", "mention_ids": ["r-1#1", "real#1"]}]}
    result = evaluate(key, cases, {"r-1#1": None, "real#1": "r-1#2"})
    assert result["extraction"] == {"missed_mentions": 2, "spurious_mentions": 1}
    assert result["wrong_merges"] == 0
    assert result["pairwise"]["precision"] == 1.0


@pytest.mark.parametrize("problem,match", [
    ("missing", "missing.*map"),
    ("unknown", "unknown.*answer-key"),
    ("duplicate", "same answer-key"),
])
def test_invalid_alignment_maps_are_not_silently_scored(sample, problem, match):
    key, records, cases = sample
    mapping = mention_id_map(records, key)
    if problem == "missing":
        del mapping["r-1#1"]
    elif problem == "unknown":
        mapping["r-1#1"] = "r-UNKNOWN#1"
    else:
        mapping["r-1#1"] = mapping["r-1#2"]
    with pytest.raises(ValueError, match=match):
        evaluate(key, cases, mapping)


def test_leaving_a_bad_case_out_is_refused_not_scored_as_clean(sample):
    key, records, cases = sample
    mapping = mention_id_map(records, key)
    cases["cases"] = [
        {"case_id": "wrong", "status": "missing", "mention_ids": ["r-1#1", "r-1#2"]},
        {"case_id": "fine", "status": "missing", "mention_ids": ["r-2#1"]},
    ]
    assert evaluate(key, cases, mapping)["wrong_merges"] == 1

    cases["cases"].pop(0)
    with pytest.raises(ValueError, match="2 extracted mention.*no case.*r-1#1"):
        evaluate(key, cases, mapping)


def test_a_dropped_spurious_mention_is_refused_too(sample):
    key, records, cases = sample
    mapping = mention_id_map(records, key)
    mapping["invented#1"] = None
    with pytest.raises(ValueError, match="1 extracted mention.*no case.*invented#1"):
        evaluate(key, cases, mapping)


@pytest.mark.parametrize("mapping_input", ["map", "records", "default_records"])
def test_cli_uses_alignment_inputs(sample, tmp_path, monkeypatch, mapping_input):
    key, records, cases = sample
    records[0]["mentions"].reverse()
    for n, mention in enumerate(records[0]["mentions"], 1):
        mention["mention_id"] = f"r-1#{n}"
    cases["cases"][0]["mention_ids"][0] = "r-1#2"
    cases["cases"][1]["mention_ids"][0] = "r-1#1"
    dataset = tmp_path / "sample"
    dataset.mkdir()
    (dataset / "answer_key.json").write_text(json.dumps(key))
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    records_path = tmp_path / "out/sample/records.jsonl"
    records_path.parent.mkdir(parents=True)
    records_path.write_text("\n".join(json.dumps(r) for r in records))
    args = ["--dataset", str(dataset), "--cases", str(cases_path),
            "--system", "matcher", "--mode", "end_to_end"]
    if mapping_input == "map":
        map_path = tmp_path / "map.json"
        map_path.write_text(json.dumps(mention_id_map(records, key)))
        args += ["--id-map", str(map_path)]
    elif mapping_input == "records":
        args += ["--records", str(records_path)]
    monkeypatch.chdir(tmp_path)

    main(args)

    result = json.loads((tmp_path / "out/sample/scoreboard.matcher.end_to_end.json").read_text())
    assert result["wrong_merges"] == 0
    assert result["pairwise"]["f1"] == 1.0
    assert result["extraction"] == {"missed_mentions": 0, "spurious_mentions": 0}


def test_cli_requires_records_or_map_for_end_to_end(sample, tmp_path, capsys):
    key, _, cases = sample
    (tmp_path / "answer_key.json").write_text(json.dumps(key))
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    with pytest.raises(SystemExit, match="2"):
        main(["--dataset", str(tmp_path), "--cases", str(cases_path),
              "--system", "matcher", "--mode", "end_to_end",
              "--records", str(tmp_path / "absent.jsonl")])
    assert "absent.jsonl not found" in capsys.readouterr().err


def test_cli_rejects_null_id_map_instead_of_scoring_raw_ids(sample, tmp_path, capsys):
    key, _, cases = sample
    (tmp_path / "answer_key.json").write_text(json.dumps(key))
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases))
    map_path = tmp_path / "map.json"
    map_path.write_text("null")
    with pytest.raises(SystemExit, match="2"):
        main(["--dataset", str(tmp_path), "--cases", str(cases_path),
              "--system", "matcher", "--mode", "end_to_end", "--id-map", str(map_path)])
    assert "must contain a JSON object" in capsys.readouterr().err


def test_oracle_rejects_alignment_options(sample):
    key, records, cases = sample
    with pytest.raises(ValueError, match="only apply to end_to_end"):
        score(cases, key, "matcher", "oracle", mention_id_map=mention_id_map(records, key))
