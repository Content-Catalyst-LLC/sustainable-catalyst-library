# SC-DISCOVERY-01 · R3: unified research discovery (resource types)

Status: **feature branch, locally verified, not deployed.** Off by default. Stacked on R2 (#29), which is stacked on R1 (#28).
Backend `publication_recommendations.py` (resource types) and `research_hub_source.py` (new) ·
WordPress `SC_Library_Publication_Recommendations` (resource rendering and revalidation).

R3 lets the existing related-publications capability recommend other kinds of research resources:
- the institutional **foundation documents**;
- **Research Hub articles**;
- **published, verified knowledge-base guides and research protocols**.

It adds **no new index, store or engine**. The resources are ordinary records in the one Library catalogue, scored by the one R1 core and shown in the one R1 block.

## Owner decisions applied (2026-12-02)

| Decision | Implementation |
|---|---|
| **1. Foundation documents eligible**, as a distinct type, shown when contextually relevant, not for institutional importance | Type `foundation` (`sc_foundation_doc`, label "Foundation document").<br>Qualifies **only** on its own evidence about the article: shared distinctive text (cosine ≥ 0.15, the same bar R1 uses for a "Both discuss…" reason) or substantial shared topics.<br>Field, series and recency give it no credit; nothing is boosted for importance.<br>At most 1 per block; never seeds a list. |
| **2. Research Hub integration built now, behind flags**, with no empty sections, placeholders or nonexistent destinations | Type `research_article` (label "Research Hub article · *area*").<br>Catalogue adapter, contract validation, eligibility rules, identifiers and routing are tested with **synthetic fixtures** only.<br>Hub links render only for articles the Hub currently lists as released.<br>With zero released articles, nothing renders: no heading, no section, no link.<br>When the Hub publishes, the next hourly refresh picks the article up with no further development. |
| **3. Published, verified guides and protocols only** | Types `method` (label "Research protocol": KB article type `research-protocol`) and `guidance` (label "Technical guidance": `how-to`, `getting-started`, `reference`, `developer-reference`, `overview`). Troubleshooting, FAQ, known-issue and release-note articles are product support and never qualify.<br>Eligibility is the knowledge base's own governance, checked by the backend and again live in WordPress at render: lifecycle `published` (so the **96 legacy guides**, lifecycle `review`, stay out, per D5); verification state `verified` or `verified_with_limitations` **with** a verification date; not superseded; review date not passed; integrity `ready` or `review` (no error-level issues); public, indexable, not password-protected.<br>Contextual only (same bar as foundation documents), at most 1 of each per block, never seeds. |
| 4. Explorer "related" switch | Approved 2026-12-03; implemented separately as R3-B (#31, `SC-DISCOVERY-01-R3B.md`). |

## How it works

```
Library catalogue (one store)
  post (2,176) · sc_foundation_doc (13, existing WordPress sync) · research_article (Hub adapter, 0 today)
  · sc_support_article (eligible guides only, via the guide sweep; 0 qualify today)
        │
        ▼
R1 scoring core, with RESOURCE_TYPES and SC_LIBRARY_DISCOVERY_RESOURCE_TYPES (backend env; default publications only)
  1. publication list: exactly R1 (term weights from publications only, so other types never re-weight it)
  2. resource group: per enabled type, items with their own textual/topic evidence, capped per type,
     appended after the publications with resource_type + resource_label (+ research_slug/area/version)
        │  /v1/recommendations/related/{record_id}   (Hub articles can also seed: research-hub:article:<slug>)
        ▼
WordPress (SC_LIBRARY_DISCOVERY_RESOURCE_TYPES constant; default none)
  foundation:       live post state (published, public, unprotected, not noindex, live permalink and title)
  research_article: hourly copy of the Hub's released list, read in-process from the Research bridge's
                    public routes (sc-research/v1/articles[/{slug}], listed === true), URL = bridge canonical;
                    missing, stale (> 2 days) or unreadable list = no Hub links (fail closed)
  method/guidance:  live knowledge-base governance (same rule as the backend) plus live post state
  render: second list "Related research resources" (h3 + aria-labelledby), type label on every item,
          verified "Why:" line; resources never count toward the 3-publication minimum
```

The R2 manifest stays **publications-only**, keyed by WordPress post id, so R2 is unchanged.

### Knowledge-base guide sweep (WordPress)

Knowledge-base articles are **not** added to `sc_library_post_types`, because that would also put the legacy and unverified guides into the local indexer and explorer.
Instead, when `method` or `guidance` is enabled, a daily sweep (and a one-off sweep a minute after any governance or integrity change to a guide) keeps the catalogue's copy to eligible guides only:
- upserts newly eligible or edited guides through the existing bulk sync (`SC_Library_Python_Backend::run_bulk_sync`), with the governance facts in packet metadata (`support_guide`, schema `sc-library-support-guide/1.0`);
- deletes guides that stopped qualifying; a failed upsert is retried on the next sweep;
- with the flag removed, `wp sc-library related-publications guides-sync --apply` removes every catalogued guide.

`wp sc-library related-publications guides-sync` (no `--apply`) is a dry run that reports eligible guides by type and exclusions by reason. Render-time revalidation hides a guide the moment it stops qualifying, whatever the catalogue holds.

### Research Hub catalogue adapter (`app/research_hub_source.py`)

| Item | Detail |
|---|---|
| Input | The Research public contracts: the article list (`contracts/public-article.schema.json`) and the article view (`sc-research-public-article/1.0`). Public routes only. |
| Eligible | Valid slug and area slug; visibility `public-approved` when present; state `published`, `updated` or `active-research`; the article view says `listed: true`. |
| Excluded (counted) | unlisted, superseded, withdrawn (404/410), private, malformed, bad identifier, duplicate |
| Record | `record_id = research-hub:article:<slug>`<br>`source_key = research-hub`, `object_type = research_article`<br>`canonical_url = <hub page>?article=<slug>` (the bridge's own canonical)<br>area title as topic; version and revision in metadata |
| Sync | Dry run by default (`--apply` to write).<br>Upserts eligible articles and deletes Hub records that are no longer eligible.<br>**Any read failure aborts with no change**, so an outage never mass-removes records. |
| Configuration | `SC_LIBRARY_RESEARCH_HUB_SOURCE` (public articles API base) and `SC_LIBRARY_RESEARCH_HUB_PAGE` (https Hub page URL ending in `/`). Unset means `not_configured`. |

Effect beyond recommendations: once synced, Hub articles become catalogue records, so the Library's existing search and explorer can return them too. That is intended (unified discovery), but it is a public change, so the first `--apply` needs authorization.

## Verification (local stack; public data plus synthetic Hub fixtures)

| Check | Result |
|---|---|
| Default configuration vs R1, full catalogue (2,176 publications) | every related list identical; R2 manifest identical (`dev/discovery-local/compare_types.py`) |
| Foundation enabled, full catalogue | 0 publication lists reordered or displaced; a foundation document appears on **8 of 2,176** lists, every time the *Scientific Research and Reproducibility Standard* on reproducible-research articles; the Institutional Charter never appears |
| Rendered trial pages (190, Natural Science, foundation on, R2 off) | PASS: 190 blocks, everything outside block and style identical to the baseline plugin, 25 out-of-trial pages byte-identical, 213 links all 200 and published; 2 blocks show a foundation document; queries +3.4 mean (max 7), as R1 |
| Flag off, with resources still cached | resources disappear immediately; publications-only block |
| Accessibility | second list labelled by its `h3`; red type label; same focus ring; 375 px single column, no overflow in the block, link targets ≥ 41 px |
| Guides, today (KB snapshot 2026-12-02) | 351 published → 255 lifecycle `published` → 167 research-relevant types (56 protocols, 111 guidance) → 1 governance-verified → **0** also integrity `ready`/`review`. Enabling the flag today shows **no** guides. |
| Guides, what-if: all 167 treated as verified (catalogue, real text) | 0 publication lists reordered; a protocol appears on **11** of 2,176 lists and guidance on **20**. Manual review: about 26 of 31 pairings strong (e.g. dimensional analysis → *Validate dimensional analysis*; parameter sweeps → *Understand parameter sweeps*), about 5 weak shared-vocabulary matches (e.g. cryptography → provider authentication). `eval/r3-kb-whatif.json` (private). |
| PHP fixture `tests/fixture_sc_discovery_r3_resources.php` | 46/46 (18 for guides: every governance safeguard, labels, caps, live retyping, sweep dry run, upsert/remove/retry, rollback, governance-change trigger), plus earlier 28: item sanitization; Hub listing refresh (listed only, canonical URL, no invalid-slug requests, not autoloaded, outage keeps the previous copy, stale copy is empty); caps; deduplication; labels; resources never form or complete a block |
| Python `tests/test_sc_discovery_r3_resource_types.py` | 25/25 (6 for guides: only published verified research guides, off by default with R1 lists unchanged, contextual and capped with distinct labels, no seeds, type mapping, review date), plus earlier 19: registry, default equals R1, no reordering, contextual-only foundations, caps, no foundation seeds, R2 manifest publications-only, Hub adapter eligibility and exclusions, record contract (validates as the existing `RecordPacket`), strict identifiers and URLs, empty Hub, fail-closed sync, Hub seeds |

Screenshots (local theme, fallback font):

| Desktop | Mobile 375 px |
|---|---|
| ![desktop](sc-discovery-01/r3-desktop-foundation.jpg) | ![mobile](sc-discovery-01/r3-mobile-375-foundation.jpg) |

## Release (requires explicit authorization; after R1 is accepted)

1. Deploy backend and plugin with both resource flags unset (identical to R1).
2. Foundation documents:
   - set backend `SC_LIBRARY_DISCOVERY_RESOURCE_TYPES=foundation` and WordPress `define( 'SC_LIBRARY_DISCOVERY_RESOURCE_TYPES', 'foundation' );`;
   - make sure the 13 documents are synced to the catalogue (`sc_library_post_types` includes `sc_foundation_doc`, or run a bulk sync of them);
   - re-prefill;
   - purge only the affected pages (`wp sc-library related-publications show <id>` lists them).
3. Guides and protocols, once some guides qualify in the knowledge base (none do today):
   - set both flags to include `method,guidance`;
   - `wp sc-library related-publications guides-sync` (dry run), review, then `--apply`;
   - re-prefill and purge the affected pages.
4. Research Hub, when the Hub has released articles:
   - configure the adapter and run it as a dry run, then `--apply`;
   - add `research_article` to both flags;
   - run `wp sc-library related-publications hub-refresh`.

**Rollback:**
1. Remove `foundation`, `research_article`, `method` and/or `guidance` from either flag; resources disappear at once.
   For guides, then run `guides-sync --apply` to remove them from the catalogue (search).
2. Optionally, `wp sc-library related-publications purge`.

**SEO:** every new link destination must pass the R1 destination probe:
- foundation documents (`/foundation-documents/…`) and guides (`/support/guides/…`): 200, self-canonical, indexable, in a sitemap;
- Hub articles: indexable only while listed, per bridge 0.6.1.

Hub links point only at the bridge canonical of a listed article.

## Open items

- **R3-D**, related publications on Hub article pages, is a Research bridge change in another repo. The backend already supports Hub articles as seeds.
- No local end-to-end run against a running Research API: the Hub path is covered by fixtures (adapter and WordPress listing) and by the backend tests.
- Production check before enabling foundations: are the 13 documents in the production catalogue (`sc_library_post_types`)? A read-only check.
- Guides: no guide qualifies today. Each needs the knowledge base's verification (with a date) and an integrity state without error-level issues. The most common error is a missing "last verified version".
- Synced guides also appear in Library search (unified discovery). Like the first Hub sync, the first `guides-sync --apply` is a public change that needs authorization.
- Decision 4 (explorer): see R3-B (#31).
