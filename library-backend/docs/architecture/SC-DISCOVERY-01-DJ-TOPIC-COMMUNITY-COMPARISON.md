# SC-DISCOVERY-01 D-J: comparative evaluation of topic community methods

Status: **methodological evaluation only. The production topic-map method is unchanged.** Replacing it needs the
owner's approval, which this report asks for in the last section.

Date: 2026-12-03. Corpus: the local 2,176-publication corpus, using WordPress tags as topics, on a disposable
database. No production data was used.

## 1. Reuse check (SC-009, SC-018)

Before implementing anything, the capability registry and these repositories were searched: Platform Core `59b8444`,
Lab `95f6a41`, Workbench `29c7ba3`, Workspace `43d7193`, Library (this branch), Research and Research Librarian AI.

| Need | Existing capability | Use |
|---|---|---|
| Topic graph | Library `build_publication_corpus_knowledge_map` | **reused unchanged**: the graph is extracted from its output |
| Baseline method | `sc_library_analysis.corpus_topic_maps._multi_publication_analysis` (union-find) | **reused**: reproduced exactly on the full corpus |
| Agreement and imbalance measures | `sc_library_analysis.topic_map_evaluation` (B7) | **reused** |
| Community run record | Core `sc.core.network-structure-community-motif-intelligence.v1`: `CommunityDetectionRun` (`algorithm_kind` already includes `louvain` and `leiden`, with `parameters` and `random_seed`), `CommunityAssignment` (`membership_score` with stated semantics) | **fits unchanged**: a Leiden run and an assignment carrying a stability score validate against Core's models; an unknown kind is rejected (negative control) |
| Community records in Lab | Lab `graph_network_science_research_workspace_v01460` | records and compares results supplied to it, and hands execution off. It does **not** compute communities |
| Workspace graph runtime | `shared_research_graph_runtime` | normalisation and rendering only; no community detection |
| Workbench | `v540` | mathematical function graphs; not network analysis |
| Louvain and Leiden algorithms | none in any repository | **genuinely missing**, so established implementations were used: NetworkX 3.7 (BSD-3-Clause) |

No graph framework was written. The experiment code is a harness around NetworkX's reference implementations and
the existing package functions.

## 2. Design

- **Graph.** Topic co-occurrence as the existing builder makes it: per publication, the first 14 unique topics, with
  pairwise evidence summed over publications.
  - The builder analyses at most 1,000 publications per run. The full-corpus graph is therefore the edge-wise sum
    over disjoint chunks.
  - This is valid because evidence is additive. It was verified directly: builder(A ∪ B) equals builder(A) +
    builder(B) on 1,000 publications (13,005 pairs). A per-publication rebuild is also exact.
  - Full graph: **5,977 topics, 26,284 co-occurrence pairs.**
- **Methods.**
  - Connected components (the existing method) at thresholds 1, 2 (production) and 3.
  - Louvain and Leiden modularity optimisation, with three edge weightings:
    - raw counts;
    - cosine (c / √(nᵢnⱼ));
    - association strength (c·N / (nᵢnⱼ), van Eck and Waltman 2009).
  - Each at threshold 1 or 2 and resolution 0.5, 1, 2 or 4, plus a finer grid from 1 to 6 for raw counts.
  - 51 configurations, 10 seeds each.
- **Publications.** A publication belongs to the community holding most of its topics, the same rule as B7.
  Publications whose topics span communities are counted.
- **Coverage.** Every topic is a node, so isolated topics are singletons for every method.
- **Coherence.** Always measured on raw counts, so weightings are comparable:
  - share of all co-occurrence evidence that falls inside communities;
  - conductance and edge density of communities with 3 or more topics;
  - publication topic concentration: the share of a publication's topics in its own community;
  - modularity on counts at resolution 1.
- **Interdisciplinarity.**
  - Communities of 10 or more publications whose dominant field holds under 60%. The **moderate** ones hold at most
    5% of the corpus, so a giant component never counts as a finding.
  - The participation coefficient of topics.
  - A qualitative read of the communities themselves (section 5).
- **Stability.**
  - Pairwise ARI and NMI across 10 seeds.
  - Five random 80% publication subsamples, each rebuilt from scratch and compared with the full-corpus partition on
    shared items.
- **Agreement.** NMI, ARI and purity against field and series. These are **descriptive only**: the objective is
  discovery, and agreement is not optimised.

## 3. Results (full corpus)

