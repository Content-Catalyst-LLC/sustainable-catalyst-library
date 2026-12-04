"""Platform Core conformance of sc-library-analysis output (SC-DISCOVERY-01 M1; SC-015, SC-016, SC-017).

Runs against a checkout of Platform Core at ``core_conformance.CORE_COMMIT`` (``SC_CORE_DIR``). Each emitted object
is checked three ways, so validation is never weaker than Core's own:

1. JSON Schema: Core's published bundle schemas define every object under ``$defs``. Objects are validated against
   the exact ``$defs`` entry of the pinned schema file, with all of the file's ``$defs`` in scope (no copy, no
   relaxation). Full bundles are not built: they require Core predecessor bundles (for example the v4.13 claim
   comparison) that the Library does not and must not produce.
2. Core's Pydantic models, which add the cross-field rules the JSON Schema cannot express (model validators).
   Round-tripping must not drop any field we emit, so nothing is hidden in fields Core would ignore.
3. For accepted gaps, Core's own ``cross_study_synthesis.add_gap`` service, run against a throwaway in-memory SQLite
   database (no Core instance, no network).

Each check also has a negative control: a broken object must be rejected, proving the check is not vacuous.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from sc_library_analysis import core_conformance as cc
from sc_library_analysis import corpus_topic_maps as ct
from sc_library_analysis import evidence_matrix_claim_support_workspace as em
from sc_library_analysis import methodology_intelligence as mi
from sc_library_analysis import research_gap_novelty as gn
from sc_library_analysis import shared_references as sr

CORE = Path(os.environ.get("SC_CORE_DIR", "")).resolve()
if not (CORE / "schemas").is_dir():
    pytest.skip("SC_CORE_DIR must point to a Platform Core checkout", allow_module_level=True)
sys.path.insert(0, str(CORE / "backend"))

from app.services import computational_provider_contract as cpc  # noqa: E402
from app.services import evidence_context_integration as eci  # noqa: E402
from app.services import network_structure_community_motif as nsc  # noqa: E402

RUN_AT = "2026-12-03T00:00:00Z"
SCHEMAS = {
    "provider": "sc-core-computational-provider-contract-v1",
    "network": "sc-core-network-structure-community-motif-intelligence-v1",
    "evidence": "sc-core-evidence-context-integration-layer-v1",
    "provenance": "analytical-result-provenance-v1",
    "cross_study": "research-cross-study-evidence-synthesis-v1",
}


def test_core_checkout_is_the_pinned_commit():
    head = subprocess.run(["git", "-C", str(CORE), "rev-parse", "HEAD"], capture_output=True, text=True)
    if head.returncode == 0:
        assert head.stdout.strip() == cc.CORE_COMMIT
    else:  # exported tree without git metadata (CI checks out by commit)
        assert os.environ.get("SC_CORE_COMMIT") == cc.CORE_COMMIT


def schema(name: str) -> dict:
    return json.loads((CORE / "schemas" / f"{SCHEMAS[name]}.schema.json").read_text())


def object_validator(name: str, definition: str) -> Draft202012Validator:
    doc = schema(name)
    assert definition in doc["$defs"], f"{definition} not defined in {SCHEMAS[name]}"
    return Draft202012Validator({"$schema": "https://json-schema.org/draft/2020-12/schema",
                                 "$defs": doc["$defs"], "$ref": f"#/$defs/{definition}"})


def check(name: str, definition: str, model, obj: dict, broken: dict | None = None) -> None:
    validator = object_validator(name, definition)
    errors = sorted(validator.iter_errors(obj), key=str)
    assert not errors, f"{definition}: {errors[0].message}"
    dumped = model.model_validate(obj).model_dump(mode="json")
    lost = set(obj) - set(dumped)
    assert not lost, f"{definition}: Core would ignore {sorted(lost)}"
    if broken is not None:  # negative control
        assert list(validator.iter_errors(broken)) or _model_rejects(model, broken), f"{definition}: broken object accepted"


def _model_rejects(model, obj) -> bool:
    try:
        model.model_validate(obj)
    except Exception:
        return True
    return False


def without(obj: dict, key: str) -> dict:
    out = copy.deepcopy(obj)
    out.pop(key)
    return out


def with_(obj: dict, **changes) -> dict:
    out = copy.deepcopy(obj)
    out.update(changes)
    return out


# ------------------------------------------------------------------------------------------------ fixtures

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
        {"claim_id": "c2", "evidence_id": "e3", "relationship": "qualifies", "directness": "indirect"},
        {"claim_id": "c2", "evidence_id": "e1", "relationship": "mixed"},
        {"claim_id": "c2", "evidence_id": "e2", "relationship": "irrelevant"},
        {"claim_id": "c1", "evidence_id": "e3", "relationship": "unknown"}],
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
              "relation_type": "cites"}
             for c, ds in {"p1": ["10.1000/a", "10.1000/b", "10.1000/c"], "p2": ["10.1000/a", "10.1000/b"],
                           "p3": ["10.1000/a", "10.1000/b", "10.1000/c"]}.items() for d in ds]
TOPIC_NODES = {"t:a": {"kind": "topic", "label": "Carbon pricing"}, "t:b": {"kind": "topic", "label": "Emissions"},
               "t:c": {"kind": "topic", "label": "Legacy"}, "p1": {"kind": "publication"}, "p2": {"kind": "publication"},
               "p3": {"kind": "publication"}}
TOPIC_EDGES = ([{"source": p, "target": t, "relationship_basis": "metadata-association"}
                for p, t in [("p1", "t:a"), ("p1", "t:b"), ("p2", "t:a"), ("p2", "t:b"), ("p3", "t:c")]]
               + [{"source": "t:a", "target": "t:b", "relationship_basis": "publication-topic-cooccurrence", "evidence_count": 2},
                  {"source": "t:a", "target": "t:c", "relationship_basis": "publication-topic-cooccurrence", "evidence_count": 1}])
TOPIC_RECORDS = {"p1": {"published_at": "2024-01-01"}, "p2": {"published_at": "2025-01-01"}, "p3": {"published_at": "2025-06-01"}}


def gap_candidates():
    method = mi.build_methodology_intelligence(RECORDS)
    out = gn.build_research_gap_novelty(RECORDS, nodes=[{"id": "claim-1", "kind": "claim", "label": "C", "record_id": "r1"}],
                                        edges=[], methodology_intelligence=method)
    return out["gap_candidates"]


# ------------------------------------------------------------------------------------------------ provider

@pytest.mark.parametrize("host", cc.EXECUTION_HOSTS)
def test_provider_profile(host):
    p = cc.provider_profile(host)
    check("provider", "ComputationalProviderProfile", cpc.ComputationalProviderProfile, p,
          broken=with_(p, execution_authorized_by_core=True))
    assert p["registry_binding_state"] == "proposed" and p["provider_registry_ref"] is None  # not registered
    for c in p["capabilities"]:
        check("provider", "ComputationalCapabilityDeclaration", cpc.ComputationalCapabilityDeclaration, c,
              broken=with_(c, output_is_not_automatically_evidence=False))


@pytest.mark.parametrize("host", cc.EXECUTION_HOSTS)
def test_provider_run_envelopes(host):
    measures = sr.shared_reference_measures(CITATIONS, min_shared=2)
    run = cc.provider_run("shared-reference-measures", measures, host=host,
                          inputs=[{"input_id": "in:citations", "object_ref": "sc-library:citations:test", "role": "citations",
                                   "content_hash": cc.fingerprint(CITATIONS)}],
                          runtime_version="CPython 3.12", library_commit="0" * 40, completed_at=RUN_AT,
                          parameters=measures["parameters"])
    check("provider", "ComputationalExecutionEnvironment", cpc.ComputationalExecutionEnvironment, run["environment"],
          broken=with_(run["environment"], environment_fingerprint_sha256="x"))
    check("provider", "ComputationalAssumptionSet", cpc.ComputationalAssumptionSet, run["assumption_set"])
    check("provider", "ComputationalRequestEnvelope", cpc.ComputationalRequestEnvelope, run["request"],
          broken=with_(run["request"], core_executes_request=True))
    check("provider", "ComputationalResultEnvelope", cpc.ComputationalResultEnvelope, run["result"],
          broken=with_(run["result"], result_auto_promotes_evidence=True))
    # The referential rules of Core's bundle validator, applied to the objects we emit.
    assert run["request"]["provider_profile_id"] == run["provider_profile"]["profile_id"] == run["result"]["provider_profile_id"]
    assert run["request"]["environment_id"] == run["environment"]["environment_id"]
    assert run["request"]["assumption_set_id"] == run["assumption_set"]["assumption_set_id"]
    assert run["result"]["request_id"] == run["request"]["request_id"]
    assert run["request"]["capability_id"] in {c["capability_id"] for c in run["provider_profile"]["capabilities"]}
    if host == "workspace":
        v = Draft202012Validator(schema("provenance"))
        assert not list(v.iter_errors(run["analytical_result_provenance"]))
        assert list(v.iter_errors(with_(run["analytical_result_provenance"], core_contract="x")))
    else:  # its boundary declares Workspace execution, so it is never claimed for Library-service runs
        assert "analytical_result_provenance" not in run


# ------------------------------------------------------------------------------------------------ network

def network_checks(part):
    for e in part["edge_projections"]:
        check("network", "NetworkEdgeProjection", nsc.NetworkEdgeProjection, e,
              broken=with_(e, weight_semantics=None))
        assert e["epistemic_state"] == "candidate"
    check("network", "NetworkAnalysisPolicy", nsc.NetworkAnalysisPolicy, part["policy"])
    check("network", "NetworkStructureSnapshot", nsc.NetworkStructureSnapshot, part["structure_snapshot"],
          broken=with_(part["structure_snapshot"], entity_refs=["only-one"]))
    check("network", "NetworkAnalysisRun", nsc.NetworkAnalysisRun, part["analysis_run"],
          broken=without(part["analysis_run"], "algorithm_name"))
    snap = part["structure_snapshot"]
    assert set(snap["edge_projection_refs"]) == {e["network_edge_projection_id"] for e in part["edge_projections"]}
    assert {x for e in part["edge_projections"] for x in (e["subject_entity_ref"], e["object_entity_ref"])} == set(snap["entity_refs"])


def test_shared_reference_network():
    measures = sr.shared_reference_measures(CITATIONS, min_shared=2)
    net = cc.shared_reference_network(measures, input_ref="sc-library:citations:test", run_at=RUN_AT)
    for kind in ("coupling", "cocitation"):
        network_checks(net[kind])
    edge = net["coupling"]["edge_projections"][0]
    # an edge bound to two upstream objects is rejected by Core's model validator
    assert _model_rejects(nsc.NetworkEdgeProjection, with_(edge, source_observed_relationship_ref="x"))


def test_topic_region_network():
    analysis = ct._multi_publication_analysis(copy.deepcopy(TOPIC_NODES), TOPIC_EDGES, TOPIC_RECORDS)
    net = cc.topic_region_network(analysis, TOPIC_EDGES, input_ref="sc-library:corpus-graph:test", run_at=RUN_AT)
    network_checks(net["regions"])
    network_checks(net["publication_overlap"])
    run = net["community_detection_run"]
    check("network", "CommunityDetectionRun", nsc.CommunityDetectionRun, run, broken=with_(run, algorithm_kind="guess"))
    assert run["algorithm_kind"] == "connected-components"
    for a in net["community_assignments"]:
        check("network", "CommunityAssignment", nsc.CommunityAssignment, a, broken=with_(a, membership_score=0.5))
    # assignments reproduce the Library's regions exactly
    regions = {t: r["id"] for r in analysis["topic_regions"] for t in r["topic_ids"]}
    assert {a["entity_ref"]: a["community_id"] for a in net["community_assignments"]} == {t: regions[t] for t in ("t:a", "t:b")}


# ------------------------------------------------------------------------------------------------ evidence

def test_evidence_context_export():
    w = em.normalize_workspace(EM_SAMPLE)
    out = cc.evidence_context_export(w, source_snapshot_ref="sc-library:matrix:test", reviewed_links=[
        {"claim_id": "c1", "evidence_id": "e1", "fit_score": 0.8, "scope_match": True, "reviewer_ref": "reviewer:test"}])
    for a in out["evidence_anchors"]:
        check("evidence", "EvidenceGraphAnchor", eci.EvidenceGraphAnchor, a,
              broken=with_(a, derived_from_evidence_record_ref="x"))
    for link in out["evidence_context_links"]:
        check("evidence", "EvidenceContextLink", eci.EvidenceContextLink, link, broken=with_(link, reviewer_ref=None))
    kinds = set(schema("evidence")["$defs"]["EvidenceContextRelationKind"]["enum"])
    assert set(cc.CORE_RELATION_KINDS) == kinds == {k.value for k in eci.EvidenceContextRelationKind}
    assert {m["core"] for t in cc.RELATION_MAPS.values() for m in t.values()} - {None} <= kinds
    # every original value is kept and nothing ambiguous is strengthened
    by_link = {m["link_id"]: m for m in out["relation_mappings"]}
    assert {m["original_relation"] for m in by_link.values()} == {l["relationship"] for l in w["links"]}
    assert all(not m["implies_support"] for m in by_link.values() if m["original_relation"] != "supports")
    assert [x["original_relation"] for x in out["not_exported"]] == ["irrelevant"]
    stances = sorted(a["upstream_stance"] for a in out["evidence_anchors"])
    assert stances == ["contradicts", "mixed", "qualifies", "supports", "unknown"]
    assert len(out["evidence_context_links"]) == 1 and out["links_without_review"] == 4


def test_workspace_vocabulary_is_fully_mapped():
    workspace = ("supports", "contradicts", "contextualizes", "challenges", "derived-from", "corroborates")
    assert set(cc.RELATION_MAPS["workspace-evidence-link"]) == set(workspace)  # Workspace EVIDENCE_RELATIONS
    assert set(cc.RELATION_MAPS["library-evidence-matrix"]) == em.RELATIONSHIPS


# ------------------------------------------------------------------------------------------------ gaps

def test_gap_payloads_with_core_service():
    sqlalchemy = pytest.importorskip("sqlalchemy")
    from sqlalchemy.orm import Session
    from app import models as m
    from app.database import Base
    from app.services import cross_study_synthesis as cs

    assert set(cc.GAP_TYPE_MAP.values()) <= cs.GAP_TYPES
    engine = sqlalchemy.create_engine("sqlite://")
    tables = {"entities", "research_projects", m.UnifiedResearchProjectProfileRecord.__tablename__}
    tables |= {t for t in Base.metadata.tables if t.endswith("_v283")}  # the cross-study synthesis release tables
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[t] for t in sorted(tables)])
    candidates = gap_candidates()
    assert {c["kind"] for c in candidates} <= set(cc.GAP_TYPE_MAP)
    with Session(engine) as db:
        db.add(m.Entity(id="project:test", entity_type="research_project", slug="test", name="Test"))
        db.add(m.UnifiedResearchProjectProfileRecord(project_entity_id="project:test", project_key="test", title="Test"))
        db.commit()
        synthesis = cs.create_synthesis(db, "project:test", {"synthesis_key": "s1", "title": "Reviewed synthesis",
                                                             "synthesis_type": "evidence_map"})
        stored = []
        for c in candidates:
            payload = cc.gap_promotion_payload(c, reviewer_ref="reviewer:test", decision="accepted")
            stored.append(cs.add_gap(db, synthesis["id"], payload))
        bundle = cs.bundle(db, synthesis["id"]) if hasattr(cs, "bundle") else None
    assert len(stored) == len(candidates)
    assert all(s["gap_type"] in cs.GAP_TYPES and s["declared_priority"] == "unspecified" for s in stored)
    assert all(s["provenance"]["library_candidate"]["kind"] for s in stored)
    if bundle is not None:
        errors = list(Draft202012Validator(schema("cross_study")).iter_errors(bundle))
        assert not errors, errors[0].message
    # negative control: Core rejects an unsupported gap type
    bad = cc.gap_promotion_payload(candidates[0], reviewer_ref="r", decision="accepted")
    bad["gap_type"] = "absence-proven"
    with Session(engine) as db, pytest.raises(ValueError):
        cs.add_gap(db, synthesis["id"], bad)


def test_committed_provider_profile_matches_code():
    committed = json.loads((Path(__file__).parent / "provider-profile.json").read_text())
    assert committed == {"contract": cc.PROVIDER_CONTRACT, "core_commit": cc.CORE_COMMIT,
                         "profiles": [cc.provider_profile(h) for h in cc.EXECUTION_HOSTS]}
    for p in committed["profiles"]:
        cpc.ComputationalProviderProfile.model_validate(p)


# ------------------------------------------------------------------------------------------------ B7 evaluation

def test_topic_map_evaluation_metrics():
    from app.services import ai_evaluation_benchmark as aeb
    from sc_library_analysis import topic_map_evaluation as tme
    pred = {"p1": "region:1", "p2": "region:1", "p3": "region:2", "p4": "region:2"}
    ev = tme.evaluate_partition(pred, {"series": {"p1": "s1", "p2": "s1", "p3": "s1", "p4": "s2"},
                                       "field": {"p1": "f1", "p2": "f1", "p3": "f2", "p4": None}},
                                parameters={"min_cooccurrence_evidence": 2})
    out = cc.topic_map_evaluation_metrics(ev)
    assert len(out["metric_definitions"]) == len(out["metric_results"]) == 6
    for d in out["metric_definitions"]:
        dumped = aeb.EvaluationMetricDefinition.model_validate(d).model_dump(mode="json")
        assert not set(d) - set(dumped) and d["direction"] == "informational"
    for r in out["metric_results"]:
        dumped = aeb.EvaluationMetricResult.model_validate(r).model_dump(mode="json")
        assert not set(r) - set(dumped)
    assert {r["metric_ref"] for r in out["metric_results"]} == {d["metric_id"] for d in out["metric_definitions"]}
    # negative controls
    assert _model_rejects(aeb.EvaluationMetricDefinition, with_(out["metric_definitions"][0], direction="better"))
    assert _model_rejects(aeb.EvaluationMetricResult, with_(out["metric_results"][0], confidence_interval=[1.0, 0.0]))
    # Core's evaluation run needs an AI model version; a topic map is not one, so no run object is emitted.
    assert _model_rejects(aeb.EvaluationRun, {"evaluation_run_id": "run", "benchmark_ref": "b",
                                              "benchmark_fingerprint_sha256": "0" * 64, "ai_model_ref": "topic-map",
                                              "ai_model_version_ref": "sc-library:topic-map", "computational_job_ref": "job"})
    # the published benchmark schema is bundle-level only (no object definitions), so Core's models are the check
    assert "$defs" not in schema_file("ai-evaluation-benchmark-v1")


def schema_file(name: str) -> dict:
    return json.loads((CORE / "schemas" / f"{name}.schema.json").read_text())


# ------------------------------------------------------------------------------------------------ D-J topic communities

from sc_library_analysis import topic_communities as tcm  # noqa: E402

COMMUNITY_PUBS = {**{f"a{i}": ["t:a1", "t:a2", "t:a3"] for i in range(4)}, **{f"b{i}": ["t:b1", "t:b2", "t:b3"] for i in range(4)},
                  "bridge": ["t:a1", "t:b1"], "untagged": [], "lonely": ["t:solo"]}


def _community_edges():
    from collections import Counter
    from itertools import combinations
    c = Counter(pair for ts in COMMUNITY_PUBS.values() for pair in combinations(sorted(ts), 2))
    return [{"source": a, "target": b, "relationship_basis": "publication-topic-cooccurrence", "evidence_count": n}
            for (a, b), n in sorted(c.items())]


def _community_checks(net, kind):
    network_checks(net)
    run = net["community_detection_run"]
    check("network", "CommunityDetectionRun", nsc.CommunityDetectionRun, run, broken=with_(run, algorithm_kind="consensus-leiden"))
    assert run["algorithm_kind"] == kind and run["parameters"]["input_fingerprint_sha256"]
    for a in net["community_assignments"]:
        # a score without semantics is rejected by Core
        check("network", "CommunityAssignment", nsc.CommunityAssignment, a,
              broken=with_(a, membership_score=0.5, membership_score_semantics=None))
    assert net["topics_outside_snapshot"] == 1  # t:solo has no edge: counted, not silently dropped
    assert net["guardrails"]["promoted_to_knowledge_graph"] is False


def test_topic_community_network_leiden():
    pytest.importorskip("networkx")
    result = tcm.detect_topic_communities(COMMUNITY_PUBS, _community_edges(), resolution=1.0, stability_runs=4, seed=11)
    net = cc.topic_community_network(result, _community_edges(), input_ref="sc-library:corpus-graph:test", run_at=RUN_AT)
    _community_checks(net, "leiden")
    run = net["community_detection_run"]
    assert run["random_seed"] == 11 and run["metadata"]["stability_seeds"] == [11, 12, 13, 14]
    assert run["algorithm_version"].startswith("networkx ") and run["parameters"]["resolution"] == 1.0
    assert all(a["membership_score"] is not None and a["membership_score_semantics"] for a in net["community_assignments"])


def test_topic_community_network_components_baseline():
    result = tcm.detect_topic_communities(COMMUNITY_PUBS, _community_edges(), method="connected-components", min_cooccurrence=2)
    net = cc.topic_community_network(result, _community_edges(), input_ref="sc-library:corpus-graph:test", run_at=RUN_AT)
    _community_checks(net, "connected-components")
    assert net["community_detection_run"]["random_seed"] is None
    assert all(a["membership_score"] is None for a in net["community_assignments"])  # no stability measured, none claimed
