# SC-DISCOVERY-01 B1–B3: publication references in the existing Library citation store

Status: **branch development, draft.** Nothing is deployed, populated or exposed. Owner decisions 2026-12-03:
D-A (the Library holds documented citations), D-C (Library 7.1 feature line), recorded as SC-010 and SC-012 in the
Documentation repository. This replaces the separate graph and package in Library PR #32, which stays unmerged.

## What changes

| Item | Change | Type |
|---|---|---|
| B2 | `source_identity_resolution.normalize_doi` is the one DOI rule set: percent-decoding, `urn:doi:`, trailing punctuation, unbalanced closing parentheses (balanced ones kept), SICI DOIs. New `dois_in()`. `citation_graph.normalize_identifier("doi")` delegates to it; malformed values stay as declared | consolidate |
| B1 | `publication_reference_extraction.py`: the validated HTML bibliography extractor as a producer for `citation_graph.upsert_citation` with `extraction_method="parser"`. External works use the existing unresolved-identifier path. `relation_type` gains `recommends` for Further Reading (no schema change: the column has no constraint) | extend |
| B3 | `citation_graph.shared_reference_measures()` (pure) and `shared_references()` (reads `library_citations`): bibliographic coupling and co-citation with shared count, Salton, Jaccard and IDF; within-series, same-field and cross-field labels; hub works reported as foundational works | new (only genuinely new analytics) |

No new table, graph store, identifier scheme, API route or user interface. URL normalisation reuses
`source_identity_resolution.normalize_url`; for overlap only, `http`/`https` and a leading `www.` are folded.

## Identity rules (from the R5 validation)

DOI first (one row per DOI); then a link to a publication on this site, which counts only with a bibliographic date
(series notes are not citations; self-citations dropped); then an external URL, unless it is a site root or shared by
entries with different text on the same page (a publisher home page is evidence, not identity); otherwise the
reference text alone (`identifier_type="other"`, unresolved). Text-only references never enter overlap measures.

## Equivalence with #32 (2,176 local pages, no database)

| | #32 graph | This branch |
|---|---|---|
| Citing publications with identified references | 1,987 | 1,987 |
| `cites` DOI / URL / text | 2,783 / 15,295 / 8,098 | 2,786 / 15,309 / 8,098 (rows per entry; DOI fix) |
| Coupling pairs, ≥ 1 shared / ≥ 2 shared | 22,193 / 7,144 | 22,193 / 7,144 (identical after keeping URL path case; full explanation in the stacked D-D PR) |
| Hub works (> 50 citers) | 5 | the same 5 |

## Interpretation guardrails

- A citation row records that a reference is documented in an article. It never says the work is agreed with,
  supported or supporting. Coupling and co-citation describe citation overlap only.
- External works are never presented as Sustainable Catalyst works and get no public pages (D4).
- Defaults: at least 2 shared references; within-series pairs reported separately from cross-series pairs.

## Population and rollout (not in this change)

1. Rebase after R1 trial acceptance (DR-08 consolidation first).
2. Dry run (`ingest_publication_references(..., dry_run=True)`, the default) against staging HTML.
3. Populate staging `library_citations`, check existing consumers (`publication_corpus_maps`,
   `publication_knowledge_maps`, `publication_visualizations`) still behave; the first two read resolved rows only.
4. Production population only under a release window with explicit authorization.
5. B4 (public citation-edge export) and B7 (topic-map evaluation) follow on this feature line.

## Tests

`tests/test_sc_discovery_b2_identifiers.py` and `tests/test_sc_discovery_b1_b3_citations.py` (10 tests). The full
backend suite fails exactly the same 42 tests as `main` (version-marker assertions), with 10 more passing.