| Method | Weights | Min. co-occ. | Resolution | Largest community | Effective communities | Singletons (pubs) | Evidence inside | Topic concentration | Modularity (counts) | Moderate cross-field (pubs) | Field NMI / ARI | Series NMI / ARI | Seed ARI | Subsample ARI |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **components (production)** | count | **2** | — | **87.2%** | 2.8 | 7.7% | 0.39 | 0.59 | 0.08 | 0 (0) | 0.23 / 0.04 | 0.24 / 0.00 | — | 0.71* |
| components | count | 1 | — | 96.3% | 1.4 | 3.1% | 1.00 | 1.00 | 0.07 | 0 (0) | 0.09 / 0.01 | 0.09 / 0.00 | — | 0.92* |
| components | count | 3 | — | 62.4% | 10.5 | 12.6% | 0.23 | 0.45 | 0.11 | 1 (93) | 0.44 / 0.15 | 0.52 / 0.04 | — | 0.88* |
| Louvain | count | 1 | 1 | 16.5% | 19.6 | 3.1% | 0.85 | 0.91 | 0.77 | 0 (0) | 0.51 / 0.25 | 0.65 / 0.28 | 0.65 | 0.62 |
| Louvain | count | 1 | 2 | 6.2% | 35.0 | 3.1% | 0.80 | 0.88 | 0.76 | 8 (535) | 0.51 / 0.20 | 0.70 / 0.43 | 0.76 | 0.71 |
| Leiden | count | 1 | 1 | 14.2% | 20.2 | 3.1% | 0.84 | 0.91 | 0.77 | 3 (136) | 0.50 / 0.21 | 0.67 / 0.35 | 0.69 | 0.63 |
| Leiden | count | 1 | 2 | 6.1% | 38.0 | 3.1% | 0.79 | 0.88 | 0.76 | 8 (482) | 0.52 / 0.22 | 0.70 / 0.42 | 0.81 | 0.72 |
| **Leiden** | **count** | **1** | **3** | **4.6%** | **48.9** | **3.1%** | **0.77** | **0.87** | **0.75** | **12 (487)** | **0.50 / 0.16** | **0.71 / 0.45** | **0.83** | **0.75** |
| Leiden | count | 1 | 4 | 4.1% | 57.5 | 3.3% | 0.76 | 0.86 | 0.74 | 14 (423) | 0.50 / 0.15 | 0.72 / 0.45 | 0.83 | 0.79 |
| Leiden | count | 2 | 2 | 6.8% | 45.0 | 7.8% | 0.28 | 0.50 | 0.26 | 4 (302) | 0.50 / 0.17 | 0.71 / 0.41 | 0.92 | 0.74 |
| Leiden | cosine | 1 | 1 | 7.7% | 35.7 | 3.1% | 0.77 | 0.86 | 0.74 | 12 (571) | 0.45 / 0.16 | 0.65 / 0.32 | 0.66 | 0.55 |
| Leiden | association | 1 | 1 | 4.7% | 75.6 | 3.8% | 0.65 | 0.78 | 0.63 | 29 (857) | 0.40 / 0.09 | 0.62 / 0.25 | 0.64 | 0.43 |
| Louvain | association | 1 | 1 | 5.1% | 70.6 | 3.5% | 0.66 | 0.79 | 0.64 | 30 (871) | 0.40 / 0.08 | 0.62 / 0.24 | 0.68 | 0.44 |

\* For connected components, high subsample agreement mostly reflects one giant component in every sample, not a
stable structure.

All 51 configurations are in the artifacts.

**Other checks:**
- **Determinism.** A fixed seed gave identical partitions for every candidate.
- **Connectedness.** No Louvain or Leiden community in the candidates was internally disconnected.
- **Independent implementation.** For the candidates, leidenalg 0.12 (run locally only, because it is GPL) reached
  modularity within 0.7% of NetworkX. Its partitions agree with NetworkX's at ARI 0.66–0.73, which is comparable to
  seed-to-seed variation.
- **Scaling** (Leiden, counts, resolution 2):

| Publications | Topics | Edges | Detection |
|---|---|---|---|
| 544 | 2,018 | 7,239 | 0.09 s |
| 1,088 | 3,560 | 14,000 | 0.23 s |
| 2,176 | 5,977 | 26,284 | 0.52 s |

  Roughly linear. Connected components takes 0.02 s.

## 4. Findings

1. **The dominant component worsens at full scale.** It holds 87% of publications on the full corpus, against 73–79%
   in the 1,000-publication samples. At threshold 1 it reaches 96%. The method is a connectivity test, not community
   detection: one shared tag merges two otherwise distinct areas.
2. **Threshold 2 discards most of the evidence.** It removes about 60% of co-occurrence evidence for every method. It
   leaves 7.8% of publications in singletons and halves topic concentration (0.50 against 0.87). Threshold 1 is better
   on coverage and coherence for both modularity methods.
