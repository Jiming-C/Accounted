"""
matching/cluster.py

Union-find clustering of mentions based on pair decisions.

Rule: before joining two clusters, check every cross-pair for a hard block.
If any cross-pair has a hard block, don't join; instead send that pair to review.

Links backed by the name alone (decide_pair's "corroborated" is False) are
applied last, after every corroborated link. They join cases only when none of
the cases they would connect disagree with each other (ages 5+ years apart,
different house numbers, or a hard block). Otherwise they go
to review: a report that only gives a name can't say which of two different
people with that name it means.
"""

from __future__ import annotations

from typing import Any

from itertools import combinations

from .normalize import age_gap, normalize_address
from .pair import decide_pair

# Two stated ages at least this far apart mean two people, for name-only links.
_AGE_DISAGREE_GAP = 5

NAME_ONLY_NOTE = (
    "Only the name links these reports, and cases with this name disagree on "
    "age or address, so a person decides which one it is."
)


class _UnionFind:
    def __init__(self, items: list[str]) -> None:
        self._parent = {x: x for x in items}
        self._rank: dict[str, int] = {x: 0 for x in items}

    def find(self, x: str) -> str:
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: str, b: str) -> bool:
        """Merge the sets containing a and b.  Returns True if they were different."""
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self._rank[ra] < self._rank[rb]:
            ra, rb = rb, ra
        self._parent[rb] = ra
        if self._rank[ra] == self._rank[rb]:
            self._rank[ra] += 1
        return True

    def groups(self) -> dict[str, list[str]]:
        from collections import defaultdict
        g: dict[str, list[str]] = defaultdict(list)
        for x in self._parent:
            g[self.find(x)].append(x)
        return dict(g)


def cross_cluster_hard_block(
    uf: _UnionFind,
    mid_a: str,
    mid_b: str,
    all_ids: list[str],
    mention_index: dict[str, dict[str, Any]],
    pair_results: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any] | None:
    """
    Check every pair across the clusters of mid_a and mid_b for a hard block.
    Returns the first blocked pair as {"pair", "result"}, or None when joining
    is allowed. pair_results caches decide_pair results by sorted pair.
    """
    root_a, root_b = uf.find(mid_a), uf.find(mid_b)
    cluster_a = [m for m in all_ids if uf.find(m) == root_a]
    cluster_b = [m for m in all_ids if uf.find(m) == root_b]
    for ma in cluster_a:
        for mb in cluster_b:
            key = (ma, mb) if ma < mb else (mb, ma)
            # Use cached result if available, otherwise compute
            if key in pair_results:
                xr = pair_results[key]
            else:
                xa = mention_index.get(key[0])
                xb = mention_index.get(key[1])
                if not (xa and xb):
                    continue
                xr = decide_pair(xa, xb)
                pair_results[key] = xr
            if xr["hard_block"]:
                return {"pair": key, "result": xr}
    return None


def cluster_mentions(
    mentions: list[dict[str, Any]],
    candidate_pairs: list[tuple[str, str]],
) -> tuple[list[list[str]], list[dict[str, Any]]]:
    """
    Run union-find over merge decisions.

    Before joining two existing clusters, check every cross-pair of mentions
    between them for a hard block.  If any hard block is found, don't join;
    send the pair to the blocked list.

    Parameters
    ----------
    mentions        : list of mention dicts (mention_id + stated)
    candidate_pairs : (mid_a, mid_b) pairs from blocking

    Returns
    -------
    clusters : list of clusters, each a list of mention_ids
    blocked  : list of dicts with keys:
                 pair        : (mid_a, mid_b)
                 result      : decide_pair result
    """
    mention_index: dict[str, dict[str, Any]] = {
        m["mention_id"]: m for m in mentions
    }
    all_ids = [m["mention_id"] for m in mentions]
    uf = _UnionFind(all_ids)

    # Store pair results for reference
    pair_results: dict[tuple[str, str], dict[str, Any]] = {}

    blocked: list[dict[str, Any]] = []
    review_pairs: list[dict[str, Any]] = []
    name_only: list[tuple[str, str, dict[str, Any]]] = []

    for mid_a, mid_b in candidate_pairs:
        a = mention_index.get(mid_a)
        b = mention_index.get(mid_b)
        if a is None or b is None:
            continue

        result = decide_pair(a, b)
        pair_results[(mid_a, mid_b)] = result

        if result["hard_block"]:
            blocked.append({"pair": (mid_a, mid_b), "result": result})
            continue

        if result["decision"] == "keep_apart":
            continue

        if result["decision"] == "review":
            review_pairs.append({"pair": (mid_a, mid_b), "result": result})
            continue

        # decision == "merge" on the name alone: apply after the corroborated links
        if not result.get("corroborated", True):
            name_only.append((mid_a, mid_b, result))
            continue

        # decision == "merge": check cross-cluster for hard blocks before joining
        if uf.find(mid_a) == uf.find(mid_b):
            continue   # already in the same cluster

        block = cross_cluster_hard_block(uf, mid_a, mid_b, all_ids, mention_index, pair_results)
        if block is not None:
            blocked.append(block)
            # Don't join; send original merge pair to review instead
            review_pairs.append({"pair": (mid_a, mid_b), "result": result})
            continue

        uf.union(mid_a, mid_b)

    _apply_name_only_links(
        uf, name_only, all_ids, mention_index, pair_results, blocked, review_pairs
    )

    # Build final clusters
    groups = uf.groups()
    clusters = [sorted(mids) for mids in groups.values()]

    # Attach review pairs to blocked list (for caller to handle separately)
    return clusters, blocked, review_pairs


