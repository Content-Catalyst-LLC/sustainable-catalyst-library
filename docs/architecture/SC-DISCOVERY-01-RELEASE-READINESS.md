# SC-DISCOVERY-01 · R1–R3 release readiness (consolidated)

Status as of 2026-12-03. The owner has approved the Natural Science production trial **in principle**; final
deployment authorization is **outstanding**. **Nothing is merged, deployed or enabled.** No deployment before
2026-12-06 or before every SEO release condition is met. Merging, deployment, catalogue synchronization and feature
activation each need explicit owner authorization.

Companion documents: `SC-DISCOVERY-01-R1-PRODUCTION-TRIAL.md` (the trial runbook: release steps, monitoring,
rollback, acceptance), `SC-DISCOVERY-01-R1.md`, `-R2.md`, `-R3.md`, `-R3B.md`.

## 1. Pull requests and CI (checked 2026-12-03)

| PR | Branch head | Base | State | Mergeable | CI |
|---|---|---|---|---|---|
| #27 production parity + SC-SEO-STAB-01 | c9596d5 | `main` (7a54547) | open, ready for review | yes | pass |
| #28 R1 related publications | ecb4418 | #27 | draft | yes | pass |
| #29 R2 personal discovery | bc05e9b | #28 | draft | yes | pass |
| #30 R3 resource types | 477bc81 | #29 | draft (kept draft until merge order is executed) | yes | pass |
| #31 R3-B explorer | branch head | #30 | draft | yes | pass |

Each PR contains only its own commits on top of its base.

Overlaps with other open PRs, found by file comparison, don't block the sequence:

| Other PR | Shared files | How it resolves |
|---|---|---|
| #23 | one hook line (R1) and the CI workflow | one-line conflict; CI steps are additive |
| #15, #17, #21 (parked, preserved per D2) | `library-backend/app/main.py`, workflow | routes and CI steps are additive |
| #16, #20, #22 | workflow | additive CI steps |
| #3 | `main.py` | different routes; textual merge only |

## 2. Merge and deployment sequence

**Merge (each step needs authorization):**
1. #27 → `main`, then retarget #28 to `main`.
2. #28 → `main`, then retarget #29.
3. #29, then #30, then #31, each the same way.

After each merge, CI's parity step checks `release/production-baseline.sha256`. Refresh it with
`tools/production-drift-gate.sh --write` only if the merged change is intended.

**Merging is not deployment.** Production receives code in separate windows. A merged but undeployed PR changes
nothing in production.

| Window | Change | Earliest | Content deployed | Flags after the window |
|---|---|---|---|---|
| W0 | #27 deployed (repo = production) | owner authorization | plugin tree at #27 | none |
| W1 | **R1 Natural Science trial** | **2026-12-06** | backend (`publication_recommendations.py`, additive read-only routes) and the plugin at #28 | `SC_LIBRARY_RELATED_PUBLICATIONS = true`, `…_FIELDS = 'natural-science'` |
| — | trial monitoring | 14 days minimum | — | unchanged |
| W2 | R3-B explorer | ≥ 7 clean days after W1, ≥ 48 h from any change | plugin and backend at #31 | adds `SC_LIBRARY_EXPLORER_SHARED_RELATED` |
| W3+ | R1 beyond Natural Science, one field per window | after trial acceptance | — | widen `…_FIELDS` |
| separate | R2 personal discovery | after R1 acceptance and owner usability review | — | `SC_LIBRARY_PERSONAL_DISCOVERY` |
| separate | R3 foundation documents | after R1 acceptance | — | `SC_LIBRARY_DISCOVERY_RESOURCE_TYPES` (WordPress and backend) |
| separate | Knowledge-base guides | when guides qualify (0 today) and a sync is authorized | — | as above; first `guides-sync --apply` needs its own authorization |
| separate | Research Hub | when the Hub has released articles | — | as above; first `--apply` needs its own authorization |

**Deploying a later plugin tree without its flags is inert.** For example, if the plugin at #31 is deployed in W1, R2, R3 and R3-B
stay off, because each needs its own constant. The trial window deploys the #28 tree, so the code in production matches
exactly what is being trialled. This keeps attribution clean.

## 3. Feature flags (all default off; verified)

| Flag (wp-config constant unless noted) | Controls | Missing / empty means | Trial (W1) value |
|---|---|---|---|
| `SC_LIBRARY_RELATED_PUBLICATIONS` | R1 block on articles | off | `true` |
| `SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS` | which fields show the block | **no field** (fail-safe), `*` = all | `'natural-science'` |
| `SC_LIBRARY_PERSONAL_DISCOVERY` | R2 | off | undefined |
| `SC_LIBRARY_DISCOVERY_RESOURCE_TYPES` (WordPress) and backend env of the same name | R3 resources (foundation, research_article, method, guidance) | publications only | undefined / unset |
| `SC_LIBRARY_EXPLORER_SHARED_RELATED` | R3-B explorer ranking | legacy ranking | undefined |
| Knowledge-base guide sweep | runs only when `method` or `guidance` is enabled | no sweep | not enabled |

