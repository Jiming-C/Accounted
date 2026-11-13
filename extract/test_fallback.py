"""Tests for extract/fallback.py — hand-written strings only."""
from __future__ import annotations

import pytest

from extract.fallback import fallback_parts
from extract.schema import grounded


def _raw(text: str) -> dict:
    return {"raw_text": text, "channel": "hotline", "channel_fields": None}


# ---------------------------------------------------------------------------
# Case 1: phone flag, name, age_text, claim
# ---------------------------------------------------------------------------

_CASE1 = "Caller says Dana Whitfield, about 60, hasn't been heard from. Call 210-555-0101."


def test_case1_name():
    _, mentions, _ = fallback_parts(_raw(_CASE1))
    assert mentions[0]["name"] == "Dana Whitfield"


def test_case1_age_text():
    _, mentions, _ = fallback_parts(_raw(_CASE1))
    assert mentions[0]["age_text"] is not None
    assert "60" in mentions[0]["age_text"]


def test_case1_claim_missing():
    _, mentions, _ = fallback_parts(_raw(_CASE1))
    assert mentions[0]["claim"] == "missing"


def test_case1_phone_flag():
    _, _, flags = fallback_parts(_raw(_CASE1))
    assert "fallback_phone_unassigned" in flags


def test_case1_person_phone_none():
    _, mentions, _ = fallback_parts(_raw(_CASE1))
    assert mentions[0]["person_phone"] is None


# ---------------------------------------------------------------------------
# Case 2: found_safe
# ---------------------------------------------------------------------------

_CASE2 = "Ben Ortiz found safe at the shelter"


def test_case2_found_safe():
    _, mentions, _ = fallback_parts(_raw(_CASE2))
    assert mentions[0]["claim"] == "found_safe"


# ---------------------------------------------------------------------------
# Case 3: needs_rescue + needs wheelchair
# ---------------------------------------------------------------------------

_CASE3 = "family trapped on roof, Lena Moss uses a wheelchair"


def test_case3_needs_rescue():
    _, mentions, _ = fallback_parts(_raw(_CASE3))
    assert mentions[0]["claim"] == "needs_rescue"


def test_case3_needs_wheelchair():
    _, mentions, _ = fallback_parts(_raw(_CASE3))
    assert "wheelchair" in mentions[0]["needs"]


# ---------------------------------------------------------------------------
# Always-present flags
# ---------------------------------------------------------------------------

def test_fallback_flag_always_present():
    _, _, flags = fallback_parts(_raw(_CASE1))
    assert "fallback" in flags
    assert "fallback_reporter_guess" in flags


# ---------------------------------------------------------------------------
# Grounded: every string value is grounded in raw_text
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw_text",
    [_CASE1, _CASE2, _CASE3],
)
def test_string_values_grounded(raw_text: str):
    reporter, mentions, _ = fallback_parts(_raw(raw_text))

    # Check reporter string fields.
    for key in ("name", "phone"):
        val = reporter.get(key)
        if val is not None:
            assert grounded(val, raw_text), f"reporter.{key}={val!r} not grounded"

    # Check mention string fields.
    for mention in mentions:
        for key in ("name", "age_text", "person_phone", "address_text", "last_seen_text", "description"):
            val = mention.get(key)
            if val is not None:
                assert grounded(val, raw_text), f"mention.{key}={val!r} not grounded"
