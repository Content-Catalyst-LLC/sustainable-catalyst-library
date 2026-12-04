"""Connected components versus Leiden: owner-review comparison of the sampled communities (experiment; not part of the package).

For each community in the expert-review sample (``community_review_maps.review_sample``) it reports:
- representative topics and publications;
- research fields and publication series;
- primary and secondary memberships;
- membership stability;
- the strongest relationships between the community's topics;
- potentially misleading or weak relationships;
- what the connected-components baseline does with the same topics.

No new graph renderer: the interactive maps are ``sc-shared-research-graph/1.0`` graphs (the Workspace shared research
graph contract, one contract for Library, Workspace and Lab) drawn by the existing shared runtime script, which the page
loads unchanged from a local copy whose SHA-256 is recorded. Node kinds stay ``community``, ``topic`` and
``publication`` because the contract derives a node's group from its kind; relationship strength and weakness are
carried in the edge ``relation`` so the runtime's relation filter can show or hide them. Every edge is
``explicit: false`` (inferred from tag co-occurrence, not a documented relationship).

Usage:
  community_method_comparison.py <graph.json> <leiden-output.json> <components-output.json>
      <runtime.js> <workspace-shell.css> <out-dir>
Writes <out-dir>/community-method-comparison.html, ...-graphs.json, ...-manifest.json and assets/.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
import shutil
import statistics
import sys
from collections import Counter, defaultdict

from community_review_maps import community_rows, review_sample

GRAPH_SCHEMA = "sc-shared-research-graph/1.0"
UNSTABLE = 0.5
REL_UNSTABLE = "co-occurs: involves unstable topic"
REL_SINGLE = "co-occurs: single publication"
REL_STRONG = "co-occurs: strong"
REL_PLAIN = "co-occurs"
REL_NEIGHBOUR = "co-occurrence link to neighbouring community"
REL_PRIMARY = "primary member of"
REL_SECONDARY = "secondary member of"
REL_REPRESENTATIVE = "representative topic of"
MAP_TOPICS, MAP_NEIGHBOURS, MAP_PRIMARY_PUBS, MAP_INCOMING_PUBS = 25, 4, 6, 4
esc = html.escape


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_runtime_css(shell_css: str) -> str:
    """Keep only the shared-graph rules (``.sgr-*``, ``.shared-research-graph``) from the Workspace shell stylesheet."""
    keep, i, n = [], 0, len(shell_css)
    while i < n:
        j = shell_css.find("{", i)
        if j < 0:
            break
        selector = shell_css[i:j].strip()
        if selector.startswith("@media"):
            depth, k = 1, j + 1
            while k < n and depth:
                depth += {"{": 1, "}": -1}.get(shell_css[k], 0); k += 1
            inner = extract_runtime_css(shell_css[j + 1:k - 1])
            if inner:
                keep.append(f"{selector}{{{inner}}}")
            i = k
            continue
        k = shell_css.find("}", j)
        if re.search(r"\.sgr-|\.shared-research-graph", selector):
            keep.append(shell_css[i:k + 1].strip())
        i = k + 1
    return "\n".join(keep)


def _effective(sizes):
    total = sum(sizes)
    if not total:
        return 0.0
    return math.exp(-sum(s / total * math.log(s / total) for s in sizes if s))


def method_summary(r):
    sizes = Counter(m["primary"] for m in r["publication_memberships"].values())
    stab = [m["stability"] for m in r["topic_memberships"].values() if m["stability"] is not None]
    s = r["summary"]
    return {"method": r["method"]["used"], "communities": s["communities"],
            "communities_with_10_or_more_publications": sum(1 for v in sizes.values() if v >= 10),
            "largest_primary_share": s["largest_primary_share"], "effective_communities": round(_effective(list(sizes.values())), 1),
            "publications_spanning_communities": s["publications_spanning_communities"],
            "publications_with_secondary": sum(1 for m in r["publication_memberships"].values() if m["secondary"]),
            "publications_without_topics": s["publications_without_topics"],
            "topic_stability_median": round(statistics.median(stab), 2) if stab else None,
            "topics_below_0_5": sum(1 for x in stab if x < UNSTABLE) if stab else None}


class Context:
    def __init__(self, g, leiden, components):
        self.g, self.r, self.base = g, leiden, components
        self.labels, self.meta = g["topics"], g["publication_meta"]
        self.tmem, self.mem = leiden["topic_memberships"], leiden["publication_memberships"]
        self.rows, self.within, self.between = community_rows(g, leiden)
        self.row_of = {x["community"]: x for x in self.rows}
        self.cname = {x["community"]: ", ".join(x["top_topics"][:2]) for x in self.rows}
        self.adj = defaultdict(dict)
        for a, b, n in g["cooccurrence"]:
            self.adj[a][b] = n; self.adj[b][a] = n
        self.topic_pubs = Counter(t for ts in g["publication_topics"].values() for t in set(ts))
        self.base_rows = {x["community"]: x for x in community_rows(g, components)[0]}
        self.base_of = {t: m["community"] for t, m in components["topic_memberships"].items()}
        self.base_topics = Counter(self.base_of.values())
        placed = components["summary"]["publications_placed"] or 1
        self.base_placed = placed

    def label(self, t):
        return self.labels.get(t) or t

    def stab(self, t):
        return self.tmem[t]["stability"]

    def community_name(self, c):
        return self.cname.get(c, c)


def _edge_class(ctx, a, b, n, strong_cut):
    sa, sb = ctx.stab(a), ctx.stab(b)
    if (sa is not None and sa < UNSTABLE) or (sb is not None and sb < UNSTABLE):
        return REL_UNSTABLE
    if n == 1:
        return REL_SINGLE
    if n >= strong_cut:
        return REL_STRONG
    return REL_PLAIN


def profile(ctx: Context, stratum: str, row: dict) -> dict:
    c = row["community"]; members = set(row["topic_ids"])
    primary = [p for p, m in ctx.mem.items() if m["primary"] == c]
    incoming = [p for p, m in ctx.mem.items() if m["primary"] != c and any(x["community"] == c for x in m["secondary"])]
    within_pairs = sorted(((a, b, n) for a in members for b, n in ctx.adj[a].items() if b in members and a < b),
                          key=lambda e: (-e[2], ctx.label(e[0]), ctx.label(e[1])))
    counts = sorted(n for _, _, n in within_pairs)
    strong_cut = max(3, counts[int(0.75 * (len(counts) - 1))]) if counts else 3
    unstable = sorted((t for t in members if ctx.stab(t) is not None and ctx.stab(t) < UNSTABLE), key=lambda t: (ctx.stab(t), ctx.label(t)))
    # boundary topics: more co-occurrence evidence outside the community than inside
    boundary = []
    for t in members:
        inside = sum(n for u, n in ctx.adj[t].items() if u in members)
        outside = Counter()
        for u, n in ctx.adj[t].items():
            if u not in members:
                outside[ctx.tmem[u]["community"]] += n
        tot_out = sum(outside.values())
        if tot_out > inside and tot_out >= 3:
            top_c, top_n = outside.most_common(1)[0]
            boundary.append({"topic": ctx.label(t), "inside": inside, "outside": tot_out, "main_outside": ctx.community_name(top_c), "main_outside_evidence": top_n})
    boundary.sort(key=lambda x: (-(x["outside"] / max(1, x["inside"] + x["outside"])), x["topic"]))
    neighbours = sorted(((v, b if a == c else a) for (a, b), v in ctx.between.items() if c in (a, b)), key=lambda x: (-x[0], x[1]))
    my_field = row["fields"][0][0]
    thin_cross_field = [{"community": ctx.community_name(o), "evidence": v, "dominant_field": ctx.row_of[o]["fields"][0][0]}
                        for v, o in neighbours if v <= 2 and o in ctx.row_of and ctx.row_of[o]["fields"][0][0] != my_field][:5]
    single = [e for e in within_pairs if e[2] == 1]
    is_unstable = lambda t: ctx.stab(t) is not None and ctx.stab(t) < UNSTABLE
    touching_unstable = [e for e in within_pairs if is_unstable(e[0]) or is_unstable(e[1])]
    # baseline (connected components at its threshold): where do these topics go?
    comp = Counter(ctx.base_of[t] for t in members if t in ctx.base_of)
    main_comp, main_n = comp.most_common(1)[0]
    singleton_topics = sum(1 for t in members if ctx.base_topics[ctx.base_of.get(t)] == 1)
    main_row = ctx.base_rows.get(main_comp, {})
    merged = {ctx.tmem[t]["community"] for t, bc in ctx.base_of.items() if bc == main_comp}
    min_count = ctx.base["parameters"]["min_cooccurrence"]
    weakest_ties = sorted(((a, b, n) for a in members for b, n in ctx.adj[a].items()
                           if b not in members and n == min_count and ctx.base_of.get(b) == ctx.base_of.get(a) == main_comp),
                          key=lambda e: (ctx.label(e[0]), ctx.label(e[1])))
    out_sec = Counter(x["community"] for p in primary for x in ctx.mem[p]["secondary"])
    in_sec = Counter(ctx.mem[p]["primary"] for p in incoming)
    pstab = [ctx.mem[p]["primary_stability"] for p in primary if ctx.mem[p].get("primary_stability") is not None]
    return {
        "stratum": stratum, "community": c, "name": ctx.community_name(c),
        "representative_topics": [{"topic": ctx.label(t), "publications": ctx.topic_pubs[t], "stability": _round(ctx.stab(t)), "within_evidence": ctx.within[t]}
                                  for t in sorted(members, key=lambda t: (-ctx.within[t], ctx.label(t)))[:8]],
        "representative_publications": [{"title": ctx.meta[p]["title"], "field": ctx.meta[p]["field"], "series": ctx.meta[p]["series"],
                                         "primary_share": ctx.mem[p]["primary_share"],
                                         "secondary": [ctx.community_name(x["community"]) for x in ctx.mem[p]["secondary"]]}
                                        for p in sorted(primary, key=lambda p: (-ctx.mem[p]["primary_share"], -len(ctx.g["publication_topics"][p]), p))[:5]],
        "fields": row["fields"], "dominant_field_share": row["dominant_field_share"],
        "series": [[s, n] for s, n in Counter(ctx.meta[p]["series"] for p in primary).most_common(5)], "series_count": row["series"],
        "memberships": {"primary": len(primary), "spanning": row["spanning"],
                        "primary_with_secondary": sum(1 for p in primary if ctx.mem[p]["secondary"]),
                        "secondary_targets": [[ctx.community_name(o), n] for o, n in out_sec.most_common(3)],
                        "incoming_secondary": len(incoming),
                        "incoming_from": [[ctx.community_name(o), n] for o, n in in_sec.most_common(3)]},
        "stability": {"community_mean": None if row["stability"] is None else round(row["stability"], 2), "topics": len(members), "unstable_topics": len(unstable),
                      "unstable_examples": [ctx.label(t) for t in unstable[:8]],
                      "publication_primary_stability_mean": round(statistics.mean(pstab), 2) if pstab else None},
        "strongest_relationships": [[ctx.label(a), ctx.label(b), n] for a, b, n in within_pairs[:8]],
        "weak_relationships": {
            "within_pairs": len(within_pairs), "single_publication_pairs": len(single),
            "single_publication_examples": [[ctx.label(a), ctx.label(b)] for a, b, _ in single[:5]],
            "pairs_touching_unstable_topics": len(touching_unstable),
            "boundary_topics": boundary[:5], "thin_cross_field_links": thin_cross_field,
            "strong_cut": strong_cut},
        "baseline": {"component": main_comp, "topics_in_main_component": main_n, "topics": len(members),
                     "singleton_topics": singleton_topics,
                     "component_primary_publications": main_row.get("publications"),
                     "component_share_of_placed": round(main_row.get("publications", 0) / ctx.base_placed, 3) if main_row else None,
                     "component_topics": ctx.base_topics[main_comp], "leiden_communities_merged": len(merged),
                     "weakest_ties": len(weakest_ties), "weakest_tie_examples": [[ctx.label(a), ctx.label(b)] for a, b, _ in weakest_ties[:5]],
                     "threshold": min_count},
        "_strong_cut": strong_cut, "_neighbours": neighbours[:MAP_NEIGHBOURS], "_primary": primary, "_incoming": incoming,
    }


def shared_graph(ctx: Context, prof: dict) -> dict:
    """One sampled community as an ``sc-shared-research-graph/1.0`` graph (nodes kind community/topic/publication)."""
    c = prof["community"]; members = set(ctx.row_of[c]["topic_ids"])
    keep = sorted(members, key=lambda t: (-ctx.within[t], ctx.label(t)))[:MAP_TOPICS]
    kset = set(keep); nodes, edges = [], []
    m = prof["memberships"]; s = prof["stability"]
    nodes.append({"id": f"community:{c}", "kind": "community", "label": prof["name"],
                  "summary": (f"Leiden community ({prof['stratum']}). {m['primary']} primary publications, {m['spanning']} spanning, "
                              f"{m['incoming_secondary']} secondary members from other communities. Stability {s['community_mean']}; "
                              f"{s['unstable_topics']} of {s['topics']} topics below {UNSTABLE}. Inferred grouping, not an established research area.")})
    for t in keep:
        st = ctx.stab(t)
        nodes.append({"id": f"topic:{t}", "kind": "topic", "label": ctx.label(t),
                      "summary": f"{ctx.topic_pubs[t]} publications; stability {'—' if st is None else round(st, 2)}{' (unstable)' if st is not None and st < UNSTABLE else ''}; "
                                 f"co-occurrence inside community {ctx.within[t]}."})
    for t in keep[:5]:
        edges.append({"source": f"topic:{t}", "target": f"community:{c}", "relation": REL_REPRESENTATIVE, "explicit": False})
    for i, a in enumerate(keep):
        for b in keep[i + 1:]:
            n = ctx.adj[a].get(b)
            if n:
                edges.append({"source": f"topic:{a}", "target": f"topic:{b}", "relation": _edge_class(ctx, a, b, n, prof["_strong_cut"]),
                              "explicit": False, "evidenceCount": n})
    for v, o in prof["_neighbours"]:
        nodes.append({"id": f"community:{o}", "kind": "community", "label": ctx.community_name(o),
                      "summary": f"Neighbouring Leiden community; co-occurrence evidence with this community {v}."})
        edges.append({"source": f"community:{c}", "target": f"community:{o}", "relation": REL_NEIGHBOUR, "explicit": False, "evidenceCount": v})
    shown = {n["id"] for n in nodes}
    pubs = [(p, REL_PRIMARY) for p in sorted(prof["_primary"], key=lambda p: (-ctx.mem[p]["primary_share"], p))[:MAP_PRIMARY_PUBS]]
    pubs += [(p, REL_SECONDARY) for p in sorted(prof["_incoming"], key=lambda p: (-next(x["share"] for x in ctx.mem[p]["secondary"] if x["community"] == c), p))[:MAP_INCOMING_PUBS]]
    for p, rel in pubs:
        mm = ctx.mem[p]; meta = ctx.meta[p]
        nodes.append({"id": f"publication:{p}", "kind": "publication", "label": meta["title"],
                      "summary": f"{meta['field']} · {meta['series']}. Primary: {ctx.community_name(mm['primary'])} ({mm['primary_share']}). "
                                 f"Secondary: {'; '.join(ctx.community_name(x['community']) + ' (' + str(x['share']) + ')' for x in mm['secondary']) or 'none'}."})
        edges.append({"source": f"publication:{p}", "target": f"community:{c}", "relation": rel, "explicit": False})
        other = f"community:{mm['primary']}"
        if rel == REL_SECONDARY and other in shown:
            edges.append({"source": f"publication:{p}", "target": other, "relation": REL_PRIMARY, "explicit": False})
    return _envelope(f"library:topic-community-review:{c}", f"{prof['name']} ({prof['stratum']})", nodes, edges, ctx)


def overview_graph(ctx: Context, profiles: list[dict]) -> dict:
    sampled = [p["community"] for p in profiles]
    ids = list(dict.fromkeys(sampled + [o for p in profiles for _, o in p["_neighbours"]]))
    nodes = [{"id": f"community:{c}", "kind": "community", "label": ctx.community_name(c),
              "summary": (f"{'Sampled for review' if c in sampled else 'Neighbour of a sampled community'}. "
                          f"{ctx.row_of[c]['publications'] if c in ctx.row_of else 0} primary publications; stability {_round(ctx.row_of.get(c, {}).get('stability'))}.")}
             for c in ids]
    idset = set(ids); edges = []
    for (a, b), v in sorted(ctx.between.items()):
        if a in idset and b in idset and v >= 2:
            edges.append({"source": f"community:{a}", "target": f"community:{b}", "explicit": False, "evidenceCount": v,
                          "relation": REL_NEIGHBOUR if v > 5 else "weak co-occurrence link (2–5)"})
    return _envelope("library:topic-community-review:overview", "Sampled communities and their neighbours", nodes, edges, ctx)


def _envelope(graph_id, title, nodes, edges, ctx):
    return {"schema": GRAPH_SCHEMA, "graphId": graph_id, "sourceProduct": "library", "projectId": None,
            "project": {"id": graph_id, "title": title}, "lens": "knowledge", "ownership": "owner-review-local",
            "visibility": "private-default", "graphFingerprint": ctx.r["input_fingerprint_sha256"],
            "nodes": nodes, "edges": edges,
            "boundaries": {"automaticTruthDetermination": False, "automaticEvidenceRanking": False,
                           "automaticCausalityInference": False, "silentExternalKnowledgeInsertion": False,
                           "inferredRelationshipsOnly": True, "promotedToKnowledgeGraph": False}}


def _round(x):
    return None if x is None else round(x, 2)


def _pct(x):
    return "—" if x is None else f"{x:.1%}"


def _section(p, idx):
    m, s, w, b = p["memberships"], p["stability"], p["weak_relationships"], p["baseline"]
    li = lambda items: "".join(f"<li>{x}</li>" for x in items) or "<li>none</li>"
    return f"""<details class="cm"{' open' if idx == 0 else ''} data-graph="{idx}"><summary><span class="tag">{esc(p['stratum'])}</span> {esc(p['name'])}
