"""
matching/pair.py

decide_pair(a, b) -- the core matching decision for two mentions.

Signature agreed with @Wie111 (who is writing the hard-block tests).
DO NOT change the function signature.

Returns
-------
{
  "decision"   : "merge" | "keep_apart" | "review",
  "hard_block" : bool,
  "reasons"    : [str, ...],      # plain-English explanations
  "score"      : float,           # 0.0 .. 1.0
}

Thresholds
----------
MERGE_THRESHOLD  : score >= this -> merge
REVIEW_THRESHOLD : score >= this (and < MERGE_THRESHOLD) -> review
below REVIEW_THRESHOLD -> keep_apart

LLM tie-break hook
------------------
# TODO(#21): when the score falls in the review band and an LLM client is
# configured, call _llm_tiebreak(a, b, reasons) here and return its result.
"""

from __future__ import annotations

import re
from typing import Any

from .normalize import (
    NormalizedName,
    normalize_name,
    normalize_phone,
    normalize_address,
    phones_match,
    is_reporter_phone,
    ages_overlap,
    age_gap,
    _same_nickname_group,
    _clean,
    _PREFIXES,
    _SUFFIXES,
    soundex,
    fuzzy_family_match,
    fuzzy_tokens_match,
    _one_edit_apart,
    fuzzy_street_match,
)

# ---------------------------------------------------------------------------
# Thresholds  (tune on dev sets; keep as named constants)
# ---------------------------------------------------------------------------

MERGE_THRESHOLD = 0.50   # score >= this -> merge
REVIEW_THRESHOLD = 0.25  # score >= this (and < MERGE_THRESHOLD) -> review

# Score weights
_W_NAME_EXACT = 0.40        # exact match after normalization
_W_NAME_FUZZY = 0.33        # fuzzy family name match (one typo apart)
_W_NAME_NICKNAME = 0.35     # nickname equivalence
_W_NAME_INITIAL_FAMILY = 0.25  # initial + family (e.g. "R. Ramirez")
_W_NAME_FAMILY_ONLY = 0.15  # family name only (weak)
_W_PHONE_MATCH = 0.30       # same person phone (strong)
_W_AGE_OVERLAP = 0.10       # age ranges overlap
_W_ADDR_HOUSENUMBER_STREET = 0.20  # same house number + street
_W_ADDR_HOUSENUMBER_FUZZY_STREET = 0.17  # same house number + fuzzy street (typo)
_W_ADDR_STREET = 0.08       # same street name (medium)
_W_ADDR_TOWN = 0.03         # same town (weak)
_W_ADDR_MISMATCH = -0.05    # mismatched address (small penalty)


# ---------------------------------------------------------------------------
# Hard-block helpers
# ---------------------------------------------------------------------------

def _age_hard_block(
    a_min, a_max, b_min, b_max,
) -> bool:
    """True when minimum possible age gap is >= 15 years."""
    gap = age_gap(a_min, a_max, b_min, b_max)
    if gap is None:
        return False   # one side fully unknown -> no block
    return gap >= 15.0


def _age_text(age_min, age_max) -> str:
    """A stated age range as a reviewer reads it: '72', '67-73', '65+', 'not stated'."""
    if age_min is None and age_max is None:
        return "not stated"
    if age_max is None:
        return f"{age_min}+"
    if age_min is None:
        return f"up to {age_max}"
    if age_min == age_max:
        return str(age_min)
    return f"{age_min}-{age_max}"


def _phone_hard_block(a_phone_raw, b_phone_raw) -> bool:
    """
    True when both mentions state a person phone AND they differ.
    Both must be non-None and non-empty; digits must mismatch.
    """
    if not a_phone_raw or not b_phone_raw:
        return False
    return not phones_match(a_phone_raw, b_phone_raw)


# ---------------------------------------------------------------------------
# Name token helpers
# ---------------------------------------------------------------------------

def _name_tokens(raw: str) -> list[str]:
    """Clean and tokenize a name string, stripping prefix/suffix."""
    c = re.sub(r"[-]", " ", _clean(raw))
    c = re.sub(r"[^\w\s]", "", c).strip()
    toks = c.split()
    if toks and toks[0] in _PREFIXES:
        toks = toks[1:]
    if toks and toks[-1] in _SUFFIXES:
        toks = toks[:-1]
    return toks


# Weight for the different-first-name penalty (drives score well below REVIEW_THRESHOLD)
_W_NAME_DIFF_FIRST = -0.35


