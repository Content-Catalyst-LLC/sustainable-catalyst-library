"""Sustainable Catalyst shared scientific analysis (SC-DISCOVERY-01 D-D, ARCHITECTURE_DECISIONS SC-013).

Single authoritative source: `library-backend/packages/sc-library-analysis` in the Library repository. The Library
backend imports it in-process (its `app.*` modules of the same name are aliases), and Workspace installs the same
version pinned to a Library commit. Persistence, permissions, project context and presentation stay in each
application; these modules take plain data and return plain data.

Standard library only. Deterministic for a given input. Version follows semantic versioning: a change to any
module's output contract, method or safeguard is a minor (additive) or major (breaking) release.
"""
__version__ = "1.0.0"
PACKAGE_CONTRACT = "sc-library-analysis/1.0"

MODULES = (
    "evidence_matrix_claim_support_workspace",  # Library 6.22 evidence matrix and claim support
    "research_gap_novelty",                     # Library 5.31 research gap and novelty candidates
    "methodology_intelligence",                 # Library 5.30 reported study-method structure
    "research_synthesis_workspace",             # Library 6.20 research synthesis
    "corpus_topic_maps",                        # topic overlap, regions, terrain (from the corpus/knowledge maps)
    "shared_references",                        # B3 bibliographic coupling and co-citation
)
