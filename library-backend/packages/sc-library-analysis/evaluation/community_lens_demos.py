"""Local demonstrations: one community result in three product lenses (SC-DISCOVERY-01 D-J; SC-019; X1 gaps G1-G6).

Every lens reads the same data file, produced once by ``sc_library_analysis.community_graph`` from one
``topic_communities`` result, and renders it with the one shared runtime (Workspace
``sc-shared-research-graph-runtime-v3840.js`` and its standalone stylesheet, copied unchanged and recorded by
SHA-256). The lenses differ only in presentation: entry point, theme, colouring and surrounding context.

- Research Library: the Knowledge Landscape stays the entry point. A community list hands off to the shared runtime
  ("Explore network"), light theme.
- Research Hub: a communities lens in the research console, dark theme, overview first.
- Workspace: a demonstration project whose sources are public corpus records. It shows their primary and secondary
  communities with the system colour scheme.

The output is corpus-derived review material and stays LOCAL ONLY (owner instruction 2026-12-03). Do not commit it.
Optional: pass the Workspace backend directory to normalize every graph with Workspace's own ``normalize_graph`` and
to render the Workspace demo graph in a regression page (v3.82.1 runtime next to v3.84.0).

Usage: python community_lens_demos.py TOPIC_GRAPH.json MODULE_RESULT.json RUNTIME_V3840.js RUNTIME_V3840.css OUT_DIR
           [WORKSPACE_BACKEND_DIR RUNTIME_V3821.js SHELL_CSS]
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sc_library_analysis import community_graph as cg  # noqa: E402
from community_review_maps import community_rows, review_sample  # noqa: E402

DATA_FILE = "data/community-graphs.json"
PROJECT_SOURCES = 6
REVIEW_STATUS = "Expert review of the nine sampled communities is pending. It has not been completed."


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(g: dict, r: dict, *, normalize=None) -> dict:
    """All graphs for the three lenses, from one result. ``normalize`` is Workspace's normalize_graph, if available."""
    evidence = {tuple(sorted((a, b))): int(n) for a, b, n in g["cooccurrence"]}
    common = dict(publication_topics=g["publication_topics"], topic_labels=g["topics"], publication_meta=g["publication_meta"])
    rows, _, _ = community_rows(g, r)
    sample = review_sample(rows)
    sampled = [x["community"] for _, x in sample]
    mem = r["publication_memberships"]
    # demonstration project: the strongest primary publication of each of the first sampled communities, plus spanning ones
    sources: list[str] = []
    for cid in sampled[:3]:
        ps = sorted((p for p, m in mem.items() if m["primary"] == cid), key=lambda p: (-mem[p]["primary_share"], p))
        sources += ps[:1]
    spanning = sorted((p for p, m in mem.items() if m["primary"] in sampled[:3] and m["secondary"]),
                      key=lambda p: (-len(mem[p]["secondary"]), p))
    sources += [p for p in spanning if p not in sources][:PROJECT_SOURCES - len(sources)]
    graphs = {
        "overview": cg.community_overview_graph(r, evidence, communities=None, max_communities=40, product="research-hub",
                                                title="Topic communities (largest 40)", **common),
        "workspaceProject": cg.community_overview_graph(r, evidence, publications=sources, product="workspace",
                                                        title="Demonstration project: communities of its sources", **common),
        "communities": {cid: cg.community_graph(r, evidence, community=cid, product="library", **common) for cid in sampled},
    }
    if normalize:
        graphs["overview"] = normalize(graphs["overview"], product="research-hub")
        graphs["workspaceProject"] = normalize(graphs["workspaceProject"], product="workspace")
        graphs["communities"] = {k: normalize(v, product="library") for k, v in graphs["communities"].items()}
    return {
        "schema": "sc-discovery-01-dj-community-lens-demos/1",
        "analysis": {"contract": r["schema"], "method": r["method"]["used"], "parameters": r["parameters"], "seed": r["seed"],
                     "inputFingerprintSha256": r["input_fingerprint_sha256"], "summary": r["summary"]},
        "reviewStatus": REVIEW_STATUS,
        "sample": [{"stratum": s, "community": x["community"], "label": graphs["communities"][x["community"]]["project"]["title"],
                    "publications": x["publications"], "topics": x["topics"], "stability": x["stability"],
                    "unstableTopics": len(x["unstable_topics"]), "examples": x["examples"]} for s, x in sample],
        "project": {"title": "Demonstration project (public corpus records only)",
                    "sources": [{"recordId": p, "title": g["publication_meta"][p]["title"], "primary": mem[p]["primary"],
                                 "primaryShare": mem[p]["primary_share"], "secondary": mem[p]["secondary"],
                                 "stability": mem[p]["primary_stability"]} for p in sources]},
        "limitations": r["limitations"],
        "guardrails": r["guardrails"],
        "normalizedWithWorkspaceContract": bool(normalize),
        "graphs": graphs,
    }


