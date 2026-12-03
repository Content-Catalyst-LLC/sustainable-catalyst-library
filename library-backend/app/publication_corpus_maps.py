from __future__ import annotations

from collections import defaultdict
from typing import Any
import hashlib
import json

from .db import get_pool
from .publication_knowledge_maps import _add_edge, _add_node, _as_list, _cosine, _topic_id
from sc_library_analysis.corpus_topic_maps import (  # database-independent analysis, SC-013
    _knowledge_terrain_analysis, _linked_visual_query_analysis, _multi_publication_analysis, _year,
)
from .evidence_weighted_overlays import build_evidence_weighted_overlays
from .evidence_synthesis import build_cross_publication_synthesis
from .research_graph_pathfinding import build_research_graph_manifest
from .scientific_document_intelligence import build_scientific_corpus_overlay
from .source_identity_resolution import build_source_identity_resolution
from .temporal_knowledge import build_temporal_knowledge_evolution
from .methodology_intelligence import build_methodology_intelligence
from .research_gap_novelty import build_research_gap_novelty
from .semantic import default_embedding_client
from .publication_embedding_maps import build_publication_embedding_map
from .settings import settings

CORPUS_KNOWLEDGE_MAP_CONTRACT = "sc-library-publication-corpus-knowledge-map/1.0"


def _eligible_records(
    cur: Any, *, source_key: str = "wordpress-main", object_type: str = "",
    record_ids: list[str] | tuple[str, ...] | None = None, max_publications: int = 250,
) -> tuple[dict[str, dict[str, Any]], int, str]:
    source_key = str(source_key or "").strip()
    object_type = str(object_type or "").strip()
    max_publications = max(1, min(1000, int(max_publications)))
    manifest_ids = list(dict.fromkeys(str(x).strip() for x in (record_ids or []) if str(x).strip()))[:1000]
    where = ["visibility='public'", "publication_status='published'"]
    params: list[Any] = []
    if source_key:
        where.append("source_key=%s")
        params.append(source_key)
    if manifest_ids:
        where.append("record_id=ANY(%s)")
        params.append(manifest_ids)
        selection_mode = "publication-library-manifest"
    else:
        # Safe backend fallback: generic wordpress-main calls analyze editorial
        # posts only. Pages, Foundation documents, support content, and other
        # indexed object types are not silently treated as publications.
        object_type = object_type or "post"
        where.append("object_type=%s")
        params.append(object_type)
        selection_mode = "wordpress-post-fallback"
    clause = " AND ".join(where)
    cur.execute(f"SELECT count(*) AS n FROM library_records WHERE {clause}", tuple(params))
    total = int(cur.fetchone()["n"])
    cur.execute(
        f"""
        SELECT record_id,source_key,title,canonical_url,object_type,content_hash,authors,topics,tags,identifiers,
               visibility,publication_status,published_at,indexed_at,metadata
          FROM library_records
         WHERE {clause}
         ORDER BY published_at DESC NULLS LAST,indexed_at DESC,record_id ASC
         LIMIT %s
        """,
        tuple(params + [max_publications]),
    )
    records: dict[str, dict[str, Any]] = {}
    for row in cur.fetchall():
        item = dict(row)
        records[str(item["record_id"])] = item
    return records, total, selection_mode











