"""
matching/blocking.py

Build candidate pairs using cheap blocking keys so we avoid O(n^2) all-pairs.

Blocking keys (a pair must share at least one):
1. Family-name Soundex + first initial
1b. First name (nickname-aware) + family initial  (typos in the family name)
2. Family-name Soundex alone         (for family-name-only mentions)
3. Same normalized person phone      (digits, last 10)
4. Same house number + street name   (normalized)

Returns the list of unique candidate pairs and prints the count.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .normalize import (
    NormalizedName,
    normalize_name,
    normalize_phone,
    normalize_address,
    soundex,
    _clean,
    _nick_canons,
    _PREFIXES,
    _SUFFIXES,
)


def build_candidate_pairs(
    mentions: list[dict[str, Any]],
) -> tuple[list[tuple[str, str]], int]:
    """
    Build candidate pairs from a list of mention dicts.

    Each mention dict must have at minimum:
      mention_id : str
      stated     : dict  (from answer key or report record)

    Returns
    -------
    pairs : list of (mention_id_a, mention_id_b)  — no duplicates, a < b
    count : int  — number of unique candidate pairs
    """
    # Index: blocking-key -> [mention_id]
    buckets: dict[str, list[str]] = defaultdict(list)

    name_cache: dict[str, NormalizedName] = {}

    def _get_norm(mid: str, stated: dict) -> NormalizedName:
        if mid not in name_cache:
            name_cache[mid] = normalize_name(stated.get("name") or "")
        return name_cache[mid]

    for m in mentions:
        mid = m["mention_id"]
        stated = m.get("stated", {})
        nm = _get_norm(mid, stated)

        # Collect all name tokens for compound-name blocking
        # For "Cristian Venegas Ochoa" -> tokens are [cristian, venegas, ochoa]
        # We want to block on soundex of EACH family-like token
        import re as _re
        raw_name = stated.get("name") or ""
        _cleaned = _re.sub(r"[-]", " ", _clean(raw_name))
        _cleaned = _re.sub(r"[^\w\s]", "", _cleaned).strip()
        all_tokens = _cleaned.split()
        # strip prefix/suffix
        if all_tokens and all_tokens[0] in _PREFIXES:
            all_tokens = all_tokens[1:]
        if all_tokens and all_tokens[-1] in _SUFFIXES:
            all_tokens = all_tokens[:-1]

        # Key 1: Soundex + first initial (only when first is known)
        if nm.family_soundex and not nm.is_family_only and nm.first:
            k = f"sdx1:{nm.family_soundex}:{nm.first_initial()}"
            buckets[k].append(mid)

        # Key 2: Soundex alone (for family-name-only mentions or as fallback)
        if nm.family_soundex:
            k = f"sdx2:{nm.family_soundex}"
            buckets[k].append(mid)

        # Key 2b: For compound names (3+ tokens), also block on intermediate tokens' soundex
        # E.g. "Cristian Venegas Ochoa" also blocks on Soundex("Venegas")
        if len(all_tokens) >= 3:
            for tok in all_tokens[1:]:  # skip first name, include all family tokens
                tok_sdx = soundex(tok)
                if tok_sdx and tok_sdx != "0000":
                    k = f"sdx2:{tok_sdx}"
                    buckets[k].append(mid)
                    # Also with first initial
                    if nm.first:
                        k2 = f"sdx1:{tok_sdx}:{nm.first_initial()}"
                        buckets[k2].append(mid)

        # Key 1b: first name (nickname-aware) + family initial, so a typo in
        # the family name ("Mendez" / "Menxez") still gets compared.
        if nm.first and not nm.is_initial and not nm.is_family_only and nm.family:
            for canon in _nick_canons(nm.first):
                buckets[f"first:{canon}:{nm.family[0]}"].append(mid)

        # Key 3: same person phone
        phone = stated.get("person_phone")
        if phone:
            digits = normalize_phone(phone)
            if digits:
                k = f"phone:{digits[-10:]}"
                buckets[k].append(mid)

        # Key 4: house number + street name
        addr = normalize_address(stated.get("address_text"))
        if addr and addr.house_number and addr.street_name:
            k = f"addr:{addr.house_number}:{addr.street_name}"
            buckets[k].append(mid)

    # Collect unique pairs from buckets
    pair_set: set[tuple[str, str]] = set()
    for mids in buckets.values():
        mids_sorted = sorted(set(mids))
        for i in range(len(mids_sorted)):
            for j in range(i + 1, len(mids_sorted)):
                a, b = mids_sorted[i], mids_sorted[j]
                pair_set.add((a, b) if a < b else (b, a))

    pairs = sorted(pair_set)
    return pairs, len(pairs)
