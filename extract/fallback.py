"""Generic rule-based fallback extractor for when LLM is unavailable."""
from __future__ import annotations

import re

from extract.schema import map_needs

# Small stoplist: words that begin a name-like capitalized run but are NOT person names.
_NAME_STOPLIST = {
    "caller", "name", "age", "address", "phone", "status", "notes",
    "missing", "please", "anyone", "contact", "disaster", "referred",
    "red", "cross", "last", "seen",
}

# Matches a run of 2 or 3 consecutive Capitalized words (ASCII + accented letters).
_RE_CAP_WORD = re.compile(
    r"\b([A-ZÁÉÍÓÚÜÑÀÈÌÒÙÂÊÎÔÛÄËÏÖÜ][a-záéíóúüñàèìòùâêîôûäëïöü]+)"
    r"(?:\s+([A-ZÁÉÍÓÚÜÑÀÈÌÒÙÂÊÎÔÛÄËÏÖÜ][a-záéíóúüñàèìòùâêîôûäëïöü]+))"
    r"(?:\s+([A-ZÁÉÍÓÚÜÑÀÈÌÒÙÂÊÎÔÛÄËÏÖÜ][a-záéíóúüñàèìòùâêîôûäëïöü]+))?"
)

# Age patterns: approximate forms, plain integer with unit.
_RE_AGE_APPROX = re.compile(
    r"(?:about|around|approx\.?|approximately|~)\s*\d{1,3}(?:-?ish)?"
    r"|\d{1,3}-?ish",
    re.IGNORECASE,
)
_RE_AGE_DECADE = re.compile(r"\b[2-9]0['\u2019]?s\b", re.IGNORECASE)
_RE_AGE_SPECIAL = re.compile(r"\b(elderly|teen|teenager|teens)\b", re.IGNORECASE)
_RE_AGE_UNIT = re.compile(
    r"\b(\d{1,3})\s*(años|years\s+old|yo|y/o)\b", re.IGNORECASE
)
_RE_AGE_LABEL = re.compile(r"\bAge:\s*(\d{1,3})\b", re.IGNORECASE)

# Phone pattern — presence triggers flag but value is NOT used.
_RE_PHONE = re.compile(r"\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}")

# Claim keywords (searched on lowercased text).
_FOUND_KW = ["safe", "found", "a salvo", "encontrad", "located"]
_RESCUE_KW = ["rescue", "trapped", "stranded", "stuck", "roof", "rescate", "atrapad"]
_MISSING_KW = [
    "missing", "can't reach", "cant reach", "haven't heard",
    "hasn't been", "desaparecid", "no sabemos",
]


def _extract_name(raw_text: str) -> str | None:
    for m in _RE_CAP_WORD.finditer(raw_text):
        first_word = m.group(1).lower()
        if first_word in _NAME_STOPLIST:
            continue
        # Build the matched name (2 or 3 words).
        parts = [m.group(1), m.group(2)]
        if m.group(3):
            parts.append(m.group(3))
        return " ".join(parts)
    return None


def _extract_age_text(raw_text: str) -> str | None:
    # 1. "Age: N" label → return just the number string
    m = _RE_AGE_LABEL.search(raw_text)
    if m:
        return m.group(1)

    # 2. approximate: "about N", "around N", "Nish", etc.
    m = _RE_AGE_APPROX.search(raw_text)
    if m:
        return m.group(0)

    # 3. decade: "70s", "70's"
    m = _RE_AGE_DECADE.search(raw_text)
    if m:
        return m.group(0)

    # 4. elderly / teen
    m = _RE_AGE_SPECIAL.search(raw_text)
    if m:
        return m.group(0)

    # 5. plain integer with unit
    m = _RE_AGE_UNIT.search(raw_text)
    if m:
        return m.group(0)

    return None


def _extract_claim(raw_text: str) -> str:
    low = raw_text.lower()
    for kw in _FOUND_KW:
        if kw in low:
            return "found_safe"
    for kw in _RESCUE_KW:
        if kw in low:
            return "needs_rescue"
    for kw in _MISSING_KW:
        if kw in low:
            return "missing"
    return "unknown"


def fallback_parts(raw: dict) -> tuple[dict, list[dict], list[str]]:
    """Return (reporter, mentions_without_ids, flags)."""
    flags: list[str] = ["fallback", "fallback_reporter_guess"]

    reporter = {
        "name": None,
        "relationship": "unknown",
        "knows_person": True,
        "phone": None,
    }

    raw_text: str = raw.get("raw_text", "")

    # Phone presence → flag, but don't assign.
    if _RE_PHONE.search(raw_text):
        flags.append("fallback_phone_unassigned")

    name = _extract_name(raw_text)
    age_text = _extract_age_text(raw_text)
    claim = _extract_claim(raw_text)
    needs = map_needs([raw_text])

    mention: dict = {
        "name": name,
        "aliases": [],
        "age_text": age_text,
        "sex": "unknown",
        "person_phone": None,
        "address_text": None,
        "last_seen_text": None,
        "needs": needs,
        "claim": claim,
        "description": None,
    }

    return reporter, [mention], flags
