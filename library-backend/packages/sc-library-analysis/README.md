# sc-library-analysis

Database-independent scientific analysis shared by the Sustainable Catalyst Library and Workspace
(SC-DISCOVERY-01 D-D; `ARCHITECTURE_DECISIONS.md` SC-013 in the Documentation repository).

## One source, two consumers

| | |
|---|---|
| Authoritative source | this directory, `library-backend/packages/sc-library-analysis` in the Library repository |
| Library backend | installs it from `requirements.txt` (`./packages/sc-library-analysis`); `app.<module>` names are aliases of the package modules, so routes, contracts and tests are unchanged |
| Workspace backend | installs the same version pinned to a Library commit (see below) and calls it in-process |
| Copies | none. Workspace must not vendor or edit these modules |

The packaging follows the platform's existing Python package convention (setuptools `pyproject.toml` kept in the
product repository, as in `clients/python`, Platform Core `backend/public_sdk/python` and Lab `sdk/python`). It has
no dependencies outside the Python standard library and supports Python 3.10 to 3.13.

## Modules

| Module | Origin | Main entry points |
|---|---|---|
| `evidence_matrix_claim_support_workspace` | Library 6.22 | `claim_evidence_matrix`, `support_profiles`, `contradiction_analysis`, `provenance_coverage`, `gap_analysis` |
| `research_gap_novelty` | Library 5.31 | `build_research_gap_novelty` |
| `methodology_intelligence` | Library 5.30 | `profile_methodology`, `compare_methodology_profiles`, `build_methodology_intelligence` |
| `research_synthesis_workspace` | Library 6.20 | `build_synthesis`, `evidence_matrix`, `contradiction_ledger`, `convergence_summary` |
| `corpus_topic_maps` | Library corpus and knowledge maps | `_multi_publication_analysis` (topic Jaccard, union-find regions), `_knowledge_terrain_analysis`, `_linked_visual_query_analysis` |
| `shared_references` | SC-DISCOVERY-01 B3 | `shared_reference_measures`, `reference_identity` |

The modules were moved, not rewritten: their methods, output contracts (`schema` strings), fingerprints and
guardrails are unchanged. Every function takes plain data and returns plain data.

## What stays in each application

Persistence, permissions, project context and presentation stay in the calling application. The package never
reads a database, settings, the network, the file system or the environment (enforced by `tests/test_package.py`),
so private Workspace project context passed to it cannot leave the Workspace process.

## Versioning

Semantic versioning in `pyproject.toml` and `sc_library_analysis.__version__` (checked against each other by the
tests). A change to a method, an output contract or a safeguard is a minor release when additive and a major release
when breaking. Workspace pins an exact Library commit:

```
sc-library-analysis @ https://github.com/Content-Catalyst-LLC/sustainable-catalyst-library/archive/<commit>.tar.gz#subdirectory=library-backend/packages/sc-library-analysis
```

An archive URL is used because the Workspace image (`python:3.12-slim`) has no `git`. Workspace asserts the expected
`__version__` in its own tests, so a pin that moves without a version change is caught.

## Tests

`tests/test_package.py` runs against the installed wheel on Python 3.10–3.13 and inside the Workspace dependency set
(`.github/workflows/library-backend-analysis.yml`).
