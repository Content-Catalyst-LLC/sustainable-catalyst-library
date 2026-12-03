# SC-DISCOVERY-01 R5.1: reference extraction, citation graph, shared-reference analysis

Status: **local prototype, draft.** Nothing here is deployed or exposed publicly. Production deployment needs
explicit owner authorization. Gap candidates (D3) and Workspace consumption are later phases and are not in
this change.

## Owner decisions this implements

| Decision | How it is met |
|---|---|
| D1: extract references from publication HTML, structured metadata, bibliographies, internal links and DOIs; separate scientific citations from navigational or contextual links; manually validate a stratified sample of 50 before scaling; measure precision, recall, DOI resolution, duplicates and provenance; keep the original evidence | `references.py` classifies every entry by its section (citation, further_reading, navigational, contextual, non_reference). Every edge keeps the page, section, ordinal, exact text, SHA-256, line, hrefs, DOIs and resolution method. Validation results are below. |
| D2: shared analysis code for Library and Workspace, with no separate graph, catalogue or engine | One pure-stdlib package (`packages/sc-research-analysis`) that both products import. It builds its graph from published pages only; private Workspace context is never an input. |
| D4: external DOI nodes | DOIs are normalised and deduplicated (`identifiers.normalize_doi`). External nodes carry `external: true` and are never shown as Sustainable Catalyst works. Edges are directed (citing → cited). No public pages are created for external nodes. No external metadata API is called by the pipeline. |

## Package layout

```
packages/sc-research-analysis/
  sc_research_analysis/identifiers.py   DOI and URL normalisation
  sc_research_analysis/references.py    HTML → classified entries with provenance (sc-reference-extractor/1.0)
  sc_research_analysis/graph.py         entries → citation graph (sc-research-citation-graph/1.0)
  sc_research_analysis/analysis.py      coupling, co-citation, interdisciplinary pairs
  tests/                                12 unit tests (CI: .github/workflows/sc-research-analysis.yml)
tools/sc-r5-citations.py                corpus run: manifest + local HTML → graph and analyses (no network)
tools/sc-r5-validate.py                 stratified sample, review sheets, scoring
```

## Method

**Extraction.** Only the article body (`entry-content`) is read. Site chrome inside the body is skipped: the R1
related-publications block, back-to-top links, series strips, pillar gateways, repository cards and sharing
widgets. An `h2` always starts a new section. Entries under a bibliography heading are `citation`; under
"Further Reading" they are `further_reading`; under "Related Reading" or contents headings they are
`navigational`; links and bare DOIs in prose are `contextual`. A line in a bibliography that is clearly not a
reference (a lead-in ending in ":", "Back to top", fewer than two words, and no DOI) becomes `non_reference`.

**Graph.** The target of each entry is resolved in order: DOI (mapped to the internal node when the DOI belongs to
a Library publication), internal publication link, external URL, then the normalised text. Two rules keep
identity honest:
- A URL is used as identity only when it is specific. A site root (`https://routledge.com/`), or a link shared by
  several different entries on one page (`normlex.ilo.org` for two conventions), stays as evidence and the entry
  falls back to its text.
- An internal link counts as a citation only when the entry has a bibliographic date (a year or "n.d."). Series
  notes such as "Series position: this article follows …" are not citations.

`cites` (bibliography) and `recommends` (further reading) are separate relations. Navigational and contextual
links never become edges. Duplicate entries for the same target merge into one edge with all their evidence.

**Analysis.**
- Bibliographic coupling (Kessler): two publications that cite the same works, with Salton cosine.
- Co-citation (Small): two works cited together.
- Cross-field pairs and a field-pair matrix.

References cited by more than 50 publications are skipped as hubs and listed.

## Validation (D1)

Stratified sample: 50 publications across all 14 research fields, at least 2 per field and the rest in proportion,
seed 20261203. Each sheet holds two views of every bibliography section: an independent regex cut (no code shared
with the extractor), and the extractor's output. Every extracted citation and every raw item the extractor did not
produce was read.

| Measure | Result |
|---|---|
| Extracted citation entries | 686 |
| Precision (genuine bibliographic references) | 1.000 (0 false) |
| Recall (raw references not extracted) | 1.000 (0 missed; all 103 unmatched raw items were navigation: back to top, previous/next article, article and parent maps, series start) |
| DOI capture (DOIs in raw sections found by the extractor) | 1.000, 0 extra |
| DOI resolution (doi.org handle API, 46 distinct DOIs) | 46/46 registered |
| Wrong target type | 0 |
| Entries with complete provenance | 1.000 |
| Same-link entries on one page | 4; all are distinct works sharing a generic link (now handled by the identity rule above) |

Precision and recall were 1.000 in every field. **The review was done by Claude and is self-reviewed under the
single-operator model; owner review is pending.** The sample is small, so a 0-error result bounds the true error
rate only loosely (95% upper bound ≈ 0.4% per entry for 686 entries).

### Held-out check (2026-12-03)

The rules above were tuned while reviewing the 50-page sample, so its 1.000 scores are **development-set scores**
and overstate how well the extractor generalises. A second stratified sample (seed 20261204, 49 pages; the one page
shared with the first sample removed) was checked without changing any rule first.

Method: automatic agreement between the independent regex view and the extractor by normalised text, with every
disagreement read by hand; plus a precision screen in which every extracted entry with no year, "n.d." or DOI was
read by hand. This is lighter than the item-by-item reading of the development sample.

