"""
eval/baselines.py

Oracle-mode baselines that read an answer key and produce a cases.json
that validates against contracts/case.schema.json.

Baselines
---------
baseline-exact-name
    Same lowercased, accent-stripped name → same case.

baseline-fuzzy-name
    Names with difflib.SequenceMatcher ratio ≥ 0.85 → same case (union-find).

baseline-llm-pairs
    Not implemented until the model is chosen in #21.

Case status logic (oracle mode)
    - Any mention with claim "found_safe" → pending_confirmation
    - Any mention with claim "needs_rescue" → needs_rescue
    - Otherwise → missing
    Priority: needs_rescue > pending_confirmation > missing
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


def _case_status(mention_claims: list[str]) -> str:
    """
    Derive case status from a list of claim strings.
    needs_rescue > pending_confirmation > missing
    found_safe → pending_confirmation
    """
    if "needs_rescue" in mention_claims:
        return "needs_rescue"
    if "found_safe" in mention_claims:
        return "pending_confirmation"
    return "missing"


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
) -> dict:
    """
    Build a case dict that validates against contracts/case.schema.json.
    Fields are populated from the first (or all) mentions in the cluster.
    """
    # Collect data from all mentions
    names = []
    needs_values: list[str] = []
    needs_sources: list[str] = []
    claims: list[str] = []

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
        claim = stated.get("claim", "missing")
        claims.append(claim)
        for need in stated.get("needs", []):
            if need not in needs_values:
                needs_values.append(need)
            needs_sources.append(mid)

    if first_name is None:
        first_name = ""
        first_name_src = mention_ids[0] if mention_ids else "unknown"

    status = _case_status(claims)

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
                "detail": f"oracle baseline",
            }
        ],
    }
    return case


# ---------------------------------------------------------------------------
# Baseline implementations
# ---------------------------------------------------------------------------

def baseline_exact_name(answer_key: dict) -> dict:
    """
    Group mentions by lowercased, accent-stripped name.
    """
    mentions = answer_key["mentions"]
    dataset = answer_key.get("dataset", "unknown")

    # Build mention_id -> mention mapping
    mentions_by_id: dict[str, dict] = {}
    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        mentions_by_id[mid] = m

    # Group by normalised name
    from collections import defaultdict
    name_groups: dict[str, list[str]] = defaultdict(list)
    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        name = _strip_accents(m["stated"].get("name", ""))
        name_groups[name].append(mid)

    cases = []
    for idx, (norm_name, mids) in enumerate(sorted(name_groups.items()), start=1):
        case_id = f"c-{idx:04d}"
        cases.append(_build_case(case_id, mids, mentions_by_id, dataset))

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "cases": cases,
    }


def baseline_fuzzy_name(answer_key: dict) -> dict:
    """
    Merge mentions whose lowercased+accent-stripped names have
    SequenceMatcher ratio ≥ 0.85 using union-find.
    """
    mentions = answer_key["mentions"]
    dataset = answer_key.get("dataset", "unknown")

    mentions_by_id: dict[str, dict] = {}
    mid_list: list[str] = []
    mid_to_norm_name: dict[str, str] = {}

    for m in mentions:
        mid = _mention_id(m["report_id"], m["n"])
        mentions_by_id[mid] = m
        mid_list.append(mid)
        mid_to_norm_name[mid] = _strip_accents(m["stated"].get("name", ""))

    uf = _UnionFind(mid_list)

    # O(n^2) but n is small for oracle baselines
    for i in range(len(mid_list)):
        for j in range(i + 1, len(mid_list)):
            a, b = mid_list[i], mid_list[j]
            na, nb = mid_to_norm_name[a], mid_to_norm_name[b]
            ratio = SequenceMatcher(None, na, nb).ratio()
            if ratio >= 0.85:
                uf.union(a, b)

    groups = uf.groups()

    cases = []
    for idx, mids in enumerate(sorted(groups.values(), key=lambda g: min(g)), start=1):
        case_id = f"c-{idx:04d}"
        cases.append(_build_case(case_id, sorted(mids), mentions_by_id, dataset))

    return {
        "contract_version": "1.0",
        "dataset": dataset,
        "generated_at": _now_iso(),
        "cases": cases,
    }


def baseline_llm_pairs(answer_key: dict) -> dict:  # noqa: ARG001
    raise NotImplementedError(
        "baseline-llm-pairs: model not yet chosen. See issue #21."
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

_BASELINES = {
    "baseline-exact-name": baseline_exact_name,
    "baseline-fuzzy-name": baseline_fuzzy_name,
    "baseline-llm-pairs": baseline_llm_pairs,
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run an oracle baseline on a dataset."
    )
    parser.add_argument(
        "--dataset", required=True,
        help="Path to dataset directory (must contain answer_key.json).",
    )
    parser.add_argument(
        "--system", required=True, choices=list(_BASELINES),
        help="Which baseline to run.",
    )
    parser.add_argument(
        "--out",
        help="Path to write the cases.json (default: stdout).",
    )
    args = parser.parse_args(argv)

    dataset_dir = Path(args.dataset)
    with open(dataset_dir / "answer_key.json") as f:
        answer_key = json.load(f)

    fn = _BASELINES[args.system]
    cases_data = fn(answer_key)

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