def _is_real_first_name(nm: NormalizedName) -> bool:
    """
    Return True when the mention has a real first name (not an initial, not family-only).
    Family-only mentions (e.g. "mr ramirez", "the weaver girl") do not count.
    """
    return bool(nm.first) and not nm.is_initial and not nm.is_family_only


def _gendered_pair(a: str, b: str) -> bool:
    """
    True when two first names differ only by a final vowel: swapped
    (mario / maria, diana / diane) or added (daniel / daniela, juan / juana).
    Those are usually two people, not a typo.
    """
    vowels = "aeiou"
    if len(a) == len(b) and a[:-1] == b[:-1] and a[-1] in vowels and b[-1] in vowels:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(long_) == len(short) + 1 and long_.startswith(short) and long_[-1] in vowels


def _first_name_typo(a: str, b: str) -> bool:
    """
    True when two first names are one typo apart ("farnk" / "frank",
    "alvado" / "alvaro"), for names of 5+ letters, and not a gendered pair.
    """
    if not a or not b or a == b or not fuzzy_tokens_match(a, b):
        return False
    return not _gendered_pair(a, b)


def _short_first_name_typo(a: str, b: str) -> bool:
    """
    True when a 3- or 4-letter first name is one edit from the other
    ("alan" / "aoan", "lori" / "lri", "megan" / "megn"). Short names collide
    more often (jon / jan), so this scores lower than a long-name typo and
    needs other evidence to merge.
    """
    if not a or not b or a == b or not 3 <= min(len(a), len(b)) <= 4:
        return False
    return _one_edit_apart(a, b) and not _gendered_pair(a, b)


