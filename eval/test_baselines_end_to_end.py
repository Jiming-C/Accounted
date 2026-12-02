"""The baselines read extracted records the way the matcher does."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from eval.baselines import main
from eval.scoreboard import score
from extract.measure import mention_id_map

CASE_SCHEMA = json.loads(
    (Path(__file__).parents[1] / "contracts/case.schema.json").read_text()
)
SYSTEMS = ["baseline-exact-name", "baseline-fuzzy-name"]


def _mention(mention_id, name, claim="missing", needs=()):
    return {"mention_id": mention_id, "name": name, "claim": claim,
            "needs": None if needs is None else list(needs)}


def _record(report_id, received_at, *mentions):
    return {"report_id": report_id, "received_at": received_at, "mentions": list(mentions)}


RECORDS = [
    _record("r-1", "2026-07-04T10:00:00Z",
            _mention("r-1#1", "José Ortiz", needs=["insulin"]),
            _mention("r-1#2", None, needs=None)),
    _record("r-2", "2026-07-04T12:00:00Z", _mention("r-2#1", "jose ortiz", claim="found_safe")),
    _record("r-3", "2026-07-04T09:00:00Z", _mention("r-3#1", "Jose Ortis", claim=None)),
    _record("r-4", "2026-07-04T11:00:00Z", _mention("r-4#1", None), _mention("r-4#2", "  ")),
]


@pytest.fixture
def records_path(tmp_path):
    path = tmp_path / "records.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in RECORDS) + "\n")
    return path


def _run(tmp_path, records_path, system):
    # A dataset directory with nothing in it: opening answer_key.json or
    # reports.jsonl would fail, which is what the blind set needs.
    dataset = tmp_path / "blind"
    dataset.mkdir(exist_ok=True)
    out = tmp_path / f"{system}.json"
    main(["--dataset", str(dataset), "--system", system, "--mode", "end_to_end",
          "--records", str(records_path), "--out", str(out)])
    return json.loads(out.read_text())


def _groups(cases_data):
    return sorted(sorted(c["mention_ids"]) for c in cases_data["cases"])


@pytest.mark.parametrize("system", SYSTEMS)
def test_runs_without_an_answer_key_and_covers_every_extracted_mention(
    tmp_path, records_path, system
):
    cases = _run(tmp_path, records_path, system)

    jsonschema.validate(cases, CASE_SCHEMA)
    assert cases["dataset"] == "blind"
    ids = [mid for c in cases["cases"] for mid in c["mention_ids"]]
    assert sorted(ids) == sorted(m["mention_id"] for r in RECORDS for m in r["mentions"])
    assert {h["detail"] for c in cases["cases"] for h in c["history"]} == {"end_to_end baseline"}


def test_names_group_and_nameless_mentions_stay_apart(tmp_path, records_path):
    alone = [["r-1#2"], ["r-4#1"], ["r-4#2"]]
    assert _groups(_run(tmp_path, records_path, "baseline-exact-name")) == sorted(
        [["r-1#1", "r-2#1"], ["r-3#1"], *alone])
    assert _groups(_run(tmp_path, records_path, "baseline-fuzzy-name")) == sorted(
        [["r-1#1", "r-2#1", "r-3#1"], *alone])


def test_status_uses_the_records_timestamps(tmp_path, records_path):
    cases = _run(tmp_path, records_path, "baseline-exact-name")
    ortiz = next(c for c in cases["cases"] if "r-1#1" in c["mention_ids"])
    # Found safe at 12:00 is later than missing at 10:00.
    assert ortiz["status"] == "pending_confirmation"


def test_output_scores_end_to_end_with_no_dropped_mentions(tmp_path, records_path):
    key = {
        "dataset": "blind",
        "people": [{"person_id": "p", "final_status": "found_safe"}],
        "mentions": [
            {"report_id": "r-1", "n": 1, "person_id": "p", "stated": {"name": "José Ortiz"}},
            {"report_id": "r-2", "n": 1, "person_id": "p", "stated": {"name": "Jose Ortiz"}},
        ],
    }
    cases = _run(tmp_path, records_path, "baseline-exact-name")
    result = score(cases, key, "baseline-exact-name", "end_to_end",
                   mention_id_map=mention_id_map(RECORDS, key))
    assert result["wrong_merges"] == 0
    assert result["missed_duplicate_pairs"] == 0
    assert result["extraction"] == {"missed_mentions": 0, "spurious_mentions": 4}


def test_records_flag_is_end_to_end_only_and_must_exist(tmp_path, records_path, capsys):
    base = ["--dataset", str(tmp_path), "--system", "baseline-exact-name"]
    with pytest.raises(SystemExit, match="2"):
        main([*base, "--records", str(records_path)])
    assert "only applies to --mode end_to_end" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="2"):
        main([*base, "--mode", "end_to_end", "--records", str(tmp_path / "absent.jsonl")])
    assert "absent.jsonl not found" in capsys.readouterr().err
