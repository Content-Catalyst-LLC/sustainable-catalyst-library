# SC-DISCOVERY-01 · R2 — Personal research discovery on Publications

Status: **feature branch, locally verified, not deployed.** Off by default. Stacked on R1.
Flag `SC_LIBRARY_PERSONAL_DISCOVERY` · class `SC_Library_Personal_Discovery` 1.0.0 ·
manifest contract `sc-library-discovery-manifest/1.0` · browser state `sc-discovery/v1`.

R2 adds an optional "Your research discovery" section to the Publications page, directly below
the existing "What would you like to understand?" interest entry. It has four panels:

| Panel | What it shows | Why line (example) |
|---|---|---|
| Recommended for you | R1 related scores summed over the reader's recent reads (decay 0.8 per step), nudged ×1.3 toward chosen interests. Variety comes first (at most 2 per series), then any remaining slots are filled. | "Because you read 'Soil Chemistry…': Same series: Chemistry · In your interests" |
| Related to your recent reading | The R1 related lists of the latest 1–3 reads, in R1 order | "Because you read 'Numerical Methods in Physics': Similar subject matter · Shares topics: numerical methods" |
| In your research interests | Publications in the chosen fields and series, newest first, alternating between interests | "In your interests: Chemistry · Published 2026-04" |
| Explore adjacent topics | Series that the R1 graph links to most from the reader's areas. Each shows a starting publication and an "Add to my interests" button. | "Often connected to Chemistry (22 related links)" |

Each panel skips what an earlier panel already shows.

## Decisions applied

| Requirement | Implementation |
|---|---|
| Reuse R1; no second engine | The only scoring source is the R1 backend manifest (the same related lists, scores and reason codes). The browser only sums and filters those lists; it computes no new similarity. |
| Opt-in | Nothing is stored and no manifest is requested until the reader presses "Turn on personalized discovery". |
| Device-local | Interests and reading history (up to 20 publication ids) live in `localStorage['sc-discovery/v1']`. |
| Nothing leaves the device | One parameterless GET for the shared manifest, sent with `credentials: 'omit'`. No cookies, beacons, analytics or other requests. CI enforces this with a static check. |
| Preference management and reset | Interest editor (fields and series), "Pause reading history", "Clear reading history", "Turn off and erase" (removes the key). |
| Explanations | Every item carries a "Why:" line built from verified reason codes and live taxonomy. |
| Catalogue stays comprehensive and crawlable | The section is server-rendered `hidden` and holds no links until the reader opts in. Fields, Article Maps, the directory and every existing link are unchanged. With the flag off, the page is byte-identical. |
| Design language | Same structure and tokens as `.sc-pubintent`: dark top rule, red uppercase eyebrow, 1 px hairline grid, red focus ring. |
| Future Workspace sign-in | The state object (`interests`, `recent`) is self-contained and versioned. A signed-in Workspace profile can supply the same object later; no server-side behavioral profile exists in this release. |

## Architecture

```
Library backend  GET /v1/recommendations/manifest   (R1; same for everyone)
      │  hourly WP-Cron (never on a page request)
      ▼
SC_Library_Personal_Discovery::build()   revalidates against live WordPress:
      published · not password-protected · not noindex · live permalink (as a path) · live title
      field/series from categories · tags from live tags · every reason code re-checked
      → option sc_library_discovery_manifest_v1 (not autoloaded) + small autoloaded status option
      ▼
GET /wp-json/sc-library-discovery/v1/manifest   public, no parameters, ETag/304,
      Cache-Control public 1 h + SWR 1 d, X-Robots-Tag noindex
      (its own namespace, so the shared sc-library/v1 header policy, which forces no-store, does not apply)
      ▼
Publications page (template hook sc_library_publications_after_interest_entry)
      hidden <section> + assets/js/sc-library-personal-discovery.js + .css
Articles: a small inline recorder that adds the post id to local history, only if the reader opted in
```

## Verification (local stack, public data)

