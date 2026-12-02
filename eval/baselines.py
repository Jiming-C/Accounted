"""
eval/baselines.py

Baselines to compare the matcher against. Both produce a cases.json that
validates against contracts/case.schema.json.

    python -m eval.baselines --dataset generator/data/<dataset> \\
        --system baseline-exact-name --out <cases.json>
    python -m eval.baselines --dataset generator/data/<dataset> \\
        --system baseline-exact-name --mode end_to_end \\
        --records <records.jsonl> --out <cases.json>

Modes (same as matching.run)
----------------------------
oracle
    Reads the stated fields in answer_key.json. Never reads person_id.

end_to_end
    Reads only the extracted records, so it sees exactly what the matcher
    sees. Never opens answer_key.json. Case mention IDs are the records' own.

Baselines
---------
baseline-exact-name
    Same lowercased, accent-stripped name → same case.

baseline-fuzzy-name
    Names with difflib.SequenceMatcher ratio ≥ 0.85 → same case (union-find).

In both, a mention with no name is its own case. Two blanks aren't a match.
"""

from __future__ import annotations

import argparse
import json
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mention_id(report_id: str, n: int) -> str:
    return f"{report_id}#{n}"


def _strip_accents(s: str) -> str:
    """Remove diacritics and lower-case a string."""
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def case_status(
    mention_ids: list[str],
    claims: dict[str, str],
    received_at: dict[str, str],
) -> str:
    """
    Derive case status from the latest claim by received_at.

    Takes the most recent claim across all mention_ids (using received_at
    from reports.jsonl), ignoring the value "unknown".  Maps:
      found_safe    -> pending_confirmation
      needs_rescue  -> needs_rescue
      missing       -> missing
    No usable claim gives missing.

    The matcher (#24) must use the same rule so comparisons are fair.

    Parameters
    ----------
    mention_ids : list of mention IDs for the case (e.g. "r-000001#1")
    claims      : mapping from mention_id -> claim string
    received_at : mapping from mention_id -> ISO-8601 timestamp
    """
    latest_ts: str | None = None
    latest_claim: str | None = None

    for mid in mention_ids:
        claim = claims.get(mid)
        if claim is None or claim == "unknown":
            continue
        ts = received_at.get(mid, "")
        if latest_ts is None or ts > latest_ts:
            latest_ts = ts
            latest_claim = claim

    if latest_claim == "found_safe":
        return "pending_confirmation"
    if latest_claim == "needs_rescue":
        return "needs_rescue"
    return "missing"


def _normal_name(mention: dict) -> str:
    """Lowercased, accent-stripped name, or "" when the mention has none."""
    return _strip_accents(mention["stated"].get("name") or "").strip()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Union-Find
# ---------------------------------------------------------------------------

class _UnionFind:
    def __init__(self, items: list[str]) -> None:
        self._parent = {x: x for x in items}

    def find(self, x: str) -> str:
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[rb] = ra

    def groups(self) -> dict[str, list[str]]:
        from collections import defaultdict
        g: dict[str, list[str]] = defaultdict(list)
        for x in self._parent:
            g[self.find(x)].append(x)
        return dict(g)


# ---------------------------------------------------------------------------
# Build a minimal cases.json entry for one cluster
# ---------------------------------------------------------------------------