<span class="muted">· {m['primary']} publications · stability {p['stability']['community_mean']} · baseline: {b['leiden_communities_merged']} communities merged</span></summary>
<div class="grid">
<div><h4>Representative topics</h4><ul>{li(f"{esc(t['topic'])} <span class='muted'>{t['publications']} pubs, stability {t['stability']}</span>" for t in p['representative_topics'])}</ul>
<h4>Representative publications</h4><ul>{li(f"{esc(x['title'])} <span class='muted'>{esc(x['field'])} · {esc(x['series'])} · primary share {x['primary_share']}{' · also ' + esc('; '.join(x['secondary'])) if x['secondary'] else ''}</span>" for x in p['representative_publications'])}</ul></div>
<div><h4>Fields and series</h4><p>{esc('; '.join(f'{f} {n}' for f, n in p['fields']))} <span class="muted">(dominant {p['dominant_field_share']:.0%})</span><br>{p['series_count']} series: {esc('; '.join(f'{x} {n}' for x, n in p['series']))}</p>
<h4>Memberships</h4><p>{m['primary']} primary; {m['spanning']} spanning; {m['primary_with_secondary']} with a secondary community{(' (mostly ' + esc('; '.join(f'{x} {n}' for x, n in m['secondary_targets'])) + ')') if m['secondary_targets'] else ''}.<br>
{m['incoming_secondary']} publications from other communities have this one as secondary{(' (from ' + esc('; '.join(f'{x} {n}' for x, n in m['incoming_from'])) + ')') if m['incoming_from'] else ''}.</p>
<h4>Membership stability</h4><p>Community {s['community_mean']}; publications {s['publication_primary_stability_mean']}; <strong>{s['unstable_topics']} of {s['topics']}</strong> topics below {UNSTABLE}{(': ' + esc(', '.join(s['unstable_examples']))) if s['unstable_examples'] else ''}.</p></div>
<div><h4>Strongest relationships</h4><ol>{li(f"{esc(a)} – {esc(c)} <span class='muted'>{n}</span>" for a, c, n in p['strongest_relationships'])}</ol>
<h4>Potentially misleading or weak</h4><ul>
<li>{w['single_publication_pairs']} of {w['within_pairs']} topic pairs rest on a <strong>single publication</strong>{(', e.g. ' + esc('; '.join(f'{a} – {c}' for a, c in w['single_publication_examples'][:3]))) if w['single_publication_examples'] else ''}.</li>
<li>{w['pairs_touching_unstable_topics']} pairs involve an unstable topic.</li>
<li>Boundary topics (more evidence outside than inside): {esc('; '.join(f"{x['topic']} → {x['main_outside']} ({x['outside']} vs {x['inside']})" for x in w['boundary_topics'][:4])) or 'none'}.</li>
<li>Thin cross-field links (≤2 co-occurrences): {esc('; '.join(f"{x['community']} ({x['dominant_field']}, {x['evidence']})" for x in w['thin_cross_field_links'][:3])) or 'none'}.</li></ul></div>
<div class="base"><h4>Connected components (current method, threshold {b['threshold']})</h4><p>{b['topics_in_main_component']} of {b['topics']} topics fall in one component holding
<strong>{b['component_topics']} topics and {_pct(b['component_share_of_placed'])} of placed publications</strong>, merged with {b['leiden_communities_merged'] - 1} other Leiden communities. {b['singleton_topics']} topics are isolated.</p>
<p>{b['weakest_ties']} ties at the minimum threshold join this community to the rest of that component{(', e.g. ' + esc('; '.join(f'{a} – {c}' for a, c in b['weakest_tie_examples'][:3]))) if b['weakest_tie_examples'] else ''}. These minimum-strength ties are what merge distinct groups under the current method.</p></div>
</div>
<div class="map" data-map="{idx}"><p class="muted">Interactive map loads when this section is open.</p></div></details>"""


def build(g, leiden, components):
    ctx = Context(g, leiden, components)
    profiles = [profile(ctx, stratum, row) for stratum, row in review_sample(ctx.rows)]
    graphs = [shared_graph(ctx, p) for p in profiles] + [overview_graph(ctx, profiles)]
    summaries = [method_summary(components), method_summary(leiden)]
    public = [{k: v for k, v in p.items() if not k.startswith("_")} for p in profiles]
    return {"summaries": summaries, "profiles": public, "graphs": graphs, "limitations": leiden["limitations"], "guardrails": leiden["guardrails"]}


def page(result, runtime_js, runtime_css):
    rows = [("Communities", "communities"), ("Communities with ≥10 publications", "communities_with_10_or_more_publications"),
            ("Largest community (share of placed publications)", "largest_primary_share"), ("Effective number of communities", "effective_communities"),
            ("Publications spanning communities", "publications_spanning_communities"), ("Publications with a secondary community", "publications_with_secondary"),
            ("Publications without topics", "publications_without_topics"), ("Topic stability (median)", "topic_stability_median"),
            ("Topics below 0.5 stability", "topics_below_0_5")]
    base, lei = result["summaries"]
    fmt = lambda k, v: _pct(v) if k == "largest_primary_share" else ("not measured" if v is None else v)
    table = "".join(f"<tr><td>{esc(label)}</td><td>{fmt(k, base[k])}</td><td>{fmt(k, lei[k])}</td></tr>" for label, k in rows)
    sections = "".join(_section(p, i) for i, p in enumerate(result["profiles"]))
    data = json.dumps(result["graphs"]).replace("</", "<\\/")
    n = len(result["profiles"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Community method comparison</title><link rel="stylesheet" href="{esc(runtime_css)}"><style>
:root{{--bg:#fff;--fg:#1d1d1f;--muted:#5f6368;--line:#e3e3e6;--panel:#f6f6f8;--warn:#fff6e0;--warnfg:#5a4300}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16171a;--fg:#ececf0;--muted:#a3a7ae;--line:#2c2e33;--panel:#1d1f23;--warn:#2d2614;--warnfg:#f2dca0}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0 auto;padding:16px;max-width:1200px}}
.muted{{color:var(--muted)}} .box{{background:var(--warn);color:var(--warnfg);padding:10px 14px;border-radius:8px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left}}
details.cm{{border:1px solid var(--line);border-radius:8px;margin:12px 0;padding:8px 12px}} summary{{cursor:pointer;font-weight:600}}
.tag{{font-size:11px;text-transform:uppercase;letter-spacing:.05em;background:var(--panel);padding:2px 6px;border-radius:4px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:4px 20px}} h4{{margin:12px 0 4px}} ul,ol{{margin:0;padding-left:18px}}
.base{{background:var(--panel);border-radius:8px;padding:4px 12px;grid-column:1/-1}} .map{{margin-top:10px}} .wrap{{overflow-x:auto}}
</style></head><body>
<h1>Community methods compared: connected components and Leiden</h1>
<div class="box"><strong>Owner review, local only.</strong> Production still uses connected components. Communities are inferred from co-occurrence of editorial tags: exploratory groupings, not documented evidence or established research areas, and never promoted to the knowledge graph. Every relationship shown is inferred. {esc(' '.join(result['limitations']))}</div>
<h2>Whole corpus</h2><div class="wrap"><table><tr><th></th><th>Connected components (current)</th><th>Leiden (proposed)</th></tr>{table}</table></div>
<h2>Sampled communities ({n})</h2>
<p class="muted">The expert-review sample: largest, most cross-field and least stable Leiden communities with at least 10 publications. Each shows what connected components does with the same topics. The interactive maps use the existing shared research graph runtime (Workspace, <code>sc-shared-research-graph/1.0</code>), loaded unchanged. Use its relation filter to show or hide strong, single-publication and unstable-topic relationships, and its inspector for each node's details. Map node kinds: community, topic, publication.</p>
{sections}
<details class="cm" data-graph="{n}"><summary>Overview: sampled communities and their neighbours</summary><div class="map" data-map="{n}"></div></details>
<script type="application/json" id="graphs">{data}</script>
<script src="{esc(runtime_js)}"></script>
<script>
(function(){{var graphs=JSON.parse(document.getElementById('graphs').textContent),done={{}};
function mount(d){{var i=d.getAttribute('data-graph');if(done[i]||!d.open)return;var el=d.querySelector('[data-map]');
if(!window.SCSharedResearchGraphRuntime){{el.textContent='Shared research graph runtime not loaded.';return}}
done[i]=1;SCSharedResearchGraphRuntime.create().render(el,graphs[+i]);}}
document.querySelectorAll('details[data-graph]').forEach(function(d){{d.addEventListener('toggle',function(){{mount(d)}});mount(d)}});}})();
</script></body></html>"""


