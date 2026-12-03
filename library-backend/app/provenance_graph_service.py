from __future__ import annotations

from hashlib import sha256
import json
from typing import Any

from .citation_graph import (
    CitationCreateRequest, CoreScholarlyCitationHandoffRequest,
    citation_graph, citation_readiness, enqueue_core_scholarly_citation,
    import_record_metadata_citations, list_citations, upsert_citation,
)
from .db import get_pool
from .query import get_record, graph_neighborhood

LIBRARY_VERSION = "6.3.0"
BACKEND_VERSION = "3.3.0"
CONTRACT = "sc-library-python-provenance-citation-evidence-graph/1.0"
READINESS_CONTRACT = "sc-library-python-provenance-citation-evidence-graph-readiness/1.0"
PROVENANCE_CONTRACT = "sc-library-record-provenance/1.0"
EVIDENCE_GRAPH_CONTRACT = "sc-library-evidence-graph/1.0"
CITATION_ENVELOPE_CONTRACT = "sc-library-citation-envelope/1.0"


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _fp(value: Any) -> str:
    return sha256(_canon(value).encode("utf-8")).hexdigest()


def guardrails() -> dict[str, bool]:
    return {
        "python_is_provenance_authority": True,
        "python_is_citation_authority": True,
        "python_is_evidence_graph_authority": True,
        "wordpress_php_is_provenance_authority": False,
        "wordpress_php_is_citation_authority": False,
        "wordpress_php_is_evidence_graph_authority": False,
        "citation_confidence_is_truth_probability": False,
        "graph_relationship_implies_causality": False,
        "unresolved_references_are_preserved": True,
        "citations_are_declared_or_imported_not_llm_inferred": True,
        "provenance_lineage_is_descriptive_not_truth_certification": True,
        "platform_core_bindings_are_descriptive": True,
        "automatic_platform_core_promotion": False,
    }


def contract() -> dict[str, Any]:
    basis = {
        "authority": "python-backend",
        "resources": ["record-provenance", "citations", "evidence-graph", "record-versions", "normalization-lineage", "core-bindings"],
        "guardrails": guardrails(),
    }
    return {
        "schema": CONTRACT,
        "service_id": "library-provenance-graph:" + _fp(basis)[:32],
        "service_fingerprint_sha256": _fp(basis),
        "library_version": LIBRARY_VERSION,
        "backend_version": BACKEND_VERSION,
        "state": "authoritative",
        "authority": "python-backend",
        "database": "postgresql",
        "wordpress": {"role": "presentation-and-api-client", "required": False, "authoritative": False},
        "components": {
            "citations": "citation_graph.library_citations",
            "evidence_relationships": "query.graph_neighborhood/library_edges",
            "record_versions": "library_record_versions",
            "normalization_lineage": "library_ingestion_normalization_runs",
            "platform_core_bindings": "citation_graph/core-bindings",
        },
        "guardrails": guardrails(),
    }


def _public_record_ids(record_ids: list[str]) -> set[str]:
    ids=sorted({str(x) for x in record_ids if x})
    if not ids: return set()
    pool=get_pool()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT record_id FROM library_records WHERE record_id=ANY(%s) AND visibility='public' AND publication_status='published'", (ids,))
        return {str(row["record_id"]) for row in cur.fetchall()}


def record_provenance(record_id: str, version_limit: int = 25) -> dict[str, Any]:
    record=get_record(record_id, include_body=False)
    if record is None: raise ValueError("public record not found")
    version_limit=max(1,min(100,int(version_limit)))
    pool=get_pool()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT revision,content_hash,observed_at,snapshot FROM library_record_versions WHERE record_id=%s ORDER BY revision DESC LIMIT %s", (record_id,version_limit))
        versions=[dict(x) for x in cur.fetchall()]
        cur.execute("SELECT normalization_id,request_hash,input_sha256,normalized_sha256,received_count,changed_count,unchanged_count,operations,metadata,created_at FROM library_ingestion_normalization_runs WHERE source_key=%s ORDER BY created_at DESC LIMIT 10", (record.get("source_key"),))
        normalization=[dict(x) for x in cur.fetchall()]
        cur.execute("SELECT event_id,request_hash,received_count,changed_count,duration_ms,created_at FROM library_ingest_events WHERE source_key=%s ORDER BY created_at DESC LIMIT 10", (record.get("source_key"),))
        ingest_events=[dict(x) for x in cur.fetchall()]
    basis={"record_id":record_id,"content_hash":record.get("content_hash"),"revision":record.get("revision"),"versions":[{"revision":x.get("revision"),"content_hash":x.get("content_hash")} for x in versions]}
    return {
        "schema": PROVENANCE_CONTRACT,
        "library_version": LIBRARY_VERSION,
        "backend_version": BACKEND_VERSION,
        "record": record,
        "lineage_fingerprint_sha256": _fp(basis),
        "record_versions": versions,
        "normalization_lineage": normalization,
        "ingest_events": ingest_events,
        "guardrails": guardrails(),
    }


