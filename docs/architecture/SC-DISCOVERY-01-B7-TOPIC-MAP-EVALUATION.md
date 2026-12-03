# SC-DISCOVERY-01 B7: topic-map evaluation

Status: **branch development, draft.** The method is unchanged. Results are descriptive.

## What was added (reuse first)

- **`sc_library_analysis.topic_map_evaluation`**, the genuinely missing measures (no implementation existed in any
  repository):
  - NMI, arithmetic-mean normalisation;
  - ARI (Hubert and Arabie);
  - cluster purity;
  - imbalance: largest share, singletons, effective number of clusters;
  - pair analysis: within-label versus cross-label pairs;
  - coverage: unlabelled items are counted, not guessed;
  - partition comparison.
- **Checked against scikit-learn** as an independent oracle on 200 random partitions: NMI and ARI agree to within
  1e-9. scikit-learn is a test-only dependency; the package stays standard-library only.
- **Topic map evaluated as it exists**: the existing corpus-map builder and `_multi_publication_analysis` (union-find
  regions) are used as they are. The only change is that the co-occurrence threshold became an optional parameter,
  **default 2**, so behaviour is unchanged. A test reproduces the builder's partition exactly at the default.
- **Core output**: results become Platform Core `EvaluationMetricDefinition` and `EvaluationMetricResult` objects,
  with direction `informational`, validated against Core's models at `59b8444`.
  - Core's evaluation run and benchmark result require an AI model version, and a topic map is not an AI model, so
    those objects are not produced.
  - Run provenance is the M1 provider result envelope (finding F-8).
- **Publication-level assignment**: regions partition topics. A publication is assigned to the region holding most of
  its topics, with ties going to the larger region. The share of publications spanning several regions is reported
  alongside, because it measures how ambiguous that assignment is.

## Evaluation

The existing builder was run on a disposable PostgreSQL holding the 2,176-page local corpus, using WordPress tags as
topics. There were no embeddings and no production data.

**Limits of this run:**
- The builder analyses at most 1,000 publications, so three samples were evaluated.
- Production records may also carry topics and accepted concepts that the local corpus lacks.

**Reference classifications** (editorial, not ground truth):
- field: 9–13 classes per sample;
- series: 51–140 classes per sample.

| Sample (1,000 publications) | Regions (publications in a region) | Largest region | Spanning several regions | Untagged | Field NMI / ARI / purity | Series NMI / ARI / purity |
|---|---|---|---|---|---|---|
| A: first 1,000 | 115 | 73% | 823 | 33 | 0.41 / 0.10 / 0.46 | 0.48 / 0.04 / 0.29 |
| B: next 1,000 | 122 | 76% | 908 | 8 | 0.41 / 0.20 / 0.55 | 0.37 / 0.04 / 0.33 |
| C: last 1,000 (overlaps B) | 105 | 79% | 906 | 8 | 0.40 / 0.20 / 0.58 | 0.33 / 0.02 / 0.34 |

**References for scale:**
- Randomly shuffled regions (sample A, series): NMI 0.24, ARI 0.00, purity 0.17. NMI is inflated by the many small
  clusters, so ARI is the more informative measure here.
- Series against field: NMI 0.70, ARI 0.27, purity 1.00, because series nest in fields.

### Findings
1. **Reproducible:** two builds of each sample gave identical regions.
2. **One giant component dominates.** At the default threshold, 73–79% of publications fall in one region. Most of the
   other regions are single topics: 2,278 regions for 2,815 topics in sample A. Effective cluster count is 3.9–4.8.
   Purity and NMI look moderate; ARI shows the partition barely reproduces series (0.02–0.04) and only weakly
   reproduces field (0.10–0.20).
3. **Within versus across series.**
   - Only 5–8% of co-clustered publication pairs share a series (pair precision), and 19–37% share a field.
   - 72–87% of same-series pairs are co-clustered (pair recall).
   - So regions are overwhelmingly cross-series. That is mostly the giant component, not distinct interdisciplinary
     regions.
4. **Very sensitive to the threshold** (sample A):

| min co-occurrence evidence | Regions | Largest share | Effective clusters | Series NMI / ARI | Field ARI | ARI vs default |
|---|---|---|---|---|---|---|
| 1 | 52 | 94% | 1.5 | 0.17 / 0.01 | 0.02 | 0.26 |
| **2 (default)** | 2,278 | 73% | 4.8 | 0.48 / 0.04 | 0.10 | — |
| 3 | 2,581 | 63% | 8.9 | 0.57 / 0.05 | 0.12 | 0.71 |
| 4 | 2,686 | 48% | 17.0 | 0.67 / 0.11 | 0.20 | 0.42 |
| 6 | 2,748 | 41% | 24.3 | 0.69 / 0.14 | 0.21 | 0.31 |
| 10 | 2,783 | 13% | 51.9 | 0.77 / 0.40 | 0.21 | 0.08 |

### Interpretation and decision needed
Agreement with field and series is descriptive. A map that disagrees with editorial structure is not wrong for that
reason.

The evaluation does show two properties of the current method that matter for anyone reading the maps:
- a giant component at the default threshold;
- strong dependence on one fixed parameter.

Changing the default threshold, adding a minimum region size, or using another community algorithm is a
**substantive scientific-method change**. None was made. It needs an owner decision (proposed as D-J). Core's
network contract already lists Louvain and Leiden as governed algorithm kinds, should a change be chosen.

The evidence file is `r5-data/b7-evaluation.json` in the private SC-DISCOVERY-01 workspace. It is not committed,
because it is derived from local corpus files.