COMMON_JS = r"""
async function loadDemo(){const r=await fetch('data/community-graphs.json');if(!r.ok)throw new Error('data '+r.status);return r.json()}
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
function stab(v){return v==null?'not measured':(Math.round(v*100)/100).toString()}
function mount(target,graph,opts){const rt=SCSharedResearchGraphRuntime.create();rt.render(target,graph,opts);return rt}
function notice(parent,demo){const n=el('div','demo-notice');n.append(el('strong',null,'Exploratory, inferred groupings. '),
  document.createTextNode(demo.reviewStatus+' Every relationship shown is inferred from topic co-occurrence, not documented evidence.'));parent.appendChild(n);
  const d=el('details','demo-limits');d.appendChild(el('summary',null,'Limitations'));const ul=el('ul');demo.limitations.forEach(x=>ul.appendChild(el('li',null,x)));d.appendChild(ul);parent.appendChild(d)}
"""

BASE_CSS = """
:root{color-scheme:light dark;--page:#f4f5f6;--ink:#1d2329;--muted:#5d6670;--card:#fff;--line:#dde1e5;--accent:#c4161d}
@media (prefers-color-scheme:dark){:root{--page:#0e1012;--ink:#e3e6e9;--muted:#9aa3ab;--card:#16191c;--line:#2a2f34}}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 Montserrat,Arial,sans-serif}
header.demo{padding:14px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}
header.demo h1{font-size:18px;margin:0}header.demo nav a{margin-right:10px;color:var(--accent)}
main{padding:16px;max-width:1500px;margin:0 auto}
.demo-notice{border-left:3px solid var(--accent);background:var(--card);padding:8px 12px;margin:0 0 8px;font-size:13px}
.demo-limits{font-size:12px;color:var(--muted);margin-bottom:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin:12px 0}
.card{background:var(--card);border:1px solid var(--line);padding:12px;display:grid;gap:6px}
.card h3{margin:0;font-size:14px}.card small{color:var(--muted)}.card button{justify-self:start}
.chip{display:inline-block;font:700 10px "Courier New",monospace;text-transform:uppercase;border:1px solid var(--line);padding:2px 6px;margin-right:4px}
.meter{height:6px;background:var(--line)}.meter i{display:block;height:100%;background:var(--accent)}
button.demo{font:600 12px Montserrat,Arial,sans-serif;padding:6px 10px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
button.demo.active{border-color:var(--accent)}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0}
select{font:13px Montserrat,Arial,sans-serif;padding:5px;max-width:100%}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:13px}td,th{border-bottom:1px solid var(--line);padding:6px;text-align:left;vertical-align:top}
.layout{display:grid;grid-template-columns:minmax(0,320px) minmax(0,1fr);gap:14px}@media(max-width:950px){.layout{grid-template-columns:1fr}}
"""


