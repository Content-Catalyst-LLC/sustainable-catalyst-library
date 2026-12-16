from __future__ import annotations

from contextlib import asynccontextmanager, suppress
import asyncio
from datetime import datetime, timezone
import json
import logging
from time import perf_counter
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from . import __version__
from .db import close_pool, get_pool, initialize_database
from .models import EdgeBatch, IntegrityAuditRequest, PruneRequest, RecordBatch
from .query import explorer_bootstrap, facets, get_record, graph_neighborhood, related_records, stats, timeline
from .hybrid_retrieval import hybrid_search_records
from .representation_search import (
    representation_descriptor, representation_search_readiness, semantic_text_search, similar_records,
)
from .semantic import embedding_jobs_status, process_embedding_jobs_once, semantic_readiness, default_embedding_client
from .embedding_governance import (
    claim_workspace_handoff, complete_workspace_handoff, current_embedding_specification,
    embedding_governance_readiness, fail_workspace_handoff, prepare_workspace_handoffs,
    queue_embedding_backfill, workspace_handoff_status,
)
from .citation_graph import (
    CitationCreateRequest, CoreScholarlyCitationHandoffRequest, citation_graph, citation_readiness,
    enqueue_core_scholarly_citation, import_record_metadata_citations, list_citations, upsert_citation,
)
from .research_extraction import (
    CandidatePromotionRequest, CandidateReviewRequest, ExtractionRequest,
    enqueue_core_candidate, extract_record_candidates, extraction_readiness, list_candidates, review_candidate,
)
from .publication_visualizations import (
    VisualizationBuildRequest, VisualizationCoreHandoffRequest, VisualizationReviewRequest,
    build_publication_visualizations, enqueue_core_visualization, get_publication_visualization,
    list_publication_visualizations, review_publication_visualization, visualization_readiness,
)
from .publication_knowledge_maps import build_publication_knowledge_map, knowledge_map_readiness
from .publication_corpus_maps import build_publication_corpus_knowledge_map
from .publication_embedding_maps import (
    build_publication_embedding_map, embedding_map_readiness, semantic_neighborhood,
)
from .visual_research_sessions import build_visual_research_session_package
from .visual_evidence_trace import build_visual_evidence_trace
from .research_graph_pathfinding import find_research_paths, query_research_graph
from .native_graph_runtime import NATIVE_GRAPH_CONTRACT, NATIVE_QUERY_CONTRACT, native_graph_runtime_status
from .native_graph_query import query_native_graph
from .scientific_document_intelligence import build_scientific_document_intelligence, load_scientific_document_intelligence
from .source_identity_resolution import build_source_identity_analysis
from .retrieval_evaluation import (
    adaptive_rerank, build_adaptive_ranking_profile, evaluate_retrieval, rerank_results,
)
from .neural_reranking import (
    default_reranker_client, evaluate_reranking, rerank_candidates, reranking_readiness,
)
from .temporal_knowledge import temporal_request, knowledge_snapshot, compare_snapshots
from .methodology_intelligence import methodology_request
from .research_gap_novelty import research_gap_novelty_request
from .literature_review import literature_review_request, build_literature_review
from .living_evidence import living_evidence_request, build_living_evidence
from .ingestion_job_fabric import ingestion_fabric_status, submit_ingestion_job, list_ingestion_jobs, get_ingestion_job, cancel_ingestion_job
from .durable_job_queue import (
    JOB_CONTRACT as RESEARCH_JOB_CONTRACT, READINESS_CONTRACT as EXECUTION_FABRIC_READINESS_CONTRACT,
    build_job_package, cancel_job as cancel_research_job, complete_job as complete_research_job,
    execution_fabric_readiness, fail_job as fail_research_job, get_job as get_research_job,
    heartbeat_job as heartbeat_research_job, lease_next_job, list_jobs as list_research_jobs,
    recover_expired_leases, start_job as start_research_job, submit_job as submit_research_job,
    validate_job_payload,
)
from .specialized_worker_runtime import (
    worker_profiles, validate_worker_profile, register_worker, heartbeat_worker, get_worker, list_workers,
    quarantine_worker, release_worker, lease_for_worker, isolate_worker_failure, list_dead_letters, worker_readiness,
)
from .artifact_storage import (
    ARTIFACT_CONTRACT as RESEARCH_ARTIFACT_CONTRACT, READINESS_CONTRACT as ARTIFACT_STORAGE_READINESS_CONTRACT,
    artifact_storage_readiness, build_artifact_manifest, get_artifact, persist_artifact, read_artifact_bytes,
    set_lifecycle as set_artifact_lifecycle, validate_artifact_payload, verify_artifact,
)
from .checkpointed_pipeline import (
    PIPELINE_CONTRACT as RESEARCH_PIPELINE_CONTRACT, READINESS_CONTRACT as PIPELINE_ENGINE_READINESS_CONTRACT,
    build_pipeline_package, build_run_plan, get_pipeline_run, persist_pipeline, pipeline_readiness,
    resume_pipeline_run, start_pipeline_run, validate_pipeline,
)
from .distributed_compute_broker import (
    BROKER_READINESS_CONTRACT as COMPUTE_BROKER_READINESS_CONTRACT,
    capability_catalog as compute_capability_catalog, broker_readiness as compute_broker_readiness,
    capture_runtime_observations, plan_compute, runtime_observability, submit_compute, validate_compute_request,
)
from .research_corpus_builder import build_research_corpus, export_research_corpus
from .unified_runtime_contract import (
    EXECUTION_ENVELOPE_SCHEMA,
    ROUTING_DECISION_SCHEMA,
    RUNTIME_CONTRACT,
    execute_runtime,
    resolve_runtime,
    runtime_contract_status,
)
from .execution_lineage import (
    REPRODUCIBILITY_RECORD_SCHEMA,
    RUNTIME_VERIFICATION_SCHEMA,
    create_reproducibility_record,
    execution_environment_snapshot,
    reproducibility_status,
    verify_reproducibility,
)
from .repository import delete_record, ingest_edges, ingest_records
from .security import constant_time_equal, sha256_hex, sign_request, valid_timestamp
from .settings import settings
from .operations import integrity_audit, operations_status, prune_records
from .institutional_sources import InstitutionalSourceError, build_registry
from .global_source_federation import registry as global_source_federation_registry
from .original_language_corpus import (
    CAPTURE_CONTRACT as ORIGINAL_LANGUAGE_CAPTURE_CONTRACT,
    CORPUS_CONTRACT as ORIGINAL_LANGUAGE_CORPUS_CONTRACT,
    READINESS_CONTRACT as ORIGINAL_LANGUAGE_READINESS_CONTRACT,
    build_capture_package,
    get_capture as get_original_language_capture,
    ingest_capture as ingest_original_language_capture,
    readiness as original_language_corpus_readiness,
    validate_capture_payload,
)
from .ocr_htr_transcription_lineage import (
    LINEAGE_CONTRACT as OCR_HTR_TRANSCRIPTION_LINEAGE_CONTRACT,
    READINESS_CONTRACT as OCR_HTR_TRANSCRIPTION_READINESS_CONTRACT,
    RUN_CONTRACT as TEXT_DERIVATION_RUN_CONTRACT,
    build_derivation_package,
    get_derivation as get_text_derivation_run,
    ingest_derivation as ingest_text_derivation,
    readiness as ocr_htr_transcription_readiness,
    validate_derivation_payload,
)
from .cross_language_resolution import (
    AUTHORITY_CONTRACT as CROSS_LANGUAGE_AUTHORITY_CONTRACT,
    CASE_CONTRACT as ENTITY_RESOLUTION_CASE_CONTRACT,
    DECISION_CONTRACT as ENTITY_RESOLUTION_DECISION_CONTRACT,
    READINESS_CONTRACT as CROSS_LANGUAGE_RESOLUTION_READINESS_CONTRACT,
    build_authority_package as build_cross_language_authority_package,
    build_resolution_case,
    generate_candidates as generate_entity_resolution_candidates,
    get_resolution_case,
    ingest_authority_registry,
    ingest_resolution_case,
    ingest_resolution_decision,
    readiness as cross_language_resolution_readiness,
    validate_authority_payload as validate_cross_language_authority_payload,
    validate_decision_payload,
)
from .source_transparency import (
    SIGNAL_CONTRACT as SOURCE_QUALITY_SIGNAL_CONTRACT,
    PROFILE_CONTRACT as SOURCE_TRANSPARENCY_PROFILE_CONTRACT,
    POLICY_CONTRACT as USER_TRUST_POLICY_CONTRACT,
    READINESS_CONTRACT as SOURCE_TRANSPARENCY_READINESS_CONTRACT,
    build_signal as build_source_quality_signal, build_profile as build_source_transparency_profile,
    build_policy as build_user_trust_policy, evaluate_policy as evaluate_user_trust_policy,
    ingest_signal as ingest_source_quality_signal, ingest_profile as ingest_source_transparency_profile,
    ingest_policy as ingest_user_trust_policy, readiness as source_transparency_readiness,
    validate_signal as validate_source_quality_signal, validate_profile as validate_source_transparency_profile,
    validate_policy as validate_user_trust_policy,
)
from .global_knowledge_federation import (
    CERTIFICATION_CONTRACT as GLOBAL_KNOWLEDGE_FEDERATION_CERTIFICATION_CONTRACT,
    READINESS_CONTRACT as GLOBAL_KNOWLEDGE_FEDERATION_READINESS_CONTRACT,
    build_certification as build_global_knowledge_federation_certification,
    ingest_certification as ingest_global_knowledge_federation_certification,
    readiness as global_knowledge_federation_readiness,
    validate_certification_payload as validate_global_knowledge_federation_certification,
)
from .independent_api import (
    CONTRACT as LIBRARY_API_SERVICE_CONTRACT, READINESS_CONTRACT as LIBRARY_API_READINESS_CONTRACT,
    capability_catalog as library_api_capability_catalog, error_envelope as library_api_error_envelope,
    page_envelope as library_api_page_envelope, persist_service_contract as persist_library_api_service_contract,
    readiness as library_api_readiness, route_catalog as library_api_route_catalog,
    service_contract as library_api_service_contract, validate_service_contract as validate_library_api_service_contract,
)
from .web_application import application_contract as library_web_application_contract, readiness as library_web_readiness
from .wordpress_thin_adapter import (
    contract as wordpress_thin_adapter_contract,
    readiness as wordpress_thin_adapter_readiness,
    consolidation_manifest as wordpress_thin_adapter_consolidation,
    certify_consolidation as certify_wordpress_thin_adapter_consolidation,
)
from .independent_application_certification import (
    contract as independent_application_contract,
    readiness as independent_application_readiness,
    build_certification as build_independent_application_certification,
)
from .independent_library_product import (
    contract as independent_library_product_contract,
    readiness as independent_library_product_readiness,
    release_manifest as independent_library_product_release,
)
from .research_interface import (
    contract as independent_research_interface_contract,
    readiness as independent_research_interface_readiness,
    bootstrap as independent_research_interface_bootstrap,
    search as independent_research_interface_search,
    record_context as independent_research_interface_record,
    owner_workspace as independent_research_interface_owner,
)
from .navigation_service import (
    contract as unified_navigation_contract,
    readiness as unified_navigation_readiness,
    bootstrap as unified_navigation_bootstrap,
    resolve_route as resolve_unified_navigation_route,
)
from .saved_workspaces import (
    contract as saved_workspaces_contract,
    readiness as saved_workspaces_readiness,
    workspace_for_owner as saved_workspace_for_owner,
    project_context as saved_workspace_project_context,
    save_project as save_workspace_project,
    save_working_set as save_workspace_working_set,
    save_search as save_workspace_search,
    save_collection as save_workspace_collection,
    save_collection_item as save_workspace_collection_item,
)
from .public_routing import contract as public_routing_contract, readiness as public_routing_readiness, record_seo_descriptor, record_embed_descriptor
from .cross_product_integration import (
    registry_contract as cross_product_registry_contract, readiness as cross_product_integration_readiness,
    product_contract as cross_product_product_contract, validate_exchange as validate_cross_product_exchange,
    persist_binding as persist_cross_product_binding,
)
from .client_framework import contract as library_client_framework_contract, readiness as library_client_framework_readiness
from .domain_authority import contract as library_domain_authority_contract, readiness as library_domain_authority_readiness, migration_plan as library_domain_migration_plan
from .catalog_service import (
    contract as library_catalog_contract, readiness as library_catalog_readiness,
    validate_upsert_payload as validate_library_catalog_upsert,
    upsert_record as upsert_library_catalog_record,
    get_research_object as get_library_research_object,
    delete_catalog_record as delete_library_catalog_record,
)
from .research_state import (
    contract as library_research_state_contract, readiness as library_research_state_readiness,
    owner_state as library_research_owner_state, upsert_project as upsert_library_research_project,
    add_project_reference as add_library_project_reference, create_source_bundle as create_library_source_bundle,
    create_saved_search as create_library_saved_search, create_watchlist as create_library_watchlist,
    enqueue_research_item as enqueue_library_research_item, create_collection as create_library_research_collection,
    add_collection_item as add_library_research_collection_item,
)
from .source_ingestion import (
    contract as library_source_ingestion_contract, readiness as library_source_ingestion_readiness,
    normalize_payload as normalize_library_source_ingestion, ingest_normalized as ingest_library_normalized_records,
    source_state as library_source_ingestion_state,
)
from .retrieval_orchestration import (
    contract as library_retrieval_contract, readiness as library_retrieval_readiness,
    facet_snapshot as library_retrieval_facets, plan as plan_library_retrieval,
    execute as orchestrate_library_search,
)
from .advanced_discovery import (
    contract as advanced_discovery_contract,
    readiness as advanced_discovery_readiness,
    plan as plan_advanced_discovery,
    execute as execute_advanced_discovery,
    execute_project as execute_project_advanced_discovery,
)
from .global_knowledge_federation_ii import (
    contract as global_federation_ii_contract,
    readiness as global_federation_ii_readiness,
    lenses as global_federation_ii_lenses,
    source_profile as global_federation_ii_source_profile,
    plan as plan_global_federation_ii,
    discover as execute_global_federation_ii_discovery,
)
from .provenance_graph_service import (
    contract as library_provenance_graph_contract, readiness as library_provenance_graph_readiness,
    record_provenance as library_record_provenance, citations_for_record as library_record_citations,
    evidence_graph as library_evidence_graph, create_citation as create_library_citation,
    import_citations as import_library_citations, core_handoff as library_citation_core_handoff,
)
from .research_graph_navigation import (
    contract as research_graph_navigation_contract,
    readiness as research_graph_navigation_readiness,
    neighborhood as research_graph_neighborhood,
    summary as research_graph_summary,
    path as research_graph_path,
)
from .living_collections_projects import (
    contract as living_research_contract,
    readiness as living_research_readiness,
    project_brief as living_project_brief,
    collection_state as living_collection_state,
    create_living_collection,
    refresh_collection as refresh_living_collection,
    apply_refresh as apply_living_collection_refresh,
)
from .structured_evidence_objects import (
    contract as structured_evidence_contract,
    readiness as structured_evidence_readiness,
    schema_registry as structured_evidence_schema_registry,
    dataset_object as build_structured_dataset,
    table_object as build_structured_table,
    structured_evidence_object as build_structured_evidence_object,
    validate_object as validate_structured_evidence_object,
)
from .scientific_literature_intelligence import (
    contract as scientific_literature_contract,
    readiness as scientific_literature_readiness,
    schema_registry as scientific_literature_schema_registry,
    normalize_publication as normalize_scientific_publication,
    analyze_publication as analyze_scientific_publication,
    literature_set as analyze_scientific_literature_set,
    review_intelligence as analyze_scientific_literature_review,
    validate_publication as validate_scientific_publication,
)
from .research_package_publishing import (
    contract as research_package_publishing_contract,
    readiness as research_package_publishing_readiness,
    formats as research_package_export_formats,
    preview_export as preview_research_package_export,
    build_export as build_research_package_export,
    validate_export as validate_research_package_export,
    persist_export as persist_research_package_export,
)
from .institutional_repository_federation import (
    contract as institutional_repository_federation_contract,
    readiness as institutional_repository_federation_readiness,
    repository_profiles as institutional_repository_profiles,
    repository_profile as institutional_repository_profile,
    plan as plan_institutional_repository_federation,
    search as search_institutional_repository_federation,
    repository_snapshot as institutional_repository_snapshot,
    import_handoff as institutional_repository_import_handoff,
    schema_registry as institutional_repository_schema_registry,
)
from .historical_archive_primary_source import (
    contract as historical_archive_primary_source_contract,
    readiness as historical_archive_primary_source_readiness,
    schema_registry as historical_archive_primary_source_schema_registry,
    source_type_registry as historical_source_type_registry,
    normalize_date_assertion as normalize_historical_date_assertion,
    normalize_primary_source,
    provenance_chain as primary_source_provenance_chain,
    analyze_primary_source,
    compare_primary_sources,
    plan_archive_search as plan_historical_archive_search,
    build_timeline as build_historical_primary_source_timeline,
    build_primary_source_packet,
    ingestion_handoff as historical_primary_source_ingestion_handoff,
)
from .historical_archive_workspace import (
    contract as historical_archives_workspace_contract,
    readiness as historical_archives_workspace_readiness,
    bootstrap as historical_archives_workspace_bootstrap,
    search_workspace as historical_archives_workspace_search,
    source_workspace as historical_archives_source_workspace,
    compare_workspace as historical_archives_compare_workspace,
    timeline_workspace as historical_archives_timeline_workspace,
    packet_workspace as historical_archives_packet_workspace,
    handoff_workspace as historical_archives_handoff_workspace,
)
from .primary_source_comparison_criticism import (
    contract as primary_source_criticism_contract,
    readiness as primary_source_criticism_readiness,
    bootstrap as primary_source_criticism_bootstrap,
    analyze_source as primary_source_criticism_analyze,
    comparison_matrix as primary_source_criticism_matrix,
    corroboration_ledger as primary_source_corroboration_ledger,
)
from .historical_event_timeline import (
    contract as historical_event_timeline_contract,
    readiness as historical_event_timeline_readiness,
    bootstrap as historical_event_timeline_bootstrap,
    normalize_event as normalize_historical_event,
    build_timeline as build_historical_event_timeline,
    source_coverage as historical_event_source_coverage,
    compare_chronologies as compare_historical_chronologies,
)
from .research_annotation_notes import (
    contract as research_annotation_contract,
    readiness as research_annotation_readiness,
    bootstrap as research_annotation_bootstrap,
    normalize_annotation as normalize_research_annotation,
    normalize_relation as normalize_annotation_relation,
    build_notebook as build_scholarly_notebook,
    export_notes as export_scholarly_notes,
)
from .citation_bibliographic_workspace import (
    contract as citation_workspace_contract,
    readiness as citation_workspace_readiness,
    bootstrap as citation_workspace_bootstrap,
    normalize_bibliographic_item,
    build_bibliography as build_research_bibliography,
    duplicate_analysis as analyze_bibliographic_duplicates,
    export_bibliography as export_research_bibliography,
    citation_authority_handoff_preview,
)
from .research_package_composer_workspace import (
    contract as research_package_composer_contract,
    readiness as research_package_composer_readiness,
    bootstrap as research_package_composer_bootstrap,
    compose_package as compose_research_package,
    completeness_audit as research_package_completeness_audit,
    provenance_audit as research_package_provenance_audit,
    dependency_map as research_package_dependency_map,
    publishing_handoff_preview as research_package_composer_publishing_handoff_preview,
    reproducibility_handoff_preview as research_package_composer_reproducibility_handoff_preview,
    export_package_draft as export_research_package_composition,
)
from .independent_knowledge_library_platform import (
    contract as independent_knowledge_library_platform_contract,
    readiness as independent_knowledge_library_platform_readiness,
    release_manifest as independent_knowledge_library_platform_release,
    evaluate as evaluate_independent_knowledge_library_platform,
    export_certification as export_independent_knowledge_library_platform,
)
from .library7_production_consolidation_certification import (
    contract as library7_production_certification_contract,
    readiness as library7_production_certification_readiness,
    inventory as library7_production_certification_inventory,
    evaluate as evaluate_library7_production_certification,
    export_certification as export_library7_production_certification,
)
from .research_reproducibility_audit_console import (
    contract as research_reproducibility_audit_contract,
    readiness as research_reproducibility_audit_readiness,
    bootstrap as research_reproducibility_audit_bootstrap,
    build_audit_manifest as build_research_reproducibility_audit_manifest,
    integrity_audit as audit_research_integrity,
    reproducibility_audit as audit_research_reproducibility,
    lineage_audit as audit_research_reproducibility_lineage,
    drift_audit as audit_research_reproducibility_drift,
    export_bundle as export_research_reproducibility_audit,
)
from .cross_library_cross_institution_research_federation import (
    contract as cross_institution_research_federation_contract,
    readiness as cross_institution_research_federation_readiness,
    bootstrap as cross_institution_research_federation_bootstrap,
    institution_manifest as build_federated_institution_manifest,
    query_plan as build_cross_institution_research_query_plan,
    result_bundle as build_cross_institution_research_result_bundle,
    identity_candidates as detect_cross_institution_identity_candidates,
    provenance_audit as audit_cross_institution_research_provenance,
    failure_containment as audit_cross_institution_failure_containment,
    export_bundle as export_cross_institution_research_federation,
)
from .library_librarian_unified_research_intelligence import (
    contract as library_librarian_research_intelligence_contract,
    readiness as library_librarian_research_intelligence_readiness,
    bootstrap as library_librarian_research_intelligence_bootstrap,
    build_context_packet as build_library_librarian_context_packet,
    validate_context as validate_library_librarian_context,
    librarian_request as build_library_librarian_request,
    advisory_preview as preview_library_librarian_advisory,
    grounding_audit as audit_library_librarian_grounding,
    action_plan as build_library_librarian_action_plan,
    export_bundle as export_library_librarian_research_intelligence,
)
from .collaborative_research_rooms_ii import (
    contract as collaborative_research_rooms_contract,
    readiness as collaborative_research_rooms_readiness,
    bootstrap as collaborative_research_rooms_bootstrap,
    create_room as create_collaborative_research_room,
    membership_matrix as collaborative_research_room_membership,
    object_manifest as collaborative_research_room_object_manifest,
    activity_stream as collaborative_research_room_activity_stream,
    review_request as collaborative_research_room_review_request,
    review_decision as collaborative_research_room_review_decision,
    access_audit as collaborative_research_room_access_audit,
    exchange_handoff as collaborative_research_room_exchange_handoff,
    export_room as export_collaborative_research_room,
)
from .portable_research_object_exchange import (
    contract as portable_research_object_exchange_contract,
    readiness as portable_research_object_exchange_readiness,
    bootstrap as portable_research_object_exchange_bootstrap,
    wrap_object as wrap_portable_research_object,
    build_exchange as build_portable_research_object_exchange,
    validate_exchange as validate_portable_research_object_exchange,
    verify_integrity as verify_portable_research_object_exchange_integrity,
    compatibility_report as portable_research_object_exchange_compatibility,
    import_preview as portable_research_object_import_preview,
    export_exchange as export_portable_research_object_exchange,
)
from .research_package_validation_readiness import (
    contract as research_package_validation_readiness_contract,
    readiness as research_package_validation_readiness_readiness,
    bootstrap as research_package_validation_readiness_bootstrap,
    validate_package as validate_research_package_for_publication,
    completeness_audit as research_package_publication_completeness,
    provenance_audit as research_package_publication_provenance,
    review_audit as research_package_review_readiness_audit,
    publication_readiness as research_package_publication_readiness,
    publishing_handoff as research_package_publication_handoff,
    export_bundle as export_research_package_validation_readiness,
)
from .research_review_revision_versioning import (
    contract as research_review_versioning_contract,
    readiness as research_review_versioning_readiness,
    bootstrap as research_review_versioning_bootstrap,
    version_snapshot as create_research_version_snapshot,
    compare_versions as compare_research_versions,
    review_packet as build_research_review_packet,
    revision_proposal as build_research_revision_proposal,
    review_decision as record_research_review_decision,
    version_history as build_research_version_history,
    validate_chain as validate_research_version_chain,
    export_bundle as export_research_review_versioning_bundle,
)
from .research_dependency_lineage_graph import (
    contract as research_dependency_lineage_graph_contract,
    readiness as research_dependency_lineage_graph_readiness,
    bootstrap as research_dependency_lineage_graph_bootstrap,
    build_graph as build_research_dependency_lineage_graph,
    validate_graph as validate_research_dependency_lineage_graph,
    lineage as traverse_research_dependency_lineage,
    neighborhood as research_dependency_lineage_neighborhood,
    path as research_dependency_lineage_path,
    impact_analysis as research_dependency_lineage_impact_analysis,
    provenance_audit as research_dependency_lineage_provenance_audit,
    export_graph as export_research_dependency_lineage_graph,
)
from .unified_research_project_workspace import (
    contract as unified_research_project_workspace_contract,
    readiness as unified_research_project_workspace_readiness,
    bootstrap as unified_research_project_workspace_bootstrap,
    compose_project as compose_unified_research_project,
    validate_project as validate_unified_research_project,
    inventory as unified_research_project_inventory,
    authority_audit as unified_research_project_authority_audit,
    dependency_summary as unified_research_project_dependency_summary,
    handoff_manifest as unified_research_project_handoff_manifest,
    export_project as export_unified_research_project,
)
from .cross_product_research_handoff_certification import (
    contract as cross_product_research_certification_contract,
    readiness as cross_product_research_certification_readiness,
    bootstrap as cross_product_research_certification_bootstrap,
    product_contract as cross_product_research_product_contract,
    build_handoff as build_cross_product_research_handoff,
    validate_handoff as validate_cross_product_research_handoff,
    compatibility_matrix as cross_product_research_compatibility_matrix,
    failure_behavior_audit as cross_product_research_failure_audit,
    certify as certify_cross_product_research_contracts,
    export_certification as export_cross_product_research_certification,
)
from .library_workspace_research_integration import (
    contract as library_workspace_research_integration_contract,
    readiness as library_workspace_research_integration_readiness,
    bootstrap as library_workspace_research_integration_bootstrap,
    library_to_workspace_handoff,
    validate_handoff as validate_library_workspace_handoff,
    workspace_result_registration_preview,
    round_trip_audit as library_workspace_round_trip_audit,
    export_exchange as export_library_workspace_exchange,
)
from .unified_research_knowledge_graph import (
    contract as unified_research_knowledge_graph_contract,
    readiness as unified_research_knowledge_graph_readiness,
    bootstrap as unified_research_knowledge_graph_bootstrap,
    build_graph as build_unified_research_knowledge_graph,
    validate_graph as validate_unified_research_knowledge_graph,
    chain_audit as audit_unified_research_knowledge_graph_chain,
    neighborhood as unified_research_knowledge_graph_neighborhood,
    path as unified_research_knowledge_graph_path,
    export_graph as export_unified_research_knowledge_graph,
)
from .research_publication_studio import (
    contract as research_publication_studio_contract,
    readiness as research_publication_studio_readiness,
    bootstrap as research_publication_studio_bootstrap,
    build_publication_draft as build_research_publication_draft,
    section_inventory as research_publication_section_inventory,
    asset_inventory as research_publication_asset_inventory,
    citation_inventory as research_publication_citation_inventory,
    editorial_audit as research_publication_editorial_audit,
    readiness_audit as research_publication_readiness_audit,
    publishing_handoff_preview as research_publication_publishing_handoff_preview,
    export_publication_draft as export_research_publication_draft,
)
from .geospatial_place_research_workspace import (
    contract as geospatial_research_contract,
    readiness as geospatial_research_readiness,
    bootstrap as geospatial_research_bootstrap,
    inventory as build_geospatial_inventory,
    relation_preview as geospatial_relation_preview,
    coverage_audit as geospatial_coverage_audit,
    temporal_validity as geospatial_temporal_validity,
    evidence_handoff_preview as geospatial_evidence_handoff_preview,
    investigation_handoff_preview as geospatial_investigation_handoff_preview,
    export_workspace as export_geospatial_research,
)
from .dataset_discovery_statistical_evidence_workspace import (
    contract as statistical_evidence_contract,
    readiness as statistical_evidence_readiness,
    bootstrap as statistical_evidence_bootstrap,
    discover_datasets,
    dataset_profile as statistical_dataset_profile,
    statistical_table as build_statistical_evidence_table,
    uncertainty_audit as statistical_uncertainty_audit,
    gap_analysis as statistical_evidence_gap_analysis,
    evidence_handoff_preview as statistical_evidence_matrix_handoff_preview,
    investigation_handoff_preview as statistical_investigation_handoff_preview,
    export_analysis as export_statistical_evidence_analysis,
)
from .evidence_matrix_claim_support_workspace import (
    contract as evidence_matrix_contract,
    readiness as evidence_matrix_readiness,
    bootstrap as evidence_matrix_bootstrap,
    claim_evidence_matrix,
    support_profiles as evidence_support_profiles,
    contradiction_analysis as evidence_contradiction_analysis,
    provenance_coverage as evidence_provenance_coverage,
    source_dependencies as evidence_source_dependencies,
    gap_analysis as evidence_gap_analysis,
    export_analysis as export_evidence_matrix_analysis,
    synthesis_handoff_preview as evidence_synthesis_handoff_preview,
    investigation_handoff_preview as evidence_investigation_handoff_preview,
)
from .research_question_investigation_workspace import (
    contract as research_investigation_contract,
    readiness as research_investigation_readiness,
    bootstrap as research_investigation_bootstrap,
    build_investigation as build_research_investigation,
    investigation_matrix as research_investigation_matrix,
    coverage_analysis as research_investigation_coverage,
    execution_plan as research_investigation_execution_plan,
    risk_register as research_investigation_risk_register,
    export_investigation as export_research_investigation,
    handoff_preview as research_investigation_handoff_preview,
)
from .research_synthesis_workspace import (
    contract as research_synthesis_contract,
    readiness as research_synthesis_readiness,
    bootstrap as research_synthesis_bootstrap,
    build_synthesis as build_research_synthesis,
    evidence_matrix as research_synthesis_evidence_matrix,
    contradiction_ledger as research_synthesis_contradiction_ledger,
    convergence_summary as research_synthesis_convergence_summary,
    source_attribution as research_synthesis_source_attribution,
    gap_analysis as research_synthesis_gap_analysis,
    export_synthesis as export_research_synthesis,
    publishing_handoff_preview as research_synthesis_publishing_handoff_preview,
)
from .entity_place_historical_toponym_workspace import (
    contract as entity_place_workspace_contract,
    readiness as entity_place_workspace_readiness,
    bootstrap as entity_place_workspace_bootstrap,
    authority_preview as entity_authority_preview,
    resolution_preview as entity_resolution_preview,
    historical_toponym_timeline,
    candidate_matrix as entity_candidate_matrix,
    decision_preview as entity_decision_preview,
    persisted_case as entity_persisted_case,
    export_workspace as export_entity_place_workspace,
    persistence_handoff_preview as entity_place_persistence_handoff_preview,
)
from .corpus_computational_linguistics_workspace import (
    contract as corpus_workspace_contract,
    readiness as corpus_workspace_readiness,
    bootstrap as corpus_workspace_bootstrap,
    preview_corpus as preview_computational_corpus,
    frequency_analysis as computational_corpus_frequency,
    kwic_analysis as computational_corpus_kwic,
    ngram_analysis as computational_corpus_ngrams,
    cooccurrence_analysis as computational_corpus_cooccurrence,
    export_analysis as export_computational_linguistics_analysis,
    persistence_handoff_preview as computational_corpus_persistence_handoff_preview,
)
from .language_document_service import (
    contract as library_language_contract, readiness as library_language_readiness,
    validate_capture as validate_library_language_capture, create_capture as create_library_language_capture, capture as library_language_capture,
    validate_derivation as validate_library_language_derivation, create_derivation as create_library_language_derivation, derivation as library_language_derivation,
    validate_corpus as validate_library_linguistic_corpus, create_corpus as create_library_linguistic_corpus, corpus as library_linguistic_corpus, corpus_kwic as library_linguistic_kwic,
    create_authority_registry as create_library_language_authority, create_resolution_case as create_library_resolution_case,
    resolution_case as library_resolution_case, resolution_decision as create_library_resolution_decision,
    validate_alignment as validate_library_alignment, create_alignment as create_library_alignment, alignment as library_alignment,
    scientific_document as library_scientific_document_intelligence,
)
from .research_package_service import (
    contract as library_reproducibility_contract, readiness as library_reproducibility_readiness,
    validate_package_payload as validate_library_research_package,
    create_package as create_library_research_package,
    get_package as get_library_research_package,
    verify_package as verify_library_research_package,
)
from .connector_federation_service import (
    contract as library_federation_contract, readiness as library_federation_readiness,
    snapshot as library_federation_snapshot, source as library_federation_source,
    connector as library_federation_connector, connector_status as library_federation_connector_status,
    collections as library_federation_collections, validate_connector as validate_library_federation_connector,
    plan_execution as plan_library_federation_execution, federation_certification as library_federation_certification,
    validate_federation_certification as validate_library_federation_certification,
)
from .background_workflow_service import (
    contract as library_workflow_contract, readiness as library_workflow_readiness,
    validate_control as validate_library_workflow_control,
    submit_background_job as submit_library_background_job,
    background_job as library_background_job, background_jobs as library_background_jobs,
    cancel_background_job as cancel_library_background_job,
    worker_snapshot as library_workflow_workers, dead_letter_snapshot as library_workflow_dead_letters,
    recover_workflow_leases as recover_library_workflow_leases,
    validate_pipeline_workflow as validate_library_pipeline_workflow,
    create_pipeline_workflow as create_library_pipeline_workflow,
    pipeline_workflow as library_pipeline_workflow,
    resume_pipeline_workflow as resume_library_pipeline_workflow,
)
from .runtime_independence import evaluate as evaluate_wordpress_failure_independence, readiness as wordpress_failure_independence_readiness
from .release_engineering import release_manifest as library_release_manifest, readiness as library_release_engineering_readiness, validate_deployment_plan as validate_library_deployment_plan
from .state_migration import (
    contract as wordpress_state_migration_contract, readiness as wordpress_state_migration_readiness,
    validate_manifest as validate_wordpress_state_migration_manifest, import_manifest as import_wordpress_state_migration_manifest,
    certify_migration as certify_wordpress_state_migration, get_certification as get_wordpress_state_retirement_certification,
)
from .identity_access import (
    COOKIE_NAME as LIBRARY_SESSION_COOKIE, access_decision as library_access_decision, authenticate_password as library_authenticate_password,
    bind_role as library_bind_role, boundary_contract as library_identity_boundary_contract, create_access_grant as library_create_access_grant,
    create_identity as library_create_identity, create_session as library_create_session, evaluate_session_access as library_evaluate_session_access,
    readiness as library_identity_readiness, resolve_session as library_resolve_session, revoke_session as library_revoke_session,
    set_password as library_set_password, validate_csrf as library_validate_csrf,
)
from .runtime_authority import (
    CERTIFICATION_CONTRACT as RUNTIME_AUTHORITY_CERTIFICATION_CONTRACT,
    READINESS_CONTRACT as RUNTIME_AUTHORITY_READINESS_CONTRACT,
    build_certification as build_runtime_authority_certification,
    ingest_certification as ingest_runtime_authority_certification,
    readiness as runtime_authority_readiness,
    validate_certification_payload as validate_runtime_authority_certification,
    dependency_graph as runtime_authority_dependency_graph,
)
from .cross_civilizational_linking import (
    LINK_CONTRACT as CROSS_CIVILIZATIONAL_LINK_CONTRACT, READINESS_CONTRACT as CROSS_CIVILIZATIONAL_LINKING_READINESS_CONTRACT,
    build_link as build_cross_civilizational_link, build_link_package as build_cross_civilizational_link_package,
    get_link as get_cross_civilizational_link, ingest_link as ingest_cross_civilizational_link,
    readiness as cross_civilizational_linking_readiness, validate_link_payload as validate_cross_civilizational_link,
)
from .translation_alignment import (
    MATRIX_CONTRACT as TRANSLATION_ALIGNMENT_MATRIX_CONTRACT,
    READINESS_CONTRACT as TRANSLATION_ALIGNMENT_READINESS_CONTRACT,
    build_alignment_matrix, build_alignment_package, get_alignment_matrix, ingest_alignment_matrix,
    readiness as translation_alignment_readiness, validate_alignment_payload,
)
from .linguistic_corpus import (
    CORPUS_CONTRACT as LINGUISTIC_CORPUS_CONTRACT,
    CONCORDANCE_CONTRACT as CONCORDANCE_QUERY_CONTRACT,
    KWIC_CONTRACT as KWIC_RESULT_CONTRACT,
    READINESS_CONTRACT as LINGUISTIC_CORPUS_READINESS_CONTRACT,
    build_corpus_package as build_linguistic_corpus_package,
    frequency_table_from_package as linguistic_frequency_table,
    get_corpus as get_linguistic_corpus,
    ingest_corpus as ingest_linguistic_corpus,
    kwic_from_package as linguistic_kwic_from_package,
    kwic_persisted_corpus,
    readiness as linguistic_corpus_readiness,
    validate_corpus_payload as validate_linguistic_corpus_payload,
)
from .biomedical_sources import BiomedicalSourceError, build_biomedical_registry
from .fda_regulatory import FDARegulatoryError, build_fda_regulatory_registry
from .medical_terminology import MedicalTerminologyError, MedicalTerminologyResolver, WHOICD11Connector
from .clinical_trials import ClinicalTrialIntelligence, ClinicalTrialIntelligenceError
from .evidence_grading import EvidenceGradingEngine
from .biomedical_evidence_graph import BiomedicalEvidenceGraphEngine
from .institutional_research_network import InstitutionalResearchNetwork
from .carbon_nature import CarbonNatureKnowledgeFoundation
from .energy_systems import EnergySystemsKnowledgeFoundation
from .energy_global import GlobalEnergyDataError
from .platform_core import (
    CoreBindingRequest,
    CoreOutboxRequest,
    bridge_readiness,
    default_client as platform_core_client,
    enqueue_operation as enqueue_core_operation,
    list_bindings as list_core_bindings,
    outbox_status as core_outbox_status,
    process_outbox_once as process_core_outbox_once,
    reconcile_binding as reconcile_core_binding,
    upsert_binding as upsert_core_binding,
)
from .private_knowledge import (
    PrivateHandoffRequest,
    PrivateKnowledgeIngestRequest,
    PrivateKnowledgeSearchRequest,
    PrivateOrganizationalKnowledge,
    PrivateRecordRequest,
)


