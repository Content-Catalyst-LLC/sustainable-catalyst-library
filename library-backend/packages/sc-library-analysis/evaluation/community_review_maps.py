"""Owner-review community maps from ``sc_library_analysis.topic_communities`` output (experiment; not part of the package).

Builds one self-contained HTML page that keeps the scientific safeguards visible:
- limitations and guardrails first;
- publications without topics;
- publications spanning communities, and their secondary memberships;
- topic and community stability (or a statement that the method does not measure it);
- the statement that communities are inferred from editorial tags, not documented evidence.

It also draws a stratified sample of communities for expert review (largest, most cross-field, least stable), each with
a topic-level map and a blank review record. Works for both methods (Leiden and the connected-components baseline).
Reuses the community map of ``dj_topic_maps``.

Usage: community_review_maps.py <graph.json> <module-output.json> <out.html>
"""
from __future__ import annotations

import html
import json
import math
import statistics
import sys
from collections import Counter, defaultdict

import networkx as nx

from dj_topic_maps import PALETTE, svg_map

esc = html.escape
SAMPLE_PER_STRATUM = 3
SAMPLE_MIN_PUBLICATIONS = 10
TOPICS_PER_SAMPLE_MAP = 30


def _fmt(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


def community_rows(g, r):
    """Per-community summaries keyed on primary publications (the page's tables and the review sample)."""
    meta, labels = g["publication_meta"], g["topics"]
    mem, tmem = r["publication_memberships"], r["topic_memberships"]
    primary = defaultdict(list)
    for p, m in mem.items():
        primary[m["primary"]].append(p)
    within, between = Counter(), Counter()
    for a, b, n in g["cooccurrence"]:
        if a not in tmem or b not in tmem:
            continue
        ca, cb = tmem[a]["community"], tmem[b]["community"]
        if ca == cb:
            within[a] += n; within[b] += n
        else:
            between[tuple(sorted((ca, cb)))] += n
    rows = []
    for c in r["communities"]:
        ps = primary.get(c["id"], [])
        if not ps:
            continue
        fields = Counter(meta[p]["field"] for p in ps)
        top = sorted(c["topic_ids"], key=lambda t: (-within[t], labels.get(t) or t))[:8]
        unstable = [labels.get(t) or t for t in c["topic_ids"]
                    if tmem[t]["stability"] is not None and tmem[t]["stability"] < 0.5]
        rows.append({"community": c["id"], "publications": len(ps), "with_topics_here": c["publications_with_topics_here"],
                     "topics": c["topics"], "topic_ids": c["topic_ids"], "stability": c["stability_mean"],
                     "top_topics": [labels.get(t) or t for t in top],
                     "fields": [[f, n] for f, n in fields.most_common(4)],
                     "dominant_field_share": round(fields.most_common(1)[0][1] / len(ps), 3),
                     "series": len({meta[p]["series"] for p in ps}),
                     "spanning": sum(1 for p in ps if mem[p]["spans_communities"]), "unstable_topics": unstable,
                     "examples": [meta[p]["title"] for p in sorted(ps, key=lambda p: (-mem[p]["primary_share"], p))[:3]]})
    rows.sort(key=lambda x: (-x["publications"], x["community"]))
    return rows, within, between


def review_sample(rows):
    """Stratified sample for expert review: largest, most cross-field, least stable (each community once)."""
    eligible = [x for x in rows if x["publications"] >= SAMPLE_MIN_PUBLICATIONS]
    strata = [("largest", eligible),
              ("most cross-field", sorted(eligible, key=lambda x: (x["dominant_field_share"], -x["publications"], x["community"]))),
              ("least stable", sorted((x for x in eligible if x["stability"] is not None),
                                      key=lambda x: (x["stability"], -x["publications"], x["community"])))]
    chosen, seen = [], set()
    for name, ordered in strata:
        k = 0
        for x in ordered:
            if k == SAMPLE_PER_STRATUM:
                break
            if x["community"] not in seen:
                seen.add(x["community"]); chosen.append((name, x)); k += 1
    return chosen


def topic_map(g, r, row):
    """Topic-level map of one community: within-community co-occurrence; size = publications, dashed = unstable."""
    labels, tmem = g["topics"], r["topic_memberships"]
    members = set(row["topic_ids"])
    pubs_per_topic = Counter(t for ts in g["publication_topics"].values() for t in set(ts) if t in members)
    keep = set(sorted(members, key=lambda t: (-pubs_per_topic[t], t))[:TOPICS_PER_SAMPLE_MAP])
    m = nx.Graph()
    m.add_nodes_from(sorted(keep))
    for a, b, n in g["cooccurrence"]:
        if a in keep and b in keep:
            m.add_edge(a, b, weight=n)
    pos = nx.spring_layout(m, seed=1, weight="weight", k=1.8 / math.sqrt(max(1, len(m))), iterations=200)
    W, H, pad = 760, 420, 60
    xs = [p[0] for p in pos.values()] or [0]; ys = [p[1] for p in pos.values()] or [0]
    sx = lambda x: pad + (x - min(xs)) / ((max(xs) - min(xs)) or 1) * (W - 2 * pad)
    sy = lambda y: pad / 2 + (y - min(ys)) / ((max(ys) - min(ys)) or 1) * (H - 1.5 * pad)
    maxw = max([e[2]["weight"] for e in m.edges(data=True)] or [1]); maxp = max(pubs_per_topic.values() or [1])
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Topics of community {esc(row["community"])}">']
    for a, b, e in m.edges(data=True):
        out.append(f'<line x1="{sx(pos[a][0]):.1f}" y1="{sy(pos[a][1]):.1f}" x2="{sx(pos[b][0]):.1f}" y2="{sy(pos[b][1]):.1f}" '
                   f'stroke="var(--edge)" stroke-width="{0.4 + 3 * e["weight"] / maxw:.2f}" stroke-opacity="0.45"/>')
    for t in sorted(keep):
        x, y = sx(pos[t][0]), sy(pos[t][1]); s = tmem[t]["stability"]
        rad = 4 + 14 * math.sqrt(pubs_per_topic[t] / maxp)
        dash = ' stroke-dasharray="3 2" stroke="var(--warnfg)"' if s is not None and s < 0.5 else ' stroke="var(--bg)"'
        tip = esc(f'{labels.get(t) or t} · {pubs_per_topic[t]} publications · stability {_fmt(s)}')
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rad:.1f}" fill="{PALETTE[0]}" fill-opacity="0.55" stroke-width="1.5"{dash}><title>{tip}</title></circle>'
                   f'<text x="{x:.1f}" y="{y + rad + 11:.1f}" text-anchor="middle" class="lbl">{esc((labels.get(t) or t)[:32])}</text>')
    out.append("</svg>")
    note = f"{len(keep)} of {len(members)} topics shown (most publications first)." if len(members) > len(keep) else f"All {len(members)} topics shown."
    return "\n".join(out), note


