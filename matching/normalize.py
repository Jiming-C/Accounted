"""
matching/normalize.py

Text normalization helpers for the matcher.

Functions
---------
normalize_name(raw)        -> NormalizedName (dataclass)
soundex(word)              -> str
normalize_phone(raw)       -> str | None   (digits only, last-10 or last-7)
phones_match(a, b)         -> bool
normalize_address(raw)     -> NormalizedAddress | None
ages_overlap(a_min, a_max, b_min, b_max) -> bool
age_gap(a_min, a_max, b_min, b_max)      -> float | None   (None when either is fully unknown)
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _strip_accents(s: str) -> str:
    """NFKD decompose then drop combining characters."""
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _clean(s: str) -> str:
    """Lowercase, strip accents, collapse whitespace."""
    return re.sub(r"\s+", " ", _strip_accents(s).lower()).strip()


# ---------------------------------------------------------------------------
# Nickname / name equivalence table
# key   -> canonical first name (lowercase)
# value -> set of equivalent forms including key and canonical
# ---------------------------------------------------------------------------

_NICKNAME_GROUPS: list[set[str]] = [
    {"robert", "rob", "roberto", "bob", "bobby"},
    {"thomas", "tom", "tommy"},
    {"james", "jim", "jimmy"},
    {"susan", "sue", "suzy", "susie", "suzie"},
    {"daniel", "dan", "danny"},
    {"jose", "pepe", "joe"},
    {"francisco", "paco", "frank", "frankie", "pancho"},
    {"william", "will", "bill", "billy"},
    {"richard", "rick", "dick", "rich", "richie"},
    {"charles", "charlie", "chuck"},
    {"michael", "mike", "mikey"},
    {"elizabeth", "beth", "betty", "liz", "eliza", "lisa", "libby"},
    {"margaret", "meg", "maggie", "peg", "peggy"},
    {"patricia", "pat", "patty", "tricia", "trish", "trisha"},
    {"kathleen", "kate", "kathy", "katie"},
    {"katherine", "catherine", "kathryn", "kate", "kathy", "katie", "cathy", "kat", "kay", "kit"},
    {"kevin", "kev"},
    {"kenneth", "ken", "kenny"},
    {"edward", "ed", "eddie", "ned"},
    {"joseph", "joe", "joey"},
    {"anthony", "tony"},
    {"christopher", "chris", "topher"},
    {"matthew", "matt", "matty"},
    {"andrew", "andy"},
    {"timothy", "tim", "timmy"},
    {"nicholas", "nick", "nicky", "nico"},
    {"donald", "don"},
    {"george", "georgie"},
    {"henry", "hank"},
    {"raymond", "ray"},
    {"stephen", "steve", "stevie"},
    {"jeffrey", "jeff"},
    {"gregory", "greg"},
    {"samuel", "sam", "sammy"},
    {"benjamin", "ben", "benny"},
    {"alexander", "alex"},
    {"vincent", "vince"},
    {"harold", "hal"},
    {"gerald", "jerry"},
    {"walter", "walt"},
    {"arthur", "art"},
    {"helen", "nell"},
    {"barbara", "barb"},
    {"dorothy", "dot", "dotty"},
    {"virginia", "ginny"},
    {"carolyn", "carol"},
    {"anna", "ann", "annie"},
    {"nancy", "nan"},
    {"emily", "emma"},
    {"lisa", "liz"},
    {"lin", "linh"},
    {"aisha", "aisha"},
    {"jennifer", "jen", "jenny", "jenn"},
    {"jessica", "jess", "jessie"},
    {"stephanie", "steph"},
    {"kimberly", "kim"},
    {"tiffany", "tiff"},
    {"brittany", "britt"},
    {"heather", "heather"},
    {"rebecca", "becca", "becky"},
    {"melissa", "mel"},
    {"jacqueline", "jackie"},
    {"veronica", "ronnie"},
    {"priscilla", "priss"},
    {"cristian", "christian"},
    {"cristina", "christina", "tina"},
    {"alejandro", "alejandro", "alex", "alejo"},
    {"antonio", "tony"},
    {"manuel", "manny", "manolo"},
    {"carlos", "carl"},
    {"luis", "lewis"},
    {"genaro", "geno"},
]

# Build lookup: any form -> the groups it belongs to. A form can be in more
# than one group ("joe" is short for jose and for joseph), and matching does
# not chain: jose ~ joe and joseph ~ joe, but jose is not joseph.
_NICK_TO_GROUPS: dict[str, set[int]] = {}
for _i, _group in enumerate(_NICKNAME_GROUPS):
    for _form in _group:
        _NICK_TO_GROUPS.setdefault(_form, set()).add(_i)


def _nick_canons(first: str) -> set[str]:
    """Every group key a name belongs to ("joe" -> jose's and joseph's)."""
    return {min(_NICKNAME_GROUPS[i]) for i in _NICK_TO_GROUPS.get(first, set())} or {first}


def _same_nickname_group(a: str, b: str) -> bool:
    if a == b:
        return True
    return bool(_NICK_TO_GROUPS.get(a, set()) & _NICK_TO_GROUPS.get(b, set()))


# ---------------------------------------------------------------------------
# Suffixes and prefixes
# ---------------------------------------------------------------------------

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "jnr", "snr"}
_PREFIXES = {"mr", "mrs", "ms", "miss", "dr", "prof"}


# ---------------------------------------------------------------------------
# Normalized name dataclass
# ---------------------------------------------------------------------------

@dataclass
class NormalizedName:
    raw: str
    first: str             # first token after prefix removal (may be initial like "r")
    family: str            # last token before suffix removal
    middle: str            # everything between first and family, joined
    suffix: str            # "jr" | "sr" | "ii" | "iii" | "" 
    prefix: str            # "mr" | "mrs" | "" (stripped)
    is_family_only: bool   # True when only one token and no first name recognised
    is_initial: bool       # True when first is a single letter (like "r.")
    family_soundex: str    # Soundex of family name

    def first_initial(self) -> str:
        return self.first[0] if self.first else ""


def normalize_name(raw: str) -> NormalizedName:
    """
    Normalise a person name string.

    Returns a NormalizedName.  Handles:
    - Accents and punctuation removal
    - Mr/Mrs prefix stripping
    - Jr/Sr/II/III suffix detection
    - Single initial detection  (e.g. "R. Ramirez" -> first="r", family="ramirez")
    - Family-name-only detection (e.g. "mr ramirez")
    """
    cleaned = _clean(raw)
    # remove punctuation except spaces (keep hyphens as spaces)
    cleaned = re.sub(r"[-]", " ", cleaned)
    cleaned = re.sub(r"[^\w\s]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    tokens = cleaned.split()
    if not tokens:
        return NormalizedName(
            raw=raw, first="", family="", middle="", suffix="",
            prefix="", is_family_only=False, is_initial=False,
            family_soundex="",
        )

    # Strip prefix
    prefix = ""
    if tokens and tokens[0] in _PREFIXES:
        prefix = tokens.pop(0)

    # Strip suffix
    suffix = ""
    if tokens and tokens[-1] in _SUFFIXES:
        suffix = tokens.pop(-1)

    if not tokens:
        return NormalizedName(
            raw=raw, first="", family="", middle="", suffix=suffix,
            prefix=prefix, is_family_only=False, is_initial=False,
            family_soundex="",
        )

    # Decide family-only: single token remaining (e.g. "ramirez") or
    # a prefix was present with only one remaining token
    if len(tokens) == 1:
        # Could be just a family name or just a first name.
        # We call it is_family_only when:
        # - a prefix was stripped (classic "mr ramirez"), OR
        # - the token looks like a family name pattern
        # We store it as family and mark family_only.
        family = tokens[0]
        return NormalizedName(
            raw=raw, first="", family=family, middle="", suffix=suffix,
            prefix=prefix, is_family_only=True, is_initial=False,
            family_soundex=soundex(family),
        )

    first = tokens[0]
    family = tokens[-1]
    middle = " ".join(tokens[1:-1])

    # Detect initial: single letter or single-letter with dot already stripped
    is_initial = len(first) == 1

    return NormalizedName(
        raw=raw,
        first=first,
        family=family,
        middle=middle,
        suffix=suffix,
        prefix=prefix,
        is_family_only=False,
        is_initial=is_initial,
        family_soundex=soundex(family),
    )


# ---------------------------------------------------------------------------
# Soundex
# ---------------------------------------------------------------------------

# Soundex digit table (standard American Soundex)
_SD = {
    'b': '1', 'f': '1', 'p': '1', 'v': '1',
    'c': '2', 'g': '2', 'j': '2', 'k': '2',
    'q': '2', 's': '2', 'x': '2', 'z': '2',
    'd': '3', 't': '3',
    'l': '4',
    'm': '5', 'n': '5',
    'r': '6',
}


def soundex(word: str) -> str:
    """Standard 4-character American Soundex."""
    if not word:
        return "0000"
    word = _strip_accents(word.lower())
    word = re.sub(r"[^a-z]", "", word)
    if not word:
        return "0000"

    head = word[0].upper()
    tail = word[1:]
    # Remove h and w
    tail = re.sub(r"[hw]", "", tail)
    # Map to digits
    digits = "".join(_SD.get(c, "") for c in tail)
    # Remove adjacent duplicates
    deduped = digits[0] if digits else ""
    for d in digits[1:]:
        if d != deduped[-1]:
            deduped += d
    # Remove zeros (vowels)
    deduped = deduped.replace("0", "")
    # Remove first digit if same as head's code
    head_code = _SD.get(head.lower(), "")
    if deduped.startswith(head_code):
        deduped = deduped[1:]
    # Pad to 3 digits
    code = (deduped + "000")[:3]
    return f"{head}{code}"


# ---------------------------------------------------------------------------
# Phone normalization
# ---------------------------------------------------------------------------

def normalize_phone(raw: str) -> Optional[str]:
    """
    Return digits only.  Returns None if fewer than 7 digits.
    """
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 7:
        return None
    return digits


def phones_match(a: Optional[str], b: Optional[str]) -> bool:
    """
    Compare two raw phone strings.
    Strip to digits and compare last 10; if one side has only 7 digits,
    compare last 7 of both.
    Returns False if either is None or has fewer than 7 digits.
    """
    da = normalize_phone(a) if a else None
    db = normalize_phone(b) if b else None
    if da is None or db is None:
        return False
    # If one side has exactly 7 digits, compare last 7
    if len(da) == 7 or len(db) == 7:
        return da[-7:] == db[-7:]
    return da[-10:] == db[-10:]


def is_reporter_phone(person_phone: Optional[str], reporter_phone: Optional[str]) -> bool:
    """
    True when a stated person_phone is really the reporter's own number
    (last 7 digits equal). Such a phone is ignored for the hard block and
    for the case's person_phone field.
    """
    if not person_phone or not reporter_phone:
        return False
    dp = normalize_phone(person_phone)
    dr = normalize_phone(reporter_phone)
    if dp is None or dr is None:
        return False
    return dp[-7:] == dr[-7:]


# ---------------------------------------------------------------------------
# Address normalization
# ---------------------------------------------------------------------------

_STREET_ABBREVS: dict[str, str] = {
    "street": "st",
    "lane": "ln",
    "court": "ct",
    "drive": "dr",
    "road": "rd",
    "avenue": "ave",
    "view": "vw",
    "boulevard": "blvd",
    "place": "pl",
    "circle": "cir",
    "trail": "trl",
    "way": "wy",
    # Additional abbreviations found in dev-messy / dev-very-messy
    "canyon": "cyn",
    "brook": "brk",
    "brooks": "brks",
    "villa": "vl",
    "ville": "vl",
    "spurs": "spurs",   # already short, keep as canonical
    "rue": "rue",       # already short
    "turnpike": "tpke",
    "hollow": "holw",
    "common": "cmn",
    "branch": "br",
    "shore": "shr",
    "islands": "iss",
    "island": "is",
    "vista": "vis",
    "fields": "flds",
    "falls": "fls",
    "manors": "mnrs",
    "union": "un",
    "lake": "lk",
    "locks": "lcks",
    "ports": "prts",
}


@dataclass
class NormalizedAddress:
    raw: str
    house_number: str    # e.g. "412"
    street_name: str     # e.g. "oak st"  (normalized, includes type abbrev)
    town: str            # e.g. "riverbend"  (empty if not stated)


def normalize_address(raw: Optional[str]) -> Optional[NormalizedAddress]:
    """
    Parse a free-text address into house number, street name, and town.

    Handles common street-type abbreviations.  Returns None if raw is None
    or empty.  town is extracted only when it comes after a comma or is
    recognisably a city name after the street.
    """
    if not raw:
        return None
    cleaned = _clean(raw)
    # remove punctuation except commas (keep for town split)
    # but keep hyphens in names
    cleaned = re.sub(r"[^\w\s,]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Split off town at comma
    town = ""
    if "," in cleaned:
        parts = cleaned.split(",", 1)
        cleaned = parts[0].strip()
        town = parts[1].strip()
        # town might have a state code at end, strip it
        town = re.sub(r"\s+[a-z]{2}$", "", town).strip()

    tokens = cleaned.split()

    # House number: leading digit token
    house_number = ""
    if tokens and re.match(r"^\d+$", tokens[0]):
        house_number = tokens.pop(0)

    # Normalize street-type tokens
    normalized_tokens = []
    for tok in tokens:
        normalized_tokens.append(_STREET_ABBREVS.get(tok, tok))

    street_name = " ".join(normalized_tokens)

    return NormalizedAddress(
        raw=raw,
        house_number=house_number,
        street_name=street_name,
        town=town,
    )


# ---------------------------------------------------------------------------
# Age overlap / gap
# ---------------------------------------------------------------------------

def ages_overlap(
    a_min: Optional[int], a_max: Optional[int],
    b_min: Optional[int], b_max: Optional[int],
) -> bool:
    """
    Return True if the two age ranges overlap.
    None means unbounded (elderly: age_min=65, age_max=None).
    """
    # If both have no info at all, treat as unknown -> overlap
    if a_min is None and a_max is None:
        return True
    if b_min is None and b_max is None:
        return True
    # Treat None max as very large
    a_lo = a_min if a_min is not None else 0
    a_hi = a_max if a_max is not None else 999
    b_lo = b_min if b_min is not None else 0
    b_hi = b_max if b_max is not None else 999
    return a_lo <= b_hi and b_lo <= a_hi


def age_gap(
    a_min: Optional[int], a_max: Optional[int],
    b_min: Optional[int], b_max: Optional[int],
) -> Optional[float]:
    """
    Minimum age distance between two ranges.
    Returns None when either range is completely unknown (both min and max None).
    Returns 0 if ranges overlap.
    """
    if (a_min is None and a_max is None) or (b_min is None and b_max is None):
        return None
    a_lo = a_min if a_min is not None else 0
    a_hi = a_max if a_max is not None else 999
    b_lo = b_min if b_min is not None else 0
    b_hi = b_max if b_max is not None else 999
    if a_lo <= b_hi and b_lo <= a_hi:
        return 0.0
    return float(min(abs(a_lo - b_hi), abs(b_lo - a_hi)))


# ---------------------------------------------------------------------------
# Fuzzy token matching (typo tolerance)
# ---------------------------------------------------------------------------

_FUZZY_MIN_TOKEN_LEN = 5   # only apply fuzzy matching to tokens of 5+ characters
_FUZZY_RATIO_THRESHOLD = 0.85  # difflib SequenceMatcher ratio threshold


def _one_edit_apart(a: str, b: str) -> bool:
    """True when a and b differ by exactly one substitution, insertion, deletion or adjacent swap."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diffs = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diffs) == 1:
            return True
        return (len(diffs) == 2 and diffs[1] == diffs[0] + 1
                and a[diffs[0]] == b[diffs[1]] and a[diffs[1]] == b[diffs[0]])
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    for i in range(len(long_)):
        if long_[:i] + long_[i + 1:] == short:
            return True
    return False


