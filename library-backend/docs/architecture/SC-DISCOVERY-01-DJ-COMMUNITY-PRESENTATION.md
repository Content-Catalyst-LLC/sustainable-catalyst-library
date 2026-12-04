# SC-DISCOVERY-01 D-J: presenting topic communities in Research Library, Research Hub and Workspace

Status: **draft development; nothing is deployed and the production topic-map method is unchanged.** The evaluation was
prepared on 2026-12-03 together with a local comparison of connected components and Leiden
(`evaluation/community_method_comparison.py`). On 2026-12-04 the owner approved all three follow-up steps:
- the shared community data adapter (`sc_library_analysis.community_graph`, package 2.3.0);
- decision **SC-019**: the Workspace shared research graph runtime is the authoritative network renderer (gap G7);
- closing gaps G1–G6 in that runtime and its contract on an isolated Workspace draft branch.

Corpus-derived review material is kept **local only**. Expert review of the nine sampled communities is **pending**.

**Goal (owner):** "a coherent, interactive research discovery experience, not another independent graph visualization
application". Before any visualization code was written, the SC-CONSOLIDATE-01 registry (X1 graph and map
visualisation, R5.3c, SC-COMM-01) and the existing renderers were consulted.

## 1. Existing visualization infrastructure (checked on each repository's `main`)

| Infrastructure | Where | What it does | Role for communities |
|---|---|---|---|
| **Shared research graph runtime**, contract `sc-shared-research-graph/1.0` | Workspace `backend/app/shared_research_graph_runtime.py` (contract), `standalone/assets/sc-shared-research-graph-runtime-v3821.js` (20 KB, no dependencies) | Interactive network for one graph contract with product lenses. Compatible roles: Library, Workspace, Lab, Workbench and others. It has: force, cluster, timeline and provenance layouts; search; layer (kind) and relationship filters; a research inspector with direct trace; hover neighbourhoods; connected-subgraph focus; cluster collapse; minimap; full screen. Its boundaries state no automatic truth, ranking or causality | **The interactive surface.** Used unchanged for the local comparison: 10 of 10 graphs pass Workspace's own `normalize_graph` unchanged |
| **Lab Graph Studio** | Lab (registry X1 authoritative) | Scientific object inspector, provenance neighbourhoods, review workflow. Its figure renderer (Plotly, Vega-Lite, MapLibre) is copied, version-locked, into Workspace (`RENDERER_LOCK.json`) and Research Hub (`sc-figure-renderer`) | Charts that sit beside the network (stability distribution, field mix); review workflow in Lab |
| **Lab network-science workspace** 0.146.0 | Lab `graph_network_science_research_workspace_v01460.py` | Records and compares *supplied* community results (methods include Leiden and connected components); hands off to Core | Lab consumer of SC-COMM-01's Core records (already in the registry) |
| **Knowledge Landscape** v5.27 (live) | Library plugin `sc-library-knowledge-landscape-v5270.js` (62 KB) | The Research Library's region view. It reads embedded region, topic and publication JSON from the corpus maps | Public entry point for communities in Research Library |
| Other Library graph scripts | `sc-library-knowledge-graph.js`, `sc-library-native-graph-runtime-v5350.js` (backend-operation controls), `sc-library-publication-graph-v4337.js` (project-link form), the biomedical evidence graph | Product-specific graph views | Not candidates; they overlap with the shared runtime (§4) |
| Research Hub console graph | Research `research-web/assets/research-console.js` (its own SVG drawing). `research-api/app/graph_analysis.py` provides bounded traversal: ≤150 nodes, ≤300 edges, components, neighbourhood, shortest path, **no community detection** | A third independent network renderer | Should move to the shared runtime (§3) |

## 2. What the local comparison shows

**Whole corpus (tags as topics; 2,176 publications):**

| Measure | Connected components (current) | Leiden (proposed) |
|---|---|---|
| Communities with ≥10 publications | 2 | 45 |
| Largest community share of placed publications | 87.2% | 4.4% |
| Effective number of communities | 2.8 | 50.9 |
| Publications with a secondary community | 28 | 184 |
| Topic stability | not measured | median 0.85; 620 topics below 0.5 |

**Sampled communities.** These are the 9 communities in the expert-review sample.
- **Baseline.** Under connected components, 8 of the 9 fall in the same component: 1,104 topics, 87% of placed
  publications, holding 46 Leiden communities. Between 2 and 48 ties at the minimum threshold join each one to the rest
  of that component.
- **Leiden's weak point.** At threshold 1, **most topic pairs inside a community rest on a single publication**. The
  share ranges from 82% to 98% across the sample, for example 801 of 921 pairs in the largest community.
- **What this means for presentation and evaluation:**
  - single-publication relationships must be visibly weaker, or hidden by default;
  - the production-input evaluation (plan in `SC-DISCOVERY-01-DJ-LEIDEN-COMMUNITIES.md`) should report this share
    alongside the threshold sensitivity it already includes;
  - the approved configuration is not changed here.

**What each sampled community shows:**
- representative topics and publications;
- fields and series;
- primary and secondary memberships, including publications from other communities that list it as secondary;
- membership stability;
- the strongest relationships;
- weak or potentially misleading relationships: single-publication pairs, pairs involving unstable topics, boundary
  topics with more evidence outside than inside, and thin cross-field links;
- what the baseline does with the same topics.

## 3. Recommendation: one experience, existing renderers

**Data flow.** One authoritative computation feeds one interactive renderer, with products as lenses:

