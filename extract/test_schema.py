import json
from pathlib import Path

import pytest

from extract.schema import age_range, grounded, map_needs, validate_record

# ---------------------------------------------------------------------------
# age_range
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("72",        (72, 72)),
    ("71 años",   (71, 71)),
    ("70ish",     (67, 73)),
    ("about 40",  (37, 43)),
    ("around 5",  (2, 8)),
    ("70s",       (70, 79)),
    ("thirties",  (30, 39)),
    ("elderly",   (65, None)),
    ("teen",      (13, 19)),
    ("fifteen",   (None, None)),
    ("baby",      (None, None)),
    (None,        (None, None)),
])
def test_age_range(text, expected):
    assert age_range(text) == expected


# ---------------------------------------------------------------------------
# map_needs
# ---------------------------------------------------------------------------

def test_map_needs_english():
    result = map_needs(["Uses a walker", "insulin-dependent diabetic"])
    assert result == ["insulin", "walker"]


def test_map_needs_spanish():
    result = map_needs(["vive sola", "usa silla de ruedas"])
    assert result == ["wheelchair", "lives_alone"]


def test_map_needs_empty():
    assert map_needs([]) == []


# ---------------------------------------------------------------------------
# grounded
# ---------------------------------------------------------------------------

def test_grounded_case_insensitive_match():
    assert grounded("412 oak st", "lives at 412 Oak St now") is True


def test_grounded_no_match():
    assert grounded("412 Oak Street", "412 oak st") is False


def test_grounded_empty_value():
    assert grounded("", "x") is False


# ---------------------------------------------------------------------------
# validate_record + age_range consistency against contract examples
# ---------------------------------------------------------------------------

_EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "contracts" / "examples"


@pytest.mark.parametrize(
    "example_path",
    sorted(_EXAMPLES_DIR.glob("report_record_*.json")),
    ids=lambda p: p.name,
)
def test_example_valid(example_path: Path):
    record = json.loads(example_path.read_text(encoding="utf-8"))
    errors = validate_record(record)
    assert errors == [], f"{example_path.name} schema errors: {errors}"

    for mention in record.get("mentions", []):
        expected = age_range(mention.get("age_text"))
        assert mention.get("age_min") == expected[0], (
            f"{example_path.name} mention {mention['mention_id']}: "
            f"age_min {mention.get('age_min')!r} != {expected[0]!r}"
        )
        assert mention.get("age_max") == expected[1], (
            f"{example_path.name} mention {mention['mention_id']}: "
            f"age_max {mention.get('age_max')!r} != {expected[1]!r}"
        )