3. **Modularity methods resolve the corpus.**
   - On raw counts at resolution 2–4, the largest community holds 4–6% of publications, with 38–58 effective
     communities.
   - 76–79% of the evidence falls inside communities, and count modularity is 0.74–0.76 (baseline 0.08).
   - Stability is the best of the methods: seed ARI 0.81–0.83, subsample ARI 0.72–0.79.
4. **Leiden is preferred over Louvain.** Results are close, but Leiden is somewhat more stable across seeds (0.81–0.83
   against 0.76–0.81 at resolution 2–4). It also guarantees connected communities by construction; Louvain does not,
   even though no disconnection occurred here.
5. **Normalised weights trade coherence and stability for breadth.** Association strength finds up to 30 moderate
   cross-field communities (870 publications), but:
   - evidence inside communities drops to 0.65;
   - subsample ARI drops to 0.43;
   - inspection shows some of its cross-field groups are mixtures rather than relationships, for example resilience
     thinking with differential equations and numerical methods, or international criminal law with labour markets.

   Cosine weighting falls between the two.
6. **Agreement is moderate and is not the target.** At resolution 3, series NMI is 0.71 and ARI 0.45; field NMI is
   0.50 and ARI 0.16. Communities follow series more than fields, and 12 moderate communities cross fields.
7. **Coverage limits:**
   - 44 publications (2.0%) have no tags and cannot be placed by any tag method.
   - 975 publications (45%) have topics in more than one community. A single-membership map hides this.
   - Tags are editorial. Production records also carry reviewed concepts, which this local corpus lacks.

## 5. Representative topic maps

The artifacts include three self-contained maps (HTML with SVG), each with a community table:
- `baseline-components-t2`: one community of 1,860 publications;
- `leiden-count-t1-r3`;
- `leiden-association-t1-r1`.

Communities found by Leiden on raw counts at resolution 3 include:
- **AI governance and machine learning**: 103 publications across two fields (49 and 40) and 19 series;
- **feedback loops, complex systems, system dynamics**: 85 publications, two fields;
- **resilience thinking, adaptive capacity**: 74 publications, two fields;
- **governance, institutional psychology, collective action**: 50 publications, three fields;
- **infrastructure resilience and cyber risk**: 48 publications;
- **Islamic philosophy, Ibn Sina, healing traditions**: 25 publications, three fields;
- **computational biology, embeddings, reproducible research**: 17 publications.

These read as research relationships that cut across editorial structure. Judging whether they are meaningful
discoveries needs expert review. The maps are provided for that review, and nothing is labelled automatically.

## 6. Recommendation (requires owner approval; nothing changed)

**Leiden modularity on raw co-occurrence counts, keeping all evidence (threshold 1), resolution 3** (stable plateau
2–4), with a fixed recorded seed.

The run is recorded as a Core `CommunityDetectionRun` (`algorithm_kind` `leiden`, with parameters and seed), and
co-assignment stability is recorded as the `CommunityAssignment` `membership_score`. Both are existing contract
fields.

Alternatives:
- **Association strength at resolution 1**, if broader cross-field grouping matters more than stability and
  coherence. Its mixtures argue against it as a default.
- **Keep connected components**, labelled honestly as connectivity rather than communities.

**Genuinely missing functionality** if the recommendation is approved:
1. A NetworkX dependency for the Library backend. It is free, BSD-licensed and widely used, but it would be the first
   non-standard-library dependency of `sc-library-analysis`. Options are an optional extra or the backend only; this
   is an owner decision.
2. A general Core community adapter in `core_conformance`. The current `topic_region_network` is specific to connected
   components.
3. Membership-stability scores (co-assignment across seeds) and display of secondary memberships for the 45% of
   publications that span communities.
4. Expert review of the representative communities.
5. Re-evaluation on production topics and reviewed concepts before any default change.

## 7. Reproducing

The scripts are in `library-backend/packages/sc-library-analysis/evaluation/`. They are not part of the package and
not installed.

1. **Extract the graph.** Run `dj_extract_graph.py` from `library-backend`, with `DATABASE_URL` pointing at a
   **disposable** database loaded from the public manifest and `SC_DJ_DATA_DIR` set to the private data directory.
2. **Run the grid.** `dj_community_comparison.py <graph.json> <out.json>`, with the experiment requirements installed.
3. **Run the candidate checks.** `dj_candidate_checks.py` (it needs igraph and leidenalg for the cross-check).
4. **Build the maps.** `dj_topic_maps.py`.

`requirements-evaluation.txt` pins the experiment dependencies. `test_dj_evaluation.py` checks the harness on a
synthetic graph:
- a weak tie merges two groups under connected components;
- Louvain and Leiden separate them;
- coverage and spanning publications are counted correctly.

Results and maps derived from the corpus are kept in the private Documentation repository, not in this public one.