def build_page(g, r):
    meta, labels = g["publication_meta"], g["topics"]
    mem, tmem = r["publication_memberships"], r["topic_memberships"]
    rows, within, between = community_rows(g, r)
    fields_all = [f for f, _ in Counter(m["field"] for m in meta.values()).most_common()]
    colors = {f: PALETTE[min(i, len(PALETTE) - 1)] for i, f in enumerate(fields_all)}
    summary = {"name": "community-review", "communities": rows, "between": {f"{a}|{b}": v for (a, b), v in between.items()}}
    s = r["summary"]; method = r["method"]; params = r["parameters"]
    stab = [m["stability"] for m in tmem.values() if m["stability"] is not None]
    measured = bool(stab)
    secondary = sorted(((p, m) for p, m in mem.items() if m["secondary"]), key=lambda pm: (-pm[1]["secondary"][0]["share"], pm[0]))
    cname = {row["community"]: ", ".join(row["top_topics"][:2]) for row in rows}

    if measured:
        bins = [0] * 10
        for x in stab:
            bins[min(9, int(x * 10))] += 1
        peak = max(bins) or 1
        bars = "".join(
            f'<rect x="{40 + i * 52}" y="{150 - 130 * b / peak:.1f}" width="44" height="{130 * b / peak:.1f}" fill="var(--edge)"><title>{i / 10:.1f}–{(i + 1) / 10:.1f}: {b} topics</title></rect>'
            f'<text x="{62 + i * 52}" y="166" text-anchor="middle" class="lbl">{i / 10:.1f}</text>'
            f'<text x="{62 + i * 52}" y="{144 - 130 * b / peak:.1f}" text-anchor="middle" class="lbl">{b}</text>'
            for i, b in enumerate(bins))
        stability_line = (f'mean {statistics.mean(stab):.2f}, median {statistics.median(stab):.2f}; '
                          f'{sum(1 for x in stab if x < 0.5)} of {len(stab)} topics below 0.5. {esc(r["stability_semantics"] or "")}')
        stability_section = (f'<h2>Topic stability distribution</h2><p class="note">Topics per stability band (mean Jaccard overlap across seeded repeats). '
                             f'Low bands mark topics whose community assignment should not be relied on.</p>'
                             f'<svg viewBox="0 0 580 180" role="img" aria-label="Topic stability distribution">{bars}</svg>')
    else:
        stability_line = "not measured: this method is deterministic and claims no membership score"
        stability_section = ('<h2>Topic stability</h2><p class="note">Not measured for this method. Connected components give one fixed '
                             'partition per threshold; a fixed result is not evidence that the grouping is meaningful.</p>')

    table = "".join(
        f'<tr><td>{x["publications"]}</td><td>{x["spanning"]}</td><td>{x["topics"]}</td><td>{_fmt(x["stability"])}</td>'
        f'<td>{esc(", ".join(x["top_topics"][:6]))}</td><td>{esc("; ".join(f"{f} {n}" for f, n in x["fields"]))}</td>'
        f'<td>{x["series"]}</td><td>{esc(", ".join(x["unstable_topics"][:5]) or "—")}</td><td>{esc(" | ".join(x["examples"]))}</td></tr>'
        for x in rows[:45])
    sec_rows = "".join(
        f'<tr><td>{esc(meta[p]["title"])}</td><td>{esc(cname.get(m["primary"], m["primary"]))} ({m["primary_share"]})</td>'
        f'<td>{esc("; ".join(cname.get(x["community"], x["community"]) + " (" + str(x["share"]) + ")" for x in m["secondary"]))}</td></tr>'
        for p, m in secondary[:40])
    links = Counter()
    for m in mem.values():
        for x in m["secondary"]:
            links[(m["primary"], x["community"])] += 1
    link_rows = "".join(f'<tr><td>{esc(cname.get(a, a))}</td><td>{esc(cname.get(b, b))}</td><td>{n}</td></tr>'
                        for (a, b), n in sorted(links.items(), key=lambda kv: (-kv[1], kv[0]))[:25])

    samples = []
    for stratum, row in review_sample(rows):
        svg, note = topic_map(g, r, row)
        neighbours = sorted(((v, b if a == row["community"] else a) for (a, b), v in between.items() if row["community"] in (a, b)), reverse=True)[:4]
        samples.append(
            f'<section class="sample"><h3>{esc(stratum.capitalize())}: {esc(cname[row["community"]])} <span class="note">({esc(row["community"])})</span></h3>'
            f'<dl><dt>Publications</dt><dd>{row["publications"]} primary, {row["spanning"]} of them spanning; {row["with_topics_here"]} with any topic here</dd>'
            f'<dt>Fields</dt><dd>{esc("; ".join(f"{f} {n}" for f, n in row["fields"]))} (dominant share {row["dominant_field_share"]:.0%})</dd>'
            f'<dt>Stability</dt><dd>{_fmt(row["stability"])}; unstable topics: {esc(", ".join(row["unstable_topics"][:8]) or "none")}</dd>'
            f'<dt>Strongest links out</dt><dd>{esc("; ".join(f"{cname.get(c, c)} ({v})" for v, c in neighbours) or "none")}</dd>'
            f'<dt>Examples</dt><dd>{esc(" | ".join(row["examples"]))}</dd></dl>'
            f'<p class="note">{note} Circle size = publications with the topic; dashed outline = stability below 0.5; lines = co-occurrence inside the community.</p>{svg}'
            f'<table class="form"><tr><th>Judgement (coherent / mixed / spurious)</th><th>Reviewer</th><th>Date</th><th>Notes</th></tr>'
            f'<tr><td>&nbsp;</td><td></td><td></td><td></td></tr></table></section>')
    sample_section = ('<h2>Expert review sample</h2><p class="note">Stratified sample of communities with at least '
                      f'{SAMPLE_MIN_PUBLICATIONS} publications: the {SAMPLE_PER_STRATUM} largest, the {SAMPLE_PER_STRATUM} with the most mixed fields'
                      f'{f", and the {SAMPLE_PER_STRATUM} least stable" if measured else " (no stability stratum: not measured)"}. '
                      'Judgements recorded here are owner review records about the grouping, not evidence about the publications.</p>'
                      + ("".join(samples) or '<p class="note">No community reaches the sample size.</p>'))

    untagged = "".join(f"<li>{esc(meta[p]['title'])}</li>" for p in r["publications_without_topics"])
    seeds = r["stability_seeds"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Topic community review</title><style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#5f6368;--edge:#8a8f98;--line:#e3e3e6;--warn:#fff6e0;--warnfg:#7a5a00}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16171a;--fg:#ececf0;--muted:#a3a7ae;--edge:#7b818b;--line:#2c2e33;--warn:#2d2614;--warnfg:#f2dca0}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0 auto;padding:16px;max-width:1100px}}
svg{{width:100%;height:auto;border:1px solid var(--line);border-radius:8px}} .lbl{{font-size:10px;fill:var(--muted)}}
table{{border-collapse:collapse;width:100%;font-size:12px}} td,th{{border-bottom:1px solid var(--line);padding:4px 6px;vertical-align:top;text-align:left}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px}} .note{{color:var(--muted)}} .wrap{{overflow-x:auto}}
.box{{background:var(--warn);color:var(--warnfg);padding:10px 14px;border-radius:8px}} dl{{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px}} dt{{color:var(--muted)}}
.sample{{border-top:1px solid var(--line);margin-top:18px}} .form td{{height:28px;border:1px solid var(--line)}}
</style></head><body>
<h1>Topic community review (owner review; not a production default)</h1>
<div class="box"><strong>Exploratory and descriptive.</strong> Communities are inferred from co-occurrence of editorial tags. They are not documented scientific evidence, not established research areas, and are not promoted to the knowledge graph. Limitations: {esc(" ".join(r["limitations"]))}</div>
<h2>Run</h2><dl>
<dt>Method</dt><dd>{esc(method["name"])}{f" ({esc(method['metric'])})" if method.get("metric") else ""}, {esc(method["implementation_version"] or "")}; requested {esc(method["requested"])}, used {esc(method["used"])}{f"; fallback: {esc(method['fallback_reason'])}" if method.get("fallback_reason") else ""}</dd>
<dt>Parameters</dt><dd>resolution {params.get("resolution", "—")}, minimum co-occurrence {params["min_cooccurrence"]}, evidence per pair {esc(str(params.get("evidence_per_pair", "—")))}</dd>
<dt>Seed / stability runs</dt><dd>{r["seed"] if r["seed"] is not None else "—"} / {f"seeds {seeds[0]}–{seeds[-1]}" if seeds else "none"}</dd>
<dt>Input fingerprint</dt><dd><code>{r["input_fingerprint_sha256"]}</code></dd></dl>
<h2>Coverage and membership</h2><dl>
<dt>Publications</dt><dd>{s["publications"]}: placed {s["publications_placed"]}; <strong>without topics {s["publications_without_topics"]}</strong> (listed below)</dd>
<dt>Spanning communities</dt><dd><strong>{s["publications_spanning_communities"]}</strong> ({s["publications_spanning_communities"] / max(1, s["publications_placed"]):.0%} of placed); {len(secondary)} have a secondary community holding at least {r["min_secondary_share"]:.0%} of their topics</dd>
<dt>Communities</dt><dd>{s["communities"]}; largest holds {s["largest_primary_share"]:.1%} of placed publications</dd>
<dt>Topic stability</dt><dd>{stability_line}</dd></dl>
{stability_section}
<h2>Community map</h2><p class="note">Circles: communities by primary publications (≥10 shown), colour = dominant field, opacity = its share; lines = cross-community co-occurrence evidence.</p>
<p>{" ".join(f'<span class="sw" style="background:{c}"></span>{esc(f)}' for f, c in colors.items())}</p>{svg_map(summary, colors)}
{sample_section}
<h2>Communities (largest 45)</h2><div class="wrap"><table><tr><th>Pubs (primary)</th><th>of which spanning</th><th>Topics</th><th>Stability</th><th>Top topics</th><th>Fields</th><th>Series</th><th>Unstable topics (&lt;0.5)</th><th>Example publications</th></tr>{table}</table></div>
<h2>Publications with secondary memberships (strongest 40)</h2><div class="wrap"><table><tr><th>Publication</th><th>Primary (share)</th><th>Secondary (share)</th></tr>{sec_rows or '<tr><td colspan="3">none</td></tr>'}</table></div>
<h2>Communities linked through secondary memberships (top 25)</h2><p class="note">Publications whose primary community is on the left and which hold at least {r["min_secondary_share"]:.0%} of their topics in the community on the right. These are candidate cross-community relationships for review, not established links.</p><div class="wrap"><table><tr><th>Primary community</th><th>Secondary community</th><th>Publications</th></tr>{link_rows or '<tr><td colspan="3">none</td></tr>'}</table></div>
<h2>Publications without topics ({s["publications_without_topics"]})</h2><p class="note">No tag method can place these; they need tags or reviewed concepts.</p><ul>{untagged}</ul>
</body></html>"""


def main(graph_path, result_path, out_path):
    page = build_page(json.load(open(graph_path)), json.load(open(result_path)))
    with open(out_path, "w") as fh:
        fh.write(page)
    print("written", out_path)


if __name__ == "__main__":
    main(*sys.argv[1:4])
