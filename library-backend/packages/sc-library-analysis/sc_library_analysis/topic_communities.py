"""Topic communities over documented topic co-occurrence (SC-DISCOVERY-01 D-J; owner-approved candidate 2026-12-03).

Methods
- ``leiden`` (candidate): Leiden modularity optimisation on raw co-occurrence counts, using the established NetworkX
  implementation (``networkx.community.leiden_communities``, metric ``modularity``). NetworkX is an **optional**,
  version-pinned dependency (extra ``communities``); nothing else in the package needs it.
- ``connected-components`` (compatibility baseline and fallback): the existing rule, standard library only; at the
  same threshold it reproduces the corpus maps' union-find topic regions exactly.

Evidence per topic pair is the largest evidence count among the co-occurrence bases (publication and source span), so
a source-span co-occurrence, which is also a publication co-occurrence, is not counted twice. Every topic is a node;
topics without any qualifying edge are singleton communities, never dropped.

Reproducibility: nodes and edges enter the graph in sorted order and the seed is explicit, so a run is reproducible
from (input fingerprint, method, parameters, seed, NetworkX version). Stability: the run is repeated with consecutive
seeds; a topic's stability is the mean Jaccard overlap between its community in the primary run and its community in
each repeat (1 = always the same community).

Publications: a publication's primary community holds most of its topics (ties to the earlier, larger community);
every community holding at least ``min_secondary_share`` of its topics is listed as a secondary membership. Publications
without topics, and publications spanning communities, are reported explicitly.

Scientific boundary: communities are descriptive and exploratory partitions of editorial tag co-occurrence. They are
inferred topic relationships, not documented scientific evidence, and they are never promoted to knowledge-graph facts
by this module. Pure: plain data in, plain data out; no clock, I/O, network or environment access.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from hashlib import sha256
from typing import Any, Iterable

CONTRACT = "sc-library-topic-communities/1.0"
METHODS = ("leiden", "connected-components")
COOCCURRENCE_BASES = ("publication-topic-cooccurrence", "source-span-cooccurrence")
NETWORKX_PIN = "3.7"                  # matches the ``communities`` extra in pyproject.toml
NETWORKX_MINIMUM = (3, 5)             # first release with leiden_communities
DEFAULTS = {"method": "leiden", "resolution": 3.0, "min_cooccurrence": 1, "seed": 0, "stability_runs": 10,
            "min_secondary_share": 0.25}
LIMITATIONS = [
    "Topics are editorial tags and, where present, reviewed concepts; untagged publications cannot be placed.",
    "Communities are inferred from topic co-occurrence; they are not documented scientific evidence.",
    "A community is an exploratory grouping, not an established research area or affiliation.",
    "Publications often span communities; the primary community is a convenience, not a classification.",
    "Membership can change between runs; stability scores show how much.",
]
GUARDRAILS = {
    "descriptive_and_exploratory": True,
    "inferred_relationship_not_documented_evidence": True,
    "promoted_to_knowledge_graph": False,
    "automatic_promotion_allowed": False,
    "community_is_established_research_area": False,
}


class CommunityMethodUnavailable(RuntimeError):
    """Raised when Leiden is requested but the optional NetworkX dependency is missing or too old."""


# ------------------------------------------------------------------------------------------------ input

def pair_evidence(cooccurrence_edges: Iterable[dict[str, Any]], *, bases: Iterable[str] = COOCCURRENCE_BASES) -> dict[tuple[str, str], int]:
    """Evidence count per unordered topic pair: the largest count among the given co-occurrence bases."""
    allowed, best = set(bases), {}
    for e in cooccurrence_edges:
        if e.get("relationship_basis") not in allowed:
            continue
        a, b = str(e.get("source")), str(e.get("target"))
        if a == b:
            continue
        n = int(e.get("evidence_count") or round(float(e.get("weight") or 0.0)))
        key = (a, b) if a < b else (b, a)
        best[key] = max(best.get(key, 0), n)
    return best


def input_fingerprint(publication_topics: dict[str, list[str]], evidence: dict[tuple[str, str], int]) -> str:
    basis = {"publication_topics": {str(p): sorted(set(map(str, ts))) for p, ts in sorted(publication_topics.items())},
             "evidence": [[a, b, n] for (a, b), n in sorted(evidence.items())]}
    return sha256(json.dumps(basis, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ------------------------------------------------------------------------------------------------ methods

def _networkx():
    try:
        import networkx  # optional dependency (extra ``communities``)
    except ImportError as exc:  # pragma: no cover - exercised where networkx is absent
        raise CommunityMethodUnavailable(
            "Leiden needs the optional dependency: pip install 'sc-library-analysis[communities]' (Python 3.12+)") from exc
    version = tuple(int(x) for x in networkx.__version__.split(".")[:2] if x.isdigit())
    if version < NETWORKX_MINIMUM or not hasattr(networkx.community, "leiden_communities"):
        raise CommunityMethodUnavailable(f"networkx {networkx.__version__} has no Leiden implementation")
    return networkx


def _components(topics: list[str], evidence: dict[tuple[str, str], int], min_cooccurrence: int) -> list[set[str]]:
    parent = {t: t for t in topics}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for (a, b), n in evidence.items():
        if n >= min_cooccurrence and a in parent and b in parent:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
    groups = defaultdict(set)
    for t in topics:
        groups[find(t)].add(t)
    return list(groups.values())


def _leiden(nx, topics, evidence, min_cooccurrence, resolution, seed) -> list[set[str]]:
    g = nx.Graph()
    g.add_nodes_from(topics)  # sorted: insertion order is part of reproducibility
    g.add_weighted_edges_from(((a, b, float(n)) for (a, b), n in sorted(evidence.items()) if n >= min_cooccurrence),
                              weight="weight")
    return [set(c) for c in nx.community.leiden_communities(g, weight="weight", resolution=resolution, seed=seed,
                                                            metric="modularity")]


def _order(parts: list[set[str]], topic_publications: dict[str, int]) -> list[list[str]]:
    """Largest first by publications covered, then by topic count, then by smallest topic id (deterministic)."""
    return sorted((sorted(p) for p in parts),
                  key=lambda p: (-sum(topic_publications.get(t, 0) for t in p), -len(p), p[0]))


# ------------------------------------------------------------------------------------------------ main entry

def detect_topic_communities(publication_topics: dict[str, list[str]], cooccurrence_edges: list[dict[str, Any]], *,
                             method: str = DEFAULTS["method"], resolution: float = DEFAULTS["resolution"],
                             min_cooccurrence: int = DEFAULTS["min_cooccurrence"], seed: int = DEFAULTS["seed"],
                             stability_runs: int = DEFAULTS["stability_runs"],
                             min_secondary_share: float = DEFAULTS["min_secondary_share"],
                             fallback_to_components: bool = False) -> dict[str, Any]:
    """Topic communities with explicit parameters, seeds, stability and publication memberships.

    ``publication_topics`` maps each publication to its topics (include publications with no topics: they are
    reported, not dropped). ``cooccurrence_edges`` are the corpus maps' edge items. If Leiden is unavailable and
    ``fallback_to_components`` is true, the baseline runs instead and the result says so; otherwise an error is raised.
    """
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")
    if int(min_cooccurrence) < 1 or int(stability_runs) < 1 or not 0 < float(min_secondary_share) <= 1:
        raise ValueError("min_cooccurrence >= 1, stability_runs >= 1 and 0 < min_secondary_share <= 1 are required")
    min_cooccurrence, stability_runs = int(min_cooccurrence), int(stability_runs)
    evidence = pair_evidence(cooccurrence_edges)
    pub_topics = {str(p): list(dict.fromkeys(map(str, ts or []))) for p, ts in publication_topics.items()}
    topics = sorted({t for ts in pub_topics.values() for t in ts} | {t for pair in evidence for t in pair})
    topic_publications = Counter(t for ts in pub_topics.values() for t in ts)

    requested, fallback_reason, nx = method, None, None
    if method == "leiden":
        try:
            nx = _networkx()
        except CommunityMethodUnavailable as exc:
            if not fallback_to_components:
                raise
            method, fallback_reason = "connected-components", str(exc)

    if method == "leiden":
        seeds = [int(seed) + k for k in range(stability_runs)]
        runs = [_order(_leiden(nx, topics, evidence, min_cooccurrence, float(resolution), s), topic_publications) for s in seeds]
        algorithm = {"kind": "leiden", "name": "networkx.community.leiden_communities", "metric": "modularity",
                     "implementation_version": f"networkx {nx.__version__}", "pinned_version": f"networkx {NETWORKX_PIN}"}
        params = {"resolution": float(resolution), "min_cooccurrence": min_cooccurrence, "weight": "cooccurrence-count",
                  "evidence_per_pair": "max over bases", "bases": list(COOCCURRENCE_BASES)}
    else:
        seeds = [None]
        runs = [_order(_components(topics, evidence, min_cooccurrence), topic_publications)]
        algorithm = {"kind": "connected-components", "name": "union-find connected components", "metric": None,
                     "implementation_version": "standard library", "pinned_version": None}
        params = {"min_cooccurrence": min_cooccurrence, "evidence_per_pair": "max over bases", "bases": list(COOCCURRENCE_BASES)}

    primary = runs[0]
    community_of = {t: f"community:{i + 1}" for i, members in enumerate(primary) for t in members}
    members_of = {f"community:{i + 1}": members for i, members in enumerate(primary)}
    stability = _stability(primary, runs[1:]) if len(runs) > 1 else {}

    communities = []
    for cid, members in members_of.items():
        pubs = sorted({p for p, ts in pub_topics.items() if any(community_of[t] == cid for t in ts)})
        scores = [stability[t] for t in members if t in stability]
        communities.append({"id": cid, "topic_ids": members, "topics": len(members),
                            "publications_with_topics_here": len(pubs),
                            "stability_mean": round(sum(scores) / len(scores), 6) if scores else None})

    memberships, without, spanning = {}, [], 0
    for p, ts in sorted(pub_topics.items()):
        if not ts:
            without.append(p)
            continue
        counts = Counter(community_of[t] for t in ts)
        order = {cid: i for i, cid in enumerate(members_of)}
        ranked = sorted(counts, key=lambda c: (-counts[c], order[c]))
        first = ranked[0]
        shares = {c: round(counts[c] / len(ts), 6) for c in ranked}
        secondary = [{"community": c, "share": shares[c]} for c in ranked[1:] if counts[c] / len(ts) >= min_secondary_share]
        in_primary = [stability[t] for t in ts if community_of[t] == first and t in stability]
        spanning += len(ranked) > 1
        memberships[p] = {"primary": first, "primary_share": shares[first], "secondary": secondary,
                          "community_shares": shares, "spans_communities": len(ranked) > 1,
                          "primary_stability": round(sum(in_primary) / len(in_primary), 6) if in_primary else None}

    sizes = sorted((c["publications_with_topics_here"] for c in communities), reverse=True)
    placed = len(memberships)
    primary_sizes = Counter(m["primary"] for m in memberships.values())
    return {
        "schema": CONTRACT,
        "method": {"requested": requested, "used": method, "fallback_reason": fallback_reason, **algorithm},
        "parameters": params, "seed": seeds[0], "stability_seeds": seeds if method == "leiden" else [],
        "min_secondary_share": float(min_secondary_share),
        "input_fingerprint_sha256": input_fingerprint(pub_topics, evidence),
        "summary": {
            "publications": len(pub_topics), "publications_placed": placed, "publications_without_topics": len(without),
            "publications_spanning_communities": spanning, "topics": len(topics),
            "topics_without_qualifying_edge": len(set(topics) - {t for pair, n in evidence.items() if n >= min_cooccurrence for t in pair}),
            "communities": len(communities),
            "largest_primary_share": round(max(primary_sizes.values()) / placed, 6) if placed else None,
            "largest_community_publications_with_topics": sizes[0] if sizes else 0,
            "topic_stability_mean": round(sum(stability.values()) / len(stability), 6) if stability else None,
        },
        "communities": communities,
        "topic_memberships": {t: {"community": community_of[t], "stability": stability.get(t)} for t in topics},
        "publication_memberships": memberships,
        "publications_without_topics": without,
        "stability_semantics": ("mean Jaccard overlap between the topic's community in the primary run and in each "
                                "repeat run with consecutive seeds; 1 means always the same community") if stability else None,
        "limitations": list(LIMITATIONS),
        "guardrails": dict(GUARDRAILS),
    }


def _stability(primary: list[list[str]], repeats: list[list[list[str]]]) -> dict[str, float]:
    p_of = {t: i for i, members in enumerate(primary) for t in members}
    p_size = [len(m) for m in primary]
    totals: dict[str, float] = defaultdict(float)
    for run in repeats:
        r_of = {t: i for i, members in enumerate(run) for t in members}
        r_size = [len(m) for m in run]
        inter = Counter((p_of[t], r_of[t]) for t in p_of)
        for t, pi in p_of.items():
            ri = r_of[t]
            n = inter[(pi, ri)]
            totals[t] += n / (p_size[pi] + r_size[ri] - n)
    return {t: round(v / len(repeats), 6) for t, v in totals.items()}