**Verification:**
- **Production today** (read-only, 2026-12-03): 0 blocks on three trial articles, and the recommendations route on the Library backend returns 404 (not deployed). This is as expected.
- **Local, exact trial configuration**, with all 2,176 articles rendered (`eval/r1-isolation-sweep.json`, private):
  - 190 / 190 Natural Science articles have exactly one block;
  - 0 / 1,986 articles in other fields have a block;
  - 0 pages render R3 resources;
  - 0 pages carry R2 markup;
  - 0 errors.
  - The Natural Science trial is **isolated from every other research field**.
- **Flag-off identity:**
  - R1: out-of-trial pages are byte-identical to the baseline plugin;
  - R3: the default configuration equals R1;
  - R3-B: 63 / 63 explorer responses are byte-identical with its flag off.

## 4. SEO release conditions and the evidence each needs

SC-SEO-04 gave conditional sign-off for R1 (2026-12-02, reconfirmed after the tokenizer fix) and for R3-B (2026-12-03).
Its status update of 2026-12-03: SC-SEO-04 is closed as an implementation project; nothing has been applied since
Dec 2, and nothing is scheduled Dec 4–20.

| # | Condition | Evidence required | Status |
|---|---|---|---|
| C1 | #27 merged and deployed first; LIB-1 unchanged afterwards | drift gate PASS against production; LIB-1 registry sha `affc6da8…` before and after | **open** (G3) |
| C2 | On or after 2026-12-06 | window date | **open** |
| C3 | Owner signed in to Google Search Console; GSC baseline captured before the window: (a) sitemap drill-down + Pages totals and reasons; (b) URL Inspection on a fixed sample of 20 (10 trial, 10 destinations, including `/experimental-physics-measurement-noise-calibration-and-inference/`); (c) Googlebot access-log baseline for all 402 URLs | SC-SEO-04 monitor run on Dec 5 or 6; file path sent to this workstream | **open: treated as unmet until SEO confirms** |
| C4 | Window 09:00–16:00 MST, never hh:00–hh:03 (origin 503s at hh:01:13–17; 8 events Nov 28–Dec 1), never 04:30–05:30 | window plan | planned |
| C5 | **Postpone** if an origin outage of ≥ 3 minutes of 502/503 (like Dec 1, 14:30:50–14:34:03 MST, unexplained) happens within 24 h before the window | availability monitor and access logs for the prior 24 h | check on the day |
| C6 | Purge only the 190 trial articles; warm-up ≤ 1 request/second | purge log | runbook §4 |
| C7 | Destination probe within 24 h before release: all 212 destinations return 200 with no redirect, are self-canonical and indexable, and are in a live sitemap | `sc-discovery-prod-verify.py capture` output, 0 problems | last run 2026-12-02: 212 / 212 PASS (to repeat) |
| C8 | One change per window, 48 h isolation both sides | change log | planned |
| C9 | Record before release: last 7 availability-monitor rows, PHP error_log line count, GSC Pages totals; note the pre-existing GSC "1 error" on post-sitemap5 and the planner fatal (`class-sc-library-planner.php:841`, registry `per_page=100`) | baseline file | on the day |
| C10 | **No held SEO package during the 14-day trial** unless the owner explicitly accepts the attribution impact. Held packages: the 11 article corrections on 44 trial posts, and B2A, B4, F1, E1, L1 (L2 advisory). If one is authorized: ±48 h from R1, purge the affected pages and re-run `verify_r1` | owner decision record | recorded; none scheduled |
| C11 | Re-run `verify_r1` on the #28 build | 190 / 190 PASS | done locally 2026-12-02 (after the tokenizer fix); repeat on the release build |
| C12 | Rollback triggers as listed in the runbook §6 | — | defined |
| R3-B (a–e) | flag off by default; noindex and current `max-age=300` caching (never longer); ≤ 2 s budget, never 5xx; runtime revalidation; 7-day p95 and error-rate report | see `SC-DISCOVERY-01-R3B.md` | met in code; release checks listed |

## 5. Compatibility with active SEO recovery work

| Item | Effect on the trial |
|---|---|
| Changes since Dec 2 | None (plugin, mu-plugin, robots.txt unchanged; `.htaccess` content byte-identical to the sealed Nov 29 copy) |
| Held packages | Held indefinitely; none in a window; C10 governs |
| Sitemaps, robots, cache, CDN | No work planned; `/wp-sitemap.xml` stays registered |
| URL changes to the 190 trial pages or 212 destinations | None expected |
| Held redirect rules targeting trial destinations | `/genetics-and-inheritance/` → `/population-genetics-mathematics-of-inheritance/` and `/energy-storage/` → `/electrochemistry-batteries-energy-storage/`. Both affected trial URLs are **targets**, not sources. They stay 200 and canonical even if the rules are released. No impact on R1 links |
| 503s on `/publications/` and category pages | not trial URLs; record in the baseline |
| Library subdomain soft-404 | owner workstream; R1 links only to main-site articles |

