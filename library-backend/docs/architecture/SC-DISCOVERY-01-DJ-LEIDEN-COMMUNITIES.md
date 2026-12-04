# SC-DISCOVERY-01 D-J: Leiden topic communities (isolated implementation)

Status: **branch development, draft.** The production topic-map default is **unchanged**: the corpus maps still use
connected components, and nothing in the Library backend calls the new module. The owner approved this candidate for
isolated implementation on 2026-12-03 (comparative evaluation: `SC-DISCOVERY-01-DJ-TOPIC-COMMUNITY-COMPARISON.md`).

## Authoritative implementation (SC-018)

| | |
|---|---|
| Algorithm | `sc_library_analysis.topic_communities.detect_topic_communities`, method `leiden` (Leiden modularity on raw co-occurrence counts; defaults: threshold 1, resolution 3, seed 0, 10 stability runs) |
| Compatibility baseline and fallback | same function, method `connected-components`; reproduces the corpus maps' union-find regions exactly (tested) |
| Platform Core records | `sc_library_analysis.core_conformance.topic_community_network`, which produces Core `NetworkEdgeProjection`, `NetworkStructureSnapshot`, `NetworkAnalysisRun`, `CommunityDetectionRun` and `CommunityAssignment` objects under the existing contract at Core `59b8444` (no Core change) |
| Library of record | Library repository, `library-backend/packages/sc-library-analysis`. Consumers (Library, Workspace, Lab, others when authorized) install the package and exchange results through the Core objects above. They do not copy the algorithm |
| Dependency | NetworkX **3.7**, optional extra `communities`, Python 3.12+. The package itself remains standard-library only; NetworkX is imported lazily inside one function. On 3.10 and 3.11, Leiden raises `CommunityMethodUnavailable`, and the baseline still works. The Library backend image (Python 3.13) and the Workspace image (Python 3.12) can install the extra. Neither installs it on this branch |

No graph framework was added. The module wraps NetworkX's implementation and the package's existing helpers.

## Behaviour

- **Explicit run.**
  - Every output records the method requested and the method used, with the fallback reason if one occurred.
  - It also records the algorithm name, the installed and pinned NetworkX versions, all parameters, the seed and
    stability seeds, and a SHA-256 fingerprint of the input.
  - A silent fallback is impossible. Falling back needs `fallback_to_components=True` and is reported in the output.
- **Reproducible.**
  - Nodes and edges enter the graph in sorted order and the seed is explicit.
  - Identical output was verified in fresh interpreters under three different `PYTHONHASHSEED` values.
- **Evidence.**
  - Per topic pair, evidence is the largest count among the publication and source-span co-occurrence bases. A pair is
    not double-counted.
  - Every topic is a node. Topics without a qualifying edge are singletons, counted in the summary and in the Core
    adapter (`topics_outside_snapshot`).
- **Membership stability.**
  - The run is repeated with consecutive seeds.
  - Topic stability is the mean Jaccard overlap between the topic's primary community and its community in each
    repeat. Communities report the mean over their topics; publications report the stability of their topics in
    their primary community.
  - In Core, stability is the `CommunityAssignment.membership_score`, with its semantics stated. Connected components
    claim no score.
- **Secondary membership.**
  - Each publication has a primary community, the one holding most of its topics.
  - Every other community holding at least `min_secondary_share` of its topics (default 0.25) is listed as a
    secondary membership. All community shares are kept.
- **Safeguards always present.** The output always lists:
  - publications without topics;
  - the count of publications spanning communities;
  - the `limitations` list: editorial tags, inferred rather than documented evidence, exploratory groupings;
  - `guardrails`, including `promoted_to_knowledge_graph: false` and `automatic_promotion_allowed: false`.

  Core edges are always `candidate`, and runs set `runtime_may_promote_relationships: false`.

## Evidence (local, 2026-12-03)

| Check | Result |
|---|---|
| Package tests | 16 passed and 1 skipped without NetworkX (Leiden unavailable: clear error, explicit fallback reported); 18 passed with the extra, including cross-process reproducibility |
| Core conformance | 14 passed. The Leiden and baseline adapters are validated against the schema `$defs` and Core models, with negative controls: an unknown algorithm kind is rejected, and so is a score without semantics |
| Baseline equivalence | the full-corpus connected components at threshold 2 equal the builder's union-find regions (ARI 1.0, identical topic sets) |
| Full corpus with Leiden (2,176 publications, 5,977 topics) | 130 communities; largest holds 4.4% of placed publications; 51 effective communities; series NMI 0.72 / ARI 0.45; field NMI 0.50 / ARI 0.16. This matches the D-J evaluation of the same configuration (4.6%, 49, 0.71 / 0.45, 0.50 / 0.16) within seed variation |
| Visibility | 44 publications have no topics; 979 (46% of placed) span communities; 184 have a secondary community at ≥25%; topic stability mean 0.78, median 0.85, with 620 topics below 0.5 |
| Performance | 6.3 s for the full corpus with 10 stability runs. The Core adapter takes 0.2 s |
| Core output on the full corpus | 26,284 edge projections, 1 snapshot, 1 analysis run, 1 community run and 5,974 assignments: all valid against Core's schema and models (0 errors). 3 topics without edges are counted outside the snapshot |

