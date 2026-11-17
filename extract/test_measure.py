"""Tests for extract/measure.py"""
from __future__ import annotations

import pytest
from extract.measure import measure


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_record(report_id: str, mentions: list[dict], method: str = "llm") -> dict:
    """Minimal report_record dict for measure()."""
    return {
        "report_id": report_id,
        "channel": "social",
        "mentions": mentions,
        "reporter": {
            "name": None,
            "relationship": "unknown",
            "knows_person": False,
            "phone": None,
        },
        "extraction": {"method": method, "model": None, "flags": []},
    }


def _make_mention(
    name: str | None,
    age_text: str | None = None,
    age_min: int | None = None,
    age_max: int | None = None,
    person_phone: str | None = None,
    address_text: str | None = None,
    last_seen_text: str | None = None,
    needs: list[str] | None = None,
    claim: str = "missing",
) -> dict:
    return {
        "name": name,
        "age_text": age_text,
        "age_min": age_min,
        "age_max": age_max,
        "sex": "unknown",
        "person_phone": person_phone,
        "address_text": address_text,
        "last_seen_text": last_seen_text,
        "needs": needs or [],
        "claim": claim,
        "description": None,
        "aliases": [],
    }


def _make_key_mention(
    report_id: str,
    n: int,
    name: str | None,
    age_text: str | None = None,
    age_min: int | None = None,
    age_max: int | None = None,
    person_phone: str | None = None,
    address_text: str | None = None,
    last_seen_text: str | None = None,
    needs: list[str] | None = None,
    claim: str = "missing",
) -> dict:
    return {
        "report_id": report_id,
        "n": n,
        "person_id": f"p-{n:04d}",
        "stated": {
            "name": name,
            "age_text": age_text,
            "age_min": age_min,
            "age_max": age_max,
            "person_phone": person_phone,
            "address_text": address_text,
            "last_seen_text": last_seen_text,
            "needs": needs or [],
            "claim": claim,
        },
    }