```
SC-COMM-01 (sc-library-analysis) ──► Core CommunityDetectionRun / CommunityAssignment (exchange records, existing contract)
        │
        └─► one adapter: communities → sc-shared-research-graph/1.0
                    │
                    ├─ Research Library: Knowledge Landscape region → "Explore network" opens the shared runtime for that community
                    ├─ Research Hub:     the console's own SVG graph is replaced by the shared runtime; communities become one lens
                    └─ Workspace:        the runtime already lives here; a "topics" lens shows the public communities of a
                                         project's sources (computed from the public corpus; project context stays in Workspace)
Charts (stability distribution, field mix): Graph Studio figure renderer (Vega-Lite), already copied into Workspace and Research Hub.
Review workflow (expert judgements, sign-off): Lab Graph Studio review / Lab network-science workspace, via Core records.
```

**The adapter (implemented, package 2.3.0).** `sc_library_analysis.community_graph` provides `community_graph` (one
community: topics, strongest co-occurrence, neighbouring communities, primary and incoming secondary publications) and
`community_overview_graph` (communities linked by shared evidence, optionally selected by a project's publications).
- It reads the `topic_communities` result and its pair evidence and never recomputes communities, so every product
  shows the same scientific result.
- It emits data only. Colours, themes, entry points and project context belong to the product lens.
- Every relationship is `explicit: false`, carries `weight` and `evidenceStrength`, and symmetric relationships are
  `directed: false`. Members below the stability threshold are `uncertain`. The result's limitations, guardrails and
  input fingerprint travel with every graph.
- The comparison's `shared_graph()` was the prototype. It stays as it is only to reproduce the 2026-12-03 comparison
  page; new work uses the package adapter.

**Research Library.**
- Knowledge Landscape stays the public entry point. Its regions would be SC-COMM-01 communities once a default change
  is approved.
- Its data payload needs the visibility fields the module already produces: stability, secondary memberships,
  untagged publications and limitations.
- Network exploration hands off to the shared runtime, so the Landscape does not grow its own network view.

**Research Hub.**
- Reuse the shared runtime for its approved public graphs, with communities as a lens.
- `graph_analysis.py` stays the bounded traversal service.

**Workspace.** No new surface is needed: add community data as a lens on the existing runtime.

## 4. Gaps to close once, in the shared runtime and contract (not per product)

Status 2026-12-04: G7 resolved by SC-019. G1–G6 are implemented on the Workspace draft branch
`feature/sc-discovery-01-dj-graph-runtime-communities`: contract revision 1.1 (optional fields) and runtime v3.84.0
with a standalone stylesheet. They are not activated in any asset manifest, and v3.82.1 remains the loaded runtime.

| # | Gap | Why it matters | Where to fix |
|---|---|---|---|
| G1 | `normalize_graph` derives a node's `group` from its `kind`, so a community cannot be the cluster or colour key | Cluster layout, filter chips and colours cannot show communities | Contract minor version: optional `community` (or passthrough `group`), plus runtime colouring by it |
| G2 | Edge weight (`evidenceCount`) is not drawn | Strong and single-publication relationships look the same. The comparison works around this by putting strength in the relation name | Runtime: stroke width or opacity from a declared weight field |
| G3 | `explicit: false` (inferred) edges are not styled differently from documented ones | Safeguard: inferred and documented evidence must be visibly distinct | Runtime: dashed or muted inferred edges, plus a legend |
| G4 | Numeric node attributes (stability) appear only as summary text | Unstable topics cannot be seen at a glance | Runtime: optional per-node `uncertainty` styling |
| G5 | The runtime's styles live inside the Workspace shell stylesheet. They are dark-only with a fixed palette | Library and Hub pages need a standalone, themeable stylesheet | Ship `sc-shared-research-graph-runtime.css` with light and dark tokens |
| G6 | No bound for large graphs. The full corpus is 5,977 topics and 26,284 pairs | Must render per-community subgraphs plus a community-level overview, as the comparison does | Adapter: bounded subgraphs (≤40 nodes each in the comparison) |
| G7 | Registry X1 names Lab Graph Studio as authoritative, but the cross-product network runtime ships from Workspace, and Lab does not ship it | Authority is ambiguous; this is the precondition for "no second renderer" | **Owner decision:** record the shared runtime as X1's network renderer, or move it under Graph Studio |
| G8 | Other renderers overlap with the shared runtime: Library knowledge-graph, Research Hub console | Duplicated network drawing | Registry: mark them overlapping; converge when touched |

## 5. Local demonstrations (2026-12-04)

`evaluation/community_lens_demos.py` renders one result in three lenses from one data file with the one runtime:
- Research Library: community cards hand off to the network (light theme);
- Research Hub: a communities lens, overview first (dark theme);
- Workspace: a demonstration project's public sources with their primary and secondary communities (system theme);
- plus a regression page with Workspace's demo graph in v3.82.1 and v3.84.0.

In a browser check, the 1.0 demo graph renders identically in both versions (nodes, edges, arrows, filters, classes).
The lenses showed no console errors and no horizontal scrolling at 390 px. The output is corpus-derived and local only.

## 6. Not done (needs authorization)

None of the following was done:
- activating runtime v3.84.0 in a Workspace asset manifest, or integrating it into Research Library or Research Hub
  pages;
- deploying anything, or changing the production topic-map default;
- relocating the runtime, or registering its contract in Platform Core;
- completing the expert review, which is pending.

The comparison page loads the shared runtime script and its extracted styles from local copies, recorded by SHA-256.
The script is unchanged; only the `.sgr-*` and `.shared-research-graph` rules were extracted from the Workspace shell
stylesheet. Every relationship in the comparison is marked inferred (`explicit: false`). The guardrails
(`promotedToKnowledgeGraph: false`, no automatic truth, ranking or causality) are carried in every graph.
