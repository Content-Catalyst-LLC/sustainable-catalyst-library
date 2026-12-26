# SC-DISCOVERY-01 · R1 production trial (Natural Science)

Status: **prepared, not authorized.** Deployment requires (1) the SEO conditions below to be met and
(2) explicit owner authorization. Companion to `SC-DISCOVERY-01-R1.md`.

Trial scope: one field, Natural Science. That is 190 articles, 713 links and 212 distinct destination
articles. The trial runs for at least 14 days.

## 1. Gates (all required before release)

| # | Gate | Status (2026-12-02) |
|---|---|---|
| G1 | SEO sign-off (SC-SEO-04) | **Conditional sign-off received 2026-12-02** (conditions in §2) |
| G2 | Owner production authorization | Not given |
| G3 | Library #27 (production parity) merged **and deployed**; drift gate PASS; LIB-1 registry sha `affc6da8…` unchanged | #27 open, mergeable, not deployed |
| G4 | Production backend source matches repo `library-backend` at the #27 base. The backend host has no git, so compare file hashes. | Not checked: needs authorized read-only host inspection |
| G5 | Not before the SC-SEO-04 day-7 review (2026-12-06). Owner re-signed in to Search Console. Pre-trial GSC baseline captured. | Pending |
| G6 | Destination probe re-run within 24 h before release: 212/212 return 200, no redirect, self-canonical, index,follow, in the live sitemap | Last run 2026-12-02: 212/212 PASS |
| G7 | No other production change in the same window or within 48 h either side. Held SEO article corrections (44 trial posts) must not share a window. | Planned |

## 2. SEO conditions (SC-SEO-04, 2026-12-02)

1. Stack on production parity: #27 is merged and deployed first, and LIB-1 is unchanged after the release.
2. Timing: on or after 2026-12-06, with the owner signed in to GSC and a GSC baseline taken for the 190 trial and 212 destination URLs.
3. Time windows:
   - only between 09:00 and 16:00 MST;
   - never at hh:00–hh:03 (a recurring host-level origin 503 at hh:01:13–17);
   - never 04:30–05:30 MST (availability cron and log rotation).
4. Purge the page cache for the 190 trial articles only, never a full purge. Any warm-up crawl at most 1 request/second.
5. Re-run the destination probe within 24 h before release. Watch `/experimental-physics-measurement-noise-calibration-and-inference/` (it failed once on 2026-11-28 and passed on 2026-11-29).
6. One change per window, isolated by 48 h on both sides.
7. Record before release: the last 7 availability-monitor rows, the PHP error_log line count, and the GSC Pages totals.
8. Rollback triggers are listed in §6.
9. Monitoring additions are included in §5.

## 3. Pre-release checklist (window day, read-only)