def _build_case(
    case_id: str,
    mention_ids: list[str],
    mentions_by_id: dict[str, dict],
    dataset: str,
    claims_map: dict[str, str],
    received_at_map: dict[str, str],
    history_detail: str = "oracle baseline",
) -> dict:
    """
    Build a case dict that validates against contracts/case.schema.json.
    Fields are populated from the first (or all) mentions in the cluster.
    """
    # Collect data from all mentions
    names = []
    needs_values: list[str] = []
    needs_sources: list[str] = []

    first_name = None
    first_name_src = None

    for mid in mention_ids:
        m = mentions_by_id.get(mid)
        if m is None:
            continue
        stated = m.get("stated", {})
        name = stated.get("name", "")
        if name:
            if first_name is None:
                first_name = name
                first_name_src = mid
            names.append((name, mid))
        for need in stated.get("needs", []):
            if need not in needs_values:
                needs_values.append(need)
            needs_sources.append(mid)

    if first_name is None:
        first_name = ""
        first_name_src = mention_ids[0] if mention_ids else "unknown"

    status = case_status(mention_ids, claims_map, received_at_map)

    # aliases: all distinct names except the first
    alias_values: list[str] = []
    alias_sources: list[str] = []
    seen_names = {first_name}
    for name, src in names[1:]:
        if name not in seen_names:
            seen_names.add(name)
            alias_values.append(name)
            alias_sources.append(src)

    case: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mention_ids": mention_ids,
        "fields": {
            "name": {
                "value": first_name,
                "sources": [first_name_src],
            },
            "aliases": {
                "value": alias_values,
                "sources": alias_sources,
            },
            "age": {
                "value": None,
                "sources": [],
            },
            "person_phone": {
                "value": None,
                "sources": [],
            },
            "address": {
                "value": None,
                "sources": [],
            },
            "last_seen": {
                "value": None,
                "sources": [],
            },
            "needs": {
                "value": needs_values,
                "sources": needs_sources,
            },
        },
        "conflicts": [],
        "confidence": 1.0,
        "history": [
            {
                "at": _now_iso(),
                "action": "create",
                "by": "system",
                "detail": history_detail,
            }
        ],
    }
    return case


# ---------------------------------------------------------------------------
# Baseline implementations
# ---------------------------------------------------------------------------

def _build_mention_maps(
    answer_key: dict,
    reports_jsonl_path: Path | None = None,
) -> tuple[dict[str, dict], dict[str, str], dict[str, str]]:
    """
    Build three mappings from the answer key (and optionally reports.jsonl):
      mentions_by_id  : mention_id -> mention dict
      claims_map      : mention_id -> claim string
      received_at_map : mention_id -> ISO-8601 timestamp (from reports.jsonl)
    """
    from collections import defaultdict as _dd  # local to avoid shadow

    mentions = answer_key["mentions"]
    mentions_by_id: dict[str, dict] = {}
    claims_map: dict[str, str] = {}

    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        mentions_by_id[mid] = m
        claims_map[mid] = m.get("stated", {}).get("claim", "missing")

    # Build received_at per report_id from reports.jsonl if available
    report_received_at: dict[str, str] = {}
    if reports_jsonl_path is not None and reports_jsonl_path.exists():
        with open(reports_jsonl_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                rid = rec.get("report_id", "")
                ts = rec.get("received_at", "")
                if rid and ts:
                    report_received_at[rid] = ts

    received_at_map: dict[str, str] = {}
    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        received_at_map[mid] = report_received_at.get(m["report_id"], "")

    return mentions_by_id, claims_map, received_at_map


def baseline_exact_name(
    answer_key: dict,
    reports_jsonl_path: Path | None = None,
    history_detail: str = "oracle baseline",
) -> dict:
    """
    Group mentions by lowercased, accent-stripped name.
    """
    mentions = answer_key["mentions"]
    dataset = answer_key.get("dataset", "unknown")

    mentions_by_id, claims_map, received_at_map = _build_mention_maps(
        answer_key, reports_jsonl_path
    )

    # Group by normalised name
    from collections import defaultdict
    name_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        name = _normal_name(m)
        # No name: key on the mention ID too, so it stays alone.
        name_groups[(name, "" if name else mid)].append(mid)

    cases = []
    for idx, (_, mids) in enumerate(sorted(name_groups.items()), start=1):
        case_id = f"c-{idx:04d}"
        cases.append(_build_case(
            case_id, mids, mentions_by_id, dataset, claims_map, received_at_map,
            history_detail,
        ))

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "cases": cases,
    }


