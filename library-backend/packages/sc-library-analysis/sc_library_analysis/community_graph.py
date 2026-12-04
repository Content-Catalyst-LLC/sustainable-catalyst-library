"""Topic communities as shared research graphs (SC-DISCOVERY-01 D-J; SC-CONSOLIDATE-01 SC-COMM-01, X1).

One adapter from the authoritative community result (``topic_communities.detect_topic_communities``) to the existing
cross-product graph contract ``sc-shared-research-graph/1.0`` (Workspace ``shared_research_graph_runtime``), using the
optional community fields of contract revision 1.1. Research Library, Research Hub and Workspace render the same output
with the shared runtime; each product chooses its own presentation (colouring, entry point, project context).

Separation of science and presentation
- This module never detects communities and never recomputes evidence: it reads the result and the same pair
  evidence the result was computed from (``topic_communities.pair_evidence``), and selects bounded subgraphs.
- It emits data, not styling. Colours, themes, layout and which controls are shown belong to the product lens.
- Every relationship is marked inferred (``explicit: false``), carries its evidence count (``weight``) and an
  evidence-strength class, and topics or publications whose membership stability is below the threshold are marked
  ``uncertain``. The result's limitations and guardrails travel with every graph.

Optional fields (contract revision 1.1; all optional, so every 1.0 consumer can ignore them)
- graph: ``contractRevision``, ``communities`` (legend), ``semantics``, ``analysis`` (provenance of the result),
  ``limitations``, ``guardrails``.
- node: ``community``, ``secondaryCommunities`` ([{community, share}]), ``membershipStability`` (0..1 or null),
  ``uncertain``.
- edge: ``weight`` (number), ``weightBasis``, ``evidenceStrength``, ``share``, ``uncertain``, ``directed`` (false for
  symmetric co-occurrence and adjacency).

Standard library only; deterministic; no I/O.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Iterable

GRAPH_SCHEMA = "sc-shared-research-graph/1.0"
CONTRACT_REVISION = "1.1"
UNCERTAIN_BELOW = 0.5
REL_COOCCURS = "co-occurs-with"
REL_REPRESENTATIVE = "representative-of"
REL_PRIMARY = "primary-member-of"
REL_SECONDARY = "secondary-member-of"
REL_ADJACENT = "adjacent-community"
STRENGTHS = ("single-publication", "moderate", "strong")
WEIGHT_BASIS = "topic co-occurrence count (max over publication and source-span bases)"


def _labels(topic_labels: dict[str, str], t: str) -> str:
    return str(topic_labels.get(t) or t)


def _uncertain(stability: float | None, threshold: float) -> bool:
    return stability is not None and stability < threshold


class _Index:
    """Read-only lookups over one result and its evidence (no recomputation of communities)."""

    def __init__(self, result: dict[str, Any], evidence: dict[tuple[str, str], int],
                 publication_topics: dict[str, list[str]] | None, topic_labels: dict[str, str]):
        if not isinstance(result, dict) or "communities" not in result or "topic_memberships" not in result:
            raise ValueError("result must be the output of topic_communities.detect_topic_communities")
        self.result = result
        self.labels = topic_labels
        self.community_of = {t: m["community"] for t, m in result["topic_memberships"].items()}
        self.stability = {t: m.get("stability") for t, m in result["topic_memberships"].items()}
        self.rows = {c["id"]: c for c in result["communities"]}
        self.order = {c["id"]: i for i, c in enumerate(result["communities"])}
        self.min_edge = int(result.get("parameters", {}).get("min_cooccurrence", 1))
        self.adj: dict[str, dict[str, int]] = defaultdict(dict)
        self.within: Counter = Counter()
        self.between: Counter = Counter()
        for (a, b), n in evidence.items():
            if n < self.min_edge or a not in self.community_of or b not in self.community_of:
                continue
            self.adj[a][b] = n
            self.adj[b][a] = n
            ca, cb = self.community_of[a], self.community_of[b]
            if ca == cb:
                self.within[a] += n
                self.within[b] += n
            else:
                self.between[tuple(sorted((ca, cb), key=self.order.get))] += n
        self.topic_publications = Counter(t for ts in (publication_topics or {}).values() for t in dict.fromkeys(ts or []))
        self.memberships = result.get("publication_memberships", {})

    def community_label(self, cid: str, n: int = 3) -> str:
        members = self.rows[cid]["topic_ids"]
        top = sorted(members, key=lambda t: (-self.topic_publications[t], -self.within[t], _labels(self.labels, t)))[:n]
        return " · ".join(_labels(self.labels, t) for t in top) or cid

    def representatives(self, cid: str) -> list[str]:
        return sorted(self.rows[cid]["topic_ids"], key=lambda t: (-self.within[t], -self.topic_publications[t], _labels(self.labels, t)))


def _strength(n: int, strong_cut: int) -> str:
    if n <= 1:
        return "single-publication"
    return "strong" if n >= strong_cut else "moderate"


def _strong_cut(weights: list[int]) -> int:
    if not weights:
        return 3
    w = sorted(weights)
    return max(3, w[min(len(w) - 1, (3 * len(w)) // 4)])


def _legend(ix: _Index, cids: Iterable[str], threshold: float) -> list[dict[str, Any]]:
    out = []
    for cid in sorted(set(cids), key=ix.order.get):
        row = ix.rows[cid]
        out.append({"id": cid, "label": ix.community_label(cid), "topics": row["topics"],
                    "publications": row["publications_with_topics_here"], "membershipStability": row.get("stability_mean"),
                    "uncertain": _uncertain(row.get("stability_mean"), threshold)})
    return out


def _envelope(ix: _Index, graph_id: str, title: str, nodes: list, edges: list, legend: list, threshold: float,
              product: str) -> dict[str, Any]:
    r = ix.result
    return {
        "schema": GRAPH_SCHEMA,
        "contractRevision": CONTRACT_REVISION,
        "graphId": graph_id,
        "sourceProduct": product,
        "project": {"id": graph_id, "title": title},
        "lens": "knowledge",
        "ownership": "public-corpus-analysis",
        "visibility": "review-local",
        "graphFingerprint": r.get("input_fingerprint_sha256"),
        "communities": legend,
        "semantics": {
            "community": f"{r['method']['used']} community from {r.get('schema')}; an exploratory grouping, not an established research area",
            "edgeWeight": WEIGHT_BASIS,
            "evidenceStrength": {"single-publication": "evidence count 1", "moderate": "between 2 and the strong cut",
                                 "strong": "at least max(3, 75th percentile of the community's internal weights)"},
            "membershipStability": r.get("stability_semantics") or "not measured for this method",
            "uncertainBelow": threshold,
            "secondaryMinShare": r.get("min_secondary_share"),
            "explicit": "false for every relationship: all are inferred from co-occurrence, none is documented evidence",
        },
        "analysis": {"contract": r.get("schema"), "method": r["method"].get("used"), "algorithm": r["method"].get("name"),
                     "parameters": r.get("parameters"), "seed": r.get("seed"),
                     "inputFingerprintSha256": r.get("input_fingerprint_sha256")},
        "limitations": list(r.get("limitations") or []),
        "guardrails": {**(r.get("guardrails") or {}), "promotedToKnowledgeGraph": False},
        "nodes": nodes,
        "edges": edges,
    }


def _topic_node(ix: _Index, t: str, threshold: float) -> dict[str, Any]:
    s = ix.stability.get(t)
    return {"id": t, "kind": "topic", "label": _labels(ix.labels, t), "community": ix.community_of[t],
            "membershipStability": s, "uncertain": _uncertain(s, threshold), "publications": ix.topic_publications[t],
            "summary": (f"{ix.topic_publications[t]} publications; co-occurrence inside its community {ix.within[t]}; "
                        f"membership stability {'not measured' if s is None else round(s, 2)}"
                        f"{' (uncertain)' if _uncertain(s, threshold) else ''}.")}


def _publication_node(ix: _Index, p: str, meta: dict[str, Any] | None, threshold: float) -> dict[str, Any]:
    m = ix.memberships[p]
    meta = meta or {}
    s = m.get("primary_stability")
    secondary = [{"community": x["community"], "share": x["share"]} for x in m.get("secondary", [])]
    return {"id": f"publication:{p}" if not str(p).startswith("publication:") else p, "kind": "publication",
            "label": str(meta.get("title") or p), "community": m["primary"], "primaryShare": m["primary_share"],
            "secondaryCommunities": secondary, "membershipStability": s, "uncertain": _uncertain(s, threshold),
            "field": meta.get("field"), "series": meta.get("series"), "recordId": p,
            "summary": (f"Primary community share {m['primary_share']}; "
                        f"{len(secondary)} secondary communit{'y' if len(secondary) == 1 else 'ies'}; "
                        f"stability of its topics there {'not measured' if s is None else round(s, 2)}.")}


def community_graph(result: dict[str, Any], evidence: dict[tuple[str, str], int], *, community: str,
                    publication_topics: dict[str, list[str]], topic_labels: dict[str, str],
                    publication_meta: dict[str, dict[str, Any]] | None = None, max_topics: int = 40,
                    max_publications: int = 10, max_secondary_publications: int = 6, max_neighbours: int = 6,
                    representatives: int = 5, uncertain_below: float = UNCERTAIN_BELOW,
                    product: str = "library") -> dict[str, Any]:
    """One community as a bounded shared graph: its topics, strongest internal co-occurrence, neighbouring
    communities, primary-member publications and publications from other communities that list it as secondary."""
    ix = _Index(result, evidence, publication_topics, topic_labels)
    if community not in ix.rows:
        raise ValueError(f"unknown community {community!r}")
    meta = publication_meta or {}
    row = ix.rows[community]
    keep = ix.representatives(community)[:max(1, int(max_topics))]
    kset = set(keep)
    pairs = sorted(((a, b, ix.adj[a][b]) for a in keep for b in ix.adj[a] if b in kset and a < b),
                   key=lambda x: (-x[2], x[0], x[1]))
    cut = _strong_cut([n for _, _, n in pairs])
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    s = row.get("stability_mean")
    nodes.append({"id": community, "kind": "community", "label": ix.community_label(community), "community": community,
                  "membershipStability": s, "uncertain": _uncertain(s, uncertain_below),
                  "topics": row["topics"], "publications": row["publications_with_topics_here"],
                  "summary": (f"{row['topics']} topics, {row['publications_with_topics_here']} publications with topics here; "
                              f"mean topic stability {'not measured' if s is None else round(s, 2)}. "
                              "Inferred grouping, not an established research area.")})
    nodes.extend(_topic_node(ix, t, uncertain_below) for t in keep)
    for t in keep[:max(0, int(representatives))]:
        edges.append({"source": t, "target": community, "relation": REL_REPRESENTATIVE, "explicit": False})
    for a, b, n in pairs:
        edges.append({"source": a, "target": b, "relation": REL_COOCCURS, "explicit": False, "directed": False, "weight": n,
                      "weightBasis": WEIGHT_BASIS, "evidenceStrength": _strength(n, cut),
                      "uncertain": _uncertain(ix.stability.get(a), uncertain_below) or _uncertain(ix.stability.get(b), uncertain_below)})
    neighbours = sorted(((n, o) for pair, n in ix.between.items() if community in pair
                         for o in pair if o != community), key=lambda x: (-x[0], ix.order[x[1]]))[:max(0, int(max_neighbours))]
    for n, o in neighbours:
        os_ = ix.rows[o].get("stability_mean")
        nodes.append({"id": o, "kind": "community", "label": ix.community_label(o), "community": o,
                      "membershipStability": os_, "uncertain": _uncertain(os_, uncertain_below),
                      "summary": f"Neighbouring community; co-occurrence evidence with the focus community {n}."})
        edges.append({"source": community, "target": o, "relation": REL_ADJACENT, "explicit": False, "directed": False, "weight": n,
                      "weightBasis": WEIGHT_BASIS, "evidenceStrength": _strength(n, cut)})
    shown = {x["id"] for x in nodes}
    primary = sorted((p for p, m in ix.memberships.items() if m["primary"] == community),
                     key=lambda p: (-ix.memberships[p]["primary_share"], p))[:max(0, int(max_publications))]
    incoming = sorted((p for p, m in ix.memberships.items() if any(x["community"] == community for x in m.get("secondary", []))),
                      key=lambda p: (-next(x["share"] for x in ix.memberships[p]["secondary"] if x["community"] == community), p))
    incoming = incoming[:max(0, int(max_secondary_publications))]
    for p, rel in [(p, REL_PRIMARY) for p in primary] + [(p, REL_SECONDARY) for p in incoming]:
        node = _publication_node(ix, p, meta.get(p), uncertain_below)
        nodes.append(node)
        m = ix.memberships[p]
        share = m["primary_share"] if rel == REL_PRIMARY else next(x["share"] for x in m["secondary"] if x["community"] == community)
        edges.append({"source": node["id"], "target": community, "relation": rel, "explicit": False, "share": share})
        if rel == REL_SECONDARY and m["primary"] in shown:
            edges.append({"source": node["id"], "target": m["primary"], "relation": REL_PRIMARY, "explicit": False,
                          "share": m["primary_share"]})
    legend = _legend(ix, [x["community"] for x in nodes if x.get("community")], uncertain_below)
    return _envelope(ix, f"{product}:topic-community:{community}", ix.community_label(community), nodes, edges, legend,
                     uncertain_below, product)


def community_overview_graph(result: dict[str, Any], evidence: dict[tuple[str, str], int], *,
                             publication_topics: dict[str, list[str]], topic_labels: dict[str, str],
                             communities: Iterable[str] | None = None, publications: Iterable[str] | None = None,
                             publication_meta: dict[str, dict[str, Any]] | None = None, max_communities: int = 40,
                             max_links_per_community: int = 4, min_publications: int = 1,
                             uncertain_below: float = UNCERTAIN_BELOW, product: str = "library",
                             title: str | None = None) -> dict[str, Any]:
    """Communities as nodes, linked by between-community co-occurrence.

    ``communities`` selects communities explicitly. ``publications`` (for example a Workspace project's sources that
    are public corpus records) selects the communities those publications belong to and adds them as nodes with their
    primary and secondary memberships. Otherwise the largest communities are shown."""
    ix = _Index(result, evidence, publication_topics, topic_labels)
    meta = publication_meta or {}
    pubs = [p for p in dict.fromkeys(publications or []) if p in ix.memberships]
    if communities is not None:
        chosen = [c for c in dict.fromkeys(communities) if c in ix.rows]
    elif pubs:
        chosen = list(dict.fromkeys(c for p in pubs for c in [ix.memberships[p]["primary"]] +
                                    [x["community"] for x in ix.memberships[p].get("secondary", [])]))
    else:
        chosen = [c["id"] for c in result["communities"] if c["publications_with_topics_here"] >= min_publications]
    chosen = sorted(chosen, key=ix.order.get)[:max(1, int(max_communities))]
    cset = set(chosen)
    links = sorted(((n, a, b) for (a, b), n in ix.between.items() if a in cset and b in cset), key=lambda x: (-x[0], ix.order[x[1]], ix.order[x[2]]))
    per: Counter = Counter()
    kept = []
    for n, a, b in links:
        if per[a] < max_links_per_community or per[b] < max_links_per_community:
            kept.append((n, a, b))
            per[a] += 1
            per[b] += 1
    cut = _strong_cut([n for n, _, _ in kept])
    nodes = []
    for cid in chosen:
        row = ix.rows[cid]
        s = row.get("stability_mean")
        nodes.append({"id": cid, "kind": "community", "label": ix.community_label(cid), "community": cid,
                      "membershipStability": s, "uncertain": _uncertain(s, uncertain_below), "topics": row["topics"],
                      "publications": row["publications_with_topics_here"],
                      "summary": (f"{row['topics']} topics, {row['publications_with_topics_here']} publications with topics here; "
                                  f"mean topic stability {'not measured' if s is None else round(s, 2)}.")})
    edges = [{"source": a, "target": b, "relation": REL_ADJACENT, "explicit": False, "directed": False, "weight": n,
              "weightBasis": WEIGHT_BASIS, "evidenceStrength": _strength(n, cut)} for n, a, b in kept]
    for p in pubs:
        node = _publication_node(ix, p, meta.get(p), uncertain_below)
        nodes.append(node)
        m = ix.memberships[p]
        edges.append({"source": node["id"], "target": m["primary"], "relation": REL_PRIMARY, "explicit": False,
                      "share": m["primary_share"]})
        for x in m.get("secondary", []):
            if x["community"] in cset:
                edges.append({"source": node["id"], "target": x["community"], "relation": REL_SECONDARY,
                              "explicit": False, "share": x["share"]})
    legend = _legend(ix, chosen, uncertain_below)
    return _envelope(ix, f"{product}:topic-community-overview", title or "Topic communities", nodes, edges, legend,
                     uncertain_below, product)
