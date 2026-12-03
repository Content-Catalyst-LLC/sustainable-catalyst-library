# SC-DISCOVERY-01 · R1–R3 dependency, merge sequence and production readiness

Status as of 2026-12-03. **Nothing is merged, deployed or enabled.** Merging, deployment, live catalogue synchronization and production feature activation each need explicit owner authorization.

## 1. The stack

| PR | Branch (head) | Base | What | Flag (default off) | CI |
|---|---|---|---|---|---|
| #27 | `fix/sc-seo-stab-01-production-parity` | `main` | Production parity + SC-SEO-STAB-01 fixes, drift gate | n/a (already live in production; repo catch-up) | pass |
| #28 R1 | `feature/sc-discovery-01-r1-related` (ecb4418) | #27 | Explained related publications on articles; one-field trial | `SC_LIBRARY_RELATED_PUBLICATIONS`, `…_FIELDS` | pass |
| #29 R2 | `feature/sc-discovery-01-r2-personal-discovery` (bc05e9b) | #28 | Opt-in, device-local personal discovery on Publications | `SC_LIBRARY_PERSONAL_DISCOVERY` | pass |
| #30 R3 | `feature/sc-discovery-01-r3-unified-types` (477bc81) | #29 | Resource types: foundation documents, Research Hub, verified KB guides | `SC_LIBRARY_DISCOVERY_RESOURCE_TYPES` (WordPress and backend) | pass |
| #31 R3-B | `feature/sc-discovery-01-r3b-explorer` (head of branch) | #30 | Explorer "Related" from the shared engine | `SC_LIBRARY_EXPLORER_SHARED_RELATED` | pass |

Each PR contains only its own commits on top of its base. Every flag defaults to off, and with all flags off the site is byte-identical to its base (verified per PR).

### Merge sequence

1. **#27** into `main`. Retarget #28 to `main`.
2. **#28** (R1). Retarget #29.
3. **#29** (R2). Retarget #30.
4. **#30** (R3). Retarget #31.
5. **#31** (R3-B).

Merge in this order only. Retargeting before the base is merged would show the base's commits in the later PR. Deleting a merged base branch makes GitHub retarget the next PR automatically. After each merge, refresh `release/production-baseline.sha256` with `tools/production-drift-gate.sh --write` if CI's parity step reports a difference.

### Overlap with other open PRs (from file comparison, 2026-12-03)

| Other PR | Shared files | Nature |
|---|---|---|
| #23 | field-spotlights hook line (R1); `library-plugin-checks.yml` | one-line conflict; CI steps additive |
| #15, #17, #21 (parked SEO-03 stack, D2: preserve) | `library-backend/app/main.py`; workflow | routes additive; #16's helper must be called inside `packet_metadata()` if that stack is revived |
| #16, #20, #22 | workflow | additive CI steps |
| #3 | `library-backend/app/main.py` | different routes; textual merge only |
| #27 | workflow; `release/production-baseline.sha256` | resolved by the sequence (baseline refreshed per merge) |

None of these overlaps block the sequence. Whichever PR lands second resolves the conflict, adding both sides' CI steps and routes.

## 2. Release sequence (one change per window)

Merging is not deployment. Each release below is its own authorized window. SC-SEO-04 window rules apply to every window:
- 09:00–16:00 MST;
- never hh:00–03 or 04:30–05:30;
- no other production change within 48 h either side.

| # | Release | Earliest | Preconditions |
|---|---|---|---|
| W0 | #27 deployed (repo = production) | after owner authorization | drift gate PASS; LIB-1 registry sha unchanged |
| W1 | **R1 trial**: backend + plugin; flag on for Natural Science only | **2026-12-06** (SEO day-7 review) | G1–G7 (below) |
| — | R1 trial monitoring | 14 days minimum | acceptance criteria in the R1 trial document §7 |
| W2 | **R3-B** explorer flag | ≥ 7 clean days after W1 and ≥ 48 h from any other change | SEO R3-B conditions; destination probe within 24 h |
| W3 | R1 beyond Natural Science | after R1 trial acceptance | owner decision; new destination probe |
| W4 | **R2** personal discovery | after R1 acceptance | owner usability review; VoiceOver pass |
| W5 | R3 foundation documents | after R1 acceptance | 13 documents confirmed in the production catalogue; `/foundation-documents/` probe |
| — | R3 Research Hub | when the Hub has released articles | separate authorization for the first `--apply` sync |
| — | R3 knowledge-base guides | when guides qualify (0 today) | separate authorization for the first `guides-sync --apply`; eligibility rules are not relaxed |