def _name_score(
    name_a_raw: str,
    name_b_raw: str,
    nm_a: NormalizedName,
    nm_b: NormalizedName,
) -> tuple[float, str]:
    """
    Compute a name matching score and a reason string.
    Returns (score, reason).
    """
    if not name_a_raw and not name_b_raw:
        return 0.0, ""

    # Case 1: exact last-token (family) + exact first token
    if (
        nm_a.family and nm_b.family
        and nm_a.family == nm_b.family
        and nm_a.first and nm_b.first
        and not nm_a.is_initial and not nm_b.is_initial
    ):
        if nm_a.first == nm_b.first:
            return _W_NAME_EXACT, f"Exact name match ({nm_a.first} {nm_a.family})."
        elif _same_nickname_group(nm_a.first, nm_b.first):
            return (
                _W_NAME_NICKNAME,
                f"Nickname match ({nm_a.first!r} and {nm_b.first!r} "
                f"are equivalent, family={nm_a.family}).",
            )
        elif _first_name_typo(nm_a.first, nm_b.first):
            return (
                _W_NAME_FUZZY,
                f"Fuzzy first name match ({nm_a.first!r} ~ {nm_b.first!r}, "
                f"family={nm_a.family}).",
            )
        elif _short_first_name_typo(nm_a.first, nm_b.first):
            return (
                _W_NAME_INITIAL_FAMILY,
                f"Short first names one letter apart ({nm_a.first!r} ~ {nm_b.first!r}, "
                f"family={nm_a.family}).",
            )
        else:
            # Both have real first names and they differ: strong penalty
            if _is_real_first_name(nm_a) and _is_real_first_name(nm_b):
                return (
                    _W_NAME_DIFF_FIRST,
                    f"Different first names with same family name "
                    f"({nm_a.first!r} vs {nm_b.first!r}, family={nm_a.family}).",
                )
            # Same family, different first (at least one is an initial): weak
            return (
                _W_NAME_FAMILY_ONLY * 0.8,
                f"Same family name ({nm_a.family}) but different first names "
                f"({nm_a.first!r} vs {nm_b.first!r}).",
            )

    # Case 1b: fuzzy family match (one typo apart) + same first token
    if (
        nm_a.family and nm_b.family
        and nm_a.family != nm_b.family
        and fuzzy_family_match(nm_a.family, nm_b.family)
        and nm_a.first and nm_b.first
        and not nm_a.is_initial and not nm_b.is_initial
    ):
        if nm_a.first == nm_b.first or _same_nickname_group(nm_a.first, nm_b.first):
            return (
                _W_NAME_FUZZY,
                f"Fuzzy family name match ({nm_a.family!r} ~ {nm_b.family!r}, "
                f"first={nm_a.first!r}).",
            )
        elif _first_name_typo(nm_a.first, nm_b.first):
            # A typo in both names: weaker than one typo.
            return (
                _W_NAME_INITIAL_FAMILY,
                f"Fuzzy first and family name match ({nm_a.first!r} ~ {nm_b.first!r}, "
                f"{nm_a.family!r} ~ {nm_b.family!r}).",
            )
        elif _is_real_first_name(nm_a) and _is_real_first_name(nm_b):
            # Fuzzy family but different real first names: strong penalty
            return (
                _W_NAME_DIFF_FIRST,
                f"Different first names with fuzzy family name "
                f"({nm_a.first!r} vs {nm_b.first!r}, family {nm_a.family!r}~{nm_b.family!r}).",
            )

    # Case 2: initial + family name match (e.g. "R. Ramirez" vs "Roberto Ramirez")
    if (
        nm_a.family and nm_b.family
        and (nm_a.family == nm_b.family or fuzzy_family_match(nm_a.family, nm_b.family))
        and (
            (nm_a.is_initial and nm_b.first and nm_a.first_initial() == nm_b.first[0])
            or (nm_b.is_initial and nm_a.first and nm_b.first_initial() == nm_a.first[0])
        )
    ):
        return _W_NAME_INITIAL_FAMILY, f"Initial + family name match (family={nm_a.family!r})."

    # Case 3: compound/multi-word names — shared first + at least one family token
    # Covers: "Cristian Venegas Ochoa" vs "Cristian Venegas"
    if nm_a.first and nm_b.first and not nm_a.is_initial and not nm_b.is_initial:
        toks_a = set(_name_tokens(name_a_raw))
        toks_b = set(_name_tokens(name_b_raw))
        shared = toks_a & toks_b

        # First names must match (exact or nickname); a first-name typo is
        # not evidence of two people, so it skips the penalty below.
        first_match = (
            nm_a.first == nm_b.first
            or _same_nickname_group(nm_a.first, nm_b.first)
        )
        first_typo = _first_name_typo(nm_a.first, nm_b.first)
        if first_match and nm_a.first in shared:
            family_toks_a = toks_a - {nm_a.first}
            family_toks_b = toks_b - {nm_b.first}
            family_shared = family_toks_a & family_toks_b
            if family_shared:
                # When one family set is a full prefix of the other (subset),
                # use the smaller set's size as denominator so the score is higher.
                min_fam = min(len(family_toks_a), len(family_toks_b))
                max_fam = max(len(family_toks_a), len(family_toks_b))
                if family_shared == family_toks_a or family_shared == family_toks_b:
                    # Prefix case: one family name is fully contained in the other
                    overlap = len(family_shared) / max(1, min_fam)
                else:
                    overlap = len(family_shared) / max(1, max_fam)
                sc = _W_NAME_NICKNAME * max(0.6, overlap)
                reason = (
                    f"Compound name match: first={nm_a.first!r}, "
                    f"shared family token(s)={sorted(family_shared)}."
                )
                return sc, reason

        # Both have real, different first names and share at least one family token:
        # strong penalty — different people sharing a family name
        if not first_match and not first_typo and _is_real_first_name(nm_a) and _is_real_first_name(nm_b):
            family_toks_a = toks_a - {nm_a.first}
            family_toks_b = toks_b - {nm_b.first}
            if family_toks_a & family_toks_b:
                return (
                    _W_NAME_DIFF_FIRST,
                    f"Different first names with shared family token(s) "
                    f"({nm_a.first!r} vs {nm_b.first!r}).",
                )

    # Case 4: family-name-only mention (e.g. "mr ramirez" or "Venegas")
    if nm_a.is_family_only or nm_b.is_family_only:
        fo_nm = nm_a if nm_a.is_family_only else nm_b
        full_raw = name_b_raw if nm_a.is_family_only else name_a_raw
        fo_token = fo_nm.family
        full_toks = set(_name_tokens(full_raw))

        if fo_token and fo_token in full_toks:
            return _W_NAME_FAMILY_ONLY, f"Family name only match ({fo_token!r})."

        # Soundex fallback for family-only
        fo_sdx = fo_nm.family_soundex
        full_nm = nm_b if nm_a.is_family_only else nm_a
        if fo_sdx and fo_sdx == full_nm.family_soundex:
            return (
                _W_NAME_FAMILY_ONLY * 0.7,
                f"Soundex family name match ({fo_nm.family!r} ~ {full_nm.family!r}).",
            )
        # Also check each token of the full name
        for tok in full_toks:
            if soundex(tok) == fo_sdx:
                return (
                    _W_NAME_FAMILY_ONLY * 0.7,
                    f"Soundex family name match: {fo_token!r} ~ {tok!r}.",
                )
        return 0.0, ""

    # Case 5: Soundex family name match (typo/variant) + same first initial
    if (
        nm_a.family_soundex and nm_b.family_soundex
        and nm_a.family_soundex == nm_b.family_soundex
        and nm_a.family != nm_b.family
        and nm_a.first and nm_b.first
        and nm_a.first_initial() == nm_b.first_initial()
    ):
        return (
            _W_NAME_INITIAL_FAMILY * 0.6,
            f"Soundex family name match with matching first initial "
            f"({nm_a.family!r} ~ {nm_b.family!r}).",
        )

    return 0.0, ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def decide_pair(
    a: dict[str, Any],
    b: dict[str, Any],
) -> dict[str, Any]:
    """
    Decide whether two mention dicts should be merged, kept apart, or reviewed.

    Parameters
    ----------
    a, b : mention dicts in report_record mention shape.
           Optionally include a top-level "report_context" key with keys:
             channel       : str
             received_at   : str
             reporter_phone: str | None   (stated phone of the reporter, not the person)

    Returns
    -------
    {"decision": str, "hard_block": bool, "reasons": list[str], "score": float}
    """
    stated_a = a.get("stated", a)   # accept both raw mention and stated-only dicts
    stated_b = b.get("stated", b)

    reasons: list[str] = []
    score = 0.0

    # ------------------------------------------------------------------
    # Hard block 1: ages >= 15 years apart
    # ------------------------------------------------------------------
    a_min = stated_a.get("age_min")
    a_max = stated_a.get("age_max")
    b_min = stated_b.get("age_min")
    b_max = stated_b.get("age_max")

    if _age_hard_block(a_min, a_max, b_min, b_max):
        gap = age_gap(a_min, a_max, b_min, b_max)
        reasons.append(
            f"Hard block: age ranges are at least {int(gap)} years apart "
            f"({_age_text(a_min, a_max)} vs {_age_text(b_min, b_max)})."
        )
        return {
            "decision": "keep_apart",
            "hard_block": True,
            "reasons": reasons,
            "score": 0.0,
        }

    # ------------------------------------------------------------------
    # Hard block 2: both have person phones and they differ
    # Skip a person_phone whose last 7 digits equal the report's reporter_phone
    # (the reporter mistakenly filed their own number as the person's phone)
    # ------------------------------------------------------------------
    a_phone = stated_a.get("person_phone")
    b_phone = stated_b.get("person_phone")

    ctx_a = a.get("report_context", {}) if isinstance(a.get("report_context"), dict) else {}
    ctx_b = b.get("report_context", {}) if isinstance(b.get("report_context"), dict) else {}
    a_reporter_phone = ctx_a.get("reporter_phone")
    b_reporter_phone = ctx_b.get("reporter_phone")

    # Treat person_phone as absent if it matches the reporter's own phone
    a_phone_eff = None if is_reporter_phone(a_phone, a_reporter_phone) else a_phone
    b_phone_eff = None if is_reporter_phone(b_phone, b_reporter_phone) else b_phone

    if _phone_hard_block(a_phone_eff, b_phone_eff):
        reasons.append(
            f"Hard block: different person phones stated "
            f"({a_phone_eff!r} vs {b_phone_eff!r})."
        )
        return {
            "decision": "keep_apart",
            "hard_block": True,
            "reasons": reasons,
            "score": 0.0,
        }

    # ------------------------------------------------------------------
    # Name scoring
    # ------------------------------------------------------------------
    name_a_raw = stated_a.get("name") or ""
    name_b_raw = stated_b.get("name") or ""

    nm_a = normalize_name(name_a_raw)
    nm_b = normalize_name(name_b_raw)

    # Sr vs Jr with same family name: strong evidence against merge
    sr_jr_conflict = False
    if (
        nm_a.family and nm_b.family
        and nm_a.family == nm_b.family
        and nm_a.suffix != nm_b.suffix
        and (nm_a.suffix in ("jr", "sr") or nm_b.suffix in ("jr", "sr"))
    ):
        sr_jr_conflict = True
        reasons.append(
            "Sr./Jr. suffix conflict with same family name: "
            "strong evidence these are different people."
        )

    name_score, name_reason = _name_score(name_a_raw, name_b_raw, nm_a, nm_b)

    if sr_jr_conflict:
        name_score *= 0.3
        if name_reason:
            name_reason += " (score reduced due to Sr./Jr. conflict)"

    # Penalties are shown too, so a low score explains itself on the review card.
    if name_score != 0 and name_reason:
        reasons.append(name_reason)

    score += name_score

    # ------------------------------------------------------------------
    # Phone match (strong positive evidence)
    # Use effective phones (excluding reporter's own phone)
    # ------------------------------------------------------------------
    # corroborated: some evidence besides the name (and besides a one-sided
    # age or a shared town) backs this pair. See cluster.py for how links
    # without it are handled.
    corroborated = False

    if a_phone_eff and b_phone_eff and phones_match(a_phone_eff, b_phone_eff):
        score += _W_PHONE_MATCH
        corroborated = True
        reasons.append(f"Same person phone ({a_phone_eff!r}).")

    # ------------------------------------------------------------------
    # Age evidence
    # ------------------------------------------------------------------
    if ages_overlap(a_min, a_max, b_min, b_max):
        # Only add score when at least one side has a stated age
        if not (a_min is None and a_max is None and b_min is None and b_max is None):
            score += _W_AGE_OVERLAP
            a_age, b_age = _age_text(a_min, a_max), _age_text(b_min, b_max)
            if "not stated" in (a_age, b_age):
                reasons.append(f"Age stated in only one report ({a_age} vs {b_age}).")
            else:
                corroborated = True
                reasons.append(f"Age ranges overlap ({a_age} vs {b_age}).")
    # (non-overlap below hard-block threshold: no extra penalty)

    # ------------------------------------------------------------------
    # Address evidence
    # (address_text is home address; last_seen_text is NOT compared to address)
    # ------------------------------------------------------------------
    addr_a = normalize_address(stated_a.get("address_text"))
    addr_b = normalize_address(stated_b.get("address_text"))

    if addr_a and addr_b:
        house_match = (
            addr_a.house_number
            and addr_b.house_number
            and addr_a.house_number == addr_b.house_number
        )
        street_match = (
            addr_a.street_name
            and addr_b.street_name
            and addr_a.street_name == addr_b.street_name
        )
        # Fuzzy street match: same house number + street name one typo apart
        fuzzy_street = (
            not street_match
            and addr_a.street_name
            and addr_b.street_name
            and fuzzy_street_match(addr_a.street_name, addr_b.street_name)
        )
        town_match = (
            addr_a.town
            and addr_b.town
            and addr_a.town == addr_b.town
        )

        if house_match or street_match or fuzzy_street:
            corroborated = True

        if house_match and street_match:
            score += _W_ADDR_HOUSENUMBER_STREET
            reasons.append(
                f"Same house number and street "
                f"({addr_a.house_number} {addr_a.street_name})."
            )
        elif house_match and fuzzy_street:
            score += _W_ADDR_HOUSENUMBER_FUZZY_STREET
            reasons.append(
                f"Same house number and fuzzy street match "
                f"({addr_a.house_number} {addr_a.street_name!r} ~ {addr_b.street_name!r})."
            )
        elif street_match or fuzzy_street:
            score += _W_ADDR_STREET
            reasons.append(
                f"Same street ({addr_a.street_name!r})."
                if street_match else
                f"Fuzzy street match ({addr_a.street_name!r} ~ {addr_b.street_name!r})."
            )
        elif house_match:
            score += _W_ADDR_STREET * 0.5
            reasons.append(f"Same house number ({addr_a.house_number}).")
        else:
            # Concrete address mismatch: both have house number but different streets
            if addr_a.house_number and addr_b.house_number:
                score += _W_ADDR_MISMATCH
                reasons.append(
                    f"Address mismatch: {addr_a.house_number} {addr_a.street_name!r} "
                    f"vs {addr_b.house_number} {addr_b.street_name!r}."
                )

        if town_match and not (house_match and street_match):
            score += _W_ADDR_TOWN
            reasons.append(f"Same town ({addr_a.town}).")
        elif addr_a.town and addr_b.town and addr_a.town != addr_b.town:
            score += _W_ADDR_MISMATCH * 0.5
            reasons.append(
                f"Town mismatch ({addr_a.town!r} vs {addr_b.town!r})."
            )

    # Clamp score to [0, 1]
    score = max(0.0, min(1.0, score))

    # ------------------------------------------------------------------
    # Decision
    # ------------------------------------------------------------------
    if score >= MERGE_THRESHOLD:
        decision = "merge"
    elif score >= REVIEW_THRESHOLD:
        decision = "review"
    else:
        decision = "keep_apart"

    # TODO(#21): LLM tie-break hook
    # if decision == "review":
    #     llm_result = _llm_tiebreak(a, b, reasons)
    #     if llm_result is not None:
    #         return llm_result

    if not reasons:
        reasons.append("No matching evidence found.")

    return {
        "decision": decision,
        "hard_block": False,
        "reasons": reasons,
        "score": round(score, 4),
        "corroborated": corroborated,
    }