The owner-review page is generated by `evaluation/community_review_maps.py` from the module's own output, for either
method. It shows:
- limitations and guardrails;
- the run record;
- coverage, untagged publications, spanning and secondary memberships;
- the stability distribution (or, for the baseline, a statement that stability is not measured);
- the community map;
- an **expert review sample**: the 3 largest, 3 most cross-field and 3 least stable communities with at least 10
  publications. Each has a topic-level map, with unstable topics outlined, and a blank review record (coherent, mixed
  or spurious; reviewer; date).

Tests cover both methods, determinism and the safeguards. On the full corpus, the Leiden page samples 9 communities.
The baseline page can sample only 2, because only two of its communities reach 10 publications. Corpus-derived review
pages are kept **local only** (owner instruction, 2026-12-03); they are not stored in any repository and
regenerate deterministically with this script.

## Read-only evaluation plan: production topics and reviewed concepts (before any default change)

**Purpose.** The local corpus has WordPress tags only. Production records also carry topics and accepted concepts
(`library_research_candidates`, `review_state='accepted'`), which add `reviewed-concept-association` and
`source-span-cooccurrence` edges. Before any default change, D-J must be repeated on the production inputs.

**Constraints.**
- Read-only throughout: no writes, no production database copies, no credentials in tooling, no new routes, no
  configuration change.
- Run **after** the R1 isolation window (not before Dec 8 12:00 MST), and outside R1 monitoring checkpoints.
- Execution needs the owner's go-ahead. This branch only prepares it.

**Steps.**
1. **Input.**
   - Read the existing route `GET /v1/publication-knowledge-maps/corpus` (record-scoped via `record_ids`, with
     `include_semantic_similarity=false` and `include_citations=false`).
   - Use chunks of at most 150 record ids per request, to keep URLs short. At most 1 request every 5 seconds, with no
     retries on 5xx (stop and report instead).
   - Record ids come from the public catalogue. The builder is additive over disjoint record sets (verified in D-J),
     so the chunks sum exactly to the corpus graph.
   - Verify the route is reachable and read-only with one request first. If it needs credentials, stop and ask the
     owner; no credentials are to be handled by tooling.
2. **Graph.**
   - Build the topic co-occurrence evidence from both bases with `topic_communities.pair_evidence`.
   - Record topic provenance (tag, topic or accepted concept) for each topic.
   - Fingerprint the input.
3. **Methods.**
   - The connected-components baseline at threshold 2, which is production today.
   - Leiden at resolutions 2, 3 and 4, threshold 1, with 10 seeds.
   - Leiden on tags only versus tags plus reviewed concepts, to isolate the effect of concepts.
4. **Measures.**
   - Everything in the D-J report: coverage, imbalance, coherence, stability across seeds and subsamples,
     interdisciplinarity, and field and series agreement (descriptive), plus runtime.
   - Plus the share of publications placed only through reviewed concepts, and the stability of communities anchored
     by reviewed concepts versus tags.
5. **Review.**
   - An owner-review page in the same format.
   - Expert review of a stratified sample of communities: the largest, the cross-field ones, and the least stable.
   - Each is recorded as coherent, mixed or spurious, with the reviewer named. These judgements are owner review
     records, not evidence about the publications.
6. **Decision inputs.** The default may change only if both hold:
   - stability and coherence on production inputs are at least those measured locally (seed ARI ≥ 0.75, ≥ 70% of
     evidence inside communities, largest community ≤ 10%);
   - the expert sample finds no systematic spurious grouping.

   Any change is then a separate, authorized release that keeps the baseline as a fallback.
7. **Outputs.**
   - Review pages stay local only. Run records and aggregates go to the private Documentation repository
     (`validation/`), with SHA256SUMS.
   - A registry update (R5.3c).
   - No production change.

## Not done here (needs separate authorization)

- **Production default:** switching the corpus maps or the knowledge-map routes to Leiden.
- **Extra installation:** installing the `communities` extra in the Library or Workspace images.
- **Workspace and Lab:** consuming the module or its Core records.
- **Live Core:** registering anything in a running Core, or any Core change.
