# SC-DISCOVERY-01 · R1 — Explained related publications

Status: **feature branch, locally verified, not deployed.** Off by default.
Scoring version `r1-2026.12.2` · API contract `sc-library-recommendations/1.0` · Plugin class `SC_Library_Publication_Recommendations` 1.0.0.

R1 is the first release of the unified discovery capability. It shows up to six related
publications at the end of an article, each with a short, verifiable reason ("Why: Same
series: Chemistry · Both discuss nitrogen, soil, fertility"). The same backend index and
manifest are the base for R2 (opt-in, device-local personalized discovery on the
Publications page).

## 1. Decisions applied

| Decision | How R1 applies it |
|---|---|
| D1 R1 first, one-field trial | Master flag plus field allow-list; trial field: Natural Science (190 articles). |
| D2 Preserve PRs #15–#21 | Reviewed individually (section 7). None merged, closed or modified. |
| D3 Opt-in, device-local personalization | R1 is contextual only: identical HTML for every visitor, no cookies, no scripts, no visitor data (`personalized: false`, `visitor_data_used: false` in the contract). |
| D4 Local test data from the public catalogue | `dev/discovery-local/`: Docker stack seeded from public WordPress REST data; no production database, no production credentials. |
| D5 Exclude legacy KB guides | Eligibility is `post` objects only (`PUBLICATION_TYPES`); technical documentation can be added later as a distinct type. |
| D6 Measurement framework | `tools/sc-discovery-evaluate.py` (catalogue level) and `dev/discovery-local/verify_r1.py` (rendered pages); results in section 5. |
| D7 No external costs | Local TF-IDF + taxonomy + tags; no embeddings service, no new data processor. |

## 2. Architecture

```
WordPress (authority for status, permalink, taxonomy)
   │  existing signed sync (SC_Library_Python_Backend::packet)
   │    + packet_metadata: password_protected, noindex, publication_taxonomy{field, series, path}
   ▼
Library backend (FastAPI, library_records)          ← single catalogue, no duplicate store
   app/publication_recommendations.py
     build_index (in-process, fingerprint-checked, ~1.8 s for 2,176 posts)
     related(record_id)  → ranked items + verifiable reasons
     manifest()          → compact columns + related lists (R2 input)
   GET /api/library/v1/recommendations/{readiness | related/{record_id} | manifest}
   ▼
WordPress plugin: SC_Library_Publication_Recommendations
   WP-Cron prefill (hourly batches of 40) → post meta `_sc_library_related_publications_v1`
   render (the_content, priority 99): revalidate every item, re-verify every reason,
   ≥3 items or nothing; inline scoped CSS only when a block renders
```

Never on the request path: a backend call. A cache miss schedules a single-post fetch and
renders nothing.

### Scoring

`score = 0.45·text + 0.30·tags + 0.15·same_series + 0.05·same_field + 0.05·recency`

* text: TF-IDF cosine over title×3, tags×2, abstract, first 4,000 body characters.
* tags: IDF-weighted overlap of normalized tags (`normalize_tag`, shared PHP/Python vectors in `tests/data/`).
* Diversity: MMR (λ 0.78), at most 3 items from one series, minimum score 0.12.
* Duplicate prevention: no self links, no near-identical titles (trigram ≥ 0.88).
* Excluded: not public, not a post, password-protected, noindex, no canonical URL, no title.

### Explanations

Reason codes: `shared_tags`, `same_series`, `same_field`, `similar_text`. A displayed
term must appear in the prose of both articles. Tag text adds weight but is never shown as a
"discusses" term. WordPress re-checks tags, series and field against live taxonomy at render time,
and drops `similar_text` when either post was edited after the catalogue copy. Items left
without a true reason are dropped.

## 3. Flags and configuration (wp-config.php)

```php
define( 'SC_LIBRARY_RELATED_PUBLICATIONS', true );                     // master switch, default false
define( 'SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS', 'natural-science' ); // comma list of field slugs, or '*'
```

Both undefined → no hooks render output and pages are byte-identical to the baseline plugin.

WP-CLI: `wp sc-library related-publications status | prefill [--post=<id>] | show <id> | purge`.

## 4. Data and privacy

* No cookies, localStorage, scripts, beacons, or third-party requests are added.
* The only stored data is per-post candidate lists in protected post meta (not exposed via REST, does not change `post_modified`, revisions, or SEO fields).
* The backend endpoints are public, read-only, cacheable, and describe catalogue content only.

## 5. Acceptance results (local, public data)

Catalogue level (`tools/sc-discovery-evaluate.py`, 2,176 publications, R1 vs replica of current `related_records`):

| Measure | R1 | Current |
|---|---|---|
| Seeds with ≥3 recommendations | 99.68% | 98.71% |
| Catalogue reach (recommended at least once) | 96.97% | 88.69% |
| Exposure Gini (lower = fairer) | 0.373 | 0.527 |
| Max exposures of one article | 44 | 115 |
| Topical agreement (same field) | 94.36% | 100% |
| Mean distinct series per list | 2.57 | 1.23 |
| Lists with a cross-series item | 68.7% | 12.0% |
| Duplicate / self links | 0 | 5 |
| Explanation accuracy (26,879 reasons) | 100% | — |
| Graph relationship accuracy | 100% | — |
| Latency p50 / p95 per request | 17.8 / 26 ms | — |

Rendered pages (`verify_r1.py --fields natural-science --outside 25`):

| Check | Result |
|---|---|
| Trial pages with a block | 190 / 190 (3–6 items, mean 3.75) |
| Feature HTML minus block+style == baseline HTML (canonical, robots, title, meta, JSON-LD unchanged) | 190 / 190 |
| Pages outside the trial byte-identical to baseline | 25 / 25 (plus home, category archive, protected fixture) |
| Block links: 200, no redirect, published, unprotected, not self, no duplicates | 212 distinct links, 0 failures |
| Block size (HTML + inline CSS) | mean 4.2 KB, max 5.4 KB |
| Added queries per trial page | mean +3.6 (post/meta/term priming in batches), max +8 |
| Server time delta | mean ≈ 0 ms, p95 +34 ms (local Docker) |
| Accessibility | `<aside>` labelled by its `<h2>`; one list; visible focus (3 px red outline); contrast ≥ 6.34:1 (AA); link targets ≥ 41 px; single column, no overflow at 320 px |
| Negative fixtures (protected, draft) | never recommended; protected page renders no block |

Tests: `tests/test_sc_discovery_recommendations.py` (12), `tests/fixture_sc_discovery_related_publications.php`
(22 checks), both in `library-plugin-checks.yml`. Existing suites: fix09, stab01, parity, 7.0 validation pass.
The backend's own `library-backend/tests` show 42 failures, the identical set on the base branch (pre-existing).

Still to do before production: the gates in `SC-DISCOVERY-01-R1-PRODUCTION-TRIAL.md` (SEO conditions, owner authorization, #27 deployed first) and a screen-reader pass (VoiceOver) on the production theme.

### Screenshots (local stack, public data)

Desktop, end of an article (Natural Science trial field):

![R1 related publications, desktop](sc-discovery-01/r1-desktop.jpg)

Mobile, 375 px:

![R1 related publications, mobile 375 px](sc-discovery-01/r1-mobile-375.jpg)

The local theme uses a fallback font; production renders in Montserrat with the same layout.

## 6. Release and rollback

Release (requires explicit approval; not authorized by this branch):

1. Merge after #27 (this branch is based on it); deploy backend and plugin through the normal release path; run the drift gate against the parent commit's baseline.
2. Full re-sync of posts so records carry `publication_taxonomy`, `wordpress_noindex`, `wordpress_password_protected`.
3. Confirm `GET /api/library/v1/recommendations/readiness` → `ready`, field coverage ≈ 1.0.
4. Enable with one field; `wp sc-library related-publications prefill` until fetched = 0; purge page cache for that field.
5. Monitor 24 h: PHP errors, query counts, Search Console coverage, 404s from block links.

Rollback (any step, no data migration):

1. Set `SC_LIBRARY_RELATED_PUBLICATIONS` to false (or remove it) → nothing renders immediately.
2. `wp sc-library related-publications purge` (deletes the post meta and the scheduled events).
3. Purge the page cache.
4. Backend endpoints are additive and can stay; reverting the plugin files restores the previous baseline.

## 7. Existing pull requests and issues (D2)

All remain open and unchanged. R1 reuses ideas, not code branches.

| Item | Scope | Overlap with R1 | Disposition |
|---|---|---|---|
| #15 SC-PUB-SEO-02 (draft) | Python interest-led discovery, staged Publications UI; scans the most recent 200 records | Discovery service and Publications UI overlap with R2 | Keep open. R2 should adopt its explicit-interest parsing and staged UI, on top of the R1 index (full catalogue, not recent 200). |
| #16 SC-PUB-SEO-03A (draft) | Staged WordPress manifest, verified Article Map discovery | Manifest metadata and WordPress revalidation | Pattern reused: R1 revalidates every item at render time. Article Map keys are a candidate R2 signal. |
| #17 SC-PUB-SEO-03B1 (draft) | Corpus-wide interest filtering, production API safety | SQL filtering, 404 guard | Keep open. R1 uses an in-process index; #17's API-safety guard should be reconciled if #15 proceeds. |
| #18 SC-PUB-GEO-01 (issue) | GEO/AEO/LLM discoverability | Crawlable, server-rendered links help | No conflict; R1 adds no structured data. |
| #19 / #20 SC-PUB-TOPIC-01 (issue / draft) | "Request a Topic" → existing Feedback | None for R1 | Independent; R2's empty state may link to it. |
| #21 SC-PUB-SEO-03B2 (draft) | Signed editorial-state outbox, withdrawal ledger, fail-closed discovery | Withdrawal propagation | R1 does not depend on it (render-time revalidation covers withdrawals). If merged later, the backend can drop withdrawn records sooner. |

## 8. Coordination

* SEO: no changes to canonical, robots, sitemaps, redirects, titles, meta, or structured data; verified byte-for-byte outside the block. Conditional SEO sign-off received 2026-12-02 (SC-SEO-04); the conditions are gates in `SC-DISCOVERY-01-R1-PRODUCTION-TRIAL.md` §1–§2.
* Parity policy (#27): `release/production-baseline.sha256` refreshed in this branch; adds one file, changes `class-sc-library-python-backend.php` and the main plugin file.

## 9. Next: R2 (personalized discovery on Publications)

* Opt-in only; preferences (chosen fields/series/topics, optional "recently read" list) stored on the device; clear explanation and one-click reset.
* Input: `/recommendations/manifest` via a WordPress proxy that revalidates status and permalinks.
* Non-personalized default view stays server-rendered and crawlable; personalization only reorders client-side.
* Designed so an authenticated Workspace profile can supply the same preference object later, without server-side behavioral profiles in this release.

## Local development

```
cd dev/discovery-local
./dev.sh up && ./dev.sh install && ./dev.sh seed && ./dev.sh configure && ./dev.sh ingest
# backend: uvicorn app.main:app --port 18487 (DATABASE_URL to the library-db service)
# enable trial: set SC_RELATED=1, SC_RELATED_FIELDS=natural-science in .env.local; docker compose up -d wordpress
./dev.sh wp sc-library related-publications prefill
./compare.sh <baseline-plugin-worktree> --start && python3 verify_r1.py --fields natural-science
```

Seed data comes from public WordPress REST endpoints only and is git-ignored.
