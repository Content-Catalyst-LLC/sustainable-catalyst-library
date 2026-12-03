"""Topic-map evaluation (SC-DISCOVERY-01 B7): agreement of a topic-map partition with reference classifications.

Measures
- Normalized Mutual Information (NMI), arithmetic-mean normalisation (the scikit-learn default), natural logarithms.
- Adjusted Rand Index (ARI), Hubert and Arabie (1985).
- Cluster purity: share of items whose cluster's most common reference label is their own label.

Also reported, because each measure can mislead on its own:
- Imbalance: cluster sizes, the largest cluster's share, singletons, effective number of clusters. Purity is 1.0 when
  every item is its own cluster, and it rewards fragmentation.
- Pair analysis: share of co-clustered pairs that share the reference label (pair precision) and share of
  same-label pairs that are co-clustered (pair recall). These are the within-series versus cross-series
  relationships when the reference is the series.
- Coverage: items without a reference label are excluded and counted, never guessed.

Interpretation. Field and series are editorial classifications. Agreement with them is **descriptive validation**:
it says how far the topic map reproduces the existing editorial structure. It is not evidence of scientific validity,
and a map that disagrees can still be informative (for example cross-series regions). Pure: plain data in, plain data
out; deterministic.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from hashlib import sha256
from math import comb, exp, log
from typing import Any

CONTRACT = "sc-library-topic-map-evaluation/1.0"
GUARDRAILS = {
    "agreement_is_scientific_validity": False,
    "reference_classification_is_ground_truth": False,
    "unlabelled_items_guessed": False,
    "higher_agreement_is_better_map": False,
}


def _contingency(pred: dict[str, Any], ref: dict[str, Any]) -> tuple[Counter, Counter, Counter, int]:
    items = sorted(set(pred) & set(ref))
    table = Counter((str(pred[i]), str(ref[i])) for i in items)
    a = Counter(str(pred[i]) for i in items)
    b = Counter(str(ref[i]) for i in items)
    return table, a, b, len(items)


def _entropy(counts: Counter, n: int) -> float:
    return -sum(c / n * log(c / n) for c in counts.values() if c)


def nmi(pred: dict[str, Any], ref: dict[str, Any]) -> float | None:
    """NMI with arithmetic-mean normalisation over items present in both mappings."""
    table, a, b, n = _contingency(pred, ref)
    if n == 0:
        return None
    if len(a) == len(b) == 1:
        return 1.0  # identical trivial partitions (scikit-learn convention)
    mi = sum(c / n * log(c * n / (a[k] * b[r])) for (k, r), c in table.items())
    ha, hb = _entropy(a, n), _entropy(b, n)
    denom = (ha + hb) / 2
    return 0.0 if denom <= 0 else max(0.0, min(1.0, mi / denom))


def ari(pred: dict[str, Any], ref: dict[str, Any]) -> float | None:
    """Adjusted Rand Index over items present in both mappings."""
    table, a, b, n = _contingency(pred, ref)
    if n == 0:
        return None
    index = sum(comb(c, 2) for c in table.values())
    sum_a = sum(comb(c, 2) for c in a.values())
    sum_b = sum(comb(c, 2) for c in b.values())
    total = comb(n, 2)
    if total == 0:
        return 1.0
    expected = sum_a * sum_b / total
    maximum = (sum_a + sum_b) / 2
    if maximum == expected:
        return 1.0  # both partitions trivial in the same way (scikit-learn convention)
    return (index - expected) / (maximum - expected)


def purity(pred: dict[str, Any], ref: dict[str, Any]) -> float | None:
    table, _, _, n = _contingency(pred, ref)
    if n == 0:
        return None
    best: dict[str, int] = defaultdict(int)
    for (k, _r), c in table.items():
        best[k] = max(best[k], c)
    return sum(best.values()) / n


def imbalance(pred: dict[str, Any]) -> dict[str, Any]:
    sizes = sorted(Counter(str(v) for v in pred.values()).values(), reverse=True)
    n = sum(sizes)
    if not n:
        return {"clusters": 0, "items": 0}
    h = -sum(s / n * log(s / n) for s in sizes)
    return {
        "clusters": len(sizes), "items": n, "largest_cluster_share": round(sizes[0] / n, 6),
        "singleton_clusters": sum(1 for s in sizes if s == 1),
        "items_in_singletons_share": round(sum(s for s in sizes if s == 1) / n, 6),
        "effective_clusters": round(exp(h), 6),
        "size_quantiles": {"max": sizes[0], "median": sizes[len(sizes) // 2], "min": sizes[-1]},
    }


def pair_analysis(pred: dict[str, Any], ref: dict[str, Any]) -> dict[str, Any]:
    """Co-clustered pairs versus same-label pairs (within versus across the reference classes)."""
    table, a, b, n = _contingency(pred, ref)
    together = sum(comb(c, 2) for c in a.values())
    same_label = sum(comb(c, 2) for c in b.values())
    both = sum(comb(c, 2) for c in table.values())
    return {
        "co_clustered_pairs": together, "same_label_pairs": same_label, "co_clustered_same_label_pairs": both,
        "co_clustered_cross_label_pairs": together - both,
        "pair_precision": round(both / together, 6) if together else None,
        "pair_recall": round(both / same_label, 6) if same_label else None,
        "clusters_spanning_several_labels": sum(1 for k in a if sum(1 for (kk, _r) in table if kk == k) > 1),
    }


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 6)


def evaluate_partition(assignments: dict[str, Any], references: dict[str, dict[str, Any]], *,
                       partition_name: str = "topic-map", parameters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Agreement of one partition (item -> cluster) with each reference classification (item -> label)."""
    per_reference = {}
    for name, ref in sorted(references.items()):
        labelled = {i: v for i, v in ref.items() if v not in (None, "")}
        common = set(assignments) & set(labelled)
        per_reference[name] = {
            "items_evaluated": len(common), "items_without_reference_label": len(set(assignments) - set(labelled)),
            "reference_classes": len({str(labelled[i]) for i in common}),
            "nmi": _r(nmi(assignments, labelled)), "ari": _r(ari(assignments, labelled)),
            "purity": _r(purity(assignments, labelled)),
            "pairs": pair_analysis(assignments, labelled),
        }
    basis = {"partition": {str(k): str(v) for k, v in sorted(assignments.items())}, "parameters": parameters or {}}
    return {
        "schema": CONTRACT, "partition": partition_name, "parameters": parameters or {},
        "partition_fingerprint_sha256": sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest(),
        "imbalance": imbalance(assignments), "references": per_reference,
        "interpretation": "Descriptive agreement with editorial classifications; not evidence of scientific validity.",
        "guardrails": dict(GUARDRAILS),
    }


