"""Run extraction over a dataset of raw reports."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Optional

import jsonschema

from extract.fallback import fallback_parts
from extract.llm import Client, QuotaExceeded, make_client
from extract.prompt import LLM_SCHEMA, prompt_id, system_prompt, user_prompt
from extract.schema import age_range, grounded, map_needs, validate_record

# issue #108: the matcher read "the X boy" as first name "the", family "boy";
# 30 of 33 end_to_end wrong pairs on dev-messy came from this pattern.
_BOY_GIRL_RE = re.compile(
    r"^\s*(?:the[ \t]+)?(?!(the|a|an|mr\.?|mrs\.?|ms\.?|miss)([ \t]|$))([^\W\d_](?:[^\W\d_]|['\u2019.-])*)[ \t]+(boy|girl)\s*$",
    re.IGNORECASE | re.UNICODE,
)

_PERSON_CUES = (
    "her number", "his number", "her phone", "his phone", "her cell", "his cell",
    "su número", "su numero", "su teléfono", "su telefono", "phone:",
)
_REPORTER_CUES = (
    "callback", "call back", "cb ", "cb:", "call me", "contact", "reach me",
    "dm or call", "ph=", "caller", "reported by", "rp ", "rp=",
)


def _phone_owner(raw_text: str, phone: str) -> str:
    """'person', 'reporter' or 'unclear', from the 40 characters before the phone."""
    i = raw_text.find(phone)
    if i < 0:
        return "unclear"
    window = raw_text[max(0, i - 40):i].casefold()

    has_person = any(c in window for c in _PERSON_CUES)
    has_reporter = any(c in window for c in _REPORTER_CUES)

    if has_person and not has_reporter:
        return "person"
    if has_reporter and not has_person:
        return "reporter"

    # Both or neither: pick the cue whose last occurrence is closest to the phone
    last_person = max((window.rfind(c) for c in _PERSON_CUES), default=-1)
    last_reporter = max((window.rfind(c) for c in _REPORTER_CUES), default=-1)

    if last_person > last_reporter:
        return "person"
    if last_reporter > last_person:
        return "reporter"
    return "unclear"


class JsonlCache:
    def __init__(self, path: Optional[Path]) -> None:
        self._path = path
        self._data: dict[str, str] = {}
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                        self._data[obj["key"]] = obj["response"]
                    except (KeyError, json.JSONDecodeError):
                        pass

    def get(self, key: str) -> Optional[str]:
        return self._data.get(key)

    def put(self, key: str, response: str) -> None:
        self._data[key] = response
        if self._path is not None:
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"key": key, "response": response}, ensure_ascii=False) + "\n")


def cache_key(client_name: str, raw: dict, n_examples: int = 4) -> str:
    payload = json.dumps(
        [client_name, prompt_id(n_examples), raw["channel"], raw["raw_text"], raw.get("channel_fields")],
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _build_record(
    raw: dict,
    reporter: dict,
    mentions_no_ids: list[dict],
    flags: list[str],
    method: str,
    model: Optional[str],
) -> dict:
    """Assemble a report_record from parts (no validation)."""
    report_id = raw["report_id"]
    built_mentions = []
    for i, m in enumerate(mentions_no_ids, start=1):
        mention_id = f"{report_id}#{i}"
        age_text = m.get("age_text")
        age_min, age_max = age_range(age_text)
        mention = {
            "mention_id": mention_id,
            "name": m.get("name"),
            "aliases": m.get("aliases", []),
            "age_text": age_text,
            "age_min": age_min,
            "age_max": age_max,
            "sex": m.get("sex", "unknown"),
            "person_phone": m.get("person_phone"),
            "address_text": m.get("address_text"),
            "last_seen_text": m.get("last_seen_text"),
            "needs": m.get("needs", []),
            "claim": m.get("claim", "unknown"),
            "description": m.get("description"),
        }
        built_mentions.append(mention)

    record = {
        "contract_version": "1.0",
        "report_id": report_id,
        "channel": raw["channel"],
        "received_at": raw["received_at"],
        "raw_text": raw["raw_text"],
        "reporter": reporter,
        "mentions": built_mentions,
        "extraction": {
            "method": method,
            "model": model,
            "flags": flags,
        },
    }
    return record


def _make_fallback_record(raw: dict, extra_flags: list[str]) -> dict:
    reporter, mentions_no_ids, fallback_flags = fallback_parts(raw)
    flags = extra_flags + fallback_flags
    record = _build_record(raw, reporter, mentions_no_ids, flags, "fallback", None)
    _apply_no_mentions_and_empty_flags(record)
    return record


def _apply_no_mentions_and_empty_flags(record: dict) -> None:
    flags = record["extraction"]["flags"]
    if not record["mentions"]:
        if "no_mentions" not in flags:
            flags.append("no_mentions")
    for m in record["mentions"]:
        i = int(m["mention_id"].rsplit("#", 1)[1])
        if (
            m["name"] is None
            and m["age_text"] is None
            and m["person_phone"] is None
            and m["address_text"] is None
            and m["last_seen_text"] is None
        ):
            flag = f"empty_mention:m{i}"
            if flag not in flags:
                flags.append(flag)


def _llm_call(client: Client, raw: dict, n_examples: int = 4) -> str:
    return client.complete(system_prompt(n_examples), user_prompt(raw), LLM_SCHEMA)


def _try_parse_and_validate(response: str) -> Optional[dict]:
    """Return parsed object if valid against LLM_SCHEMA, else None."""
    try:
        obj = json.loads(response)
    except json.JSONDecodeError:
        return None
    try:
        jsonschema.validate(obj, LLM_SCHEMA)
    except jsonschema.ValidationError:
        return None
    return obj


def extract_report(raw: dict, client: Optional[Client], cache: "JsonlCache", n_examples: int = 4) -> dict:  # noqa: F821
    flags: list[str] = []

    # Step 1: no client → fallback
    if client is None:
        return _make_fallback_record(raw, [])

    # Step 2: try LLM (with one retry)
    key = cache_key(client.name, raw, n_examples)
    response = cache.get(key)
    parsed: Optional[dict] = None

    if response is not None:
        parsed = _try_parse_and_validate(response)
        if parsed is None:
            response = None  # treat as miss

    if parsed is None:
        # first attempt
        try:
            response = _llm_call(client, raw, n_examples)
            parsed = _try_parse_and_validate(response)
        except QuotaExceeded:
            raise
        except Exception:
            parsed = None
            response = None

        if parsed is None:
            # one retry
            try:
                response = _llm_call(client, raw, n_examples)
                parsed = _try_parse_and_validate(response)
            except QuotaExceeded:
                raise
            except Exception:
                parsed = None
                response = None

        if parsed is None:
            return _make_fallback_record(raw, ["llm_failed"])

        # only cache once it has parsed and validated
        cache.put(key, response)

    # Step 2b: normalize empty strings from LLM output to None
    _reporter_norm = ("name", "phone")
    _mention_norm = ("name", "age_text", "person_phone", "address_text", "last_seen_text", "description")
    reporter_norm = dict(parsed["reporter"])
    for field in _reporter_norm:
        val = reporter_norm.get(field)
        if isinstance(val, str) and val.strip() == "":
            reporter_norm[field] = None
    mentions_norm: list[dict] = []
    for m in parsed["mentions"]:
        m = dict(m)
        for field in _mention_norm:
            val = m.get(field)
            if isinstance(val, str) and val.strip() == "":
                m[field] = None
        m_name = m.get("name")
        if isinstance(m_name, str):
            _bg = _BOY_GIRL_RE.match(m_name)
            if _bg:
                m["name"] = _bg.group(3)
                if m.get("sex") == "unknown":
                    m["sex"] = "male" if _bg.group(4).lower() == "boy" else "female"
        orig_aliases = m.get("aliases", [])
        m["aliases"] = [a for a in orig_aliases if isinstance(a, str) and a.strip() != ""]
        mentions_norm.append(m)
    parsed = {"reporter": reporter_norm, "mentions": mentions_norm}

    # Step 3: grounding
    raw_text = raw["raw_text"]
    _REPORTER_GROUNDED = ("name", "phone")
    _MENTION_GROUNDED = ("name", "age_text", "person_phone", "address_text", "last_seen_text")

    reporter = dict(parsed["reporter"])
    for field in _REPORTER_GROUNDED:
        val = reporter.get(field)
        if isinstance(val, str) and val and not grounded(val, raw_text):
            reporter[field] = None
            flags.append(f"ungrounded:reporter.{field}")

    mentions_no_ids: list[dict] = []
    for i, m in enumerate(parsed["mentions"], start=1):
        m = dict(m)
        for field in _MENTION_GROUNDED:
            val = m.get(field)
            if isinstance(val, str) and val and not grounded(val, raw_text):
                m[field] = None
                flags.append(f"ungrounded:m{i}.{field}")
        # aliases
        orig_aliases = m.get("aliases", [])
        grounded_aliases = [a for a in orig_aliases if isinstance(a, str) and grounded(a, raw_text)]
        if len(grounded_aliases) < len(orig_aliases):
            m["aliases"] = grounded_aliases
            flags.append(f"ungrounded:m{i}.aliases")
        # needs grounding: drop any value not supported by the raw_text
        orig_needs = m.get("needs", [])
        allowed_needs = map_needs([raw_text])
        grounded_needs = [n for n in orig_needs if n in allowed_needs]
        if len(grounded_needs) < len(orig_needs):
            m["needs"] = grounded_needs
            flags.append(f"ungrounded:m{i}.needs")
        mentions_no_ids.append(m)

    # Guard: a phone written exactly once can't serve double duty as both reporter's and person's.
    # If the text repeats the phone (e.g. two occurrences), leave it alone.
    # Decide ownership by words in the 40 characters before the phone in raw_text.
    reporter_phone_to_clear = False
    for i, m in enumerate(mentions_no_ids, start=1):
        phone = m.get("person_phone")
        if (
            isinstance(phone, str)
            and phone
            and phone == reporter.get("phone")
            and raw_text.count(phone) == 1
        ):
            owner = _phone_owner(raw_text, phone)
            if owner == "person":
                reporter_phone_to_clear = True
                flags.append(f"phone_both_roles:m{i}:person")
            elif owner == "reporter":
                m["person_phone"] = None
                flags.append(f"phone_both_roles:m{i}:reporter")
            else:
                m["person_phone"] = None
                flags.append(f"phone_both_roles:m{i}:unclear")
    if reporter_phone_to_clear:
        reporter["phone"] = None

    # Step 4: build record
    record = _build_record(raw, reporter, mentions_no_ids, flags, "llm", client.name)
    _apply_no_mentions_and_empty_flags(record)

    # Step 7: validate; fall back if invalid
    errors = validate_record(record)
    if errors:
        flags.append("schema_invalid")
        fallback_record = _make_fallback_record(raw, ["schema_invalid"])
        fallback_errors = validate_record(fallback_record)
        if fallback_errors:
            raise RuntimeError(
                f"Both LLM and fallback records are invalid for {raw['report_id']}: "
                f"{fallback_errors}"
            )
        fallback_record["extraction"]["flags"] = (
            flags + fallback_record["extraction"]["flags"]
        )
        return fallback_record

    return record


def extract_dataset(
    reports: list[dict],
    client: Optional[Client],
    cache: "JsonlCache",
    limit: Optional[int] = None,
    n_examples: int = 4,
) -> list[dict]:
    subset = reports[:limit] if limit is not None else reports
    return [extract_report(raw, client, cache, n_examples) for raw in subset]


def main(argv=None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Extract report records from a dataset.")
    parser.add_argument("--dataset", required=True, help="Directory with reports.jsonl")
    parser.add_argument(
        "--client",
        required=True,
        help='ollama:<model> or "fallback"',
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--examples", type=int, default=4)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset)
    reports_path = dataset_dir / "reports.jsonl"
    reports = [json.loads(line) for line in reports_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    client = make_client(args.client)
    client_name = args.client

    out_path = Path(args.out) if args.out else Path("out") / dataset_dir.name / "records.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if client is None:
        cache = JsonlCache(None)
    else:
        safe_name = client_name.replace(":", "_").replace("/", "_")
        cache_path = Path("out") / dataset_dir.name / "cache" / f"{safe_name}.jsonl"
        cache = JsonlCache(cache_path)

    start = time.time()
    records = []
    subset = reports[: args.limit] if args.limit is not None else reports
    try:
        for raw in subset:
            records.append(extract_report(raw, client, cache, args.examples))
    except QuotaExceeded:
        with out_path.open("w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(
            f"Stopped: token quota reached after {len(records)} reports. "
            "Finished responses are cached; rerun later or use --client ollama:<model>.",
            file=sys.stderr,
        )
        sys.exit(2)
    elapsed = time.time() - start

    with out_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    n_total = len(records)
    n_llm = sum(1 for r in records if r["extraction"]["method"] == "llm")
    n_fallback = sum(1 for r in records if r["extraction"]["method"] == "fallback")

    flag_prefix_counts: Counter[str] = Counter()
    for r in records:
        for flag in r["extraction"]["flags"]:
            prefix = flag.split(":")[0]
            flag_prefix_counts[prefix] += 1

    avg_secs = elapsed / n_total if n_total else 0.0
    print(f"Reports: {n_total}  LLM: {n_llm}  Fallback: {n_fallback}")
    print(f"Avg seconds/report: {avg_secs:.3f}")
    if getattr(client, "tokens_used", None) is not None:
        print(f"Tokens used: {client.tokens_used}  calls: {client.calls}")
    print("Top flag prefixes:")
    for prefix, count in flag_prefix_counts.most_common(10):
        print(f"  {prefix}: {count}")
    print(f"Output: {out_path}")


if __name__ == "__main__":
    main()
