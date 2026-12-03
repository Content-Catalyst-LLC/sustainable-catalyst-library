"""Shared-reference analysis over a citation graph: bibliographic coupling, co-citation, interdisciplinary pairs.

Bibliographic coupling (Kessler 1963): two citing works are coupled by the references they share.
Co-citation (Small 1973): two cited works are related by the works that cite both.
Strength is reported as the raw count and as Salton's cosine, count / sqrt(|A| * |B|). Every pair carries its
evidence (the shared references, or the citing works), so each relationship is re-derivable from the graph.

Only identified targets take part by default (DOI, internal, URL). Unidentified `text` references are excluded
because only byte-identical text would match. Targets cited by more than `max_citers` works are reported but
skipped as hubs: a reference shared by hundreds of works says little about any pair.
"""
from __future__ import annotations

import math
from collections import defaultdict
from itertools import combinations

from .graph import Graph

ANALYSIS_SCHEMA = 'sc-research-shared-reference-analysis/1.0'
DEFAULT_TYPES = frozenset({'doi', 'internal', 'url'})


def _citations(g: Graph, relation: str, types: frozenset[str]) -> dict[str, set[str]]:
    refs: dict[str, set[str]] = defaultdict(set)
    for (source, target, rel), _edge in g.edges.items():
        if rel == relation and g.nodes[target].type in types:
            refs[source].add(target)
    return refs


def bibliographic_coupling(g: Graph, *, relation: str = 'cites', types: frozenset[str] = DEFAULT_TYPES,
                           min_shared: int = 1, max_citers: int = 50) -> dict:
    refs = _citations(g, relation, types)
    citers: dict[str, set[str]] = defaultdict(set)
    for source, targets in refs.items():
        for t in targets:
            citers[t].add(source)
    hubs = sorted(t for t, c in citers.items() if len(c) > max_citers)
    shared: dict[tuple[str, str], list[str]] = defaultdict(list)
    for target, who in citers.items():
        if len(who) < 2 or target in hubs:
            continue
        for a, b in combinations(sorted(who), 2):
            shared[(a, b)].append(target)
    pairs = []
    for (a, b), common in shared.items():
        if len(common) < min_shared:
            continue
        pairs.append({'a': a, 'b': b, 'shared': len(common),
                      'salton': round(len(common) / math.sqrt(len(refs[a]) * len(refs[b])), 4),
                      'cross_field': bool(g.nodes[a].field and g.nodes[b].field and g.nodes[a].field != g.nodes[b].field),
                      'evidence': sorted(common)})
    pairs.sort(key=lambda p: (-p['shared'], -p['salton'], p['a'], p['b']))
    return {'schema': ANALYSIS_SCHEMA, 'method': 'bibliographic-coupling', 'relation': relation,
            'identifier_types': sorted(types), 'min_shared': min_shared, 'max_citers': max_citers,
            'hubs_skipped': hubs, 'citing_works': len(refs), 'pairs': pairs}


def co_citation(g: Graph, *, relation: str = 'cites', types: frozenset[str] = DEFAULT_TYPES,
                min_count: int = 2, max_refs: int = 200) -> dict:
    refs = _citations(g, relation, types)
    together: dict[tuple[str, str], list[str]] = defaultdict(list)
    cited_by: dict[str, int] = defaultdict(int)
    for source, targets in refs.items():
        for t in targets:
            cited_by[t] += 1
        if len(targets) > max_refs:
            continue
        for a, b in combinations(sorted(targets), 2):
            together[(a, b)].append(source)
    pairs = [{'a': a, 'b': b, 'count': len(w), 'salton': round(len(w) / math.sqrt(cited_by[a] * cited_by[b]), 4),
              'evidence': sorted(w)} for (a, b), w in together.items() if len(w) >= min_count]
    pairs.sort(key=lambda p: (-p['count'], -p['salton'], p['a'], p['b']))
    return {'schema': ANALYSIS_SCHEMA, 'method': 'co-citation', 'relation': relation,
            'identifier_types': sorted(types), 'min_count': min_count, 'pairs': pairs}


def interdisciplinary(coupling: dict, g: Graph, *, top: int = 50) -> dict:
    """Cross-field bibliographic-coupling pairs, with a field x field summary."""
    cross = [p for p in coupling['pairs'] if p['cross_field']]
    matrix: dict[str, int] = defaultdict(int)
    for p in cross:
        fa, fb = sorted((g.nodes[p['a']].field, g.nodes[p['b']].field))
        matrix[f'{fa} | {fb}'] += 1
    return {'schema': ANALYSIS_SCHEMA, 'method': 'interdisciplinary-coupling', 'pairs': cross[:top],
            'cross_field_pairs': len(cross), 'all_pairs': len(coupling['pairs']),
            'field_pairs': dict(sorted(matrix.items(), key=lambda x: -x[1]))}
