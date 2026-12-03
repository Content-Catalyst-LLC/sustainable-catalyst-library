"""SC-DISCOVERY-01 D-J: representative topic maps for owner review (experiment; not part of the package).

For each method: community summaries (top topics by within-community co-occurrence, field mix, series count, example
publications) and a community-level map (one circle per community of >= 10 publications, sized by publications,
coloured by dominant field, linked by cross-community co-occurrence evidence). Output: one self-contained HTML file
per method plus a JSON summary. Labels are the corpus's own tags; nothing is interpreted automatically.
"""
from __future__ import annotations

import argparse
import html
import json
import math
from collections import Counter, defaultdict

import networkx as nx

import dj_community_comparison as d

METHODS = {
    "baseline-components-t2": ("components", "count", 2, None),
    "leiden-count-t1-r3": ("leiden", "count", 1, 3.0),
    "leiden-association-t1-r1": ("leiden", "association", 1, 1.0),
}
PALETTE = ["#2f6db5", "#d1495b", "#2a9d8f", "#e9a03b", "#7b5ea7", "#5c946e", "#c06c84", "#3d5a80", "#8d6a3f",
           "#4f9dc9", "#b5523b", "#6a8f2f", "#9c6fb6", "#707070"]


def summarise(name, cfg):
    method, weighting, th, res = cfg
    ids = d.DATA["ids"]; meta = d.DATA["meta"]; labels = d.DATA["topics"]
    g, counts = d.build_graph(ids, weighting=weighting, min_count=th)
    part = d.detect(g, method, res, 0)
    assignment = d.publication_assignment(part, ids)["assignment"]
    pubs = defaultdict(list)
    for p, c in assignment.items():
        pubs[c].append(p)
    within = Counter()
    between = Counter()
    for (a, b), c in counts.items():
        ca, cb = part[a], part[b]
        if ca == cb:
            within[a] += c; within[b] += c
        else:
            between[tuple(sorted((ca, cb)))] += c
    topics_of = defaultdict(list)
    for t, c in part.items():
        topics_of[c].append(t)
    rows = []
    for c, ps in sorted(pubs.items(), key=lambda kv: -len(kv[1])):
        fields = Counter(meta[p]["field"] for p in ps)
        top = sorted(topics_of[c], key=lambda t: (-within[t], labels.get(t) or t))[:8]
        conc = sorted(ps, key=lambda p: -sum(1 for t in d.DATA["pub_topics"][p] if part.get(t) == c) / max(1, len(d.DATA["pub_topics"][p])))
        rows.append({"community": c, "publications": len(ps), "topics": len(topics_of[c]),
                     "top_topics": [labels.get(t) or t for t in top],
                     "fields": [[f, n] for f, n in fields.most_common(4)], "dominant_field_share": round(fields.most_common(1)[0][1] / len(ps), 3),
                     "series": len({meta[p]["series"] for p in ps}),
                     "examples": [meta[p]["title"] for p in conc[:3]]})
    return {"name": name, "method": method, "weighting": weighting, "min_cooccurrence": th, "resolution": res,
            "communities": rows, "between": {f"{a}|{b}": v for (a, b), v in between.items()}}


