"""
matching/cluster.py

Union-find clustering of mentions based on pair decisions.

Rule: before joining two clusters, check every cross-pair for a hard block.
If any cross-pair has a hard block, don't join; instead send that pair to review.
"""

from __future__ import annotations

from typing import Any

from .pair import decide_pair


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

    # Build final clusters
    groups = uf.groups()
    clusters = [sorted(mids) for mids in groups.values()]

    # Attach review pairs to blocked list (for caller to handle separately)
    return clusters, blocked, review_pairs