def main(graph_path, leiden_path, components_path, runtime_js, shell_css, out_dir):
    g, leiden, components = (json.load(open(p)) for p in (graph_path, leiden_path, components_path))
    result = build(g, leiden, components)
    os.makedirs(os.path.join(out_dir, "assets"), exist_ok=True)
    js_name, css_name = os.path.basename(runtime_js), "shared-research-graph-runtime-styles.css"
    shutil.copyfile(runtime_js, os.path.join(out_dir, "assets", js_name))
    with open(os.path.join(out_dir, "assets", css_name), "w") as fh:
        fh.write(f"/* Extracted unchanged from {os.path.basename(shell_css)} (sha256 {sha256_file(shell_css)}): .sgr-* and .shared-research-graph rules only. */\n")
        fh.write(extract_runtime_css(open(shell_css).read()))
    with open(os.path.join(out_dir, "community-method-comparison.html"), "w") as fh:
        fh.write(page(result, f"assets/{js_name}", f"assets/{css_name}"))
    with open(os.path.join(out_dir, "community-method-comparison-graphs.json"), "w") as fh:
        json.dump(result["graphs"], fh, indent=1)
    manifest = {"inputs": {os.path.basename(p): sha256_file(p) for p in (graph_path, leiden_path, components_path)},
                "renderer": {"runtime_js": js_name, "runtime_js_sha256": sha256_file(runtime_js),
                             "styles_from": os.path.basename(shell_css), "styles_from_sha256": sha256_file(shell_css),
                             "contract": GRAPH_SCHEMA, "modified": False},
                "leiden_fingerprint": leiden["input_fingerprint_sha256"], "components_fingerprint": components["input_fingerprint_sha256"],
                "summaries": result["summaries"], "profiles": result["profiles"]}
    with open(os.path.join(out_dir, "community-method-comparison-manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=1)
    print("written", out_dir, "-", len(result["profiles"]), "communities,", len(result["graphs"]), "graphs")


if __name__ == "__main__":
    main(*sys.argv[1:7])