def compare_partitions(partitions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Pairwise NMI and ARI between partitions (parameter sensitivity, samples, or repeated runs)."""
    names = sorted(partitions)
    rows = [{"a": x, "b": y, "nmi": _r(nmi(partitions[x], partitions[y])), "ari": _r(ari(partitions[x], partitions[y])),
             "items_compared": len(set(partitions[x]) & set(partitions[y]))}
            for i, x in enumerate(names) for y in names[i + 1:]]
    return {"schema": CONTRACT + "#comparison", "pairs": rows}


def publication_partition(analysis: dict[str, Any], publication_topics: dict[str, list[str]]) -> dict[str, Any]:
    """Publication -> topic region, from the corpus maps' topic regions.

    Topic regions partition topics, not publications. A publication is assigned to the region holding most of its
    topics; ties go to the lower-numbered region (regions are numbered largest first). Publications whose topics span
    several regions are counted so the share of ambiguous assignments is visible.
    """
    region_of = {t: r["id"] for r in analysis.get("topic_regions", []) for t in r["topic_ids"]}
    order = {r["id"]: i for i, r in enumerate(analysis.get("topic_regions", []))}
    assignment, spanning = {}, 0
    for pub, topics in sorted(publication_topics.items()):
        counts = Counter(region_of[t] for t in topics if t in region_of)
        if not counts:
            continue
        if len(counts) > 1:
            spanning += 1
        assignment[pub] = min(counts, key=lambda rid: (-counts[rid], order[rid]))
    return {"assignment": assignment, "publications_spanning_several_regions": spanning,
            "publications_without_region": len(publication_topics) - len(assignment),
            "rule": "majority region of the publication's topics; ties to the larger region"}