1. `tools/production-drift-gate.sh` against the deployed baseline. Expected: PASS (production == #27).
2. Capture backups: plugin tree tarball, and a DB export with `--default-character-set=utf8mb4`.
3. Destination probe:
   - `tools/sc-discovery-prod-verify.py capture <212 destination URLs> dest-before.json`. Expected: 0 problems.
   - Check that every destination is in the live post sitemaps.
4. Trial-page SEO signatures: `tools/sc-discovery-prod-verify.py capture <190 trial URLs> trial-before.json`.
5. TTFB baseline: 5 trial pages and 5 control pages, 10 samples each, 1 req/s.
6. Record the SEO baseline items (§2.7) and the GSC baseline.

## 4. Release steps (authorized window only)

1. **Backend.** Deploy `library-backend` with `app/publication_recommendations.py` and the new routes. The routes are additive and read-only.
   - Verify `GET /api/library/v1/recommendations/readiness`: `state` should be `"ready"` once records are re-synced.
2. **Plugin.** Deploy the Library plugin tree from this branch. The drift gate is run against the parent commit's baseline, so the only differences are the three intended files.
   - The flags are **not** defined yet, so output stays byte-identical. Spot-check 3 trial pages with `compare` (expect PASS, no block).
3. **Re-sync.** Run a full bulk sync of published posts so records carry `publication_taxonomy`, `wordpress_noindex` and `wordpress_password_protected`.
   - Re-check readiness. Expected: `eligible_publications` ≈ 2,176 and `taxonomy_field_coverage` ≥ 0.99.
4. **Enable.** Add to `wp-config.php`:
   ```php
   define( 'SC_LIBRARY_RELATED_PUBLICATIONS', true );
   define( 'SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS', 'natural-science' );
   ```
5. **Prefill.** Repeat `wp sc-library related-publications prefill` until it reports `fetched: 0`. Then run `wp sc-library related-publications status`. Expected: `cached_posts` ≥ 190.
6. **Purge.** Purge the page cache for the 190 trial URLs only.
7. **Verify.** Run `tools/sc-discovery-prod-verify.py compare trial-before.json trial-after.json --expect-block`.
   - Expected: 190 pages with exactly one block each, 3–6 links per block, every link 200, self-canonical and indexable.
   - Expected: SEO signatures unchanged (canonical, robots, title, description, OG/Twitter, JSON-LD).
8. **Measure.** Take TTFB for the 5 trial pages against the 5 controls.
9. **Log.** Check the PHP error_log for new `sc-library` lines (expected 0).

## 5. Monitoring (14 days minimum)

| Signal | Cadence | Threshold |
|---|---|---|
| `compare --expect-block` on all 190 trial pages | +1 h, +24 h, then daily for 3 days, then weekly | 0 failures |
| Destination probe (212 URLs) | daily for 3 days, then weekly | 0 failures |
| PHP error_log lines mentioning the Library plugin (daily diff) | daily | 0 new warnings or fatals |
| Googlebot hits and status on trial and destination URLs (daily access log) | daily | no 5xx outside the hh:01 host pattern |
| 404 or 410 responses whose referrer is a trial page | daily | 0 |
| TTFB, 5 trial pages vs 5 controls | daily for 3 days, then weekly | p50 delta ≤ 50 ms (target ≤ 15 ms) |
| Availability monitor (Track A) | existing daily | no ALERT attributable to R1 |
| GSC Pages trend (indexed, crawled-not-indexed) + URL Inspection on 10 sampled URLs | weekly | no adverse change attributable to R1 |

Engagement is **not** measured in R1. The site has no consent layer, and the block carries no tracking.

## 6. Rollback

**Triggers (any one):**
- a Googlebot 5xx on a trial or destination URL outside the hh:01 host pattern;
- a block link resolving to 404, 410 or 3xx;
- new PHP warnings or fatals from the Library plugin;
- an availability ALERT attributable to R1;
- a TTFB p50 regression above 50 ms on trial pages;
- any change to an SEO signature.

**Procedure:**
1. Remove the two constants from `wp-config.php` (or set the master switch to `false`). The block stops rendering immediately.
2. Run `wp sc-library related-publications purge`. This deletes the cached candidate lists and the scheduled prefill.
3. Purge the page cache for the 190 trial URLs.
4. Run `compare trial-before.json rollback.json`, without `--expect-block`. Expected: PASS, with no block on any page.
5. Optional: restore the previous plugin tree from backup. The backend routes are additive and may stay.

## 7. Acceptance criteria (end of trial)

| Area | Criterion |
|---|---|
| Coverage | ≥ 98% of the 190 trial pages show a block (expected 100%) |
| SEO | 100% of SEO signatures unchanged; no adverse GSC change attributable to R1 |
| Links | 0 broken, redirected or non-canonical block links |
| Explanation accuracy | 100% (every reason is re-verified at render; sampled manual review of 30 blocks) |
| Relevance | Owner review of 30 stratified blocks: ≥ 80% of items rated relevant, 0 rated misleading |
| Diversity | Mean distinct series per block ≥ 2 (local: 2.57) |
| Performance | TTFB p50 delta ≤ 15 ms (hard limit 50 ms); query delta ≤ 10 per page |
| Stability | 0 new PHP warnings or fatals; no R1-attributable availability alerts |
| Accessibility | Screen-reader (VoiceOver) pass on the production theme; keyboard focus visible; contrast AA |

After acceptance, the owner may widen `SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS`, one field per window.

## 8. Known coordination items

- The SEO workstream holds article corrections that edit `post_content` on 44 trial posts. These don't conflict functionally, because R1 appends at render time. They must still release in a separate window. If they release, purge those pages and re-run `compare`.
- Other held SEO packages (archive H1 widget, support-guide H1, page link fixes, feed robots header, a post restore) don't overlap the trial pages; they only need serializing.
- The Library subdomain's soft-404 behavior was handed to the owner as a separate workstream.
