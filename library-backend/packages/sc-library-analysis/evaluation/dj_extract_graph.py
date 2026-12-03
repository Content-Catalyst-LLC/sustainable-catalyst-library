"""SC-DISCOVERY-01 D-J stage 1 (run from library-backend with the Library environment): extract the topic graph exactly as the existing Library builder produces it (no method change).

The builder caps a run at 1,000 publications. Co-occurrence evidence is built per publication and summed, so the
full-corpus graph is the edge-wise sum over disjoint chunks; this is verified below against a direct builder run.
"""
import os; os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/disposable')  # a disposable local database only
import json, sys, time, random
from collections import Counter, defaultdict
sys.path.insert(0, '.')
from app.publication_corpus_maps import build_publication_corpus_knowledge_map
from sc_library_analysis.corpus_topic_maps import _multi_publication_analysis
D = os.environ['SC_DJ_DATA_DIR']  # private local directory with manifest.json; outputs go to D/dj
m = json.load(open(f'{D}/manifest.json')); col = {c: i for i, c in enumerate(m['columns'])}
pubs = sorted(m['publications'], key=lambda p: p[col['wordpress_post_id']])
ids = [f"wordpress:1:post:{p[col['wordpress_post_id']]}" for p in pubs]
meta = {i: {'field': str(p[col['field']]), 'series': str(p[col['series']]), 'title': p[col['title']],
            'published': p[col['published']]} for i, p in zip(ids, pubs)}

def build(rids):
    return build_publication_corpus_knowledge_map(record_ids=rids, include_citations=False,
                                                  include_semantic_similarity=False, max_publications=1000)

def extract(mp):
    topics, cooc, pub_topics = {}, Counter(), defaultdict(list)
    for n in mp['nodes']:
        if n.get('kind') == 'topic':
            topics[n['id']] = n.get('label')
    for e in mp['edges']:
        b = e.get('relationship_basis'); s, t = str(e['source']), str(e['target'])
        if b == 'publication-topic-cooccurrence':
            cooc[tuple(sorted((s, t)))] += int(e.get('evidence_count') or 1)
        elif b == 'metadata-association':
            pub, top = (s, t) if s.startswith('wordpress:') else (t, s)
            pub_topics[pub].append(top)
    return topics, cooc, pub_topics

# 1. Additivity check: builder(A ∪ B) == builder(A) + builder(B) for disjoint A, B (|A ∪ B| <= 1000).
rng = random.Random(11); sample = rng.sample(ids, 1000); A, B = sample[:500], sample[500:]
tu, cu, pu = extract(build(sample)); ta, ca, pa = extract(build(A)); tb, cb, pb = extract(build(B))
assert cu == ca + cb, 'co-occurrence evidence is not additive over disjoint publication sets'
assert tu == {**ta, **tb} and dict(pu) == {**pa, **pb}
print('additivity verified on 1,000 publications:', len(cu), 'co-occurrence pairs')

# 2. Full corpus as the sum over disjoint chunks (every publication exactly once).
t0 = time.time(); topics, cooc, pub_topics, chunks = {}, Counter(), {}, []
for k in range(0, len(ids), 1000):
    chunk = ids[k:k + 1000]; chunks.append(len(chunk))
    t, c, p = extract(build(chunk)); topics.update(t); cooc.update(c); pub_topics.update(p)
build_s = time.time() - t0
# The builder's per-publication co-occurrence list (first 14 unique topics, metadata order) is the edge source;
# keep it so subsamples can be rebuilt exactly. Check it reproduces the summed evidence.
first14 = {}
for pid in ids:
    first14[pid] = list(dict.fromkeys(pub_topics.get(pid, [])))[:14]
rebuilt = Counter(tuple(sorted((a, b))) for l in first14.values() for i, a in enumerate(l) for b in l[i + 1:])
exact_rebuild = rebuilt == cooc
print('full corpus:', len(ids), 'publications in chunks', chunks, '| topics', len(topics), '| co-occurrence pairs', len(cooc),
      '| build', round(build_s, 1), 's | per-publication rebuild exact:', exact_rebuild)

# 3. Baseline (existing method, unchanged) on the full-corpus graph via the package function.
nodes = {t: {'id': t, 'kind': 'topic', 'label': l} for t, l in topics.items()}
nodes.update({p: {'id': p, 'kind': 'publication', 'label': meta[p]['title']} for p in ids})
edges = [{'source': a, 'target': b, 'relationship_basis': 'publication-topic-cooccurrence', 'evidence_count': c} for (a, b), c in cooc.items()]
edges += [{'source': p, 'target': t, 'relationship_basis': 'metadata-association', 'evidence_count': 1} for p, ts in pub_topics.items() for t in ts]
t0 = time.time(); base = _multi_publication_analysis(nodes, edges, {p: {'published_at': meta[p]['published']} for p in ids}); base_s = time.time() - t0
print('baseline union-find on full corpus:', len(base['topic_regions']), 'regions,', round(base_s, 1), 's')

json.dump({'schema': 'sc-dj-topic-graph/1.0', 'source': 'Library build_publication_corpus_knowledge_map (unchanged), local disposable DB, tags as topics',
           'publications': ids, 'publication_meta': meta, 'topics': topics,
           'publication_topics': {p: pub_topics.get(p, []) for p in ids}, 'cooccurrence_topics_per_publication': first14,
           'cooccurrence': [[a, b, c] for (a, b), c in sorted(cooc.items())],
           'checks': {'additivity_verified_pairs': len(cu), 'per_publication_rebuild_exact': exact_rebuild, 'chunks': chunks},
           'baseline_topic_regions': [{'id': r['id'], 'topic_ids': r['topic_ids']} for r in base['topic_regions']],
           'timing_seconds': {'builder_full_corpus': round(build_s, 2), 'baseline_union_find_and_relationships': round(base_s, 2)}},
          open(f'{D}/dj/topic-graph-full.json', 'w'))
print('written', f'{D}/dj/topic-graph-full.json')
