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


def _make_phone_fn(reporter_phone: str, person_phone: str, name: str = "Mia Cole", age_text: str = "54"):
    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {
                "name": None,
                "relationship": "family",
                "knows_person": True,
                "phone": reporter_phone,
            },
            "mentions": [{
                "name": name,
                "aliases": [],
                "age_text": age_text,
                "sex": "unknown",
                "person_phone": person_phone,
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })
    return fn


def test_phone_both_roles_reporter_cue() -> None:
    """'Caller' cue before phone → owner=reporter, person_phone cleared, flag ...:reporter."""
    raw = {
        "report_id": "r-900001",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Caller, her dad, (334) 555-0123. Reporting Mia Cole, 54.",
        "channel_fields": None,
    }
    fake = FakeClient(_make_phone_fn("(334) 555-0123", "(334) 555-0123"))
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["person_phone"] is None
    assert "phone_both_roles:m1:reporter" in record["extraction"]["flags"]


def test_phone_both_roles_person_cue() -> None:
    """'phone:' cue before the number → owner=person, reporter.phone cleared, person_phone kept."""
    raw = {
        "report_id": "r-900002",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Name: Jose Durham\nPhone: (310) 555-0164\nStatus: missing",
        "channel_fields": None,
    }
    fake = FakeClient(_make_phone_fn("(310) 555-0164", "(310) 555-0164", name="Jose Durham", age_text=None))
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["person_phone"] == "(310) 555-0164"
    assert record["reporter"]["phone"] is None
    assert "phone_both_roles:m1:person" in record["extraction"]["flags"]


def test_phone_both_roles_unclear_cue() -> None:
    """No recognisable cue near the phone → owner=unclear, person_phone cleared, flag ...:unclear."""
    raw = {
        "report_id": "r-900003",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Mia Cole, 54, needs help (334) 555-0123",
        "channel_fields": None,
    }
    fake = FakeClient(_make_phone_fn("(334) 555-0123", "(334) 555-0123"))
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["person_phone"] is None
    assert "phone_both_roles:m1:unclear" in record["extraction"]["flags"]


def test_phone_both_roles_repeated_occurrence_kept() -> None:
    """Phone written twice in raw_text → guard skipped, both fields kept, no flag."""
    raw = {
        "report_id": "r-900004",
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


def test_needs_ungrounded_dropped_and_flagged() -> None:
    """LLM returns needs=['walker','insulin'] for text with 'walker' only → insulin dropped, flag set."""
    raw = {
        "report_id": "r-900005",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Mia Cole uses a walker.",
        "channel_fields": None,
    }

    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [{
                "name": "Mia Cole",
                "aliases": [],
                "age_text": None,
                "sex": "unknown",
                "person_phone": None,
                "address_text": None,
                "last_seen_text": None,
                "needs": ["walker", "insulin"],
                "claim": "missing",
                "description": None,
            }],
        })

    fake = FakeClient(fn)
    cache = JsonlCache(None)
    record = extract_report(raw, fake, cache)

    assert record["mentions"][0]["needs"] == ["walker"]
    assert "ungrounded:m1.needs" in record["extraction"]["flags"]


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


# ---------------------------------------------------------------------------
# Normalization tests (empty-string → None)
# ---------------------------------------------------------------------------

_RAW_MIA = {
    "report_id": "r-norm-001",
    "channel": "hotline",
    "received_at": "2026-09-12T05:30:00-05:00",
    "raw_text": "Mia Cole, 54, missing.",
    "channel_fields": None,
}


def test_norm_empty_string_phone_and_address_become_none() -> None:
    """LLM returns person_phone='' and address_text='   ' → both become None, record validates, no ungrounded flag for them."""

    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [{
                "name": "Mia Cole",
                "aliases": [],
                "age_text": "54",
                "sex": "unknown",
                "person_phone": "",
                "address_text": "   ",
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })

    record = extract_report(_RAW_MIA, FakeClient(fn), JsonlCache(None))

    assert record["mentions"][0]["person_phone"] is None
    assert record["mentions"][0]["address_text"] is None
    errors = validate_record(record)
    assert errors == [], f"Validation errors: {errors}"
    flags = record["extraction"]["flags"]
    assert not any(f.startswith("ungrounded:m1.person_phone") for f in flags)
    assert not any(f.startswith("ungrounded:m1.address_text") for f in flags)


def test_norm_empty_reporter_name_becomes_none() -> None:
    """LLM returns reporter name='' → becomes None."""

    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": "", "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [{
                "name": "Mia Cole",
                "aliases": [],
                "age_text": "54",
                "sex": "unknown",
                "person_phone": None,
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })

    record = extract_report(_RAW_MIA, FakeClient(fn), JsonlCache(None))

    assert record["reporter"]["name"] is None


def test_norm_empty_alias_dropped() -> None:
    """LLM returns aliases=['', 'Mia'] → empty string dropped, result is ['Mia']."""

    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [{
                "name": "Mia Cole",
                "aliases": ["", "Mia"],
                "age_text": "54",
                "sex": "unknown",
                "person_phone": None,
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })

    record = extract_report(_RAW_MIA, FakeClient(fn), JsonlCache(None))

    assert record["mentions"][0]["aliases"] == ["Mia"]


# ---------------------------------------------------------------------------
# issue #108: "boy/girl" name normalization (step 2b)
# ---------------------------------------------------------------------------

