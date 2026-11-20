"""Prompt construction for LLM-based extraction."""
from __future__ import annotations

import json

from extract.schema import CONTRACTS, NEEDS

PROMPT_VERSION = "v2"

# JSON schema for what the LLM returns.
LLM_SCHEMA: dict = {
    "type": "object",
    "required": ["reporter", "mentions"],
    "additionalProperties": False,
    "properties": {
        "reporter": {
            "type": "object",
            "required": ["name", "relationship", "knows_person", "phone"],
            "additionalProperties": False,
            "properties": {
                "name": {"type": ["string", "null"]},
                "relationship": {
                    "type": "string",
                    "enum": [
                        "self",
                        "family",
                        "friend",
                        "neighbor",
                        "coworker",
                        "volunteer",
                        "official",
                        "stranger",
                        "unknown",
                    ],
                },
                "knows_person": {"type": "boolean"},
                "phone": {"type": ["string", "null"]},
            },
        },
        "mentions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "name",
                    "aliases",
                    "age_text",
                    "sex",
                    "person_phone",
                    "address_text",
                    "last_seen_text",
                    "needs",
                    "claim",
                    "description",
                ],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": ["string", "null"]},
                    "aliases": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "age_text": {"type": ["string", "null"]},
                    "sex": {
                        "type": "string",
                        "enum": ["female", "male", "unknown"],
                    },
                    "person_phone": {"type": ["string", "null"]},
                    "address_text": {"type": ["string", "null"]},
                    "last_seen_text": {"type": ["string", "null"]},
                    "needs": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(NEEDS)},
                    },
                    "claim": {
                        "type": "string",
                        "enum": ["missing", "needs_rescue", "found_safe", "unknown"],
                    },
                    "description": {"type": ["string", "null"]},
                },
            },
        },
    },
}

# Keys to drop from a mention when building the LLM example (code adds these).
_MENTION_DROP = {"mention_id", "age_min", "age_max"}
# Keys to drop from the top-level record for the LLM example.
_RECORD_DROP = {"contract_version", "report_id", "received_at", "raw_text", "extraction"}


def _reduce_record(record: dict) -> dict:
    """Strip keys the LLM must not produce; keep reporter + mentions."""
    out: dict = {}
    for k, v in record.items():
        if k in _RECORD_DROP:
            continue
        if k == "mentions":
            out[k] = [
                {mk: mv for mk, mv in m.items() if mk not in _MENTION_DROP}
                for m in v
            ]
        else:
            out[k] = v
    return out


def _load_example(channel: str) -> tuple[dict, dict]:
    """Return (raw_report, reduced_record) for a channel."""
    raw = json.loads(
        (CONTRACTS / "examples" / f"raw_report_{channel}.json").read_text(encoding="utf-8")
    )
    record = json.loads(
        (CONTRACTS / "examples" / f"report_record_{channel}.json").read_text(encoding="utf-8")
    )
    return raw, _reduce_record(record)


_EXAMPLE_CHANNELS = ("hotline", "sheet", "social", "211")


def prompt_id(n_examples: int = 4) -> str:
    return f"{PROMPT_VERSION}-ex{n_examples}"


def system_prompt(n_examples: int = 4) -> str:
    lines: list[str] = []
    lines.append(
        "You extract missing-person information from disaster-relief reports and return JSON."
    )
    lines.append("")
    lines.append("Rules:")
    lines.append(
        "- One mention per person the report names as missing, needing rescue, or found safe, "
        "in order of first appearance. The reporter is NOT a mention unless they report themselves."
    )
    lines.append(
        "- Copy every string exactly as written in the report: same spelling, case, punctuation "
        "and accents. Never correct, translate or complete a value. Use null when the report "
        "doesn't say."
    )
    lines.append("- Phones: decide whose each phone is before filling any phone field.")
    lines.append(
        "  - reporter.phone: a phone written next to the reporter or caller, or labeled as theirs:"
        " after the reporter's name, 'callback', 'cb', 'contact', 'call me', 'reach me at', or in"
        " a 'Reported by'/'Contact' field."
    )
    lines.append(
        "  - person_phone: only a phone the text ties to the missing person: 'her number',"
        " 'his cell', 'su número', a Phone field in that person's row, or a phone written right"
        " after that person's details with nothing linking it to the reporter."
    )
    lines.append(
        "  - If a phone could belong to either, or the text doesn't say, put it in reporter.phone"
        " when it sits next to the reporter, otherwise leave person_phone null."
        " A wrong person_phone is worse than a missing one."
    )
    lines.append(
        "  - Never copy the same phone into both reporter.phone and person_phone unless the text"
        " says the person can be reached at the reporter's number."
    )
    lines.append(
        "- address_text is where the person lives. last_seen_text is where they were last seen "
        "or staying. Keep them separate."
    )
    lines.append(
        "- claim: missing = can't be reached or located; needs_rescue = trapped, stranded or "
        "needs help now; found_safe = reported safe or located; unknown = none of these."
    )
    lines.append(
        "- knows_person is false only when the reporter saw the name in a post or heard it "
        "secondhand."
    )
    lines.append(
        f"- needs: only values from the allowed list: {list(NEEDS)}. "
        "Anything else useful goes in description."
    )

    channels = _EXAMPLE_CHANNELS[:n_examples]
    if channels:
        lines.append("")
        lines.append("Examples:")
        for channel in channels:
            raw, reduced = _load_example(channel)
            lines.append("")
            lines.append(f"Channel: {raw['channel']}")
            lines.append(f"Report:\n{raw['raw_text']}")
            lines.append("Output:")
            lines.append(json.dumps(reduced, indent=2, ensure_ascii=False))

    return "\n".join(lines)


def user_prompt(raw: dict) -> str:
    parts: list[str] = []
    parts.append(f"Channel: {raw['channel']}")
    if raw.get("channel_fields"):
        parts.append(f"Fields: {json.dumps(raw['channel_fields'], ensure_ascii=False)}")
    parts.append(f"Report:\n{raw['raw_text']}")
    return "\n".join(parts)