| Measure | Result |
|---|---|
| Raw items / extracted entries | 1,274 / 1,139 (citation 658, further reading 481) |
| Raw items not extracted | 135, all navigation (back to top, previous/next, article and project maps); 0 references |
| Extracted entries with no raw counterpart | 0 |
| Precision screen | 19 flagged, 0 false (undated agency pages, classical works dated BCE) |
| DOI capture | 42/43 before the fix, **43/43 after** |

**Defect found:** a SICI DOI inside a percent-encoded doi.org link (`…10:1%3C61::AID-PER246%3E3.0.CO;2-D`) was
cut at `%3C`. `dois_in` now accepts `<` and `>` in visible text and decoded links (`DOI_PATTERN`, which the
validator applies to raw HTML, still excludes them). A regression test was added, and the development-sample sheets
are byte-identical after the fix. Also self-reviewed; owner review pending. Raw data:
`r5-data/holdout-sheet/`, `r5-data/holdout-score.json` (private).

## Shared-reference methods assessment (2026-12-03)

`tools/sc-r5-methods.py` compares four measures on the corpus graph, using identified references only (DOI,
internal, URL) and the same hub cut (works cited by more than 50 publications):

| Measure | Definition |
|---|---|
| raw | number of shared references (Kessler coupling strength) |
| Jaccard | shared / union |
| Salton | shared / √(\|A\| · \|B\|) (cosine) |
| IDF | Σ log(N / citers) over shared references (rare shared references count more) |

| Finding | Value |
|---|---|
| Pairs resting on exactly one shared reference | 15,049 of 22,193 (68%) |
| Same nearest neighbour, raw vs IDF / Jaccard / Salton | 99.9% / 95.3% / 93.2% |
| Same nearest neighbour, Salton vs IDF | 81.9% (the largest disagreement) |
| Nearest neighbour in the **same series** | 78–79% for every measure |
| Nearest neighbour in the same field, other series | 6–7% |
| Nearest neighbour in **another field** | 14–15% |

Interpretation and recommendation (for the owner; nothing is built from this):

- The measure matters less than the threshold. Most pairs rest on a single shared reference, which is weak
  evidence of anything; any display should require **at least 2 shared references** and show the count.
- Coupling mostly rediscovers series structure, which R1 already uses. Its discovery value is in the
  cross-series and cross-field minority. Report within-series and cross-series pairs separately rather than mixing
  them in one ranked list.
- Use **Salton** for ranking (it does not favour long bibliographies), with the raw count shown beside it. IDF
  behaves almost exactly like raw on this corpus, so it adds little.
- The five hub works (cited by 51–87 publications, e.g. planetary boundaries, *Thinking in Systems*) are excluded
  from coupling. They are better shown as **foundational works** per field than as links between publications.
- None of these measures says that two publications agree, reach the same conclusions, or support each other.
  Shared citations show documented overlap only, and must be labelled that way.

## Corpus run (2,176 publications, local HTML, about 17 s)

| | |
|---|---|
| Citation entries | 26,198 (further reading 21,378; navigational 21,079; contextual 10,428; non-reference 7) |
| Nodes | DOI 1,547 · URL 10,105 · text 7,706 · internal 2,176 |
| `cites` edges by target | URL 15,295 · text 8,098 · DOI 2,783 · internal 0 |
| URLs kept as evidence, not identity | 5,783 |
| Coupling pairs | 22,193 (7,144 with ≥ 2 shared, 3,605 with ≥ 3); 7,080 cross-field; 5 hubs skipped |
| Co-citation pairs | 7,975 |
| Publications with at least one coupling | 1,799 |
| DOIs cited by ≥ 2 publications | 402 of 1,490 |

Library articles cite external literature, not each other: no internal citation survived the bibliographic-form
rule. Relationships between publications therefore come from shared references (coupling), not direct citation.

## Limitations

- The same work under different identifiers is not merged (for example a DOI in one article and plain text in
  another). Merging by similarity would risk false identity and is deliberately not done.
- Text nodes dedupe only on identical normalised text, so formatting differences split a work.
- URL identity depends on how the author linked the work; publisher landing pages and catalogue pages of the
  same book are different nodes.
- The validation is a self-review of 50 development pages and a lighter held-out check of 49 pages; owner validation
  is pending.
- Coupling strength reflects citation habits (for example series that reuse one bibliography), not only topical
  closeness.

## Licensing and external services

- The pipeline reads only Sustainable Catalyst's own published pages. It calls no external API.
- The one external check (DOI registration) is a validation step: 1 request per second to the doi.org handle API
  with a generic User-Agent. It is not part of the pipeline.
- Bibliographic text stored on external nodes is the citing article's own reference text. No third-party
  metadata (Crossref, OpenAlex, publisher records) is copied. Any future enrichment must respect each source's
  licence and rate limits, and must not use paid services without approval.
- No public, indexable page is generated for any external node.

## Next phases (not in this change)

- R5.2: Workspace reads the shared package for project-level shared-reference views. Private project context stays
  in Workspace and never enters the public graph.
- R5.3: evidence mapping and topic clustering.
- R5.4: gap candidates in Workspace only. Each one separates gaps in Sustainable Catalyst's coverage from gaps in
  the wider literature, and states its evidence, method, limitations and uncertainty.
