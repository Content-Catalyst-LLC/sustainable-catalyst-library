"""Sustainable Catalyst Library specialist analysis (SC-DISCOVERY-01; ARCHITECTURE_DECISIONS SC-013, SC-015).

Single authoritative source: `library-backend/packages/sc-library-analysis` in the Library repository. The Library
backend imports it in-process (its `app.*` modules of the same name are aliases), and Workspace installs the same
version pinned to a Library commit. Persistence, permissions, project context and presentation stay in each
application; these modules take plain data and return plain data.

Platform Core governs these results through its existing contracts; `core_conformance` maps every output to Core
objects pinned to a Core commit. This package defines no scientific contract of its own and is not a framework.
Research synthesis is not part of it: cross-product synthesis uses Core's research-answer and cross-study synthesis
contracts (SC-014, SC-015).

Standard library only. Deterministic for a given input. Version follows semantic versioning: a change to any
module's output contract, method or safeguard is a minor (additive) or major (breaking) release.
"""
__version__ = "2.3.0"
PACKAGE_CONTRACT = "sc-library-analysis/2.3"

MODULES = (
    "evidence_matrix_claim_support_workspace",  # Library 6.22 evidence matrix and claim support
    "research_gap_novelty",                     # Library 5.31 research gap and novelty candidates
    "methodology_intelligence",                 # Library 5.30 reported study-method structure
    "corpus_topic_maps",                        # topic overlap, regions, terrain (from the corpus/knowledge maps)
    "shared_references",                        # B3 bibliographic coupling and co-citation
    "topic_map_evaluation",                     # B7 NMI, ARI, purity, imbalance, pair analysis
    "topic_communities",                        # D-J Leiden (optional networkx) + connected-components baseline
    "community_graph",                          # topic communities -> sc-shared-research-graph/1.0 (rev 1.1 fields)
    "core_conformance",                         # Platform Core contract adapters (M1)
)
