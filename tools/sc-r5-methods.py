#!/usr/bin/env python3
"""SC-DISCOVERY-01 R5 methodological assessment (analysis only; not a product feature).

Compares candidate measures for "publications that share references" on the existing corpus graph (out/graph.json),
so the owner can choose a method before anything is built into the Library citation store (reconciliation B3).

Measures for a pair of citing publications a, b with identified reference sets A, B (DOI, internal, URL; text-only
references are excluded because they only match byte-identical text):
  raw       |A ∩ B|                                    (Kessler bibliographic coupling strength)
  jaccard   |A ∩ B| / |A ∪ B|
  salton    |A ∩ B| / sqrt(|A| |B|)                    (cosine)
  idf       Σ over shared r of log(N / citers(r))      (reference-frequency weighting: rare shared references count more)

All of these describe documented citation overlap only. A high score is NOT evidence that two publications agree,
reach the same conclusion, or that one supports the other.

Outputs (stdout JSON): pair counts, how often the measures pick the same nearest neighbour, the within-series /
cross-series / cross-field share of each measure's nearest neighbours, and the most-cited ("foundational") works.
"""
import json
import math
import sys
from collections import Counter, defaultdict
from itertools import combinations

MAX_CITERS = 50  # same hub cut as the corpus coupling run


def main(graph_path, manifest_path):
    g = json.load(open(graph_path))
    m = json.load(open(manifest_path))
    col = {c: i for i, c in enumerate(m['columns'])}
    pub = {f"sc:{p[col['wordpress_post_id']]}": p for p in m['publications']}
    series = {k: p[col['series']] for k, p in pub.items()}
    field = {k: p[col['field']] for k, p in pub.items()}
    ntype = {n['id']: n['type'] for n in g['nodes']}

    refs = defaultdict(set)
    for e in g['edges']:
        if e['relation'] == 'cites' and ntype.get(e['target']) in ('doi', 'url', 'internal'):
            refs[e['source']].add(e['target'])
    citers = defaultdict(set)
    for s, rs in refs.items():
        for r in rs:
            citers[r].add(s)
    n_citing = len(refs)
    hubs = {r for r, c in citers.items() if len(c) > MAX_CITERS}

    shared = defaultdict(set)
    for r, cs in citers.items():
        if r in hubs:
            continue
        for a, b in combinations(sorted(cs), 2):
            shared[(a, b)].add(r)

    def scores(a, b, s):
        A, B = refs[a], refs[b]
        return {'raw': len(s), 'jaccard': len(s) / len(A | B), 'salton': len(s) / math.sqrt(len(A) * len(B)),
                'idf': sum(math.log(n_citing / len(citers[r])) for r in s)}

    per = defaultdict(dict)  # pub -> neighbour -> scores
    for (a, b), s in shared.items():
        sc = scores(a, b, s)
        per[a][b] = sc
        per[b][a] = sc
    measures = ['raw', 'jaccard', 'salton', 'idf']
    top = {mm: {} for mm in measures}
    for p, nb in per.items():
        for mm in measures:
            best = max(nb.values(), key=lambda x: x[mm])[mm]
            top[mm][p] = {q for q, x in nb.items() if x[mm] == best}  # ties kept: a tie is not a ranking

    def relation(a, b):
        if series.get(a) is not None and series.get(a) == series.get(b):
            return 'same_series'
        if field.get(a) == field.get(b):
            return 'same_field_other_series'
        return 'cross_field'

    mix = {}
    for mm in measures:
        c = Counter()
        for p, qs in top[mm].items():
            for q in qs:
                c[relation(p, q)] += 1 / len(qs)
        tot = sum(c.values())
        mix[mm] = {k: round(v / tot, 3) for k, v in sorted(c.items())}
    agree = {}
    for x, y in combinations(measures, 2):
        both = [p for p in per if top[x][p] & top[y][p]]
        agree[f'{x}~{y}'] = round(len(both) / len(per), 3)
    single_shared = sum(1 for s in shared.values() if len(s) == 1)

    fields = m['fields']
    found = []
    for r, cs in sorted(citers.items(), key=lambda kv: -len(kv[1]))[:25]:
        found.append({'work': r, 'type': ntype.get(r), 'citing_publications': len(cs),
                      'fields': len({field.get(c) for c in cs}),
                      'top_fields': [fields[f] for f, _ in Counter(field.get(c) for c in cs).most_common(3)
                                     if f is not None and f < len(fields)],
                      'hub_excluded_from_coupling': r in hubs})
    out = {
        'schema': 'sc-research-methods-assessment/1.0',
        'graph': graph_path, 'hub_cut_max_citers': MAX_CITERS, 'hubs': sorted(hubs),
        'citing_publications_with_identified_refs': n_citing,
        'publications_with_any_coupling': len(per),
        'pairs': len(shared),
        'pairs_with_exactly_one_shared_reference': single_shared,
        'nearest_neighbour_agreement': agree,
        'nearest_neighbour_relation_share': mix,
        'foundational_works_top25': found,
        'interpretation': 'Citation overlap only. Not agreement, support, or topical equivalence.',
    }
    json.dump(out, sys.stdout, indent=1)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
