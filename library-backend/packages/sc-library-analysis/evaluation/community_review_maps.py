"""Owner-review community maps from ``sc_library_analysis.topic_communities`` output (experiment; not part of the package).

Builds one self-contained HTML page that keeps the scientific safeguards visible: limitations and guardrails first;
publications without topics; publications spanning communities and their secondary memberships; topic and community
stability; and the statement that communities are inferred from editorial tags, not documented evidence. Reuses the
map drawing of ``dj_topic_maps``. Usage: community_review_maps.py <graph.json> <module-output.json> <out.html>
"""
from __future__ import annotations

import html
import json
import statistics
import sys
from collections import Counter, defaultdict

from dj_topic_maps import PALETTE, svg_map


def main(graph_path, result_path, out_path):
    g = json.load(open(graph_path)); r = json.load(open(result_path))
    meta, labels = g["publication_meta"], g["topics"]
    evidence = {(a, b): n for a, b, n in g["cooccurrence"]}
    mem = r["publication_memberships"]; tmem = r["topic_memberships"]
    primary = defaultdict(list)
    for p, m in mem.items():
        primary[m["primary"]].append(p)
    within, between = Counter(), Counter()
    for (a, b), n in evidence.items():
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
        unstable = [labels.get(t) or t for t in c["topic_ids"] if (tmem[t]["stability"] or 0) < 0.5]
        spans = sum(1 for p in ps if mem[p]["spans_communities"])
        rows.append({"community": c["id"], "publications": len(ps), "with_topics_here": c["publications_with_topics_here"],
                     "topics": c["topics"], "stability": c["stability_mean"], "top_topics": [labels.get(t) or t for t in top],
                     "fields": [[f, n] for f, n in fields.most_common(4)],
                     "dominant_field_share": round(fields.most_common(1)[0][1] / len(ps), 3),
                     "series": len({meta[p]["series"] for p in ps}), "spanning": spans, "unstable_topics": unstable,
                     "examples": [meta[p]["title"] for p in sorted(ps, key=lambda p: -mem[p]["primary_share"])[:3]]})
    rows.sort(key=lambda x: -x["publications"])
    fields_all = [f for f, _ in Counter(m["field"] for m in meta.values()).most_common()]
    colors = {f: PALETTE[min(i, len(PALETTE) - 1)] for i, f in enumerate(fields_all)}
    summary = {"name": "leiden-review", "communities": rows,
               "between": {f"{a}|{b}": v for (a, b), v in between.items()}}
    s = r["summary"]; stab = [m["stability"] for m in tmem.values() if m["stability"] is not None]
    secondary = sorted(((p, m) for p, m in mem.items() if m["secondary"]), key=lambda pm: -pm[1]["secondary"][0]["share"])
    cname = {row["community"]: ", ".join(row["top_topics"][:2]) for row in rows}
    esc = html.escape
    table = "".join(
        f'<tr><td>{x["publications"]}</td><td>{x["spanning"]}</td><td>{x["topics"]}</td><td>{x["stability"]}</td>'
        f'<td>{esc(", ".join(x["top_topics"][:6]))}</td><td>{esc("; ".join(f"{f} {n}" for f, n in x["fields"]))}</td>'
        f'<td>{x["series"]}</td><td>{esc(", ".join(x["unstable_topics"][:5]) or "—")}</td><td>{esc(" | ".join(x["examples"]))}</td></tr>'
        for x in rows[:45])
    sec_rows = "".join(
        f'<tr><td>{esc(meta[p]["title"])}</td><td>{esc(cname.get(m["primary"], m["primary"]))} ({m["primary_share"]})</td>'
        f'<td>{esc("; ".join(cname.get(x["community"], x["community"]) + " (" + str(x["share"]) + ")" for x in m["secondary"]))}</td></tr>'
        for p, m in secondary[:40])
    # Stability distribution (10 bins) and communities linked through secondary memberships.
    bins = [0] * 10
    for x in stab:
        bins[min(9, int(x * 10))] += 1
    peak = max(bins) or 1
    bars = "".join(
        f'<rect x="{40 + i * 52}" y="{150 - 130 * b / peak:.1f}" width="44" height="{130 * b / peak:.1f}" fill="var(--edge)"><title>{i / 10:.1f}–{(i + 1) / 10:.1f}: {b} topics</title></rect>'
        f'<text x="{62 + i * 52}" y="166" text-anchor="middle" class="lbl">{i / 10:.1f}</text>'
        f'<text x="{62 + i * 52}" y="{144 - 130 * b / peak:.1f}" text-anchor="middle" class="lbl">{b}</text>'
        for i, b in enumerate(bins))
    hist = f'<svg viewBox="0 0 580 180" role="img" aria-label="Topic stability distribution">{bars}</svg>'
    links = Counter()
    for p_, m in mem.items():
        for x in m["secondary"]:
            links[(m["primary"], x["community"])] += 1
    link_rows = "".join(
        f'<tr><td>{esc(cname.get(a, a))}</td><td>{esc(cname.get(b, b))}</td><td>{n}</td></tr>'
        for (a, b), n in links.most_common(25))
    untagged = "".join(f"<li>{esc(meta[p]['title'])}</li>" for p in r["publications_without_topics"])
    method = r["method"]; params = r["parameters"]
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Topic community review</title><style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#5f6368;--edge:#8a8f98;--line:#e3e3e6;--warn:#fff6e0;--warnfg:#5a4300}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16171a;--fg:#ececf0;--muted:#a3a7ae;--edge:#7b818b;--line:#2c2e33;--warn:#2d2614;--warnfg:#f2dca0}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0 auto;padding:16px;max-width:1100px}}
svg{{width:100%;height:auto;border:1px solid var(--line);border-radius:8px}} .lbl{{font-size:10px;fill:var(--muted)}}
table{{border-collapse:collapse;width:100%;font-size:12px}} td,th{{border-bottom:1px solid var(--line);padding:4px 6px;vertical-align:top;text-align:left}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px}} .note{{color:var(--muted)}} .wrap{{overflow-x:auto}}
.box{{background:var(--warn);color:var(--warnfg);padding:10px 14px;border-radius:8px}} dl{{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px}} dt{{color:var(--muted)}}
</style></head><body>
<h1>Topic community review (owner review; not a production default)</h1>
<div class="box"><strong>Exploratory and descriptive.</strong> Communities are inferred from co-occurrence of editorial tags. They are not documented scientific evidence, not established research areas, and are not promoted to the knowledge graph. Limitations: {esc(" ".join(r["limitations"]))}</div>
<h2>Run</h2><dl>
<dt>Method</dt><dd>{esc(method["name"])} ({esc(method["metric"] or "")}), {esc(method["implementation_version"])}; requested {esc(method["requested"])}, used {esc(method["used"])}</dd>
<dt>Parameters</dt><dd>resolution {params.get("resolution")}, minimum co-occurrence {params["min_cooccurrence"]}, weights {esc(params.get("weight", "—"))}, evidence per pair {esc(params["evidence_per_pair"])}</dd>
<dt>Seed / stability runs</dt><dd>{r["seed"]} / seeds {r["stability_seeds"][0] if r["stability_seeds"] else "—"}–{r["stability_seeds"][-1] if r["stability_seeds"] else "—"}</dd>
<dt>Input fingerprint</dt><dd><code>{r["input_fingerprint_sha256"]}</code></dd></dl>
<h2>Coverage and membership</h2><dl>
<dt>Publications</dt><dd>{s["publications"]}: placed {s["publications_placed"]}; <strong>without topics {s["publications_without_topics"]}</strong> (listed below)</dd>
<dt>Spanning communities</dt><dd><strong>{s["publications_spanning_communities"]}</strong> ({s["publications_spanning_communities"] / max(1, s["publications_placed"]):.0%} of placed); {len(secondary)} have a secondary community holding at least {r["min_secondary_share"]:.0%} of their topics</dd>
<dt>Communities</dt><dd>{s["communities"]}; largest holds {s["largest_primary_share"]:.1%} of placed publications</dd>
<dt>Topic stability</dt><dd>mean {statistics.mean(stab):.2f}, median {statistics.median(stab):.2f}; {sum(1 for x in stab if x < 0.5)} of {len(stab)} topics below 0.5. {esc(r["stability_semantics"] or "")}</dd></dl>
<h2>Topic stability distribution</h2><p class="note">Topics per stability band (mean Jaccard overlap across seeded repeats). Low bands mark topics whose community assignment should not be relied on.</p>{hist}
<h2>Community map</h2><p class="note">Circles: communities by primary publications (≥10 shown), colour = dominant field, opacity = its share; lines = cross-community co-occurrence evidence.</p>
<p>{" ".join(f'<span class="sw" style="background:{c}"></span>{esc(f)}' for f, c in colors.items())}</p>{svg_map(summary, colors)}
<h2>Communities (largest 45)</h2><div class="wrap"><table><tr><th>Pubs (primary)</th><th>of which spanning</th><th>Topics</th><th>Stability</th><th>Top topics</th><th>Fields</th><th>Series</th><th>Unstable topics (&lt;0.5)</th><th>Example publications</th></tr>{table}</table></div>
<h2>Publications with secondary memberships (strongest 40)</h2><div class="wrap"><table><tr><th>Publication</th><th>Primary (share)</th><th>Secondary (share)</th></tr>{sec_rows}</table></div>
<h2>Communities linked through secondary memberships (top 25)</h2><p class="note">Publications whose primary community is on the left and which hold at least {r["min_secondary_share"]:.0%} of their topics in the community on the right. These are candidate cross-community relationships for review, not established links.</p><div class="wrap"><table><tr><th>Primary community</th><th>Secondary community</th><th>Publications</th></tr>{link_rows}</table></div>
<h2>Publications without topics ({s["publications_without_topics"]})</h2><p class="note">No tag method can place these; they need tags or reviewed concepts.</p><ul>{untagged}</ul>
</body></html>"""
    open(out_path, "w").write(page)
    print("written", out_path)


if __name__ == "__main__":
    main(*sys.argv[1:4])
