# SC-DISCOVERY-01 B1–B3: publication references in the existing Library citation store

Status: **branch development, draft.** Nothing is deployed, populated or exposed. Owner decisions 2026-12-03:
D-A (the Library holds documented citations), D-C (Library 7.1 feature line), recorded as SC-010 and SC-012 in the
Documentation repository. This replaces the separate graph and package in Library PR #32, which stays unmerged.

## What changes

| Item | Change | Type |
|---|---|---|
| B2 | `source_identity_resolution.normalize_doi` is the one DOI rule set: percent-decoding, `urn:doi:`, trailing punctuation, unbalanced closing parentheses (balanced ones kept), SICI DOIs. New `dois_in()`. `citation_graph.normalize_identifier("doi")` delegates to it; malformed values stay as declared | consolidate |
| B1 | `publication_reference_extraction.py`: the validated HTML bibliography extractor as a producer for `citation_graph.upsert_citation` with `extraction_method="parser"`. External works use the existing unresolved-identifier path. `relation_type` gains `recommends` for Further Reading (no schema change: the column has no constraint) | extend |
| B3 | `sc_library_analysis.shared_references.shared_reference_measures()` (pure, D-D) and `citation_graph.shared_references()` (reads `library_citations`): bibliographic coupling and co-citation with shared count, Salton, Jaccard and IDF; within-series, same-field and cross-field labels; hub works reported as foundational works | new (only genuinely new analytics) |

No new table, graph store, identifier scheme, API route or user interface. URL normalisation reuses
`source_identity_resolution.normalize_url`; for overlap only, `http`/`https` and a leading `www.` are folded.

## Identity rules (from the R5 validation)

DOI first (one row per DOI); then a link to a publication on this site, which counts only with a bibliographic date
(series notes are not citations; self-citations dropped); then an external URL, unless it is a site root or shared by
entries with different text on the same page (a publisher home page is evidence, not identity); otherwise the
reference text alone (`identifier_type="other"`, unresolved). Text-only references never enter overlap measures.

## Equivalence with #32, explained (2,176 local pages, no database)

Compared pair by pair (citing publication, identified cited work), not only in totals:

| | #32 | This branch |
|---|---|---|
| Identified `cites` pairs | 18,078 | 18,078 |
| Pairs that differ | 18 | 18 (the same works, see below) |
| Coupling pairs, ≥ 1 / ≥ 2 shared | 22,193 / 7,144 | **22,193 / 7,144** |
| Hub works (> 50 citers) | 5 | the same 5 |
| Co-citation pairs (≥ 2) | 7,975 | 7,610 by design; **7,975** with #32's parameters |

The 18 differing pairs:
- **12 SICI DOIs** (for example `10.1002/(sici)1097-0266(199708)18:7<509::aid-smj882>3.0.co;2-z`). #32 cut them at
  `<`. This branch keeps the full DOI (B2). #32 was wrong here; the held-out check found 1 such case, and the
  corpus has 12.
- **5 URLs** whose query parameters appear in a different order. The Library URL normaliser sorts them. The
  same resource either way.
- **1 URL** where the Library normaliser drops a `referrer` tracking parameter.

None of these changes which publications share references, so coupling is identical. An earlier run on this
branch showed 22,220 coupling pairs (+0.1%). The cause was a defect here, not in #32: overlap identities lowercased
URL paths, merging 7 pairs of URLs that differ only in case (for example `imf.org/en/Publications/GFSR` and
`/publications/gfsr`). Paths are case-sensitive (RFC 3986 §3.3), and identities are never guessed, so only the
scheme, a leading `www.` and the host are folded now (test added).

Co-citation differs only by parameters. #32 kept hub works and skipped publications with more than 200 references.
This branch excludes hub works, as the methods assessment recommends: they are reported as foundational works. With
#32's parameters the result is identical: 7,975.

## Why this supersedes #32

#32 built a second citation graph, an identifier scheme and a separate analysis package next to the Library's
existing `citation_graph` / `library_citations` store. The capability reconciliation (Documentation #46) found this
duplication. The owner decided the Library store is the citation authority (D-A, SC-010) and that shared code lives
in one package (D-D, SC-013). This branch keeps what #32 established: the extractor, the identity rules and the
validation evidence. It writes into the existing store, and the measures live in `sc_library_analysis`. #32 stays
open and unmerged as the validation record: the 50-page development sample, the 49-page held-out sample, and the
methods assessment (`tools/sc-r5-validate.py`, `tools/sc-r5-methods.py`). Owner review of extraction is still pending.

## Platform Core conformance (M1, SC-015)

Shared-reference measures leave the Library only as Platform Core objects: candidate edge projections, a structure
snapshot and an analysis run under Core's network structure contract, with provider request and result envelopes
(`sc_library_analysis.core_conformance`). On the 2,176-page local corpus the adapter converted all 7,144 coupling and
7,610 co-citation pairs (at least 2 shared); all 14,754 edge projections, both snapshots and both runs pass Core's
schema and Pydantic models at commit `59b8444`, and two runs produce byte-identical output. Coupling is unchanged
(22,193 / 7,144).

## B4: public corpus citation read

`GET /api/library/v1/citations` extends the existing citation API (no new service). It takes no project, interest,
question or user parameter and refuses unknown parameters (400), so no private research context can reach it.

| Item | Behaviour |
|---|---|
| Scope | Citing record public and published. Rows citing a non-public Library record are excluded entirely (the per-record route's rule). Rejected rows are excluded. `relation` = `cites` (default), `recommends` or `all` |
| Identity | Citation key, the cited record or identifier, and `overlap_identity` using the B3 rule. External works are marked `external_work` (D4) |
| Licensing | `license` as recorded on the record or its source; `license_recorded: false` otherwise. Never inferred |
| Provenance and revision | Extraction method, confidence, locator, extractor version, section, ordinal, text hash, `updated_at`; the citing record's revision and content hash |
| Paging and caching | Keyset `after` / `limit` (default 2,000, max 5,000). `corpus.fingerprint_sha256` changes with any public citation or record re-index. Per-page `ETag`, `If-None-Match` → 304, `Cache-Control: public, max-age=3600` |

**Measured on a disposable PostgreSQL** loaded with the 2,176-page local corpus (47,482 rows), plus private, internal,
draft and rejected fixtures:

| | `cites` | `all` |
|---|---|---|
| Rows | 26,193 | 47,482 |
| Pages of 2,000 | 14 | 24 |
| Full read | 1.0 s | 1.8 s |
| Worst page | 110 ms | 93 ms |
| JSON | 20.4 MB | 36.7 MB |
| gzip | 2.7 MB | 4.1 MB |

- Every row is returned exactly once, and the non-public fixtures are excluded.
- The page query uses the primary key: about 4 ms for 2,000 rows.
- Citing-record details are given once per page, which cut the raw size by about 21%.

**Release-time items (not changed here):**
- The Library app has no response compression. Whether the production proxy compresses is unverified. Compression
  gives about 7.7×.
- Production licence metadata coverage is unknown, because no production data was used.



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
