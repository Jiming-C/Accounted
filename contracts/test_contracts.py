"""
Validate that every example in contracts/examples/ passes its schema and
every example in contracts/examples/invalid/ fails its schema.
"""

import json
import pathlib
import re

import jsonschema
import pytest

CONTRACTS_DIR = pathlib.Path(__file__).parent
SCHEMAS_DIR = CONTRACTS_DIR
EXAMPLES_DIR = CONTRACTS_DIR / "examples"
INVALID_DIR = EXAMPLES_DIR / "invalid"


def _load_schema(name: str) -> dict:
    path = SCHEMAS_DIR / name
    with path.open() as f:
        return json.load(f)


def _load(path: pathlib.Path) -> dict:
    with path.open() as f:
        return json.load(f)


def _pick_schema(path: pathlib.Path) -> dict:
    """Return the right schema for a given example file.

    Checks the filename first, then falls back to inspecting the JSON
    content for distinguishing top-level keys.
    """
    name = path.stem.lower()
    if "raw_report" in name:
        return _load_schema("raw_report.schema.json")
    if "report_record" in name or "mention" in name:
        return _load_schema("report_record.schema.json")
    if "map_table" in name:
        return _load_schema("map_table.schema.json")
    if "case" in name:
        return _load_schema("case.schema.json")
    if "review_item" in name:
        return _load_schema("review_item.schema.json")
    if "answer_key" in name:
        return _load_schema("answer_key.schema.json")
    if "scoreboard" in name:
        return _load_schema("scoreboard.schema.json")
    if "channel" in name:
        # unknown_channel.json is a raw_report with bad channel enum
        return _load_schema("raw_report.schema.json")
    if "unknown_needs" in name:
        return _load_schema("report_record.schema.json")

    # Fall back: inspect top-level keys of the document
    instance = _load(path)
    if "cases" in instance:
        return _load_schema("case.schema.json")
    if "items" in instance:
        return _load_schema("review_item.schema.json")
    if "streets" in instance:
        return _load_schema("map_table.schema.json")
    if "people" in instance and "mentions" in instance:
        return _load_schema("answer_key.schema.json")
    if "system" in instance and "mode" in instance:
        return _load_schema("scoreboard.schema.json")
    if "mentions" in instance:
        return _load_schema("report_record.schema.json")
    if "raw_text" in instance:
        return _load_schema("raw_report.schema.json")

    raise ValueError(f"Cannot determine schema for {path.name!r}")


def _make_validator(schema: dict) -> jsonschema.Validator:
    # Use Draft202012Validator explicitly to match $schema declaration.
    cls = jsonschema.Draft202012Validator
    cls.check_schema(schema)
    return cls(schema)


# ---------------------------------------------------------------------------
# Valid examples , every file in examples/ (not in a subdirectory) must pass.
# ---------------------------------------------------------------------------

VALID_EXAMPLES = sorted(EXAMPLES_DIR.glob("*.json"))


@pytest.mark.parametrize("path", VALID_EXAMPLES, ids=[p.name for p in VALID_EXAMPLES])
def test_valid_example(path: pathlib.Path):
    schema = _pick_schema(path)
    validator = _make_validator(schema)
    instance = _load(path)
    errors = list(validator.iter_errors(instance))
    assert errors == [], "\n".join(str(e) for e in errors)


# ---------------------------------------------------------------------------
# Invalid examples , every file in examples/invalid/ must fail validation.
# ---------------------------------------------------------------------------

INVALID_EXAMPLES = sorted(INVALID_DIR.glob("*.json"))


@pytest.mark.parametrize("path", INVALID_EXAMPLES, ids=[p.name for p in INVALID_EXAMPLES])
def test_invalid_example_fails(path: pathlib.Path):
    schema = _pick_schema(path)
    validator = _make_validator(schema)
    instance = _load(path)
    errors = list(validator.iter_errors(instance))
    assert errors != [], f"{path.name} should have failed validation but passed"