**Verdict: compatible, provided C3, C5 and C10 are honoured.**

## 6. Measurements

**Before the window (day of release; runbook §3):**
- drift gate;
- backups (plugin tarball; DB export with `--default-character-set=utf8mb4`);
- destination probe (212);
- SEO signatures of the 190 trial pages;
- TTFB of 5 trial and 5 control pages (10 samples each, 1 request/s);
- C9 baseline;
- C3 GSC baseline (from SEO).

**After the window (+1 h, +24 h, daily for 3 days, then weekly, for at least 14 days; runbook §5):**

| Signal | Threshold |
|---|---|
| `compare --expect-block` on 190 trial pages | 0 failures |
| Destination probe (212) | 0 failures |
| PHP error_log lines from the Library plugin | 0 new warnings or fatals |
| Googlebot status on trial and destination URLs | no 5xx outside the hh:01 pattern |
| 404/410 with a trial page as referrer | 0 |
| TTFB, trial vs control, p50 delta | ≤ 50 ms (target ≤ 15 ms) |
| Availability monitor | no alert attributable to R1 |
| GSC Pages trend + 20-URL inspection sample | no adverse change attributable to R1 |

No engagement tracking: the block carries no analytics, and the site has no consent layer (D6).

## 7. Acceptance and rollback criteria (R1 trial)

**Acceptance at end of trial**, all required:
- Coverage: ≥ 98 % of trial pages show a block (expected 100 %).
- SEO: 100 % of signatures unchanged, and no adverse GSC change.
- Links: 0 broken, redirected or non-canonical links.
- Explanation accuracy: 100 % (each reason is re-verified at render), plus a manual review of 30 blocks.
- Relevance: owner review of 30 stratified blocks, with ≥ 80 % of items rated relevant and none rated misleading.
- Diversity: mean distinct series ≥ 2.
- Performance: TTFB p50 delta ≤ 15 ms (hard limit 50 ms); query delta ≤ 10 per page.
- Stability: 0 new PHP warnings or fatals.
- Accessibility: a VoiceOver pass on the production theme.

**Rollback**, on any one trigger:
- a Googlebot 5xx on a trial or destination URL outside the hh:01 pattern;
- a block link returning 404, 410 or 3xx;
- a new Library-plugin PHP warning or fatal;
- an availability alert attributable to R1;
- TTFB p50 delta above 50 ms;
- any SEO-signature change.

**Rollback procedure:**
1. Remove the two constants.
2. Run `wp sc-library related-publications purge`.
3. Purge the 190 trial URLs.
4. Run `compare` without `--expect-block` (expect PASS, no blocks).
5. Optionally restore the previous plugin tree. The backend routes are additive and may stay.

The time to a block-free page is the purge time; there's no stored visitor data.

**Other components' rollback:**
- R3-B: remove its constant. Cached responses expire within about 15 minutes; purge `/wp-json/sc-library/v1/explorer/` if a server or edge cache holds them.
- R2: remove its constant. Device data stays on the device and can be erased by the visitor.
- R3 guides: remove the type, then run `guides-sync --apply`.

## 8. Gates (all required before W1)

| Gate | Owner of the action | Status |
|---|---|---|
| G1 SEO sign-off | SC-SEO-04 | conditional sign-off; conditions in §4 |
| G2 Production authorization for W0 and W1 | owner | **not given** |
| G3 #27 merged and deployed, drift gate PASS, LIB-1 unchanged | owner (authorization), development (execution) | open |
| G4 Production backend matches the repo (file hashes; the host has no git) | owner: read-only host inspection was not permitted from this workstream | open |
| G5 On or after Dec 6; GSC sign-in valid; GSC baseline (C3) | owner + SEO | open |
| G6 Destination probe within 24 h (C7) | development | ready |
| G7 One change per window; no held SEO package during the trial (C8, C10) | owner + SEO | planned |
| G8 No ≥ 3-minute origin outage in the prior 24 h (C5) | development, on the day | on the day |

## 9. Verdict

**Ready to schedule, not ready to deploy.** Code, tests, CI, isolation, flags and rollback are complete and
verified. The trial is isolated to Natural Science, and every other component stays separately controlled and off.

The first possible window is **2026-12-06**. It needs:
- G2: owner authorization;
- G3: #27 merged and deployed;
- G4: backend host check;
- G5: the GSC baseline from SEO;
- G8: a clean 24 hours beforehand.
