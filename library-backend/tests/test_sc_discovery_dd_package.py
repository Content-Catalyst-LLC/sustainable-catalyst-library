"""SC-DISCOVERY-01 D-D: the Library backend runs the shared sc_library_analysis package in-process.

The old app.* modules are aliases of the package modules (one implementation, no copies), and the corpus/knowledge
map and citation modules use the package's functions rather than their own.
"""
import importlib
import importlib.util

import sc_library_analysis

MOVED = ["evidence_matrix_claim_support_workspace", "research_gap_novelty", "methodology_intelligence"]


def test_app_modules_are_the_package_modules():
    for name in MOVED:
        assert importlib.import_module(f"app.{name}") is importlib.import_module(f"sc_library_analysis.{name}")


def test_maps_and_citations_use_the_package_functions():
    from app import citation_graph, publication_corpus_maps, publication_knowledge_maps
    from sc_library_analysis import corpus_topic_maps, shared_references
    assert publication_corpus_maps._multi_publication_analysis is corpus_topic_maps._multi_publication_analysis
    assert publication_corpus_maps._add_edge is publication_knowledge_maps._add_edge is corpus_topic_maps._add_edge
    assert citation_graph.shared_reference_measures is shared_references.shared_reference_measures


def test_package_version_is_pinned_in_requirements():
    from pathlib import Path
    req = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()
    assert "./packages/sc-library-analysis" in req and sc_library_analysis.__version__ == "2.1.0"


def test_research_synthesis_is_library_internal():
    """SC-015: research synthesis is not in the shared package; Core's synthesis contracts serve cross-product use."""
    import app.research_synthesis_workspace as rs
    assert "research_synthesis_workspace" not in sc_library_analysis.MODULES
    assert not rs.__name__.startswith("sc_library_analysis")
    assert importlib.util.find_spec("sc_library_analysis.research_synthesis_workspace") is None
