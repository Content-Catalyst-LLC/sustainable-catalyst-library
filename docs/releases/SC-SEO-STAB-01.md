# SC-SEO-STAB-01 — Library production parity and Publications stabilization

Plugin version: 7.0.1 (unchanged). WordPress plugin only; backend, web and SDK are unchanged. No schema, option or content change.

## Why this PR exists
The deployed WordPress plugin had diverged from `main` in 15 files, through releases that were applied directly to
production. A build from `main` would have reverted all of them. This PR makes `main` byte-identical to the deployed plugin and
adds a gate so that cannot happen silently again.

| Production change now in `main` | Files |
|---|---|
| Homepage Research Library showcase (SC-HOME-PUB-GRAPH-02; draft PR #22) | `class-sc-library-home-publication-landscape.php`, `sc-home-publication-landscape.{css,js}`, homepage/knowledge-landscape hooks, `sc-library-knowledge-landscape-v5270.js` |
| Publications directory release (PUB-RELEASE-01/02; draft PRs #23, #24) | `templates/publications-directory.php`, `templates/field-spotlights.php`, `sc-library-field-spotlights.{css,js}` |
| Published-spotlight visibility safeguard (`…_sec036`; PR #10) | `class-sc-library-field-spotlights.php` |
| Article Map registry URL corrections (LIB-1) | `includes/data/publications-article-map-registry-v431.php` |
| Foundations documentation fixes (SC-FOUNDATIONS-01/02) | `class-sc-library-documentation.php` |
| **SC-SEO-STAB-01** (this release) | `class-sc-library-field-spotlights.php`, `class-sc-library-publications-directory.php`, `class-sc-library-publications-research-graph.php` |

## SC-SEO-STAB-01 changes
1. **Spotlight warnings fixed at the source.** Saved field/panel records hold only some keys (order/visibility in one store,
   editorial copy in another). `model()` read `title`, `description`, `hero_title` and `hero_cta` directly, emitting five
   "Undefined array key" warnings per panel on every model rebuild (about 96% of the PHP error log). Records are now completed
   with empty defaults before use; fallbacks are unchanged.
2. **Bulk link resolution.** `SC_Library_Field_Spotlights::prime_url_ids()` resolves many flat `/slug/` links with one query
   instead of `url_to_postid()` per link. It answers a link only when the core flat page/post rewrite pair routes it and exactly
   one reachable record (post, top-level page or attachment, as in `get_page_by_path()`) owns the slug, and that record is a
   published top-level post or page that is not the front or posts page. Everything else, and everything when permalinks,
   rewrite rules, query vars or a `url_to_postid` filter differ, falls back to `url_to_postid()`. Callers keep their existing
   status, visibility and exact-permalink checks. The Publications directory, the public spotlight model and the Research Graph
   decorator use it, plus bulk post/meta/term priming.
   Measured on the production Publications page: 1,759 → 72 queries with Library caches warm, 3,289 → 272 with them cold;
   rendered HTML byte-identical. Equivalence against `url_to_postid()`: 2,800 production URLs, 0 mismatches.

## Guard against overwriting production fixes
- `release/production-baseline.sha256` — every plugin file as deployed after this release (691 files).
- `tools/production-drift-gate.sh` — pipe a hash listing of the live plugin directory in before any deploy; exits 1 if production
  holds anything `main` does not. `--write` refreshes the baseline in the PR that changes plugin files.
- `tests/test_production_parity.py` (CI) — `main`'s plugin tree must equal the baseline, so every plugin change updates it in
  review, and the gate always compares production against what `main` would deploy.
- `tests/fixture_stab01_field_spotlights.php` (CI) — 26 checks: warning-free `model()` with partial records, resolver
  equivalence cases (attachment under the same slug, post/page clash, drafts, front page, nested paths, other hosts, query strings,
  filter and permalink guards), and the three call sites.

Deployment procedure: run the drift gate against production; deploy only a build of `main`; refresh nothing in production by hand.
