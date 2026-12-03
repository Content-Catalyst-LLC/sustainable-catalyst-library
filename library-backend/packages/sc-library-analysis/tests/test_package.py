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
    core_conformance as cc, corpus_topic_maps, evidence_matrix_claim_support_workspace as em,
    methodology_intelligence as mi, research_gap_novelty as gn, shared_references as sr,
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
    (pair,) = out["shared"]["coupling"]["items"]
    assert pair["evidence"] == ["doi:10.1000/a", "doi:10.1000/b"]  # every score lists the citations behind it


def test_topic_helpers_are_deterministic():
    assert corpus_topic_maps._topic_id("Carbon pricing") == corpus_topic_maps._topic_id("Carbon pricing")
    assert corpus_topic_maps._cosine([1.0, 0.0], [1.0, 0.0]) == 1.0


RUN_AT = "2026-12-03T00:00:00Z"


def core_objects():
    out = outputs()
    return {
        "profile": cc.provider_profile("provider-managed"),
        "run": cc.provider_run("shared-reference-measures", out["shared"], host="workspace",
                               inputs=[{"input_id": "in:citations", "object_ref": "sc-library:citations:test", "role": "citations"}],
                               runtime_version="CPython 3.12", library_commit="0" * 40, completed_at=RUN_AT,
                               parameters=out["shared"]["parameters"]),
        "network": cc.shared_reference_network(out["shared"], input_ref="sc-library:citations:test", run_at=RUN_AT),
        "evidence": cc.evidence_context_export(em.normalize_workspace(EM_SAMPLE), source_snapshot_ref="sc-library:matrix:test"),
        "gaps": [cc.gap_promotion_payload(g, reviewer_ref="reviewer:test", decision="accepted")
                 for g in out["gaps"]["gap_candidates"]],
    }


def test_core_adapters_deterministic_and_unpromoted():
    a, b = core_objects(), core_objects()
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    edges = a["network"]["coupling"]["edge_projections"]
    assert edges and all(e["epistemic_state"] == "candidate" and e["edge_projection_is_not_graph_fact"] for e in edges)
    assert a["run"]["result"]["result_auto_promotes_evidence"] is False and a["profile"]["registry_binding_state"] == "proposed"


def test_relation_mapping_keeps_originals_and_never_strengthens():
    for vocab, table in cc.RELATION_MAPS.items():
        for value in table:
            m = cc.map_relation(value, vocab)
            assert m["original_relation"] == value
            assert m["core_relation"] in (None, *cc.CORE_RELATION_KINDS)
            assert m["implies_support"] == (value == "supports")  # nothing becomes support except support
    assert cc.map_relation("irrelevant", "library-evidence-matrix")["exported"] is False
    sample = dict(EM_SAMPLE, links=EM_SAMPLE["links"] + [
        {"claim_id": "c2", "evidence_id": "e1", "relationship": "irrelevant"},
        {"claim_id": "c2", "evidence_id": "e2", "relationship": "mixed"}])
    out = cc.evidence_context_export(em.normalize_workspace(sample), source_snapshot_ref="s")
    assert [x["original_relation"] for x in out["not_exported"]] == ["irrelevant"]
    stances = {a["upstream_stance"] for a in out["evidence_anchors"]}
    assert "mixed" in stances and "irrelevant" not in stances
    assert out["evidence_context_links"] == []  # no fit score is invented without a human review
    assert all(a["independence_state"] in {"unknown", "source-related"} for a in out["evidence_anchors"])


def test_gap_payload_requires_explicit_acceptance():
    cand = outputs()["gaps"]["gap_candidates"][0]
    for kwargs in ({"reviewer_ref": "", "decision": "accepted"}, {"reviewer_ref": "r", "decision": "candidate"}):
        try:
            cc.gap_promotion_payload(cand, **kwargs)
        except ValueError:
            continue
        raise AssertionError(kwargs)
    p = cc.gap_promotion_payload(cand, reviewer_ref="r", decision="accepted")
    assert p["declared_priority"] == "unspecified" and p["provenance"]["library_candidate"]["kind"] == cand["kind"]


from sc_library_analysis import topic_map_evaluation as tme  # noqa: E402


def test_topic_map_metrics_known_values():
    ref = {"a": "x", "b": "x", "c": "y", "d": "y"}
    assert tme.nmi(ref, ref) == 1.0 and tme.ari(ref, ref) == 1.0 and tme.purity(ref, ref) == 1.0
    swapped = {"a": 1, "b": 1, "c": 2, "d": 2}  # labels are names only
    assert tme.ari(swapped, ref) == 1.0 and tme.nmi(swapped, ref) == 1.0
    crossed = {"a": 1, "b": 2, "c": 1, "d": 2}  # independent of the reference
    assert tme.nmi(crossed, ref) == 0.0 and abs(tme.ari(crossed, ref) + 0.5) < 1e-12 and tme.purity(crossed, ref) == 0.5
    singletons = {k: k for k in ref}
    assert tme.purity(singletons, ref) == 1.0 and tme.ari(singletons, ref) == 0.0  # purity rewards fragmentation
    ev = tme.evaluate_partition(singletons, {"series": ref})
    assert ev["imbalance"]["items_in_singletons_share"] == 1.0 and ev["guardrails"]["agreement_is_scientific_validity"] is False
    assert ev["references"]["series"]["pairs"]["pair_recall"] == 0.0


def test_topic_map_metrics_exclude_unlabelled_items_and_match_reference_implementation():
    pred = {"a": 1, "b": 1, "c": 2, "d": 2, "e": 2}
    ref = {"a": "x", "b": "y", "c": "y", "d": "y", "e": None}
    ev = tme.evaluate_partition(pred, {"field": ref})
    assert ev["references"]["field"]["items_evaluated"] == 4 and ev["references"]["field"]["items_without_reference_label"] == 1
    try:
        from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score
    except ImportError:
        return  # oracle is optional; CI installs it in the conformance job
    import random
    rng = random.Random(7)
    for _ in range(200):
        n = rng.randint(2, 60)
        p = {str(i): rng.randint(0, rng.randint(0, 6)) for i in range(n)}
        r = {str(i): rng.randint(0, rng.randint(0, 6)) for i in range(n)}
        keys = sorted(p)
        assert abs(tme.ari(p, r) - adjusted_rand_score([r[k] for k in keys], [p[k] for k in keys])) < 1e-9
        assert abs(tme.nmi(p, r) - normalized_mutual_info_score([r[k] for k in keys], [p[k] for k in keys])) < 1e-9


def test_topic_region_threshold_default_is_unchanged():
    import inspect
    sig = inspect.signature(corpus_topic_maps._multi_publication_analysis)
    assert sig.parameters["min_cooccurrence_evidence"].default == 2


def test_publication_partition_counts_untagged_and_spanning_publications():
    analysis = {"topic_regions": [{"id": "region:1", "topic_ids": ["t1", "t2"]}, {"id": "region:2", "topic_ids": ["t3"]}]}
    part = tme.publication_partition(analysis, {"p1": ["t1", "t2", "t3"], "p2": ["t3"], "p3": [], "p4": ["t1", "t3"]})
    assert part["assignment"] == {"p1": "region:1", "p2": "region:2", "p4": "region:1"}  # tie goes to the larger region
    assert part["publications_without_region"] == 1 and part["publications_spanning_several_regions"] == 2