async def _embedding_worker_loop() -> None:
    while True:
        try:
            if settings.database_url:
                if settings.embedding_compute_target in {"workspace_preferred", "workspace_only"}:
                    await asyncio.to_thread(prepare_workspace_handoffs, settings.embedding_worker_batch_size)
                if settings.embedding_worker_enabled and default_embedding_client().configured:
                    await asyncio.to_thread(process_embedding_jobs_once, settings.embedding_worker_batch_size)
        except Exception:
            # Individual job/handoff failures are persisted by the semantic queue. A worker-level
            # failure must not take down public Library search.
            pass
        await asyncio.sleep(settings.embedding_worker_interval_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.database_url:
        initialize_database()
    worker: asyncio.Task[Any] | None = None
    if settings.embedding_worker_enabled:
        worker = asyncio.create_task(_embedding_worker_loop())
    try:
        yield
    finally:
        if worker is not None:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        close_pool()


institutional_sources = build_registry(settings.institutional_source_timeout_seconds)
biomedical_sources = build_biomedical_registry(
    settings.biomedical_source_timeout_seconds,
    ncbi_tool=settings.ncbi_tool, ncbi_email=settings.ncbi_email, ncbi_api_key=settings.ncbi_api_key,
)
fda_regulatory_sources = build_fda_regulatory_registry(
    settings.fda_source_timeout_seconds, api_key=settings.openfda_api_key,
)
icd11_source = WHOICD11Connector(
    settings.medical_terminology_timeout_seconds,
    base_url=settings.who_icd_base_url,
    token_url=settings.who_icd_token_url,
    client_id=settings.who_icd_client_id,
    client_secret=settings.who_icd_client_secret,
    release_id=settings.who_icd_release_id,
    language=settings.who_icd_language,
    local_mode=settings.who_icd_local_mode,
)
medical_terminology = MedicalTerminologyResolver(icd11_source, biomedical_sources)
clinical_trials = ClinicalTrialIntelligence(settings.clinical_trial_timeout_seconds)
evidence_grading = EvidenceGradingEngine(biomedical_sources, clinical_trials)
biomedical_evidence_graph = BiomedicalEvidenceGraphEngine(evidence_grading, clinical_trials, medical_terminology, fda_regulatory_sources)
institutional_research_network = InstitutionalResearchNetwork(timeout_seconds=settings.institutional_source_timeout_seconds)
private_organizational_knowledge = PrivateOrganizationalKnowledge()
carbon_nature = CarbonNatureKnowledgeFoundation()
energy_systems = EnergySystemsKnowledgeFoundation()


app = FastAPI(
    title="Sustainable Catalyst Library Research Intelligence Backend",
    version=__version__,
    docs_url="/docs" if settings.enable_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.enable_docs else None,
    lifespan=lifespan,
)

if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "HEAD", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
        max_age=600,
    )

# SC-RESEARCH-SOURCES-01: Open Library executor + unified external discovery (every route 404s unless flagged on).
from .external_research_sources import build_router as _build_external_sources_router  # noqa: E402

app.include_router(_build_external_sources_router())


