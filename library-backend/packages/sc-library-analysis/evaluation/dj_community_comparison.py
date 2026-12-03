"""SC-DISCOVERY-01 D-J: comparative evaluation of topic community methods (experiment; not part of the package).

Compares, on the topic co-occurrence graph produced by the existing Library builder (unchanged):
  * the existing method: connected components over co-occurrence evidence >= threshold (baseline);
  * Louvain and Leiden modularity optimisation (NetworkX reference implementations; BSD-3-Clause), on raw counts,
    cosine-normalised and association-strength-normalised weights, at several resolutions and thresholds.

Every topic in the evaluated publication set is a node, so isolated topics count as singletons for every method and
coverage is comparable. Coherence is always measured on the raw co-occurrence counts, whatever weighting the method
used. Agreement with field and series uses ``sc_library_analysis.topic_map_evaluation`` (B7) and is descriptive only.

Input: the JSON written by ``dj_extract_graph.py`` (local data; never committed). Output: one JSON results file.
Experiment-only dependencies: networkx (all methods); leidenalg + igraph only for the optional cross-check (GPL, local).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import random
import resource
import statistics
import time
from collections import Counter, defaultdict
from itertools import combinations
from multiprocessing import Pool

import networkx as nx

from sc_library_analysis import topic_map_evaluation as tme

WEIGHTINGS = ("count", "cosine", "association")
RESOLUTIONS = (0.5, 1.0, 2.0, 4.0)
THRESHOLDS = (1, 2)
SEEDS = tuple(range(10))
SUBSAMPLES = 5
SUBSAMPLE_SHARE = 0.8

DATA: dict = {}


# ---------------------------------------------------------------------------------------------------- graph

def cooccurrence(pub_ids, first14):
    counts, freq = Counter(), Counter()
    for p in pub_ids:
        topics = first14.get(p) or []
        freq.update(topics)
        for a, b in combinations(topics, 2):
            counts[(a, b) if a < b else (b, a)] += 1
    return counts, freq


def build_graph(pub_ids, *, weighting="count", min_count=1):
    first14 = DATA["first14"]
    counts, freq = cooccurrence(pub_ids, first14)
    n_pubs = sum(1 for p in pub_ids if first14.get(p))
    g = nx.Graph()
    topics = {t for p in pub_ids for t in DATA["pub_topics"].get(p, [])}
    g.add_nodes_from(sorted(topics))
    for (a, b), c in counts.items():
        if c < min_count:
            continue
        if weighting == "count":
            w = float(c)
        elif weighting == "cosine":
            w = c / math.sqrt(freq[a] * freq[b])
        elif weighting == "association":
            w = c * n_pubs / (freq[a] * freq[b])
        else:
            raise ValueError(weighting)
        g.add_edge(a, b, w=w, c=c)
    return g, counts


# ---------------------------------------------------------------------------------------------------- methods

def detect(g, method, resolution, seed):
    if method == "components":
        parts = [set(c) for c in nx.connected_components(g)]
    elif method == "louvain":
        parts = nx.community.louvain_communities(g, weight="w", resolution=resolution, seed=seed)
    elif method == "leiden":
        parts = nx.community.leiden_communities(g, weight="w", resolution=resolution, seed=seed, metric="modularity")
    else:
        raise ValueError(method)
    parts = sorted((sorted(p) for p in parts), key=lambda p: (-len(p), p[0]))
    return {t: f"c{i}" for i, p in enumerate(parts) for t in p}


def regions(topic_partition):
    groups = defaultdict(list)
    for t, c in topic_partition.items():
        groups[c].append(t)
    ordered = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    return [{"id": c, "topic_ids": ts} for c, ts in ordered]


def publication_assignment(topic_partition, pub_ids):
    return tme.publication_partition({"topic_regions": regions(topic_partition)},
                                     {p: DATA["pub_topics"].get(p, []) for p in pub_ids})


# ---------------------------------------------------------------------------------------------------- measures

def coherence(topic_partition, counts):
    """Raw-count measures: share of co-occurrence evidence inside communities; mean conductance and edge density of
    communities with >= 3 topics (weighted by topic count)."""
    internal = total = 0
    vol, cut = Counter(), Counter()
    inner_edges = Counter()
    for (a, b), c in counts.items():
        ca, cb = topic_partition.get(a), topic_partition.get(b)
        total += c
        vol[ca] += c; vol[cb] += c
        if ca == cb:
            internal += c; inner_edges[ca] += 1
        else:
            cut[ca] += c; cut[cb] += c
    sizes = Counter(topic_partition.values())
    big = [k for k, s in sizes.items() if s >= 3]
    weight = sum(sizes[k] for k in big) or 1
    conductance = sum(sizes[k] * (cut[k] / vol[k] if vol[k] else 1.0) for k in big) / weight
    density = sum(sizes[k] * inner_edges[k] / (sizes[k] * (sizes[k] - 1) / 2) for k in big) / weight
    return {"internal_evidence_share": round(internal / total, 6) if total else None,
            "mean_conductance_ge3": round(conductance, 6) if big else None,
            "mean_edge_density_ge3": round(density, 6) if big else None,
            "communities_ge3_topics": len(big)}


def publication_concentration(topic_partition, assignment):
    shares = []
    for p, c in assignment.items():
        ts = DATA["pub_topics"].get(p, [])
        if ts:
            shares.append(sum(1 for t in ts if topic_partition.get(t) == c) / len(ts))
    return round(statistics.mean(shares), 6) if shares else None


def interdisciplinarity(assignment, n_pubs):
    """Field composition of publication communities with >= 10 publications. Cross-field: no field holds 60%.
    'Moderate' communities hold at most 5% of publications, so the giant component does not count as a finding."""
    meta = DATA["meta"]
    groups = defaultdict(list)
    for p, c in assignment.items():
        groups[c].append(p)
    rows = []
    for c, ps in groups.items():
        if len(ps) < 10:
            continue
        fields = Counter(meta[p]["field"] for p in ps)
        series = Counter(meta[p]["series"] for p in ps)
        dom = fields.most_common(1)[0][1] / len(ps)
        h = -sum(v / len(ps) * math.log(v / len(ps)) for v in fields.values())
        rows.append({"community": c, "publications": len(ps), "dominant_field_share": round(dom, 4),
                     "fields": len(fields), "series": len(series), "field_entropy": round(h, 4)})
    moderate_cross = [r for r in rows if r["dominant_field_share"] < 0.6 and r["publications"] <= 0.05 * n_pubs]
    return {"communities_ge10": len(rows),
            "cross_field_communities_ge10": sum(1 for r in rows if r["dominant_field_share"] < 0.6),
            "moderate_cross_field_communities": len(moderate_cross),
            "publications_in_moderate_cross_field": sum(r["publications"] for r in moderate_cross),
            "multi_series_communities_ge10": sum(1 for r in rows if r["series"] > 1)}


def participation(g, topic_partition):
    """Mean participation coefficient (Guimera and Amaral) of topics with degree >= 2: how far a topic's ties spread
    across communities. 0 = all ties inside its community."""
    vals = []
    for t in g.nodes:
        deg = g.degree(t)
        if deg < 2:
            continue
        per = Counter(topic_partition[n] for n in g.neighbors(t))
        vals.append(1 - sum((k / deg) ** 2 for k in per.values()))
    return round(statistics.mean(vals), 6) if vals else None


def count_modularity(g, counts, topic_partition):
    """Modularity (resolution 1) on the raw co-occurrence counts, comparable across weightings and methods."""
    h = nx.Graph()
    h.add_nodes_from(g.nodes)
    h.add_weighted_edges_from(((a, b, c) for (a, b), c in counts.items()), weight="c")
    if not h.number_of_edges():
        return None
    return round(nx.community.modularity(h, [set(r["topic_ids"]) for r in regions(topic_partition)], weight="c"), 6)


def describe(g, counts, topic_partition, pub_ids):
    part = publication_assignment(topic_partition, pub_ids)
    a = part["assignment"]
    ev = tme.evaluate_partition(a, {"field": {p: DATA["meta"][p]["field"] for p in pub_ids},
                                    "series": {p: DATA["meta"][p]["series"] for p in pub_ids}})
    topic_imb = tme.imbalance(topic_partition)
    return {
        "topic_level": {k: topic_imb[k] for k in ("clusters", "largest_cluster_share", "singleton_clusters",
                                                  "items_in_singletons_share", "effective_clusters")},
        "publication_level": {k: ev["imbalance"][k] for k in ("clusters", "largest_cluster_share", "singleton_clusters",
                                                              "items_in_singletons_share", "effective_clusters")},
        "coverage": {"publications": len(pub_ids), "publications_assigned": len(a),
                     "publications_without_topics": part["publications_without_region"],
                     "publications_spanning_several_communities": part["publications_spanning_several_regions"],
                     "topics": g.number_of_nodes(), "topics_without_any_edge": sum(1 for t in g.nodes if g.degree(t) == 0),
                     "topics_in_communities_ge3": sum(s for s in Counter(topic_partition.values()).values() if s >= 3)},
        "coherence": {**coherence(topic_partition, counts),
                      "publication_topic_concentration": publication_concentration(topic_partition, a)},
        "modularity_on_count_graph": count_modularity(g, counts, topic_partition),
        "interdisciplinarity": interdisciplinarity(a, len(pub_ids)),
        "mean_participation_coefficient": participation(g, topic_partition),
        "agreement": {r: {k: ev["references"][r][k] for k in ("nmi", "ari", "purity")} |
                      {"pair_precision": ev["references"][r]["pairs"]["pair_precision"],
                       "pair_recall": ev["references"][r]["pairs"]["pair_recall"]} for r in ("field", "series")},
    }, a


def ari_nmi(x, y):
    common = set(x) & set(y)
    xa, ya = {k: x[k] for k in common}, {k: y[k] for k in common}
    return tme.ari(xa, ya), tme.nmi(xa, ya), len(common)


# ---------------------------------------------------------------------------------------------------- runs

def run_config(cfg):
    method, weighting, min_count, resolution = cfg
    ids = DATA["ids"]
    g, counts = build_graph(ids, weighting=weighting, min_count=min_count)
    seeds = (None,) if method == "components" else SEEDS
    partitions, timings = [], []
    for s in seeds:
        t0 = time.perf_counter(); p = detect(g, method, resolution, s); timings.append(time.perf_counter() - t0)
        partitions.append(p)
    summary, assignment = describe(g, counts, partitions[0], ids)
    # seed stability: all pairs of seeds, topic level and publication level
    seed_pairs = []
    pub_parts = [assignment] + [publication_assignment(p, ids)["assignment"] for p in partitions[1:]]
    for i, j in combinations(range(len(partitions)), 2):
        ta, tn, _ = ari_nmi(partitions[i], partitions[j]); pa, pn, _ = ari_nmi(pub_parts[i], pub_parts[j])
        seed_pairs.append((ta, tn, pa, pn))
    # sample stability: rebuild on random 80% publication subsets, compare with the full-corpus partition
    sample_rows = []
    for k in range(SUBSAMPLES):
        sub = sorted(random.Random(1000 + k).sample(ids, int(SUBSAMPLE_SHARE * len(ids))))
        gs, cs = build_graph(sub, weighting=weighting, min_count=min_count)
        ps = detect(gs, method, resolution, None if method == "components" else k)
        ta, tn, nt = ari_nmi(ps, partitions[0])
        pa, pn, np_ = ari_nmi(publication_assignment(ps, sub)["assignment"], assignment)
        sample_rows.append((ta, tn, pa, pn, describe(gs, cs, ps, sub)[0]["publication_level"]["largest_cluster_share"]))
    mean = lambda xs: round(statistics.mean(xs), 6) if xs else None
    return {
        "method": method, "weighting": weighting, "min_cooccurrence": min_count,
        "resolution": None if method == "components" else resolution,
        "seeds": len(seeds), **summary,
        "stability": {
            "seed_topic_ari_mean": mean([x[0] for x in seed_pairs]), "seed_topic_nmi_mean": mean([x[1] for x in seed_pairs]),
            "seed_publication_ari_mean": mean([x[2] for x in seed_pairs]), "seed_publication_ari_min": round(min(x[2] for x in seed_pairs), 6) if seed_pairs else None,
            "subsample_topic_ari_mean": mean([x[0] for x in sample_rows]), "subsample_publication_ari_mean": mean([x[2] for x in sample_rows]),
            "subsample_publication_ari_min": round(min(x[2] for x in sample_rows), 6),
            "subsample_largest_share_range": [min(x[4] for x in sample_rows), max(x[4] for x in sample_rows)],
        },
        "performance": {"detect_seconds_mean": round(statistics.mean(timings), 4), "detect_seconds_max": round(max(timings), 4),
                        "nodes": g.number_of_nodes(), "edges": g.number_of_edges()},
        "_partition_seed0": partitions[0],
    }


def init(path):
    raw = json.load(open(path))
    DATA.update(ids=raw["publications"], meta=raw["publication_meta"], first14=raw["cooccurrence_topics_per_publication"],
                pub_topics=raw["publication_topics"], topics=raw["topics"], baseline=raw["baseline_topic_regions"])


def configs():
    out = [("components", "count", t, None) for t in (1, 2, 3)]
    out += [(m, w, t, r) for m in ("louvain", "leiden") for w in WEIGHTINGS for t in THRESHOLDS for r in RESOLUTIONS]
    return out


def scaling(method, weighting, min_count, resolution):
    rows = []
    for share in (0.25, 0.5, 1.0):
        ids = sorted(random.Random(7).sample(DATA["ids"], int(share * len(DATA["ids"])))) if share < 1 else DATA["ids"]
        t0 = time.perf_counter(); g, _ = build_graph(ids, weighting=weighting, min_count=min_count); build = time.perf_counter() - t0
        t0 = time.perf_counter(); detect(g, method, resolution, 0); det = time.perf_counter() - t0
        rows.append({"publications": len(ids), "nodes": g.number_of_nodes(), "edges": g.number_of_edges(),
                     "graph_build_seconds": round(build, 4), "detect_seconds": round(det, 4)})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("graph"); ap.add_argument("out"); ap.add_argument("--processes", type=int, default=os.cpu_count() or 2)
    args = ap.parse_args()
    init(args.graph)
    # The baseline must reproduce the existing method exactly.
    baseline = {t: r["id"] for r in DATA["baseline"] for t in r["topic_ids"]}
    g2, _ = build_graph(DATA["ids"], min_count=2)
    ours = detect(g2, "components", None, None)
    exact = tme.ari({t: baseline[t] for t in ours if t in baseline}, ours) == 1.0 and set(baseline) == set(ours)
    t0 = time.time()
    with Pool(args.processes, initializer=init, initargs=(args.graph,)) as pool:
        results = pool.map(run_config, configs())
    partitions = {f"{r['method']}|{r['weighting']}|{r['min_cooccurrence']}|{r['resolution']}": r.pop("_partition_seed0") for r in results}
    json.dump({"schema": "sc-dj-community-comparison/1.0", "baseline_reproduced_exactly": exact,
               "environment": {"python": platform.python_version(), "networkx": nx.__version__,
                               "processes": args.processes, "wall_seconds": round(time.time() - t0, 1),
                               "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 1)},
               "design": {"weightings": WEIGHTINGS, "resolutions": RESOLUTIONS, "thresholds": THRESHOLDS, "seeds": len(SEEDS),
                          "subsamples": SUBSAMPLES, "subsample_share": SUBSAMPLE_SHARE},
               "results": results}, open(args.out, "w"), indent=1)
    json.dump(partitions, open(args.out.replace(".json", "-partitions.json"), "w"))
    print("baseline reproduced exactly:", exact, "| configs:", len(results), "| wall", round(time.time() - t0, 1), "s")


if __name__ == "__main__":
    main()