def citations_for_record(record_id: str, direction: str = "both", limit: int = 100) -> dict[str, Any]:
    if get_record(record_id, include_body=False) is None: raise ValueError("public record not found")
    raw=list_citations(record_id,direction=direction,limit=limit)
    items=[dict(x) for x in raw.get("items") or []]
    ids=[]
    for item in items:
        ids.extend([str(item.get("citing_record_id") or ""),str(item.get("cited_record_id") or "")])
    public=_public_record_ids(ids)
    filtered=[]
    for item in items:
        citing=str(item.get("citing_record_id") or "")
        cited=str(item.get("cited_record_id") or "")
        if citing not in public: continue
        if cited and cited not in public: continue
        filtered.append(item)
    return {
        "schema": CITATION_ENVELOPE_CONTRACT,
        "library_version": LIBRARY_VERSION,
        "backend_version": BACKEND_VERSION,
        "record_id": record_id,
        "direction": direction if direction in {"incoming","outgoing","both"} else "both",
        "items": filtered,
        "count": len(filtered),
        "guardrails": guardrails(),
    }


def evidence_graph(record_id: str, depth: int = 2, limit: int = 250, include_core: bool = True) -> dict[str, Any]:
    if get_record(record_id, include_body=False) is None: raise ValueError("public record not found")
    depth=max(1,min(4,int(depth))); limit=max(1,min(1000,int(limit)))
    relationships=graph_neighborhood(record_id,limit)
    citations=citation_graph(record_id,depth=depth,limit=limit,include_core=include_core)
    nodes={}
    for node in list(relationships.get("nodes") or []) + list(citations.get("nodes") or []):
        rid=str(node.get("record_id") or "")
        if rid: nodes[rid]={**nodes.get(rid,{}),**dict(node)}
    public=_public_record_ids(list(nodes))
    nodes={rid:node for rid,node in nodes.items() if rid in public}
    edges=[]
    for edge in relationships.get("edges") or []:
        source=str(edge.get("source_record_id") or ""); target=str(edge.get("target_record_id") or "")
        if source in public and target in public:
            edges.append({"edge_family":"relationship","edge_id":f"relationship:{edge.get('edge_id')}",**dict(edge)})
    for edge in citations.get("edges") or []:
        source=str(edge.get("citing_record_id") or ""); target=str(edge.get("cited_record_id") or "")
        if source in public and (not target or target in public):
            edges.append({"edge_family":"citation","edge_id":f"citation:{edge.get('citation_id')}",**dict(edge)})
    basis={"root":record_id,"depth":depth,"node_ids":sorted(nodes),"edge_ids":sorted(str(x.get("edge_id")) for x in edges)}
    return {
        "schema": EVIDENCE_GRAPH_CONTRACT,
        "library_version": LIBRARY_VERSION,
        "backend_version": BACKEND_VERSION,
        "authority": "python-backend",
        "root_record_id": record_id,
        "depth": depth,
        "nodes": list(nodes.values()),
        "edges": edges[:limit],
        "node_count": len(nodes),
        "edge_count": min(len(edges),limit),
        "graph_fingerprint_sha256": _fp(basis),
        "edge_families": ["relationship","citation"],
        "platform_core_enrichment": include_core,
        "guardrails": guardrails(),
    }


def create_citation(payload: dict[str, Any]) -> dict[str, Any]:
    return upsert_citation(CitationCreateRequest.model_validate(payload))


def import_citations(record_id: str) -> dict[str, Any]:
    return import_record_metadata_citations(record_id)


def core_handoff(payload: dict[str, Any]) -> dict[str, Any]:
    return enqueue_core_scholarly_citation(CoreScholarlyCitationHandoffRequest.model_validate(payload))


def readiness() -> dict[str, Any]:
    citation=citation_readiness()
    counts={"citations":int(citation.get("citation_count") or 0),"edges":0,"record_versions":0,"normalization_runs":0}
    db_state="unavailable"
    try:
        pool=get_pool()
        with pool.connection() as conn, conn.cursor() as cur:
            for table,key in [("library_edges","edges"),("library_record_versions","record_versions"),("library_ingestion_normalization_runs","normalization_runs")]:
                cur.execute(f"SELECT count(*) AS n FROM {table}")
                counts[key]=int(cur.fetchone()["n"])
        db_state="ready"
    except Exception:
        pass
    return {
        "schema": READINESS_CONTRACT,
        "library_version": LIBRARY_VERSION,
        "backend_version": BACKEND_VERSION,
        "state": "ready" if db_state=="ready" else "degraded",
        "authority": "python-backend",
        "database": db_state,
        "wordpress_required": False,
        "counts": counts,
        "citation_runtime": citation,
        "guardrails": guardrails(),
    }


