#!/usr/bin/env python3
"""SC-DISCOVERY-01 R5 reference-extraction validation (manual, stratified, reproducible).

    sc-r5-validate.py sample --manifest M --n 50 --seed 20261203 > sample.json
    sc-r5-validate.py sheet  --manifest M --html-dir H --sample sample.json --out sheet/
    sc-r5-validate.py score  --sheet sheet/ --judgments judgments.json [--doi-check doi-status.json]

sample  Stratified by research field: at least 2 publications per field, the rest proportional to field size,
        seeded so the same sample is drawn again.
sheet   For every sampled page writes <post_id>.json with two independent views of each bibliography section:
          raw       every <li>/<p> under a References/Bibliography/Works Cited/Sources/Further Reading heading, cut
                    from the HTML with a plain regular expression (no shared code with the extractor)
          extracted the extractor's entries for the same sections
        plus every DOI found anywhere in the raw section HTML. A reviewer reads both and records judgments.
score   Reads the reviewer's judgments and reports precision, recall, DOI capture, DOI resolution, target typing,
        duplicates and provenance completeness, overall and per field.

judgments.json: {"reviewer": "...", "reviewed_at": "...", "pages": {"<post_id>": {
    "false_entries": [ordinal, ...],      # extracted citation entries that are not bibliographic references
    "missed_entries": [raw index, ...],   # raw bibliographic entries the extractor did not produce
    "wrong_target_type": [ordinal, ...],  # identifier present but resolved to the wrong kind of node
    "notes": "..."}}}
"""
from __future__ import annotations

import argparse
import html as htmlmod
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packages' / 'sc-research-analysis'))
from sc_research_analysis.identifiers import DOI_PATTERN, normalize_doi  # noqa: E402
from sc_research_analysis.references import extract  # noqa: E402

BIB = re.compile(r'<h([2-4])[^>]*>\s*(References|Bibliography|Works Cited|Sources|Further Reading)\s*</h\1>', re.I)


def load(manifest):
    m = json.loads(Path(manifest).read_text())
    return {r[0]: {'url': r[2], 'title': r[1], 'field': m['fields'][r[3]] if isinstance(r[3], int) else ''}
            for r in m['publications']}


def cmd_sample(a):
    pubs = load(a.manifest)
    by_field = defaultdict(list)
    for pid, p in sorted(pubs.items()):
        by_field[p['field']].append(pid)
    rng = random.Random(a.seed)
    quota = {f: min(2, len(ids)) for f, ids in by_field.items()}
    rest = a.n - sum(quota.values())
    total = sum(len(v) for v in by_field.values())
    shares = sorted(((len(ids) / total * rest, f) for f, ids in by_field.items()), reverse=True)
    for share, f in shares:
        quota[f] += int(share)
    for _share, f in sorted(((s - int(s), f) for s, f in shares), reverse=True)[:a.n - sum(quota.values())]:
        quota[f] += 1
    chosen = {f: sorted(rng.sample(ids, min(quota[f], len(ids)))) for f, ids in sorted(by_field.items())}
    print(json.dumps({'seed': a.seed, 'n': sum(len(v) for v in chosen.values()), 'by_field': chosen}, indent=1))


def raw_sections(page_html):
    """Independent view: bibliography sections cut with regular expressions only."""
    out = []
    heads = list(BIB.finditer(page_html))
    for i, h in enumerate(heads):
        start = h.end()
        nxt = re.search(r'<h2[\s>]', page_html[start:])
        end = start + nxt.start() if nxt else len(page_html)
        if i + 1 < len(heads):
            end = min(end, heads[i + 1].start())
        seg = page_html[start:end]
        items = []
        for m in re.finditer(r'<(li|p)[\s>](.*?)</\1>', seg, re.S):
            text = re.sub(r'\s+', ' ', htmlmod.unescape(re.sub(r'<[^>]+>', ' ', m.group(2)))).strip()
            if text:
                items.append(text)
        dois = sorted({d for d in (normalize_doi(x) for x in DOI_PATTERN.findall(htmlmod.unescape(seg))) if d})
        out.append({'heading': h.group(2), 'items': items, 'dois': dois})
    return out