def _page(title: str, lens: str, body: str, script: str, theme_note: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="assets/sc-shared-research-graph-runtime-v3840.css">
<style>{BASE_CSS}</style></head>
<body><header class="demo"><h1>{title}</h1><span class="chip">local demonstration · {lens}</span>
<nav><a href="index.html">All lenses</a><a href="library.html">Research Library</a><a href="research-hub.html">Research Hub</a><a href="workspace.html">Workspace</a></nav>
<small>{theme_note}</small></header>
<main>{body}</main>
<script src="assets/sc-shared-research-graph-runtime-v3840.js"></script>
<script>{COMMON_JS}
{script}</script></body></html>
"""


LIBRARY_JS = r"""
loadDemo().then(demo=>{
  const top=document.getElementById('top');notice(top,demo);
  const cards=document.getElementById('cards'),graphEl=document.getElementById('graph'),heading=document.getElementById('graph-title');
  function show(cid){const g=demo.graphs.communities[cid];heading.textContent='Network: '+g.project.title;
    mount(graphEl,g,{theme:'light',colorBy:'community',subtitle:'Research Library · Knowledge Landscape region → shared runtime'});
    document.querySelectorAll('.card button').forEach(b=>b.classList.toggle('active',b.dataset.cid===cid));graphEl.scrollIntoView({behavior:'smooth'})}
  demo.sample.forEach(s=>{const c=el('div','card');c.appendChild(el('span','chip',s.stratum));c.appendChild(el('h3',null,s.label));
    c.appendChild(el('small',null,`${s.publications} publications · ${s.topics} topics · stability ${stab(s.stability)} · ${s.unstableTopics} uncertain topics`));
    const m=el('div','meter');const i=el('i');i.style.width=Math.round((s.stability||0)*100)+'%';m.appendChild(i);c.appendChild(m);
    const ex=el('small',null,'e.g. '+s.examples.slice(0,2).join(' · '));c.appendChild(ex);
    const b=el('button','demo','Explore network');b.dataset.cid=s.community;b.onclick=()=>show(s.community);c.appendChild(b);cards.appendChild(c)});
  show(demo.sample[0].community);
}).catch(e=>{document.body.appendChild(el('pre',null,String(e)))});
"""

HUB_JS = r"""
loadDemo().then(demo=>{
  notice(document.getElementById('top'),demo);
  const sel=document.getElementById('pick'),graphEl=document.getElementById('graph');
  sel.appendChild(new Option('All communities (overview)','overview'));
  demo.sample.forEach(s=>sel.appendChild(new Option(`${s.label} — ${s.stratum}`,s.community)));
  function show(v){const g=v==='overview'?demo.graphs.overview:demo.graphs.communities[v];
    mount(graphEl,g,{theme:'dark',colorBy:'community',subtitle:'Research Hub · communities lens (same data as Research Library and Workspace)'})}
  sel.onchange=()=>show(sel.value);show('overview');
}).catch(e=>{document.body.appendChild(el('pre',null,String(e)))});
"""

WORKSPACE_JS = r"""
loadDemo().then(demo=>{
  notice(document.getElementById('top'),demo);
  const tbody=document.getElementById('sources'),graphEl=document.getElementById('graph');
  const label=id=>{const c=(demo.graphs.workspaceProject.communities||[]).find(x=>x.id===id);return c?c.label:id};
  demo.project.sources.forEach(s=>{const tr=el('tr');tr.appendChild(el('td',null,s.title));
    tr.appendChild(el('td',null,`${label(s.primary)} (${s.primaryShare})`));
    tr.appendChild(el('td',null,s.secondary.map(x=>`${label(x.community)} (${x.share})`).join('; ')||'none'));
    tr.appendChild(el('td',null,stab(s.stability)));tbody.appendChild(tr)});
  const btns=document.getElementById('views');
  const views=[['Project sources and their communities',()=>demo.graphs.workspaceProject]].concat(
    demo.sample.filter(s=>demo.project.sources.some(p=>p.primary===s.community)).map(s=>[s.label,()=>demo.graphs.communities[s.community]]));
  views.forEach(([name,get],i)=>{const b=el('button','demo'+(i?'':' active'),name);b.onclick=()=>{btns.querySelectorAll('button').forEach(x=>x.classList.toggle('active',x===b));
    mount(graphEl,get(),{colorBy:'community',subtitle:'Workspace · topics lens on public corpus communities (project context stays in Workspace)'})};btns.appendChild(b)});
  mount(graphEl,demo.graphs.workspaceProject,{colorBy:'community',subtitle:'Workspace · topics lens on public corpus communities (project context stays in Workspace)'});
}).catch(e=>{document.body.appendChild(el('pre',null,String(e)))});
"""


def pages() -> dict[str, str]:
    return {
        "library.html": _page("Research Library: topic communities", "Research Library",
                              '<div id="top"></div><p>The Knowledge Landscape remains the entry point. Each region hands off '
                              'network exploration to the shared runtime.</p><div class="cards" id="cards"></div>'
                              '<h2 id="graph-title"></h2><div id="graph"></div>', LIBRARY_JS, "light theme"),
        "research-hub.html": _page("Research Hub: communities lens", "Research Hub",
                                   '<div id="top"></div><div class="toolbar"><label for="pick">Communities lens</label>'
                                   '<select id="pick"></select></div><div id="graph"></div>', HUB_JS, "dark theme"),
        "workspace.html": _page("Workspace: topics lens", "Workspace",
                                '<div id="top"></div><div class="layout"><section><h2>Project sources</h2><table><thead><tr><th>Source</th>'
                                '<th>Primary community</th><th>Secondary</th><th>Stability</th></tr></thead><tbody id="sources"></tbody></table>'
                                '</section><section><div class="toolbar" id="views"></div><div id="graph"></div></section></div>',
                                WORKSPACE_JS, "follows the system colour scheme"),
    }


INDEX = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Community lens demos</title><style>{css}</style></head><body><header class="demo"><h1>Topic communities in three product lenses</h1>
<span class="chip">local only · not deployed</span></header><main>
<p>One analytical result, one data file and one shared runtime (v3.84.0, the authoritative network renderer under SC-019), with three product presentations.</p>
<ul><li><a href="library.html">Research Library</a>: community regions hand off to the shared runtime (light).</li>
<li><a href="research-hub.html">Research Hub</a>: communities lens in the console (dark).</li>
<li><a href="workspace.html">Workspace</a>: a demonstration project's public sources and their communities (system theme).</li>
{regression}</ul>
<p><strong>{review}</strong> The production topic-map method is unchanged. The data is {norm}.</p>
<p>Input fingerprint <code>{fp}</code>; runtime SHA-256 <code>{js}</code>; stylesheet SHA-256 <code>{css_sha}</code>.</p>
</main></body></html>"""

REGRESSION = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Runtime regression check</title><link rel="stylesheet" href="assets/shell-runtime-styles-v3821.css">
<link rel="stylesheet" href="assets/sc-shared-research-graph-runtime-v3840.css"><style>body{{margin:0;background:#080808;color:#ddd;font:14px Arial}} h2{{padding:8px 16px;margin:0}}</style></head>
<body><h2>Workspace public demo graph: v3.82.1 (released) above, v3.84.0 below (dark theme)</h2>
<div id="old"></div><div id="new"></div>
<script src="assets/sc-shared-research-graph-runtime-v3821.js"></script>
<script>window.SRG3821=window.SCSharedResearchGraphRuntime;</script>
<script src="assets/sc-shared-research-graph-runtime-v3840.js"></script>
<script>const demo={demo};
window.SRG3821.create().render(document.getElementById('old'),demo);
SCSharedResearchGraphRuntime.create().render(document.getElementById('new'),demo,{{theme:'dark'}});</script></body></html>"""


def main(graph_path, result_path, runtime_js, runtime_css, out_dir, ws_backend=None, runtime_3821=None, shell_css=None):
    g = json.loads(Path(graph_path).read_text())
    r = json.loads(Path(result_path).read_text())
    out = Path(out_dir)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(exist_ok=True)
    normalize = None
    regression = ""
    if ws_backend:
        sys.path.insert(0, str(Path(ws_backend)))
        from app.shared_research_graph_runtime import demo_graph, normalize_graph  # type: ignore
        normalize = normalize_graph
    demo = build(g, r, normalize=normalize)
    (out / DATA_FILE).write_text(json.dumps(demo, sort_keys=True))
    shutil.copyfile(runtime_js, out / "assets" / Path(runtime_js).name)
    shutil.copyfile(runtime_css, out / "assets" / Path(runtime_css).name)
    for name, html in pages().items():
        (out / name).write_text(html)
    if ws_backend and runtime_3821 and shell_css:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from community_method_comparison import extract_runtime_css
        shutil.copyfile(runtime_3821, out / "assets" / Path(runtime_3821).name)
        (out / "assets" / "shell-runtime-styles-v3821.css").write_text(extract_runtime_css(Path(shell_css).read_text()))
        (out / "regression-v3821-v3840.html").write_text(REGRESSION.format(demo=json.dumps(demo_graph())))
        regression = '<li><a href="regression-v3821-v3840.html">Regression check</a>: Workspace demo graph in v3.82.1 and v3.84.0.</li>'
    (out / "index.html").write_text(INDEX.format(
        css=BASE_CSS, regression=regression, review=REVIEW_STATUS, fp=r["input_fingerprint_sha256"],
        norm="normalized with Workspace's own normalize_graph" if normalize else "not normalized (Workspace contract unavailable)",
        js=_sha(Path(runtime_js)), css_sha=_sha(Path(runtime_css))))
    manifest = {"schema": "sc-discovery-01-dj-community-lens-demos-manifest/1", "local_only": True,
                "inputs": {"topic_graph_sha256": _sha(Path(graph_path)), "module_result_sha256": _sha(Path(result_path))},
                "runtime": {"js": Path(runtime_js).name, "js_sha256": _sha(Path(runtime_js)),
                            "css": Path(runtime_css).name, "css_sha256": _sha(Path(runtime_css)), "modified": False},
                "normalized_with_workspace_contract": bool(normalize),
                "files": {p.relative_to(out).as_posix(): _sha(p) for p in sorted(out.rglob("*")) if p.is_file() and p.name != "manifest.json"}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return demo


if __name__ == "__main__":
    main(*sys.argv[1:9])
