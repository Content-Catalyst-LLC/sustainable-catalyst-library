"""sc-library-analysis package contract: standard library only, no I/O, deterministic, safeguards and provenance kept.

Runs without the Library backend (no database, no FastAPI), on every supported Python version.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

import sc_library_analysis as pkg
from sc_library_analysis import (
    corpus_topic_maps, evidence_matrix_claim_support_workspace as em, methodology_intelligence as mi,
    research_gap_novelty as gn, research_synthesis_workspace as rs, shared_references as sr,
)

ROOT = Path(pkg.__file__).resolve().parent
# Modules that could reach a network, a process, the file system or the environment. Project context passed to
# this package must never leave the calling application, so none of these may be imported.
FORBIDDEN = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "subprocess", "os", "shutil", "pathlib",
             "sqlite3", "pickle", "multiprocessing", "threading", "asyncio", "tempfile", "io"}


def test_version_matches_distribution_metadata():
    from importlib.metadata import version
    assert version("sc-library-analysis") == pkg.__version__  # the installed version is the declared version
    pyproject = ROOT.parent / "pyproject.toml"
    if pyproject.exists():  # source checkout (editable install)
        assert re.search(r'^version = "([^"]+)"', pyproject.read_text(), re.M).group(1) == pkg.__version__
    assert set(pkg.MODULES) == {p.stem for p in ROOT.glob("*.py") if p.stem != "__init__"}


def test_standard_library_only_and_no_io():
    stdlib = set(sys.stdlib_module_names) | {"__future__"}
    for path in ROOT.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                names = [node.module or ""]
            else:
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    assert node.func.id not in {"open", "eval", "exec", "__import__"}, f"{path.name}: {node.func.id}()"
                continue
            for name in names:
                top = name.split(".")[0]
                assert top in stdlib or top == "sc_library_analysis", f"{path.name} imports {name}"
                assert top not in FORBIDDEN, f"{path.name} imports {name}"


EM_SAMPLE = {
    "title": "Evidence matrix", "research_question": "What does the evidence support?",
    "claims": [{"claim_id": "c1", "text": "A produces B."}, {"claim_id": "c2", "text": "B persists."}],
    "evidence": [
        {"evidence_id": "e1", "title": "Trial A", "kind": "publication", "source_id": "a", "independence_group": "ga",
         "provenance_state": "complete", "record_id": "record:a"},
        {"evidence_id": "e2", "title": "Trial B", "kind": "publication", "source_id": "b", "independence_group": "gb",
         "provenance_state": "complete", "record_id": "record:b"},
        {"evidence_id": "e3", "title": "Review of A", "kind": "publication", "source_id": "c", "independence_group": "ga",
         "provenance_state": "partial"}],
    "links": [
        {"claim_id": "c1", "evidence_id": "e1", "relationship": "supports", "directness": "direct", "rationale": "x"},
        {"claim_id": "c1", "evidence_id": "e2", "relationship": "contradicts", "directness": "direct", "rationale": "y"},
        {"claim_id": "c2", "evidence_id": "e3", "relationship": "qualifies", "directness": "indirect", "rationale": "z"}],
}
RS_SAMPLE = {
    "title": "Synthesis", "research_question": "What does the evidence say?",
    "sources": [{"source_id": "s1", "kind": "publication", "title": "A", "record_id": "record:a"},
                {"source_id": "s2", "kind": "publication", "title": "B", "citation_id": "citation:b"}],
    "claims": [{"claim_id": "c1", "text": "A increases B."}],
    "relationships": [{"claim_id": "c1", "source_id": "s1", "stance": "supports", "rationale": "x"},
                      {"claim_id": "c1", "source_id": "s2", "stance": "contradicts", "rationale": "y"}],
    "unresolved_questions": ["Long-term effects?"],
}
RECORDS = [
    {"record_id": "r1", "title": "A", "publication_year": 2025, "topics": ["Carbon pricing", "Emissions"],
     "metadata": {"methodology": {"study_design": "Randomized controlled trial", "population": "Firms"}}},
    {"record_id": "r2", "title": "B", "publication_year": 2024, "topics": ["Carbon pricing"],
     "metadata": {"methodology": {"study_design": "Difference-in-differences"}}},
    {"record_id": "r3", "title": "C", "publication_year": 2014, "topics": ["Legacy emissions"],
     "metadata": {"methodology": {"study_design": "Difference-in-differences"}}},
]
CITATIONS = [{"citing_record_id": c, "cited_record_id": None, "identifier_type": "doi", "identifier_value": d,
              "relation_type": "cites"} for c, ds in {"p1": ["10.1000/a", "10.1000/b"], "p2": ["10.1000/a", "10.1000/b"]}.items()
             for d in ds]


def outputs():
    method = mi.build_methodology_intelligence(RECORDS)
    return {
        "matrix": em.claim_evidence_matrix(EM_SAMPLE),
        "synthesis": rs.build_synthesis(RS_SAMPLE),
        "methodology": method,
        "gaps": gn.build_research_gap_novelty(RECORDS, nodes=[{"id": "claim-1", "kind": "claim", "label": "C", "record_id": "r1"}],
                                              edges=[], methodology_intelligence=method),
        "shared": sr.shared_reference_measures(CITATIONS, min_shared=2),
    }


def test_deterministic():
    a, b = outputs(), outputs()
    for key in a:
        assert json.dumps(a[key], sort_keys=True, default=str) == json.dumps(b[key], sort_keys=True, default=str), key


def test_safeguards_preserved():
    g = em.guardrails()
    assert g["workspace_is_new_truth_authority"] is False and g["support_count_is_truth_probability"] is False
    assert g["automatic_source_independence_assumption"] is False
    out = outputs()
    row = next(r for r in out["matrix"]["rows"] if r["claim_id"] == "c1")
    assert row["verdict"] is None  # counts never become a verdict
    assert all(x["candidate_only"] and x["requires_external_verification"] for x in out["gaps"]["gap_candidates"])
    assert out["gaps"]["guardrails"]["gap_signal_proves_global_absence"] is False
    assert out["shared"]["guardrails"]["agreement_inferred"] is False


def test_provenance_preserved():
    out = outputs()
    cells = [c for r in out["matrix"]["rows"] for c in r["cells"]]
    assert all(c["evidence_id"] and c["source_id"] and c["provenance_state"] and c["human_asserted"] for c in cells)
    cov = {r["evidence_id"]: r for r in em.provenance_coverage(EM_SAMPLE)["rows"]}
    assert cov["e1"]["has_authority_reference"] is True and cov["e3"]["has_authority_reference"] is False
    assert out["matrix"]["matrix_fingerprint_sha256"]  # content-addressed result
    assert "record:a" in json.dumps(out["synthesis"], default=str)
    (pair,) = out["shared"]["coupling"]["items"]
    assert pair["evidence"] == ["doi:10.1000/a", "doi:10.1000/b"]  # every score lists the citations behind it


def test_topic_helpers_are_deterministic():
    assert corpus_topic_maps._topic_id("Carbon pricing") == corpus_topic_maps._topic_id("Carbon pricing")
    assert corpus_topic_maps._cosine([1.0, 0.0], [1.0, 0.0]) == 1.0