def svg_map(summary, field_colors):
    big = [r for r in summary["communities"] if r["publications"] >= 10]
    keep = {r["community"] for r in big}
    m = nx.Graph()
    for r in big:
        m.add_node(r["community"])
    for key, v in summary["between"].items():
        a, b = key.split("|")
        if a in keep and b in keep and v >= 3:
            m.add_edge(a, b, weight=v)
    pos = nx.spring_layout(m, seed=1, weight="weight", k=1.6 / math.sqrt(max(1, len(m))), iterations=200)
    W, H, pad = 980, 720, 70
    xs = [p[0] for p in pos.values()] or [0]; ys = [p[1] for p in pos.values()] or [0]
    sx = lambda x: pad + (x - min(xs)) / ((max(xs) - min(xs)) or 1) * (W - 2 * pad)
    sy = lambda y: pad + (y - min(ys)) / ((max(ys) - min(ys)) or 1) * (H - 2 * pad)
    maxw = max([e[2]["weight"] for e in m.edges(data=True)] or [1])
    maxp = max([r["publications"] for r in big] or [1])
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Community map {html.escape(summary["name"])}">']
    for a, b, e in m.edges(data=True):
        out.append(f'<line x1="{sx(pos[a][0]):.1f}" y1="{sy(pos[a][1]):.1f}" x2="{sx(pos[b][0]):.1f}" y2="{sy(pos[b][1]):.1f}" '
                   f'stroke="var(--edge)" stroke-width="{0.5 + 4 * e["weight"] / maxw:.2f}" stroke-opacity="0.5"/>')
    for rank, r in enumerate(big):
        x, y = sx(pos[r["community"]][0]), sy(pos[r["community"]][1])
        rad = 6 + 44 * math.sqrt(r["publications"] / maxp)
        col = field_colors.get(r["fields"][0][0], "#888")
        tip = html.escape(f'{r["publications"]} publications · {", ".join(r["top_topics"][:5])} · ' + "; ".join(f"{f} {n}" for f, n in r["fields"]))
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rad:.1f}" fill="{col}" fill-opacity="{0.35 + 0.55 * r["dominant_field_share"]:.2f}" stroke="var(--bg)" stroke-width="1.5"><title>{tip}</title></circle>')
        if rank < 22:
            out.append(f'<text x="{x:.1f}" y="{y + rad + 12:.1f}" text-anchor="middle" class="lbl">{html.escape(", ".join(r["top_topics"][:2]))[:48]}</text>')
    out.append("</svg>")
    return "\n".join(out)


def page(summary, field_colors):
    rows = []
    for r in summary["communities"][:40]:
        rows.append(f'<tr><td>{r["publications"]}</td><td>{r["topics"]}</td><td>{html.escape(", ".join(r["top_topics"][:6]))}</td>'
                    f'<td>{html.escape("; ".join(f"{f} {n}" for f, n in r["fields"]))}</td><td>{r["series"]}</td>'
                    f'<td>{html.escape(" | ".join(r["examples"]))}</td></tr>')
    legend = " ".join(f'<span class="sw" style="background:{c}"></span>{html.escape(f)}' for f, c in field_colors.items())
    cfg = f'{summary["method"]}, weights {summary["weighting"]}, minimum co-occurrence {summary["min_cooccurrence"]}, resolution {summary["resolution"]}'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Topic map {html.escape(summary["name"])}</title><style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#5f6368;--edge:#8a8f98;--line:#e3e3e6}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16171a;--fg:#ececf0;--muted:#a3a7ae;--edge:#7b818b;--line:#2c2e33}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0;padding:16px;max-width:1100px}}
svg{{width:100%;height:auto;border:1px solid var(--line);border-radius:8px}} .lbl{{font-size:10px;fill:var(--muted)}}
table{{border-collapse:collapse;width:100%;font-size:12px}} td,th{{border-bottom:1px solid var(--line);padding:4px 6px;vertical-align:top;text-align:left}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px}} .note{{color:var(--muted)}} .wrap{{overflow-x:auto}}
</style></head><body><h1>Topic map: {html.escape(summary["name"])}</h1>
<p class="note">{html.escape(cfg)}. Local corpus (2,176 publications, tags as topics). Communities are descriptive partitions of tag co-occurrence, not established research areas; colour is the dominant field, opacity its share. Communities under 10 publications are omitted from the map.</p>
<p>{legend}</p>{svg_map(summary, field_colors)}
<h2>Largest 40 communities</h2><div class="wrap"><table><tr><th>Pubs</th><th>Topics</th><th>Top topics</th><th>Fields</th><th>Series</th><th>Example publications</th></tr>{"".join(rows)}</table></div></body></html>"""


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("graph"); ap.add_argument("outdir"); args = ap.parse_args()
    d.init(args.graph)
    fields = [f for f, _ in Counter(m["field"] for m in d.DATA["meta"].values()).most_common()]
    field_colors = {f: PALETTE[i] if i < len(PALETTE) - 1 else PALETTE[-1] for i, f in enumerate(fields)}
    allsum = {}
    for name, cfg in METHODS.items():
        s = summarise(name, cfg); allsum[name] = {k: v for k, v in s.items() if k != "between"}
        open(f"{args.outdir}/topic-map-{name}.html", "w").write(page(s, field_colors))
    json.dump(allsum, open(f"{args.outdir}/topic-map-summaries.json", "w"), indent=1)
    print("maps written:", ", ".join(METHODS))


if __name__ == "__main__":
    main()