def cmd_sheet(a):
    pubs = load(a.manifest)
    sample = json.loads(Path(a.sample).read_text())
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for field, ids in sample['by_field'].items():
        for pid in ids:
            page = (Path(a.html_dir) / f'{pid}.html').read_text(encoding='utf-8', errors='replace')
            entries = [e for e in extract(page, pubs[pid]['url']) if e.kind in ('citation', 'further_reading', 'non_reference')]
            (out / f'{pid}.json').write_text(json.dumps({
                'post_id': pid, 'field': field, 'title': pubs[pid]['title'], 'url': pubs[pid]['url'],
                'raw': raw_sections(page),
                'extracted': [{'kind': e.kind, 'section': e.section, 'ordinal': e.ordinal, 'text': e.text,
                               'hrefs': e.hrefs, 'dois': e.dois, 'line': e.line, 'text_sha256': e.text_sha256}
                              for e in entries]}, ensure_ascii=False, indent=1))
    print(f'wrote {sum(len(v) for v in sample["by_field"].values())} sheets to {out}')


def cmd_score(a):
    judg = json.loads(Path(a.judgments).read_text())
    doi_status = json.loads(Path(a.doi_check).read_text()) if a.doi_check else {}
    tot, per_field = Counter(), defaultdict(Counter)
    for sheet in sorted(Path(a.sheet).glob('*.json')):
        s = json.loads(sheet.read_text())
        j = judg['pages'].get(str(s['post_id']))
        if j is None:
            continue
        c = Counter()
        cites = [e for e in s['extracted'] if e['kind'] == 'citation']
        raw_ref = [it for sec in s['raw'] if sec['heading'].lower() != 'further reading' for it in sec['items']]
        c['pages'] = 1
        c['extracted_citations'] = len(cites)
        c['false_entries'] = len(j.get('false_entries', []))
        c['raw_entries'] = len(raw_ref)
        c['missed_entries'] = len(j.get('missed_entries', []))
        c['true_entries'] = len(cites) - c['false_entries']
        c['wrong_target_type'] = len(j.get('wrong_target_type', []))
        raw_dois = {d for sec in s['raw'] if sec['heading'].lower() != 'further reading' for d in sec['dois']}
        got_dois = {d for e in cites for d in e['dois']}
        c['raw_dois'] = len(raw_dois)
        c['captured_dois'] = len(raw_dois & got_dois)
        c['extra_dois'] = len(got_dois - raw_dois)
        keys = Counter((tuple(e['dois']) or tuple(e['hrefs'][:1]) or (e['text'],)) for e in cites)
        c['duplicate_entries_in_page'] = sum(n - 1 for n in keys.values() if n > 1)
        c['entries_with_full_provenance'] = sum(1 for e in cites if e['section'] and e['ordinal'] and e['line'] and e['text_sha256'])
        for d in got_dois:
            st = doi_status.get(d)
            if st is not None:
                c['dois_checked'] += 1
                c['dois_resolving'] += st in (200, 301, 302, 303)
        tot.update(c)
        per_field[s['field']].update(c)

    def rates(c):
        p = c['true_entries'] / c['extracted_citations'] if c['extracted_citations'] else None
        found = c['true_entries']
        r = found / (found + c['missed_entries']) if found + c['missed_entries'] else None
        return {'pages': c['pages'], 'extracted': c['extracted_citations'], 'precision': p and round(p, 4),
                'recall': r and round(r, 4), 'doi_capture': c['raw_dois'] and round(c['captured_dois'] / c['raw_dois'], 4),
                'extra_dois': c['extra_dois'], 'doi_resolution': c['dois_checked'] and round(c['dois_resolving'] / c['dois_checked'], 4),
                'dois_checked': c['dois_checked'], 'wrong_target_type': c['wrong_target_type'],
                'duplicates_in_page': c['duplicate_entries_in_page'],
                'provenance_complete': c['extracted_citations'] and round(c['entries_with_full_provenance'] / c['extracted_citations'], 4)}
    print(json.dumps({'reviewer': judg.get('reviewer'), 'reviewed_at': judg.get('reviewed_at'),
                      'overall': rates(tot), 'by_field': {f: rates(c) for f, c in sorted(per_field.items())}}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('sample'); s.add_argument('--manifest', required=True); s.add_argument('--n', type=int, default=50)
    s.add_argument('--seed', type=int, default=20261203)
    t = sub.add_parser('sheet'); t.add_argument('--manifest', required=True); t.add_argument('--html-dir', required=True)
    t.add_argument('--sample', required=True); t.add_argument('--out', required=True)
    c = sub.add_parser('score'); c.add_argument('--sheet', required=True); c.add_argument('--judgments', required=True)
    c.add_argument('--doi-check')
    a = ap.parse_args()
    {'sample': cmd_sample, 'sheet': cmd_sheet, 'score': cmd_score}[a.cmd](a)


if __name__ == '__main__':
    main()
