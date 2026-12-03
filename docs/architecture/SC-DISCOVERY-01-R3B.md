# SC-DISCOVERY-01 · R3-B: Research Library explorer "Related" from the shared engine

Status: **feature branch, locally verified, SEO conditional sign-off (2026-12-03), not deployed.** Off by default. Stacked on R3 (#30) → R2 (#29) → R1 (#28) → #27.
Owner decision 4 (2026-12-03): approved, behind a flag, legacy ranking kept as fallback and rollback.

## What changes, and what does not

| | |
|---|---|
| Changes | Only the **ranking** of the explorer drawer's "Related" tab, and an explanation under each result. |
| Unchanged | The explorer page HTML, search, filters, facets, bootstrap, record view, provenance, timeline, navigation, the knowledge graph and graph routes (all byte-identical with the flag on, below). The route `sc-library/v1/explorer/records/{id}/related` and its contract `sc-library-related/1.0`. Record identifiers and canonical URLs (taken from the catalogue row, exactly as the legacy ranking returns them). |
| Reused | The R1–R3 scoring core (`publication_recommendations.related`, its in-memory index, reasons, diversity, duplicate rules and resource types). No new index, store or engine. |

```
explorer drawer → WordPress sc-library/v1/explorer/records/{id}/related   (flag SC_LIBRARY_EXPLORER_SHARED_RELATED)
                    └─ backend /v1/records/{id}/related?engine=shared     (default engine=legacy: unchanged)
                         ├─ shared core: related(index, id)  → ranking + reasons (R1–R3)
                         ├─ catalogue rows for the chosen ids (public only)   1 query
                         ├─ library_edges between seed and them               1 query
                         └─ legacy ranking when the seed is not ranked by the shared core
                            (pages, foundation documents, unknown ids), when nothing qualifies,
                            or when the index/database is unavailable; response says engine: "legacy"
                  WordPress, flag on only:
                    · hard 2 s backend budget; timeout, error or 5xx → existing WordPress fallback (HTTP 200, never 5xx)
                    · every shared result re-checked live before it is returned: published, public, not
                      password-protected, not noindex, catalogue URL == live permalink (moved/redirected
                      records dropped, URLs never constructed), guides re-checked against KB governance,
                      Hub articles against the current Hub listing; nothing left → WordPress fallback
```

## Evidence classes (never merged)

| Class | Source | Shown as |
|---|---|---|
| `documented` | a recorded relationship in `library_edges` (relation, direction, provenance source) | "**Documented relationship** · Recorded relationship: *relation*" |
| `classification` | the Library's own taxonomy: same series, same research field | "Suggested · Same series: …" / "Same research field: …" |
| `inferred` | computed: shared tags, similar subject matter | "Suggested · Shared topics: …" / "Similar subject matter: …" |

Only `documented` evidence is presented as an established relationship. Every other result is labelled **Suggested**, and the list ends with:
"Suggestions come from shared topics, the Library's series and fields, and similar subject matter. They are not established research relationships unless marked 'Documented relationship'."

Production has **0** documented relationships today (`library_edges` = 0 in the public explorer statistics, 2026-12-03), so every result is currently "Suggested". When edges are recorded they are shown on any result they connect to the seed.

## Validation (local catalogue = public production content; every publication as a seed)

Harness: `dev/discovery-local/compare_explorer.py` (2,176 seeds, limit 6, all 14 fields). Report: `eval/r3b-explorer-compare.json` (private).

| Measure | Legacy | Shared | Note |
|---|---|---|---|
| Results per list (mean) | 5.92 | 4.78 | shared drops weak matches (R1 thresholds) |
| Seeds with 0 results / fewer than 3 | 14 / 28 | 1 / 7 | shared falls back to legacy only when it has nothing (2 seeds) |
| Subject-matter similarity (mean cosine) | 0.198 | 0.251 | relevance proxy; higher in 13 of 14 fields, equal in Psychology |
| Tag overlap | 0.254 | 0.245 | |
| Results with a verifiable connection | 99.7 % | 99.9 % | shared tag, same series, or text ≥ 0.15 |
| Cross-field results (interdisciplinary) | 3.8 % | 8.6 % | **lower in 5 small humanities fields** (below) |
| Distinct series per list | 1.24 | 2.56 | diversity |
| Distinct fields per list | 1.11 | 1.38 | |
| Intra-list similarity (lower = more varied) | 0.182 | 0.161 | |
| Distinct records reachable (coverage) | 1,966 | 2,111 | of 2,189 |
| Duplicates per list | 0.003 | 0 | |
| Explanations re-checked against the records | n/a (none shown) | **26,870 / 26,870 true** | every tag in both, series/field equal, every term a whole word in both texts |
| Documented relationships shown | n/a | 0 (no edges exist) | unit tests cover edges, direction, provenance, non-seed edges |
| Overlap with legacy (Jaccard) | | 0.28 | substantially different lists |
| Backend time, in process (p50 / p95) | 6.9 / 12.0 ms | 24.2 / 36.9 ms | in-memory core + 2 indexed queries |
| End to end through WordPress, warm (p50 / p95, 80 seeds) | 51 / 72 ms | 74 / 103 ms | +23 ms median, +31 ms p95, including live revalidation (1 primed post-cache query) |
| Database queries per request | 1 | 2 | index already built for R1; rebuilt only on catalogue change |

Per field (legacy → shared): subject-matter similarity rises in every field except Psychology (equal).
Cross-field share falls in Cultural Anthropology (0.78 → 0.11), Literature & Cultural Memory (0.86 → 0.27), Meaning (0.61 → 0.22), Philosophy (0.60 → 0.19), Healing Traditions (0.33 → 0.14) — 71 seeds in all — and rises in the large fields (Thinking 0.01 → 0.13, Technology 0.05 → 0.12, Problem Solving 0.01 → 0.09, Sustainable Systems 0.01 → 0.07).

### Regressions and changes in quality (for review before activation)

1. **Shorter lists.** About 1.1 fewer results per list on average; ~2 fewer in Global Governance, Natural Science and Religious Studies. The dropped items are the weakest category matches (manual review: legacy's extra international-law items were on topic but generic).
2. **Less field-crossing in five small humanities fields.** Legacy crosses fields there because those posts sit in several categories (e.g. *Arabic Literature and Adab* → Sufism and Islamic ethics). The shared engine prefers same-field items with closer text (→ Maghrebi, Chinese, Japanese literature). Both are defensible; it is a change in character, not an error.
3. **Improvements seen in review:** on-topic over recent (*Environmental Chemistry* → water, atmospheric and environmental chemistry instead of the newest chemistry posts), wider coverage, no duplicates, every result explained.
4. **Legacy defect noted (not changed):** the legacy ranking can return a password-protected post (locally, the protected test fixture appeared in legacy lists and in "Recently published"), because the catalogue stores such posts as public. The shared engine excludes them. The legacy path still has this behaviour when used as fallback; see open items.

### Found and fixed during validation (in R1, #28)

The explanation audit found word fragments in 29 of 24,687 shown terms (e.g. "schr, dinger" for *Schrödinger*, "al-khw" for *al-Khwārizmī*). R1's tokenizer now folds accents, in-word apostrophes and possessive *'s* (commits b3c203e, ecb4418): 0 fragments after; 90 of 2,176 article lists change. The R1 Natural Science trial was re-verified: 190/190 PASS, 212 links all 200, and the **destination set is identical** to the 212 URLs in the SEO probe.

### Presentation, accessibility, SEO, existing functionality

| Check | Result |
|---|---|
| Desktop and 375 px | single column, no overflow in the drawer, link targets ≥ 51 px desktop / ≥ 71 px mobile |
| Semantics | `<ul role="list">` of `<li>`; explanation outside the link; evidence label as text ("Suggested" / "Documented relationship"), not colour alone |
| Contrast | explanation 7.46:1, evidence label 8.54:1, note 5.74:1, type label 7.0:1 (darkened in the explained list only; the legacy label is 4.48:1 and unchanged) |
| Focus | 2 px outline, keyboard-reachable; no console errors |
| SEO / crawlability | explorer page HTML byte-identical with the flag on (56,816 bytes); related results are JSON fetched after the reader opens the tab; all 2,111 reachable destinations are in the live sitemaps (post and `sc_foundation_doc` sitemaps); canonical URLs unchanged |
| Flag off | 63 / 63 related responses byte-identical to the baseline plugin (60 publications, a page, an unknown id, a malformed id) |
| Flag on, other routes | bootstrap, search (with filters), record, timeline, graph and graph diagnostics byte-identical to baseline |

| Desktop | Mobile 375 px |
|---|---|
| ![desktop](sc-discovery-01/r3b-explorer-desktop.jpg) | ![mobile](sc-discovery-01/r3b-explorer-mobile-375.jpg) |

### Tests

- `tests/test_sc_discovery_r3b_explorer.py` (8): ranking and reasons from the shared core; identifiers and URLs from the catalogue; evidence classes; documented relationships only from recorded edges with the seed (direction, provenance); dropped non-public and duplicate-URL rows; fallback for non-seed types and empty lists; default route byte-identical; fallback on index failure.
- R1 tokenizer test (accents, apostrophes, possessives).

## SEO review (SC-SEO-04, 2026-12-03): conditional sign-off

Low SEO risk: only a JSON response changes, fetched client-side after the reader opens the tab. HTML is byte-identical, there are no new crawlable links, and URLs, canonicals and sitemaps are unchanged.

| Condition | Status |
|---|---|
| a. Flag off by default; legacy fallback kept; same contract, same IDs, URLs only from the catalogue | Met |
| b. Route keeps `X-Robots-Tag: noindex`; `Cache-Control` stays at the current baseline (`public, max-age=300, stale-while-revalidate=600`), never longer; verify both at release | Met (R3-B changes no headers). SEO accepted the existing caching on 2026-12-03. |
| c. ≤ 2 s budget on the request path, automatic fallback, never a 5xx | Met: 2 s timeout when the flag is on; timeout, error, 5xx or empty → WordPress fallback with HTTP 200 (PHP fixture `tests/fixture_sc_discovery_r3b_explorer.php`) |
| d. Re-check destinations at release; drop unpublished, noindex or redirected records at runtime | Runtime: met (live revalidation). Release-time probe: release step 2 |
| e. Report p95 and error rate for 7 days after release; rollback on any 5xx from the route or a new sc-library PHP warning or fatal | Release step 4 |
| Sequencing | Separate window from R1, ≥ 48 h apart; R1 first, R3-B only after R1's first 7 clean days; same window rules (09:00–16:00 MST, never hh:00–03 or 04:30–05:30, not before Dec 6, after GSC baselines) |
| Baseline note | Pre-existing fatal at `class-sc-library-planner.php:841` on `…/library/registry?per_page=100` (HTTP 500 since Dec 2; file unchanged since Oct 7). Record it in the release baseline; it is not caused by SC-DISCOVERY-01. |

## Release (requires explicit authorization; after R1–R3 are released)

1. Deploy backend and plugin; flag unset (explorer unchanged).
2. Within 24 h before the window: probe every destination the engine can show (200, no redirect, self-canonical, indexable, in a live sitemap); record headers of the route and the error-log baseline (including the planner fatal).
3. Define `SC_LIBRARY_EXPLORER_SHARED_RELATED` as `true` (or the `sc_library_explorer_shared_related_enabled` filter). No purge needed; cached responses expire within 15 minutes (max-age 300 + stale 600).
4. For 7 days, report: p95 latency and error rate of the route, share of `engine: "legacy"` / `wordpress-fallback` responses, error log. Roll back on any 5xx from the route or any new sc-library PHP warning or fatal.

**Rollback:** remove the constant; cached responses expire within about 15 minutes (max-age 300 + stale 600). If a server or edge page cache also stores this route, purge `/wp-json/sc-library/v1/explorer/` as well. Nothing is stored.

## Open items

- **No documented relationships exist** (`library_edges` = 0). Until edges are recorded, the explorer can only offer suggestions; recording relationships is a separate editorial/data project.
- **Legacy can surface password-protected posts** (catalogue stores them as public). Not changed here; a catalogue fix (exclude or mark non-public at sync) needs its own scope and decision.
- Owner review of the two quality changes above (shorter lists; less field-crossing in five small humanities fields).
