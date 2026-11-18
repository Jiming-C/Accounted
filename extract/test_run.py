"""Tests for extract/run.py"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from extract.llm import FakeClient, QuotaExceeded
from extract.measure import measure
from extract.prompt import LLM_SCHEMA, user_prompt
from extract.run import JsonlCache, cache_key, extract_dataset, extract_report
from extract.schema import age_range, validate_record

# ---------------------------------------------------------------------------
# Dataset paths
# ---------------------------------------------------------------------------

_DATASET = Path(__file__).resolve().parents[1] / "generator" / "data" / "dev-clean"
_REPORTS_PATH = _DATASET / "reports.jsonl"
_KEY_PATH = _DATASET / "answer_key.json"


def _load_reports() -> list[dict]:
    return [
        json.loads(line)
        for line in _REPORTS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ][:20]


def _load_answer_key() -> dict:
    return json.loads(_KEY_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Oracle helper
# ---------------------------------------------------------------------------

def _build_oracle_fn(answer_key: dict):
    """Return a fn(system, user, schema) -> str that reconstructs oracle JSON from the answer key."""
    # Index mentions and reporters by report_id
    mentions_by_rid: dict[str, list[dict]] = {}
    for m in answer_key.get("mentions", []):
        mentions_by_rid.setdefault(m["report_id"], []).append(m)
    for rid in mentions_by_rid:
        mentions_by_rid[rid].sort(key=lambda x: x["n"])

    reporters_by_rid: dict[str, dict] = {
        r["report_id"]: r for r in answer_key.get("reporters", [])
    }

    # Build person_id -> sex lookup
    person_truth = {p["person_id"]: p["truth"] for p in answer_key.get("people", [])}

    by_text = {r["raw_text"]: r["report_id"] for r in _REPORTS.values()}

    def oracle_fn(system: str, user: str, schema: dict) -> str:
        matched_rid: str | None = (
            by_text.get(user.split("Report:\n", 1)[1])
            if "Report:\n" in user
            else None
        )

        if matched_rid is None:
            # fallback: return empty
            return json.dumps({"reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None}, "mentions": []})

        true_mentions = mentions_by_rid.get(matched_rid, [])
        true_reporter = reporters_by_rid.get(matched_rid, {})

        rep_stated = true_reporter.get("stated", {})
        reporter = {
            "name": rep_stated.get("name"),
            "relationship": rep_stated.get("relationship", "unknown"),
            "knows_person": rep_stated.get("knows_person", False),
            "phone": rep_stated.get("phone"),
        }

        mentions_out = []
        for m in true_mentions:
            stated = m["stated"]
            pid = m["person_id"]
            pt = person_truth.get(pid, {})
            raw_sex = pt.get("sex", "unknown")
            # contracts use female/male; map just in case
            sex = raw_sex if raw_sex in ("female", "male", "unknown") else "unknown"
            mentions_out.append({
                "name": stated.get("name"),
                "aliases": [],
                "age_text": stated.get("age_text"),
                "sex": sex,
                "person_phone": stated.get("person_phone"),
                "address_text": stated.get("address_text"),
                "last_seen_text": stated.get("last_seen_text"),
                "needs": stated.get("needs", []),
                "claim": stated.get("claim", "unknown"),
                "description": None,
            })

        return json.dumps({"reporter": reporter, "mentions": mentions_out})

    return oracle_fn


# Pre-load reports as a dict keyed by report_id so the closure can find them quickly
_REPORTS: dict[str, dict] = {}
for _r in _load_reports():
    _REPORTS[_r["report_id"]] = _r


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_oracle_all_records_valid_and_llm_method() -> None:
    """With the oracle FakeClient every record validates and method is 'llm'."""
    answer_key = _load_answer_key()
    reports = _load_reports()
    oracle_fn = _build_oracle_fn(answer_key)
    fake = FakeClient(oracle_fn)
    cache = JsonlCache(None)
    records = extract_dataset(reports, fake, cache)

    for rec in records:
        errors = validate_record(rec)
        assert errors == [], f"Validation errors for {rec['report_id']}: {errors}"
        assert rec["extraction"]["method"] == "llm"


def test_oracle_measure_accuracy_1_0() -> None:
    """Oracle fake gives measure accuracy 1.0 on every field, missed=0, spurious=0."""
    answer_key = _load_answer_key()
    reports = _load_reports()
    oracle_fn = _build_oracle_fn(answer_key)
    fake = FakeClient(oracle_fn)
    cache = JsonlCache(None)
    records = extract_dataset(reports, fake, cache)

    result = measure(records, answer_key, only_records=True)

    assert result["mentions"]["missed"] == 0, f"missed={result['mentions']['missed']}"
    assert result["mentions"]["spurious"] == 0, f"spurious={result['mentions']['spurious']}"
    for field, stats in result["fields"].items():
        assert stats["accuracy"] == 1.0, f"accuracy for {field} = {stats['accuracy']}"


def test_ungrounded_name_becomes_none_and_flag() -> None:
    """A fake that returns a name not in the text: name becomes None and flag 'ungrounded:m1.name' is set."""
    reports = _load_reports()
    raw = reports[0]  # use first report

    def bad_name_fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": None, "relationship": "family", "knows_person": True, "phone": None},
            "mentions": [{
                "name": "XYZZY_NOT_IN_TEXT_12345",
                "aliases": [],
                "age_text": None,
                "sex": "unknown",
                "person_phone": None,
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })

    fake = FakeClient(bad_name_fn)
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["name"] is None
    assert "ungrounded:m1.name" in record["extraction"]["flags"]


def test_bad_json_fallback_flag_and_two_calls() -> None:
    """A fake that always returns 'not json': method is fallback, 'llm_failed' is flagged, fake.calls == 2."""
    reports = _load_reports()
    raw = reports[0]

    def bad_json_fn(system: str, user: str, schema: dict) -> str:
        return "not json"

    fake = FakeClient(bad_json_fn)
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["extraction"]["method"] == "fallback"
    assert "llm_failed" in record["extraction"]["flags"]
    assert len(fake.calls) == 2


def test_cache_calls_fake_once_across_two_runs(tmp_path: Path) -> None:
    """Running the same report twice with a JsonlCache calls the fake once; a fresh cache on the same file also hits."""
    reports = _load_reports()
    raw = reports[0]
    call_count = {"n": 0}

    def counting_fn(system: str, user: str, schema: dict) -> str:
        call_count["n"] += 1
        return json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [],
        })

    cache_path = tmp_path / "cache.jsonl"

    # First run: cache miss -> calls fake
    fake = FakeClient(counting_fn)
    cache1 = JsonlCache(cache_path)
    extract_report(raw, fake, cache1)
    assert call_count["n"] == 1

    # Second run with same cache object: cache hit -> no additional calls
    extract_report(raw, fake, cache1)
    assert call_count["n"] == 1

    # Third run with a brand-new JsonlCache on the same file: still a hit
    cache2 = JsonlCache(cache_path)
    extract_report(raw, fake, cache2)
    assert call_count["n"] == 1


def test_client_none_all_fallback() -> None:
    """With client=None every record is fallback and validates."""
    reports = _load_reports()
    cache = JsonlCache(None)
    records = extract_dataset(reports, None, cache)

    for rec in records:
        assert rec["extraction"]["method"] == "fallback"
        errors = validate_record(rec)
        assert errors == [], f"Validation errors for {rec['report_id']}: {errors}"


def test_no_mentions_flag() -> None:
    """A fake returning an empty mentions list sets the 'no_mentions' flag."""
    reports = _load_reports()
    raw = reports[0]

    def no_mentions_fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [],
        })

    fake = FakeClient(no_mentions_fn)
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert "no_mentions" in record["extraction"]["flags"]


def test_phone_both_roles_single_occurrence_cleared() -> None:
    """If person_phone == reporter.phone and the number appears once in raw_text, person_phone is cleared."""
    raw = {
        "report_id": "r-900001",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Caller, her dad, (334) 555-0123. Reporting Mia Cole, 54.",
        "channel_fields": None,
    }

    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {
                "name": None,
                "relationship": "family",
                "knows_person": True,
                "phone": "(334) 555-0123",
            },
            "mentions": [{
                "name": "Mia Cole",
                "aliases": [],
                "age_text": "54",
                "sex": "unknown",
                "person_phone": "(334) 555-0123",
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })

    fake = FakeClient(fn)
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["person_phone"] is None
    assert "phone_both_roles:m1" in record["extraction"]["flags"]


def test_phone_both_roles_repeated_occurrence_kept() -> None:
    """If person_phone == reporter.phone but the number appears twice in raw_text, person_phone is kept."""
    raw = {
        "report_id": "r-900001",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "RP=Ann Lee ph=(303) 555-0146. Ben Lee/12, her number: (303) 555-0146.",
        "channel_fields": None,
    }

    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {
                "name": "Ann Lee",
                "relationship": "family",
                "knows_person": True,
                "phone": "(303) 555-0146",
            },
            "mentions": [{
                "name": "Ben Lee",
                "aliases": [],
                "age_text": "12",
                "sex": "unknown",
                "person_phone": "(303) 555-0146",
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })

    fake = FakeClient(fn)
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["person_phone"] == "(303) 555-0146"
    assert not any(f.startswith("phone_both_roles") for f in record["extraction"]["flags"])


def test_cache_key_differs_by_n_examples() -> None:
    """cache_key with n_examples=1 must differ from n_examples=4."""
    reports = _load_reports()
    raw = reports[0]
    key1 = cache_key("fake", raw, n_examples=1)
    key4 = cache_key("fake", raw, n_examples=4)
    assert key1 != key4


def test_fake_client_n_examples_1_no_sheet_in_system_prompt() -> None:
    """With n_examples=1, the system prompt passed to the fake must not contain the sheet raw_text."""
    from extract.schema import CONTRACTS
    import json as _json

    sheet_raw = _json.loads(
        (CONTRACTS / "examples" / "raw_report_sheet.json").read_text(encoding="utf-8")
    )
    sheet_text = sheet_raw["raw_text"]

    reports = _load_reports()
    raw = reports[0]
    seen_system: list[str] = []

    def capture_fn(system: str, user: str, schema: dict) -> str:
        seen_system.append(system)
        return _json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [],
        })

    fake = FakeClient(capture_fn)
    cache = JsonlCache(None)
    extract_report(raw, fake, cache, n_examples=1)

    assert seen_system, "FakeClient was never called"
    assert sheet_text not in seen_system[0]


def test_quota_exceeded_propagates_from_extract_report() -> None:
    """A FakeClient whose fn raises QuotaExceeded makes extract_report re-raise it, not return a fallback."""
    reports = _load_reports()
    raw = reports[0]

    def quota_fn(system: str, user: str, schema: dict) -> str:
        raise QuotaExceeded("x")

    fake = FakeClient(quota_fn)
    cache = JsonlCache(None)

    with pytest.raises(QuotaExceeded):
        extract_report(raw, fake, cache)
