"""Tests for extract/prompt.py."""
from __future__ import annotations

import json

import jsonschema
import pytest

from extract.prompt import LLM_SCHEMA, PROMPT_VERSION, _reduce_record, prompt_id, system_prompt, user_prompt
from extract.schema import CONTRACTS

_CHANNELS = ("hotline", "sheet", "social", "211")


def _load_record(channel: str) -> dict:
    path = CONTRACTS / "examples" / f"report_record_{channel}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _load_raw(channel: str) -> dict:
    path = CONTRACTS / "examples" / f"raw_report_{channel}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("channel", _CHANNELS)
def test_llm_schema_validates_reduced_record(channel: str):
    """Each example record, once reduced to LLM keys, validates against LLM_SCHEMA."""
    record = _load_record(channel)
    reduced = _reduce_record(record)
    # reduced has channel key; schema only checks reporter + mentions — validate just those.
    llm_output = {k: reduced[k] for k in ("reporter", "mentions")}
    jsonschema.validate(llm_output, LLM_SCHEMA)


def test_system_prompt_contains_all_raw_texts():
    prompt = system_prompt()
    for channel in _CHANNELS:
        raw = _load_raw(channel)
        assert raw["raw_text"] in prompt, (
            f"system_prompt missing raw_text for channel '{channel}'"
        )


def test_system_prompt_zero_examples_no_examples_section():
    prompt = system_prompt(0)
    assert "Examples:" not in prompt


def test_system_prompt_one_example_has_hotline_not_sheet():
    hotline_text = _load_raw("hotline")["raw_text"]
    sheet_text = _load_raw("sheet")["raw_text"]
    prompt = system_prompt(1)
    assert hotline_text in prompt
    assert sheet_text not in prompt


def test_user_prompt_includes_channel_and_raw_text():
    raw = _load_raw("hotline")  # channel_fields is null
    result = user_prompt(raw)
    assert f"Channel: {raw['channel']}" in result
    assert raw["raw_text"] in result


def test_user_prompt_no_fields_when_null():
    raw = _load_raw("hotline")  # channel_fields is null
    result = user_prompt(raw)
    assert "Fields:" not in result


def test_user_prompt_includes_fields_when_set():
    raw = _load_raw("sheet")  # has channel_fields
    result = user_prompt(raw)
    assert "Fields:" in result
    assert raw["raw_text"] in result


def test_system_prompt_phone_rules_and_version():
    prompt = system_prompt()
    assert "A wrong person_phone is worse than a missing one" in prompt
    assert PROMPT_VERSION == "v2"
