# sc-library-analysis

The Sustainable Catalyst Library's specialist corpus and bibliometric analysis, run in-process by the Library and by
Workspace, and conformant to Platform Core's existing contracts (SC-DISCOVERY-01; `ARCHITECTURE_DECISIONS.md`
SC-013, SC-015, SC-016, SC-017 in the Documentation repository).

**This is not a platform framework.** Platform Core governs scientific results: it holds the contracts, the evidence
and provenance model and reviewed records, and it does not execute. The Library is a computational provider under
Core's `sc.core.computational-provider-contract.v1`. This package is that provider's implementation and defines no
scientific contract of its own.

## Ownership

| | |
|---|---|
| Authoritative source | this directory, `library-backend/packages/sc-library-analysis` in the Library repository |
| Library backend | installs it from `requirements.txt` (`./packages/sc-library-analysis`); `app.<module>` names are aliases of the package modules |
| Workspace backend | installs the same version pinned to a Library commit and calls it in-process (Core execution host `workspace`) |
| Platform Core | contracts only, read at the pinned commit in CI; no runtime dependency, no registration |
| Copies | none. Workspace must not vendor or edit these modules |

Persistence, permissions, project context and presentation stay in the calling application. The package never reads
a database, settings, the clock, the network, the file system or the environment (enforced by `tests/test_package.py`),
so private Workspace project context passed to it cannot leave the Workspace process. Standard library only;
Python 3.10 to 3.13.

**One optional dependency.** `pip install 'sc-library-analysis[communities]'` adds NetworkX 3.7 (pinned; Python 3.12+), used only by `topic_communities` for Leiden and imported lazily. Without it, everything else works, the connected-components baseline works, and Leiden raises `CommunityMethodUnavailable` (or falls back explicitly when asked).

## Modules

| Module | Origin | Main entry points |
|---|---|---|
| `evidence_matrix_claim_support_workspace` | Library 6.22 | `claim_evidence_matrix`, `support_profiles`, `contradiction_analysis`, `provenance_coverage`, `gap_analysis` |
| `research_gap_novelty` | Library 5.31 | `build_research_gap_novelty` (candidates only) |
| `methodology_intelligence` | Library 5.30 | `profile_methodology`, `compare_methodology_profiles`, `build_methodology_intelligence` |
| `corpus_topic_maps` | Library corpus and knowledge maps | `_multi_publication_analysis` (topic Jaccard, union-find regions), `_knowledge_terrain_analysis`, `_linked_visual_query_analysis` |
| `shared_references` | SC-DISCOVERY-01 B3 | `shared_reference_measures`, `reference_identity` |
| `topic_map_evaluation` | SC-DISCOVERY-01 B7 | `nmi`, `ari`, `purity`, `imbalance`, `pair_analysis`, `evaluate_partition`, `compare_partitions`, `publication_partition` |
| `topic_communities` | SC-DISCOVERY-01 D-J | `detect_topic_communities` (Leiden with stability and secondary memberships; connected-components baseline), `pair_evidence` |
| `community_graph` | SC-DISCOVERY-01 D-J, SC-CONSOLIDATE-01 X1 | `community_graph`, `community_overview_graph`: bounded `sc-shared-research-graph/1.0` graphs (revision 1.1 community, weight, stability and inferred-edge fields) for the shared runtime used by Research Library, Research Hub and Workspace. Data only, no styling |
| `core_conformance` | SC-DISCOVERY-01 M1 | `provider_profile`, `provider_run`, `shared_reference_network`, `topic_region_network`, `map_relation`, `evidence_context_export`, `gap_promotion_payload` |

Research synthesis (Library 6.20) is **not** in the package. It stays inside the Library for its existing routes;
cross-product synthesis uses Core's research-answer (v4.19) and cross-study synthesis contracts (SC-014, SC-015).

## Platform Core conformance (`core_conformance`)

Pinned to Core commit `59b8444365525a58fd4f6a7e29a20d712769e1a2` (v4.21.0).

| Library result | Core objects |
|---|---|
| every run | provider profile, execution environment, assumption set, request and result envelopes (computational provider contract); for runs inside Workspace also the analytical result provenance envelope |
| coupling, co-citation, publication topic overlap | network policy, candidate edge projections, structure snapshot, analysis run (network structure contract) |
| topic regions | community detection run (`connected-components`) and community assignments |
| evidence-matrix links | relation mapping records, evidence anchors; evidence-context links only with a human review |
| accepted gap candidates | `add_gap` payload for cross-study synthesis evidence gaps |
| topic communities (D-J), Leiden or baseline | edge projections, snapshot, analysis run, `CommunityDetectionRun` (kind, parameters, seed), `CommunityAssignment` (stability as `membership_score`) via `topic_community_network` |
| topic-map evaluation (B7) | `EvaluationMetricDefinition` / `EvaluationMetricResult` (AI evaluation benchmark contract), direction `informational` |

Safeguards: edges are always `candidate`; nothing is promoted or treated as evidence; times and versions are
arguments, identifiers are content hashes, so output is deterministic. Values the Library cannot supply truthfully
are not invented: a Core evidence-context link needs a fit score and a scope judgement, so it is produced only from a
caller-supplied human review. Relation mapping keeps the original value (as the anchor's `upstream_stance` and in the
mapping record); `irrelevant` is never exported, and `mixed` and `unknown` map to `unresolved` without implying
support. A gap payload is built only for a candidate a named reviewer has accepted; building it promotes nothing.

`conformance/test_core_conformance.py` validates every object three ways against the pinned Core checkout: the exact
`$defs` entry of Core's published schema (Core's schemas describe whole bundles; objects are validated against their
own definition with all of the bundle's definitions in scope, nothing copied or relaxed), Core's Pydantic models
(cross-field rules; no emitted field may be silently dropped), and for gaps Core's own `cross_study_synthesis.add_gap`
service on an in-memory SQLite database, whose resulting bundle is then validated against the bundle schema. Each
check has a negative control. `conformance/provider-profile.json` is the provider profile, checked against the code.
The provider is **not** registered in any running Core.

## Versioning

Semantic versioning in `pyproject.toml` and `sc_library_analysis.__version__`. 2.0.0 removed research synthesis
(breaking) and added `core_conformance`. 2.1.0 added `topic_map_evaluation` and an optional topic-region threshold
parameter (default unchanged). 2.2.0 added `topic_communities`, the `communities` extra and `topic_community_network`; the
corpus maps' default method is unchanged. 2.3.0 added `community_graph`, which turns a community result into the shared research graph
contract (`sc-shared-research-graph/1.0`, optional revision 1.1 community fields) for the shared runtime; it reads the
result and never recomputes it. Workspace pins an exact Library commit:

```
sc-library-analysis @ https://github.com/Content-Catalyst-LLC/sustainable-catalyst-library/archive/<commit>.tar.gz#subdirectory=library-backend/packages/sc-library-analysis
```

An archive URL is used because the Workspace image (`python:3.12-slim`) has no `git`. Workspace asserts the expected
`__version__` in its own tests. Moving the Core pin is a deliberate change to `CORE_COMMIT` and the CI ref together.

## Tests

- `tests/test_package.py`: package contract on Python 3.10–3.13 and inside the Workspace dependency set.
- `conformance/test_core_conformance.py`: Platform Core conformance at the pinned commit.

Both run in `.github/workflows/library-backend-analysis.yml`.
