import functools
import json
import re
from pathlib import Path
from typing import Iterable

from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = REPO_ROOT / "contracts"

NEEDS = (
    "oxygen",
    "insulin",
    "walker",
    "wheelchair",
    "heart_condition",
    "dementia",
    "lives_alone",
)

_NEEDS_KEYWORDS: dict[str, list[str]] = {
    "oxygen":          ["oxygen", "oxígeno", "oxigeno"],
    "insulin":         ["insulin", "insulina"],
    "walker":          ["walker", "andadera", "andador"],
    "wheelchair":      ["wheelchair", "silla de ruedas"],
    "heart_condition": ["heart", "corazón", "corazon", "cardiac"],
    "dementia":        ["dementia", "demencia", "alzheimer"],
    "lives_alone":     ["lives alone", "vive sola", "vive solo"],
}

# Approximate patterns: "about|around|approx.?|approximately|~" N or "Nish" / "N-ish"
_RE_APPROX = re.compile(
    r"""
    (?:
        (?:about|around|approx\.?|approximately|~)\s*(\d{1,3})
        |
        (\d{1,3})-?ish
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Decade: "70s" / "70's" or word forms
_DECADE_WORDS = {
    "twenties": 20,
    "thirties": 30,
    "forties":  40,
    "fifties":  50,
    "sixties":  60,
    "seventies": 70,
    "eighties": 80,
    "nineties": 90,
}
_RE_DECADE_NUM  = re.compile(r"\b([2-9]0)['\u2019]?s\b", re.IGNORECASE)
_RE_DECADE_WORD = re.compile(
    r"\b(twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)\b",
    re.IGNORECASE,
)

_RE_ELDERLY = re.compile(r"\belderly\b", re.IGNORECASE)
_RE_TEEN    = re.compile(r"\b(teen|teenager|teens)\b", re.IGNORECASE)

# Bare integer with optional unit suffix
_RE_EXACT = re.compile(
    r"^\s*(\d{1,3})(?:\s*(?:años|anos|years\s+old|years|year|yrs|y/o|yo))?\s*$",
    re.IGNORECASE,
)


@functools.lru_cache(maxsize=None)
def _load_schema(name: str) -> dict:
    path = CONTRACTS / f"{name}.schema.json"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


@functools.lru_cache(maxsize=None)
def validator(name: str) -> Draft202012Validator:
    schema = _load_schema(name)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def validate_record(record: dict) -> list[str]:
    v = validator("report_record")
    return [e.message for e in sorted(v.iter_errors(record), key=str)]


def age_range(age_text: str | None) -> tuple[int | None, int | None]:
    if age_text is None:
        return (None, None)

    # 1. approximate: "about N", "around N", "approx N", "~N", "Nish", "N-ish"
    m = _RE_APPROX.search(age_text)
    if m:
        n = int(m.group(1) or m.group(2))
        return (n - 3, n + 3)

    # 2. decade: "70s", "70's", or word form
    m = _RE_DECADE_NUM.search(age_text)
    if m:
        n = int(m.group(1))
        return (n, n + 9)
    m = _RE_DECADE_WORD.search(age_text)
    if m:
        n = _DECADE_WORDS[m.group(1).lower()]
        return (n, n + 9)

    # 3. elderly
    if _RE_ELDERLY.search(age_text):
        return (65, None)

    # 4. teen (word boundary; must NOT match "thirteen", "fifteen", etc.)
    if _RE_TEEN.search(age_text):
        return (13, 19)

    # 5. bare integer 0-120 with optional unit
    m = _RE_EXACT.match(age_text)
    if m:
        n = int(m.group(1))
        if 0 <= n <= 120:
            return (n, n)

    # 6. anything else
    return (None, None)


def map_needs(texts: Iterable[str]) -> list[str]:
    lowered = [t.lower() for t in texts]
    result = []
    for need in NEEDS:
        keywords = _NEEDS_KEYWORDS[need]
        if need not in result:
            for kw in keywords:
                if any(kw in t for t in lowered):
                    result.append(need)
                    break
    return result


def grounded(value: str, raw_text: str) -> bool:
    if not value:
        return False
    if value in raw_text:
        return True
    if value.casefold() in raw_text.casefold():
        return True
    return False