SEO preference (2026-12-03): R1 first, measured alone. R3-B after R1's first 7 clean days.

## 3. Readiness by component

| Component | Code | Local evidence | SEO | Production readiness |
|---|---|---|---|---|
| R1 | complete | 190/190 trial pages PASS; 212 links 200; destinations identical to the SEO probe; explanations 0 fragments | conditional sign-off (stands after the tokenizer fix) | **Not yet**: G2, G3, G4, G5 open |
| R2 | complete | opt-in, device-only, clear/disable verified; Publications page unchanged for anonymous visitors | n/a (no crawlable change) | Not yet: waits for R1 acceptance and owner usability review |
| R3 foundation | complete | default equals R1; 8 of 2,176 lists; 190-page render PASS | to be probed at release | Not yet: after R1; catalogue check |
| R3 Hub | complete (synthetic fixtures) | fail-closed adapter and listing | indexable only while listed (bridge 0.6.1) | Dormant: 0 public Hub articles |
| R3 guides | complete | 0 guides qualify today; what-if relevance reviewed | to be probed at release | Dormant: needs verified guides + sync authorization |
| R3-B | complete | see `SC-DISCOVERY-01-R3B.md`; flag-off byte-identical; 26,870 explanations verified | conditional sign-off (all conditions met in code; release checks listed) | Not yet: after R1 + 7 days |

## 4. Gates and open items

| Gate | Needed for | Owner of the action | Status |
|---|---|---|---|
| G1 SEO sign-off | R1 | SC-SEO-04 | conditional sign-off (2026-12-02), reconfirmed 2026-12-03 |
| G2 production authorization | every release | owner | not given |
| G3 #27 merged and deployed | R1 | owner | open |
| G4 production backend matches repo (file hashes; the host has no git) | R1 (backend deploy) | owner: read-only host inspection was not permitted from this session | open |
| G5 not before 2026-12-06; Search Console re-sign-in; GSC baseline | R1 | owner + SEO | pending |
| G6 destination probe within 24 h | each release with new link targets | development | ready to run |
| G7 separate windows; 44 held SEO article corrections not in the trial window | each release | owner + SEO | planned |
| VoiceOver pass on the production theme | R1 (at trial), R2 | development + owner | not done |
| Owner review of R3-B quality changes (shorter lists; less field-crossing in five small humanities fields) | R3-B | owner | open |

### Production observations to carry into every release baseline (not caused by SC-DISCOVERY-01)

- `class-sc-library-planner.php:841` fatal on `…/library/registry?per_page=100` (HTTP 500 since Dec 2, reported by SC-SEO-04). The file is unchanged since Oct 7.
- The legacy explorer ranking, search and bootstrap can return password-protected posts, because the catalogue sync marks every published post public. The shared engine excludes them. A catalogue fix needs its own scope.
- `library_edges` is empty in production (0 documented relationships).
- The production backend returns 404 for `/api/library/v1/recommendations/*`. That's expected until the R1 backend is deployed.
- Library subdomain soft-404 (handed to the owner by SEO): no links to `library.` paths.

## 5. Rollback (every component)

Unset the component's flag; the next request uses the previous behaviour. Nothing is stored server-side for visitors.
- **R3-B:** cached explorer responses expire within ~15 minutes; purge `/wp-json/sc-library/v1/explorer/` if a server or edge page cache holds them.
- **R1:** additionally `wp sc-library related-publications purge`, then purge only the trial URLs.
- **R2:** device data stays on the device. Turning the flag off removes the UI; the page's "erase" control and clearing site data remove it.
- **R3 guides:** with the flag removed, `guides-sync --apply` also removes guides from the catalogue.
- **Code rollback:** redeploy the previous plugin and backend build (the R1 trial document §6).

## 6. Verdict

**Not ready for production today.** All code is complete, tested locally and in CI, and off by default. The first release (R1 trial, Natural Science) can be scheduled for **2026-12-06 at the earliest**, once:
- the owner authorizes it (G2);
- #27 is merged and deployed (G3);
- the backend host inspection is done (G4);
- the Search Console baseline is captured (G5).

Every later component follows the sequence in §2, each in its own authorized window.
