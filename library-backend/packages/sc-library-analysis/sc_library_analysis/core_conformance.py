"""Platform Core conformance adapters (SC-DISCOVERY-01 M1; ARCHITECTURE_DECISIONS SC-015, SC-016, SC-017).

Platform Core governs; it does not execute. This module turns the Library's specialist analysis results into objects of
Core's **existing** contracts, pinned to Core commit ``CORE_COMMIT``. It defines no contract of its own.

| Library result | Core object (contract) |
|---|---|
| any provider run | ``ComputationalProviderProfile``, ``ComputationalExecutionEnvironment``, ``ComputationalAssumptionSet``, ``ComputationalRequestEnvelope``, ``ComputationalResultEnvelope`` (``sc.core.computational-provider-contract.v1``) |
| a run inside Workspace | additionally the analytical result provenance envelope (``sc.core.analytical-runtime-provider.v1``) |
| shared-reference measures, topic overlap | ``NetworkAnalysisPolicy``, ``NetworkEdgeProjection`` (state ``candidate``), ``NetworkStructureSnapshot``, ``NetworkAnalysisRun`` (``sc.core.network-structure-community-motif-intelligence.v1``) |
| topic regions | ``CommunityDetectionRun`` (``connected-components``) and ``CommunityAssignment`` (same contract) |
| evidence-matrix links | relation mapping records and ``EvidenceGraphAnchor`` / ``EvidenceContextLink`` (``sc.core.evidence-context-integration-layer.v1``) |
| reviewed and accepted gap candidates | ``add_gap`` payload for cross-study synthesis evidence gaps (``sc.research.cross-study-evidence-synthesis.v1``) |

Rules kept here:

- Pure: plain data in, plain data out. No clock, network, files or environment: times and versions are arguments.
- Deterministic: identifiers are content hashes, output is sorted.
- Nothing is promoted. Edges stay ``candidate``. Library outputs are never evidence, verdicts or truth.
- No invented values: Core fields the Library cannot supply truthfully (for example an evidence-link fit score) are
  only filled from an explicit human review passed in by the caller; otherwise the object is not emitted.
- Original values are kept: the Library relation is the anchor's ``upstream_stance`` and is also kept in the mapping
  record; ``irrelevant`` is never exported as an evidence relation (SC-017).
"""
from __future__ import annotations

import json
from collections import Counter
from hashlib import sha256
from typing import Any

from . import __version__ as PACKAGE_VERSION

CORE_COMMIT = "59b8444365525a58fd4f6a7e29a20d712769e1a2"  # Platform Core v4.21.0, the pinned contract source
PROVIDER_CONTRACT = "sc.core.computational-provider-contract.v1"
LEGACY_RESULT_CONTRACT = "sc.core.analytical-runtime-provider.v1"
NETWORK_CONTRACT = "sc.core.network-structure-community-motif-intelligence.v1"
EVIDENCE_CONTEXT_CONTRACT = "sc.core.evidence-context-integration-layer.v1"
CROSS_STUDY_CONTRACT = "sc.research.cross-study-evidence-synthesis.v1"
BENCHMARK_CONTRACT = "sc.core.ai-evaluation-benchmark.v1"
EXECUTION_HOSTS = ("provider-managed", "workspace")  # Library service, Workspace in-process (Core host vocabulary)
NS = "sc-library"