def build_publication_corpus_knowledge_map(
    *,
    source_key: str = "wordpress-main",
    object_type: str = "",
    record_ids: list[str] | tuple[str, ...] | None = None,
    include_citations: bool = True,
    include_semantic_similarity: bool = True,
    semantic_threshold: float = 0.72,
    max_publications: int = 250,
    max_topics_per_publication: int = 36,
) -> dict[str, Any]:
    semantic_threshold = max(0.0, min(1.0, float(semantic_threshold)))
    max_publications = max(1, min(1000, int(max_publications)))
    max_topics_per_publication = max(1, min(100, int(max_topics_per_publication)))

    pool = get_pool()
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str, bool], dict[str, Any]] = {}
    scientific_chunks_by_record: dict[str, list[dict[str, Any]]] = defaultdict(list)
    embedding_client = default_embedding_client()
    semantic_status = {
        "requested": bool(include_semantic_similarity),
        "available": False,
        "reason": "not-requested" if not include_semantic_similarity else "insufficient-current-embeddings",
        "message": "Semantic analysis was not requested." if not include_semantic_similarity else "Semantic similarity requires at least two current publication embeddings.",
        "threshold": semantic_threshold,
        "vector_count": 0,
        "current_embedding_count": 0,
        "missing_current_embedding_count": 0,
        "stale_embedding_count": 0,
        "embedding_job_counts": {},
        "provider_configured": bool(embedding_client.configured),
        "worker_enabled": bool(settings.embedding_worker_enabled),
        "model": embedding_client.model or None,
        "provider": embedding_client.provider or None,
    }

    with pool.connection() as conn, conn.cursor() as cur:
        records, total_eligible, selection_mode = _eligible_records(
            cur, source_key=source_key, object_type=object_type, record_ids=record_ids, max_publications=max_publications
        )
        if not records:
            return {
                "schema": CORPUS_KNOWLEDGE_MAP_CONTRACT,
                "scope": "corpus",
                "title": "Publication Corpus Knowledge Landscape",
                "analysis_kind": "publication-corpus-knowledge-landscape",
                "nodes": [],
                "edges": [],
                "metrics": {"node_count": 0, "edge_count": 0, "publication_count": 0, "topic_count": 0, "relationship_counts": {}},
                "corpus": {
                    "source_key": source_key or None,
                    "object_type": object_type or (None if selection_mode == "publication-library-manifest" else "post"),
                    "selection": selection_mode,
                    "requested_manifest_count": len(record_ids or []),
                    "eligible_publication_count": 0,
                    "analyzed_publication_count": 0,
                    "truncated": False,
                },
                "semantic_analysis": semantic_status,
        "publication_embedding_map": publication_embedding_map,
                "methodology_intelligence": build_methodology_intelligence([]),
                "research_gap_novelty": build_research_gap_novelty([]),
                "boundaries": {
                    "llm_inferred_edges": False,
                    "automatic_truth_promotion": False,
                    "semantic_edges_are_truth_claims": False,
                    "unresolved_citations_guessed": False,
                },
            }

        record_ids = list(records)
        semantic_status["missing_current_embedding_count"] = len(records)
        if include_semantic_similarity and len(records) < 2:
            semantic_status.update({
                "reason": "insufficient-publications",
                "message": f"Semantic Overlay requires at least two publications; this view contains {len(records)}.",
            })
        for rid, rec in records.items():
            _add_node(
                nodes, rid, "publication", str(rec.get("title") or rid),
                root=False, corpus_member=True, canonical_url=rec.get("canonical_url"),
                published_at=str(rec.get("published_at") or ""), object_type=rec.get("object_type"),
                source_key=rec.get("source_key"), source_content_hash=rec.get("content_hash"),
                authors=_as_list(rec.get("authors")),
            )

        if include_citations and len(record_ids) >= 2:
            cur.execute(
                """
                SELECT citation_id,citing_record_id,cited_record_id,relation_type,resolution_status,
                       identifier_type,identifier_value,locator,confidence
                  FROM library_citations
                 WHERE resolution_status='resolved'
                   AND cited_record_id IS NOT NULL
                   AND citing_record_id=ANY(%s)
                   AND cited_record_id=ANY(%s)
                 ORDER BY citation_id DESC
                """,
                (record_ids, record_ids),
            )
            for row in cur.fetchall():
                item = dict(row)
                _add_edge(
                    edges, str(item["citing_record_id"]), str(item["cited_record_id"]),
                    "explicit-citation", directed=True,
                    weight=max(0.05, float(item.get("confidence") or 1.0)),
                    relation_type=str(item.get("relation_type") or "cites"),
                    citation_id=item.get("citation_id"), locator=item.get("locator"),
                    analytical=False, truth_assertion=False,
                )

        cur.execute(
            """
            SELECT candidate_id,record_id,candidate_text,entity_type,confidence,source_locator,
                   source_chunk_ordinal,char_start,char_end,source_content_hash,reviewer
              FROM library_research_candidates
             WHERE record_id=ANY(%s)
               AND candidate_type='entity'
               AND entity_type='concept'
               AND review_state='accepted'
             ORDER BY record_id,confidence DESC,candidate_id ASC
            """,
            (record_ids,),
        )
        accepted_concepts = [dict(row) for row in cur.fetchall()]

        # v5.26.0: scientific-object intelligence consumes only source-grounded
        # structured metadata already stored by ingestion/parsing/OCR connectors.
        # Chunk text is used only to resolve explicit references such as Figure 2
        # or Table 1; pixel values and missing labels are never inferred here.
        cur.execute(
            """
            SELECT record_id,ordinal,heading,text,metadata
              FROM library_record_chunks
             WHERE record_id=ANY(%s)
             ORDER BY record_id,ordinal ASC
            """,
            (record_ids,),
        )
        for row in cur.fetchall():
            chunk = dict(row)
            scientific_chunks_by_record[str(chunk.get("record_id"))].append(chunk)

        per_record_topics: dict[str, list[str]] = defaultdict(list)
        for rid, rec in records.items():
            labels: list[tuple[str, str, float]] = []
            labels.extend((str(x), "record-topic", 1.0) for x in _as_list(rec.get("topics")))
            labels.extend((str(x), "record-tag", 0.75) for x in _as_list(rec.get("tags")))
            seen_labels: set[str] = set()
            for label, source_type, confidence in labels:
                norm = " ".join(label.strip().split())
                if not norm or norm.casefold() in seen_labels:
                    continue
                seen_labels.add(norm.casefold())
                tid = _topic_id(norm)
                _add_node(nodes, tid, "topic", norm, source_type=source_type, reviewed=True)
                _add_edge(
                    edges, rid, tid, "metadata-association", directed=False, weight=confidence,
                    evidence_count=1, source_type=source_type, analytical=False, truth_assertion=False,
                )
                per_record_topics[rid].append(tid)
                if len(seen_labels) >= max_topics_per_publication:
                    break

        chunk_topics: dict[tuple[str, int], list[str]] = defaultdict(list)
        per_record_concepts: dict[str, int] = defaultdict(int)
        for item in accepted_concepts:
            rid = str(item["record_id"])
            if rid not in records or per_record_concepts[rid] >= max_topics_per_publication:
                continue
            label = " ".join(str(item.get("candidate_text") or "").strip().split())
            if not label:
                continue
            tid = _topic_id(label)
            confidence = max(0.0, min(1.0, float(item.get("confidence") or 0.0)))
            _add_node(
                nodes, tid, "topic", label, source_type="accepted-concept", reviewed=True,
                confidence=confidence, source_locator=item.get("source_locator"),
                source_chunk_ordinal=item.get("source_chunk_ordinal"),
                source_content_hash=item.get("source_content_hash"), reviewed_by=item.get("reviewer"),
            )
            _add_edge(
                edges, rid, tid, "reviewed-concept-association", directed=False,
                weight=max(0.05, confidence), evidence_count=1,
                source_locator=item.get("source_locator"), analytical=False, truth_assertion=False,
            )
            per_record_topics[rid].append(tid)
            ordinal = item.get("source_chunk_ordinal")
            if ordinal is not None:
                chunk_topics[(rid, int(ordinal))].append(tid)
            per_record_concepts[rid] += 1

        # Measured topic proximity within a publication. The cap prevents quadratic
        # explosion on heavily tagged records while preserving the strongest local structure.
        for rid, tids in per_record_topics.items():
            unique = list(dict.fromkeys(tids))[:14]
            for i in range(len(unique)):
                for j in range(i + 1, len(unique)):
                    _add_edge(
                        edges, unique[i], unique[j], "publication-topic-cooccurrence", directed=False,
                        weight=1.0, evidence_count=1, publication_record_id=rid,
                        analytical=True, truth_assertion=False,
                    )

        # More specific concept proximity when two reviewed concepts occur in the same source chunk.
        for (rid, ordinal), tids in chunk_topics.items():
            unique = list(dict.fromkeys(tids))[:30]
            for i in range(len(unique)):
                for j in range(i + 1, len(unique)):
                    _add_edge(
                        edges, unique[i], unique[j], "source-span-cooccurrence", directed=False,
                        weight=1.0, evidence_count=1, publication_record_id=rid,
                        source_chunk_ordinal=ordinal, analytical=True, truth_assertion=False,
                    )

        if include_semantic_similarity and len(records) >= 2:
            cur.execute(
                """
                SELECT e.record_id,e.provider,e.model,e.dimensions,e.embedding,e.specification_fingerprint,e.representation_id
                  FROM library_record_embeddings e
                  JOIN library_records r ON r.record_id=e.record_id AND r.content_hash=e.content_hash
                 WHERE e.record_id=ANY(%s)
                 ORDER BY e.updated_at DESC
                """,
                (record_ids,),
            )
            vectors: dict[str, dict[str, Any]] = {}
            for row in cur.fetchall():
                item = dict(row)
                rid = str(item["record_id"])
                if rid not in vectors:
                    vectors[rid] = item
            current_count = len(vectors)
            semantic_status["vector_count"] = current_count
            semantic_status["current_embedding_count"] = current_count
            semantic_status["missing_current_embedding_count"] = max(0, len(records) - current_count)
            cur.execute(
                "SELECT count(*) AS n FROM library_record_embeddings WHERE record_id=ANY(%s)",
                (record_ids,),
            )
            total_embedding_rows = int(cur.fetchone()["n"])
            semantic_status["stale_embedding_count"] = max(0, total_embedding_rows - current_count)
            cur.execute(
                "SELECT status,count(*) AS n FROM library_embedding_jobs WHERE record_id=ANY(%s) GROUP BY status ORDER BY status",
                (record_ids,),
            )
            semantic_status["embedding_job_counts"] = {str(row["status"]): int(row["n"]) for row in cur.fetchall()}
            if current_count >= 2:
                semantic_status.update({
                    "available": True,
                    "reason": "current-record-embeddings",
                    "message": f"Semantic Overlay is ready with {current_count} current publication embeddings.",
                    "provider": next(iter(vectors.values())).get("provider"),
                    "model": next(iter(vectors.values())).get("model"),
                })
            else:
                jobs = semantic_status["embedding_job_counts"]
                active_jobs = sum(int(jobs.get(key, 0)) for key in ("pending", "running", "retry_wait"))
                if not embedding_client.configured:
                    semantic_status.update({
                        "reason": "embedding-provider-not-configured",
                        "message": f"Semantic Overlay is unavailable: {current_count} current publication embeddings are available and the embedding provider is not configured.",
                    })
                elif active_jobs > 0:
                    semantic_status.update({
                        "reason": "embedding-jobs-pending",
                        "message": f"Semantic Overlay is waiting for embedding work: {current_count} current embeddings are available and {active_jobs} embedding jobs are pending or retrying.",
                    })
                elif semantic_status["stale_embedding_count"] > 0:
                    semantic_status.update({
                        "reason": "stale-embeddings-require-refresh",
                        "message": f"Semantic Overlay is unavailable: {current_count} current embeddings are available and {semantic_status['stale_embedding_count']} stored embeddings are stale for the current publication content hashes.",
                    })
                else:
                    semantic_status.update({
                        "reason": "insufficient-current-embeddings",
                        "message": f"Semantic Overlay is unavailable: {current_count} current publication embeddings are available; at least 2 are required.",
                    })
            if len(vectors) >= 2:
                ids = list(vectors)
                for i in range(len(ids)):
                    for j in range(i + 1, len(ids)):
                        a, b = vectors[ids[i]], vectors[ids[j]]
                        if (a.get("provider") != b.get("provider") or a.get("model") != b.get("model") or a.get("dimensions") != b.get("dimensions") or a.get("specification_fingerprint") != b.get("specification_fingerprint")):
                            continue
                        score = _cosine(list(a.get("embedding") or []), list(b.get("embedding") or []))
                        if score >= semantic_threshold:
                            _add_edge(
                                edges, ids[i], ids[j], "embedding-cosine-similarity", directed=False,
                                weight=score, similarity=round(score, 6), analytical=True,
                                truth_assertion=False, provider=a.get("provider"), model=a.get("model"),
                                specification_fingerprint=a.get("specification_fingerprint"),
                                source_representation_id=a.get("representation_id"), target_representation_id=b.get("representation_id"),
                            )

    # v5.23.0: reviewed findings/claims become source-bound analytical overlay nodes.
    # Relationship bases: reviewed-finding-evidence, reviewed-claim-evidence,
    # reviewed-explicit-support, reviewed-explicit-contradiction.
    # Visual weight is traceability, never truth confidence. Contradiction/support
    # edges appear only when an accepted candidate explicitly encodes a reviewed target.
    research_overlays = build_evidence_weighted_overlays(records)
    for item in research_overlays.get("items") or []:
        nid=str(item.get("id") or "")
        rid=str(item.get("record_id") or "")
        if not nid or rid not in records:
            continue
        _add_node(nodes,nid,str(item.get("kind") or "research-object"),str(item.get("label") or nid),
                  record_id=rid, reviewed=True, candidate_id=item.get("candidate_id"),
                  candidate_confidence=item.get("candidate_confidence"),
                  evidence_traceability_weight=item.get("evidence_traceability_weight"),
                  source_locator=item.get("source_locator"), source_hash_current=item.get("source_hash_current"),
                  core_operation=item.get("core_operation"), core_outbox_event_id=item.get("core_outbox_event_id"),
                  truth_determined=False)
        _add_edge(edges,rid,nid,f"reviewed-{item.get('kind')}-evidence",directed=False,
                  weight=max(.05,float(item.get("evidence_traceability_weight") or 0.0)),
                  evidence_count=1, analytical=False, truth_assertion=False, source_locator=item.get("source_locator"))
    for rel in research_overlays.get("relations") or []:
        _add_edge(edges,str(rel.get("source")),str(rel.get("target")),str(rel.get("relationship_basis")),directed=False,
                  weight=max(.05,float(rel.get("weight") or 0.0)), evidence_count=1, analytical=True,
                  truth_assertion=False, explicit_reviewed_relation=True)

    # v5.24.0: cross-publication synthesis stays descriptive in the Library.
    # Hypotheses are visualized only when accepted reviewed candidates carry
    # explicit hypothesis metadata; competition is never inferred from topology.
    evidence_synthesis = build_cross_publication_synthesis(research_overlays, records)
    for hypothesis in evidence_synthesis.get("hypotheses") or []:
        hid = str(hypothesis.get("id") or "")
        if not hid:
            continue
        _add_node(
            nodes, hid, "hypothesis", str(hypothesis.get("label") or hid),
            hypothesis_key=hypothesis.get("hypothesis_key"),
            competing_set=hypothesis.get("competing_set"),
            member_count=len(hypothesis.get("member_ids") or []),
            publication_count=len(hypothesis.get("publication_record_ids") or []),
            explicit_metadata_only=True, truth_determined=False,
        )
    for rel in evidence_synthesis.get("hypothesis_membership_edges") or []:
        _add_edge(
            edges, str(rel.get("source")), str(rel.get("target")),
            "explicit-hypothesis-membership", directed=False,
            weight=max(.05, float(rel.get("weight") or 0.0)), evidence_count=1,
            analytical=True, truth_assertion=False, causal_assertion=False,
            explicitly_encoded=True, stance=rel.get("stance"),
        )

    # v5.26.0: add source-grounded figures/charts/tables/equations/captions,
    # appendices, supplements, datasets and exact in-text cross-references.
    # These are documentary objects, not claims, and never promote truth.
    scientific_document_intelligence = build_scientific_corpus_overlay(records, scientific_chunks_by_record)
    scientific_overlay = scientific_document_intelligence.get("graph_overlay") or {}
    for node in scientific_overlay.get("nodes") or []:
        if not isinstance(node, dict) or not node.get("id"):
            continue
        nid = str(node.get("id"))
        kind = str(node.get("kind") or "scientific-object")
        label = str(node.get("label") or nid)
        extras = {k: v for k, v in node.items() if k not in {"id", "kind", "label"}}
        _add_node(nodes, nid, kind, label, **extras)
    for rel in scientific_overlay.get("edges") or []:
        if not isinstance(rel, dict) or not rel.get("source") or not rel.get("target"):
            continue
        _add_edge(
            edges, str(rel.get("source")), str(rel.get("target")),
            str(rel.get("relationship_basis") or "contains-scientific-object"),
            directed=bool(rel.get("directed", True)),
            weight=max(.05, float(rel.get("weight") or 1.0)),
            evidence_count=1, analytical=False, truth_assertion=False,
            provenance=rel.get("provenance") or {},
        )

    # v5.27.0: canonical source identity, duplicate/version-family detection and
    # strong-identifier entity resolution remain non-destructive. Exact DOI/content/URL
    # or source-scoped persistent identifiers may cluster records; bibliographic
    # title/author/year matches remain review candidates only.
    source_identity_resolution = build_source_identity_resolution(records.values())
    source_identity_overlay = source_identity_resolution.get("graph_overlay") or {}
    for node in source_identity_overlay.get("nodes") or []:
        if not isinstance(node, dict) or not node.get("id"):
            continue
        nid = str(node.get("id"))
        kind = str(node.get("kind") or "source-identity")
        label = str(node.get("label") or nid)
        extras = {k: v for k, v in node.items() if k not in {"id", "kind", "label"}}
        _add_node(nodes, nid, kind, label, **extras)
    for rel in source_identity_overlay.get("edges") or []:
        if not isinstance(rel, dict) or not rel.get("source") or not rel.get("target"):
            continue
        basis = str(rel.get("relationship_basis") or "member-of-source-identity")
        _add_edge(
            edges, str(rel.get("source")), str(rel.get("target")), basis,
            directed=bool(rel.get("directed", True)),
            weight=max(.05, float(rel.get("weight") or 1.0)), evidence_count=1,
            analytical=bool(rel.get("analytical", False)), truth_assertion=False,
            provenance=rel.get("provenance") or {},
            identity_assertion=rel.get("identity_assertion"),
            requires_review=bool(rel.get("requires_review", False)),
        )

    # v5.30.0: methodology intelligence structures only explicitly reported
    # study-method fields. Reporting coverage is documentary completeness, never
    # a quality score, and methodology nodes are not default evidence-path edges.
    methodology_intelligence = build_methodology_intelligence(records.values())
    methodology_overlay = methodology_intelligence.get("graph_overlay") or {}
    for node in methodology_overlay.get("nodes") or []:
        if not isinstance(node, dict) or not node.get("id"):
            continue
        nid = str(node.get("id"))
        kind = str(node.get("kind") or "methodology-profile")
        label = str(node.get("label") or nid)
        extras = {k: v for k, v in node.items() if k not in {"id", "kind", "label"}}
        _add_node(nodes, nid, kind, label, **extras)
    for rel in methodology_overlay.get("edges") or []:
        if not isinstance(rel, dict) or not rel.get("source") or not rel.get("target"):
            continue
        _add_edge(
            edges, str(rel.get("source")), str(rel.get("target")),
            str(rel.get("relationship_basis") or "describes-methodology"),
            directed=bool(rel.get("directed", True)),
            weight=max(.05, float(rel.get("weight") or 1.0)), evidence_count=1,
            analytical=False, truth_assertion=False, causal_assertion=False,
            provenance=rel.get("provenance") or {}, default_evidence_path=False,
        )

    # v5.31.0: candidate research gaps and novelty-discovery signals are
    # corpus-scoped analytical leads only. They never establish global absence
    # or scholarly novelty, and they are excluded from default evidence paths.
    research_gap_novelty = build_research_gap_novelty(
        records.values(), nodes=list(nodes.values()), edges=list(edges.values()),
        methodology_intelligence=methodology_intelligence,
    )
    gap_overlay = research_gap_novelty.get("graph_overlay") or {}
    for node in gap_overlay.get("nodes") or []:
        if not isinstance(node, dict) or not node.get("id"):
            continue
        nid = str(node.get("id"))
        kind = str(node.get("kind") or "research-gap-candidate")
        label = str(node.get("label") or nid)
        extras = {k: v for k, v in node.items() if k not in {"id", "kind", "label"}}
        _add_node(nodes, nid, kind, label, **extras)
    for rel in gap_overlay.get("edges") or []:
        if not isinstance(rel, dict) or not rel.get("source") or not rel.get("target"):
            continue
        _add_edge(
            edges, str(rel.get("source")), str(rel.get("target")),
            str(rel.get("relationship_basis") or "research-gap-signal"),
            directed=bool(rel.get("directed", True)),
            weight=max(.05, float(rel.get("weight") or 1.0)), evidence_count=0,
            analytical=True, truth_assertion=False, causal_assertion=False,
            default_evidence_path=False, requires_review=True,
        )

    edge_items = list(edges.values())
    degree: dict[str, float] = defaultdict(float)
    citations: dict[str, int] = defaultdict(int)
    semantic_links: dict[str, int] = defaultdict(int)
    topic_publications: dict[str, set[str]] = defaultdict(set)
    for edge in edge_items:
        source, target = str(edge["source"]), str(edge["target"])
        weight = float(edge.get("weight") or 1.0)
        degree[source] += weight
        degree[target] += weight
        if edge.get("relationship_basis") == "explicit-citation":
            citations[source] += 1
            citations[target] += 1
        if edge.get("relationship_basis") == "embedding-cosine-similarity":
            semantic_links[source] += 1
            semantic_links[target] += 1
        if edge.get("relationship_basis") in {"metadata-association", "reviewed-concept-association"}:
            if source.startswith("topic:") and target in records:
                topic_publications[source].add(target)
            elif target.startswith("topic:") and source in records:
                topic_publications[target].add(source)

    for node_id, node in nodes.items():
        node["metrics"] = {
            "weighted_degree": round(degree.get(node_id, 0.0), 6),
            "citation_links": citations.get(node_id, 0),
            "semantic_links": semantic_links.get(node_id, 0),
            "publication_count": len(topic_publications.get(node_id, set())) if node.get("kind") == "topic" else 0,
        }

    node_items = list(nodes.values())
    temporal_knowledge_evolution = build_temporal_knowledge_evolution(records.values(), nodes=node_items, edges=edge_items)
    publication_count = sum(1 for x in node_items if x.get("kind") == "publication")
    topic_count = sum(1 for x in node_items if x.get("kind") == "topic")
    relationship_counts: dict[str, int] = defaultdict(int)
    for edge in edge_items:
        relationship_counts[str(edge.get("relationship_basis") or "unknown")] += 1

    multi = _multi_publication_analysis(nodes, edge_items, records)
    terrain = _knowledge_terrain_analysis(nodes, records, multi)
    visual_query = _linked_visual_query_analysis(nodes, edge_items, records, multi)
    _refs = sorted([{"record_id": str(n.get("id") or ""), "content_hash": str(n.get("source_content_hash") or "")} for n in node_items if n.get("kind") == "publication"], key=lambda x: x["record_id"])
    _corpus_fingerprint = hashlib.sha256(json.dumps(_refs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    research_graph = build_research_graph_manifest({"nodes": node_items, "edges": edge_items})
    publication_embedding_map = build_publication_embedding_map(
        source_key=source_key, object_type=object_type, record_ids=list(records),
        similarity_threshold=semantic_threshold, neighbors_per_point=8, max_edges=1200,
        max_publications=max_publications,
    )

    return {
        "schema": CORPUS_KNOWLEDGE_MAP_CONTRACT,
        "scope": "corpus",
        "title": "Publication Corpus Knowledge Landscape",
        "analysis_kind": "publication-corpus-knowledge-landscape",
        "nodes": node_items,
        "edges": edge_items,
        "metrics": {
            "node_count": len(node_items),
            "edge_count": len(edge_items),
            "publication_count": publication_count,
            "topic_count": topic_count,
            "relationship_counts": dict(sorted(relationship_counts.items())),
        },
        "corpus": {
            "source_key": source_key or None,
            "object_type": object_type or (None if selection_mode == "publication-library-manifest" else "post"),
            "selection": selection_mode,
            "requested_manifest_count": len(record_ids or []),
            "eligible_publication_count": total_eligible,
            "analyzed_publication_count": publication_count,
            "truncated": total_eligible > publication_count,
            "max_publications": max_publications,
        },
        "semantic_analysis": semantic_status,
        "multi_publication_analysis": multi,
        "topic_regions": multi["topic_regions"],
        "publication_relationships": multi["publication_relationships"],
        "temporal_dynamics": multi["temporal_dynamics"],
        "bridge_nodes": multi["bridge_nodes"],
        "linked_views": multi["linked_views"],
        "analytical_dimensions": multi["analytical_dimensions"],
        "knowledge_terrain_4d": terrain,
        "visual_query": visual_query,
        "research_overlays": research_overlays,
        "evidence_synthesis": evidence_synthesis,
        "scientific_document_intelligence": scientific_document_intelligence,
        "source_identity_resolution": source_identity_resolution,
        "temporal_knowledge_evolution": temporal_knowledge_evolution,
        "methodology_intelligence": methodology_intelligence,
        "research_gap_novelty": research_gap_novelty,
        "research_graph": research_graph,
        "reproducibility": {
            "schema": "sc-library-visual-corpus-reproducibility/1.0",
            "corpus_fingerprint_sha256": _corpus_fingerprint,
            "publication_source_hashes": _refs,
            "deterministic_layout": True,
            "portable_visual_session_ready": True,
            "workspace_handoff_package_ready": True,
        },
        "views": [
            {"key": "knowledge-landscape", "label": "Knowledge Landscape", "purpose": "Cross-publication topic and publication relationship field"},
            {"key": "knowledge-terrain-4d", "label": "4D Knowledge Terrain", "purpose": "Spatial-temporal analytical terrain with selectable elevation metrics and time playback"},
            {"key": "topic-graph", "label": "Topic Graph", "purpose": "Measured topic co-occurrence across the publication corpus"},
            {"key": "citation-overlay", "label": "Citation Overlay", "purpose": "Explicit citation structure within the selected corpus"},
            {"key": "semantic-overlay", "label": "Semantic Overlay", "purpose": "Publication similarity from current stored embeddings only"},
            {"key": "semantic-embedding-map", "label": "Embedding Map", "purpose": "Deterministic 2D projection of same-specification current publication representations with traceable semantic neighborhoods"},
            {"key": "relationship-matrix", "label": "Relationship Matrix", "purpose": "Pairwise analytical relationship inspection"},
            {"key": "topic-regions", "label": "Topic Regions", "purpose": "Corpus-scale topic regions from repeated measured co-occurrence"},
            {"key": "temporal-dynamics", "label": "Temporal Dynamics", "purpose": "Publication and topic evolution through time"},
            {"key": "findings-claims", "label": "Findings & Claims", "purpose": "Accepted source-bound findings and claims over the publication corpus"},
            {"key": "contradiction-overlay", "label": "Contradiction Overlay", "purpose": "Only explicitly reviewed contradiction/support relations between accepted research objects"},
            {"key": "evidence-synthesis", "label": "Evidence Synthesis", "purpose": "Cross-publication support/contradiction structures and argument paths from accepted reviewed objects"},
            {"key": "competing-hypotheses", "label": "Competing Hypotheses", "purpose": "Explicitly authored hypothesis sets only; no hypothesis or competition inference"},
            {"key": "evidence-paths", "label": "Evidence Paths", "purpose": "Deterministic source-grounded graph paths between selected research objects; analytical relationships are opt-in"},
            {"key": "scientific-objects", "label": "Scientific Objects", "purpose": "Source-grounded figures, charts, tables, equations, captions, appendices, supplements and datasets with exact document references"},
            {"key": "source-identity", "label": "Source Identity", "purpose": "Canonical source clusters, duplicate/version-family diagnostics, and strong-identifier author/institution/dataset resolution without destructive merges"},
            {"key": "temporal-evolution", "label": "Temporal Evolution", "purpose": "Explicit publication/version/status-event chronology with historical-availability and retrospective-status snapshots"},
            {"key": "methodology-intelligence", "label": "Methodology Intelligence", "purpose": "Source-grounded study design, population, sample, methods, uncertainty, limitations and reproducibility reporting without automatic quality scoring"},
            {"key": "research-gap-novelty", "label": "Research Gaps & Novelty", "purpose": "Corpus-scoped candidate gaps and novelty-discovery leads with explicit caveats and external-verification requirements"},
            {"key": "literature-review", "label": "Literature Review", "purpose": "Reproducible protocol, human screening decisions, extraction lineage, review flow and deterministic review-state snapshots"},
            {"key": "living-evidence", "label": "Living Evidence", "purpose": "Compare immutable literature-review snapshots, inspect explicit source/review changes, and surface human-reviewed update candidates over time"},
            {"key": "native-graph-query", "label": "Native Graph Query", "purpose": "High-performance structural graph exploration using Rust for neighborhoods, reachability, components, induced subgraphs and descriptive graph statistics"},
            {"key": "research-corpus-builder", "label": "Research Corpus Builder", "purpose": "Create deterministic publication corpora and exportable research datasets with explicit selection criteria, manifests and row-level provenance"},
            {"key": "unified-runtime-contract", "label": "Unified Research Runtime", "purpose": "Discover, route and execute governed Python, Go and Rust research workloads through one explicit runtime contract"},
            {"key": "runtime-execution-lineage", "label": "Execution Lineage", "purpose": "Capture replayable runtime execution records, environment fingerprints, parent-child lineage and explicit reproducibility verification across compatible runtimes"},
        ],
        "renderer_profile": {
            "family": "scientific-publication-corpus-landscape",
            "renderer_neutral": True,
            "preferred_runtime": "interactive-svg-canvas-webgl-capable",
            "layout": "force-directed-multilayer-with-regions-and-time",
            "node_channels": ["kind", "weighted_degree", "publication_count", "source_type"],
            "edge_channels": ["relationship_basis", "weight", "directed", "evidence_count"],
            "interactions": ["zoom", "pan", "select", "filter", "focus", "inspect-source", "toggle-layer", "drill-to-publication", "cluster-focus", "time-filter", "linked-view-selection", "relationship-matrix-inspection", "orbit-terrain", "select-elevation-metric", "play-time", "scrub-time", "visual-query", "cross-filter", "cross-highlight", "isolate-selection", "matrix-cell-select", "terrain-peak-select", "region-select", "embedding-map-select", "semantic-neighborhood-inspect", "portable-query-state", "research-graph-query", "evidence-pathfind", "highlight-path", "inspect-scientific-object", "trace-document-reference", "inspect-source-identity", "review-duplicate-candidate", "inspect-entity-identity", "inspect-temporal-event", "snapshot-as-of-date", "compare-temporal-snapshots", "switch-temporal-lens", "inspect-methodology-profile", "compare-methodologies", "filter-study-design", "inspect-gap-candidate", "inspect-novelty-candidate", "filter-gap-kind", "inspect-review-protocol", "inspect-screening-decision", "compare-review-snapshots", "inspect-living-update-candidate", "compare-living-review-snapshots", "inspect-explicit-change-event", "native-neighborhood-query", "native-reachability-query", "native-component-analysis", "native-subgraph-extraction", "native-structural-stats", "build-research-corpus", "inspect-corpus-manifest", "export-corpus-dataset", "inspect-row-provenance", "inspect-runtime-environment", "inspect-execution-lineage", "verify-runtime-replay", "compare-runtime-output"],
            "core_visual_runtime_targets": [
                "/v1/visual-runtime/unified",
                "/v1/visual-runtime/grammar",
                "/v1/visual-runtime/linked-views",
                "/v1/visual-runtime/query",
                "/v1/visualization",
            ],
        },
        "provenance": {
            "source_product": "knowledge-library",
            "corpus_source": source_key or "all-public-library-sources",
            "relationship_methods": [
                "explicit-citation",
                "record-metadata-association",
                "human-reviewed-concept-association",
                "publication-topic-cooccurrence",
                "source-span-cooccurrence",
                "stored-embedding-cosine-similarity-if-available",
                "same-specification-publication-embedding-map",
                "deterministic-centered-pca-projection",
                "cross-publication-topic-jaccard",
                "deterministic-topic-regions",
                "living-review-snapshot-comparison",
                "explicit-source-change-event-lineage",
                "publication-time-binning",
                "deterministic-4d-knowledge-terrain",
                "linked-view-deterministic-crossfilter",
                "accepted-finding-claim-overlay",
                "explicit-reviewed-support-contradiction-overlay",
                "cross-publication-reviewed-evidence-synthesis",
                "explicit-hypothesis-membership-only",
                "structured-scientific-object-extraction",
                "explicit-scientific-cross-reference",
                "deterministic-source-identity-normalization",
                "exact-identifier-entity-resolution",
                "non-destructive-duplicate-candidate-detection",
                "explicit-structured-methodology-extraction",
                "descriptive-methodology-comparison",
                "reproducible-review-protocol-and-screening-lineage",
            ],
            "governed_visual_reasoning_authority": "platform-core",
        },
        "boundaries": {
            "llm_inferred_edges": False,
            "automatic_truth_promotion": False,
            "semantic_edges_are_truth_claims": False,
            "unresolved_citations_guessed": False,
            "human_review_required_for_extracted_concepts": True,
            "corpus_is_live_library_records": True,
            "publication_library_manifest_applied": selection_mode == "publication-library-manifest",
            "non_publication_wordpress_types_excluded": True,
            "visual_query_selection_is_research_conclusion": False,
            "finding_claim_overlays_are_accepted_candidates_only": True,
            "overlay_weight_is_truth_score": False,
            "contradiction_requires_explicit_reviewed_relation": True,
            "consensus_inferred": False,
            "hypotheses_inferred": False,
            "competing_hypotheses_require_explicit_metadata": True,
            "evidence_balance_is_truth_score": False,
            "durable_cross_study_synthesis_authority": "platform-core",
            "scientific_values_inferred_from_pixels": False,
            "scientific_object_presence_is_claim_truth": False,
            "ocr_text_automatically_verified": False,
            "automatic_source_record_merge": False,
            "automatic_duplicate_record_deletion": False,
            "title_only_source_identity_merge": False,
            "author_name_only_cross_source_merge": False,
            "source_identity_is_evidence_truth": False,
            "method_reporting_coverage_is_quality_score": False,
            "methodology_profile_determines_truth": False,
            "methodology_profile_proves_causality": False,
            "gap_signal_proves_global_absence": False,
            "native_graph_connectivity_implies_evidence_support": False,
            "native_graph_connectivity_implies_causality": False,
            "native_graph_component_implies_consensus": False,
            "native_graph_degree_is_quality_score": False,
            "native_graph_analytical_relationships_are_opt_in": True,
            "novelty_candidate_is_novelty_claim": False,
            "automatic_risk_of_bias_judgment": False,
            "missing_method_metadata_means_method_not_used": False,
            "review_membership_determines_truth": False,
            "review_flow_implies_prisma_compliance": False,
            "automatic_review_screening": False,
            "automatic_review_meta_analysis": False,
        },
    }