def _disagree(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True when two mentions' stated details say they are different people."""
    if decide_pair(a, b)["hard_block"]:
        return True
    sa, sb = a.get("stated", a), b.get("stated", b)
    gap = age_gap(sa.get("age_min"), sa.get("age_max"), sb.get("age_min"), sb.get("age_max"))
    if gap is not None and gap >= _AGE_DISAGREE_GAP:
        return True
    # Two different house numbers mean two homes. Streets and towns alone
    # don't count: reports misspell them too often ("teresa ky", "Elmhavn"),
    # and "near the church" is not a home.
    na = normalize_address(sa.get("address_text"))
    nb = normalize_address(sb.get("address_text"))
    if na and nb and na.house_number and nb.house_number and na.house_number != nb.house_number:
        return True
    return False


def _apply_name_only_links(
    uf: _UnionFind,
    links: list[tuple[str, str, dict[str, Any]]],
    all_ids: list[str],
    mention_index: dict[str, dict[str, Any]],
    pair_results: dict[tuple[str, str], dict[str, Any]],
    blocked: list[dict[str, Any]],
    review_pairs: list[dict[str, Any]],
) -> None:
    """
    Group name-only links by the cases they connect. Join a group only when no
    two of its cases disagree; otherwise every link in it goes to review.
    """
    links = [(a, b, r) for a, b, r in links if uf.find(a) != uf.find(b)]
    if not links:
        return
    members: dict[str, list[str]] = {}
    for mid in all_ids:
        members.setdefault(uf.find(mid), []).append(mid)

    roots = sorted({uf.find(x) for a, b, _ in links for x in (a, b)})
    groups = _UnionFind(roots)
    for a, b, _ in links:
        groups.union(uf.find(a), uf.find(b))
    by_group: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for link in links:
        by_group.setdefault(groups.find(uf.find(link[0])), []).append(link)
    cases_in: dict[str, list[str]] = {}
    for r in roots:
        cases_in.setdefault(groups.find(r), []).append(r)

    for g, group_links in by_group.items():
        conflict = any(
            _disagree(mention_index[x], mention_index[y])
            for ca, cb in combinations(cases_in[g], 2)
            for x in members[ca]
            for y in members[cb]
        )
        if conflict:
            for a, b, r in group_links:
                # The name fits more than one case, so it can't back a merge with either.
                review_pairs.append({
                    "pair": (a, b),
                    "result": {
                        **r,
                        "decision": "review",
                        "reasons": list(r["reasons"]) + [NAME_ONLY_NOTE],
                        "suggest_merge": False,
                    },
                })
            continue
        for a, b, r in sorted(group_links, key=lambda link: (-link[2]["score"], link[0], link[1])):
            if uf.find(a) == uf.find(b):
                continue
            block = cross_cluster_hard_block(uf, a, b, all_ids, mention_index, pair_results)
            if block is not None:
                blocked.append(block)
                review_pairs.append({"pair": (a, b), "result": r})
                continue
            uf.union(a, b)