def _canon(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def fingerprint(value: Any) -> str:
    return sha256(_canon(value).encode()).hexdigest()


def _id(kind: str, value: Any, n: int = 24) -> str:
    return f"{NS}:{kind}:{fingerprint(value)[:n]}"


def _host(host: str) -> str:
    if host not in EXECUTION_HOSTS:
        raise ValueError(f"execution host must be one of {EXECUTION_HOSTS}")
    return host


# --------------------------------------------------------------------------------------------- provider (SC-015)

CAPABILITIES = (
    # capability, operation, engine kind, input types, output types
    ("evidence-matrix", "claim-evidence matrix tabulation", "general",
     ["sc-library-evidence-matrix-input/1.0"], ["sc-library-claim-evidence-matrix/1.0", EVIDENCE_CONTEXT_CONTRACT]),
    ("research-gap-candidates", "corpus-relative research gap candidate detection", "general",
     ["sc-library-records", "sc-library-methodology-intelligence"],
     ["sc-library-research-gap-candidate/1.0", CROSS_STUDY_CONTRACT]),
    ("methodology-profiles", "reported study-method profiling", "general",
     ["sc-library-records"], ["sc-library-methodology-intelligence"]),
    ("topic-regions", "topic overlap and connected-component topic regions", "general",
     ["sc-library-corpus-graph"], ["sc-library-topic-regions", NETWORK_CONTRACT]),
    ("shared-reference-measures", "bibliographic coupling and co-citation", "statistical",
     ["sc-library-citations"], ["sc-library-shared-reference-measures/1.0", NETWORK_CONTRACT]),
    ("topic-communities", "topic communities: Leiden modularity (optional networkx) with stability and secondary memberships; connected-components baseline",
     "statistical", ["sc-library-topic-cooccurrence"], ["sc-library-topic-communities/1.0", NETWORK_CONTRACT]),
    ("topic-map-evaluation", "agreement of a topic-map partition with reference classifications (NMI, ARI, purity)",
     "statistical", ["sc-library-topic-regions", "sc-library-reference-classifications"],
     ["sc-library-topic-map-evaluation/1.0", BENCHMARK_CONTRACT]),
)


def provider_profile(host: str = "provider-managed") -> dict[str, Any]:
    """Core ``ComputationalProviderProfile`` for this package. ``proposed``: not registered in any running Core."""
    _host(host)
    caps = [{
        "capability_id": f"{NS}:capability:{cid}", "operation": op, "engine_kind": kind,
        "input_types": inputs, "output_types": outputs,
        "supports_units": False, "supports_exact_arithmetic": False, "supports_seed_control": False,
        "supports_assumptions": True, "output_requires_provenance": True, "output_is_not_automatically_evidence": True,
    } for cid, op, kind, inputs, outputs in CAPABILITIES]
    return {
        "profile_id": f"{NS}:provider:sc-library-analysis:{host}",
        "display_name": "Sustainable Catalyst Library specialist corpus and bibliometric analysis",
        "provider_registry_ref": None,
        "registry_binding_state": "proposed",
        "implementation_state": "proposed",
        "engine_kinds": sorted({c["engine_kind"] for c in caps}),
        "execution_host": host,
        "capabilities": caps,
        "runtime_or_service_version": f"sc-library-analysis {PACKAGE_VERSION}",
        "reference_profile_only": True, "connectivity_verified": False, "execution_authorized_by_core": False,
        "provider_output_establishes_truth": False, "provider_output_auto_promotes_evidence": False,
    }


def provider_run(capability: str, output: dict[str, Any], *, host: str, inputs: list[dict[str, Any]],
                 runtime_version: str, library_commit: str, completed_at: str, parameters: dict[str, Any] | None = None,
                 requested_by_product: str = "sustainable-catalyst-library") -> dict[str, Any]:
    """Core request and result envelopes (plus environment and assumption set) for one completed Library run.

    ``inputs`` are ``{"input_id", "object_ref", "role", "content_hash"?}`` bindings chosen by the caller. The result
    payload carries the Library output's own schema and fingerprint, not a copy of the output. For runs inside Workspace
    the legacy analytical result provenance envelope is added; its boundary declares Workspace execution, so it is never
    produced for runs on the Library service.
    """
    profile = provider_profile(host)
    cap_id = f"{NS}:capability:{capability}"
    cap = next((c for c in profile["capabilities"] if c["capability_id"] == cap_id), None)
    if cap is None:
        raise ValueError(f"unknown capability: {capability}")
    if not inputs:
        raise ValueError("at least one input binding is required")
    params = dict(parameters or {})
    versions = {"sc-library-analysis": PACKAGE_VERSION, "library_commit": library_commit, "core_contract_commit": CORE_COMMIT}
    env_basis = {"profile": profile["profile_id"], "runtime": runtime_version, "versions": versions}
    environment = {
        "environment_id": _id("environment", env_basis), "provider_profile_id": profile["profile_id"],
        "runtime_or_service_version": runtime_version, "package_or_model_versions": versions,
        "container_or_endpoint_ref": None, "locale": None, "timezone": "UTC",
        "determinism_class": "deterministic", "environment_fingerprint_sha256": fingerprint(env_basis),
    }
    assumption_set = {
        "assumption_set_id": _id("assumptions", params),
        "assumptions": sorted(f"{k}={_canon(v)}" for k, v in params.items()),
        "unit_system": None, "precision_policy": "values rounded to 6 decimal places where reported",
        "tolerance": None, "random_seed": None, "assumptions_are_declared_not_inferred": True,
    }
    bindings = [{"input_id": b["input_id"], "object_ref": b["object_ref"], "role": b["role"], "unit": None,
                 "content_hash": b.get("content_hash"), "source_provenance_ref": b.get("source_provenance_ref")}
                for b in sorted(inputs, key=lambda b: b["input_id"])]
    output_fp = fingerprint(output)
    request = {
        "request_id": _id("request", {"cap": cap_id, "inputs": bindings, "params": params, "env": environment["environment_id"]}),
        "provider_profile_id": profile["profile_id"], "capability_id": cap_id, "operation": cap["operation"],
        "inputs": bindings, "assumption_set_id": assumption_set["assumption_set_id"],
        "environment_id": environment["environment_id"], "requested_by_product": requested_by_product,
        "external_execution_ref": None,
        # Fixed by the v1 contract: envelopes are reference records; Core never executes them.
        "reference_fixture_only": True, "core_executes_request": False, "request_is_not_evidence": True,
    }
    result = {
        "result_id": _id("result", {"request": request["request_id"], "output": output_fp}),
        "request_id": request["request_id"], "provider_profile_id": profile["profile_id"], "state": "completed",
        "result_payload": {"library_schema": output.get("schema"), "output_fingerprint_sha256": output_fp,
                           "completed_at": completed_at, "parameters": params},
        "diagnostics": [], "artifacts": [], "external_execution_ref": None, "external_execution_performed": False,
        "reference_fixture_only": True, "provenance_complete": True,
        "result_establishes_truth": False, "result_auto_promotes_evidence": False,
    }
    run = {"provider_profile": profile, "environment": environment, "assumption_set": assumption_set,
           "request": request, "result": result}
    if host == "workspace":
        run["analytical_result_provenance"] = {
            "schema_version": "1.0.0", "result_type": cap["output_types"][0], "core_contract": LEGACY_RESULT_CONTRACT,
            "request_ref": request["request_id"], "result_ref": result["result_id"],
            "provider_ref": profile["profile_id"], "provider_version": PACKAGE_VERSION, "runtime": runtime_version,
            "execution_host": "workspace", "analysis_type": capability, "method_ref": cap_id,
            "external_execution_ref": None, "workspace_receipt_ref": None, "environment_ref": environment["environment_id"],
            "status": "completed", "output_refs": [f"{NS}:output:{output_fp}"], "estimate_refs": [],
            "uncertainty_refs": [], "diagnostic_refs": [], "artifact_refs": [], "warnings": [], "errors": [],
            "provenance": {"inputs": bindings, "parameters": params, "versions": versions},
            "completed_at": completed_at,
            "boundary": {"core_records_result_but_does_not_execute": True, "workspace_execution_required": True,
                         "human_review_required": True, "result_does_not_certify_scientific_validity": True},
        }
    return run


# ------------------------------------------------------------------------------------ network structure (SC-015)

def network_policy() -> dict[str, Any]:
    return {
        "network_analysis_policy_id": f"{NS}:network-policy:v1",
        "require_algorithm_and_parameter_provenance": True, "require_edge_epistemic_state": True,
        "require_immutable_input_snapshot": True, "require_metric_semantics": True,
        "require_community_method_provenance": True, "require_motif_definition_provenance": True,
        "centrality_can_establish_importance": False, "bridge_score_can_establish_influence": False,
        "community_membership_can_establish_affiliation": False, "motif_participation_can_establish_coordination": False,
        "structural_equivalence_can_establish_identity": False, "network_structure_can_establish_causality": False,
        "network_analysis_can_establish_wrongdoing": False, "metadata": {"provider": "sc-library-analysis"},
    }


def _edge(kind: str, a: str, b: str, weight: float, semantics: str, provenance: list[str], meta: dict[str, Any]) -> dict[str, Any]:
    a, b = sorted((a, b))
    item = f"{NS}:{kind}:{fingerprint([a, b])[:24]}"
    return {
        "network_edge_projection_id": f"{item}:projection", "subject_entity_ref": a, "object_entity_ref": b,
        "relationship_type": kind, "epistemic_state": "candidate",
        # The Library measure item is the upstream object; it is a candidate, never a source-observed relationship.
        "source_observed_relationship_ref": None, "connection_candidate_ref": item,
        "connection_hypothesis_ref": None, "promotion_gate_ref": None,
        "weight": weight, "weight_semantics": semantics, "provenance_refs": sorted(set(provenance)),
        "edge_projection_is_not_graph_fact": True, "analytical_inclusion_does_not_promote_relationship": True,
        "metadata": meta,
    }


def _snapshot_and_run(kind: str, edges: list[dict[str, Any]], *, input_ref: str, algorithm: str,
                      parameters: dict[str, Any], run_at: str) -> dict[str, Any]:
    if not edges:
        return {"policy": network_policy(), "edge_projections": [], "structure_snapshot": None, "analysis_run": None,
                "note": "no edges at these parameters; Core snapshots require at least one edge"}
    entities = sorted({e["subject_entity_ref"] for e in edges} | {e["object_entity_ref"] for e in edges})
    snap = {
        "network_structure_snapshot_id": _id(f"{kind}-snapshot", {"input": input_ref, "params": parameters, "edges": [e["network_edge_projection_id"] for e in edges]}),
        "entity_refs": entities, "edge_projection_refs": [e["network_edge_projection_id"] for e in edges],
        # Upstream snapshot is the Library input (citations or corpus graph) the measures were computed from.
        "relationship_discovery_snapshot_ref": input_ref, "directed": False, "multigraph": False,
        "valid_at": None, "created_at": run_at, "immutable_snapshot": True, "preserves_epistemic_edge_state": True,
        "snapshot_is_analytical_view_not_evidence_graph": True, "metadata": {"edge_kind": kind},
    }
    run = {
        "network_analysis_run_id": _id(f"{kind}-run", {"snapshot": snap["network_structure_snapshot_id"], "algorithm": algorithm}),
        "network_structure_snapshot_ref": snap["network_structure_snapshot_id"],
        "network_analysis_policy_ref": network_policy()["network_analysis_policy_id"],
        "runtime_ref": f"{NS}:runtime:sc-library-analysis:{PACKAGE_VERSION}", "algorithm_name": algorithm,
        "algorithm_version": PACKAGE_VERSION, "parameters": parameters, "random_seed": None,
        "started_at": run_at, "completed_at": run_at, "provenance_refs": [input_ref],
        "runtime_may_mutate_evidence_graph": False, "runtime_may_promote_relationships": False, "metadata": {},
    }
    return {"policy": network_policy(), "edge_projections": edges, "structure_snapshot": snap, "analysis_run": run}


def shared_reference_network(measures: dict[str, Any], *, input_ref: str, run_at: str) -> dict[str, Any]:
    """Coupling and co-citation pairs as Core candidate edge projections with snapshot and analysis run each."""
    if measures.get("schema") != "sc-library-shared-reference-measures/1.0":
        raise ValueError("expected sc-library-shared-reference-measures/1.0")
    params = dict(measures["parameters"])
    coupling = [_edge("bibliographic-coupling", x["a"], x["b"], x["salton"],
                      "Salton cosine of shared documented references (0-1); citation overlap only, not agreement or topical equivalence",
                      [f"{NS}:citation-reference:{e}" for e in x["evidence"]],
                      {"shared_references": x["shared"], "jaccard": x["jaccard"], "idf": x["idf"], "series_relation": x["relation"]})
                for x in measures["coupling"]["items"]]
    cocitation = [_edge("co-citation", x["a"], x["b"], float(x["count"]),
                        "number of publications citing both works; co-citation only, not agreement",
                        [f"{NS}:citing-publication:{p}" for p in x["evidence"]], {"co_citing_publications": x["count"]})
                  for x in measures["cocitation"]["items"]]
    return {
        "contract": NETWORK_CONTRACT, "core_commit": CORE_COMMIT,
        "coupling": _snapshot_and_run("bibliographic-coupling", coupling, input_ref=input_ref,
                                      algorithm="bibliographic-coupling", parameters=params, run_at=run_at),
        "cocitation": _snapshot_and_run("co-citation", cocitation, input_ref=input_ref,
                                        algorithm="co-citation", parameters=params, run_at=run_at),
        "foundational_works": measures.get("foundational_works", []),
        "interpretation": measures.get("interpretation"),
    }


def topic_region_network(analysis: dict[str, Any], cooccurrence_edges: list[dict[str, Any]], *, input_ref: str,
                         run_at: str, min_cooccurrence_evidence: int = 2) -> dict[str, Any]:
    """Topic regions (connected components over repeated co-occurrence) as a Core community detection run.

    ``analysis`` is the corpus maps' ``_multi_publication_analysis`` output; ``cooccurrence_edges`` the same edge items
    it was computed from. The edges that merged regions become candidate projections; publication topic overlap
    (Jaccard) is a second candidate edge set.
    """
    regions = analysis["topic_regions"]
    topic_ids = {t for r in regions for t in r["topic_ids"]}
    merge = []
    for e in cooccurrence_edges:
        if e.get("relationship_basis") not in {"publication-topic-cooccurrence", "source-span-cooccurrence"}:
            continue
        a, b = str(e.get("source")), str(e.get("target"))
        n = int(e.get("evidence_count") or round(float(e.get("weight") or 0.0)))
        if a in topic_ids and b in topic_ids and a != b and n >= min_cooccurrence_evidence:
            merge.append(_edge("topic-cooccurrence", a, b, float(n), "count of documented co-occurrences (evidence count)",
                               [input_ref], {"relationship_basis": e.get("relationship_basis")}))
    merge = sorted({x["network_edge_projection_id"]: x for x in merge}.values(), key=lambda x: x["network_edge_projection_id"])
    params = {"min_cooccurrence_evidence": min_cooccurrence_evidence,
              "bases": ["publication-topic-cooccurrence", "source-span-cooccurrence"]}
    structure = _snapshot_and_run("topic-cooccurrence", merge, input_ref=input_ref,
                                  algorithm="union-find connected components", parameters=params, run_at=run_at)
    community = assignments = None
    if structure["structure_snapshot"]:
        snap_id = structure["structure_snapshot"]["network_structure_snapshot_id"]
        community = {
            "community_detection_run_id": _id("topic-region-run", {"snapshot": snap_id, "params": params}),
            "network_structure_snapshot_ref": snap_id,
            "network_analysis_policy_ref": network_policy()["network_analysis_policy_id"],
            "algorithm_kind": "connected-components", "algorithm_name": "union-find connected components",
            "algorithm_version": PACKAGE_VERSION, "parameters": params, "random_seed": None, "run_at": run_at,
            "provenance_refs": [input_ref], "community_detection_is_descriptive_partitioning": True,
            "detected_community_is_not_affiliation": True, "metadata": {},
        }
        in_snapshot = set(structure["structure_snapshot"]["entity_refs"])
        assignments = [{
            "community_assignment_id": _id("topic-region-assignment", [community["community_detection_run_id"], t]),
            "community_detection_run_ref": community["community_detection_run_id"],
            "network_structure_snapshot_ref": snap_id, "entity_ref": t, "community_id": r["id"],
            "membership_score": None, "membership_score_semantics": None, "provenance_refs": [input_ref],
            "community_membership_is_not_affiliation": True, "community_membership_is_not_identity": True,
            "community_membership_is_not_coordination": True,
            "metadata": {"region_label": r.get("representative_label")},
        } for r in regions for t in r["topic_ids"] if t in in_snapshot]
        assignments.sort(key=lambda x: x["community_assignment_id"])
    overlap = [_edge("publication-topic-overlap", x["source"], x["target"], x["topic_jaccard"],
                     "Jaccard index of shared topics (0-1); topical overlap only, not citation or agreement",
                     [input_ref], {"shared_topic_count": x["shared_topic_count"], "explicit_citation": x["explicit_citation"]})
               for x in analysis.get("publication_relationships", [])]
    return {
        "contract": NETWORK_CONTRACT, "core_commit": CORE_COMMIT, "regions": structure,
        "community_detection_run": community, "community_assignments": assignments or [],
        "publication_overlap": _snapshot_and_run("publication-topic-overlap", overlap, input_ref=input_ref,
                                                 algorithm="topic Jaccard overlap", parameters={}, run_at=run_at),
    }


# ------------------------------------------------------------------------- evidence relations (SC-017, D-G)

# Core v4.14 EvidenceContextRelationKind for each existing value. ``None``: not exported as an evidence relation.
RELATION_MAPS: dict[str, dict[str, dict[str, Any]]] = {
    "library-evidence-matrix": {
        "supports": {"core": "supports", "exact": True},
        "qualifies": {"core": "qualifies", "exact": True},
        "contextualizes": {"core": "contextualizes", "exact": True},
        "contradicts": {"core": "challenges", "exact": False,
                        "note": "Core 'challenges'; does not identify a false claim (claim-to-claim contradiction is v4.13)"},
        "mixed": {"core": "unresolved", "exact": False,
                  "note": "mixed evidence kept as mixed in the original classification; not support"},
        "unknown": {"core": "unresolved", "exact": False, "note": "relation not established; not support"},
        "irrelevant": {"core": None, "exact": False,
                       "note": "screening decision, not an evidence relation; never exported, never unresolved"},
    },
    "workspace-evidence-link": {
        "supports": {"core": "supports", "exact": True},
        "contextualizes": {"core": "contextualizes", "exact": True},
        "challenges": {"core": "challenges", "exact": True},
        "corroborates": {"core": "corroborates", "exact": True,
                         "note": "independent corroboration only when independence is established by review"},
        "contradicts": {"core": "challenges", "exact": False,
                        "note": "Core 'challenges'; does not identify a false claim (claim-to-claim contradiction is v4.13)"},
        "derived-from": {"core": "derived-representation", "exact": False,
                         "note": "derived, therefore not independent corroboration"},
    },
}
CORE_RELATION_KINDS = ("supports", "challenges", "qualifies", "contextualizes", "corroborates", "background",
                       "derived-representation", "unresolved")


def map_relation(value: str, vocabulary: str) -> dict[str, Any]:
    """One mapping record. Unknown values are refused, not guessed."""
    table = RELATION_MAPS.get(vocabulary)
    if table is None:
        raise ValueError(f"unknown vocabulary: {vocabulary}")
    if value not in table:
        raise ValueError(f"unmapped {vocabulary} relation: {value}")
    m = table[value]
    return {"vocabulary": vocabulary, "original_relation": value, "core_relation": m["core"],
            "exported": m["core"] is not None, "exact": m["exact"], "note": m.get("note"),
            "implies_support": m["core"] == "supports", "core_contract": EVIDENCE_CONTEXT_CONTRACT}


def evidence_context_export(matrix_input: dict[str, Any], *, source_snapshot_ref: str,
                            reviewed_links: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Evidence-matrix links as Core evidence anchors (and, only where a human review supplies them, context links).

    ``matrix_input`` is the output of ``evidence_matrix_claim_support_workspace.normalize_workspace``. Every link gets
    a mapping record that keeps the original relation, directness, provenance state, conditions and rationale. An
    anchor keeps the original relation as ``upstream_stance``. A Core ``EvidenceContextLink`` needs a fit score and a
    scope judgement that the Library does not compute, so links are emitted only for entries of ``reviewed_links``
    (``claim_id``, ``evidence_id``, ``fit_score``, ``scope_match``, ``reviewer_ref``, optional
    ``independent_corroboration`` and ``state``).
    """
    if matrix_input.get("schema") != "sc-library-evidence-matrix-input/1.0":
        raise ValueError("expected normalize_workspace output (sc-library-evidence-matrix-input/1.0)")
    evidence = {e["evidence_id"]: e for e in matrix_input["evidence"]}
    group_sizes = Counter(e["independence_group"] for e in evidence.values())
    reviewed = {(r["claim_id"], r["evidence_id"]): r for r in (reviewed_links or [])}
    mappings, anchors, links, not_exported = [], [], [], []
    for link in sorted(matrix_input["links"], key=lambda x: x["link_id"]):
        ev = evidence.get(link["evidence_id"])
        if ev is None:
            continue  # dangling link: reported by the matrix itself
        m = map_relation(link["relationship"], "library-evidence-matrix")
        m.update({"link_id": link["link_id"], "claim_id": link["claim_id"], "evidence_id": link["evidence_id"],
                  "source_context": {"directness": link["directness"], "conditions": link["conditions"],
                                     "rationale": link["rationale"], "locator": link["locator"],
                                     "asserted_by": link["asserted_by"], "asserted_at": link["asserted_at"]},
                  "uncertainty": {"provenance_state": ev["provenance_state"],
                                  "relation_established": link["relationship"] not in {"unknown", "mixed"}},
                  "provenance": {"evidence_record": ev["record_id"] or ev["citation_id"] or ev["dataset_id"] or ev["uri"],
                                 "source_id": ev["source_id"], "matrix_input": matrix_input["workspace_input_id"]}})
        mappings.append(m)
        if not m["exported"]:
            not_exported.append({"link_id": link["link_id"], "original_relation": link["relationship"], "reason": m["note"]})
            continue
        anchor_id = _id("evidence-anchor", [link["claim_id"], link["evidence_id"]])
        unresolved = [f"{NS}:unresolved-relation:{link['link_id']}"] if m["core_relation"] == "unresolved" else []
        anchors.append({
            "anchor_id": anchor_id,
            "evidence_record_ref": f"{NS}:evidence:{link['evidence_id']}",
            "claim_ref": f"{NS}:claim:{link['claim_id']}",
            "source_context_ref": f"{NS}:source:{ev['source_id'] or ev['evidence_id']}",
            "source_snapshot_ref": source_snapshot_ref,
            "evidence_type": ev["kind"] if len(ev["kind"]) >= 3 else "other",
            "upstream_stance": link["relationship"],          # the original Library value, unchanged
            "upstream_review_status": "human-asserted-not-reviewed",
            "materialization_state": "reference-fixture",
            # Never assumed independent: a shared independence group is source-related, a single one is unknown.
            "independence_state": "source-related" if group_sizes[ev["independence_group"]] > 1 else "unknown",
            "derived_from_evidence_record_ref": None, "qualification_refs": [], "unresolved_refs": unresolved,
            "upstream_review_status_remains_authoritative": True, "anchor_does_not_establish_claim_truth": True,
        })
        r = reviewed.get((link["claim_id"], link["evidence_id"]))
        if r is not None:
            if not r.get("reviewer_ref"):
                raise ValueError("a reviewed link requires reviewer_ref")
            links.append({
                "link_id": _id("evidence-context-link", [anchor_id, r["reviewer_ref"]]),
                "claim_ref": f"{NS}:claim:{link['claim_id']}", "evidence_anchor_ref": anchor_id,
                "relation_assessment_ref": None, "contextual_relation": m["core_relation"],
                "fit_score": float(r["fit_score"]), "scope_match": bool(r["scope_match"]),
                "independent_corroboration": bool(r.get("independent_corroboration", False)),
                "qualification_refs": [], "unresolved_refs": unresolved,
                "state": r.get("state", "reviewed"), "reviewer_ref": r["reviewer_ref"],
                "link_is_interpretive_bridge_not_evidence_review": True,
            })
    per_evidence = Counter(a["evidence_record_ref"] for a in anchors)
    return {
        "contract": EVIDENCE_CONTEXT_CONTRACT, "core_commit": CORE_COMMIT,
        "relation_mappings": mappings, "evidence_anchors": anchors, "evidence_context_links": links,
        "not_exported": not_exported,
        "links_without_review": len(anchors) - len(links),
        # A Core v4.14 bundle allows one anchor per evidence record; evidence linked to several claims needs one
        # bundle per claim when it is assembled in Core.
        "evidence_records_with_several_claims": sorted(k for k, n in per_evidence.items() if n > 1),
    }


# ---------------------------------------------------------------------------- accepted research gaps (SC-016)

GAP_TYPE_MAP = {
    "methodology-diversity-gap": "method",
    "corpus-relative-temporal-coverage-gap": "time",
    "indexed-evidence-linkage-gap": "other",  # a linkage gap in the analysed graph, not a data gap in the literature
}


def gap_promotion_payload(candidate: dict[str, Any], *, reviewer_ref: str, decision: str,
                          review_note: str = "") -> dict[str, Any]:
    """Payload for Core cross-study synthesis ``add_gap`` for one candidate a person has reviewed and accepted.

    Building the payload does not promote anything: the explicit, authorized promotion action (Workspace, B8/B9) sends
    it. Only ``decision == "accepted"`` with a named reviewer produces a payload. Priority stays ``unspecified``: the
    Library's "review" marker is not a priority.
    """
    if candidate.get("schema") != "sc-library-research-gap-candidate/1.0" or not candidate.get("candidate_only"):
        raise ValueError("expected an sc-library-research-gap-candidate/1.0 candidate")
    if decision != "accepted":
        raise ValueError("only an accepted candidate can be prepared for promotion")
    if not reviewer_ref:
        raise ValueError("promotion requires reviewer_ref")
    if candidate["kind"] not in GAP_TYPE_MAP:
        raise ValueError(f"unmapped gap kind: {candidate['kind']}")
    return {
        "gap_key": candidate["id"],
        "gap_type": GAP_TYPE_MAP[candidate["kind"]],
        "description_text": f"{candidate['label']}. {candidate['caveat']}",
        "declared_priority": "unspecified",
        "status": "open",
        "evidence_refs": [f"{NS}:record:{r}" for r in candidate.get("record_ids", [])],
        "provenance": {
            "library_candidate": {"id": candidate["id"], "kind": candidate["kind"], "schema": candidate["schema"],
                                  "scope": candidate.get("scope"), "topics": candidate.get("topics", []),
                                  "basis": candidate.get("basis", {}), "library_priority_marker": candidate.get("priority"),
                                  "fingerprint_sha256": fingerprint(candidate)},
            "requires_external_verification": bool(candidate.get("requires_external_verification", True)),
            "gap_signal_proves_global_absence": False,
            "review": {"decision": decision, "reviewer_ref": reviewer_ref, "note": review_note},
            "provider": {"package": "sc-library-analysis", "version": PACKAGE_VERSION, "core_commit": CORE_COMMIT},
            "decision_record": "SC-016",
        },
        "created_by": reviewer_ref,
    }


# ---------------------------------------------------------------------------- topic-map evaluation (B7)

_METRICS = {
    "nmi": ("Normalized mutual information (arithmetic mean normalisation)", "Strehl and Ghosh 2002; arithmetic mean as in scikit-learn"),
    "ari": ("Adjusted Rand index", "Hubert and Arabie 1985"),
    "purity": ("Cluster purity", "Manning, Raghavan and Schuetze 2008, section 16.3"),
}


def topic_map_evaluation_metrics(evaluation: dict[str, Any]) -> dict[str, Any]:
    """Core ``EvaluationMetricDefinition`` and ``EvaluationMetricResult`` objects for one B7 evaluation.

    Only these model-neutral objects of Core's evaluation contract are used: its evaluation run and benchmark result
    require an AI model version, and a topic map is not an AI model. Provenance of the run is the provider result
    envelope (``provider_run``). Direction is ``informational``: agreement with editorial classifications is
    descriptive, so a higher value is not declared better.
    """
    if evaluation.get("schema") != "sc-library-topic-map-evaluation/1.0":
        raise ValueError("expected sc-library-topic-map-evaluation/1.0")
    definitions, results = [], []
    for ref_name, ref in sorted(evaluation["references"].items()):
        for key, (name, method) in _METRICS.items():
            metric_id = f"{NS}:metric:{key}:{ref_name}"
            definitions.append({
                "metric_id": metric_id, "name": f"{name} against {ref_name}", "task": "other",
                "direction": "informational", "unit": None, "target_value": None, "threshold": None,
                "aggregation": "none", "method_ref": method,
                "implementation_ref": f"sc_library_analysis.topic_map_evaluation.{key} {PACKAGE_VERSION}",
                "implementation_sha256": None,
                "metadata": {"reference_classification": ref_name, "descriptive_validation_only": True},
            })
            results.append({
                "metric_ref": metric_id, "value": ref[key], "passed": None, "sample_count": ref["items_evaluated"],
                "confidence_interval": None,
                "metadata": {"partition": evaluation["partition"],
                             "partition_fingerprint_sha256": evaluation["partition_fingerprint_sha256"],
                             "parameters": evaluation["parameters"],
                             "items_without_reference_label": ref["items_without_reference_label"],
                             "agreement_is_scientific_validity": False},
            })
    return {"contract": BENCHMARK_CONTRACT, "core_commit": CORE_COMMIT,
            "metric_definitions": definitions, "metric_results": results}


# ---------------------------------------------------------------------------------------------- topic communities (D-J)

def topic_community_network(result: dict[str, Any], cooccurrence_edges: list[dict[str, Any]], *, input_ref: str,
                            run_at: str) -> dict[str, Any]:
    """Any ``topic_communities`` result (Leiden or the connected-components baseline) as Core objects.

    Reuses the network adapters above: qualifying co-occurrence pairs become candidate edge projections in one immutable
    snapshot; the run is a Core ``CommunityDetectionRun`` with the method's own ``algorithm_kind``, explicit
    parameters, the recorded seed and the input fingerprint; each topic in the snapshot gets a
    ``CommunityAssignment`` whose ``membership_score`` is its stability (when stability was measured). Topics without
    a qualifying edge cannot enter a Core snapshot and are counted, not dropped silently. Publication memberships stay
    in the Library result: Core assignments describe snapshot entities. Nothing is promoted.
    """
    from .topic_communities import CONTRACT, pair_evidence
    if result.get("schema") != CONTRACT:
        raise ValueError(f"expected {CONTRACT}")
    threshold = result["parameters"]["min_cooccurrence"]
    edges = [_edge("topic-cooccurrence", a, b, float(n),
                   "largest documented co-occurrence count among the co-occurrence bases (evidence count); inferred topic proximity, not evidence",
                   [input_ref], {"evidence_count": n})
             for (a, b), n in sorted(pair_evidence(cooccurrence_edges).items()) if n >= threshold]
    method = result["method"]
    params = {**result["parameters"], "stability_runs": len(result["stability_seeds"]) or 1,
              "min_secondary_share": result["min_secondary_share"],
              "input_fingerprint_sha256": result["input_fingerprint_sha256"]}
    structure = _snapshot_and_run("topic-cooccurrence", edges, input_ref=input_ref, algorithm=method["name"],
                                  parameters=params, run_at=run_at)
    out = {"contract": NETWORK_CONTRACT, "core_commit": CORE_COMMIT, **structure,
           "community_detection_run": None, "community_assignments": [], "topics_outside_snapshot": 0,
           "guardrails": dict(result["guardrails"])}
    snap = structure["structure_snapshot"]
    if not snap:
        out["topics_outside_snapshot"] = len(result["topic_memberships"])
        return out
    run_id = _id("topic-community-run", {"snapshot": snap["network_structure_snapshot_id"], "params": params,
                                          "seed": result["seed"], "method": method["kind"]})
    out["community_detection_run"] = {
        "community_detection_run_id": run_id, "network_structure_snapshot_ref": snap["network_structure_snapshot_id"],
        "network_analysis_policy_ref": network_policy()["network_analysis_policy_id"],
        "algorithm_kind": method["kind"], "algorithm_name": method["name"],
        "algorithm_version": method["implementation_version"], "parameters": params, "random_seed": result["seed"],
        "run_at": run_at, "provenance_refs": [input_ref], "community_detection_is_descriptive_partitioning": True,
        "detected_community_is_not_affiliation": True,
        "metadata": {"metric": method["metric"], "pinned_version": method["pinned_version"],
                     "requested_method": method["requested"], "fallback_reason": method["fallback_reason"],
                     "stability_seeds": result["stability_seeds"], "package_version": PACKAGE_VERSION},
    }
    in_snapshot = set(snap["entity_refs"])
    semantics = result.get("stability_semantics")
    for topic, m in sorted(result["topic_memberships"].items()):
        if topic not in in_snapshot:
            out["topics_outside_snapshot"] += 1
            continue
        score = m["stability"] if semantics else None
        out["community_assignments"].append({
            "community_assignment_id": _id("topic-community-assignment", [run_id, topic]),
            "community_detection_run_ref": run_id, "network_structure_snapshot_ref": snap["network_structure_snapshot_id"],
            "entity_ref": topic, "community_id": m["community"],
            "membership_score": score, "membership_score_semantics": semantics if score is not None else None,
            "provenance_refs": [input_ref], "community_membership_is_not_affiliation": True,
            "community_membership_is_not_identity": True, "community_membership_is_not_coordination": True,
            "metadata": {"inferred_topic_relationship": True},
        })
    return out