def baseline_fuzzy_name(
    answer_key: dict,
    reports_jsonl_path: Path | None = None,
    history_detail: str = "oracle baseline",
) -> dict:
    """
    Merge mentions whose lowercased+accent-stripped names have
    SequenceMatcher ratio ≥ 0.85 using union-find.
    """
    mentions = answer_key["mentions"]
    dataset = answer_key.get("dataset", "unknown")

    mentions_by_id, claims_map, received_at_map = _build_mention_maps(
        answer_key, reports_jsonl_path
    )

    mid_list: list[str] = []
    mid_to_norm_name: dict[str, str] = {}

    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        mid_list.append(mid)
        mid_to_norm_name[mid] = _normal_name(m)

    uf = _UnionFind(mid_list)

    # O(n^2) but n is small (about 1,800 mentions per dataset)
    for i in range(len(mid_list)):
        for j in range(i + 1, len(mid_list)):
            a, b = mid_list[i], mid_list[j]
            na, nb = mid_to_norm_name[a], mid_to_norm_name[b]
            if not na or not nb:
                continue
            ratio = SequenceMatcher(None, na, nb).ratio()
            if ratio >= 0.85:
                uf.union(a, b)

    groups = uf.groups()

    cases = []
    for idx, mids in enumerate(sorted(groups.values(), key=lambda g: min(g)), start=1):
        case_id = f"c-{idx:04d}"
        cases.append(_build_case(
            case_id, sorted(mids), mentions_by_id, dataset, claims_map, received_at_map,
            history_detail,
        ))

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "cases": cases,
    }


def load_records_as_mentions(records_path: Path, dataset: str) -> dict:
    """
    Load extracted records (contracts/report_record.schema.json) in the shape
    the baselines read: {"dataset", "mentions": [{"report_id", "n", "stated"}]}.

    The extractor writes null where a report doesn't say, so a null name
    becomes "" and null needs become []. Mention IDs survive the round trip.
    """
    mentions: list[dict[str, Any]] = []
    with open(records_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            for m in json.loads(line).get("mentions", []):
                report_id, n = m["mention_id"].rsplit("#", 1)
                stated = {k: v for k, v in m.items() if k != "mention_id"}
                stated["name"] = stated.get("name") or ""
                stated["needs"] = stated.get("needs") or []
                stated["claim"] = stated.get("claim") or "unknown"
                mentions.append({"report_id": report_id, "n": n, "stated": stated})
    return {"dataset": dataset, "mentions": mentions}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

_BASELINES = {
    "baseline-exact-name": baseline_exact_name,
    "baseline-fuzzy-name": baseline_fuzzy_name,
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run a baseline on a dataset."
    )
    parser.add_argument(
        "--dataset", required=True,
        help="Path to dataset directory (oracle needs its answer_key.json).",
    )
    parser.add_argument(
        "--system", required=True, choices=list(_BASELINES),
        help="Which baseline to run.",
    )
    parser.add_argument(
        "--mode", default="oracle", choices=["oracle", "end_to_end"],
        help="oracle: answer-key stated fields. end_to_end: extracted records.",
    )
    parser.add_argument(
        "--records", type=Path, default=None,
        help="end_to_end only: records.jsonl to read "
             "(default: out/<dataset>/records.jsonl).",
    )
    parser.add_argument(
        "--out",
        help="Path to write the cases.json (default: stdout).",
    )
    args = parser.parse_args(argv)
    if args.records is not None and args.mode != "end_to_end":
        parser.error("--records only applies to --mode end_to_end")

    dataset_dir = Path(args.dataset)
    if args.mode == "end_to_end":
        # Records carry report_id and received_at on each line, so they stand
        # in for reports.jsonl too.
        timestamps_path = args.records or Path("out") / dataset_dir.name / "records.jsonl"
        if not timestamps_path.exists():
            parser.error(f"end_to_end needs extracted records; {timestamps_path} not found")
        source = load_records_as_mentions(timestamps_path, dataset_dir.name)
    else:
        timestamps_path = dataset_dir / "reports.jsonl"
        with open(dataset_dir / "answer_key.json") as f:
            source = json.load(f)

    cases_data = _BASELINES[args.system](
        source, timestamps_path, history_detail=f"{args.mode} baseline"
    )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w") as f:
            json.dump(cases_data, f, indent=2)
        print(f"Written: {out_path}")
    else:
        print(json.dumps(cases_data, indent=2))


if __name__ == "__main__":
    main()