_RAW_BOY_GIRL = {
    "report_id": "r-bg-001",
    "channel": "hotline",
    "received_at": "2026-09-12T05:30:00-05:00",
    "raw_text": "Have you seen the Palmer boy? Also Ana's Herrera girl was with him.",
    "channel_fields": None,
}


def _bg_fn(name: str, sex: str):
    """Return a FakeClient fn that yields one mention with the given name and sex."""
    def fn(system: str, user: str, schema: dict) -> str:
        return json.dumps({
            "reporter": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None},
            "mentions": [{
                "name": name,
                "aliases": [],
                "age_text": None,
                "sex": sex,
                "person_phone": None,
                "address_text": None,
                "last_seen_text": None,
                "needs": [],
                "claim": "missing",
                "description": None,
            }],
        })
    return fn


def test_boy_girl_the_palmer_boy_sex_unknown() -> None:
    """'the Palmer boy' with sex 'unknown' → name 'Palmer', sex 'male'."""
    record = extract_report(_RAW_BOY_GIRL, FakeClient(_bg_fn("the Palmer boy", "unknown")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "Palmer"
    assert m["sex"] == "male"
    assert not any("ungrounded" in f for f in record["extraction"]["flags"])


def test_boy_girl_herrera_girl_sex_female() -> None:
    """'Herrera girl' with sex already 'female' → name 'Herrera', sex stays 'female'."""
    record = extract_report(_RAW_BOY_GIRL, FakeClient(_bg_fn("Herrera girl", "female")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "Herrera"
    assert m["sex"] == "female"
    assert not any("ungrounded" in f for f in record["extraction"]["flags"])


def test_boy_girl_capital_the_palmer_boy() -> None:
    """'The Palmer Boy' (capitals) → name 'Palmer'."""
    record = extract_report(_RAW_BOY_GIRL, FakeClient(_bg_fn("The Palmer Boy", "unknown")), JsonlCache(None))
    assert record["mentions"][0]["name"] == "Palmer"


def test_boy_girl_no_the_palmer_boy_sex_male() -> None:
    """'Palmer boy' with sex 'male' → name 'Palmer', sex stays 'male'."""
    record = extract_report(_RAW_BOY_GIRL, FakeClient(_bg_fn("Palmer boy", "male")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "Palmer"
    assert m["sex"] == "male"


def test_boy_girl_the_palmer_kids_unchanged() -> None:
    """'the Palmer kids' does not match the pattern → not rewritten by the boy/girl rule."""
    _raw = {
        "report_id": "r-bg-kids",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Has anyone seen the Palmer kids?",
        "channel_fields": None,
    }
    record = extract_report(_raw, FakeClient(_bg_fn("the Palmer kids", "unknown")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "the Palmer kids"
    assert m["sex"] == "unknown"
    assert not any("ungrounded" in f for f in record["extraction"]["flags"])


def test_boy_girl_the_herrera_girl_sex_unknown() -> None:
    """'the Herrera girl' with sex 'unknown' → name 'Herrera', sex 'female'."""
    record = extract_report(_RAW_BOY_GIRL, FakeClient(_bg_fn("the Herrera girl", "unknown")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "Herrera"
    assert m["sex"] == "female"


def test_boy_girl_the_palmer_boy_sex_female_unchanged() -> None:
    """'the Palmer boy' with sex 'female' → name 'Palmer', sex stays 'female' (not overwritten)."""
    record = extract_report(_RAW_BOY_GIRL, FakeClient(_bg_fn("the Palmer boy", "female")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "Palmer"
    assert m["sex"] == "female"


def test_boy_girl_bare_the_boy_unchanged() -> None:
    """'the boy' and 'a boy' are not rewritten because captured word is an article."""
    _raw = {
        "report_id": "r-bg-bare",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Have you seen the boy or a boy near the park?",
        "channel_fields": None,
    }
    for bare_name in ("the boy", "a boy"):
        record = extract_report(_raw, FakeClient(_bg_fn(bare_name, "unknown")), JsonlCache(None))
        assert record["mentions"][0]["name"] == bare_name, f"expected unchanged for {bare_name!r}"


def test_boy_girl_pena_unicode() -> None:
    """'the Peña boy' → name 'Peña' (accented name must be captured)."""
    _raw = {
        "report_id": "r-bg-pena",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Looking for the Peña boy last seen Monday.",
        "channel_fields": None,
    }
    record = extract_report(_raw, FakeClient(_bg_fn("the Peña boy", "unknown")), JsonlCache(None))
    assert record["mentions"][0]["name"] == "Peña"


def test_boy_girl_grounding_uses_rewritten_name() -> None:
    """Grounding sees the rewritten name: raw contains 'Palmer boy'; model returns 'the Palmer boy'
    → name becomes 'Palmer' and no ungrounded flag is set."""
    _raw = {
        "report_id": "r-bg-ground",
        "channel": "hotline",
        "received_at": "2026-09-12T05:30:00-05:00",
        "raw_text": "Palmer boy, 9, missing near the creek.",
        "channel_fields": None,
    }
    record = extract_report(_raw, FakeClient(_bg_fn("the Palmer boy", "unknown")), JsonlCache(None))
    m = record["mentions"][0]
    assert m["name"] == "Palmer"
    assert not any("ungrounded" in f for f in record["extraction"]["flags"])