# --- SC-DISCOVERY-01 B4: public corpus citation read ---------------------------------------------------------------
CORPUS_CITATIONS_CONTRACT = "sc-library-corpus-citations/1.0"
CORPUS_PAGE_DEFAULT = 2000
CORPUS_PAGE_MAX = 5000
_PROVENANCE_KEYS = ("extractor", "section", "ordinal", "text_sha256", "resolved_by")


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def corpus_fingerprint(state: dict[str, Any], relation: str) -> str:
    """Changes whenever a public citation row or a citing record's revision changes."""
    return sha256(_canon({"relation": relation, **{k: state.get(k) for k in sorted(state)}}).encode()).hexdigest()


def corpus_citing_record(row: dict[str, Any]) -> dict[str, Any]:
    """Source identity, revision and licensing of a citing record, given once per page. Pure."""
    license_value = _json_value(row.get("record_license")) or _json_value(row.get("source_license"))
    return {
        "canonical_url": row.get("citing_url"), "source_key": row.get("source_key"),
        "revision": row.get("citing_revision"), "content_hash": str(row.get("citing_content_hash") or "").strip() or None,
        "field": row.get("field") or None, "series": row.get("series") or None,
        # As recorded on the record or its source; never inferred.
        "license": license_value, "license_recorded": license_value is not None,
    }


def corpus_citation_item(row: dict[str, Any]) -> dict[str, Any]:
    """One public citation with its provenance; the citing record's details are in the page's `citing_records`."""
    from sc_library_analysis.shared_references import reference_identity
    meta = _json_value(row.get("citation_metadata")) or {}
    cited = row.get("cited_record_id")
    return {
        "citation_id": row["citation_id"],
        "citation_key": str(row["citation_key"]).strip(),
        "relation_type": row["relation_type"],
        "citing_record_id": row["citing_record_id"],
        "cited": {
            "record_id": cited,
            # D4: a work outside the Library is identified, never presented as a Sustainable Catalyst work.
            "external_work": cited is None,
            "identifier_type": row["identifier_type"], "identifier_value": row["identifier_value"],
            "overlap_identity": reference_identity(row),
        },
        "resolution_status": row["resolution_status"],
        "provenance": {
            "extraction_method": row["extraction_method"], "confidence": row["confidence"],
            "locator": row.get("locator") or None,
            "updated_at": row["updated_at"].isoformat() if hasattr(row.get("updated_at"), "isoformat") else row.get("updated_at"),
            **{k: meta.get(k) for k in _PROVENANCE_KEYS if k in meta},
        },
    }


def corpus_citation_page(rows: list[dict[str, Any]], *, state: dict[str, Any], relation: str, after: int,
                         limit: int) -> dict[str, Any]:
    """Envelope for one page of the public corpus citation read. Pure."""
    items = [corpus_citation_item(r) for r in rows]
    more = len(items) == limit and bool(items) and items[-1]["citation_id"] < int(state.get("max_citation_id") or 0)
    return {
        "schema": CORPUS_CITATIONS_CONTRACT,
        "library_version": LIBRARY_VERSION, "backend_version": BACKEND_VERSION,
        "scope": {"visibility": "public", "publication_status": "published", "relation": relation,
                  "excluded": "rejected citations; rows whose cited Library record is not public and published"},
        "corpus": {"citations": state.get("citations"), "citing_records": state.get("citing_records"),
                   "fingerprint_sha256": corpus_fingerprint(state, relation)},
        "page": {"after": after, "limit": limit, "count": len(items),
                 "next_after": items[-1]["citation_id"] if more else None},
        "citing_records": {r["citing_record_id"]: corpus_citing_record(r) for r in rows},
        "items": items,
        "authority": "library_citations (ARCHITECTURE_DECISIONS SC-010)",
        "guardrails": {
            "public_published_records_only": True, "accepts_project_or_interest_parameters": False,
            "private_research_context_transmitted": False, "external_works_presented_as_library_works": False,
            "citation_implies_agreement": False, "license_inferred": False,
        },
    }


def corpus_citations(*, relation: str = "cites", after: int = 0, limit: int = CORPUS_PAGE_DEFAULT,
                     state: dict[str, Any] | None = None) -> dict[str, Any]:
    from .citation_graph import CORPUS_RELATIONS, corpus_citation_rows, corpus_citation_state
    if relation not in CORPUS_RELATIONS:
        raise ValueError(f"relation must be one of {sorted(CORPUS_RELATIONS)}")
    after = max(0, int(after)); limit = max(1, min(CORPUS_PAGE_MAX, int(limit)))
    state = state if state is not None else corpus_citation_state(relation)
    return corpus_citation_page(corpus_citation_rows(relation=relation, after=after, limit=limit),
                                state=state, relation=relation, after=after, limit=limit)
