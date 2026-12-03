#!/usr/bin/env python3
"""SC-DISCOVERY-01 R5: build the citation graph and shared-reference analyses from saved publication HTML.

    tools/sc-r5-citations.py --manifest manifest.json --html-dir html/ --out out/ [--site-host localhost:18480]

Inputs are local files only (the recommendation manifest for publication ids, URLs and fields; one saved HTML page per
publication, named <post_id>.html). Writes graph.json, coupling.json, cocitation.json, interdisciplinary.json,
metrics.json and entries.jsonl (every extracted entry with provenance). No network access.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages' / 'sc-research-analysis'))
from sc_research_analysis import __version__  # noqa: E402
from sc_research_analysis.analysis import bibliographic_coupling, co_citation, interdisciplinary  # noqa: E402
from sc_research_analysis.graph import GraphBuilder  # noqa: E402
from sc_research_analysis.references import EXTRACTOR_VERSION, extract  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--manifest', required=True)
    ap.add_argument('--html-dir', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--site-host', action='append', default=['sustainablecatalyst.com'])
    args = ap.parse_args()
    m = json.loads(Path(args.manifest).read_text())
    fields = m['fields']
    pubs = {r[0]: {'url': r[2], 'title': r[1], 'field': fields[r[3]] if isinstance(r[3], int) else ''}
            for r in m['publications']}
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    builder = GraphBuilder(pubs, set(args.site_host))
    t0 = time.time(); missing = 0
    with (out / 'entries.jsonl').open('w') as fh:
        for pid, pub in sorted(pubs.items()):
            f = Path(args.html_dir) / f'{pid}.html'
            if not f.exists():
                missing += 1
                continue
            entries = extract(f.read_text(encoding='utf-8', errors='replace'), pub['url'])
            for e in entries:
                fh.write(json.dumps({'post_id': pid, **e.as_dict()}, ensure_ascii=False) + '\n')
            builder.add_page(pid, pub['url'], entries)
    g = builder.graph()
    coupling = bibliographic_coupling(g)
    cocit = co_citation(g)
    inter = interdisciplinary(coupling, g)
    for name, data in (('graph', g.to_dict()), ('coupling', coupling), ('cocitation', cocit), ('interdisciplinary', inter)):
        (out / f'{name}.json').write_text(json.dumps(data, ensure_ascii=False, indent=0))
    types = {}
    for n in g.nodes.values():
        types[n.type] = types.get(n.type, 0) + 1
    cites = [e for e in g.edges.values() if e.relation == 'cites']
    citing = {e.source for e in cites}
    metrics = {'package': __version__, 'extractor': EXTRACTOR_VERSION, 'publications': len(pubs), 'pages_missing': missing,
               'seconds': round(time.time() - t0, 1), 'nodes_by_type': types, 'stats': g.stats,
               'cites_edges': len(cites), 'recommends_edges': sum(e.relation == 'recommends' for e in g.edges.values()),
               'publications_with_cites': len(citing),
               'cites_by_target_type': {t: sum(g.nodes[e.target].type == t for e in cites) for t in types},
               'internal_citation_edges': sum(g.nodes[e.target].type == 'internal' for e in cites),
               'coupling_pairs': len(coupling['pairs']), 'coupling_hubs_skipped': len(coupling['hubs_skipped']),
               'cocitation_pairs': len(cocit['pairs']), 'cross_field_coupling_pairs': inter['cross_field_pairs']}
    (out / 'metrics.json').write_text(json.dumps(metrics, indent=1))
    print(json.dumps(metrics, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