| Check | Result |
|---|---|
| Flags off: /publications/, home, 3 articles, feeds, sitemap identical to baseline | IDENTICAL |
| R2 on: /publications/ difference | hidden 556-byte section (0 links), one stylesheet, one script + config; canonical unchanged |
| R2 on: article difference | inline recorder script (about 400 bytes); no visible change |
| Manifest | 2,176 publications, 0 dropped, 2,174 with related lists; 816 KB raw / 233 KB gzip; about 80 ms to serve; ETag 304 works; no cookies |
| Publications page cost | TTFB p50 +1.6 ms (30 alternating samples); queries unchanged (169) |
| Before opt-in | no manifest request, nothing stored |
| Opt-in, interests, reading, panels | 4 panels, 6 distinct items each, every item explained |
| Controls | pause, resume, clear and erase verified; after erase, reading an article stores nothing |
| Keyboard | Tab reaches the opt-in button; Enter opts in; focus moves to the first panel heading; visible 3 px focus ring |
| Mobile 375 px | single column, no overflow, no tap target under 36 px |
| Console | no errors |
| Tests | JS core 11/11 (`node --test tests/js/sc-discovery-personal.test.js`); PHP manifest revalidation fixture 12/12; R1 suites, fix09, stab01, parity, 7.0 validation pass |

### Catalogue, field navigation and knowledge graph unaffected (R1 and R2 both on)

Byte-identical to the baseline plugin:
- `/category/natural-science/` and `/category/natural-science/chemistry/` (field and series archives)
- `/knowledge-libraries/`
- `wp-sitemap.xml`
- `sc-library/v1/publications-research-graph/{id}` and `?q=` (real data)
- `sustainable-catalyst/v1/library/graph`, `/schema` and `/diagnostics` (the local graph is empty, as production's nearly is, so this shows the routes are untouched rather than exercising graph content)
- `sc-library/v1/home-publication-landscape/{graph,regions}`
- `sc-library/v1/knowledge-graph-evidence/catalog`

On `/publications/` the only additions are the hidden section and its two assets. The field index, the "Browse all fields and Article Maps" directory, the field spotlights and every existing link are unchanged.

### Anonymous visitors

A visitor who never opts in, and every crawler, sees the full public Publications page:
- With JavaScript, the opt-in card appears and there is no network request.
- Without JavaScript, the section stays hidden.

### Screenshots (local stack, public data)

Desktop, opted in, after choosing an interest and reading two publications:

![R2 personal discovery, desktop](sc-discovery-01/r2-desktop.jpg)

Mobile, 375 px:

![R2 personal discovery, mobile 375 px](sc-discovery-01/r2-mobile-375.jpg)

## Release (requires explicit authorization; after R1 is accepted)

1. R1 is live and accepted. Deploy this plugin tree; the flag stays undefined, so output is byte-identical.
2. Add `define( 'SC_LIBRARY_PERSONAL_DISCOVERY', true );`, then run `wp sc-library discovery refresh` and `wp sc-library discovery status` (expect about 2,176 publications).
3. Purge the page cache for `/publications/` only. Article pages gain the recorder after their next cache refresh. Purging them is optional; SEO coordination rules apply.
4. Verify: `/publications/` diff against the pre-release capture is only the hidden section and assets; the manifest returns 200 with public caching.

**Rollback:**
1. Remove the flag. The section, assets and recorder stop at once.
2. Run `wp sc-library discovery purge`.
3. Purge the `/publications/` cache.

Readers' localStorage stays until they clear it, and it does nothing without the script.

**Acceptance proposal:**
- no change to the crawlable catalogue (byte check without the section);
- manifest 0 errors for 7 days;
- no PHP warnings;
- Publications TTFB delta ≤ 15 ms;
- owner usability review of the four panels;
- screen-reader pass.

There is no engagement measurement unless a consent mechanism exists.

## Open points

- Manifest size: 233 KB gzip, downloaded only after opt-in and cached for an hour. Can be reduced later by shortening titles or capping each related list at 6.
- Production `/publications/` uses the Field Spotlights stack (`templates/field-spotlights.php`), where the hook is placed. Confirm no held SEO change edits this template before release.
- Reading-history scope: every article page records, not only trial fields. That is intentional (device-local and opt-in), but it adds the recorder to all article pages when R2 is enabled. Serialize the release with SEO.