@app.middleware("http")
async def _external_sources_response_headers(request: Request, call_next):
    # A09: every external-sources response is non-indexable; error responses (404/422/429/503) are never cached.
    response = await call_next(request)
    if request.url.path.startswith("/api/library/v1/external"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if response.status_code >= 400:
            response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def request_context(request: Request, call_next):
    started = perf_counter()
    response = await call_next(request)
    response.headers["X-SC-Library-Backend-Version"] = __version__
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Request-Duration-Ms"] = str(int((perf_counter() - started) * 1000))
    return response


async def authorize_write(
    request: Request,
    authorization: str | None,
    timestamp: str | None,
    signature: str | None,
) -> bytes:
    if not settings.api_key:
        raise HTTPException(status_code=503, detail="SC_LIBRARY_BACKEND_API_KEY is not configured")
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not constant_time_equal(token, settings.api_key):
        raise HTTPException(status_code=401, detail="invalid server credential")
    if not timestamp or not valid_timestamp(timestamp, settings.request_skew_seconds):
        raise HTTPException(status_code=401, detail="invalid or expired request timestamp")
    body = await request.body()
    if len(body) > settings.max_body_bytes:
        raise HTTPException(
            status_code=413,
            detail="request body exceeds configured limit",
            headers={
                "X-SC-Max-Body-Bytes": str(settings.max_body_bytes),
                "X-SC-Max-Batch-Records": str(settings.max_batch_records),
            },
        )
    expected = sign_request(request.method, request.url.path, timestamp, body, settings.api_key)
    if not signature or not constant_time_equal(signature, expected):
        raise HTTPException(status_code=401, detail="invalid request signature")
    return body


def database_state() -> tuple[str, str | None]:
    if not settings.database_url:
        return "not_configured", "DATABASE_URL is not configured"
    try:
        pool = get_pool()
        with pool.connection(timeout=3) as conn, conn.cursor() as cur:
            cur.execute("SELECT current_database() AS db, current_setting('server_version') AS version")
            row = cur.fetchone()
        return "online", f"{row['db']} / PostgreSQL {row['version']}"
    except Exception as exc:
        return "unavailable", exc.__class__.__name__


@app.get("/health")
def health() -> dict[str, Any]:
    db_state, detail = database_state()
    return {
        "ok": db_state == "online",
        "service": settings.service_name,
        "version": __version__,
        "environment": settings.environment,
        "database": db_state,
        "database_detail": detail,
        "capabilities": {
            "postgresql": True,
            "independent_library_api_v1": True,
            "library_api_v1_wordpress_independent": True,
            "library_api_v1_stable_service_contract": True,
            "library_sdk_client_framework": True,
            "first_party_python_sdk": True,
            "first_party_javascript_client": True,
            "typescript_client_contracts": True,
            "cross_product_client_adapters": True,
            "library_api_v1_base_path": "/api/library/v1",
            "python_domain_service_authority": True,
            "python_catalog_service_authority": True,
            "python_research_state_authority": True,
            "python_source_ingestion_authority": True,
            "python_retrieval_orchestration_authority": True,
            "python_provenance_graph_authority": True,
            "python_language_document_authority": True,
            "python_research_package_reproducibility_authority": True,
            "research_package_authority": "python-backend",
            "reproducibility_authority": "python-backend",
            "python_connector_federation_authority": True,
            "connector_federation_authority": "python-backend",
            "global_source_registry_authority": "python-backend",
            "connector_routing_authority": "python-backend",
            "wordpress_connector_fallback_allowed": False,
            "python_background_workflow_authority": True,
            "background_workflow_authority": "python-backend",
            "research_job_authority": "python-backend",
            "pipeline_execution_authority": "python-backend",
            "worker_routing_authority": "python-backend",
            "postgresql_job_state_authority": True,
            "redis_job_state_authority": False,
            "original_language_authority": "python-backend",
            "ocr_htr_transcription_authority": "python-backend",
            "linguistic_corpus_authority": "python-backend",
            "cross_language_resolution_authority": "python-backend",
            "translation_alignment_authority": "python-backend",
            "scientific_document_intelligence_authority": "python-backend",
            "citation_authority": "python-backend",
            "evidence_graph_authority": "python-backend",
            "search_ranking_authority": "python-backend",
            "legacy_search_routes_converge_on_orchestrator": True,
            "source_normalization_authority": "python-backend",
            "normalization_lineage_persistence": True,
            "wordpress_source_ingestion_authority": False,
            "research_projects_state_authority": "python-backend",
            "saved_research_state_authority": "python-backend",
            "wordpress_research_state_authority": False,
            "publication_catalog_write_authority": "python-backend",
            "research_object_envelopes": True,
            "wordpress_publication_domain_authority": False,
            "wordpress_php_domain_authority": False,
            "wordpress_thin_adapter_consolidated": True,
            "wordpress_adapter_certification_authority": "python-backend",
            "wordpress_required_for_library_runtime": False,
            "wordpress_legacy_domain_authority": False,
            "independent_application_certification": True,
            "independent_application_certification_authority": "python-backend",
            "wordpress_required_for_independent_application": False,
            "independent_application_certified_release": "6.0.0",
            "independent_library_product": True,
            "independent_library_research_interface": True,
            "unified_discovery_research_navigation": True,
            "research_projects_saved_workspaces": True,
        "advanced_semantic_cross_language_discovery": True,
            "global_knowledge_federation_ii": True,
            "global_federation_source_lenses": True,
            "global_federation_cross_language_planning": True,
            "global_federation_user_trust_separation": True,
            "global_federation_automatic_external_fetch": False,
            "research_graph_evidence_navigation": True,
            "research_graph_record_neighborhoods": True,
            "research_graph_shortest_paths": True,
            "research_graph_edge_family_filters": True,
            "research_graph_graph_connectivity_implies_truth": False,
            "research_graph_path_implies_causality": False,
            "living_collections_research_projects": True,
            "living_collection_refresh_preview": True,
            "living_collection_explicit_apply": True,
            "living_collection_refresh_auto_applies": False,
            "living_project_graph_aware_briefs": True,
            "living_project_membership_implies_truth": False,
            "dataset_table_structured_evidence_objects": True,
            "structured_evidence_row_provenance": True,
            "structured_evidence_cell_provenance": True,
            "structured_evidence_explicit_annotation_only": True,
            "structured_evidence_data_shape_implies_truth": False,
            "structured_evidence_numeric_precision_implies_certainty": False,
            "structured_evidence_database_migration_required": False,
            "scientific_literature_intelligence": True,
            "scientific_literature_identifier_normalization": True,
            "scientific_literature_study_design_indicators": True,
            "scientific_literature_retraction_correction_metadata": True,
            "scientific_literature_reproducible_review_composition": True,
            "scientific_literature_citation_count_implies_quality": False,
            "scientific_literature_journal_venue_implies_quality": False,
            "scientific_literature_automatic_meta_analysis": False,
            "scientific_literature_database_migration_required": False,
            "research_package_publishing_reproducible_exports": True,
            "research_package_publishing_deterministic_zip": True,
            "research_package_publishing_sha256_manifest": True,
            "research_package_publishing_explicit_artifact_persistence": True,
            "research_package_export_external_publication": False,
            "research_package_export_integrity_implies_truth": False,
            "research_package_publishing_database_migration_required": False,
            "institutional_repository_federation": True,
            "institutional_repository_profiles": True,
            "institutional_repository_bounded_federated_search": True,
            "institutional_repository_exact_doi_deduplication": True,
            "institutional_repository_source_provenance_ledger": True,
            "institutional_repository_oai_pmh_bounded_harvest": True,
            "institutional_repository_automatic_import": False,
            "institutional_repository_visibility_implies_endorsement": False,
            "institutional_repository_metadata_visibility_implies_reuse_permission": False,
            "institutional_repository_database_migration_required": False,
            "historical_archive_primary_source_intelligence": True,
            "historical_archive_archival_hierarchy": True,
            "historical_archive_uncertain_date_preservation": True,
            "historical_archive_original_and_derived_representation_lineage": True,
            "historical_archive_source_criticism_without_truth_scoring": True,
            "historical_archive_cross_source_comparison": True,
            "historical_archive_primary_source_packets": True,
            "historical_archive_automatic_import": False,
            "historical_archive_primary_source_label_implies_truth": False,
            "historical_archive_database_migration_required": False,
            "historical_archives_research_workspace": True,
            "historical_archives_workspace_route": "/research/archives",
            "historical_archives_workspace_explicit_search_execution": True,
            "historical_archives_workspace_automatic_import": False,
            "historical_archives_workspace_database_migration_required": False,
            "primary_source_comparison_source_criticism_workspace": True,
            "primary_source_criticism_route": "/research/archives/compare",
            "primary_source_criticism_truth_scoring": False,
            "primary_source_criticism_automatic_ranking": False,
            "primary_source_criticism_database_migration_required": False,
            "historical_event_timeline_workspace": True,
            "historical_event_timeline_route": "/research/archives/timeline",
            "historical_event_uncertainty_preservation": True,
            "historical_event_automatic_chronology_reconciliation": False,
            "historical_event_database_migration_required": False,
            "research_annotation_scholarly_notes_workspace": True,
            "research_annotation_notes_route": "/research/notes",
            "research_annotation_browser_local_continuity": True,
            "research_annotation_server_persistence": False,
            "research_annotation_automatic_evidence_promotion": False,
            "research_annotation_database_migration_required": False,
            "citation_workspace_bibliographic_intelligence": True,
            "citation_workspace_route": "/research/citations",
            "citation_workspace_existing_durable_authority_preserved": True,
            "citation_workspace_browser_local_collection": True,
            "citation_workspace_automatic_persistence": False,
            "citation_workspace_automatic_duplicate_merge": False,
            "citation_workspace_database_migration_required": False,
            "corpus_computational_linguistics_workspace": True,
            "corpus_computational_linguistics_route": "/research/corpus",
            "corpus_existing_v547_durable_authority_preserved": True,
            "corpus_workspace_preview_persistence": False,
            "corpus_workspace_frequency_kwic_ngrams_cooccurrence": True,
            "corpus_workspace_automatic_translation": False,
            "corpus_workspace_database_migration_required": False,
            "entity_place_historical_toponym_workspace": True,
            "entity_place_historical_toponym_route": "/research/entities",
            "entity_place_existing_v548_durable_authority_preserved": True,
            "entity_place_workspace_preview_persistence": False,
            "entity_place_workspace_ambiguity_preserved": True,
            "entity_place_workspace_automatic_resolution": False,
            "entity_place_workspace_database_migration_required": False,
            "research_synthesis_workspace": True,
            "research_synthesis_route": "/research/synthesis",
            "research_synthesis_composition_only": True,
            "research_synthesis_server_persistence": False,
            "research_synthesis_automatic_truth_adjudication": False,
            "research_synthesis_automatic_contradiction_resolution": False,
            "research_synthesis_database_migration_required": False,
            "research_question_investigation_workspace": True,
            "research_question_investigation_route": "/research/investigation",
            "research_investigation_planning_control_only": True,
            "research_investigation_server_persistence": False,
            "research_investigation_automatic_execution": False,
            "research_investigation_automatic_hypothesis_adjudication": False,
            "research_investigation_signed_handoffs_required": True,
            "research_investigation_database_migration_required": False,
            "evidence_matrix_claim_support_workspace": True,
            "evidence_matrix_claim_support_route": "/research/evidence",
            "evidence_matrix_analysis_composition_only": True,
            "evidence_matrix_server_persistence": False,
            "evidence_matrix_automatic_truth_scoring": False,
            "evidence_matrix_automatic_verdicts": False,
            "evidence_matrix_source_independence_assumed": False,
            "evidence_matrix_database_migration_required": False,
            "dataset_discovery_statistical_evidence_workspace": True,
            "dataset_discovery_statistical_evidence_route": "/research/data",
            "statistical_evidence_analysis_composition_only": True,
            "statistical_evidence_automatic_external_fetch": False,
            "statistical_evidence_server_persistence": False,
            "statistical_evidence_automatic_significance_inference": False,
            "statistical_evidence_automatic_causality_inference": False,
            "statistical_evidence_database_migration_required": False,
            "geospatial_place_research_workspace": True,
            "geospatial_place_research_route": "/research/geospatial",
            "geospatial_analysis_composition_only": True,
            "geospatial_automatic_external_geocoding": False,
            "geospatial_server_persistence": False,
            "geospatial_automatic_causality_inference": False,
            "geospatial_automatic_identity_inference": False,
            "geospatial_missing_crs_assumed": False,
            "geospatial_database_migration_required": False,
            "research_package_composer_workspace": True,
            "research_package_composer_route": "/research/package",
            "research_package_composer_draft_only": True,
            "research_package_composer_server_persistence": False,
            "research_package_composer_automatic_publication": False,
            "research_package_composer_signed_reproducibility_required": True,
            "research_package_composer_existing_package_authority_preserved": True,
            "research_package_composer_database_migration_required": False,
            "research_publication_studio": True,
            "research_publication_studio_route": "/research/publication",
            "research_publication_studio_draft_only": True,
            "research_publication_studio_server_persistence": False,
            "research_publication_studio_automatic_text_generation": False,
            "research_publication_studio_automatic_publication": False,
            "research_publication_studio_existing_package_authority_preserved": True,
            "research_publication_studio_existing_publishing_authority_preserved": True,
            "research_publication_studio_database_migration_required": False,
            "unified_research_knowledge_graph": True,
            "unified_research_knowledge_graph_route": "/research/graph",
            "unified_research_knowledge_graph_existing_object_authorities_preserved": True,
            "unified_research_knowledge_graph_server_persistence": False,
            "unified_research_knowledge_graph_automatic_semantic_merge": False,
            "unified_research_knowledge_graph_database_migration_required": False,
            "library_workspace_research_integration": True,
            "library_workspace_research_integration_route": "/research/workspace",
            "library_workspace_handoff_packets": True,
            "workspace_result_registration_preview": True,
            "library_workspace_round_trip_audit": True,
            "library_workspace_live_transport_certified": False,
            "library_workspace_automatic_execution": False,
            "library_workspace_server_persistence": False,
            "library_workspace_database_migration_required": False,
            "cross_product_research_handoff_contract_certification": True,
            "cross_product_research_handoff_contract_certification_route": "/research/integration-certification",
            "cross_product_registered_products": 7,
            "cross_product_structural_contract_certification": True,
            "cross_product_failure_behavior_certification": True,
            "cross_product_runtime_observation_framework": True,
            "cross_product_all_live_runtimes_certified": False,
            "cross_product_automatic_remote_execution": False,
            "cross_product_automatic_result_import": False,
            "cross_product_database_migration_required": False,
            "unified_research_project_workspace": True,
            "unified_research_project_workspace_route": "/research/project",
            "unified_research_project_manifest": True,
            "unified_research_project_typed_components": True,
            "unified_research_project_authority_audit": True,
            "unified_research_project_dependency_summary": True,
            "unified_research_project_handoff_manifest": True,
            "unified_research_project_existing_persistence_authority_preserved": True,
            "unified_research_project_server_persistence": False,
            "unified_research_project_database_migration_required": False,
            "research_dependency_lineage_graph": True,
            "research_dependency_lineage_graph_route": "/research/project/lineage",
            "research_dependency_lineage_explicit_edges_only": True,
            "research_dependency_lineage_cycle_detection": True,
            "research_dependency_lineage_ancestor_descendant_traversal": True,
            "research_dependency_lineage_path_tracing": True,
            "research_dependency_lineage_impact_analysis": True,
            "research_dependency_lineage_provenance_audit": True,
            "research_dependency_lineage_server_persistence": False,
            "research_dependency_lineage_database_migration_required": False,
            "research_review_revision_versioning": True,
            "research_review_revision_versioning_route": "/research/project/review",
            "research_version_snapshots": True,
            "research_version_field_level_comparison": True,
            "research_human_review_packets": True,
            "research_revision_proposals": True,
            "research_explicit_review_decisions": True,
            "research_version_chain_validation": True,
            "research_review_automatic_decision": False,
            "research_revision_automatic_application": False,
            "research_review_server_persistence": False,
            "research_review_database_migration_required": False,
            "research_package_validation_publication_readiness": True,
            "research_package_validation_publication_readiness_route": "/research/package/readiness",
            "research_package_structural_validation": True,
            "research_package_declared_requirement_validation": True,
            "research_package_dependency_integrity_validation": True,
            "research_package_provenance_readiness": True,
            "research_package_review_readiness_audit": True,
            "research_publication_handoff_readiness_gate": True,
            "research_publication_readiness_automatic_publication": False,
            "research_publication_readiness_server_persistence": False,
            "research_publication_readiness_database_migration_required": False,
            "portable_research_object_exchange": True,
            "portable_research_object_exchange_route": "/research/exchange",
            "portable_research_object_exact_payload_preservation": True,
            "portable_research_object_authority_preservation": True,
            "portable_research_object_content_fingerprints": True,
            "portable_research_object_exchange_explicit_relationships_only": True,
            "portable_research_object_exchange_integrity_verification": True,
            "portable_research_object_exchange_import_preview": True,
            "portable_research_object_exchange_automatic_import": False,
            "portable_research_object_exchange_server_persistence": False,
            "portable_research_object_exchange_database_migration_required": False,
            "collaborative_research_rooms_ii": True,
            "collaborative_research_rooms_route": "/research/rooms",
            "collaborative_research_room_explicit_membership_roles": True,
            "collaborative_research_room_scoped_object_references": True,
            "collaborative_research_room_activity_stream": True,
            "collaborative_research_room_human_review_packets": True,
            "collaborative_research_room_access_audit": True,
            "collaborative_research_room_exchange_handoff": True,
            "collaborative_research_room_automatic_role_escalation": False,
            "collaborative_research_room_automatic_object_mutation": False,
            "collaborative_research_room_server_persistence": False,
            "collaborative_research_room_database_migration_required": False,
            "library_librarian_unified_research_intelligence": True,
            "library_librarian_unified_research_intelligence_route": "/research/intelligence",
            "library_librarian_context_packets": True,
            "library_librarian_context_validation": True,
            "library_librarian_explicit_request_envelopes": True,
            "library_librarian_advisory_intake_preview": True,
            "library_librarian_grounding_audit": True,
            "library_librarian_proposed_action_plans": True,
            "library_librarian_automatic_transport": False,
            "library_librarian_automatic_execution": False,
            "library_librarian_server_persistence": False,
            "library_librarian_database_migration_required": False,
            "cross_library_cross_institution_research_federation": True,
            "cross_institution_research_federation_route": "/research/federation",
            "cross_institution_capability_manifests": True,
            "cross_institution_explicit_query_plans": True,
            "cross_institution_authority_preserving_result_bundles": True,
            "cross_institution_source_identity_candidates": True,
            "cross_institution_provenance_audit": True,
            "cross_institution_failure_containment": True,
            "cross_institution_automatic_external_fetch": False,
            "cross_institution_automatic_source_merge": False,
            "cross_institution_server_persistence": False,
            "cross_institution_database_migration_required": False,
            "library7_production_consolidation_certification": True,
            "library7_certification_api_route": "/api/library/v1/library7-certification",
            "library7_release_candidate": "7.0.0",
            "library7_api_v1_stability_required": True,
            "library7_wordpress_required": False,
            "library7_wordpress_authoritative": False,
            "library7_rollback_backup_required": True,
            "library7_database_migration_required": False,
            "library7_production_probe_evidence_required": True,
            "research_reproducibility_audit_console": True,
            "research_reproducibility_audit_route": "/research/audit",
            "research_reproducibility_manifest": True,
            "research_integrity_audit": True,
            "research_reproducibility_observation_audit": True,
            "research_reproducibility_lineage_audit": True,
            "research_reproducibility_drift_audit": True,
            "research_reproducibility_automatic_external_fetch": False,
            "research_reproducibility_automatic_reexecution": False,
            "research_reproducibility_automatic_certification": False,
            "research_reproducibility_server_persistence": False,
            "research_reproducibility_database_migration_required": False,
            "saved_workspace_authority": "python-research-state-service",
            "saved_workspace_session_auth": True,
            "saved_workspace_csrf_mutations": True,
            "saved_workspace_database_migration_required": False,
            "navigation_authority": "python-backend-composition",
            "canonical_research_route": "/research",
            "legacy_search_discover_routes_supported": True,
            "research_interface_authority": "python-backend",
            "library_web_research_route": "/research",
            "research_interface_wordpress_required": False,
            "library_generation": 6,
            "library_application_mode": "independent-primary",
            "wordpress_optional_adapter": True,
            "api_v1_stable": True,
            "library_web_version": "2.39.0",
            "library_sdk_version": "1.39.0",
            "php_domain_retirement_governance": True,
            "weighted_full_text_search": True,
            "trigram_title_matching": True,
            "record_chunks": True,
            "provenance": True,
            "knowledge_graph": True,
            "platform_core_research_bridge": True,
            "release_certification_alignment": True,
            "platform_core_governed_promotion": True,
            "platform_core_idempotent_outbox": True,
            "platform_core_durable_bindings": True,
            "platform_core_automatic_truth_promotion": False,
            "record_timeline": True,
            "facets": True,
            "signed_ingestion": True,
            "adaptive_ingestion": True,
            "server_chunk_fallback": True,
            "operations_recovery": True,
            "dynamic_explorer": True,
            "progressive_discovery": True,
            "filterable_search": True,
            "progressive_record_detail": True,
            "integrity_audit": True,
            "targeted_pruning": True,
            "hybrid_retrieval": True,
            "hybrid_rank_fusion": "weighted-reciprocal-rank-fusion",
            "semantic_vector_store": True,
            "semantic_embeddings": "configured" if default_embedding_client().configured else "not-configured",
            "semantic_embedding_provider": settings.embedding_provider,
            "semantic_embedding_worker": settings.embedding_worker_enabled,
            "scientific_embedding_governance": True,
            "embedding_specification_provenance": True,
            "embedding_representation_lineage": True,
            "embedding_deterministic_backfill": True,
            "workspace_embedding_compute_handoff": True,
            "workspace_embedding_result_ingestion": True,
            "embedding_automatic_evidence_promotion": False,
            "embedding_automatic_truth_promotion": False,
            "embedding_automatic_core_promotion": False,
            "semantic_similarity_representation_search": True,
            "semantic_similarity_current_specification_only": True,
            "semantic_similarity_current_content_only": True,
            "semantic_record_to_record_without_provider": True,
            "semantic_similarity_automatic_evidence_promotion": False,
            "semantic_similarity_automatic_truth_promotion": False,
            "semantic_similarity_automatic_causality_inference": False,
            "global_source_federation_registry": True,
            "global_source_connector_contracts": True,
            "global_source_registry_reuses_legacy_connectors": True,
            "global_source_registry_reuses_v4_8_federation_transport": True,
            "global_source_registry_parallel_execution_stack": False,
            "global_source_registry_membership_implies_endorsement": False,
            "global_source_registry_membership_implies_partnership": False,
            "global_source_connector_health_implies_source_quality": False,
            "global_source_connector_health_implies_evidence_truth": False,
            "global_source_automatic_import": False,
            "global_source_automatic_evidence_promotion": False,
            "global_source_automatic_truth_promotion": False,
            "global_source_automatic_platform_core_promotion": False,
            "global_source_original_language_preserved_as_received": True,
            "global_source_automatic_translation": False,
            "original_language_corpus_ingestion": True,
            "original_language_raw_payload_preservation": True,
            "original_language_raw_text_preservation": True,
            "original_language_sha256_content_addressing": True,
            "original_language_script_variant_identity": True,
            "original_language_unicode_normalization_is_derived": True,
            "original_language_translation_is_derived": True,
            "original_language_normalized_text_replaces_original": False,
            "original_language_automatic_translation": False,
            "original_language_automatic_evidence_promotion": False,
            "original_language_automatic_truth_promotion": False,
            "original_language_automatic_platform_core_promotion": False,
            "ocr_htr_transcription_lineage": True,
            "ocr_htr_transcription_source_media_preservation": True,
            "ocr_htr_transcription_engine_model_provenance": True,
            "ocr_htr_transcription_segment_lineage": True,
            "ocr_htr_transcription_review_state": True,
            "ocr_htr_transcription_confidence_is_truth_probability": False,
            "ocr_htr_transcription_output_replaces_original": False,
            "ocr_htr_transcription_automatic_translation": False,
            "ocr_htr_transcription_automatic_evidence_promotion": False,
            "ocr_htr_transcription_automatic_truth_promotion": False,
            "ocr_htr_transcription_automatic_platform_core_promotion": False,
            "linguistic_corpus_objects": True,
            "linguistic_document_objects": True,
            "linguistic_token_objects": True,
            "linguistic_concordance": True,
            "linguistic_kwic": True,
            "linguistic_frequency_tables": True,
            "linguistic_representation_lineage": True,
            "linguistic_deterministic_tokenizer": True,
            "linguistic_tokenizer_is_morphological_analysis": False,
            "linguistic_kwic_context_establishes_meaning_or_intent": False,
            "linguistic_frequency_implies_importance": False,
            "linguistic_automatic_translation": False,
            "linguistic_automatic_evidence_promotion": False,
            "linguistic_automatic_truth_promotion": False,
            "linguistic_automatic_platform_core_promotion": False,
            "cross_language_entity_resolution": True,
            "cross_language_name_forms": True,
            "historical_toponym_validity_windows": True,
            "explicit_transliteration_forms": True,
            "entity_resolution_ambiguity_preserved": True,
            "entity_resolution_automatic_merge": False,
            "entity_resolution_automatic_truth_promotion": False,
            "core_aware_search_results": True,
            "citation_graph": True,
            "citation_exact_identifier_resolution": True,
            "citation_unresolved_reference_preservation": True,
            "scholarly_lineage": True,
            "platform_core_scholarly_citation_handoff": True,
            "automatic_citation_inference": False,
            "research_candidate_extraction": True,
            "entity_candidate_extraction": True,
            "finding_candidate_extraction": True,
            "claim_candidate_extraction": True,
            "candidate_source_spans": True,
            "candidate_human_review_gate": True,
            "platform_core_finding_claim_promotion": True,
            "automatic_finding_promotion": False,
            "automatic_claim_promotion": False,
            "automatic_truth_promotion_from_extraction": False,
            "publication_visualizations": True,
            "publication_visualization_renderer_neutral_specs": True,
            "publication_visualization_human_review_gate": True,
            "publication_visualization_research_library_delivery": True,
            "platform_core_visual_research_handoff": True,
            "automatic_visual_truth_promotion": False,
            "publication_knowledge_mapping": True,
            "publication_scientific_graphical_analysis": True,
            "publication_topic_relationship_mapping": True,
            "publication_semantic_similarity": "stored-embeddings-only",
            "publication_knowledge_map_workspace_portable": True,
            "publication_corpus_integration": True,
            "multi_publication_knowledge_landscape": True,
            "publication_embedding_maps": True,
            "publication_embedding_map_deterministic_pca": True,
            "publication_embedding_map_same_specification_only": True,
            "publication_embedding_map_current_content_only": True,
            "publication_semantic_neighborhoods": True,
            "publication_embedding_map_provider_required_to_render_stored_map": False,
            "publication_embedding_map_proximity_is_evidence": False,
            "publication_embedding_map_proximity_is_truth": False,
            "publication_embedding_map_proximity_is_causality": False,
            "publication_topic_regions": True,
            "publication_temporal_dynamics": True,
            "publication_relationship_matrix": True,
            "publication_four_dimensional_model_ready": True,
            "publication_four_dimensional_knowledge_terrain": True,
            "publication_terrain_elevation_metrics": True,
            "publication_terrain_time_playback": True,
            "publication_terrain_topic_anchors": True,
            "publication_linked_scientific_views": True,
            "publication_visual_query_contract": True,
            "publication_cross_view_selection": True,
            "publication_async_corpus_transport": True,
            "publication_corpus_post_transport": True,
            "publication_renderer_visibility_repair": True,
            "publication_4d_terrain_recovery": True,
            "publication_peak_preserving_terrain_surface": True,
            "publication_reproducible_visual_sessions": True,
            "publication_visual_session_export": True,
            "publication_visual_evidence_trace": True,
            "publication_source_drilldown": True,
            "publication_evidence_weighted_findings_claims": True,
            "publication_explicit_reviewed_contradiction_overlays": True,
            "publication_cross_publication_evidence_synthesis": True,
            "publication_support_connected_structures": True,
            "publication_explicit_competing_hypotheses": True,
            "publication_argument_path_visualization": True,
            "publication_research_graph_query": True,
            "publication_evidence_pathfinding": True,
            "publication_direction_aware_graph_traversal": True,
            "publication_analytical_path_edges_opt_in": True,
            "native_rust_graph_runtime_foundation": True,
            "native_graph_runtime_contract": NATIVE_GRAPH_CONTRACT,
            "native_graph_runtime_python_fallback": True,
            "native_rust_evidence_graph_acceleration": True,
            "go_research_ingestion_job_fabric": True,
            "go_ingestion_concurrency": True,
            "go_ingestion_retries": True,
            "go_ingestion_cancellation": True,
            "go_ingestion_backpressure": True,
            "go_ingestion_worker_health": True,
            "go_ingestion_job_state_implies_source_validity": False,
            "go_ingestion_job_state_implies_evidence_truth": False,
            "go_ingestion_automatic_core_promotion": False,
            "durable_research_job_queue": True,
            "durable_research_execution_state": True,
            "research_job_postgresql_authority": True,
            "research_job_redis_dispatch": True,
            "research_job_redis_authoritative": False,
            "research_job_idempotent_submission": True,
            "research_job_worker_leases": True,
            "research_job_lease_heartbeats": True,
            "research_job_retry_state": True,
            "research_job_progress_reporting": True,
            "research_job_expired_lease_recovery": True,
            "research_job_worker_fleet_active": True,
            "specialized_worker_runtime": True,
            "worker_failure_isolation": True,
            "worker_dead_letters": True,
            "research_artifact_object_storage_fabric": True,
            "research_artifact_content_addressed": True,
            "research_artifact_sha256_integrity": True,
            "research_artifact_derivation_lineage": True,
            "research_artifact_filesystem_backend": True,
            "research_artifact_s3_compatible_backend": True,
            "research_artifact_postgresql_bytes": False,
            "research_artifact_presence_implies_evidence_truth": False,
            "checkpointed_research_pipeline_engine": True,
            "research_pipeline_dag_validation": True,
            "research_pipeline_stage_checkpoints": True,
            "research_pipeline_resume_after_failure": True,
            "research_pipeline_completed_checkpoint_reuse": True,
            "research_pipeline_stages_use_durable_jobs": True,
            "research_pipeline_is_second_scheduler": False,
            "research_pipeline_completion_implies_evidence_truth": False,
            "distributed_research_compute_broker": True,
            "compute_broker_runtime_capability_discovery": True,
            "compute_broker_operational_placement": True,
            "compute_broker_worker_affinity": True,
            "compute_broker_queue_backpressure": True,
            "compute_broker_runtime_observability": True,
            "compute_broker_historical_observations": True,
            "compute_broker_placement_is_research_quality_judgment": False,
            "translation_transliteration_alignment_matrix": True,
            "translation_alignment_exact_text_hash_binding": True,
            "translation_alignment_character_spans": True,
            "translation_alignment_transformation_lineage": True,
            "translation_alignment_generates_translation": False,
            "translation_alignment_generates_transliteration": False,
            "translation_alignment_confidence_is_truth_probability": False,
            "cross_civilizational_evidence_scientific_data_linking": True,
            "cross_civilizational_interpretation_boundary_required": True,
            "cross_civilizational_link_implies_evidence_truth": False,
            "source_transparency_quality_signals_user_trust_policies": True,
            "source_quality_signals_descriptive": True,
            "source_quality_signal_is_credibility_verdict": False,
            "source_quality_signal_implies_evidence_truth": False,
            "source_quality_signal_implies_source_endorsement": False,
            "user_trust_policies": True,
            "user_trust_policy_changes_source_signals": False,
            "system_default_trust_verdict": False,
            "source_quality_signals_separate_from_user_trust_choices": True,
            "global_knowledge_federation": True,
            "global_knowledge_federation_component_certification": True,
            "global_knowledge_federation_governance_boundaries_preserved": True,
            "global_knowledge_federation_automatic_core_promotion": False,
            "library_runtime_authority_wordpress_decoupling_foundation": True,
            "library_api_authoritative_runtime_boundary": True,
            "python_backend_authoritative_library_runtime": True,
            "postgresql_authoritative_library_research_state": True,
            "wordpress_authoritative_research_runtime": False,
            "wordpress_required_for_research_execution": False,
            "new_research_capability_may_require_wordpress": False,
            "wordpress_adapter_role": "thin-adapter",
            "wordpress_thin_adapter": True,
            "public_routing_seo_embed_bridge": True,
            "public_origin_authority": "library-web",
            "wordpress_thin_adapter_backend_contract": True,
            "wordpress_thin_adapter_research_authority": False,
            "direct_library_api_clients": True,
            "direct_cross_product_library_service_integration": True,
            "cross_product_client_count": 6,
            "cross_product_wordpress_required": False,
            "cross_product_downstream_library_authority": False,
            "wordpress_state_migration_and_retirement": True,
            "independent_library_release_deployment_engineering": True,
            "wordpress_failure_independence_runtime_certification": True,
            "wordpress_failure_breaks_library_runtime": False,
            "wordpress_required_for_library_release": False,
            "automatic_wordpress_data_deletion": False,
            "independent_library_web_application": True,
            "library_web_direct_api_v1": True,
            "wordpress_required_for_library_web": False,
            "library_web_owns_research_state": False,
            "library_identity_session_access_boundary": True,
            "library_identity_authority": "library-service",
            "library_session_authority": "library-service",
            "library_access_authority": "library-service",
            "library_password_hash": "argon2id",
            "library_session_token_storage": "sha256-only",
            "library_sessions_revocable": True,
            "library_access_deny_precedence": True,
            "wordpress_identity_authoritative": False,
            "wordpress_cookie_is_library_session": False,
            "research_job_completion_implies_evidence_truth": False,
            "research_job_automatic_core_promotion": False,
            "native_graph_query_engine": True,
            "native_graph_query_contract": NATIVE_QUERY_CONTRACT,
            "native_graph_filtered_neighborhoods": True,
            "native_graph_reachability": True,
            "native_graph_connected_components": True,
            "native_graph_induced_subgraphs": True,
            "native_graph_structural_statistics": True,
            "native_graph_analytical_relationships_opt_in": True,
            "scientific_document_intelligence": True,
            "scientific_document_figures_charts": True,
            "scientific_document_tables": True,
            "scientific_document_equations": True,
            "scientific_document_captions": True,
            "scientific_document_appendices_supplements": True,
            "scientific_document_datasets": True,
            "scientific_object_source_provenance": True,
            "scientific_object_graph_overlay": True,
            "scientific_visual_values_inferred_from_pixels": False,
            "source_identity_resolution": True,
            "source_identity_exact_doi_resolution": True,
            "source_identity_exact_content_hash_resolution": True,
            "source_identity_normalized_url_resolution": True,
            "source_identity_version_family_detection": True,
            "source_identity_duplicate_candidate_review": True,
            "author_orcid_resolution": True,
            "institution_ror_resolution": True,
            "dataset_doi_url_resolution": True,
            "source_identity_automatic_merge": False,
            "source_identity_title_only_merge": False,
            "retrieval_evaluation": True,
            "retrieval_precision_recall_ndcg_mrr_map": True,
            "retrieval_evidence_coverage_diagnostics": True,
            "retrieval_judged_feedback": True,
            "adaptive_ranking_profiles": True,
            "adaptive_ranking_bounded_rerank": True,
            "adaptive_ranking_automatic_filtering": False,
            "adaptive_ranking_truth_promotion": False,
            "neural_reranking": True,
            "neural_reranking_provider": settings.rerank_provider,
            "neural_reranking_configured": default_reranker_client().configured,
            "neural_reranking_baseline_rank_preserved": True,
            "neural_reranking_score_components_exposed": True,
            "neural_reranking_retrieval_evaluation": True,
            "neural_reranking_automatic_filtering": False,
            "neural_reranking_evidence_promotion": False,
            "neural_reranking_truth_promotion": False,
            "neural_reranking_score_is_probability": False,
            "temporal_knowledge_evolution": True,
            "temporal_historical_availability_snapshots": True,
            "temporal_retrospective_status_lens": True,
            "temporal_correction_retraction_tracking": True,
            "temporal_research_change_sets": True,
            "temporal_later_events_projected_backward_by_default": False,
            "temporal_coincidence_implies_causality": False,
            "methodology_intelligence": True,
            "methodology_study_design_structuring": True,
            "methodology_population_sample_methods_uncertainty": True,
            "methodology_transparency_reproducibility_signals": True,
            "methodology_reporting_coverage": True,
            "methodology_automatic_quality_score": False,
            "methodology_automatic_risk_of_bias_judgment": False,
            "methodology_profile_truth_promotion": False,
            "research_gap_novelty_discovery": True,
            "research_gap_candidate_objects": True,
            "research_gap_external_verification_required": True,
            "research_novelty_candidate_objects": True,
            "research_novelty_automatic_claim": False,
            "research_gap_global_absence_claim": False,
            "reproducible_literature_review_engine": True,
            "literature_review_protocol_fingerprints": True,
            "literature_review_human_screening_decisions": True,
            "literature_review_extraction_lineage": True,
            "literature_review_reproducible_snapshots": True,
            "literature_review_review_state_comparison": True,
            "literature_review_automatic_screening": False,
            "literature_review_automatic_inclusion_exclusion": False,
            "literature_review_automatic_meta_analysis": False,
            "living_evidence_research_evolution": True,
            "living_evidence_review_update_candidates": True,
            "living_evidence_snapshot_comparison": True,
            "living_evidence_explicit_change_events": True,
            "living_evidence_surveillance_plan": True,
            "living_evidence_automatic_search": False,
            "living_evidence_automatic_review_state_change": False,
            "living_evidence_newer_evidence_truth_promotion": False,
            "research_corpus_builder": True,
            "research_corpus_deterministic_manifests": True,
            "research_corpus_row_level_provenance": True,
            "research_corpus_json_export": True,
            "research_corpus_jsonl_export": True,
            "research_corpus_csv_export": True,
            "research_corpus_automatic_quality_judgment": False,
            "research_corpus_automatic_truth_promotion": False,
            "research_corpus_automatic_core_promotion": False,
            "unified_research_runtime_contract": True,
            "unified_runtime_discovery": True,
            "unified_runtime_routing": True,
            "unified_runtime_execution_envelopes": True,
            "unified_runtime_explicit_fallback_policy": True,
            "unified_runtime_python_semantics_authority": True,
            "unified_runtime_cross_runtime_equivalence_claim": False,
            "unified_runtime_automatic_core_promotion": False,
            "cross_runtime_reproducibility_execution_lineage": True,
            "execution_environment_capture": True,
            "execution_input_output_fingerprints": True,
            "execution_parent_child_lineage": True,
            "execution_replay_verification": True,
            "cross_runtime_observed_output_comparison": True,
            "cross_runtime_equivalence_claim": False,
            "execution_lineage_automatic_core_promotion": False,
            "publication_workspace_visual_handoff_package": True,
            "publication_visual_query_portable_state": True,
            "publication_corpus_default_source": "wordpress-main",
            "publication_corpus_live_library_records": True,
            "publication_corpus_canonical_manifest": True,
            "publication_corpus_nonpublication_types_excluded": True,
            "institutional_sources": True,
            "johns_hopkins_dataverse": True,
            "license_reuse_normalization": True,
            "biomedical_evidence": True,
            "pubmed": True,
            "pubmed_central": True,
            "clinicaltrials_gov": True,
            "mesh_2026": True,
            "rxnorm": True,
            "fda_regulatory_intelligence": True,
            "drugs_at_fda": True,
            "fda_drug_labeling": True,
            "fda_ndc_directory": True,
            "faers_adverse_events": True,
            "fda_drug_recalls": True,
            "fda_drug_shortages": True,
            "fda_orange_book": True,
            "medical_terminology": True,
            "icd11_2026": True,
            "mesh_rxnorm_crosswalk": True,
            "semantic_equivalence_guardrail": True,
            "clinical_trial_intelligence": True,
            "clinical_trial_structured_search": True,
            "clinical_trial_comparison": True,
            "clinical_trial_results_state": True,
            "trial_publication_linkage": True,
            "trial_retraction_signals": True,
            "biomedical_evidence_grading": True,
            "study_design_intelligence": True,
            "evidence_body_mapping": True,
            "certainty_domain_readiness": True,
            "automated_formal_grade": False,
            "biomedical_evidence_graph": True,
            "evidence_synthesis": True,
            "trial_publication_graph_linkage": True,
            "regulatory_evidence_graph_context": True,
            "terminology_candidate_graph_context": True,
            "automated_pooled_effect": False,
            "evidence_graph_reliability": True,
            "graph_provenance_ledger": True,
            "graph_content_fingerprint": True,
            "graph_partial_failure_containment": True,
            "institutional_research_network_ii": True,
            "institutional_cross_repository_search": True,
            "institutional_exact_doi_deduplication": True,
            "institutional_provenance_ledger": True,
            "institutional_source_failure_containment": True,
            "institutional_graph_fingerprint": True,
            "private_organizational_knowledge": True,
            "private_organization_scoping": True,
            "private_access_scope_enforcement": True,
            "private_version_lineage": True,
            "private_audit_events": True,
            "private_cross_product_handoffs": True,
            "private_public_search_separation": True,
            "carbon_nature_intelligence": True,
            "carbon_nature_domain_version": "0.5.0",
            "carbon_sequestration_measure_registry": True,
            "carbon_measure_comparison_packets": True,
            "carbon_measure_research_context": True,
            "carbon_evidence_registry": True,
            "carbon_methodology_registry": True,
            "carbon_evidence_methodology_graph": True,
            "carbon_evidence_graph_neighborhoods": True,
            "carbon_evidence_aware_research_context": True,
            "carbon_project_object_model": True,
            "carbon_project_provenance_model": True,
            "carbon_project_packet_template": True,
            "carbon_project_packet_validation": True,
            "carbon_project_packet_persistence": False,
            "automatic_carbon_project_claim_generation": False,
            "automatic_carbon_project_eligibility_determination": False,
            "automatic_carbon_methodology_selection": False,
            "automatic_carbon_claim_validation": False,
            "afolu_knowledge_foundation": True,
            "nature_based_solutions_knowledge_foundation": True,
            "carbon_nature_relationship_registry": True,
            "carbon_nature_research_context_packets": True,
            "afolu_research_librarian_intelligence": True,
            "afolu_research_intent_classification": True,
            "afolu_research_source_planning": True,
            "afolu_evidence_gap_diagnostics": True,
            "afolu_policy_market_freshness_flags": True,
            "automatic_afolu_research_conclusion_generation": False,
            "energy_systems_intelligence": True,
            "energy_systems_domain_version": "1.6.0",
            "sustainable_energy_knowledge_foundation": True,
            "energy_concept_registry": True,
            "energy_relationship_registry": True,
            "energy_source_provenance_registry": True,
            "energy_knowledge_map": True,
            "energy_platform_handoffs": True,
            "energy_numeric_conversion_registry": True,
            "energy_unit_registry": True,
            "energy_carbon_factor_registry": True,
            "energy_heat_content_registry": True,
            "energy_source_bound_conversion_calculator": True,
            "energy_source_bound_carbon_calculator": True,
            "energy_source_bound_heat_content_calculator": True,
            "energy_current_factor_defaults": False,
            "energy_workbench_execution": True,
            "energy_modeling_uncertainty": True,
            "energy_modeling_uncertainty_lab_minimum_version": "0.102.0",
            "energy_modeling_uncertainty_seeded_designs": True,
            "energy_modeling_uncertainty_automatic_workbench_execution": False,
            "energy_spatial_global_intelligence": True,
            "energy_spatial_global_site_intelligence_minimum_version": "4.41.0",
            "energy_spatial_global_site_suitability_scoring": False,
            "energy_spatial_global_automatic_external_fetch": False,
            "energy_grid_storage_reliability": True,
            "energy_grid_storage_workbench_minimum_version": "6.3.0",
            "energy_grid_storage_lab_minimum_version": "0.103.0",
            "energy_grid_storage_real_grid_reliability_declaration": False,
            "energy_grid_storage_missing_parameter_inference": False,
            "energy_indicator_framework": True,
            "energy_indicator_definition_registry": True,
            "energy_indicator_observation_contracts": True,
            "energy_indicator_official_methodology_loaded": False,
            "energy_indicator_calculation": False,
            "energy_indicator_engine": False,
            "energy_renewable_technology_registry": True,
            "energy_renewable_resource_class_registry": True,
            "energy_renewable_technology_assessment_contracts": True,
            "energy_renewable_resource_observation_contracts": True,
            "energy_quantitative_technology_profiles_loaded": False,
            "energy_live_resource_potential_datasets_loaded": False,
            "energy_renewable_suitability_assessment": False,
            "energy_scenario_modeling": True,
            "energy_balance_framework": True,
            "energy_conversion_chain_model": True,
            "energy_supply_demand_balance_model": True,
            "energy_capacity_factor_generation_estimate": True,
            "energy_balance_scenario_contracts": True,
            "energy_time_series_dispatch_simulation": False,
            "energy_grid_reliability_or_adequacy_model": False,
            "energy_storage_physics_simulation": False,
            "energy_economic_optimization": False,
            "energy_scenario_persistence": False,
            "energy_scenario_economics": True,
            "energy_cost_comparison": True,
            "energy_simple_payback": True,
            "energy_net_present_value": True,
            "energy_cost_benefit_analysis": True,
            "energy_cost_efficiency_analysis": True,
            "energy_levelized_cost_estimate": True,
            "energy_economic_scenario_contracts": True,
            "energy_external_price_feed": False,
            "energy_technology_cost_database": False,
            "energy_discount_rate_inference": False,
            "energy_investment_recommendation": False,
            "energy_biological_carbon_bioenergy_integration": True,
            "energy_bioenergy_feedstock_registry": True,
            "energy_bioenergy_pathway_registry": True,
            "energy_carbon_nature_bridge_registry": True,
            "energy_bioenergy_explicit_input_calculators": True,
            "energy_bioenergy_carbon_scenario_contract": True,
            "energy_biomass_carbon_neutrality_assumed": False,
            "energy_bioenergy_lifecycle_emissions_inferred": False,
            "energy_bioenergy_avoided_emissions_inferred": False,
            "energy_carbon_credit_eligibility_determined": False,
            "energy_global_energy_intelligence": True,
            "energy_global_energy_metric_registry": True,
            "energy_global_energy_live_world_bank": True,
            "energy_global_energy_country_profiles": True,
            "energy_global_energy_country_comparison": True,
            "energy_global_energy_embedded_current_values": False,
            "energy_global_energy_latest_observation_is_current_assumed": False,
            "energy_global_energy_cross_source_harmonization_assumed": False,
            "energy_decision_intelligence": True,
            "energy_decision_criterion_registry": True,
            "energy_decision_packet_contract": True,
            "energy_decision_comparison_matrix": True,
            "energy_decision_readiness_inspection": True,
            "energy_decision_automatic_normalization": False,
            "energy_decision_automatic_weight_assignment": False,
            "energy_decision_composite_score": False,
            "energy_decision_automatic_ranking": False,
            "energy_decision_winner_selection": False,
            "energy_decision_studio_execution": False,
            "energy_integrated_platform": True,
            "energy_integrated_platform_release_layers": 9,
            "energy_cross_product_contract_registry": True,
            "energy_integrated_study_contract": True,
            "energy_platform_structural_certification": True,
            "energy_platform_scientific_validation": False,
            "energy_platform_live_deployment_audit": False,
            "energy_cross_product_execution_claimed": True,
            "energy_workbench_explicit_execution_certified": True,
            "energy_workbench_minimum_runtime_version": "6.2.0",
            "energy_workbench_automatic_execution": False,
            "energy_cross_product_runtime_activation_gateway": True,
            "energy_cross_product_runtime_targets": 5,
            "energy_cross_product_handoff_packet_builders": 5,
            "energy_cross_product_pull_transport": True,
            "energy_cross_product_target_consumption_certified": True,
            "energy_cross_product_outbound_push_delivery": False,
            "energy_cross_product_persistence": False,
            "energy_site_intelligence_execution": False,
            "automatic_energy_technology_ranking": False,
            "automatic_energy_policy_recommendation": False,
            "automated_clinical_recommendation": False,
        },
        "ingest_limits": {
            "max_batch_records": settings.max_batch_records,
            "max_body_bytes": settings.max_body_bytes,
            "max_body_mb": settings.max_body_bytes // (1024 * 1024),
        },
        "time": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/v1/platform-core/readiness")
def platform_core_readiness() -> dict[str, Any]:
    return bridge_readiness()


@app.get("/v1/platform-core/capabilities")
def platform_core_capabilities() -> dict[str, Any]:
    return platform_core_client().capabilities()


@app.post("/v1/platform-core/bindings")
async def platform_core_binding_upsert(
    payload: CoreBindingRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return upsert_core_binding(payload)


@app.get("/v1/platform-core/bindings/{library_record_id:path}")
async def platform_core_binding_list(
    library_record_id: str,
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return list_core_bindings(library_record_id, limit=limit)


@app.post("/v1/platform-core/outbox")
async def platform_core_outbox_enqueue(
    payload: CoreOutboxRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return enqueue_core_operation(payload)


@app.get("/v1/platform-core/outbox")
async def platform_core_outbox_read(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return core_outbox_status(limit=limit)


@app.post("/v1/platform-core/outbox/run-once")
async def platform_core_outbox_run_once(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return process_core_outbox_once(limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/platform-core/reconcile/{library_record_id:path}")
async def platform_core_reconcile(
    library_record_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return reconcile_core_binding(library_record_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/ready")
def ready() -> JSONResponse:
    db_state, detail = database_state()
    if db_state != "online":
        return JSONResponse(status_code=503, content={"ok": False, "database": db_state, "detail": detail})
    try:
        payload = stats()
    except Exception as exc:
        return JSONResponse(status_code=503, content={"ok": False, "database": "online", "detail": exc.__class__.__name__})
    return JSONResponse(content={"ok": True, "database": "online", "version": __version__, **payload})


@app.post("/v1/ingest/records")
async def ingest_records_route(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        batch = RecordBatch.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    if len(batch.records) > settings.max_batch_records:
        raise HTTPException(
            status_code=413,
            detail="record batch exceeds configured maximum",
            headers={
                "X-SC-Max-Body-Bytes": str(settings.max_body_bytes),
                "X-SC-Max-Batch-Records": str(settings.max_batch_records),
            },
        )
    if any(record.source_key != batch.source.source_key for record in batch.records):
        raise HTTPException(status_code=400, detail="record source_key does not match batch source")
    legacy_payload={"source":batch.source.model_dump(mode="json"),"records":[record.model_dump(mode="json") for record in batch.records]}
    return ingest_library_normalized_records(legacy_payload, sha256_hex(body))


@app.post("/v1/ingest/edges")
async def ingest_edges_route(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        batch = EdgeBatch.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    return ingest_edges(batch)


@app.delete("/v1/records/{record_id}")
async def delete_record_route(
    record_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return {"ok": True, "record_id": record_id, "deleted": delete_record(record_id)}


@app.get("/v1/biomedical-sources")
def list_biomedical_sources() -> dict[str, Any]:
    return {"schema": "sc-biomedical-sources/1.0", "sources": biomedical_sources.list_sources()}


@app.get("/v1/biomedical-sources/{source_key}/search")
def biomedical_source_search(
    source_key: str,
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(default=10, ge=1, le=50),
    cursor: str = Query(default="", max_length=500),
) -> dict[str, Any]:
    try:
        return biomedical_sources.get(source_key).search(q, limit=limit, cursor=cursor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="biomedical source not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BiomedicalSourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/biomedical/search")
def biomedical_unified_search(
    q: str = Query(..., min_length=1, max_length=500),
    sources: str = Query(default="", max_length=200),
    limit: int = Query(default=5, ge=1, le=20),
) -> dict[str, Any]:
    requested = [item.strip() for item in sources.split(",") if item.strip()] or None
    try:
        return biomedical_sources.unified_search(q, limit=limit, source_keys=requested)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/fda-sources")
def list_fda_sources() -> dict[str, Any]:
    return {"schema": "sc-fda-sources/1.0", "sources": fda_regulatory_sources.list_sources()}


@app.get("/v1/fda-sources/{source_key}/search")
def fda_source_search(
    source_key: str,
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(default=10, ge=1, le=20),
    cursor: str = Query(default="", max_length=20),
) -> dict[str, Any]:
    try:
        return fda_regulatory_sources.get(source_key).search(q, limit=limit, cursor=cursor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="FDA regulatory source not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FDARegulatoryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/fda/search")
def fda_unified_search(
    q: str = Query(..., min_length=1, max_length=500),
    sources: str = Query(default="", max_length=300),
    limit: int = Query(default=4, ge=1, le=10),
) -> dict[str, Any]:
    requested = [item.strip() for item in sources.split(",") if item.strip()] or None
    try:
        return fda_regulatory_sources.unified_search(q, limit=limit, source_keys=requested)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/biomedical/intelligence/search")
def biomedical_intelligence_search(
    q: str = Query(..., min_length=1, max_length=500),
    biomedical_limit: int = Query(default=3, ge=1, le=10),
    regulatory_limit: int = Query(default=3, ge=1, le=10),
) -> dict[str, Any]:
    return {
        "schema": "sc-biomedical-intelligence/1.0",
        "query": q,
        "biomedical": biomedical_sources.unified_search(q, limit=biomedical_limit),
        "regulatory": fda_regulatory_sources.unified_search(q, limit=regulatory_limit),
        "governance": {
            "research_only": True,
            "clinical_decision_support": False,
            "evidence_classes_preserved": True,
            "notice": "Biomedical literature and FDA regulatory records are returned as separate evidence families and must not be treated as equivalent evidence."
        },
        "time": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/v1/medical-terminology")
def medical_terminology_manifest() -> dict[str, Any]:
    return {
        "schema": "sc-medical-terminology-sources/1.0",
        "sources": medical_terminology.source_manifest(),
        "icd11": {
            "configured": icd11_source.configured(),
            "release_id": settings.who_icd_release_id,
            "language": settings.who_icd_language,
            "local_mode": settings.who_icd_local_mode,
        },
        "governance": {
            "research_only": True,
            "clinical_decision_support": False,
            "semantic_equivalence_asserted": False,
        },
    }


@app.get("/v1/medical-terminology/icd11/search")
def icd11_search(
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(default=10, ge=1, le=25),
) -> dict[str, Any]:
    try:
        return icd11_source.search(q, limit=limit)
    except MedicalTerminologyError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/medical-terminology/resolve")
def medical_terminology_resolve(
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(default=5, ge=1, le=10),
) -> dict[str, Any]:
    return medical_terminology.resolve(q, limit=limit)


@app.get("/v1/clinical-trials")
def clinical_trial_manifest() -> dict[str, Any]:
    return clinical_trials.manifest()


@app.get("/v1/clinical-trials/search")
def clinical_trial_search(
    q: str = Query(default="", max_length=500),
    condition: str = Query(default="", max_length=300),
    intervention: str = Query(default="", max_length=300),
    sponsor: str = Query(default="", max_length=300),
    location: str = Query(default="", max_length=300),
    status: str = Query(default="", max_length=200),
    phase: str = Query(default="", max_length=40),
    study_type: str = Query(default="", max_length=40),
    limit: int = Query(default=10, ge=1, le=50),
    cursor: str = Query(default="", max_length=500),
) -> dict[str, Any]:
    try:
        return clinical_trials.search(
            query=q, condition=condition, intervention=intervention, sponsor=sponsor,
            location=location, status=status, phase=phase, study_type=study_type,
            limit=limit, cursor=cursor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ClinicalTrialIntelligenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/clinical-trials/compare")
def clinical_trial_compare(
    nct_ids: str = Query(..., min_length=1, max_length=200),
) -> dict[str, Any]:
    ids = [item.strip() for item in nct_ids.split(",") if item.strip()]
    try:
        return clinical_trials.compare(ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="clinical trial not found") from exc
    except ClinicalTrialIntelligenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/clinical-trials/{nct_id}")
def clinical_trial_detail(nct_id: str) -> dict[str, Any]:
    try:
        return clinical_trials.get_study(nct_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="clinical trial not found") from exc
    except ClinicalTrialIntelligenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/evidence-grading")
def evidence_grading_manifest() -> dict[str, Any]:
    return evidence_grading.manifest()


@app.get("/v1/evidence-grading/search")
def evidence_grading_search(
    q: str = Query(..., min_length=1, max_length=500),
    literature_limit: int = Query(default=8, ge=1, le=20),
    trial_limit: int = Query(default=8, ge=1, le=20),
) -> dict[str, Any]:
    try:
        return evidence_grading.search_body(q, literature_limit=literature_limit, trial_limit=trial_limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/evidence-grading/trial/{nct_id}")
def evidence_grading_trial(nct_id: str) -> dict[str, Any]:
    try:
        return evidence_grading.trial_profile(nct_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="clinical trial not found") from exc
    except ClinicalTrialIntelligenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/biomedical-evidence-graph")
def biomedical_evidence_graph_manifest() -> dict[str, Any]:
    return biomedical_evidence_graph.manifest()


@app.get("/v1/biomedical-evidence-graph/build")
def biomedical_evidence_graph_build(
    q: str = Query(..., min_length=1, max_length=500),
    literature_limit: int = Query(default=8, ge=1, le=20),
    trial_limit: int = Query(default=8, ge=1, le=20),
    concept_limit: int = Query(default=3, ge=1, le=5),
    regulatory_limit: int = Query(default=2, ge=1, le=5),
) -> dict[str, Any]:
    try:
        return biomedical_evidence_graph.build_graph(
            q, literature_limit=literature_limit, trial_limit=trial_limit,
            concept_limit=concept_limit, regulatory_limit=regulatory_limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/biomedical-evidence-graph/synthesis")
def biomedical_evidence_graph_synthesis(
    q: str = Query(..., min_length=1, max_length=500),
    literature_limit: int = Query(default=8, ge=1, le=20),
    trial_limit: int = Query(default=8, ge=1, le=20),
    concept_limit: int = Query(default=3, ge=1, le=5),
    regulatory_limit: int = Query(default=2, ge=1, le=5),
) -> dict[str, Any]:
    try:
        return biomedical_evidence_graph.synthesis(
            q, literature_limit=literature_limit, trial_limit=trial_limit,
            concept_limit=concept_limit, regulatory_limit=regulatory_limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/biomedical-evidence-graph/reproducibility")
def biomedical_evidence_graph_reproducibility(
    q: str = Query(..., min_length=1, max_length=500),
    literature_limit: int = Query(default=8, ge=1, le=20),
    trial_limit: int = Query(default=8, ge=1, le=20),
    concept_limit: int = Query(default=3, ge=1, le=5),
    regulatory_limit: int = Query(default=2, ge=1, le=5),
) -> dict[str, Any]:
    try:
        return biomedical_evidence_graph.reproducibility_capsule(
            q, literature_limit=literature_limit, trial_limit=trial_limit,
            concept_limit=concept_limit, regulatory_limit=regulatory_limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/biomedical-evidence-graph/trial/{nct_id}")
def biomedical_evidence_graph_trial(nct_id: str) -> dict[str, Any]:
    try:
        return biomedical_evidence_graph.trial_neighborhood(nct_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="clinical trial not found") from exc
    except ClinicalTrialIntelligenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/private-organizational-knowledge")
def private_organizational_knowledge_manifest() -> dict[str, Any]:
    return private_organizational_knowledge.manifest()


@app.post("/v1/private-organizational-knowledge/ingest")
async def private_organizational_knowledge_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        packet = PrivateKnowledgeIngestRequest.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    if len(packet.records) > settings.max_batch_records:
        raise HTTPException(status_code=413, detail="private record batch exceeds configured maximum")
    return private_organizational_knowledge.ingest(packet, sha256_hex(body))


@app.post("/v1/private-organizational-knowledge/search")
async def private_organizational_knowledge_search(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        packet = PrivateKnowledgeSearchRequest.model_validate_json(body)
        return private_organizational_knowledge.search(packet)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc


@app.post("/v1/private-organizational-knowledge/record")
async def private_organizational_knowledge_record(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        packet = PrivateRecordRequest.model_validate_json(body)
        return private_organizational_knowledge.get_record(packet)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="private record not found or not authorized") from exc


@app.post("/v1/private-organizational-knowledge/versions")
async def private_organizational_knowledge_versions(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        packet = PrivateRecordRequest.model_validate_json(body)
        return private_organizational_knowledge.versions(packet)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="private record not found or not authorized") from exc


@app.post("/v1/private-organizational-knowledge/handoff")
async def private_organizational_knowledge_handoff(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        packet = PrivateHandoffRequest.model_validate_json(body)
        return private_organizational_knowledge.handoff(packet)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="private record not found or not authorized") from exc


@app.get("/v1/energy-systems")
def energy_systems_manifest() -> dict[str, Any]:
    return energy_systems.manifest()


@app.get("/v1/energy-systems/platform-framework")
def energy_systems_platform_framework() -> dict[str, Any]:
    return energy_systems.platform_framework()


@app.get("/v1/energy-systems/platform-contracts")
def energy_systems_platform_contracts() -> dict[str, Any]:
    return energy_systems.platform_contracts()


@app.get("/v1/energy-systems/platform-study-template")
def energy_systems_platform_study_template() -> dict[str, Any]:
    return energy_systems.platform_study_template()


@app.get("/v1/energy-systems/platform-certification")
def energy_systems_platform_certification() -> dict[str, Any]:
    return energy_systems.platform_certification()


@app.get("/v1/energy-systems/runtime-framework")
def energy_systems_runtime_framework() -> dict[str, Any]:
    return energy_systems.runtime_framework()


@app.get("/v1/energy-systems/modeling-uncertainty-framework")
def energy_systems_modeling_uncertainty_framework() -> dict[str, Any]:
    return energy_systems.modeling_uncertainty_framework()


@app.get("/v1/energy-systems/uncertainty-study-template")
def energy_systems_uncertainty_study_template() -> dict[str, Any]:
    return energy_systems.uncertainty_study_template()


@app.get("/v1/energy-systems/spatial-global-framework")
def energy_systems_spatial_global_framework() -> dict[str, Any]:
    return energy_systems.spatial_global_framework()


@app.get("/v1/energy-systems/spatial-profile-template")
def energy_systems_spatial_profile_template() -> dict[str, Any]:
    return energy_systems.spatial_profile_template()


@app.get("/v1/energy-systems/grid-storage-reliability-framework")
def energy_systems_grid_storage_reliability_framework() -> dict[str, Any]:
    return energy_systems.grid_storage_reliability_framework()


@app.get("/v1/energy-systems/storage-scenario-template")
def energy_systems_storage_scenario_template() -> dict[str, Any]:
    return energy_systems.storage_scenario_template()


@app.get("/v1/energy-systems/reliability-scenario-template")
def energy_systems_reliability_scenario_template() -> dict[str, Any]:
    return energy_systems.reliability_scenario_template()




@app.get("/v1/energy-systems/runtime-consumers")
def energy_systems_runtime_consumers() -> dict[str, Any]:
    return energy_systems.runtime_consumers()


@app.get("/v1/energy-systems/runtime-targets")
def energy_systems_runtime_targets() -> dict[str, Any]:
    return energy_systems.runtime_targets()


@app.get("/v1/energy-systems/runtime-targets/{target_key}")
def energy_systems_runtime_target(target_key: str) -> dict[str, Any]:
    try:
        return energy_systems.runtime_target(target_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy runtime target not found") from exc


@app.get("/v1/energy-systems/runtime-handoff-template/{target_key}")
def energy_systems_runtime_handoff_template(target_key: str) -> dict[str, Any]:
    try:
        return energy_systems.runtime_handoff_template(target_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy runtime target not found") from exc


@app.get("/v1/energy-systems/runtime-handoff/{target_key}")
def energy_systems_runtime_handoff(
    target_key: str,
    study: str = Query(..., min_length=2, max_length=12000),
) -> dict[str, Any]:
    try:
        return energy_systems.runtime_handoff(target_key=target_key, study_json=study)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy runtime target not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/runtime-readiness/{target_key}")
def energy_systems_runtime_readiness(
    target_key: str,
    study: str = Query(..., min_length=2, max_length=12000),
) -> dict[str, Any]:
    try:
        return energy_systems.runtime_readiness(target_key=target_key, study_json=study)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy runtime target not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/concepts")
def energy_systems_concepts(
    q: str = Query(default="", max_length=500),
    concept_type: str = Query(default="", max_length=100),
    domain: str = Query(default="", max_length=100),
    source: str = Query(default="", max_length=160),
    limit: int = Query(default=100, ge=1, le=250),
) -> dict[str, Any]:
    return energy_systems.concepts(q=q, concept_type=concept_type, domain=domain, source=source, limit=limit)


@app.get("/v1/energy-systems/concepts/{concept_key}")
def energy_systems_concept(concept_key: str) -> dict[str, Any]:
    try:
        return energy_systems.concept(concept_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy concept not found") from exc


@app.get("/v1/energy-systems/relationships")
def energy_systems_relationships(
    subject: str = Query(default="", max_length=160),
    predicate: str = Query(default="", max_length=160),
    object_key: str = Query(default="", alias="object", max_length=160),
    limit: int = Query(default=250, ge=1, le=500),
) -> dict[str, Any]:
    return energy_systems.relationships(subject=subject, predicate=predicate, object_key=object_key, limit=limit)


@app.get("/v1/energy-systems/sources")
def energy_systems_sources() -> dict[str, Any]:
    return energy_systems.sources()


@app.get("/v1/energy-systems/sources/{source_key}")
def energy_systems_source(source_key: str) -> dict[str, Any]:
    try:
        return energy_systems.source(source_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy source not found") from exc


@app.get("/v1/energy-systems/knowledge-map")
def energy_systems_knowledge_map() -> dict[str, Any]:
    return energy_systems.knowledge_map()


@app.get("/v1/energy-systems/handoffs")
def energy_systems_handoffs() -> dict[str, Any]:
    return energy_systems.handoffs()


@app.get("/v1/energy-systems/registry")
def energy_systems_registry() -> dict[str, Any]:
    return energy_systems.registry()


@app.get("/v1/energy-systems/units")
def energy_systems_units() -> dict[str, Any]:
    return energy_systems.units()


@app.get("/v1/energy-systems/conversion-factors")
def energy_systems_conversion_factors() -> dict[str, Any]:
    return energy_systems.conversion_factors()


@app.get("/v1/energy-systems/carbon-factors")
def energy_systems_carbon_factors(
    q: str = Query(default="", max_length=500),
    fuel: str = Query(default="", max_length=120),
    unit: str = Query(default="", max_length=80),
    limit: int = Query(default=100, ge=1, le=250),
) -> dict[str, Any]:
    return energy_systems.carbon_factors(q=q, fuel=fuel, unit=unit, limit=limit)


@app.get("/v1/energy-systems/heat-content-factors")
def energy_systems_heat_content_factors(
    q: str = Query(default="", max_length=500),
    fuel: str = Query(default="", max_length=120),
    unit: str = Query(default="", max_length=80),
    limit: int = Query(default=100, ge=1, le=250),
) -> dict[str, Any]:
    return energy_systems.heat_content_factors(q=q, fuel=fuel, unit=unit, limit=limit)


@app.get("/v1/energy-systems/methodology-rules")
def energy_systems_methodology_rules() -> dict[str, Any]:
    return energy_systems.methodology_rules()


@app.get("/v1/energy-systems/indicator-framework")
def energy_systems_indicator_framework() -> dict[str, Any]:
    return energy_systems.indicator_framework()


@app.get("/v1/energy-systems/indicators")
def energy_systems_indicators(
    q: str = Query(default="", max_length=500),
    dimension: str = Query(default="", max_length=80),
    theme: str = Query(default="", max_length=120),
    subtheme: str = Query(default="", max_length=160),
    limit: int = Query(default=100, ge=1, le=100),
) -> dict[str, Any]:
    return energy_systems.indicators(q=q, dimension=dimension, theme=theme, subtheme=subtheme, limit=limit)


@app.get("/v1/energy-systems/indicators/{indicator_code}")
def energy_systems_indicator(indicator_code: str) -> dict[str, Any]:
    try:
        return energy_systems.indicator(indicator_code)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy sustainability indicator not found") from exc


@app.get("/v1/energy-systems/indicator-observation-template/{indicator_code}")
def energy_systems_indicator_observation_template(indicator_code: str) -> dict[str, Any]:
    try:
        return energy_systems.indicator_observation_template(indicator_code)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy sustainability indicator not found") from exc


@app.get("/v1/energy-systems/technology-framework")
def energy_systems_technology_framework() -> dict[str, Any]:
    return energy_systems.technology_framework()


@app.get("/v1/energy-systems/technologies")
def energy_systems_technologies(
    q: str = Query(default="", max_length=500),
    family: str = Query(default="", max_length=100),
    output: str = Query(default="", max_length=100),
    resource_class: str = Query(default="", max_length=160),
    limit: int = Query(default=100, ge=1, le=100),
) -> dict[str, Any]:
    return energy_systems.technologies(q=q, family=family, output=output, resource_class=resource_class, limit=limit)


@app.get("/v1/energy-systems/technologies/{technology_key}")
def energy_systems_technology(technology_key: str) -> dict[str, Any]:
    try:
        return energy_systems.technology(technology_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Renewable technology not found") from exc


@app.get("/v1/energy-systems/resource-classes")
def energy_systems_resource_classes() -> dict[str, Any]:
    return energy_systems.resource_classes()


@app.get("/v1/energy-systems/resource-classes/{resource_key}")
def energy_systems_resource_class(resource_key: str) -> dict[str, Any]:
    try:
        return energy_systems.resource_class(resource_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Renewable resource class not found") from exc


@app.get("/v1/energy-systems/technology-assessment-template/{technology_key}")
def energy_systems_technology_assessment_template(technology_key: str) -> dict[str, Any]:
    try:
        return energy_systems.technology_assessment_template(technology_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Renewable technology not found") from exc


@app.get("/v1/energy-systems/resource-observation-template/{resource_key}")
def energy_systems_resource_observation_template(resource_key: str) -> dict[str, Any]:
    try:
        return energy_systems.resource_observation_template(resource_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Renewable resource class not found") from exc


@app.get("/v1/energy-systems/technology-comparison-template")
def energy_systems_technology_comparison_template() -> dict[str, Any]:
    return energy_systems.technology_comparison_template()


@app.get("/v1/energy-systems/convert")
def energy_systems_convert(
    value: str = Query(..., min_length=1, max_length=80),
    from_unit: str = Query(..., alias="from", min_length=1, max_length=80),
    to_unit: str = Query(..., alias="to", min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.convert_energy(value=value, from_unit=from_unit, to_unit=to_unit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy conversion unit not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/carbon-estimate")
def energy_systems_carbon_estimate(
    factor_key: str = Query(..., min_length=1, max_length=160),
    quantity: str = Query(..., min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.estimate_carbon(factor_key=factor_key, quantity=quantity)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy carbon factor not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/heat-content-estimate")
def energy_systems_heat_content_estimate(
    factor_key: str = Query(..., min_length=1, max_length=160),
    quantity: str = Query(..., min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.estimate_heat_content(factor_key=factor_key, quantity=quantity)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Energy heat-content factor not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/balance-framework")
def energy_systems_balance_framework() -> dict[str, Any]:
    return energy_systems.balance_framework()


@app.get("/v1/energy-systems/conversion-chain")
def energy_systems_conversion_chain(
    input_kwh: str = Query(..., min_length=1, max_length=80),
    efficiencies: str = Query(..., min_length=1, max_length=500),
    labels: str = Query(default="", max_length=500),
) -> dict[str, Any]:
    try:
        return energy_systems.conversion_chain(input_kwh=input_kwh, efficiencies=efficiencies, labels=labels)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/supply-demand-balance")
def energy_systems_supply_demand_balance(
    domestic_supply_kwh: str = Query(default="0", max_length=80),
    imports_kwh: str = Query(default="0", max_length=80),
    storage_discharge_kwh: str = Query(default="0", max_length=80),
    final_demand_kwh: str = Query(default="0", max_length=80),
    exports_kwh: str = Query(default="0", max_length=80),
    storage_charge_kwh: str = Query(default="0", max_length=80),
    losses_kwh: str = Query(default="0", max_length=80),
    tolerance_kwh: str = Query(default="0.001", max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.supply_demand_balance(
            domestic_supply_kwh=domestic_supply_kwh,
            imports_kwh=imports_kwh,
            storage_discharge_kwh=storage_discharge_kwh,
            final_demand_kwh=final_demand_kwh,
            exports_kwh=exports_kwh,
            storage_charge_kwh=storage_charge_kwh,
            losses_kwh=losses_kwh,
            tolerance_kwh=tolerance_kwh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/generation-estimate")
def energy_systems_generation_estimate(
    capacity_kw: str = Query(..., min_length=1, max_length=80),
    capacity_factor_pct: str = Query(..., min_length=1, max_length=80),
    hours: str = Query(default="8760", min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.generation_estimate(capacity_kw=capacity_kw, capacity_factor_pct=capacity_factor_pct, hours=hours)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/balance-scenario-template")
def energy_systems_balance_scenario_template() -> dict[str, Any]:
    return energy_systems.balance_scenario_template()

@app.get("/v1/energy-systems/economics-framework")
def energy_systems_economics_framework() -> dict[str, Any]:
    return energy_systems.economics_framework()

@app.get("/v1/energy-systems/energy-cost-comparison")
def energy_systems_energy_cost_comparison(baseline_energy_kwh: str = Query(..., min_length=1, max_length=80), baseline_price_per_kwh: str = Query(..., min_length=1, max_length=80), candidate_energy_kwh: str = Query(..., min_length=1, max_length=80), candidate_price_per_kwh: str = Query(..., min_length=1, max_length=80), baseline_fixed_cost: str = Query(default="0", max_length=80), candidate_fixed_cost: str = Query(default="0", max_length=80), currency: str = Query(default="currency-unit", max_length=24)) -> dict[str, Any]:
    try: return energy_systems.energy_cost_comparison(baseline_energy_kwh=baseline_energy_kwh, baseline_price_per_kwh=baseline_price_per_kwh, candidate_energy_kwh=candidate_energy_kwh, candidate_price_per_kwh=candidate_price_per_kwh, baseline_fixed_cost=baseline_fixed_cost, candidate_fixed_cost=candidate_fixed_cost, currency=currency)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/v1/energy-systems/simple-payback")
def energy_systems_simple_payback(initial_cost: str = Query(..., min_length=1, max_length=80), annual_net_savings: str = Query(..., min_length=1, max_length=80), currency: str = Query(default="currency-unit", max_length=24)) -> dict[str, Any]:
    try: return energy_systems.simple_payback(initial_cost=initial_cost, annual_net_savings=annual_net_savings, currency=currency)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/v1/energy-systems/npv")
def energy_systems_npv(initial_cost: str = Query(..., min_length=1, max_length=80), annual_net_cash_flow: str = Query(..., min_length=1, max_length=80), discount_rate_pct: str = Query(..., min_length=1, max_length=80), years: str = Query(..., min_length=1, max_length=8), residual_value: str = Query(default="0", max_length=80), currency: str = Query(default="currency-unit", max_length=24)) -> dict[str, Any]:
    try: return energy_systems.npv(initial_cost=initial_cost, annual_net_cash_flow=annual_net_cash_flow, discount_rate_pct=discount_rate_pct, years=years, residual_value=residual_value, currency=currency)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/v1/energy-systems/cost-benefit")
def energy_systems_cost_benefit(initial_cost: str = Query(..., min_length=1, max_length=80), annual_cost: str = Query(..., min_length=1, max_length=80), annual_benefit: str = Query(..., min_length=1, max_length=80), discount_rate_pct: str = Query(..., min_length=1, max_length=80), years: str = Query(..., min_length=1, max_length=8), residual_value: str = Query(default="0", max_length=80), currency: str = Query(default="currency-unit", max_length=24)) -> dict[str, Any]:
    try: return energy_systems.cost_benefit(initial_cost=initial_cost, annual_cost=annual_cost, annual_benefit=annual_benefit, discount_rate_pct=discount_rate_pct, years=years, residual_value=residual_value, currency=currency)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/v1/energy-systems/cost-efficiency")
def energy_systems_cost_efficiency(total_cost: str = Query(..., min_length=1, max_length=80), energy_saved_kwh: str = Query(default="0", max_length=80), co2e_avoided_kg: str = Query(default="0", max_length=80), currency: str = Query(default="currency-unit", max_length=24)) -> dict[str, Any]:
    try: return energy_systems.cost_efficiency(total_cost=total_cost, energy_saved_kwh=energy_saved_kwh, co2e_avoided_kg=co2e_avoided_kg, currency=currency)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/v1/energy-systems/levelized-energy-cost")
def energy_systems_levelized_energy_cost(initial_cost: str = Query(..., min_length=1, max_length=80), annual_operating_cost: str = Query(..., min_length=1, max_length=80), annual_energy_kwh: str = Query(..., min_length=1, max_length=80), discount_rate_pct: str = Query(..., min_length=1, max_length=80), years: str = Query(..., min_length=1, max_length=8), residual_value: str = Query(default="0", max_length=80), currency: str = Query(default="currency-unit", max_length=24)) -> dict[str, Any]:
    try: return energy_systems.levelized_energy_cost(initial_cost=initial_cost, annual_operating_cost=annual_operating_cost, annual_energy_kwh=annual_energy_kwh, discount_rate_pct=discount_rate_pct, years=years, residual_value=residual_value, currency=currency)
    except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/v1/energy-systems/economic-scenario-template")
def energy_systems_economic_scenario_template() -> dict[str, Any]:
    return energy_systems.economic_scenario_template()


@app.get("/v1/energy-systems/global-energy-framework")
def energy_systems_global_energy_framework() -> dict[str, Any]:
    return energy_systems.global_energy_framework()


@app.get("/v1/energy-systems/global-energy-sources")
def energy_systems_global_energy_sources() -> dict[str, Any]:
    return energy_systems.global_energy_sources()


@app.get("/v1/energy-systems/global-energy-metrics")
def energy_systems_global_energy_metrics(
    q: str = Query(default="", max_length=500),
    category: str = Query(default="", max_length=80),
    limit: int = Query(default=100, ge=1, le=100),
) -> dict[str, Any]:
    return energy_systems.global_energy_metrics(q=q, category=category, limit=limit)


@app.get("/v1/energy-systems/global-energy-profile-template")
def energy_systems_global_energy_profile_template() -> dict[str, Any]:
    return energy_systems.global_energy_profile_template()


@app.get("/v1/energy-systems/global-energy-country-profile")
def energy_systems_global_energy_country_profile(
    country: str = Query(..., min_length=2, max_length=3),
    start_year: int | None = Query(default=None, ge=1960, le=2100),
    end_year: int | None = Query(default=None, ge=1960, le=2100),
    include_series: bool = Query(default=True),
) -> dict[str, Any]:
    try:
        return energy_systems.global_energy_country_profile(
            country=country, start_year=start_year, end_year=end_year, include_series=include_series
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GlobalEnergyDataError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/energy-systems/global-energy-compare")
def energy_systems_global_energy_compare(
    countries: str = Query(..., min_length=2, max_length=80),
    metric: str = Query(..., min_length=1, max_length=100),
    start_year: int | None = Query(default=None, ge=1960, le=2100),
    end_year: int | None = Query(default=None, ge=1960, le=2100),
) -> dict[str, Any]:
    try:
        return energy_systems.global_energy_compare(
            countries=countries, metric_key=metric, start_year=start_year, end_year=end_year
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GlobalEnergyDataError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/energy-systems/decision-framework")
def energy_systems_decision_framework() -> dict[str, Any]:
    return energy_systems.decision_framework()


@app.get("/v1/energy-systems/decision-criteria")
def energy_systems_decision_criteria(
    q: str = Query(default="", max_length=500),
    dimension: str = Query(default="", max_length=80),
    limit: int = Query(default=100, ge=1, le=100),
) -> dict[str, Any]:
    return energy_systems.decision_criteria(q=q, dimension=dimension, limit=limit)


@app.get("/v1/energy-systems/decision-packet-template")
def energy_systems_decision_packet_template() -> dict[str, Any]:
    return energy_systems.decision_packet_template()


@app.get("/v1/energy-systems/decision-comparison-matrix")
def energy_systems_decision_comparison_matrix(
    packet: str = Query(..., min_length=2, max_length=7000),
) -> dict[str, Any]:
    try:
        return energy_systems.decision_comparison_matrix(packet_json=packet)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/decision-readiness")
def energy_systems_decision_readiness(
    packet: str = Query(..., min_length=2, max_length=7000),
) -> dict[str, Any]:
    try:
        return energy_systems.decision_readiness(packet_json=packet)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/bioenergy-framework")
def energy_systems_bioenergy_framework() -> dict[str, Any]:
    return energy_systems.bioenergy_framework()


@app.get("/v1/energy-systems/bioenergy-feedstocks")
def energy_systems_bioenergy_feedstocks(
    q: str = Query(default="", max_length=500),
    limit: int = Query(default=100, ge=1, le=100),
) -> dict[str, Any]:
    return energy_systems.bioenergy_feedstocks(q=q, limit=limit)


@app.get("/v1/energy-systems/bioenergy-pathways")
def energy_systems_bioenergy_pathways(
    q: str = Query(default="", max_length=500),
    family: str = Query(default="", max_length=120),
    limit: int = Query(default=100, ge=1, le=100),
) -> dict[str, Any]:
    return energy_systems.bioenergy_pathways(q=q, family=family, limit=limit)


@app.get("/v1/energy-systems/bioenergy-pathways/{pathway_key}")
def energy_systems_bioenergy_pathway(pathway_key: str) -> dict[str, Any]:
    try:
        return energy_systems.bioenergy_pathway(pathway_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Bioenergy pathway not found") from exc


@app.get("/v1/energy-systems/biological-carbon-bridges")
def energy_systems_biological_carbon_bridges() -> dict[str, Any]:
    return energy_systems.biological_carbon_bridges()


@app.get("/v1/energy-systems/feedstock-energy-estimate")
def energy_systems_feedstock_energy_estimate(
    mass_tonnes: str = Query(..., min_length=1, max_length=80),
    energy_content_kwh_per_tonne: str = Query(..., min_length=1, max_length=80),
    conversion_efficiency_pct: str = Query(default="100", min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.feedstock_energy_estimate(mass_tonnes=mass_tonnes, energy_content_kwh_per_tonne=energy_content_kwh_per_tonne, conversion_efficiency_pct=conversion_efficiency_pct)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/anaerobic-digestion-energy-estimate")
def energy_systems_anaerobic_digestion_energy_estimate(
    feedstock_mass_tonnes: str = Query(..., min_length=1, max_length=80),
    biogas_yield_m3_per_tonne: str = Query(..., min_length=1, max_length=80),
    methane_fraction_pct: str = Query(..., min_length=1, max_length=80),
    methane_energy_kwh_per_m3: str = Query(..., min_length=1, max_length=80),
    conversion_efficiency_pct: str = Query(default="100", min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.anaerobic_digestion_energy_estimate(feedstock_mass_tonnes=feedstock_mass_tonnes, biogas_yield_m3_per_tonne=biogas_yield_m3_per_tonne, methane_fraction_pct=methane_fraction_pct, methane_energy_kwh_per_m3=methane_energy_kwh_per_m3, conversion_efficiency_pct=conversion_efficiency_pct)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/biochar-carbon-estimate")
def energy_systems_biochar_carbon_estimate(
    biochar_mass_kg: str = Query(..., min_length=1, max_length=80),
    carbon_fraction_pct: str = Query(..., min_length=1, max_length=80),
    stable_fraction_pct: str = Query(..., min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.biochar_carbon_estimate(biochar_mass_kg=biochar_mass_kg, carbon_fraction_pct=carbon_fraction_pct, stable_fraction_pct=stable_fraction_pct)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/biomass-to-oil-energy-estimate")
def energy_systems_biomass_to_oil_energy_estimate(
    feedstock_mass_tonnes: str = Query(..., min_length=1, max_length=80),
    oil_yield_mass_pct: str = Query(..., min_length=1, max_length=80),
    oil_energy_content_kwh_per_tonne: str = Query(..., min_length=1, max_length=80),
    downstream_conversion_efficiency_pct: str = Query(default="100", min_length=1, max_length=80),
) -> dict[str, Any]:
    try:
        return energy_systems.biomass_to_oil_energy_estimate(feedstock_mass_tonnes=feedstock_mass_tonnes, oil_yield_mass_pct=oil_yield_mass_pct, oil_energy_content_kwh_per_tonne=oil_energy_content_kwh_per_tonne, downstream_conversion_efficiency_pct=downstream_conversion_efficiency_pct)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/energy-systems/bioenergy-scenario-template")
def energy_systems_bioenergy_scenario_template() -> dict[str, Any]:
    return energy_systems.bioenergy_scenario_template()


@app.get("/v1/carbon-nature")
def carbon_nature_manifest() -> dict[str, Any]:
    return carbon_nature.manifest()


@app.get("/v1/carbon-nature/concepts")
def carbon_nature_concepts(
    concept_type: str | None = Query(default=None, max_length=80),
    domain: str | None = Query(default=None, max_length=120),
    q: str | None = Query(default=None, max_length=500),
) -> dict[str, Any]:
    return carbon_nature.concepts(concept_type=concept_type, domain=domain, q=q)


@app.get("/v1/carbon-nature/concepts/{concept_key}")
def carbon_nature_concept(concept_key: str) -> dict[str, Any]:
    try:
        return carbon_nature.concept(concept_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature concept not found") from exc


@app.get("/v1/carbon-nature/relationships")
def carbon_nature_relationships(
    subject: str | None = Query(default=None, max_length=120),
    predicate: str | None = Query(default=None, max_length=120),
    object_key: str | None = Query(default=None, alias="object", max_length=120),
) -> dict[str, Any]:
    return carbon_nature.relationships(subject=subject, predicate=predicate, object_key=object_key)


@app.get("/v1/carbon-nature/measures")
def carbon_nature_measures(
    q: str | None = Query(default=None, max_length=500),
    family: str | None = Query(default=None, max_length=120),
    system: str | None = Query(default=None, max_length=120),
    pool: str | None = Query(default=None, max_length=120),
    gas: str | None = Query(default=None, max_length=120),
    mrv_family: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    return carbon_nature.measures(
        q=q, family=family, system=system, pool=pool, gas=gas, mrv_family=mrv_family, limit=limit
    )


@app.get("/v1/carbon-nature/measures/compare")
def carbon_nature_measure_comparison(
    keys: str = Query(..., min_length=1, max_length=800),
) -> dict[str, Any]:
    requested = [item.strip() for item in keys.split(",") if item.strip()]
    try:
        return carbon_nature.compare_measures(requested)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature measure not found") from exc


@app.get("/v1/carbon-nature/measures/{measure_key}")
def carbon_nature_measure(measure_key: str) -> dict[str, Any]:
    try:
        return carbon_nature.measure(measure_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature measure not found") from exc


@app.get("/v1/carbon-nature/evidence")
def carbon_nature_evidence(
    q: str | None = Query(default=None, max_length=500),
    record_type: str | None = Query(default=None, max_length=120),
    authority_class: str | None = Query(default=None, max_length=160),
    concept: str | None = Query(default=None, max_length=160),
    measure: str | None = Query(default=None, max_length=160),
    methodology: str | None = Query(default=None, max_length=160),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    return carbon_nature.evidence_records(
        q=q,
        record_type=record_type,
        authority_class=authority_class,
        concept=concept,
        measure=measure,
        methodology=methodology,
        limit=limit,
    )


@app.get("/v1/carbon-nature/evidence/{evidence_key}")
def carbon_nature_evidence_record(evidence_key: str) -> dict[str, Any]:
    try:
        return carbon_nature.evidence_record(evidence_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature evidence record not found") from exc


@app.get("/v1/carbon-nature/methodologies")
def carbon_nature_methodologies(
    q: str | None = Query(default=None, max_length=500),
    family: str | None = Query(default=None, max_length=120),
    measure: str | None = Query(default=None, max_length=160),
    outcome: str | None = Query(default=None, max_length=160),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    return carbon_nature.methodologies(q=q, family=family, measure=measure, outcome=outcome, limit=limit)


@app.get("/v1/carbon-nature/methodologies/{methodology_key}")
def carbon_nature_methodology(methodology_key: str) -> dict[str, Any]:
    try:
        return carbon_nature.methodology(methodology_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature methodology not found") from exc


@app.get("/v1/carbon-nature/evidence-graph")
def carbon_nature_evidence_graph(
    node_type: str | None = Query(default=None, max_length=40),
    node_key: str | None = Query(default=None, max_length=180),
    predicate: str | None = Query(default=None, max_length=180),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    return carbon_nature.evidence_graph(
        node_type=node_type,
        node_key=node_key,
        predicate=predicate,
        limit=limit,
    )


@app.get("/v1/carbon-nature/evidence-graph/neighborhood/{node_key}")
def carbon_nature_evidence_graph_neighborhood(
    node_key: str,
    limit: int = Query(default=100, ge=1, le=300),
) -> dict[str, Any]:
    try:
        return carbon_nature.evidence_graph_neighborhood(node_key, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature evidence graph node not found") from exc


@app.get("/v1/carbon-nature/project-object-model")
def carbon_nature_project_object_model() -> dict[str, Any]:
    return carbon_nature.project_object_model()


@app.get("/v1/carbon-nature/project-object-types")
def carbon_nature_project_object_types() -> dict[str, Any]:
    return carbon_nature.project_object_types()


@app.get("/v1/carbon-nature/project-object-types/{object_type_key}")
def carbon_nature_project_object_type(object_type_key: str) -> dict[str, Any]:
    try:
        return carbon_nature.project_object_type(object_type_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Carbon & Nature project object type not found") from exc


@app.get("/v1/carbon-nature/provenance-event-types")
def carbon_nature_provenance_event_types() -> dict[str, Any]:
    return carbon_nature.provenance_event_types()


@app.get("/v1/carbon-nature/project-packet-template")
def carbon_nature_project_packet_template() -> dict[str, Any]:
    return carbon_nature.project_packet_template()


@app.post("/v1/carbon-nature/project-packets/validate")
async def carbon_nature_validate_project_packet(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="project packet must be valid UTF-8 JSON") from exc
    return carbon_nature.validate_project_packet(payload)


@app.get("/v1/carbon-nature/research-librarian")
def carbon_nature_research_librarian_manifest() -> dict[str, Any]:
    return carbon_nature.research_librarian_manifest()


@app.get("/v1/carbon-nature/research-librarian/intents")
def carbon_nature_research_intents() -> dict[str, Any]:
    return carbon_nature.research_intents()


@app.get("/v1/carbon-nature/research-librarian/source-roles")
def carbon_nature_research_source_roles() -> dict[str, Any]:
    return carbon_nature.research_source_roles()


@app.get("/v1/carbon-nature/research-librarian/guidance")
def carbon_nature_research_guidance(
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(default=12, ge=1, le=30),
) -> dict[str, Any]:
    try:
        return carbon_nature.research_guidance(q, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/carbon-nature/research-context")
def carbon_nature_research_context(
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(default=12, ge=1, le=30),
) -> dict[str, Any]:
    try:
        return carbon_nature.research_context(q, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/global-source-federation/readiness")
def global_source_federation_readiness() -> dict[str, Any]:
    return global_source_federation_registry.readiness()


@app.get("/v1/global-source-federation/registry")
def global_source_federation_registry_snapshot(
    family: str = Query(default="", max_length=120),
    capability: str = Query(default="", max_length=120),
    collection: str = Query(default="", max_length=120),
    authority: str = Query(default="", max_length=160),
    q: str = Query(default="", max_length=240),
) -> dict[str, Any]:
    return global_source_federation_registry.snapshot(
        family=family, capability=capability, collection=collection, authority=authority, q=q,
    )


@app.get("/v1/global-source-federation/collections")
def global_source_federation_collections() -> dict[str, Any]:
    return global_source_federation_registry.collections()


@app.get("/v1/global-source-federation/sources/{source_id}")
def global_source_federation_source(source_id: str) -> dict[str, Any]:
    try:
        return global_source_federation_registry.source(source_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="global source not found") from exc


@app.post("/v1/global-source-federation/connectors/validate")
def global_source_federation_validate_connector(payload: dict[str, Any]) -> dict[str, Any]:
    return global_source_federation_registry.validate_connector_manifest(payload)


@app.get("/v1/global-source-federation/connectors/{connector_id}")
def global_source_federation_connector(connector_id: str) -> dict[str, Any]:
    try:
        return global_source_federation_registry.connector(connector_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="global source connector not found") from exc


@app.get("/v1/original-language-corpus/readiness")
def original_language_corpus_readiness_endpoint() -> dict[str, Any]:
    return original_language_corpus_readiness()


@app.post("/v1/original-language-corpus/validate")
def original_language_corpus_validate(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_capture_payload(payload)


@app.post("/v1/original-language-corpus/package")
def original_language_corpus_package(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        package = build_capture_package(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    for key in ("_raw_bytes", "_raw_text", "_normalized_text", "_source_metadata", "_provenance"):
        package.pop(key, None)
    package["persisted"] = False
    return package


@app.post("/v1/admin/original-language-corpus/captures")
async def original_language_corpus_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(payload, dict):
            raise ValueError("capture payload must be an object")
        return ingest_original_language_capture(payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/original-language-corpus/captures/{capture_id}")
async def original_language_corpus_capture(
    capture_id: str,
    request: Request,
    include_text: bool = Query(default=False),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return get_original_language_capture(capture_id, include_text=include_text)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="original-language capture not found") from exc


@app.get("/v1/ocr-htr-transcription/readiness")
def ocr_htr_transcription_readiness_endpoint() -> dict[str, Any]:
    return ocr_htr_transcription_readiness()


@app.post("/v1/ocr-htr-transcription/validate")
def ocr_htr_transcription_validate(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_derivation_payload(payload)


@app.post("/v1/ocr-htr-transcription/package")
def ocr_htr_transcription_package(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        package = build_derivation_package(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    for key in ("_source_bytes", "_output_text", "_source_metadata", "_provenance"):
        package.pop(key, None)
    package["persisted"] = False
    return package


@app.post("/v1/admin/ocr-htr-transcription/runs")
async def ocr_htr_transcription_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(payload, dict):
            raise ValueError("derivation payload must be an object")
        return ingest_text_derivation(payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/ocr-htr-transcription/runs/{run_id}")
async def ocr_htr_transcription_run(
    run_id: str,
    request: Request,
    include_text: bool = Query(default=False),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return get_text_derivation_run(run_id, include_text=include_text)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="text derivation run not found") from exc


@app.get("/v1/linguistic-corpus/readiness")
def linguistic_corpus_readiness_endpoint() -> dict[str, Any]:
    return linguistic_corpus_readiness()


@app.post("/v1/linguistic-corpus/validate")
def linguistic_corpus_validate(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_linguistic_corpus_payload(payload)


@app.post("/v1/linguistic-corpus/package")
def linguistic_corpus_package(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        package = build_linguistic_corpus_package(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Package construction is non-persisting and may return token text, but never source-media bytes.
    return package


@app.post("/v1/linguistic-corpus/kwic")
def linguistic_corpus_kwic(payload: dict[str, Any]) -> dict[str, Any]:
    corpus_payload = payload.get("corpus") if isinstance(payload.get("corpus"), dict) else payload
    query = str(payload.get("query") or "")
    try:
        package = build_linguistic_corpus_package(corpus_payload)
        return linguistic_kwic_from_package(
            package, query,
            window_tokens=int(payload.get("window_tokens", 5)),
            case_sensitive=bool(payload.get("case_sensitive", False)),
            limit=int(payload.get("limit", 100)),
            offset=int(payload.get("offset", 0)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/linguistic-corpus/frequencies")
def linguistic_corpus_frequencies(payload: dict[str, Any]) -> dict[str, Any]:
    corpus_payload = payload.get("corpus") if isinstance(payload.get("corpus"), dict) else payload
    try:
        package = build_linguistic_corpus_package(corpus_payload)
        return linguistic_frequency_table(
            package,
            min_count=int(payload.get("min_count", 1)),
            limit=int(payload.get("limit", 100)),
            words_only=bool(payload.get("words_only", True)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/admin/linguistic-corpora")
async def linguistic_corpus_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(payload, dict):
            raise ValueError("linguistic corpus payload must be an object")
        return ingest_linguistic_corpus(payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/linguistic-corpora/{corpus_id}")
async def linguistic_corpus_get(
    corpus_id: str,
    request: Request,
    include_tokens: bool = Query(default=False),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return get_linguistic_corpus(corpus_id, include_tokens=include_tokens)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="linguistic corpus not found") from exc


@app.post("/v1/admin/linguistic-corpora/{corpus_id}/kwic")
async def linguistic_corpus_persisted_kwic(
    corpus_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(payload, dict):
            raise ValueError("KWIC query payload must be an object")
        return kwic_persisted_corpus(
            corpus_id, str(payload.get("query") or ""),
            window_tokens=int(payload.get("window_tokens", 5)),
            case_sensitive=bool(payload.get("case_sensitive", False)),
            limit=int(payload.get("limit", 100)),
            offset=int(payload.get("offset", 0)),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="linguistic corpus not found") from exc
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc



@app.get("/v1/cross-language-resolution/readiness")
def cross_language_resolution_readiness_endpoint() -> dict[str, Any]:
    return cross_language_resolution_readiness()


@app.post("/v1/cross-language-resolution/validate-authority")
def cross_language_resolution_validate_authority(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_cross_language_authority_payload(payload)


@app.post("/v1/cross-language-resolution/candidates")
def cross_language_resolution_candidates(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        authority_payload = payload.get("authority") or {}
        query = payload.get("query") or {}
        limit = int(payload.get("limit", 25))
        authority = build_cross_language_authority_package(authority_payload)
        return generate_entity_resolution_candidates(authority, query, limit=limit)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/cross-language-resolution/case")
def cross_language_resolution_case(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_resolution_case(payload.get("authority") or {}, payload.get("query") or {}, limit=int(payload.get("limit",25)))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/admin/cross-language-authorities")
async def cross_language_authority_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(payload, dict): raise ValueError("authority payload must be an object")
        return ingest_authority_registry(payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/admin/cross-language-resolution-cases")
async def cross_language_resolution_case_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        return ingest_resolution_case(payload.get("query") or payload, limit=int(payload.get("limit",25)))
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/cross-language-resolution-cases/{case_id:path}")
async def cross_language_resolution_case_get(
    case_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try: return get_resolution_case(case_id)
    except KeyError as exc: raise HTTPException(status_code=404, detail="resolution case not found") from exc


@app.post("/v1/admin/cross-language-resolution-cases/{case_id:path}/decision")
async def cross_language_resolution_decision_ingest(
    case_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        return ingest_resolution_decision(case_id, payload)
    except KeyError as exc: raise HTTPException(status_code=404, detail="resolution case not found") from exc
    except (ValueError, json.JSONDecodeError) as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc





# Knowledge Library v5.66.0 — Library State Migration & WordPress Data Retirement
@app.get("/api/library/v1")
def library_api_v1_root() -> dict[str, Any]:
    c = library_api_service_contract()
    return {"schema":"sc-library-api-service-root/1.0","service":"sustainable-catalyst-knowledge-library","library_version":"5.74.0","backend_version":__version__,"api_version":c["api_version"],"base_path":c["base_path"],"state":c["state"],"wordpress_required":False,"links":{"service":"/api/library/v1/service","readiness":"/api/library/v1/readiness","capabilities":"/api/library/v1/capabilities","routes":"/api/library/v1/routes","integrations":"/api/library/v1/integrations"}}

@app.get("/api/library/v1/service")
def library_api_v1_service() -> dict[str, Any]: return library_api_service_contract()

@app.get("/api/library/v1/health")
def library_api_v1_health() -> dict[str, Any]:
    db_state, detail = database_state()
    return {"schema":"sc-library-api-health/1.0","ok":db_state=="online","service":"sustainable-catalyst-knowledge-library","library_version":"6.12.0","backend_version":__version__,"api_version":"1.0","database":db_state,"database_detail":detail,"wordpress_required":False}

@app.get("/api/library/v1/readiness")
def library_api_v1_readiness() -> dict[str, Any]: return library_api_readiness()

@app.get("/api/library/v1/capabilities")
def library_api_v1_capabilities() -> dict[str, Any]: return library_api_capability_catalog()

@app.get("/api/library/v1/routes")
def library_api_v1_routes() -> dict[str, Any]:
    routes=library_api_route_catalog(); return {"schema":"sc-library-api-route-catalog/1.0","api_version":"1.0","count":len(routes),"routes":routes}

@app.get("/api/library/v1/stats")
def library_api_v1_stats() -> dict[str, Any]: return {"schema":"sc-library-api-stats/1.0","data":stats()}

@app.get("/api/library/v1/search")
def library_api_v1_search(q: str="", object_type: str|None=None, source_key: str|None=None, topic: str|None=None, year_from: int|None=None, year_to: int|None=None, sort: str="relevance", limit: int=20, offset: int=0, mode: str="hybrid") -> dict[str, Any]:
    result=orchestrate_library_search({"q":q,"object_type":object_type,"source_key":source_key,"topic":topic,"year_from":year_from,"year_to":year_to,"sort":sort,"limit":limit,"offset":offset,"mode":mode,"rerank":"none","include_core":True})
    items=list(result.get("results") or [])
    page=library_api_page_envelope(items,limit=int(result.get("limit",limit)),offset=int(result.get("offset",offset)),total=result.get("total"))
    return {"schema":"sc-library-api-search-response/1.0","query":result.get("query",q),"filters":result.get("filters",{}),"retrieval":result.get("retrieval",{}),"reranking":result.get("reranking",{}),"orchestration":result.get("orchestration",{}),**page}

@app.get("/api/library/v1/records/{record_id:path}")
def library_api_v1_record(record_id: str, include_body: bool=True) -> dict[str, Any]:
    record=get_record(record_id,include_body=include_body)
    if record is None: raise HTTPException(status_code=404,detail=library_api_error_envelope("record-not-found","Library record not found",status=404))
    return {"schema":"sc-library-api-record/1.0","record":record}

@app.get("/api/library/v1/runtime-authority")
def library_api_v1_runtime_authority() -> dict[str, Any]: return runtime_authority_readiness()

@app.get("/api/library/v1/federation/readiness")
def library_api_v1_federation_readiness() -> dict[str, Any]: return library_federation_readiness()

@app.get("/api/library/v1/artifacts/readiness")
def library_api_v1_artifact_readiness() -> dict[str, Any]: return artifact_storage_readiness()

@app.get("/api/library/v1/pipelines/readiness")
def library_api_v1_pipeline_readiness() -> dict[str, Any]: return pipeline_readiness()

@app.get("/api/library/v1/compute/readiness")
def library_api_v1_compute_readiness() -> dict[str, Any]: return compute_broker_readiness()

@app.get("/api/library/v1/web-application")
def library_api_v1_web_application() -> dict[str, Any]: return library_web_application_contract()

@app.get("/api/library/v1/web-application/readiness")
def library_api_v1_web_application_readiness() -> dict[str, Any]: return library_web_readiness()

@app.get("/api/library/v1/wordpress-adapter")
def library_api_v1_wordpress_adapter() -> dict[str, Any]: return wordpress_thin_adapter_contract()

@app.get("/api/library/v1/wordpress-adapter/readiness")
def library_api_v1_wordpress_adapter_readiness() -> dict[str, Any]: return wordpress_thin_adapter_readiness()

@app.get("/api/library/v1/wordpress-adapter/consolidation")
def library_api_v1_wordpress_adapter_consolidation() -> dict[str, Any]:
    return wordpress_thin_adapter_consolidation()

@app.post("/api/library/v1/admin/wordpress-adapter/consolidation/certify")
async def library_api_v1_wordpress_adapter_consolidation_certify(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return certify_wordpress_thin_adapter_consolidation(json.loads(body.decode("utf-8")) if body else {})
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc


@app.get("/api/library/v1/integrations")
def library_api_v1_integrations() -> dict[str, Any]: return cross_product_registry_contract()

@app.get("/api/library/v1/integrations/readiness")
def library_api_v1_integrations_readiness() -> dict[str, Any]: return cross_product_integration_readiness()

@app.get("/api/library/v1/integrations/{product_key}")
def library_api_v1_integration_product(product_key: str) -> dict[str, Any]:
    try: return cross_product_product_contract(product_key)
    except KeyError as exc: raise HTTPException(status_code=404, detail=library_api_error_envelope("integration-not-found","Cross-product integration not found",status=404)) from exc

@app.post("/api/library/v1/integrations/{product_key}/exchange/validate")
async def library_api_v1_integration_validate(product_key: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return validate_cross_product_exchange(product_key,payload)
    except KeyError as exc: raise HTTPException(status_code=404, detail=library_api_error_envelope("integration-not-found","Cross-product integration not found",status=404)) from exc
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.post("/api/library/v1/admin/integrations/{product_key}/bindings")
async def library_api_v1_integration_binding(product_key: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return persist_cross_product_binding(product_key,payload)
    except KeyError as exc: raise HTTPException(status_code=404, detail=library_api_error_envelope("integration-not-found","Cross-product integration not found",status=404)) from exc
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc



@app.get("/api/library/v1/client-framework")
def library_api_v1_client_framework() -> dict[str, Any]: return library_client_framework_contract()
@app.get("/api/library/v1/client-framework/readiness")
def library_api_v1_client_framework_readiness() -> dict[str, Any]: return library_client_framework_readiness()

@app.get("/api/library/v1/domain-authority")
def library_api_v1_domain_authority() -> dict[str, Any]: return library_domain_authority_contract()
@app.get("/api/library/v1/domain-authority/readiness")
def library_api_v1_domain_authority_readiness() -> dict[str, Any]: return library_domain_authority_readiness()
@app.get("/api/library/v1/domain-authority/migration-plan")
def library_api_v1_domain_migration_plan() -> dict[str, Any]: return library_domain_migration_plan()

@app.get("/api/library/v1/catalog")
def library_api_v1_catalog() -> dict[str, Any]: return library_catalog_contract()

@app.get("/api/library/v1/catalog/readiness")
def library_api_v1_catalog_readiness() -> dict[str, Any]: return library_catalog_readiness()

@app.get("/api/library/v1/research-objects/{record_id:path}")
def library_api_v1_research_object(record_id: str, include_body: bool=True) -> dict[str, Any]:
    obj=get_library_research_object(record_id,include_body=include_body,public_only=True)
    if obj is None: raise HTTPException(status_code=404,detail=library_api_error_envelope("research-object-not-found","Library research object not found",status=404))
    return obj

@app.post("/api/library/v1/admin/catalog/records/validate")
async def library_api_v1_catalog_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    return validate_library_catalog_upsert(payload)

@app.post("/api/library/v1/admin/catalog/records")
async def library_api_v1_catalog_upsert(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    validation=validate_library_catalog_upsert(payload)
    if not validation.get("valid"): raise HTTPException(status_code=422,detail=validation)
    return upsert_library_catalog_record(payload,sha256_hex(body))

@app.delete("/api/library/v1/admin/catalog/records/{record_id:path}")
async def library_api_v1_catalog_delete(record_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    return delete_library_catalog_record(record_id)


def _library_research_state_error(exc: Exception):
    if isinstance(exc, PermissionError): raise HTTPException(status_code=403,detail=str(exc))
    if isinstance(exc, KeyError): raise HTTPException(status_code=404,detail=str(exc).strip("'"))
    if isinstance(exc, ValueError): raise HTTPException(status_code=422,detail=str(exc))
    raise exc

@app.get("/api/library/v1/research-state")
def library_api_v1_research_state() -> dict[str, Any]: return library_research_state_contract()

@app.get("/api/library/v1/research-state/readiness")
def library_api_v1_research_state_readiness() -> dict[str, Any]: return library_research_state_readiness()

@app.get("/api/library/v1/admin/research-state/owners/{owner_identity_id:path}")
async def library_api_v1_research_owner_state(owner_identity_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return library_research_owner_state(owner_identity_id)
    except Exception as exc: _library_research_state_error(exc)

async def _library_research_state_signed_json(request: Request, authorization: str|None, timestamp: str|None, signature: str|None) -> dict[str, Any]:
    body=await authorize_write(request,authorization,timestamp,signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    if not isinstance(payload,dict): raise HTTPException(status_code=422,detail="payload-must-be-object")
    return payload

@app.post("/api/library/v1/admin/research-state/projects")
async def library_api_v1_research_project_upsert(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return upsert_library_research_project(payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/projects/{project_id:path}/references")
async def library_api_v1_project_reference(project_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return add_library_project_reference(project_id,payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/projects/{project_id:path}/bundles")
async def library_api_v1_source_bundle(project_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return create_library_source_bundle(project_id,payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/saved-searches")
async def library_api_v1_saved_search(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return create_library_saved_search(payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/watchlists")
async def library_api_v1_watchlist(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return create_library_watchlist(payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/queue")
async def library_api_v1_research_queue(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return enqueue_library_research_item(payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/collections")
async def library_api_v1_research_collection(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return create_library_research_collection(payload)
    except Exception as exc: _library_research_state_error(exc)

@app.post("/api/library/v1/admin/research-state/collections/{collection_id:path}/items")
async def library_api_v1_research_collection_item(collection_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _library_research_state_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return add_library_research_collection_item(collection_id,payload)
    except Exception as exc: _library_research_state_error(exc)

@app.get("/api/library/v1/ingestion")
def library_api_v1_ingestion() -> dict[str, Any]: return library_source_ingestion_contract()

@app.get("/api/library/v1/ingestion/readiness")
def library_api_v1_ingestion_readiness() -> dict[str, Any]: return library_source_ingestion_readiness()

@app.post("/api/library/v1/admin/ingestion/normalize")
async def library_api_v1_ingestion_normalize(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    result=normalize_library_source_ingestion(payload)
    if not result.get("valid"): raise HTTPException(status_code=422,detail=result)
    return result

@app.post("/api/library/v1/admin/ingestion/records")
async def library_api_v1_ingestion_records(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    try: return ingest_library_normalized_records(payload,sha256_hex(body))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/admin/ingestion/sources/{source_key:path}")
async def library_api_v1_ingestion_source_state(source_key: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: result=library_source_ingestion_state(source_key)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    if result is None: raise HTTPException(status_code=404,detail="source-not-found")
    return result

@app.get("/api/library/v1/retrieval")
def library_api_v1_retrieval_contract() -> dict[str, Any]:
    return library_retrieval_contract()

@app.get("/api/library/v1/retrieval/readiness")
def library_api_v1_retrieval_readiness() -> dict[str, Any]:
    return library_retrieval_readiness()

@app.get("/api/library/v1/retrieval/facets")
def library_api_v1_retrieval_facets() -> dict[str, Any]:
    return library_retrieval_facets()

@app.get("/api/library/v1/retrieval/search")
def library_api_v1_retrieval_search(q: str="", object_type: str|None=None, source_key: str|None=None, topic: str|None=None, year_from: int|None=None, year_to: int|None=None, sort: str="relevance", limit: int=20, offset: int=0, mode: str="hybrid", include_core: bool=True) -> dict[str, Any]:
    try:
        return orchestrate_library_search({"q":q,"object_type":object_type,"source_key":source_key,"topic":topic,"year_from":year_from,"year_to":year_to,"sort":sort,"limit":limit,"offset":offset,"mode":mode,"rerank":"none","include_core":include_core})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/admin/retrieval/plan")
async def library_api_v1_retrieval_plan(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    try: return plan_library_retrieval(payload)
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/retrieval/search")
async def library_api_v1_retrieval_search_admin(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    try: return orchestrate_library_search(payload)
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/discovery")
def library_api_v1_advanced_discovery_contract() -> dict[str, Any]:
    return advanced_discovery_contract()

@app.get("/api/library/v1/discovery/readiness")
def library_api_v1_advanced_discovery_readiness() -> dict[str, Any]:
    return advanced_discovery_readiness()

@app.post("/api/library/v1/discovery/plan")
async def library_api_v1_advanced_discovery_plan(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Discovery payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Discovery payload must be an object", status=422))
    try:
        return plan_advanced_discovery(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/discovery/search")
async def library_api_v1_advanced_discovery_search(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Discovery payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Discovery payload must be an object", status=422))
    try:
        return execute_advanced_discovery(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/discovery/projects/{project_id:path}/search")
async def library_api_v1_project_advanced_discovery_search(project_id: str, request: Request) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request)
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Discovery payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Discovery payload must be an object", status=422))
    try:
        project = saved_workspace_project_context(owner, project_id)
        return execute_project_advanced_discovery(payload, project)
    except Exception as exc:
        _library_workspace_error(exc)

@app.get("/api/library/v1/provenance")
def library_api_v1_provenance_contract() -> dict[str, Any]:
    return library_provenance_graph_contract()

@app.get("/api/library/v1/provenance/readiness")
def library_api_v1_provenance_readiness() -> dict[str, Any]:
    return library_provenance_graph_readiness()

@app.get("/api/library/v1/provenance/records/{record_id:path}")
def library_api_v1_record_provenance(record_id: str, version_limit: int=25) -> dict[str, Any]:
    try: return library_record_provenance(record_id,version_limit=version_limit)
    except ValueError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.get("/api/library/v1/evidence-graph/{record_id:path}")
def library_api_v1_evidence_graph(record_id: str, depth: int=2, limit: int=250, include_core: bool=True) -> dict[str, Any]:
    try: return library_evidence_graph(record_id,depth=depth,limit=limit,include_core=include_core)
    except ValueError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.get("/api/library/v1/research-graph")
def library_api_v1_research_graph_contract() -> dict[str, Any]:
    return research_graph_navigation_contract()

@app.get("/api/library/v1/research-graph/readiness")
def library_api_v1_research_graph_readiness() -> dict[str, Any]:
    return research_graph_navigation_readiness()

@app.get("/api/library/v1/research-graph/records/{record_id:path}/neighborhood")
def library_api_v1_research_graph_neighborhood(record_id: str, depth: int=2, limit: int=250, include_core: bool=True, edge_families: str="") -> dict[str, Any]:
    try:
        return research_graph_neighborhood(record_id, depth=depth, limit=limit, include_core=include_core, edge_families=edge_families)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@app.get("/api/library/v1/research-graph/records/{record_id:path}/summary")
def library_api_v1_research_graph_summary(record_id: str, depth: int=1, limit: int=250, include_core: bool=True) -> dict[str, Any]:
    try:
        return research_graph_summary(record_id, depth=depth, limit=limit, include_core=include_core)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@app.post("/api/library/v1/research-graph/path")
async def library_api_v1_research_graph_path(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Research graph path payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Research graph path payload must be an object", status=422))
    try:
        return research_graph_path(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/admin/citations")
async def library_api_v1_citation_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    try: return create_library_citation(payload)
    except Exception as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/citations/{record_id:path}/import-metadata")
async def library_api_v1_citation_import(record_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return import_library_citations(record_id)
    except ValueError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/citations/core-handoff")
async def library_api_v1_citation_core_handoff(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: payload=json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
    try: return library_citation_core_handoff(payload)
    except Exception as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/language")
def library_api_v1_language_contract() -> dict[str, Any]: return library_language_contract()

@app.get("/api/library/v1/language/readiness")
def library_api_v1_language_readiness() -> dict[str, Any]: return library_language_readiness()

@app.get("/api/library/v1/language/captures/{capture_id:path}")
def library_api_v1_language_capture(capture_id: str, include_text: bool=False) -> dict[str, Any]:
    try: return library_language_capture(capture_id,include_text=include_text)
    except KeyError as exc: raise HTTPException(status_code=404,detail="capture-not-found") from exc

@app.get("/api/library/v1/language/derivations/{run_id:path}")
def library_api_v1_language_derivation(run_id: str, include_text: bool=False) -> dict[str, Any]:
    try: return library_language_derivation(run_id,include_text=include_text)
    except KeyError as exc: raise HTTPException(status_code=404,detail="derivation-not-found") from exc

@app.get("/api/library/v1/language/corpora/{corpus_id:path}")
def library_api_v1_linguistic_corpus(corpus_id: str, include_tokens: bool=False) -> dict[str, Any]:
    try: return library_linguistic_corpus(corpus_id,include_tokens=include_tokens)
    except KeyError as exc: raise HTTPException(status_code=404,detail="corpus-not-found") from exc

@app.get("/api/library/v1/language/corpora/{corpus_id:path}/kwic")
def library_api_v1_linguistic_kwic(corpus_id: str, q: str, window_tokens: int=5, case_sensitive: bool=False, limit: int=100, offset: int=0) -> dict[str, Any]:
    try: return library_linguistic_kwic(corpus_id,q,window_tokens=window_tokens,case_sensitive=case_sensitive,limit=limit,offset=offset)
    except KeyError as exc: raise HTTPException(status_code=404,detail="corpus-not-found") from exc

@app.get("/api/library/v1/language/entity-resolution/{case_id:path}")
def library_api_v1_language_resolution_case(case_id: str) -> dict[str, Any]:
    try: return library_resolution_case(case_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="resolution-case-not-found") from exc

@app.get("/api/library/v1/language/alignments/{matrix_id:path}")
def library_api_v1_language_alignment(matrix_id: str) -> dict[str, Any]:
    try: return library_alignment(matrix_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="alignment-not-found") from exc

@app.get("/api/library/v1/language/documents/{record_id:path}/intelligence")
def library_api_v1_language_document_intelligence(record_id: str) -> dict[str, Any]:
    try: return library_scientific_document_intelligence(record_id)
    except ValueError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

async def _language_signed_json(request: Request, authorization: str|None, x_sc_timestamp: str|None, x_sc_signature: str|None) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/captures/validate")
async def library_api_v1_language_capture_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_language_capture(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/language/captures")
async def library_api_v1_language_capture_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_language_capture(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/derivations/validate")
async def library_api_v1_language_derivation_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_language_derivation(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/language/derivations")
async def library_api_v1_language_derivation_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_language_derivation(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/corpora/validate")
async def library_api_v1_language_corpus_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_linguistic_corpus(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/language/corpora")
async def library_api_v1_language_corpus_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_linguistic_corpus(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/authorities")
async def library_api_v1_language_authority_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_language_authority(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/entity-resolution/cases")
async def library_api_v1_language_resolution_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_resolution_case(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/entity-resolution/{case_id:path}/decisions")
async def library_api_v1_language_resolution_decision(case_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_resolution_decision(case_id,await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except KeyError as exc: raise HTTPException(status_code=404,detail="resolution-case-not-found") from exc
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/language/alignments/validate")
async def library_api_v1_language_alignment_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_alignment(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/language/alignments")
async def library_api_v1_language_alignment_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_alignment(await _language_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/reproducibility")
def library_api_v1_reproducibility_contract() -> dict[str, Any]: return library_reproducibility_contract()

@app.get("/api/library/v1/reproducibility/readiness")
def library_api_v1_reproducibility_readiness() -> dict[str, Any]: return library_reproducibility_readiness()

@app.get("/api/library/v1/reproducibility/runtime")
def library_api_v1_reproducibility_runtime() -> dict[str, Any]: return reproducibility_status()

@app.get("/api/library/v1/reproducibility/packages/{package_id:path}")
def library_api_v1_research_package(package_id: str, include_manifest: bool=True) -> dict[str, Any]:
    try: return get_library_research_package(package_id,include_manifest=include_manifest)
    except (KeyError,ValueError,RuntimeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

async def _reproducibility_signed_json(request: Request, authorization: str|None, x_sc_timestamp: str|None, x_sc_signature: str|None) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/reproducibility/packages/validate")
async def library_api_v1_research_package_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_research_package(await _reproducibility_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/reproducibility/packages")
async def library_api_v1_research_package_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_research_package(await _reproducibility_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except (ValueError,KeyError,RuntimeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/reproducibility/packages/{package_id:path}/verify")
async def library_api_v1_research_package_verify(package_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _reproducibility_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return verify_library_research_package(package_id,payload)
    except (ValueError,KeyError,RuntimeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/federation/global")
def library_api_v1_global_federation_ii_contract() -> dict[str, Any]:
    return global_federation_ii_contract()

@app.get("/api/library/v1/federation/global/readiness")
def library_api_v1_global_federation_ii_readiness() -> dict[str, Any]:
    return global_federation_ii_readiness()

@app.get("/api/library/v1/federation/global/lenses")
def library_api_v1_global_federation_ii_lenses() -> dict[str, Any]:
    return global_federation_ii_lenses()

@app.get("/api/library/v1/federation/global/sources/{source_id}")
def library_api_v1_global_federation_ii_source(source_id: str) -> dict[str, Any]:
    try:
        return global_federation_ii_source_profile(source_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="global-federation-source-not-found") from exc

@app.post("/api/library/v1/federation/global/plan")
async def library_api_v1_global_federation_ii_plan(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Federation payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Federation payload must be an object", status=422))
    try:
        return plan_global_federation_ii(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/federation/global/discover")
async def library_api_v1_global_federation_ii_discover(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Federation discovery payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Federation discovery payload must be an object", status=422))
    try:
        return execute_global_federation_ii_discovery(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/federation")
def library_api_v1_federation_contract() -> dict[str, Any]:
    return library_federation_contract()

@app.get("/api/library/v1/federation/sources")
def library_api_v1_federation_sources(family: str="", capability: str="", collection: str="", authority: str="", q: str="") -> dict[str, Any]:
    return library_federation_snapshot(family=family,capability=capability,collection=collection,authority=authority,q=q)

@app.get("/api/library/v1/federation/sources/{source_id}")
def library_api_v1_federation_source(source_id: str) -> dict[str, Any]:
    try: return library_federation_source(source_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="federation-source-not-found") from exc

@app.get("/api/library/v1/federation/connectors/{connector_id}")
def library_api_v1_federation_connector(connector_id: str) -> dict[str, Any]:
    try: return library_federation_connector(connector_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="federation-connector-not-found") from exc

@app.get("/api/library/v1/federation/connectors/{connector_id}/status")
def library_api_v1_federation_connector_status(connector_id: str) -> dict[str, Any]:
    try: return library_federation_connector_status(connector_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="federation-connector-not-found") from exc

@app.get("/api/library/v1/federation/collections")
def library_api_v1_federation_collections() -> dict[str, Any]:
    return library_federation_collections()

@app.get("/api/library/v1/federation/certification")
def library_api_v1_federation_certification() -> dict[str, Any]:
    return library_federation_certification(persist=False)

async def _federation_signed_json(request: Request, authorization: str|None, x_sc_timestamp: str|None, x_sc_signature: str|None) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/federation/connectors/validate")
async def library_api_v1_federation_connector_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_federation_connector(await _federation_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/federation/plan")
async def library_api_v1_federation_plan(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return plan_library_federation_execution(await _federation_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/federation/certifications/validate")
async def library_api_v1_federation_certification_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_federation_certification(await _federation_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/federation/certifications")
async def library_api_v1_federation_certification_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _federation_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return library_federation_certification(persist=True)
    except (ValueError,RuntimeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/workflows")
def library_api_v1_workflows() -> dict[str, Any]:
    return library_workflow_contract()

@app.get("/api/library/v1/workflows/readiness")
def library_api_v1_workflows_readiness() -> dict[str, Any]:
    return library_workflow_readiness()

async def _workflow_signed_json(request: Request, authorization: str|None, x_sc_timestamp: str|None, x_sc_signature: str|None) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return json.loads(body.decode("utf-8")) if body else {}
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/workflows/validate")
async def library_api_v1_workflow_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_workflow_control(await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.get("/api/library/v1/admin/workflows/jobs")
async def library_api_v1_workflow_jobs(request: Request, state: str="", capability: str="", limit: int=100, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return library_background_jobs(state=state,capability=capability,limit=limit)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/admin/workflows/jobs/{job_id}")
async def library_api_v1_workflow_job(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return library_background_job(job_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/workflows/jobs")
async def library_api_v1_workflow_job_submit(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return submit_library_background_job(await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/workflows/jobs/{job_id}/cancel")
async def library_api_v1_workflow_job_cancel(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return cancel_library_background_job(job_id,await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except KeyError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/admin/workflows/workers")
async def library_api_v1_workflow_workers(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    return library_workflow_workers()

@app.get("/api/library/v1/admin/workflows/dead-letters")
async def library_api_v1_workflow_dead_letters(request: Request, state: str="open", limit: int=100, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    return library_workflow_dead_letters(state=state,limit=limit)

@app.post("/api/library/v1/admin/workflows/recover-expired-leases")
async def library_api_v1_workflow_recover(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload=await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return recover_library_workflow_leases(limit=int(payload.get("limit") or 100))
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/workflows/pipelines/validate")
async def library_api_v1_workflow_pipeline_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    return validate_library_pipeline_workflow(await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))

@app.post("/api/library/v1/admin/workflows/pipelines")
async def library_api_v1_workflow_pipeline_create(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    try: return create_library_pipeline_workflow(await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature))
    except (ValueError,KeyError,RuntimeError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/admin/workflows/pipelines/{run_id}")
async def library_api_v1_workflow_pipeline(run_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return library_pipeline_workflow(run_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/workflows/pipelines/{run_id}/resume")
async def library_api_v1_workflow_pipeline_resume(run_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await _workflow_signed_json(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return resume_library_pipeline_workflow(run_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc
    except (ValueError,RuntimeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/saved-workspaces")
def library_api_v1_saved_workspaces() -> dict[str, Any]:
    return saved_workspaces_contract()

@app.get("/api/library/v1/saved-workspaces/readiness")
def library_api_v1_saved_workspaces_readiness() -> dict[str, Any]:
    return saved_workspaces_readiness()

@app.get("/api/library/v1/navigation")
def library_api_v1_navigation() -> dict[str, Any]:
    return unified_navigation_contract()

@app.get("/api/library/v1/navigation/readiness")
def library_api_v1_navigation_readiness() -> dict[str, Any]:
    return unified_navigation_readiness()

@app.get("/api/library/v1/navigation/bootstrap")
def library_api_v1_navigation_bootstrap() -> dict[str, Any]:
    return unified_navigation_bootstrap()

@app.get("/api/library/v1/navigation/resolve")
def library_api_v1_navigation_resolve(path: str="/research") -> dict[str, Any]:
    return resolve_unified_navigation_route(path)

@app.get("/api/library/v1/research-interface")
def library_api_v1_research_interface() -> dict[str, Any]:
    return independent_research_interface_contract()

@app.get("/api/library/v1/research-interface/readiness")
def library_api_v1_research_interface_readiness() -> dict[str, Any]:
    return independent_research_interface_readiness()

@app.get("/api/library/v1/research-interface/bootstrap")
def library_api_v1_research_interface_bootstrap() -> dict[str, Any]:
    return independent_research_interface_bootstrap()

@app.get("/api/library/v1/research-interface/search")
def library_api_v1_research_interface_search(q: str="", mode: str="hybrid", object_type: str|None=None, source_key: str|None=None, topic: str|None=None, year_from: int|None=None, year_to: int|None=None, sort: str="relevance", limit: int=20, offset: int=0) -> dict[str, Any]:
    payload={"q":q,"mode":mode,"object_type":object_type,"source_key":source_key,"topic":topic,"year_from":year_from,"year_to":year_to,"sort":sort,"limit":limit,"offset":offset}
    return independent_research_interface_search(payload)

@app.get("/api/library/v1/research-interface/records/{record_id:path}")
def library_api_v1_research_interface_record(record_id: str, include_body: bool=True, version_limit: int=12, evidence_depth: int=1, evidence_limit: int=120) -> dict[str, Any]:
    try:
        return independent_research_interface_record(record_id,include_body=include_body,version_limit=version_limit,evidence_depth=evidence_depth,evidence_limit=evidence_limit)
    except ValueError as exc:
        raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.get("/api/library/v1/admin/research-interface/owners/{owner_identity_id:path}")
async def library_api_v1_research_interface_owner(owner_identity_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        return independent_research_interface_owner(owner_identity_id)
    except KeyError as exc:
        raise HTTPException(status_code=404,detail=str(exc).strip(chr(39))) from exc

@app.get("/api/library/v1/product")
def library_api_v1_product() -> dict[str, Any]:
    return independent_library_product_contract()

@app.get("/api/library/v1/product/readiness")
def library_api_v1_product_readiness() -> dict[str, Any]:
    return independent_library_product_readiness()

@app.get("/api/library/v1/product/release")
def library_api_v1_product_release() -> dict[str, Any]:
    return independent_library_product_release()

@app.get("/api/library/v1/independent-application")
def library_api_v1_independent_application() -> dict[str, Any]:
    return independent_application_contract()

@app.get("/api/library/v1/independent-application/readiness")
def library_api_v1_independent_application_readiness() -> dict[str, Any]:
    return independent_application_readiness()

@app.get("/api/library/v1/independent-application/certification")
def library_api_v1_independent_application_certification() -> dict[str, Any]:
    return build_independent_application_certification()

@app.post("/api/library/v1/admin/independent-application/certify")
async def library_api_v1_independent_application_certify(
    request: Request,
    authorization: str|None=Header(default=None),
    x_sc_timestamp: str|None=Header(default=None),
    x_sc_signature: str|None=Header(default=None),
) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return build_independent_application_certification(payload)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/api/library/v1/runtime-certification")
def library_api_v1_runtime_certification() -> dict[str, Any]: return wordpress_failure_independence_readiness()
@app.get("/api/library/v1/runtime-certification/readiness")
def library_api_v1_runtime_certification_readiness() -> dict[str, Any]: return wordpress_failure_independence_readiness()
@app.post("/api/library/v1/admin/runtime-certification/evaluate")
async def library_api_v1_runtime_certification_evaluate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return evaluate_wordpress_failure_independence(json.loads(body.decode("utf-8")) if body else {})
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/api/library/v1/release-engineering")
def library_api_v1_release_engineering() -> dict[str, Any]: return library_release_manifest()
@app.get("/api/library/v1/release-engineering/readiness")
def library_api_v1_release_engineering_readiness() -> dict[str, Any]: return library_release_engineering_readiness()
@app.post("/api/library/v1/admin/release-engineering/validate")
async def library_api_v1_release_engineering_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return validate_library_deployment_plan(json.loads(body.decode("utf-8")) if body else {})
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/api/library/v1/state-migration")
def library_api_v1_state_migration() -> dict[str, Any]: return wordpress_state_migration_contract()

@app.get("/api/library/v1/state-migration/readiness")
def library_api_v1_state_migration_readiness() -> dict[str, Any]: return wordpress_state_migration_readiness()

@app.post("/api/library/v1/admin/state-migration/validate")
async def library_api_v1_state_migration_validate(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return validate_wordpress_state_migration_manifest(payload)
    except json.JSONDecodeError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.post("/api/library/v1/admin/state-migration/import")
async def library_api_v1_state_migration_import(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return import_wordpress_state_migration_manifest(payload,{"transport":"signed-admin","source":"wordpress-migration-export"})
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.get("/api/library/v1/state-migration/certifications/{certification_id:path}")
def library_api_v1_state_migration_certification(certification_id: str) -> dict[str, Any]:
    try: return get_wordpress_state_retirement_certification(certification_id)
    except KeyError as exc: raise HTTPException(status_code=404, detail=library_api_error_envelope("retirement-certification-not-found","Retirement certification not found",status=404)) from exc

@app.post("/api/library/v1/admin/state-migration/{run_id:path}/certify")
async def library_api_v1_state_migration_certify(run_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return certify_wordpress_state_migration(run_id,payload)
    except KeyError as exc: raise HTTPException(status_code=404, detail=library_api_error_envelope("migration-run-not-found","Migration run not found",status=404)) from exc
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.get("/api/library/v1/public-routing")
def library_api_v1_public_routing() -> dict[str, Any]: return public_routing_contract()

@app.get("/api/library/v1/public-routing/readiness")
def library_api_v1_public_routing_readiness() -> dict[str, Any]: return public_routing_readiness()

@app.get("/api/library/v1/seo/records/{record_id:path}")
def library_api_v1_record_seo(record_id: str) -> dict[str, Any]:
    record = get_record(record_id, include_body=False)
    if record is None: raise HTTPException(status_code=404, detail=library_api_error_envelope("record-not-found","Library record not found",status=404))
    return record_seo_descriptor(record_id, record)

@app.get("/api/library/v1/embed/records/{record_id:path}")
def library_api_v1_record_embed(record_id: str) -> dict[str, Any]:
    record = get_record(record_id, include_body=False)
    if record is None: raise HTTPException(status_code=404, detail=library_api_error_envelope("record-not-found","Library record not found",status=404))
    return record_embed_descriptor(record_id, record)


def _library_session_from_request(request: Request, *, rotate_csrf: bool = False):
    return library_resolve_session(request.cookies.get(settings.session_cookie_name or LIBRARY_SESSION_COOKIE), rotate_csrf=rotate_csrf)

def _library_workspace_owner(request: Request, *, csrf_token: str | None = None, mutation: bool = False) -> tuple[dict[str, Any], str]:
    session = _library_session_from_request(request, rotate_csrf=False)
    if session is None:
        raise HTTPException(status_code=401, detail=library_api_error_envelope("library-session-required", "Sign in to use saved workspaces", status=401))
    identity = session.get("identity") if isinstance(session.get("identity"), dict) else {}
    owner_identity_id = str(identity.get("identity_id") or "").strip()
    if not owner_identity_id:
        raise HTTPException(status_code=403, detail=library_api_error_envelope("workspace-owner-unavailable", "Library session has no workspace owner identity", status=403))
    if mutation and not library_validate_csrf(str(session.get("session_id") or ""), csrf_token):
        raise HTTPException(status_code=403, detail=library_api_error_envelope("csrf-required", "Valid session CSRF token required", status=403))
    return session, owner_identity_id

async def _library_workspace_json(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=library_api_error_envelope("invalid-json", "Workspace payload must be JSON", status=400)) from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail=library_api_error_envelope("payload-must-be-object", "Workspace payload must be an object", status=422))
    return payload

def _library_workspace_error(exc: Exception):
    if isinstance(exc, PermissionError):
        raise HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, KeyError):
        raise HTTPException(status_code=404, detail=str(exc).strip("'"))
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=422, detail=str(exc))
    raise exc

@app.get("/api/library/v1/workspaces")
def library_api_v1_current_workspace(request: Request) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request)
    try:
        return saved_workspace_for_owner(owner)
    except Exception as exc:
        _library_workspace_error(exc)

@app.get("/api/library/v1/workspaces/projects/{project_id:path}")
def library_api_v1_current_workspace_project(project_id: str, request: Request) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request)
    try:
        return saved_workspace_project_context(owner, project_id)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/workspaces/projects")
async def library_api_v1_current_workspace_project_save(request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return save_workspace_project(owner, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/workspaces/projects/{project_id:path}/working-set")
async def library_api_v1_current_workspace_working_set_save(project_id: str, request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return save_workspace_working_set(owner, project_id, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/workspaces/saved-searches")
async def library_api_v1_current_workspace_saved_search(request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return save_workspace_search(owner, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/workspaces/collections")
async def library_api_v1_current_workspace_collection(request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return save_workspace_collection(owner, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/workspaces/collections/{collection_id:path}/items")
async def library_api_v1_current_workspace_collection_item(collection_id: str, request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return save_workspace_collection_item(owner, collection_id, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.get("/api/library/v1/living-research")
def library_api_v1_living_research_contract() -> dict[str, Any]:
    return living_research_contract()

@app.get("/api/library/v1/living-research/readiness")
def library_api_v1_living_research_readiness() -> dict[str, Any]:
    return living_research_readiness()

@app.get("/api/library/v1/living-research/projects/{project_id:path}/brief")
def library_api_v1_living_project_brief(project_id: str, request: Request, include_graph: bool=False) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request)
    try:
        return living_project_brief(owner, project_id, include_graph=include_graph)
    except Exception as exc:
        _library_workspace_error(exc)

@app.get("/api/library/v1/living-research/collections/{collection_id:path}")
def library_api_v1_living_collection_state(collection_id: str, request: Request) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request)
    try:
        return living_collection_state(owner, collection_id)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/living-research/collections")
async def library_api_v1_living_collection_create(request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return create_living_collection(owner, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/living-research/collections/{collection_id:path}/refresh")
async def library_api_v1_living_collection_refresh(collection_id: str, request: Request) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request)
    payload = await _library_workspace_json(request)
    try:
        return refresh_living_collection(owner, collection_id, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.post("/api/library/v1/living-research/collections/{collection_id:path}/apply")
async def library_api_v1_living_collection_apply(collection_id: str, request: Request, x_sc_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _, owner = _library_workspace_owner(request, csrf_token=x_sc_csrf_token, mutation=True)
    payload = await _library_workspace_json(request)
    try:
        return apply_living_collection_refresh(owner, collection_id, payload)
    except Exception as exc:
        _library_workspace_error(exc)

@app.get("/api/library/v1/structured-evidence")
def library_api_v1_structured_evidence_contract() -> dict[str, Any]:
    return structured_evidence_contract()

@app.get("/api/library/v1/structured-evidence/readiness")
def library_api_v1_structured_evidence_readiness() -> dict[str, Any]:
    return structured_evidence_readiness()

@app.get("/api/library/v1/structured-evidence/schemas")
def library_api_v1_structured_evidence_schemas() -> dict[str, Any]:
    return structured_evidence_schema_registry()

@app.post("/api/library/v1/structured-evidence/datasets")
async def library_api_v1_structured_dataset(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_structured_dataset(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/structured-evidence/tables")
async def library_api_v1_structured_table(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_structured_table(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/structured-evidence/objects")
async def library_api_v1_structured_evidence_object(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_structured_evidence_object(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/structured-evidence/validate")
async def library_api_v1_structured_evidence_validate(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return validate_structured_evidence_object(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/scientific-literature")
def library_api_v1_scientific_literature_contract() -> dict[str, Any]:
    return scientific_literature_contract()

@app.get("/api/library/v1/scientific-literature/readiness")
def library_api_v1_scientific_literature_readiness() -> dict[str, Any]:
    return scientific_literature_readiness()

@app.get("/api/library/v1/scientific-literature/schemas")
def library_api_v1_scientific_literature_schemas() -> dict[str, Any]:
    return scientific_literature_schema_registry()

@app.post("/api/library/v1/scientific-literature/publications/normalize")
async def library_api_v1_scientific_publication_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return normalize_scientific_publication(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/scientific-literature/publications/analyze")
async def library_api_v1_scientific_publication_analyze(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return analyze_scientific_publication(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/scientific-literature/sets/analyze")
async def library_api_v1_scientific_literature_set_analyze(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return analyze_scientific_literature_set(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/scientific-literature/reviews/analyze")
async def library_api_v1_scientific_literature_review_analyze(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return analyze_scientific_literature_review(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/scientific-literature/validate")
async def library_api_v1_scientific_literature_validate(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    return validate_scientific_publication(payload)

@app.get("/api/library/v1/research-package-publishing")
def library_api_v1_research_package_publishing_contract() -> dict[str, Any]:
    return research_package_publishing_contract()

@app.get("/api/library/v1/research-package-publishing/readiness")
def library_api_v1_research_package_publishing_readiness() -> dict[str, Any]:
    return research_package_publishing_readiness()

@app.get("/api/library/v1/research-package-publishing/formats")
def library_api_v1_research_package_publishing_formats() -> dict[str, Any]:
    return research_package_export_formats()

@app.post("/api/library/v1/research-package-publishing/preview")
async def library_api_v1_research_package_publishing_preview(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return preview_research_package_export(payload)
    except (ValueError, KeyError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-publishing/export")
async def library_api_v1_research_package_publishing_export(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_research_package_export(payload, include_archive=True)
    except (ValueError, KeyError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-publishing/validate")
async def library_api_v1_research_package_publishing_validate(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    return validate_research_package_export(payload)

@app.post("/api/library/v1/admin/research-package-publishing/persist")
async def library_api_v1_research_package_publishing_persist(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    payload = await _reproducibility_signed_json(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return persist_research_package_export(payload)
    except (ValueError, KeyError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/institutional-repositories")
def library_api_v1_institutional_repository_federation_contract() -> dict[str, Any]:
    return institutional_repository_federation_contract()

@app.get("/api/library/v1/institutional-repositories/readiness")
def library_api_v1_institutional_repository_federation_readiness() -> dict[str, Any]:
    return institutional_repository_federation_readiness()

@app.get("/api/library/v1/institutional-repositories/schemas")
def library_api_v1_institutional_repository_federation_schemas() -> dict[str, Any]:
    return institutional_repository_schema_registry()

@app.get("/api/library/v1/institutional-repositories/repositories")
def library_api_v1_institutional_repository_profiles() -> dict[str, Any]:
    profiles = institutional_repository_profiles()
    return {"schema":"sc-library-institutional-repository-profiles/1.0","library_version":"6.11.0","backend_version":"3.11.0","count":len(profiles),"repositories":profiles}

@app.get("/api/library/v1/institutional-repositories/repositories/{source_key}")
def library_api_v1_institutional_repository_profile(source_key: str) -> dict[str, Any]:
    try:
        return institutional_repository_profile(source_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="institutional-repository-not-found") from exc

@app.post("/api/library/v1/institutional-repositories/plan")
async def library_api_v1_institutional_repository_plan(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return plan_institutional_repository_federation(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/institutional-repositories/search")
async def library_api_v1_institutional_repository_search(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return search_institutional_repository_federation(payload, network=institutional_research_network)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@app.post("/api/library/v1/institutional-repositories/handoff")
async def library_api_v1_institutional_repository_handoff(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return institutional_repository_import_handoff(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/historical-archives")
def library_api_v1_historical_archive_primary_source_contract() -> dict[str, Any]:
    return historical_archive_primary_source_contract()

@app.get("/api/library/v1/historical-archives/readiness")
def library_api_v1_historical_archive_primary_source_readiness() -> dict[str, Any]:
    return historical_archive_primary_source_readiness()

@app.get("/api/library/v1/historical-archives/schemas")
def library_api_v1_historical_archive_primary_source_schemas() -> dict[str, Any]:
    return historical_archive_primary_source_schema_registry()

@app.get("/api/library/v1/historical-archives/source-types")
def library_api_v1_historical_source_types() -> dict[str, Any]:
    return historical_source_type_registry()

@app.post("/api/library/v1/historical-archives/dates/normalize")
async def library_api_v1_historical_date_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    return normalize_historical_date_assertion(payload.get("date") if "date" in payload else payload)

@app.post("/api/library/v1/historical-archives/primary-sources/normalize")
async def library_api_v1_primary_source_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return normalize_primary_source(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/primary-sources/provenance")
async def library_api_v1_primary_source_provenance(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return primary_source_provenance_chain(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/primary-sources/analyze")
async def library_api_v1_primary_source_analyze(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return analyze_primary_source(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/primary-sources/compare")
async def library_api_v1_primary_source_compare(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return compare_primary_sources(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/search/plan")
async def library_api_v1_historical_archive_search_plan(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return plan_historical_archive_search(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/timeline")
async def library_api_v1_historical_primary_source_timeline(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_historical_primary_source_timeline(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/packets")
async def library_api_v1_historical_primary_source_packet(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_primary_source_packet(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/handoff")
async def library_api_v1_historical_primary_source_handoff(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_primary_source_ingestion_handoff(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/historical-archives/workspace")
def library_api_v1_historical_archives_workspace_contract() -> dict[str, Any]:
    return historical_archives_workspace_contract()

@app.get("/api/library/v1/historical-archives/workspace/readiness")
def library_api_v1_historical_archives_workspace_readiness() -> dict[str, Any]:
    return historical_archives_workspace_readiness()

@app.get("/api/library/v1/historical-archives/workspace/bootstrap")
def library_api_v1_historical_archives_workspace_bootstrap() -> dict[str, Any]:
    return historical_archives_workspace_bootstrap()

@app.post("/api/library/v1/historical-archives/workspace/search")
async def library_api_v1_historical_archives_workspace_search(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_archives_workspace_search(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/workspace/source")
async def library_api_v1_historical_archives_source_workspace(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_archives_source_workspace(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/workspace/compare")
async def library_api_v1_historical_archives_compare_workspace(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_archives_compare_workspace(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/workspace/timeline")
async def library_api_v1_historical_archives_timeline_workspace(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_archives_timeline_workspace(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/workspace/packet")
async def library_api_v1_historical_archives_packet_workspace(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_archives_packet_workspace(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/workspace/handoff")
async def library_api_v1_historical_archives_handoff_workspace(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_archives_handoff_workspace(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/historical-archives/source-criticism")
def library_api_v1_primary_source_criticism_contract() -> dict[str, Any]:
    return primary_source_criticism_contract()

@app.get("/api/library/v1/historical-archives/source-criticism/readiness")
def library_api_v1_primary_source_criticism_readiness() -> dict[str, Any]:
    return primary_source_criticism_readiness()

@app.get("/api/library/v1/historical-archives/source-criticism/bootstrap")
def library_api_v1_primary_source_criticism_bootstrap() -> dict[str, Any]:
    return primary_source_criticism_bootstrap()

@app.post("/api/library/v1/historical-archives/source-criticism/analyze")
async def library_api_v1_primary_source_criticism_analyze(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return primary_source_criticism_analyze(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/source-criticism/matrix")
async def library_api_v1_primary_source_criticism_matrix(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return primary_source_criticism_matrix(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/source-criticism/corroboration")
async def library_api_v1_primary_source_corroboration_ledger(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return primary_source_corroboration_ledger(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/historical-archives/timeline-workspace")
def library_api_v1_historical_event_timeline_contract() -> dict[str, Any]:
    return historical_event_timeline_contract()

@app.get("/api/library/v1/historical-archives/timeline-workspace/readiness")
def library_api_v1_historical_event_timeline_readiness() -> dict[str, Any]:
    return historical_event_timeline_readiness()

@app.get("/api/library/v1/historical-archives/timeline-workspace/bootstrap")
def library_api_v1_historical_event_timeline_bootstrap() -> dict[str, Any]:
    return historical_event_timeline_bootstrap()

@app.post("/api/library/v1/historical-archives/timeline-workspace/events/normalize")
async def library_api_v1_historical_event_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return normalize_historical_event(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/timeline-workspace/build")
async def library_api_v1_historical_event_timeline_build(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_historical_event_timeline(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/timeline-workspace/source-coverage")
async def library_api_v1_historical_event_source_coverage(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return historical_event_source_coverage(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/historical-archives/timeline-workspace/compare")
async def library_api_v1_historical_chronology_compare(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return compare_historical_chronologies(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/annotations")
def library_api_v1_research_annotation_contract() -> dict[str, Any]:
    return research_annotation_contract()

@app.get("/api/library/v1/annotations/readiness")
def library_api_v1_research_annotation_readiness() -> dict[str, Any]:
    return research_annotation_readiness()

@app.get("/api/library/v1/annotations/bootstrap")
def library_api_v1_research_annotation_bootstrap() -> dict[str, Any]:
    return research_annotation_bootstrap()

@app.post("/api/library/v1/annotations/normalize")
async def library_api_v1_research_annotation_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return normalize_research_annotation(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/annotations/relations/normalize")
async def library_api_v1_annotation_relation_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return normalize_annotation_relation(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/annotations/notebook")
async def library_api_v1_scholarly_notebook_build(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_scholarly_notebook(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/annotations/export")
async def library_api_v1_scholarly_notes_export(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return export_scholarly_notes(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/citations/workspace")
def library_api_v1_citation_workspace_contract() -> dict[str, Any]:
    return citation_workspace_contract()

@app.get("/api/library/v1/citations/workspace/readiness")
def library_api_v1_citation_workspace_readiness() -> dict[str, Any]:
    return citation_workspace_readiness()

@app.get("/api/library/v1/citations/workspace/bootstrap")
def library_api_v1_citation_workspace_bootstrap() -> dict[str, Any]:
    return citation_workspace_bootstrap()

@app.post("/api/library/v1/citations/workspace/normalize")
async def library_api_v1_bibliographic_item_normalize(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return normalize_bibliographic_item(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/citations/workspace/bibliography")
async def library_api_v1_bibliography_build(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return build_research_bibliography(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/citations/workspace/duplicates")
async def library_api_v1_bibliographic_duplicate_analysis(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return analyze_bibliographic_duplicates(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/citations/workspace/export")
async def library_api_v1_bibliography_export(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return export_research_bibliography(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.post("/api/library/v1/citations/workspace/handoff-preview")
async def library_api_v1_citation_authority_handoff_preview(request: Request) -> dict[str, Any]:
    payload = await _library_workspace_json(request)
    try:
        return citation_authority_handoff_preview(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@app.get("/api/library/v1/corpus-workspace")
def library_api_v1_corpus_workspace_contract() -> dict[str, Any]:
    return corpus_workspace_contract()

@app.get("/api/library/v1/corpus-workspace/readiness")
def library_api_v1_corpus_workspace_readiness() -> dict[str, Any]:
    return corpus_workspace_readiness()

@app.get("/api/library/v1/corpus-workspace/bootstrap")
def library_api_v1_corpus_workspace_bootstrap() -> dict[str, Any]:
    return corpus_workspace_bootstrap()

@app.post("/api/library/v1/corpus-workspace/preview")
async def library_api_v1_corpus_workspace_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return preview_computational_corpus(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/corpus-workspace/frequency")
async def library_api_v1_corpus_workspace_frequency(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return computational_corpus_frequency(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/corpus-workspace/kwic")
async def library_api_v1_corpus_workspace_kwic(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return computational_corpus_kwic(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/corpus-workspace/ngrams")
async def library_api_v1_corpus_workspace_ngrams(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return computational_corpus_ngrams(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/corpus-workspace/cooccurrence")
async def library_api_v1_corpus_workspace_cooccurrence(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return computational_corpus_cooccurrence(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/corpus-workspace/export")
async def library_api_v1_corpus_workspace_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_computational_linguistics_analysis(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/corpus-workspace/persistence-handoff-preview")
async def library_api_v1_corpus_workspace_persistence_handoff_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return computational_corpus_persistence_handoff_preview(payload)
    except (ValueError,KeyError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/entity-place-workspace")
def library_api_v1_entity_place_workspace_contract() -> dict[str, Any]:
    return entity_place_workspace_contract()

@app.get("/api/library/v1/entity-place-workspace/readiness")
def library_api_v1_entity_place_workspace_readiness() -> dict[str, Any]:
    return entity_place_workspace_readiness()

@app.get("/api/library/v1/entity-place-workspace/bootstrap")
def library_api_v1_entity_place_workspace_bootstrap() -> dict[str, Any]:
    return entity_place_workspace_bootstrap()

@app.post("/api/library/v1/entity-place-workspace/authority-preview")
async def library_api_v1_entity_place_authority_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return entity_authority_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/entity-place-workspace/resolve-preview")
async def library_api_v1_entity_place_resolution_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return entity_resolution_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/entity-place-workspace/toponym-timeline")
async def library_api_v1_entity_place_toponym_timeline(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return historical_toponym_timeline(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/entity-place-workspace/candidate-matrix")
async def library_api_v1_entity_place_candidate_matrix(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return entity_candidate_matrix(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/entity-place-workspace/decision-preview")
async def library_api_v1_entity_place_decision_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return entity_decision_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/entity-place-workspace/cases/{case_id:path}")
def library_api_v1_entity_place_persisted_case(case_id: str) -> dict[str, Any]:
    try: return entity_persisted_case(case_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="resolution-case-not-found") from exc
    except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/entity-place-workspace/export")
async def library_api_v1_entity_place_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_entity_place_workspace(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/entity-place-workspace/persistence-handoff-preview")
async def library_api_v1_entity_place_handoff_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return entity_place_persistence_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-synthesis")
def library_api_v1_research_synthesis_contract() -> dict[str, Any]:
    return research_synthesis_contract()

@app.get("/api/library/v1/research-synthesis/readiness")
def library_api_v1_research_synthesis_readiness() -> dict[str, Any]:
    return research_synthesis_readiness()

@app.get("/api/library/v1/research-synthesis/bootstrap")
def library_api_v1_research_synthesis_bootstrap() -> dict[str, Any]:
    return research_synthesis_bootstrap()

@app.post("/api/library/v1/research-synthesis/synthesize")
async def library_api_v1_research_synthesis_build(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_synthesis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/evidence-matrix")
async def library_api_v1_research_synthesis_matrix(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_synthesis_evidence_matrix(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/contradictions")
async def library_api_v1_research_synthesis_contradictions(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_synthesis_contradiction_ledger(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/convergence")
async def library_api_v1_research_synthesis_convergence(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_synthesis_convergence_summary(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/source-attribution")
async def library_api_v1_research_synthesis_attribution(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_synthesis_source_attribution(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/gaps")
async def library_api_v1_research_synthesis_gaps(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_synthesis_gap_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/export")
async def library_api_v1_research_synthesis_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_synthesis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-synthesis/publishing-handoff-preview")
async def library_api_v1_research_synthesis_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_synthesis_publishing_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-investigation")
def library_api_v1_research_investigation_contract() -> dict[str, Any]:
    return research_investigation_contract()

@app.get("/api/library/v1/research-investigation/readiness")
def library_api_v1_research_investigation_readiness() -> dict[str, Any]:
    return research_investigation_readiness()

@app.get("/api/library/v1/research-investigation/bootstrap")
def library_api_v1_research_investigation_bootstrap() -> dict[str, Any]:
    return research_investigation_bootstrap()

@app.post("/api/library/v1/research-investigation/build")
async def library_api_v1_research_investigation_build(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_investigation(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-investigation/matrix")
async def library_api_v1_research_investigation_matrix(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_investigation_matrix(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-investigation/coverage")
async def library_api_v1_research_investigation_coverage(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_investigation_coverage(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-investigation/execution-plan")
async def library_api_v1_research_investigation_execution(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_investigation_execution_plan(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-investigation/risk-register")
async def library_api_v1_research_investigation_risks(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_investigation_risk_register(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-investigation/export")
async def library_api_v1_research_investigation_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_investigation(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-investigation/handoff-preview")
async def library_api_v1_research_investigation_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_investigation_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/evidence-matrix")
def library_api_v1_evidence_matrix_contract() -> dict[str, Any]:
    return evidence_matrix_contract()

@app.get("/api/library/v1/evidence-matrix/readiness")
def library_api_v1_evidence_matrix_readiness() -> dict[str, Any]:
    return evidence_matrix_readiness()

@app.get("/api/library/v1/evidence-matrix/bootstrap")
def library_api_v1_evidence_matrix_bootstrap() -> dict[str, Any]:
    return evidence_matrix_bootstrap()

@app.post("/api/library/v1/evidence-matrix/matrix")
async def library_api_v1_evidence_matrix_build(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return claim_evidence_matrix(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/support-profiles")
async def library_api_v1_evidence_support_profiles(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_support_profiles(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/contradictions")
async def library_api_v1_evidence_contradictions(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_contradiction_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/provenance-coverage")
async def library_api_v1_evidence_provenance(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_provenance_coverage(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/source-dependencies")
async def library_api_v1_evidence_dependencies(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_source_dependencies(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/gaps")
async def library_api_v1_evidence_gaps(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_gap_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/export")
async def library_api_v1_evidence_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_evidence_matrix_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/synthesis-handoff-preview")
async def library_api_v1_evidence_synthesis_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_synthesis_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/evidence-matrix/investigation-handoff-preview")
async def library_api_v1_evidence_investigation_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evidence_investigation_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/statistical-evidence")
def library_api_v1_statistical_evidence_contract() -> dict[str, Any]:
    return statistical_evidence_contract()

@app.get("/api/library/v1/statistical-evidence/readiness")
def library_api_v1_statistical_evidence_readiness() -> dict[str, Any]:
    return statistical_evidence_readiness()

@app.get("/api/library/v1/statistical-evidence/bootstrap")
def library_api_v1_statistical_evidence_bootstrap() -> dict[str, Any]:
    return statistical_evidence_bootstrap()

@app.post("/api/library/v1/statistical-evidence/discover")
async def library_api_v1_statistical_evidence_discover(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return discover_datasets(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/dataset-profile")
async def library_api_v1_statistical_evidence_dataset_profile(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return statistical_dataset_profile(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/statistical-table")
async def library_api_v1_statistical_evidence_table(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_statistical_evidence_table(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/uncertainty-audit")
async def library_api_v1_statistical_evidence_uncertainty(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return statistical_uncertainty_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/gaps")
async def library_api_v1_statistical_evidence_gaps(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return statistical_evidence_gap_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/evidence-handoff-preview")
async def library_api_v1_statistical_evidence_matrix_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return statistical_evidence_matrix_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/investigation-handoff-preview")
async def library_api_v1_statistical_investigation_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return statistical_investigation_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/statistical-evidence/export")
async def library_api_v1_statistical_evidence_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_statistical_evidence_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/geospatial-research")
def library_api_v1_geospatial_research_contract() -> dict[str, Any]:
    return geospatial_research_contract()

@app.get("/api/library/v1/geospatial-research/readiness")
def library_api_v1_geospatial_research_readiness() -> dict[str, Any]:
    return geospatial_research_readiness()

@app.get("/api/library/v1/geospatial-research/bootstrap")
def library_api_v1_geospatial_research_bootstrap() -> dict[str, Any]:
    return geospatial_research_bootstrap()

@app.post("/api/library/v1/geospatial-research/inventory")
async def library_api_v1_geospatial_inventory(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_geospatial_inventory(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/geospatial-research/relation-preview")
async def library_api_v1_geospatial_relations(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return geospatial_relation_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/geospatial-research/coverage-audit")
async def library_api_v1_geospatial_coverage(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return geospatial_coverage_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/geospatial-research/temporal-validity")
async def library_api_v1_geospatial_temporal(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return geospatial_temporal_validity(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/geospatial-research/evidence-handoff-preview")
async def library_api_v1_geospatial_evidence_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return geospatial_evidence_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/geospatial-research/investigation-handoff-preview")
async def library_api_v1_geospatial_investigation_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return geospatial_investigation_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/geospatial-research/export")
async def library_api_v1_geospatial_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_geospatial_research(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-package-composer")
def library_api_v1_research_package_composer_contract() -> dict[str, Any]:
    return research_package_composer_contract()

@app.get("/api/library/v1/research-package-composer/readiness")
def library_api_v1_research_package_composer_readiness() -> dict[str, Any]:
    return research_package_composer_readiness()

@app.get("/api/library/v1/research-package-composer/bootstrap")
def library_api_v1_research_package_composer_bootstrap() -> dict[str, Any]:
    return research_package_composer_bootstrap()

@app.post("/api/library/v1/research-package-composer/compose")
async def library_api_v1_research_package_compose(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return compose_research_package(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-composer/completeness-audit")
async def library_api_v1_research_package_completeness(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_completeness_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-composer/provenance-audit")
async def library_api_v1_research_package_provenance(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_provenance_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-composer/dependency-map")
async def library_api_v1_research_package_dependencies(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_dependency_map(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-composer/publishing-handoff-preview")
async def library_api_v1_research_package_composer_publishing(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_composer_publishing_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-composer/reproducibility-handoff-preview")
async def library_api_v1_research_package_composer_reproducibility(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_composer_reproducibility_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-composer/export")
async def library_api_v1_research_package_composer_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_package_composition(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/platform")
def library_api_v1_independent_knowledge_library_platform() -> dict[str, Any]:
    return independent_knowledge_library_platform_contract()

@app.get("/api/library/v1/platform/readiness")
def library_api_v1_independent_knowledge_library_platform_readiness() -> dict[str, Any]:
    return independent_knowledge_library_platform_readiness()

@app.get("/api/library/v1/platform/release")
def library_api_v1_independent_knowledge_library_platform_release() -> dict[str, Any]:
    return independent_knowledge_library_platform_release()

@app.post("/api/library/v1/platform/evaluate")
async def library_api_v1_independent_knowledge_library_platform_evaluate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evaluate_independent_knowledge_library_platform(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/platform/export")
async def library_api_v1_independent_knowledge_library_platform_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_independent_knowledge_library_platform(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/library7-certification")
def library_api_v1_library7_certification_contract() -> dict[str, Any]:
    return library7_production_certification_contract()

@app.get("/api/library/v1/library7-certification/readiness")
def library_api_v1_library7_certification_readiness() -> dict[str, Any]:
    return library7_production_certification_readiness()

@app.get("/api/library/v1/library7-certification/inventory")
def library_api_v1_library7_certification_inventory() -> dict[str, Any]:
    return library7_production_certification_inventory()

@app.post("/api/library/v1/library7-certification/evaluate")
async def library_api_v1_library7_certification_evaluate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return evaluate_library7_production_certification(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/library7-certification/export")
async def library_api_v1_library7_certification_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_library7_production_certification(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-audit")
def library_api_v1_research_audit_contract() -> dict[str, Any]:
    return research_reproducibility_audit_contract()

@app.get("/api/library/v1/research-audit/readiness")
def library_api_v1_research_audit_readiness() -> dict[str, Any]:
    return research_reproducibility_audit_readiness()

@app.get("/api/library/v1/research-audit/bootstrap")
def library_api_v1_research_audit_bootstrap() -> dict[str, Any]:
    return research_reproducibility_audit_bootstrap()

@app.post("/api/library/v1/research-audit/manifest")
async def library_api_v1_research_audit_manifest(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_reproducibility_audit_manifest(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-audit/integrity-audit")
async def library_api_v1_research_audit_integrity(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_research_integrity(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-audit/reproducibility-audit")
async def library_api_v1_research_audit_reproducibility(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_research_reproducibility(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-audit/lineage-audit")
async def library_api_v1_research_audit_lineage(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_research_reproducibility_lineage(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-audit/drift-audit")
async def library_api_v1_research_audit_drift(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_research_reproducibility_drift(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-audit/export")
async def library_api_v1_research_audit_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_reproducibility_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-federation")
def library_api_v1_research_federation_contract() -> dict[str, Any]:
    return cross_institution_research_federation_contract()

@app.get("/api/library/v1/research-federation/readiness")
def library_api_v1_research_federation_readiness() -> dict[str, Any]:
    return cross_institution_research_federation_readiness()

@app.get("/api/library/v1/research-federation/bootstrap")
def library_api_v1_research_federation_bootstrap() -> dict[str, Any]:
    return cross_institution_research_federation_bootstrap()

@app.post("/api/library/v1/research-federation/institution-manifest")
async def library_api_v1_research_federation_institution_manifest(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_federated_institution_manifest(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-federation/query-plan")
async def library_api_v1_research_federation_query_plan(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_cross_institution_research_query_plan(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-federation/result-bundle")
async def library_api_v1_research_federation_result_bundle(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_cross_institution_research_result_bundle(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-federation/identity-candidates")
async def library_api_v1_research_federation_identity_candidates(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return detect_cross_institution_identity_candidates(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-federation/provenance-audit")
async def library_api_v1_research_federation_provenance_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_cross_institution_research_provenance(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-federation/failure-containment")
async def library_api_v1_research_federation_failure_containment(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_cross_institution_failure_containment(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-federation/export")
async def library_api_v1_research_federation_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_cross_institution_research_federation(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-intelligence")
def library_api_v1_research_intelligence_contract() -> dict[str, Any]:
    return library_librarian_research_intelligence_contract()

@app.get("/api/library/v1/research-intelligence/readiness")
def library_api_v1_research_intelligence_readiness() -> dict[str, Any]:
    return library_librarian_research_intelligence_readiness()

@app.get("/api/library/v1/research-intelligence/bootstrap")
def library_api_v1_research_intelligence_bootstrap() -> dict[str, Any]:
    return library_librarian_research_intelligence_bootstrap()

@app.post("/api/library/v1/research-intelligence/context-packet")
async def library_api_v1_research_intelligence_context_packet(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_library_librarian_context_packet(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-intelligence/validate-context")
async def library_api_v1_research_intelligence_validate_context(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_library_librarian_context(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-intelligence/librarian-request")
async def library_api_v1_research_intelligence_librarian_request(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_library_librarian_request(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-intelligence/advisory-preview")
async def library_api_v1_research_intelligence_advisory_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return preview_library_librarian_advisory(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-intelligence/grounding-audit")
async def library_api_v1_research_intelligence_grounding_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_library_librarian_grounding(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-intelligence/action-plan")
async def library_api_v1_research_intelligence_action_plan(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_library_librarian_action_plan(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-intelligence/export")
async def library_api_v1_research_intelligence_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_library_librarian_research_intelligence(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-rooms")
def library_api_v1_research_rooms_contract() -> dict[str, Any]:
    return collaborative_research_rooms_contract()

@app.get("/api/library/v1/research-rooms/readiness")
def library_api_v1_research_rooms_readiness() -> dict[str, Any]:
    return collaborative_research_rooms_readiness()

@app.get("/api/library/v1/research-rooms/bootstrap")
def library_api_v1_research_rooms_bootstrap() -> dict[str, Any]:
    return collaborative_research_rooms_bootstrap()

@app.post("/api/library/v1/research-rooms/create-room")
async def library_api_v1_research_rooms_create(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return create_collaborative_research_room(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/membership")
async def library_api_v1_research_rooms_membership(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_membership(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/object-manifest")
async def library_api_v1_research_rooms_objects(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_object_manifest(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/activity-stream")
async def library_api_v1_research_rooms_activity(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_activity_stream(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/review-request")
async def library_api_v1_research_rooms_review_request(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_review_request(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/review-decision")
async def library_api_v1_research_rooms_review_decision(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_review_decision(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/access-audit")
async def library_api_v1_research_rooms_access_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_access_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/exchange-handoff")
async def library_api_v1_research_rooms_exchange_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return collaborative_research_room_exchange_handoff(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-rooms/export")
async def library_api_v1_research_rooms_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_collaborative_research_room(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-object-exchange")
def library_api_v1_research_object_exchange_contract() -> dict[str, Any]:
    return portable_research_object_exchange_contract()

@app.get("/api/library/v1/research-object-exchange/readiness")
def library_api_v1_research_object_exchange_readiness() -> dict[str, Any]:
    return portable_research_object_exchange_readiness()

@app.get("/api/library/v1/research-object-exchange/bootstrap")
def library_api_v1_research_object_exchange_bootstrap() -> dict[str, Any]:
    return portable_research_object_exchange_bootstrap()

@app.post("/api/library/v1/research-object-exchange/wrap-object")
async def library_api_v1_research_object_exchange_wrap(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return wrap_portable_research_object(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-object-exchange/build-exchange")
async def library_api_v1_research_object_exchange_build(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_portable_research_object_exchange(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-object-exchange/validate")
async def library_api_v1_research_object_exchange_validate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_portable_research_object_exchange(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-object-exchange/verify-integrity")
async def library_api_v1_research_object_exchange_integrity(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return verify_portable_research_object_exchange_integrity(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-object-exchange/compatibility")
async def library_api_v1_research_object_exchange_compatibility(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return portable_research_object_exchange_compatibility(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-object-exchange/import-preview")
async def library_api_v1_research_object_exchange_import_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return portable_research_object_import_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-object-exchange/export")
async def library_api_v1_research_object_exchange_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_portable_research_object_exchange(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-package-readiness")
def library_api_v1_research_package_readiness_contract() -> dict[str, Any]:
    return research_package_validation_readiness_contract()

@app.get("/api/library/v1/research-package-readiness/readiness")
def library_api_v1_research_package_readiness_readiness() -> dict[str, Any]:
    return research_package_validation_readiness_readiness()

@app.get("/api/library/v1/research-package-readiness/bootstrap")
def library_api_v1_research_package_readiness_bootstrap() -> dict[str, Any]:
    return research_package_validation_readiness_bootstrap()

@app.post("/api/library/v1/research-package-readiness/validate-package")
async def library_api_v1_research_package_readiness_validate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_research_package_for_publication(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-readiness/completeness")
async def library_api_v1_research_package_readiness_completeness(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_publication_completeness(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-readiness/provenance")
async def library_api_v1_research_package_readiness_provenance(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_publication_provenance(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-readiness/review-audit")
async def library_api_v1_research_package_readiness_review(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_review_readiness_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-readiness/publication-readiness")
async def library_api_v1_research_package_readiness_gate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_publication_readiness(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-readiness/publishing-handoff")
async def library_api_v1_research_package_readiness_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_package_publication_handoff(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-package-readiness/export")
async def library_api_v1_research_package_readiness_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_package_validation_readiness(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-review-versioning")
def library_api_v1_research_review_versioning_contract() -> dict[str, Any]:
    return research_review_versioning_contract()

@app.get("/api/library/v1/research-review-versioning/readiness")
def library_api_v1_research_review_versioning_readiness() -> dict[str, Any]:
    return research_review_versioning_readiness()

@app.get("/api/library/v1/research-review-versioning/bootstrap")
def library_api_v1_research_review_versioning_bootstrap() -> dict[str, Any]:
    return research_review_versioning_bootstrap()

@app.post("/api/library/v1/research-review-versioning/snapshot")
async def library_api_v1_research_review_versioning_snapshot(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return create_research_version_snapshot(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/compare")
async def library_api_v1_research_review_versioning_compare(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return compare_research_versions(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/review-packet")
async def library_api_v1_research_review_versioning_review_packet(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_review_packet(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/revision-proposal")
async def library_api_v1_research_review_versioning_revision_proposal(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_revision_proposal(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/review-decision")
async def library_api_v1_research_review_versioning_review_decision(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return record_research_review_decision(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/version-history")
async def library_api_v1_research_review_versioning_version_history(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_version_history(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/validate-chain")
async def library_api_v1_research_review_versioning_validate_chain(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_research_version_chain(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-review-versioning/export")
async def library_api_v1_research_review_versioning_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_review_versioning_bundle(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-lineage-graph")
def library_api_v1_research_dependency_lineage_graph_contract() -> dict[str, Any]:
    return research_dependency_lineage_graph_contract()

@app.get("/api/library/v1/research-lineage-graph/readiness")
def library_api_v1_research_dependency_lineage_graph_readiness() -> dict[str, Any]:
    return research_dependency_lineage_graph_readiness()

@app.get("/api/library/v1/research-lineage-graph/bootstrap")
def library_api_v1_research_dependency_lineage_graph_bootstrap() -> dict[str, Any]:
    return research_dependency_lineage_graph_bootstrap()

@app.post("/api/library/v1/research-lineage-graph/build")
async def library_api_v1_research_dependency_lineage_graph_build(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_dependency_lineage_graph(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/validate")
async def library_api_v1_research_dependency_lineage_graph_validate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_research_dependency_lineage_graph(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/lineage")
async def library_api_v1_research_dependency_lineage_graph_lineage(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return traverse_research_dependency_lineage(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/neighborhood")
async def library_api_v1_research_dependency_lineage_graph_neighborhood(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_dependency_lineage_neighborhood(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/path")
async def library_api_v1_research_dependency_lineage_graph_path(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_dependency_lineage_path(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/impact-analysis")
async def library_api_v1_research_dependency_lineage_graph_impact(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_dependency_lineage_impact_analysis(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/provenance-audit")
async def library_api_v1_research_dependency_lineage_graph_provenance(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_dependency_lineage_provenance_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-lineage-graph/export")
async def library_api_v1_research_dependency_lineage_graph_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_dependency_lineage_graph(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-project-workspace")
def library_api_v1_unified_research_project_workspace_contract() -> dict[str, Any]:
    return unified_research_project_workspace_contract()

@app.get("/api/library/v1/research-project-workspace/readiness")
def library_api_v1_unified_research_project_workspace_readiness() -> dict[str, Any]:
    return unified_research_project_workspace_readiness()

@app.get("/api/library/v1/research-project-workspace/bootstrap")
def library_api_v1_unified_research_project_workspace_bootstrap() -> dict[str, Any]:
    return unified_research_project_workspace_bootstrap()

@app.post("/api/library/v1/research-project-workspace/compose")
async def library_api_v1_unified_research_project_workspace_compose(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return compose_unified_research_project(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-project-workspace/validate")
async def library_api_v1_unified_research_project_workspace_validate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_unified_research_project(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-project-workspace/inventory")
async def library_api_v1_unified_research_project_workspace_inventory(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return unified_research_project_inventory(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-project-workspace/authority-audit")
async def library_api_v1_unified_research_project_workspace_authority_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return unified_research_project_authority_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-project-workspace/dependency-summary")
async def library_api_v1_unified_research_project_workspace_dependency_summary(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return unified_research_project_dependency_summary(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-project-workspace/handoff-manifest")
async def library_api_v1_unified_research_project_workspace_handoff_manifest(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return unified_research_project_handoff_manifest(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-project-workspace/export")
async def library_api_v1_unified_research_project_workspace_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_unified_research_project(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/cross-product-certification")
def library_api_v1_cross_product_certification_contract() -> dict[str, Any]:
    return cross_product_research_certification_contract()

@app.get("/api/library/v1/cross-product-certification/readiness")
def library_api_v1_cross_product_certification_readiness() -> dict[str, Any]:
    return cross_product_research_certification_readiness()

@app.get("/api/library/v1/cross-product-certification/bootstrap")
def library_api_v1_cross_product_certification_bootstrap() -> dict[str, Any]:
    return cross_product_research_certification_bootstrap()

@app.get("/api/library/v1/cross-product-certification/products/{product_key}")
def library_api_v1_cross_product_certification_product(product_key: str) -> dict[str, Any]:
    try: return cross_product_research_product_contract(product_key)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

@app.post("/api/library/v1/cross-product-certification/handoff")
async def library_api_v1_cross_product_certification_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_cross_product_research_handoff(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/cross-product-certification/handoff/validate")
async def library_api_v1_cross_product_certification_validate_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_cross_product_research_handoff(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/cross-product-certification/compatibility")
async def library_api_v1_cross_product_certification_compatibility(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return cross_product_research_compatibility_matrix(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/cross-product-certification/failure-audit")
async def library_api_v1_cross_product_certification_failure_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return cross_product_research_failure_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/cross-product-certification/certify")
async def library_api_v1_cross_product_certification_certify(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return certify_cross_product_research_contracts(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/cross-product-certification/export")
async def library_api_v1_cross_product_certification_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_cross_product_research_certification(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/workspace-integration")
def library_api_v1_workspace_integration_contract() -> dict[str, Any]:
    return library_workspace_research_integration_contract()

@app.get("/api/library/v1/workspace-integration/readiness")
def library_api_v1_workspace_integration_readiness() -> dict[str, Any]:
    return library_workspace_research_integration_readiness()

@app.get("/api/library/v1/workspace-integration/bootstrap")
def library_api_v1_workspace_integration_bootstrap() -> dict[str, Any]:
    return library_workspace_research_integration_bootstrap()

@app.post("/api/library/v1/workspace-integration/handoff/library-to-workspace")
async def library_api_v1_workspace_integration_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return library_to_workspace_handoff(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/workspace-integration/handoff/validate")
async def library_api_v1_workspace_integration_validate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_library_workspace_handoff(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/workspace-integration/results/registration-preview")
async def library_api_v1_workspace_integration_result_preview(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return workspace_result_registration_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/workspace-integration/round-trip-audit")
async def library_api_v1_workspace_integration_round_trip(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return library_workspace_round_trip_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/workspace-integration/export")
async def library_api_v1_workspace_integration_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_library_workspace_exchange(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-knowledge-graph")
def library_api_v1_unified_research_knowledge_graph_contract() -> dict[str, Any]:
    return unified_research_knowledge_graph_contract()

@app.get("/api/library/v1/research-knowledge-graph/readiness")
def library_api_v1_unified_research_knowledge_graph_readiness() -> dict[str, Any]:
    return unified_research_knowledge_graph_readiness()

@app.get("/api/library/v1/research-knowledge-graph/bootstrap")
def library_api_v1_unified_research_knowledge_graph_bootstrap() -> dict[str, Any]:
    return unified_research_knowledge_graph_bootstrap()

@app.post("/api/library/v1/research-knowledge-graph/build")
async def library_api_v1_unified_research_knowledge_graph_build(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_unified_research_knowledge_graph(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-knowledge-graph/validate")
async def library_api_v1_unified_research_knowledge_graph_validate(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return validate_unified_research_knowledge_graph(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-knowledge-graph/chain-audit")
async def library_api_v1_unified_research_knowledge_graph_chain_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return audit_unified_research_knowledge_graph_chain(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-knowledge-graph/neighborhood")
async def library_api_v1_unified_research_knowledge_graph_neighborhood(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return unified_research_knowledge_graph_neighborhood(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-knowledge-graph/path")
async def library_api_v1_unified_research_knowledge_graph_path(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return unified_research_knowledge_graph_path(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-knowledge-graph/export")
async def library_api_v1_unified_research_knowledge_graph_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_unified_research_knowledge_graph(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/research-publication")
def library_api_v1_research_publication_contract() -> dict[str, Any]:
    return research_publication_studio_contract()

@app.get("/api/library/v1/research-publication/readiness")
def library_api_v1_research_publication_readiness() -> dict[str, Any]:
    return research_publication_studio_readiness()

@app.get("/api/library/v1/research-publication/bootstrap")
def library_api_v1_research_publication_bootstrap() -> dict[str, Any]:
    return research_publication_studio_bootstrap()

@app.post("/api/library/v1/research-publication/draft")
async def library_api_v1_research_publication_draft(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return build_research_publication_draft(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/section-inventory")
async def library_api_v1_research_publication_sections(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_publication_section_inventory(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/asset-inventory")
async def library_api_v1_research_publication_assets(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_publication_asset_inventory(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/citation-inventory")
async def library_api_v1_research_publication_citations(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_publication_citation_inventory(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/editorial-audit")
async def library_api_v1_research_publication_editorial_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_publication_editorial_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/readiness-audit")
async def library_api_v1_research_publication_readiness_audit(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_publication_readiness_audit(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/publishing-handoff-preview")
async def library_api_v1_research_publication_publishing_handoff(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return research_publication_publishing_handoff_preview(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.post("/api/library/v1/research-publication/export")
async def library_api_v1_research_publication_export(request: Request) -> dict[str, Any]:
    payload=await _library_workspace_json(request)
    try: return export_research_publication_draft(payload)
    except (ValueError,KeyError,TypeError) as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc

@app.get("/api/library/v1/citations/{record_id:path}")
def library_api_v1_record_citations(record_id: str, direction: str="both", limit: int=100) -> dict[str, Any]:
    try: return library_record_citations(record_id,direction=direction,limit=limit)
    except ValueError as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc


@app.get("/api/library/v1/identity")
def library_api_v1_identity_boundary() -> dict[str, Any]:
    return library_identity_boundary_contract()

@app.get("/api/library/v1/identity/readiness")
def library_api_v1_identity_readiness() -> dict[str, Any]:
    return library_identity_readiness()

@app.get("/api/library/v1/session")
def library_api_v1_current_session(request: Request) -> dict[str, Any]:
    session=_library_session_from_request(request,rotate_csrf=True)
    if session is None:
        return {"schema":"sc-library-session-state/1.0","authenticated":False,"identity":None,"roles":[],"scopes":[],"wordpress_required":False}
    return {"schema":"sc-library-session-state/1.0","authenticated":True,**session,"wordpress_required":False}

@app.post("/api/library/v1/session/login")
async def library_api_v1_session_login(request: Request):
    try:
        payload=await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400,detail=library_api_error_envelope("invalid-json","Login payload must be JSON",status=400)) from exc
    identity=library_authenticate_password(str(payload.get("handle") or ""),str(payload.get("password") or ""))
    if identity is None:
        raise HTTPException(status_code=401,detail=library_api_error_envelope("invalid-credentials","Invalid credentials",status=401))
    remote=request.client.host if request.client else None
    session=library_create_session(identity,ttl_seconds=settings.session_ttl_seconds,client_label=str(payload.get("client_label") or "library-web"),user_agent=request.headers.get("user-agent"),remote_addr=remote)
    body={k:v for k,v in session.items() if k!="token"}
    response=JSONResponse({"schema":"sc-library-session-login/1.0","authenticated":True,**body})
    response.set_cookie(settings.session_cookie_name or LIBRARY_SESSION_COOKIE,session["token"],max_age=settings.session_ttl_seconds,httponly=True,secure=settings.session_cookie_secure,samesite=settings.session_cookie_samesite,path="/")
    return response

@app.post("/api/library/v1/session/logout")
def library_api_v1_session_logout(request: Request, x_sc_csrf_token: str | None = Header(default=None)):
    session=_library_session_from_request(request,rotate_csrf=False)
    if session is None:
        response=JSONResponse({"schema":"sc-library-session-logout/1.0","authenticated":False,"revoked":False})
        response.delete_cookie(settings.session_cookie_name or LIBRARY_SESSION_COOKIE,path="/")
        return response
    if not library_validate_csrf(session["session_id"],x_sc_csrf_token):
        raise HTTPException(status_code=403,detail=library_api_error_envelope("csrf-required","Valid session CSRF token required",status=403))
    revoked=library_revoke_session(session["session_id"],reason="logout")
    response=JSONResponse({"schema":"sc-library-session-logout/1.0","authenticated":False,"revoked":revoked})
    response.delete_cookie(settings.session_cookie_name or LIBRARY_SESSION_COOKIE,path="/")
    return response

@app.get("/api/library/v1/access/evaluate")
def library_api_v1_access_evaluate(request: Request, required_scope: str="library:read", resource_type: str|None=None, resource_id: str|None=None, public_read: bool=False) -> dict[str, Any]:
    session=_library_session_from_request(request,rotate_csrf=False)
    return library_evaluate_session_access(session,required_scope=required_scope,resource_type=resource_type,resource_id=resource_id,public_read=public_read)

@app.post("/api/library/v1/admin/identities")
async def library_api_v1_identity_create(request: Request, authorization: str | None = Header(default=None), x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return library_create_identity(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/identities/{identity_id:path}/password")
async def library_api_v1_identity_password(identity_id: str, request: Request, authorization: str | None = Header(default=None), x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return library_set_password(identity_id,str(payload.get("password") or ""))
    except KeyError as exc: raise HTTPException(status_code=404,detail="identity not found") from exc
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/identities/{identity_id:path}/roles")
async def library_api_v1_identity_role(identity_id: str, request: Request, authorization: str | None = Header(default=None), x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return library_bind_role(identity_id,str(payload.get("role") or ""),resource_type=str(payload.get("resource_type") or "global"),resource_id=str(payload.get("resource_id") or "*"))
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/admin/access-grants")
async def library_api_v1_access_grant(request: Request, authorization: str | None = Header(default=None), x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return library_create_access_grant(str(payload.get("identity_id") or ""),resource_type=str(payload.get("resource_type") or "*"),resource_id=str(payload.get("resource_id") or "*"),action=str(payload.get("action") or "library:read"),effect=str(payload.get("effect") or "allow"))
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/api/library/v1/research-jobs")
async def library_api_v1_submit_research_job(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return {"schema":"sc-library-api-research-job-response/1.0","job":submit_library_background_job(payload)["job"],"workflow_authority":"python-backend"}
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=library_api_error_envelope("invalid-research-job",str(exc),status=400)) from exc

@app.post("/api/library/v1/admin/service-contracts")
async def library_api_v1_persist_service_contract(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return persist_library_api_service_contract(payload.get("provenance") if isinstance(payload,dict) else {})
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=library_api_error_envelope("invalid-service-contract",str(exc),status=400)) from exc

@app.get("/v1/runtime-authority/readiness")
def runtime_authority_readiness_endpoint() -> dict[str, Any]:
    return runtime_authority_readiness()

@app.get("/v1/runtime-authority/dependency-graph")
def runtime_authority_dependency_graph_endpoint() -> dict[str, Any]:
    return runtime_authority_dependency_graph()

@app.post("/v1/runtime-authority/validate")
def runtime_authority_validate_endpoint(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_runtime_authority_certification(payload)

@app.post("/v1/runtime-authority/certification")
def runtime_authority_certification_endpoint(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_runtime_authority_certification(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.post("/v1/admin/runtime-authority-certifications")
async def runtime_authority_ingest_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return ingest_runtime_authority_certification(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.get("/v1/global-knowledge-federation/readiness")
def global_knowledge_federation_readiness_endpoint() -> dict[str, Any]: return global_knowledge_federation_readiness()
@app.post("/v1/global-knowledge-federation/validate")
def global_knowledge_federation_validate_endpoint(payload: dict[str, Any]) -> dict[str, Any]: return validate_global_knowledge_federation_certification(payload)
@app.post("/v1/global-knowledge-federation/certification")
def global_knowledge_federation_certification_endpoint(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_global_knowledge_federation_certification(payload)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/admin/global-knowledge-federation-certifications")
async def global_knowledge_federation_ingest_endpoint(request: Request,authorization: str|None=Header(default=None),x_sc_timestamp: str|None=Header(default=None),x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return ingest_global_knowledge_federation_certification(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/v1/source-transparency/readiness")
def source_transparency_readiness_endpoint() -> dict[str, Any]: return source_transparency_readiness()
@app.post("/v1/source-transparency/validate-signal")
def source_transparency_validate_signal(payload: dict[str, Any]) -> dict[str, Any]: return validate_source_quality_signal(payload)
@app.post("/v1/source-transparency/signal")
def source_transparency_build_signal(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_source_quality_signal(payload)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/source-transparency/profile")
def source_transparency_build_profile(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_source_transparency_profile(payload)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/source-transparency/trust-policy")
def source_transparency_build_policy(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_user_trust_policy(payload)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/source-transparency/evaluate-policy")
def source_transparency_evaluate_policy(payload: dict[str, Any]) -> dict[str, Any]:
    try: return evaluate_user_trust_policy(payload.get("policy") or {}, payload.get("profile") or {})
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/admin/source-quality-signals")
async def source_transparency_ingest_signal(request: Request,authorization: str|None=Header(default=None),x_sc_timestamp: str|None=Header(default=None),x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return ingest_source_quality_signal(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/admin/source-transparency-profiles")
async def source_transparency_ingest_profile(request: Request,authorization: str|None=Header(default=None),x_sc_timestamp: str|None=Header(default=None),x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return ingest_source_transparency_profile(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/admin/user-trust-policies")
async def source_transparency_ingest_policy(request: Request,authorization: str|None=Header(default=None),x_sc_timestamp: str|None=Header(default=None),x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return ingest_user_trust_policy(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/v1/cross-civilizational-linking/readiness")
def cross_civilizational_linking_readiness_endpoint() -> dict[str, Any]: return cross_civilizational_linking_readiness()
@app.post("/v1/cross-civilizational-linking/validate")
def cross_civilizational_linking_validate(payload: dict[str, Any]) -> dict[str, Any]: return validate_cross_civilizational_link(payload)
@app.post("/v1/cross-civilizational-linking/link")
def cross_civilizational_linking_build(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_cross_civilizational_link(payload)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/cross-civilizational-linking/package")
def cross_civilizational_linking_package(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_cross_civilizational_link_package(payload)
    except (ValueError,TypeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.post("/v1/admin/cross-civilizational-links")
async def cross_civilizational_linking_ingest(request: Request,authorization: str|None=Header(default=None),x_sc_timestamp: str|None=Header(default=None),x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}; return ingest_cross_civilizational_link(payload)
    except (ValueError,TypeError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc
@app.get("/v1/admin/cross-civilizational-links/{link_id:path}")
async def cross_civilizational_linking_get(link_id: str,request: Request,authorization: str|None=Header(default=None),x_sc_timestamp: str|None=Header(default=None),x_sc_signature: str|None=Header(default=None)) -> dict[str, Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return get_cross_civilizational_link(link_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="cross-civilizational link not found") from exc

@app.get("/v1/translation-alignment/readiness")
def translation_alignment_readiness_endpoint() -> dict[str, Any]:
    return translation_alignment_readiness()


@app.post("/v1/translation-alignment/validate")
def translation_alignment_validate(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_alignment_payload(payload)


@app.post("/v1/translation-alignment/matrix")
def translation_alignment_matrix(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_alignment_matrix(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/translation-alignment/package")
def translation_alignment_package(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_alignment_package(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/admin/translation-alignments")
async def translation_alignment_ingest(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8")) if body else {}
        if not isinstance(payload, dict): raise ValueError("alignment payload must be an object")
        return ingest_alignment_matrix(payload)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/translation-alignments/{matrix_id:path}")
async def translation_alignment_get(
    matrix_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try: return get_alignment_matrix(matrix_id)
    except KeyError as exc: raise HTTPException(status_code=404, detail="alignment matrix not found") from exc


@app.get("/v1/execution-fabric/readiness")
def execution_fabric_readiness_endpoint() -> dict[str, Any]:
    return execution_fabric_readiness()


@app.post("/v1/execution-fabric/validate-job")
def execution_fabric_validate_job(payload: dict[str, Any]) -> dict[str, Any]:
    return validate_job_payload(payload)


@app.post("/v1/execution-fabric/package-job")
def execution_fabric_package_job(payload: dict[str, Any]) -> dict[str, Any]:
    try: return build_job_package(payload)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc


@app.post("/v1/admin/research-jobs")
async def research_job_submit_endpoint(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try:
        payload=json.loads(body.decode("utf-8")) if body else {}
        return submit_research_job(payload)
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc


@app.get("/v1/admin/research-jobs")
async def research_job_list_endpoint(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None), state: str="", capability: str="", limit: int=100) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return list_research_jobs(state=state,capability=capability,limit=limit)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc


@app.get("/v1/admin/research-jobs/{job_id:path}")
async def research_job_get_endpoint(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return get_research_job(job_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="research job not found") from exc


@app.post("/v1/admin/research-jobs/lease")
async def research_job_lease_endpoint(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return lease_next_job(json.loads(body.decode("utf-8")) if body else {})
    except (ValueError,json.JSONDecodeError) as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc


@app.post("/v1/admin/research-jobs/{job_id:path}/start")
async def research_job_start_endpoint(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return start_research_job(job_id,str(payload.get("worker_id") or ""))
    except KeyError as exc: raise HTTPException(status_code=404,detail="research job not found") from exc
    except ValueError as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@app.post("/v1/admin/research-jobs/{job_id:path}/heartbeat")
async def research_job_heartbeat_endpoint(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return heartbeat_research_job(job_id,str(payload.get("worker_id") or ""),payload.get("progress"))
    except KeyError as exc: raise HTTPException(status_code=404,detail="research job not found") from exc
    except ValueError as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@app.post("/v1/admin/research-jobs/{job_id:path}/complete")
async def research_job_complete_endpoint(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return complete_research_job(job_id,str(payload.get("worker_id") or ""),payload.get("output_manifest") if isinstance(payload.get("output_manifest"),dict) else {})
    except KeyError as exc: raise HTTPException(status_code=404,detail="research job not found") from exc
    except ValueError as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@app.post("/v1/admin/research-jobs/{job_id:path}/fail")
async def research_job_fail_endpoint(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return fail_research_job(job_id,str(payload.get("worker_id") or ""),error_class=str(payload.get("error_class") or ""),error_detail=str(payload.get("error_detail") or ""),retryable=bool(payload.get("retryable",True)),retry_delay_seconds=int(payload.get("retry_delay_seconds") or 30))
    except KeyError as exc: raise HTTPException(status_code=404,detail="research job not found") from exc
    except ValueError as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@app.post("/v1/admin/research-jobs/{job_id:path}/cancel")
async def research_job_cancel_endpoint(job_id: str, request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return cancel_research_job(job_id,reason=str(payload.get("reason") or ""))
    except KeyError as exc: raise HTTPException(status_code=404,detail="research job not found") from exc


@app.post("/v1/admin/research-jobs/recover-expired")
async def research_job_recover_endpoint(request: Request, authorization: str|None=Header(default=None), x_sc_timestamp: str|None=Header(default=None), x_sc_signature: str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    return recover_expired_leases(limit=int(payload.get("limit") or 100))

@app.get("/v1/worker-runtime/profiles")
def worker_runtime_profiles_endpoint() -> dict[str,Any]: return worker_profiles()

@app.get("/v1/worker-runtime/readiness")
def worker_runtime_readiness_endpoint() -> dict[str,Any]: return worker_readiness()

@app.post("/v1/worker-runtime/validate-profile")
def worker_runtime_validate_profile_endpoint(payload:dict[str,Any]) -> dict[str,Any]: return validate_worker_profile(payload)

@app.get("/v1/admin/workers")
def workers_list_endpoint(authorization:str|None=Header(default=None)) -> dict[str,Any]:
    require_admin_bearer(authorization); return list_workers()

@app.get("/v1/admin/workers/{worker_id:path}")
def worker_get_endpoint(worker_id:str,authorization:str|None=Header(default=None)) -> dict[str,Any]:
    require_admin_bearer(authorization)
    try: return get_worker(worker_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="worker not found") from exc

@app.post("/v1/admin/workers/register")
async def worker_register_endpoint(request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); return register_worker(json.loads(body.decode("utf-8")) if body else {})

@app.post("/v1/admin/workers/{worker_id:path}/heartbeat")
async def worker_heartbeat_endpoint(worker_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}; return heartbeat_worker(worker_id,payload.get("metadata") if isinstance(payload,dict) else {})

@app.post("/v1/admin/workers/{worker_id:path}/lease")
async def worker_lease_endpoint(worker_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); return lease_for_worker(worker_id)

@app.post("/v1/admin/workers/{worker_id:path}/quarantine")
async def worker_quarantine_endpoint(worker_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}; return quarantine_worker(worker_id,str(payload.get("reason") or "manual-quarantine"))

@app.post("/v1/admin/workers/{worker_id:path}/release")
async def worker_release_endpoint(worker_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); return release_worker(worker_id)

@app.post("/v1/admin/workers/{worker_id:path}/fail-job/{job_id:path}")
async def worker_fail_job_endpoint(worker_id:str,job_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}; return isolate_worker_failure(worker_id,job_id,error_class=str(payload.get("error_class") or "WorkerFailure"),error_detail=str(payload.get("error_detail") or ""),retryable=bool(payload.get("retryable",True)),retry_delay_seconds=int(payload.get("retry_delay_seconds") or 30))

@app.get("/v1/admin/dead-letters")
def dead_letters_endpoint(state:str=Query(default="open",max_length=20),limit:int=Query(default=100,ge=1,le=500),authorization:str|None=Header(default=None)) -> dict[str,Any]:
    require_admin_bearer(authorization); return list_dead_letters(state=state,limit=limit)

@app.get("/v1/artifact-storage/readiness")
def artifact_storage_readiness_endpoint() -> dict[str,Any]:
    return artifact_storage_readiness()

@app.post("/v1/artifact-storage/validate")
def artifact_storage_validate_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    return validate_artifact_payload(payload)

@app.post("/v1/artifact-storage/manifest")
def artifact_storage_manifest_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    try: return build_artifact_manifest(payload)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/v1/admin/artifacts/{artifact_id:path}")
def artifact_get_endpoint(artifact_id:str,authorization:str|None=Header(default=None)) -> dict[str,Any]:
    require_admin_bearer(authorization)
    try: return get_artifact(artifact_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="artifact not found") from exc

@app.get("/v1/admin/artifacts/{artifact_id:path}/content")
def artifact_content_endpoint(artifact_id:str,authorization:str|None=Header(default=None)) -> Response:
    require_admin_bearer(authorization)
    try: artifact,data=read_artifact_bytes(artifact_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="artifact not found") from exc
    except FileNotFoundError as exc: raise HTTPException(status_code=404,detail="artifact bytes not found") from exc
    return Response(content=data,media_type=str(artifact.get("media_type") or "application/octet-stream"),headers={"X-Content-SHA256":str(artifact.get("content_sha256") or ""),"X-SC-Artifact-ID":artifact_id})

@app.post("/v1/admin/artifacts")
async def artifact_persist_endpoint(request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return persist_artifact(payload)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/v1/admin/artifacts/{artifact_id:path}/verify")
async def artifact_verify_endpoint(artifact_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return verify_artifact(artifact_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="artifact not found") from exc

@app.post("/v1/admin/artifacts/{artifact_id:path}/lifecycle")
async def artifact_lifecycle_endpoint(artifact_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return set_artifact_lifecycle(artifact_id,str(payload.get("state") or ""),str(payload.get("reason") or ""))
    except KeyError as exc: raise HTTPException(status_code=404,detail="artifact not found") from exc
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.get("/v1/pipeline-engine/readiness")
def pipeline_engine_readiness_endpoint() -> dict[str,Any]:
    return pipeline_readiness()

@app.post("/v1/pipeline-engine/validate")
def pipeline_engine_validate_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    return validate_pipeline(payload)

@app.post("/v1/pipeline-engine/package")
def pipeline_engine_package_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    try: return build_pipeline_package(payload)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/v1/pipeline-engine/plan")
def pipeline_engine_plan_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    try: return build_run_plan(payload.get("pipeline") if isinstance(payload.get("pipeline"),dict) else payload, payload.get("input_manifest") if isinstance(payload.get("input_manifest"),dict) else {}, idempotency_key=str(payload.get("idempotency_key") or ""))
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/v1/admin/pipelines")
async def pipeline_persist_endpoint(request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return persist_pipeline(payload)
    except ValueError as exc: raise HTTPException(status_code=400,detail=str(exc)) from exc

@app.post("/v1/admin/pipelines/{pipeline_id:path}/runs")
async def pipeline_run_start_endpoint(pipeline_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    try: return start_pipeline_run(pipeline_id,payload)
    except KeyError as exc: raise HTTPException(status_code=404,detail="pipeline not found") from exc

@app.get("/v1/admin/pipeline-runs/{run_id:path}")
def pipeline_run_get_endpoint(run_id:str,authorization:str|None=Header(default=None)) -> dict[str,Any]:
    require_admin_bearer(authorization)
    try: return get_pipeline_run(run_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="pipeline run not found") from exc

@app.post("/v1/admin/pipeline-runs/{run_id:path}/resume")
async def pipeline_run_resume_endpoint(run_id:str,request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    try: return resume_pipeline_run(run_id)
    except KeyError as exc: raise HTTPException(status_code=404,detail="pipeline run not found") from exc

@app.get("/v1/compute-broker/readiness")
def compute_broker_readiness_endpoint() -> dict[str,Any]:
    return compute_broker_readiness()

@app.get("/v1/compute-broker/capabilities")
def compute_broker_capabilities_endpoint() -> dict[str,Any]:
    return compute_capability_catalog()

@app.get("/v1/compute-broker/observability")
def compute_broker_observability_endpoint() -> dict[str,Any]:
    return runtime_observability()

@app.post("/v1/compute-broker/validate")
def compute_broker_validate_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    return validate_compute_request(payload)

@app.post("/v1/compute-broker/plan")
def compute_broker_plan_endpoint(payload:dict[str,Any]) -> dict[str,Any]:
    return plan_compute(payload)

@app.post("/v1/admin/compute-broker/submit")
async def compute_broker_submit_endpoint(request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    body=await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature); payload=json.loads(body.decode("utf-8")) if body else {}
    return submit_compute(payload)

@app.post("/v1/admin/compute-broker/observe")
async def compute_broker_observe_endpoint(request:Request,authorization:str|None=Header(default=None),x_sc_timestamp:str|None=Header(default=None),x_sc_signature:str|None=Header(default=None)) -> dict[str,Any]:
    await authorize_write(request,authorization,x_sc_timestamp,x_sc_signature)
    return capture_runtime_observations()

@app.get("/v1/institutional-research-network")
def institutional_research_network_manifest() -> dict[str, Any]:
    return institutional_research_network.manifest()


@app.get("/v1/institutional-research-network/search")
def institutional_research_network_search(
    q: str = Query(..., min_length=1, max_length=500),
    sources: str | None = Query(default=None, max_length=500),
    limit_per_source: int = Query(default=8, ge=1, le=25),
) -> dict[str, Any]:
    keys = [item.strip() for item in (sources or "").split(",") if item.strip()] or None
    try:
        return institutional_research_network.search(q, source_keys=keys, limit_per_source=limit_per_source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/institutional-research-network/graph")
def institutional_research_network_graph(
    q: str = Query(..., min_length=1, max_length=500),
    sources: str | None = Query(default=None, max_length=500),
    limit_per_source: int = Query(default=8, ge=1, le=25),
) -> dict[str, Any]:
    keys = [item.strip() for item in (sources or "").split(",") if item.strip()] or None
    try:
        return institutional_research_network.graph(q, source_keys=keys, limit_per_source=limit_per_source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/institutional-sources")
def list_institutional_sources() -> dict[str, Any]:
    return {
        "schema": "sc-institutional-sources/1.0",
        "sources": institutional_sources.list_sources(),
    }


@app.get("/v1/institutional-sources/{source_key}/search")
def institutional_source_search(
    source_key: str,
    q: str = Query(default="", max_length=500),
    object_type: str = Query(default="dataset", max_length=40),
    limit: int = Query(default=10, ge=1, le=50),
    start: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    try:
        source = institutional_sources.get(source_key)
        return source.search(q, limit=limit, start=start, object_type=object_type)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="institutional source not found") from exc
    except InstitutionalSourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/institutional-sources/{source_key}/record")
def institutional_source_record(
    source_key: str,
    persistent_id: str = Query(..., min_length=1, max_length=300),
) -> dict[str, Any]:
    try:
        source = institutional_sources.get(source_key)
        return source.get_record(persistent_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="institutional source not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InstitutionalSourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/v1/search")
def search(
    q: str = Query(default="", max_length=500),
    object_type: str | None = Query(default=None, max_length=80),
    source_key: str | None = Query(default=None, max_length=191),
    topic: str | None = Query(default=None, max_length=500),
    year_from: int | None = Query(default=None, ge=1000, le=3000),
    year_to: int | None = Query(default=None, ge=1000, le=3000),
    sort: str = Query(default="relevance", max_length=20),
    mode: str = Query(default="hybrid", pattern="^(hybrid|lexical|semantic)$"),
    include_core: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    return orchestrate_library_search({
        "q": q, "object_type": object_type, "source_key": source_key, "topic": topic,
        "year_from": year_from, "year_to": year_to, "sort": sort, "limit": limit,
        "offset": offset, "mode": mode, "rerank": "none", "include_core": include_core,
    })


@app.get("/v1/semantic-similarity/readiness")
def semantic_similarity_readiness() -> dict[str, Any]:
    return representation_search_readiness()


@app.get("/v1/semantic-similarity/search")
def semantic_similarity_search(
    q: str = Query(min_length=1, max_length=500),
    object_type: str | None = Query(default=None, max_length=80),
    source_key: str | None = Query(default=None, max_length=191),
    topic: str | None = Query(default=None, max_length=500),
    year_from: int | None = Query(default=None, ge=1000, le=3000),
    year_to: int | None = Query(default=None, ge=1000, le=3000),
    min_similarity: float | None = Query(default=None, ge=-1.0, le=1.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    try:
        return semantic_text_search(
            q, object_type=object_type, source_key=source_key, topic=topic,
            year_from=year_from, year_to=year_to, min_similarity=min_similarity,
            limit=limit, offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/semantic-similarity/records/{record_id:path}")
def semantic_similarity_for_record(
    record_id: str,
    object_type: str | None = Query(default=None, max_length=80),
    source_key: str | None = Query(default=None, max_length=191),
    topic: str | None = Query(default=None, max_length=500),
    year_from: int | None = Query(default=None, ge=1000, le=3000),
    year_to: int | None = Query(default=None, ge=1000, le=3000),
    min_similarity: float | None = Query(default=None, ge=-1.0, le=1.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    try:
        return similar_records(
            record_id, object_type=object_type, source_key=source_key, topic=topic,
            year_from=year_from, year_to=year_to, min_similarity=min_similarity,
            limit=limit, offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/semantic-representations/{record_id:path}")
def semantic_representation_read(record_id: str) -> dict[str, Any]:
    try:
        return representation_descriptor(record_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/citations/readiness")
def citations_readiness() -> dict[str, Any]:
    return citation_readiness()


@app.post("/v1/citations")
async def citation_create(
    payload: CitationCreateRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return upsert_citation(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# IMPORTANT: register suffix-specific citation routes before the catch-all path
# route below. Starlette resolves routes in declaration order, and {record_id:path}
# otherwise consumes suffixes such as /graph as part of the record identifier.
@app.get("/v1/citations/{record_id:path}/graph")
def citation_graph_read(
    record_id: str,
    depth: int = Query(default=2, ge=1, le=4),
    limit: int = Query(default=250, ge=1, le=1000),
    include_core: bool = Query(default=True),
) -> dict[str, Any]:
    try:
        return citation_graph(record_id, depth=depth, limit=limit, include_core=include_core)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/citations/{record_id:path}/import-metadata")
async def citation_metadata_import(
    record_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return import_record_metadata_citations(record_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/citations/{record_id:path}")
def citation_list(
    record_id: str,
    direction: str = Query(default="both", pattern="^(outgoing|incoming|both)$"),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    return list_citations(record_id, direction=direction, limit=limit)


@app.post("/v1/citations/core-handoff")
async def citation_core_handoff(
    payload: CoreScholarlyCitationHandoffRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return enqueue_core_scholarly_citation(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/research-extraction/readiness")
def research_extraction_readiness() -> dict[str, Any]:
    return extraction_readiness()


@app.post("/v1/research-extraction/extract")
async def research_extraction_run(
    payload: ExtractionRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return extract_record_candidates(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/research-extraction/candidates")
async def research_extraction_candidates(
    request: Request,
    record_id: str = Query(min_length=1, max_length=500),
    candidate_type: str | None = Query(default=None, pattern="^(entity|finding|claim)$"),
    review_state: str | None = Query(default=None, pattern="^(pending|accepted|rejected|superseded)$"),
    limit: int = Query(default=200, ge=1, le=1000),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return list_candidates(record_id, candidate_type=candidate_type, review_state=review_state, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/research-extraction/candidates/{candidate_id}/review")
async def research_extraction_review(
    candidate_id: int,
    payload: CandidateReviewRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return review_candidate(candidate_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/research-extraction/core-handoff")
async def research_extraction_core_handoff(
    payload: CandidatePromotionRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return enqueue_core_candidate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/publication-visualizations/readiness")
def publication_visualizations_readiness() -> dict[str, Any]:
    return visualization_readiness()


@app.get("/v1/publication-knowledge-maps/readiness")
def publication_knowledge_maps_readiness() -> dict[str, Any]:
    return knowledge_map_readiness()


@app.get("/v1/publication-knowledge-maps/corpus")
def publication_corpus_knowledge_maps_read(
    source_key: str = "wordpress-main",
    object_type: str = "",
    record_ids: str = "",
    include_citations: bool = True,
    include_semantic_similarity: bool = True,
    semantic_threshold: float = 0.72,
    max_publications: int = 250,
    max_topics_per_publication: int = 36,
) -> dict[str, Any]:
    return build_publication_corpus_knowledge_map(
        source_key=source_key,
        object_type=object_type,
        record_ids=[x.strip() for x in record_ids.split(",") if x.strip()],
        include_citations=include_citations,
        include_semantic_similarity=include_semantic_similarity,
        semantic_threshold=semantic_threshold,
        max_publications=max_publications,
        max_topics_per_publication=max_topics_per_publication,
    )


@app.post("/v1/publication-knowledge-maps/corpus")
def publication_corpus_knowledge_maps_post(payload: dict[str, Any]) -> dict[str, Any]:
    """POST transport for research-sized corpus manifests.

    This mirrors the GET contract but carries record IDs in the JSON body so large
    canonical Publication Library manifests are not constrained by URL length.
    """
    record_ids_raw = payload.get("record_ids") or []
    if isinstance(record_ids_raw, str):
        record_ids = [x.strip() for x in record_ids_raw.split(",") if x.strip()]
    elif isinstance(record_ids_raw, list):
        record_ids = [str(x).strip() for x in record_ids_raw if str(x).strip()]
    else:
        record_ids = []
    return build_publication_corpus_knowledge_map(
        source_key=str(payload.get("source_key") or "wordpress-main"),
        object_type=str(payload.get("object_type") or ""),
        record_ids=record_ids[:1000],
        include_citations=bool(payload.get("include_citations", True)),
        include_semantic_similarity=bool(payload.get("include_semantic_similarity", True)),
        semantic_threshold=float(payload.get("semantic_threshold", 0.72)),
        max_publications=int(payload.get("max_publications", 250)),
        max_topics_per_publication=int(payload.get("max_topics_per_publication", 36)),
    )


@app.post("/v1/publication-knowledge-maps/session-package")
def publication_visual_session_package(payload: dict[str, Any]) -> dict[str, Any]:
    corpus_request = payload.get("corpus_request") if isinstance(payload.get("corpus_request"), dict) else {}
    record_ids_raw = corpus_request.get("record_ids") or []
    if isinstance(record_ids_raw, str):
        record_ids = [x.strip() for x in record_ids_raw.split(",") if x.strip()]
    elif isinstance(record_ids_raw, list):
        record_ids = [str(x).strip() for x in record_ids_raw if str(x).strip()]
    else:
        record_ids = []
    corpus = build_publication_corpus_knowledge_map(
        source_key=str(corpus_request.get("source_key") or "wordpress-main"),
        object_type=str(corpus_request.get("object_type") or ""),
        record_ids=record_ids[:1000],
        include_citations=bool(corpus_request.get("include_citations", True)),
        include_semantic_similarity=bool(corpus_request.get("include_semantic_similarity", True)),
        semantic_threshold=float(corpus_request.get("semantic_threshold", 0.72)),
        max_publications=int(corpus_request.get("max_publications", 250)),
        max_topics_per_publication=int(corpus_request.get("max_topics_per_publication", 36)),
    )
    return build_visual_research_session_package(
        corpus,
        payload.get("visual_state") if isinstance(payload.get("visual_state"), dict) else {},
        session_name=str(payload.get("session_name") or ""),
        note=str(payload.get("note") or ""),
        target_workspace=bool(payload.get("target_workspace", False)),
    )


@app.post("/v1/publication-knowledge-maps/evidence-trace")
def publication_visual_evidence_trace(payload: dict[str, Any]) -> dict[str, Any]:
    corpus_request = payload.get("corpus_request") if isinstance(payload.get("corpus_request"), dict) else {}
    record_ids_raw = corpus_request.get("record_ids") or []
    if isinstance(record_ids_raw, str):
        record_ids = [x.strip() for x in record_ids_raw.split(",") if x.strip()]
    elif isinstance(record_ids_raw, list):
        record_ids = [str(x).strip() for x in record_ids_raw if str(x).strip()]
    else:
        record_ids = []
    corpus = build_publication_corpus_knowledge_map(
        source_key=str(corpus_request.get("source_key") or "wordpress-main"),
        object_type=str(corpus_request.get("object_type") or ""),
        record_ids=record_ids[:1000],
        include_citations=bool(corpus_request.get("include_citations", True)),
        include_semantic_similarity=bool(corpus_request.get("include_semantic_similarity", True)),
        semantic_threshold=float(corpus_request.get("semantic_threshold", 0.72)),
        max_publications=int(corpus_request.get("max_publications", 250)),
        max_topics_per_publication=int(corpus_request.get("max_topics_per_publication", 36)),
    )
    return build_visual_evidence_trace(
        corpus,
        payload.get("visual_state") if isinstance(payload.get("visual_state"), dict) else {},
    )


def _publication_corpus_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    corpus_request = payload.get("corpus_request") if isinstance(payload.get("corpus_request"), dict) else {}
    record_ids_raw = corpus_request.get("record_ids") or []
    if isinstance(record_ids_raw, str):
        record_ids = [x.strip() for x in record_ids_raw.split(",") if x.strip()]
    elif isinstance(record_ids_raw, list):
        record_ids = [str(x).strip() for x in record_ids_raw if str(x).strip()]
    else:
        record_ids = []
    return build_publication_corpus_knowledge_map(
        source_key=str(corpus_request.get("source_key") or "wordpress-main"),
        object_type=str(corpus_request.get("object_type") or ""),
        record_ids=record_ids[:1000],
        include_citations=bool(corpus_request.get("include_citations", True)),
        include_semantic_similarity=bool(corpus_request.get("include_semantic_similarity", True)),
        semantic_threshold=float(corpus_request.get("semantic_threshold", 0.72)),
        max_publications=int(corpus_request.get("max_publications", 250)),
        max_topics_per_publication=int(corpus_request.get("max_topics_per_publication", 36)),
    )


@app.get("/v1/publication-embedding-maps/readiness")
def publication_embedding_maps_readiness() -> dict[str, Any]:
    return embedding_map_readiness()


@app.post("/v1/publication-embedding-maps/map")
def publication_embedding_maps_build(payload: dict[str, Any]) -> dict[str, Any]:
    raw_ids = payload.get("record_ids") or []
    if isinstance(raw_ids, str):
        record_ids = [x.strip() for x in raw_ids.split(",") if x.strip()]
    elif isinstance(raw_ids, list):
        record_ids = [str(x).strip() for x in raw_ids if str(x).strip()]
    else:
        record_ids = []
    return build_publication_embedding_map(
        source_key=str(payload.get("source_key") or "wordpress-main"),
        object_type=str(payload.get("object_type") or ""),
        record_ids=record_ids[:1000],
        similarity_threshold=float(payload.get("similarity_threshold", 0.72)),
        neighbors_per_point=int(payload.get("neighbors_per_point", 8)),
        max_edges=int(payload.get("max_edges", 1200)),
        max_publications=int(payload.get("max_publications", 250)),
    )


@app.get("/v1/publication-embedding-maps/{record_id}/neighborhood")
def publication_embedding_neighborhood(record_id: str, limit: int = 12, min_similarity: float = 0.0) -> dict[str, Any]:
    try:
        return semantic_neighborhood(record_id, limit=limit, min_similarity=min_similarity)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/retrieval-evaluation/evaluate")
def retrieval_evaluation_evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    return evaluate_retrieval(payload)


@app.post("/v1/retrieval-evaluation/profile")
def retrieval_evaluation_profile(payload: dict[str, Any]) -> dict[str, Any]:
    return build_adaptive_ranking_profile(payload)


@app.post("/v1/retrieval-evaluation/rerank")
def retrieval_evaluation_rerank(payload: dict[str, Any]) -> dict[str, Any]:
    return adaptive_rerank(payload)


@app.get("/v1/neural-reranking/readiness")
def neural_reranking_readiness() -> dict[str, Any]:
    return reranking_readiness()


@app.post("/v1/neural-reranking/rerank")
def neural_reranking_rerank(payload: dict[str, Any]) -> dict[str, Any]:
    results = [dict(x) for x in (payload.get("results") or []) if isinstance(x, dict)]
    return rerank_candidates(str(payload.get("query") or ""), results)


@app.post("/v1/neural-reranking/evaluate")
def neural_reranking_evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    return evaluate_reranking(payload)


@app.post("/v1/search/neural-reranked")
def search_neural_reranked(payload: dict[str, Any]) -> dict[str, Any]:
    search_payload = payload.get("search") if isinstance(payload.get("search"), dict) else payload
    query = str(search_payload.get("q") or "")
    requested_limit = max(1, min(100, int(search_payload.get("limit", 20))))
    requested_offset = max(0, min(100000, int(search_payload.get("offset", 0))))
    candidate_limit = max(
        requested_limit + requested_offset,
        min(settings.rerank_max_candidates, max(20, int(search_payload.get("candidate_limit", settings.rerank_max_candidates)))),
    )
    candidate_limit = min(100, settings.rerank_max_candidates, candidate_limit)
    base = hybrid_search_records(
        query,
        str(search_payload.get("object_type") or "") or None,
        str(search_payload.get("source_key") or "") or None,
        str(search_payload.get("topic") or "") or None,
        int(search_payload["year_from"]) if search_payload.get("year_from") else None,
        int(search_payload["year_to"]) if search_payload.get("year_to") else None,
        str(search_payload.get("sort") or "relevance"),
        candidate_limit,
        0,
        mode=str(search_payload.get("mode") or "hybrid"),
        include_core=bool(search_payload.get("include_core", True)),
    )
    reranked = rerank_candidates(query, [dict(x) for x in base.get("results", [])])
    base["results"] = reranked["results"][requested_offset:requested_offset + requested_limit]
    base["limit"] = requested_limit
    base["offset"] = requested_offset
    base["neural_reranking"] = {
        key: reranked.get(key)
        for key in ("schema", "run_id", "available", "reason", "specification", "candidate_count", "provider_scored_candidate_count", "max_provider_candidates", "guardrails")
    }
    return base


@app.post("/v1/search/adaptive")
def search_adaptive(payload: dict[str, Any]) -> dict[str, Any]:
    search_payload = payload.get("search") if isinstance(payload.get("search"), dict) else {}
    profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
    requested_limit = max(1, min(100, int(search_payload.get("limit", 20))))
    requested_offset = max(0, min(100000, int(search_payload.get("offset", 0))))
    candidate_limit = max(requested_limit + requested_offset, min(100, int(search_payload.get("candidate_limit", 80))))
    base = hybrid_search_records(
        str(search_payload.get("q") or ""),
        str(search_payload.get("object_type") or "") or None,
        str(search_payload.get("source_key") or "") or None,
        str(search_payload.get("topic") or "") or None,
        int(search_payload["year_from"]) if search_payload.get("year_from") else None,
        int(search_payload["year_to"]) if search_payload.get("year_to") else None,
        str(search_payload.get("sort") or "relevance"),
        candidate_limit,
        0,
        mode=str(search_payload.get("mode") or "hybrid"),
        include_core=bool(search_payload.get("include_core", True)),
    )
    ranked = rerank_results([dict(x) for x in base.get("results", [])], profile)
    base["results"] = ranked[requested_offset:requested_offset + requested_limit]
    base["limit"] = requested_limit
    base["offset"] = requested_offset
    base["adaptive_ranking"] = {
        "schema": "sc-library-adaptive-reranking/1.0",
        "profile_id": profile.get("profile_id"),
        "active": bool(profile.get("active")),
        "candidate_count": len(ranked),
        "result_set_filtered": False,
        "truth_status_changed": False,
        "evidence_relations_changed": False,
    }
    return base


@app.post("/v1/temporal-knowledge/analyze")
def temporal_knowledge_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return temporal_request(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/temporal-evolution")
def publication_temporal_evolution(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    result = dict(corpus.get("temporal_knowledge_evolution") or {})
    try:
        if payload.get("as_of"):
            result["snapshot"] = knowledge_snapshot(result, payload.get("as_of"), lens=str(payload.get("lens") or "historical-availability"))
        if payload.get("from_date") and payload.get("to_date"):
            result["change_set"] = compare_snapshots(result, payload.get("from_date"), payload.get("to_date"), lens=str(payload.get("lens") or "historical-availability"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result


@app.post("/v1/methodology-intelligence/analyze")
def methodology_intelligence_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return methodology_request(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/methodology-intelligence")
def publication_methodology_intelligence(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    result = dict(corpus.get("methodology_intelligence") or {})
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result


@app.post("/v1/research-gap-novelty/analyze")
def research_gap_novelty_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return research_gap_novelty_request(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/research-gap-novelty")
def publication_research_gap_novelty(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    result = dict(corpus.get("research_gap_novelty") or {})
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result


@app.post("/v1/literature-reviews/build")
def literature_review_build(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_literature_review(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/literature-reviews/compare")
def literature_review_compare(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        request_payload = dict(payload)
        request_payload["mode"] = "compare"
        return literature_review_request(request_payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/literature-review")
def publication_literature_review(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        result = build_literature_review(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["publication_map_context"] = {
        "renderer_neutral": True,
        "graph_overlay_default_evidence_path": False,
        "platform_core_governance_changed": False,
    }
    return result


@app.post("/v1/living-evidence/analyze")
def living_evidence_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return living_evidence_request(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/living-evidence")
def publication_living_evidence(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        result = build_living_evidence(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["publication_map_context"] = {
        "renderer_neutral": True,
        "graph_overlay_default_evidence_path": False,
        "prior_review_snapshots_immutable": True,
        "platform_core_governance_changed": False,
    }
    return result


@app.post("/v1/research-corpora/build")
def research_corpus_build(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_research_corpus(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/research-corpora/export")
def research_corpus_export(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return export_research_corpus(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/runtime/research/status")
def unified_research_runtime_status() -> dict[str, Any]:
    return runtime_contract_status()


@app.post("/v1/runtime/research/resolve")
def unified_research_runtime_resolve(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return resolve_runtime(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/v1/runtime/research/execute")
async def unified_research_runtime_execute(
    payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return execute_runtime(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/runtime/reproducibility/status")
def runtime_reproducibility_status() -> dict[str, Any]:
    return reproducibility_status()


@app.get("/v1/runtime/reproducibility/environment")
def runtime_reproducibility_environment() -> dict[str, Any]:
    return execution_environment_snapshot()


@app.post("/v1/runtime/reproducibility/record")
async def runtime_reproducibility_record(
    payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return create_reproducibility_record(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/runtime/reproducibility/verify")
async def runtime_reproducibility_verify(
    payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return verify_reproducibility(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/research-corpus")
def publication_research_corpus(payload: dict[str, Any]) -> dict[str, Any]:
    corpus_map = _publication_corpus_from_payload(payload)
    publication_records = []
    for node in corpus_map.get("nodes") or []:
        if isinstance(node, dict) and node.get("kind") == "publication":
            publication_records.append({
                "record_id": node.get("id"),
                "title": node.get("label"),
                "url": node.get("canonical_url"),
                "published_at": node.get("published_at"),
                "source_type": node.get("object_type"),
                "source_key": node.get("source_key"),
                "source_hash": node.get("source_content_hash"),
                "authors": node.get("authors") or [],
            })
    request_payload = dict(payload)
    request_payload["records"] = publication_records
    source_context = dict(request_payload.get("source_context") or {})
    source_context.update({
        "publication_corpus_fingerprint_sha256": (corpus_map.get("reproducibility") or {}).get("corpus_fingerprint_sha256"),
        "publication_source_hashes": (corpus_map.get("reproducibility") or {}).get("publication_source_hashes") or {},
        "publication_corpus": corpus_map.get("corpus") or {},
    })
    request_payload["source_context"] = source_context
    try:
        result = build_research_corpus(request_payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["publication_map_context"] = {
        "publication_record_count": len(publication_records),
        "renderer_neutral": True,
        "platform_core_governance_changed": False,
    }
    return result


@app.post("/v1/scientific-document-intelligence/analyze")
def scientific_document_intelligence_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    document = payload.get("document") if isinstance(payload.get("document"), dict) else payload
    return build_scientific_document_intelligence(document)


@app.post("/v1/source-identity/analyze")
def source_identity_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    return build_source_identity_analysis(payload)


@app.get("/v1/scientific-document-intelligence/record/{record_id}")
def scientific_document_intelligence_record(record_id: str) -> dict[str, Any]:
    try:
        return load_scientific_document_intelligence(record_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/publication-knowledge-maps/source-identity")
def publication_source_identity(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    result = dict(corpus.get("source_identity_resolution") or {})
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result




@app.get("/v1/runtime/ingestion-fabric/status")
def ingestion_job_fabric_status() -> dict[str, Any]:
    return ingestion_fabric_status()


@app.post("/v1/ingestion-jobs")
async def ingestion_job_submit(
    payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return submit_ingestion_job(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/ingestion-jobs")
async def ingestion_job_list(
    request: Request, authorization: str | None = Header(default=None), x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None), state: str = "", job_type: str = "",
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return list_ingestion_jobs(state=state, job_type=job_type)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/ingestion-jobs/{job_id}")
async def ingestion_job_read(
    job_id: str, request: Request, authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return get_ingestion_job(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/ingestion-jobs/{job_id}/cancel")
async def ingestion_job_cancel(
    job_id: str, request: Request, authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None), x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return cancel_ingestion_job(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

@app.get("/v1/runtime/native-graph/status")
def native_graph_status() -> dict[str, Any]:
    return native_graph_runtime_status()


@app.post("/v1/runtime/native-graph/pathfind")
def native_graph_pathfind(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = payload.get("corpus") if isinstance(payload.get("corpus"), dict) else payload
    query = payload.get("query") if isinstance(payload.get("query"), dict) else {}
    query = dict(query)
    query["runtime"] = "rust"
    return find_research_paths(corpus, query)

@app.post("/v1/runtime/native-graph/query")
def native_graph_query(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = payload.get("corpus") if isinstance(payload.get("corpus"), dict) else payload
    query = payload.get("query") if isinstance(payload.get("query"), dict) else {}
    return query_native_graph(corpus, query)


@app.post("/v1/publication-knowledge-maps/native-graph-query")
def publication_native_graph_query(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    query = payload.get("query") if isinstance(payload.get("query"), dict) else {}
    result = query_native_graph(corpus, query)
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result

@app.post("/v1/publication-knowledge-maps/research-graph-query")
def publication_research_graph_query(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    query = payload.get("query") if isinstance(payload.get("query"), dict) else {}
    result = query_research_graph(corpus, query)
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result


@app.post("/v1/publication-knowledge-maps/evidence-pathfind")
def publication_evidence_pathfind(payload: dict[str, Any]) -> dict[str, Any]:
    corpus = _publication_corpus_from_payload(payload)
    query = payload.get("query") if isinstance(payload.get("query"), dict) else {}
    result = find_research_paths(corpus, query)
    result["corpus"] = corpus.get("corpus") or {}
    result["reproducibility"] = corpus.get("reproducibility") or {}
    return result


@app.get("/v1/publication-knowledge-maps")
def publication_knowledge_maps_read(
    record_id: str,
    include_citations: bool = True,
    include_semantic_similarity: bool = True,
    semantic_threshold: float = 0.72,
    max_neighbors: int = 40,
    max_topics_per_publication: int = 36,
) -> dict[str, Any]:
    try:
        return build_publication_knowledge_map(
            record_id,
            include_citations=include_citations,
            include_semantic_similarity=include_semantic_similarity,
            semantic_threshold=semantic_threshold,
            max_neighbors=max_neighbors,
            max_topics_per_publication=max_topics_per_publication,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/publication-visualizations/build")
async def publication_visualizations_build(
    payload: VisualizationBuildRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return build_publication_visualizations(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/publication-visualizations")
def publication_visualizations_list(
    record_id: str = Query(min_length=1, max_length=500),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return list_publication_visualizations(record_id, published_only=True, limit=limit)


@app.get("/v1/publication-visualizations/{visualization_id}")
def publication_visualization_read(visualization_id: int) -> dict[str, Any]:
    try:
        return get_publication_visualization(visualization_id, published_only=True)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/publication-visualizations/{visualization_id}/review")
async def publication_visualization_review(
    visualization_id: int,
    payload: VisualizationReviewRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return review_publication_visualization(visualization_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/publication-visualizations/core-handoff")
async def publication_visualization_core_handoff(
    payload: VisualizationCoreHandoffRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return enqueue_core_visualization(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/search/readiness")
def search_readiness() -> dict[str, Any]:
    semantic = semantic_readiness()
    return {
        "schema": "sc-library-hybrid-retrieval-readiness/1.0",
        "hybrid_retrieval": True,
        "lexical_retrieval": True,
        "semantic_retrieval": bool(semantic.get("configured")),
        "semantic": semantic,
        "embedding_governance": {
            "enabled": True,
            "compute_target": settings.embedding_compute_target,
            "specification_fingerprint_sha256": current_embedding_specification()["fingerprint_sha256"],
            "workspace_handoff": True,
            "automatic_evidence_promotion": False,
            "automatic_truth_promotion": False,
        },
        "representation_search": representation_search_readiness(),
        "semantic_similarity_contract": "sc-library-semantic-similarity/1.0",
        "representation_search_contract": "sc-library-representation-search/1.0",
        "semantic_similarity_guardrail": "similarity-is-a-retrieval-signal-not-evidence-truth-or-causality",
        "fusion": "weighted-reciprocal-rank-fusion",
        "core_aware_results": True,
        "core_binding_source": "library_core_bindings",
        "platform_core_role": "governed-research-reasoning-and-provenance",
        "library_role": "source-intelligence-indexing-and-retrieval",
        "retrieval_evaluation": True,
        "adaptive_ranking_profiles": True,
        "adaptive_ranking_guardrail": "rerank-only-no-filter-no-truth-promotion",
        "neural_reranking": reranking_readiness(),
        "neural_reranking_contract": "sc-library-neural-reranking/1.0",
        "neural_reranking_evaluation_contract": "sc-library-neural-reranking-evaluation/1.0",
        "neural_reranking_guardrail": "provider-relevance-score-is-not-probability-evidence-or-truth-and-result-set-is-preserved",
        "publication_embedding_maps": embedding_map_readiness(),
        "publication_embedding_map_contract": "sc-library-publication-embedding-map/1.0",
        "semantic_knowledge_landscape_contract": "sc-library-semantic-knowledge-landscape/1.0",
        "publication_embedding_map_guardrail": "projection-and-proximity-are-analytical-signals-not-evidence-truth-or-causality",
        "global_source_federation": global_source_federation_registry.readiness(),
        "global_source_federation_contract": "sc-library-global-source-federation-registry/1.0",
        "global_source_connector_contract": "sc-library-global-source-connector-contract/1.0",
        "global_source_federation_guardrail": "registry-membership-and-connector-health-do-not-imply-source-quality-evidence-truth-endorsement-or-partnership",
        "original_language_corpus": original_language_corpus_readiness(),
        "original_language_corpus_contract": ORIGINAL_LANGUAGE_CORPUS_CONTRACT,
        "original_language_capture_contract": ORIGINAL_LANGUAGE_CAPTURE_CONTRACT,
        "original_language_corpus_guardrail": "original-source-bytes-and-text-remain-canonical-and-translation-normalization-are-derived-representations",
        "ocr_htr_transcription": ocr_htr_transcription_readiness(),
        "ocr_htr_transcription_lineage_contract": OCR_HTR_TRANSCRIPTION_LINEAGE_CONTRACT,
        "text_derivation_run_contract": TEXT_DERIVATION_RUN_CONTRACT,
        "ocr_htr_transcription_guardrail": "recognition-and-transcription-output-is-derived-text-and-confidence-is-not-truth-probability",
        "linguistic_corpus": linguistic_corpus_readiness(),
        "linguistic_corpus_contract": LINGUISTIC_CORPUS_CONTRACT,
        "concordance_query_contract": CONCORDANCE_QUERY_CONTRACT,
        "kwic_result_contract": KWIC_RESULT_CONTRACT,
        "linguistic_corpus_guardrail": "tokenization-concordance-and-frequency-are-reproducible-analytical-views-not-morphology-meaning-intent-evidence-or-truth",
        "cross_language_resolution": cross_language_resolution_readiness(),
        "global_knowledge_federation": global_knowledge_federation_readiness(),
        "global_knowledge_federation_certification_contract": GLOBAL_KNOWLEDGE_FEDERATION_CERTIFICATION_CONTRACT,
        "global_knowledge_federation_readiness_contract": GLOBAL_KNOWLEDGE_FEDERATION_READINESS_CONTRACT,
        "source_transparency": source_transparency_readiness(),
        "source_quality_signal_contract": SOURCE_QUALITY_SIGNAL_CONTRACT,
        "source_transparency_profile_contract": SOURCE_TRANSPARENCY_PROFILE_CONTRACT,
        "user_trust_policy_contract": USER_TRUST_POLICY_CONTRACT,
        "source_transparency_readiness_contract": SOURCE_TRANSPARENCY_READINESS_CONTRACT,
        "source_transparency_guardrail": "descriptive-source-quality-signals-remain-separate-from-user-defined-trust-policies-and-neither-establishes-evidence-truth-or-source-endorsement",
        "cross_civilizational_linking": cross_civilizational_linking_readiness(),
        "cross_civilizational_link_contract": CROSS_CIVILIZATIONAL_LINK_CONTRACT,
        "cross_civilizational_linking_readiness_contract": CROSS_CIVILIZATIONAL_LINKING_READINESS_CONTRACT,
        "translation_alignment": translation_alignment_readiness(),
        "translation_alignment_contract": TRANSLATION_ALIGNMENT_MATRIX_CONTRACT,
        "translation_alignment_readiness_contract": TRANSLATION_ALIGNMENT_READINESS_CONTRACT,
        "translation_alignment_guardrail": "alignment-binds-derived-translation-or-transliteration-to-preserved-source-text-but-does-not-generate-translation-establish-semantic-identity-evidence-or-truth",
        "cross_language_resolution_contract": CROSS_LANGUAGE_RESOLUTION_READINESS_CONTRACT,
        "cross_language_resolution_guardrail": "candidate-ranking-and-name-toponym-similarity-do-not-establish-identity-evidence-or-truth",
        "temporal_knowledge_evolution": True,
        "temporal_snapshot_guardrail": "historical-availability-is-distinct-from-retrospective-status",
        "methodology_intelligence": True,
        "methodology_guardrail": "structured-reporting-is-not-quality-or-truth",
        "research_gap_novelty_discovery": True,
        "research_gap_novelty_guardrail": "corpus-gap-is-not-global-absence-and-novelty-candidate-is-not-novelty-claim",
        "reproducible_literature_review_engine": True,
        "literature_review_guardrail": "human-screening-and-explicit-protocol-no-automatic-inclusion-or-meta-analysis",
        "living_evidence_research_evolution": True,
        "living_evidence_guardrail": "snapshot-comparison-and-update-candidates-no-automatic-search-state-change-or-truth-promotion",
        "rust_evidence_graph_acceleration_native_query_engine": True,
        "native_graph_query_guardrail": "native-structural-results-do-not-imply-evidence-truth-causality-consensus-or-quality",
    }


@app.get("/v1/embeddings/specification")
def embedding_specification() -> dict[str, Any]:
    return current_embedding_specification()


@app.get("/v1/embeddings/governance/readiness")
def embedding_governance_status() -> dict[str, Any]:
    return embedding_governance_readiness()


@app.post("/v1/admin/embeddings/backfill")
async def admin_embedding_backfill(
    request: Request,
    dry_run: bool = Query(default=True),
    limit: int = Query(default=1000, ge=1, le=10000),
    execution_target: str | None = Query(default=None, pattern="^(local|workspace)$"),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return queue_embedding_backfill(dry_run=dry_run, limit=limit, execution_target=execution_target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/embeddings/handoffs")
async def admin_embedding_handoffs_status(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return workspace_handoff_status(limit=limit)


@app.post("/v1/admin/embeddings/handoffs/prepare")
async def admin_embedding_handoffs_prepare(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return prepare_workspace_handoffs(limit=limit)


@app.post("/v1/admin/embeddings/handoffs/claim")
async def admin_embedding_handoff_claim(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
        return claim_workspace_handoff(str(payload.get("worker_id") or ""))
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/admin/embeddings/handoffs/{handoff_id}/complete")
async def admin_embedding_handoff_complete(
    handoff_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
        values = payload.get("embedding") if isinstance(payload.get("embedding"), list) else payload.get("values")
        if not isinstance(values, list):
            raise ValueError("embedding values are required")
        return complete_workspace_handoff(
            handoff_id=handoff_id,
            values=values,
            workspace_execution_id=str(payload.get("workspace_execution_id") or payload.get("execution_id") or ""),
        )
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/admin/embeddings/handoffs/{handoff_id}/fail")
async def admin_embedding_handoff_fail(
    handoff_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
        return fail_workspace_handoff(
            handoff_id=handoff_id,
            error=str(payload.get("error") or "workspace embedding execution failed"),
            retry_after_seconds=int(payload.get("retry_after_seconds") or 30),
        )
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/admin/embeddings/status")
async def admin_embedding_status(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return embedding_jobs_status(limit=limit)


@app.post("/v1/admin/embeddings/run-once")
async def admin_embedding_run_once(
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        return process_embedding_jobs_once(limit=limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/explorer/bootstrap")
def explorer_public_bootstrap(
    featured_limit: int = Query(default=4, ge=1, le=12),
    recent_limit: int = Query(default=4, ge=1, le=12),
) -> dict[str, Any]:
    return explorer_bootstrap(featured_limit, recent_limit)


@app.get("/v1/records/{record_id}")
def record(record_id: str, include_body: bool = Query(default=True)) -> dict[str, Any]:
    row = get_record(record_id, include_body=include_body)
    if row is None:
        raise HTTPException(status_code=404, detail="public record not found")
    return {"schema": "sc-library-record/1.0", "record": row}


@app.get("/v1/records/{record_id}/related")
def related(record_id: str, limit: int = Query(default=12, ge=1, le=50)) -> dict[str, Any]:
    return {"schema": "sc-library-related/1.0", "record_id": record_id, "results": related_records(record_id, limit)}


# --- SC-DISCOVERY-01: explained publication recommendations (public, non-personalized) ---
logger = logging.getLogger("sc_library.recommendations")
_RECOMMENDATION_CACHE = "public, max-age=900, stale-while-revalidate=3600"


def _recommendation_index():
    from . import publication_recommendations as recommendations
    try:
        return recommendations, recommendations.current_index()
    except Exception as exc:  # database unavailable: callers render nothing
        logger.warning("recommendation index unavailable: %s", exc.__class__.__name__)
        raise HTTPException(status_code=503, detail="recommendation index unavailable") from exc


def recommendations_readiness_response() -> JSONResponse:
    module, index = _recommendation_index()
    return JSONResponse(module.readiness(index), headers={"Cache-Control": "no-store"})


def recommendations_related_response(record_id: str, limit: int) -> JSONResponse:
    module, index = _recommendation_index()
    payload = module.related(index, record_id, limit)
    status = 200 if payload["state"] != "not_eligible" else 404
    return JSONResponse(payload, status_code=status, headers={"Cache-Control": _RECOMMENDATION_CACHE})


def recommendations_manifest_response() -> JSONResponse:
    from . import publication_recommendations as module
    try:
        payload = module.current_manifest()
    except Exception as exc:
        logger.warning("recommendation manifest unavailable: %s", exc.__class__.__name__)
        raise HTTPException(status_code=503, detail="recommendation index unavailable") from exc
    return JSONResponse(payload, headers={"Cache-Control": _RECOMMENDATION_CACHE, "ETag": '"' + payload["catalogue_fingerprint"].replace('"', "") + '"'})


@app.get("/v1/recommendations/readiness")
def recommendations_readiness() -> JSONResponse:
    return recommendations_readiness_response()


@app.get("/v1/recommendations/related/{record_id}")
def recommendations_related(record_id: str, limit: int = Query(default=6, ge=1, le=12)) -> JSONResponse:
    return recommendations_related_response(record_id, limit)


@app.get("/v1/recommendations/manifest")
def recommendations_manifest() -> JSONResponse:
    return recommendations_manifest_response()


@app.get("/api/library/v1/recommendations/readiness")
def library_api_v1_recommendations_readiness() -> JSONResponse:
    return recommendations_readiness_response()


@app.get("/api/library/v1/recommendations/related/{record_id}")
def library_api_v1_recommendations_related(record_id: str, limit: int = Query(default=6, ge=1, le=12)) -> JSONResponse:
    return recommendations_related_response(record_id, limit)


@app.get("/api/library/v1/recommendations/manifest")
def library_api_v1_recommendations_manifest() -> JSONResponse:
    return recommendations_manifest_response()


@app.get("/v1/records/{record_id}/timeline")
def record_timeline(record_id: str, limit: int = Query(default=25, ge=1, le=100)) -> dict[str, Any]:
    return {"schema": "sc-library-record-timeline/1.0", "record_id": record_id, "versions": timeline(record_id, limit)}


@app.get("/v1/graph/{record_id}")
def graph(record_id: str, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    return graph_neighborhood(record_id, limit)


@app.get("/v1/facets")
def public_facets() -> dict[str, Any]:
    return facets()


@app.get("/v1/admin/status")
async def admin_status(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    return operations_status()


@app.post("/v1/admin/integrity")
async def admin_integrity(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = IntegrityAuditRequest.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    return integrity_audit(payload)


@app.post("/v1/admin/prune")
async def admin_prune(
    request: Request,
    authorization: str | None = Header(default=None),
    x_sc_timestamp: str | None = Header(default=None),
    x_sc_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    body = await authorize_write(request, authorization, x_sc_timestamp, x_sc_signature)
    try:
        payload = PruneRequest.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    return prune_records(payload)
