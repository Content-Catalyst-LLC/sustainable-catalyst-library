"""SC-DISCOVERY-01 D-J: focused checks on candidate methods (experiment; not part of the package).

* determinism: the same seed gives the same partition (twice, and in a fresh process via the main grid);
* connectedness: communities whose topics are not connected inside the community (a known Louvain defect);
* independent implementation: NetworkX Leiden versus leidenalg (GPL; local cross-check only);
* finer resolution grid and scaling with corpus size.
"""
from __future__ import annotations

import argparse
import json
import time

import networkx as nx

import dj_community_comparison as d
from sc_library_analysis import topic_map_evaluation as tme

CANDIDATES = [("leiden", "count", 1, 2.0), ("louvain", "count", 1, 2.0), ("leiden", "cosine", 1, 1.0),
              ("leiden", "association", 1, 1.0), ("louvain", "association", 1, 1.0)]


def disconnected(g, partition):
    groups = {}
    for t, c in partition.items():
        groups.setdefault(c, []).append(t)
    bad = [c for c, ts in groups.items() if len(ts) > 1 and not nx.is_connected(g.subgraph(ts))]
    return len(bad), sum(len(groups[c]) for c in bad)


def leidenalg_crosscheck(g, resolution, seed):
    import igraph as ig
    import leidenalg as la
    nodes = list(g.nodes)
    idx = {n: i for i, n in enumerate(nodes)}
    h = ig.Graph(n=len(nodes), edges=[(idx[a], idx[b]) for a, b in g.edges])
    h.es["w"] = [g[a][b]["w"] for a, b in g.edges]
    p = la.find_partition(h, la.RBConfigurationVertexPartition, weights="w", resolution_parameter=resolution,
                          seed=seed, n_iterations=-1)
    return {nodes[i]: f"c{k}" for k, members in enumerate(p) for i in members}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("graph"); ap.add_argument("out"); args = ap.parse_args()
    d.init(args.graph)
    ids = d.DATA["ids"]
    out = {"candidates": [], "resolution_grid": [], "scaling": {}}
    for method, weighting, th, res in CANDIDATES:
        g, counts = d.build_graph(ids, weighting=weighting, min_count=th)
        p1, p2 = d.detect(g, method, res, 0), d.detect(g, method, res, 0)
        n_bad, topics_bad = disconnected(g, p1)
        row = {"method": method, "weighting": weighting, "min_cooccurrence": th, "resolution": res,
               "same_seed_identical": p1 == p2, "disconnected_communities": n_bad, "topics_in_disconnected": topics_bad,
               "modularity_at_resolution": round(nx.community.modularity(g, [set(r["topic_ids"]) for r in d.regions(p1)], weight="w", resolution=res), 6)}
        if method == "leiden":
            q = leidenalg_crosscheck(g, res, 0)
            row["leidenalg"] = {"modularity_at_resolution": round(nx.community.modularity(g, [set(r["topic_ids"]) for r in d.regions(q)], weight="w", resolution=res), 6),
                                "topic_ari_vs_networkx": round(tme.ari(q, p1), 6), "communities": len(set(q.values())),
                                "networkx_communities": len(set(p1.values()))}
        out["candidates"].append(row)
    for method in ("leiden", "louvain"):
        for res in (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0):
            r = d.run_config((method, "count", 1, res)); r.pop("_partition_seed0")
            out["resolution_grid"].append({"method": method, "resolution": res, "largest": r["publication_level"]["largest_cluster_share"],
                                           "effective": r["publication_level"]["effective_clusters"],
                                           "internal_evidence_share": r["coherence"]["internal_evidence_share"],
                                           "concentration": r["coherence"]["publication_topic_concentration"],
                                           "seed_ari": r["stability"]["seed_publication_ari_mean"],
                                           "subsample_ari": r["stability"]["subsample_publication_ari_mean"],
                                           "moderate_cross_field": r["interdisciplinarity"]["moderate_cross_field_communities"],
                                           "publications_in_moderate_cross_field": r["interdisciplinarity"]["publications_in_moderate_cross_field"]})
    for cfg in (("components", "count", 2, None), ("leiden", "count", 1, 2.0), ("louvain", "count", 1, 2.0)):
        out["scaling"]["|".join(map(str, cfg))] = d.scaling(*cfg)
    json.dump(out, open(args.out, "w"), indent=1)
    print(json.dumps(out, indent=1)[:6000])


if __name__ == "__main__":
    main()