def _make_answer_key(mentions: list[dict], reporters: list[dict] | None = None) -> dict:
    return {
        "contract_version": "1.0",
        "mentions": mentions,
        "reporters": reporters or [],
        "people": [],
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_perfect_record_gives_1_0_everywhere() -> None:
    """A predicted mention that exactly matches the answer key gives accuracy 1.0."""
    pred_mention = _make_mention(
        name="Alice Smith",
        age_text="45",
        age_min=45,
        age_max=45,
        person_phone="(555) 555-0100",
        address_text="1 Main St",
        last_seen_text="corner store",
        needs=["oxygen"],
        claim="missing",
    )
    record = _make_record("r-001", [pred_mention])

    true_mention = _make_key_mention(
        report_id="r-001",
        n=1,
        name="Alice Smith",
        age_text="45",
        age_min=45,
        age_max=45,
        person_phone="(555) 555-0100",
        address_text="1 Main St",
        last_seen_text="corner store",
        needs=["oxygen"],
        claim="missing",
    )
    answer_key = _make_answer_key([true_mention])
    result = measure([record], answer_key)

    assert result["mentions"]["missed"] == 0
    assert result["mentions"]["spurious"] == 0
    assert result["mentions"]["aligned"] == 1
    for field, stats in result["fields"].items():
        assert stats["accuracy"] == 1.0, f"expected 1.0 for {field}, got {stats['accuracy']}"


def test_missing_mention_increments_missed() -> None:
    """A predicted record with no mentions against a key with one mention: missed=1, spurious=0."""
    record = _make_record("r-001", [])
    true_mention = _make_key_mention("r-001", n=1, name="Bob Jones", age_text="30", age_min=30, age_max=30)
    answer_key = _make_answer_key([true_mention])
    result = measure([record], answer_key)

    assert result["mentions"]["missed"] == 1
    assert result["mentions"]["spurious"] == 0


def test_extra_mention_increments_spurious() -> None:
    """A predicted record with an extra mention against a key with no mentions: spurious=1."""
    pred_mention = _make_mention(name="Carol Lane")
    record = _make_record("r-001", [pred_mention])
    answer_key = _make_answer_key([])  # no mentions in key for this report
    # We need the report_id to exist in the key; add it via a reporter entry
    answer_key["reporters"] = [{"report_id": "r-001", "stated": {"name": None, "relationship": "unknown", "knows_person": False, "phone": None}}]
    result = measure([record], answer_key)

    assert result["mentions"]["spurious"] == 1
    assert result["mentions"]["missed"] == 0


def test_mentions_align_by_name_regardless_of_order() -> None:
    """Predicted mentions in swapped order still align correctly by name."""
    pred_mention_a = _make_mention(name="Alice", person_phone="(555) 555-0001", claim="missing")
    pred_mention_b = _make_mention(name="Bob", person_phone="(555) 555-0002", claim="missing")
    record = _make_record("r-001", [pred_mention_b, pred_mention_a])  # swapped

    true_a = _make_key_mention("r-001", n=1, name="Alice", person_phone="(555) 555-0001", claim="missing")
    true_b = _make_key_mention("r-001", n=2, name="Bob", person_phone="(555) 555-0002", claim="missing")
    answer_key = _make_answer_key([true_a, true_b])
    result = measure([record], answer_key)

    assert result["mentions"]["missed"] == 0
    assert result["mentions"]["spurious"] == 0
    assert result["mentions"]["aligned"] == 2
    # Both name matches should be correct
    assert result["fields"]["name"]["accuracy"] == 1.0


def test_age_range_overlap_age_correct_age_text_wrong() -> None:
    """'about 70' (67-73) vs true '70ish' (67-73): age correct, age_text wrong."""
    pred_mention = _make_mention(name="X", age_text="about 70", age_min=67, age_max=73, claim="missing")
    record = _make_record("r-001", [pred_mention])

    true_mention = _make_key_mention(
        "r-001", n=1, name="X",
        age_text="70ish", age_min=67, age_max=73,
        claim="missing",
    )
    answer_key = _make_answer_key([true_mention])
    result = measure([record], answer_key)

    assert result["fields"]["age"]["accuracy"] == 1.0, "age range matches so age should be correct"
    assert result["fields"]["age_text"]["accuracy"] == 0.0, "age_text strings differ"


def test_only_records_true_no_missed_for_absent_report() -> None:
    """With only_records=True, a key report with no record is not counted as missed."""
    # one record (r-001) and answer key has r-001 and r-002
    pred_mention = _make_mention(name="Alice", claim="missing")
    record = _make_record("r-001", [pred_mention])

    true_a = _make_key_mention("r-001", n=1, name="Alice", claim="missing")
    true_b = _make_key_mention("r-002", n=1, name="Bob", claim="missing")
    answer_key = _make_answer_key([true_a, true_b])

    result_or = measure([record], answer_key, only_records=True)
    assert result_or["mentions"]["missed"] == 0
    assert result_or["reports_without_record"] == 1

    # Default: the second report's mention counts as missed
    result_default = measure([record], answer_key, only_records=False)
    assert result_default["mentions"]["missed"] == 1
    assert result_default["reports_without_record"] == 1


def test_reports_without_record_always_in_result() -> None:
    """reports_without_record appears in result for both modes."""
    record = _make_record("r-001", [_make_mention(name="X", claim="missing")])
    true_m = _make_key_mention("r-001", n=1, name="X", claim="missing")
    answer_key = _make_answer_key([true_m])

    result = measure([record], answer_key)
    assert "reports_without_record" in result
    assert result["reports_without_record"] == 0


def test_reporter_knows_person_false_counts_in_recall_nonnull() -> None:
    """knows_person=False is a real answer and must appear in recall_nonnull."""
    pred_mention = _make_mention(name="X", claim="missing")
    record = _make_record("r-001", [pred_mention])
    # The _make_record helper already sets knows_person=False in reporter.
    # The answer key reporter also has knows_person=False.
    true_m = _make_key_mention("r-001", n=1, name="X", claim="missing")
    answer_key = _make_answer_key([true_m])
    answer_key["reporters"] = [
        {
            "report_id": "r-001",
            "stated": {
                "name": None,
                "relationship": "unknown",
                "knows_person": False,
                "phone": None,
            },
        }
    ]

    result = measure([record], answer_key)
    kp = result["reporter"]["knows_person"]
    assert kp["n"] == 1, f"expected n==1, got {kp['n']}"
    assert kp["recall_nonnull"] == 1.0, f"expected recall_nonnull==1.0, got {kp['recall_nonnull']}"


# ---------------------------------------------------------------------------
# Contained-metric tests
# ---------------------------------------------------------------------------

def test_contained_name_weaver_girl() -> None:
    """True name 'Weaver', predicted 'the Weaver girl': recall_nonnull 0.0, contained_nonnull 1.0."""
    pred = _make_mention(name="the Weaver girl", claim="missing")
    record = _make_record("r-c01", [pred])
    true_m = _make_key_mention("r-c01", n=1, name="Weaver", claim="missing")
    answer_key = _make_answer_key([true_m])
    result = measure([record], answer_key)

    name_stats = result["fields"]["name"]
    assert name_stats["recall_nonnull"] == 0.0, f"expected 0.0 got {name_stats['recall_nonnull']}"
    assert name_stats["contained_nonnull"] == 1.0, f"expected 1.0 got {name_stats['contained_nonnull']}"


def test_contained_last_seen_substring() -> None:
    """True last_seen 'last seen at school, X High School', predicted 'school, X High School': contained 1.0."""
    pred = _make_mention(name="X", last_seen_text="school, X High School", claim="missing")
    record = _make_record("r-c02", [pred])
    true_m = _make_key_mention("r-c02", n=1, name="X", last_seen_text="last seen at school, X High School", claim="missing")
    answer_key = _make_answer_key([true_m])
    result = measure([record], answer_key)

    ls_stats = result["fields"]["last_seen_text"]
    assert ls_stats["contained_nonnull"] == 1.0, f"expected 1.0 got {ls_stats['contained_nonnull']}"


def test_contained_address_no_overlap() -> None:
    """True address '12 Oak St', predicted '99 Elm Rd': contained 0.0."""
    pred = _make_mention(name="X", address_text="99 Elm Rd", claim="missing")
    record = _make_record("r-c03", [pred])
    true_m = _make_key_mention("r-c03", n=1, name="X", address_text="12 Oak St", claim="missing")
    answer_key = _make_answer_key([true_m])
    result = measure([record], answer_key)

    addr_stats = result["fields"]["address_text"]
    assert addr_stats["contained_nonnull"] == 0.0, f"expected 0.0 got {addr_stats['contained_nonnull']}"


def test_align_contains_prefers_containing_name() -> None:
    """align pairs 'the Carrera boy' with 'Carrera' over a different name in the other slot."""
    # Two true: "Carrera" and "Smith". Two predicted: "Smith" and "the Carrera boy" (swapped).
    pred_a = _make_mention(name="Smith", claim="missing")
    pred_b = _make_mention(name="the Carrera boy", claim="missing")
    record = _make_record("r-c04", [pred_a, pred_b])  # pred index 0=Smith, 1=Carrera boy

    true_carrera = _make_key_mention("r-c04", n=1, name="Carrera", claim="missing")
    true_smith = _make_key_mention("r-c04", n=2, name="Smith", claim="missing")
    answer_key = _make_answer_key([true_carrera, true_smith])
    result = measure([record], answer_key)

    # Both should be aligned, not missed or spurious
    assert result["mentions"]["aligned"] == 2
    assert result["mentions"]["missed"] == 0
    assert result["mentions"]["spurious"] == 0


def test_contained_nonnull_none_for_non_contained_fields() -> None:
    """contained_nonnull is None for age, needs, and claim (not in CONTAINED_FIELDS)."""
    pred = _make_mention(name="X", age_text="30", age_min=30, age_max=30, needs=["food"], claim="missing")
    record = _make_record("r-c05", [pred])
    true_m = _make_key_mention("r-c05", n=1, name="X", age_text="30", age_min=30, age_max=30, needs=["food"], claim="missing")
    answer_key = _make_answer_key([true_m])
    result = measure([record], answer_key)

    for field in ("age", "needs", "claim"):
        stats = result["fields"][field]
        assert stats.get("contained_nonnull") is None, (
            f"expected contained_nonnull=None for {field}, got {stats.get('contained_nonnull')}"
        )