def fuzzy_tokens_match(a: str, b: str) -> bool:
    """
    Return True when two tokens are one typo apart, for tokens of 5+ characters.
    Exact matches also return True.

    One typo means one edit (substitution, insertion, deletion or adjacent swap),
    or a difflib ratio of 0.85 or more. The ratio alone misses a single wrong
    letter in a six-letter word ("marcjs" vs "marcus" is 0.83).
    """
    if a == b:
        return True
    if len(a) < _FUZZY_MIN_TOKEN_LEN or len(b) < _FUZZY_MIN_TOKEN_LEN:
        return False
    if _one_edit_apart(a, b):
        return True
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    return ratio >= _FUZZY_RATIO_THRESHOLD


def fuzzy_family_match(family_a: str, family_b: str) -> bool:
    """
    Return True when two family name tokens are an exact match or one typo apart.
    Both tokens must be 5+ characters for fuzzy comparison.
    """
    return fuzzy_tokens_match(family_a, family_b)


def fuzzy_street_match(street_a: str, street_b: str) -> bool:
    """
    Return True when two normalized street names are an exact or fuzzy match.
    Tokenises each name and checks whether all tokens match (exact or one typo apart).
    Both sides must have the same number of tokens.
    """
    if street_a == street_b:
        return True
    toks_a = street_a.split()
    toks_b = street_b.split()
    if len(toks_a) != len(toks_b):
        return False
    return all(fuzzy_tokens_match(ta, tb) for ta, tb in zip(toks_a, toks_b))
