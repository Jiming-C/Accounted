"""
matching/tests/test_end_to_end.py

End-to-end mode reads extracted records instead of the answer key.

The records here are built from the hand fixture's stated fields, so the matcher
sees exactly what oracle mode sees and must group the mentions the same way.
The dataset folder holds only records.jsonl, which proves the mode never reads
answer_key.json or map_table.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from matching.run import run

ROOT = Path(__file__).parent.parent.parent
HAND = ROOT / "eval" / "fixtures" / "hand"


def _hand_records() -> list[dict]:
    """One report record per hand report, with the answer key's stated fields."""
    ak = json.loads((HAND / "answer_key.json").read_text())
    reports = [
        json.loads(line)
        for line in (HAND / "reports.jsonl").read_text().splitlines()
        if line.strip()
    ]
    reporters = {r["report_id"]: r["stated"] for r in ak["reporters"]}
    by_report: dict[str, list[dict]] = {}
    for m in ak["mentions"]:
        mention = {"mention_id": f"{m['report_id']}#{m['n']}", **m["stated"]}
        by_report.setdefault(m["report_id"], []).append(mention)

    records = []
    for raw in reports:
        rid = raw["report_id"]
        records.append({
            "contract_version": "1.0",
            "report_id": rid,
            "channel": raw["channel"],
            "received_at": raw["received_at"],
            "raw_text": raw["raw_text"],
            "reporter": reporters.get(rid, {"phone": None}),
            "mentions": by_report.get(rid, []),
        })
    return records


def _write_records(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def _groups(cases_file: Path) -> set[frozenset[str]]:
    cases = json.loads(cases_file.read_text())["cases"]
    return {frozenset(c["mention_ids"]) for c in cases}


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    oracle_out = tmp / "oracle"
    run(dataset_dir=HAND, mode="oracle", out_dir=oracle_out)

    # A dataset folder with no answer key and no map table.
    blind = tmp / "data" / "hand"
    blind.mkdir(parents=True)
    e2e_out = tmp / "e2e"
    records = _hand_records()
    _write_records(e2e_out / "hand" / "records.jsonl", records)
    run(dataset_dir=blind, mode="end_to_end", out_dir=e2e_out)
    return oracle_out / "hand", e2e_out / "hand", records


def test_same_cases_as_oracle_on_the_same_fields(runs):
    oracle_dir, e2e_dir, _ = runs
    assert _groups(e2e_dir / "cases.json") == _groups(oracle_dir / "cases.json")


def test_same_statuses_as_oracle(runs):
    oracle_dir, e2e_dir, _ = runs

    def statuses(d: Path) -> dict[frozenset[str], str]:
        cases = json.loads((d / "cases.json").read_text())["cases"]
        return {frozenset(c["mention_ids"]): c["status"] for c in cases}

    assert statuses(e2e_dir) == statuses(oracle_dir)


def test_every_id_resolves_to_a_record(runs):
    _, e2e_dir, records = runs
    known = {m["mention_id"] for r in records for m in r["mentions"]}
    cases = json.loads((e2e_dir / "cases.json").read_text())["cases"]
    items = json.loads((e2e_dir / "review_queue.json").read_text())["items"]

    used = {m for c in cases for m in c["mention_ids"]}
    used |= {s for c in cases for f in c["fields"].values() for s in f["sources"]}
    used |= {s for c in cases for cf in c["conflicts"] for v in cf["values"] for s in v["sources"]}
    used |= {m for it in items for m in it["mention_ids"]}
    assert used <= known
    assert {m for c in cases for m in c["mention_ids"]} == known


@pytest.mark.parametrize(
    "out_file, schema_file",
    [("cases.json", "case.schema.json"), ("review_queue.json", "review_item.schema.json")],
)
def test_output_passes_the_contract(runs, out_file, schema_file):
    import jsonschema

    _, e2e_dir, _ = runs
    schema = json.loads((ROOT / "contracts" / schema_file).read_text())
    jsonschema.validate(
        instance=json.loads((e2e_dir / out_file).read_text()),
        schema=schema,
        format_checker=jsonschema.FormatChecker(),
    )


def test_records_numbering_is_kept(tmp_path):
    """An extractor's #n may differ from the answer key's; cases use the records' IDs."""
    records = _hand_records()
    renamed = {}
    for r in records:
        for m in r["mentions"]:
            new = m["mention_id"].replace("#", "#9")
            renamed[new] = m["mention_id"]
            m["mention_id"] = new
    path = tmp_path / "records.jsonl"
    _write_records(path, records)
    run(dataset_dir=tmp_path / "hand", mode="end_to_end", out_dir=tmp_path, records_path=path)

    cases = json.loads((tmp_path / "hand" / "cases.json").read_text())["cases"]
    assert {m for c in cases for m in c["mention_ids"]} == set(renamed)


def test_missing_records_file_says_how_to_make_it(tmp_path):
    with pytest.raises(FileNotFoundError, match="extract.run"):
        run(dataset_dir=tmp_path / "hand", mode="end_to_end", out_dir=tmp_path)


def test_unknown_mode_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        run(dataset_dir=HAND, mode="guess", out_dir=tmp_path)
