"""SC-DISCOVERY-01 R3-B: the Research Library explorer's "Related" results from the shared engine.

The explorer route ``/v1/records/{record_id}/related`` keeps its contract (``sc-library-related/1.0``,
catalogue record fields, identifiers and canonical URLs from the catalogue). With ``engine=shared``
the *ranking* comes from the one SC-DISCOVERY-01 scoring core (``publication_recommendations``) and
each result carries its evidence, kept in three classes that are never merged:

  * ``documented``      a recorded relationship in ``library_edges`` (relation + provenance);
  * ``classification``  the Library's own editorial taxonomy (same series, same research field);
  * ``inferred``        computed similarity (shared tags, similar subject matter).

Only ``documented`` evidence describes an established relationship. Everything else is a suggestion
and is labelled as such. Seeds the shared engine does not rank (pages, foundation documents, unknown
records) and seeds with no qualifying candidates use the legacy ranking unchanged, so the explorer
never loses results it had; ``engine`` in the response says which ranking produced the list.

No new index, store or engine: this module only maps the shared core's output onto the explorer
contract, with two bounded queries (catalogue rows for the chosen ids, edges between seed and them).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from . import publication_recommendations as pr

SCHEMA = "sc-library-related/1.0"
ENGINES = ("legacy", "shared")
EVIDENCE_CLASS = {
    "shared_tags": "inferred",
    "similar_text": "inferred",
    "same_series": "classification",
    "same_field": "classification",
}
# Fields the legacy explorer results carry; the shared results keep exactly these from the catalogue.
ROW_FIELDS = ("record_id", "object_type", "title", "canonical_url", "abstract", "source_key",
              "published_at", "source_updated_at", "topics", "tags")
MAX_RELATIONSHIPS = 3

LoadRows = Callable[[list[str]], Mapping[str, dict[str, Any]]]
LoadEdges = Callable[[str, list[str]], Iterable[dict[str, Any]]]


def documented(seed_id: str, edges: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Recorded relationships between the seed and each other record, as plain facts."""
    out: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        src, dst = str(edge.get("source_record_id") or ""), str(edge.get("target_record_id") or "")
        relation = pr.clean_text(edge.get("relation"))[:100]
        if not relation or seed_id not in (src, dst) or src == dst:
            continue
        other = dst if src == seed_id else src
        directed = bool(edge.get("directed", True))
        provenance = edge.get("provenance") if isinstance(edge.get("provenance"), dict) else {}
        item = {
            "relation": relation,
            "direction": ("outgoing" if src == seed_id else "incoming") if directed else "undirected",
        }
        source = pr.clean_text(provenance.get("source") or provenance.get("source_key"))[:120]
        if source:
            item["provenance_source"] = source
        bucket = out.setdefault(other, [])
        if item not in bucket and len(bucket) < MAX_RELATIONSHIPS:
            bucket.append(item)
    return out


def shared_related(index: pr.RecommendationIndex, record_id: str, limit: int,
                   load_rows: LoadRows, load_edges: LoadEdges) -> dict[str, Any] | None:
    """The explorer payload ranked by the shared engine, or None when the caller should use legacy."""
    result = pr.related(index, record_id, limit)
    if result["state"] != "ok":
        return None  # not a seed type, not eligible, or nothing qualifying: legacy keeps the results it had
    ids = [r["record_id"] for r in result["results"]]
    rows = load_rows(ids)  # public catalogue rows only; anything no longer public is dropped
    relations = documented(record_id, load_edges(record_id, ids)) if ids else {}
    seen_urls: set[str] = set()
    results: list[dict[str, Any]] = []
    for item in result["results"]:
        row = rows.get(item["record_id"])
        if not row or not row.get("canonical_url") or row["canonical_url"] in seen_urls:
            continue
        seen_urls.add(row["canonical_url"])
        reasons = [dict(r, evidence=EVIDENCE_CLASS[r["code"]]) for r in item["reasons"] if r.get("code") in EVIDENCE_CLASS]
        rels = relations.get(item["record_id"], [])
        evidence = (["documented"] if rels else []) + sorted({r["evidence"] for r in reasons}, key=["classification", "inferred"].index)
        out = {field: row.get(field) for field in ROW_FIELDS}
        out.update({
            "rank": len(results) + 1,
            "score": item["score"],
            "reasons": reasons,
            "relationships": rels,
            "evidence": evidence,
        })
        if "resource_type" in item:
            out["resource_type"] = item["resource_type"]
            out["resource_label"] = item["resource_label"]
        results.append(out)
    if not results:
        return None
    return {
        "schema": SCHEMA,
        "record_id": record_id,
        "engine": "shared",
        "scoring_version": result["scoring_version"],
        "personalized": False,
        "results": results,
    }


# ---------------------------------------------------------------------------
# Database access (two bounded queries; the shared index itself is in memory)
# ---------------------------------------------------------------------------

def db_rows(ids: list[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    from .db import get_pool
    from .query import _public_clause

    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT {','.join(ROW_FIELDS)} FROM library_records WHERE record_id = ANY(%s) AND {_public_clause('library_records')}",
            (ids,),
        )
        return {row["record_id"]: dict(row) for row in cur.fetchall()}


def db_edges(seed_id: str, ids: list[str]) -> list[dict[str, Any]]:
    from .db import get_pool

    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT source_record_id,target_record_id,relation,directed,provenance FROM library_edges
               WHERE (source_record_id=%s AND target_record_id = ANY(%s)) OR (target_record_id=%s AND source_record_id = ANY(%s))""",
            (seed_id, ids, seed_id, ids),
        )
        return list(cur.fetchall())


def related_payload(record_id: str, limit: int, engine: str, legacy: Callable[[str, int], list[dict[str, Any]]]) -> dict[str, Any]:
    """Route body. ``legacy`` is the existing ranking; it stays the default and the fallback."""
    base = {"schema": SCHEMA, "record_id": record_id}
    if engine == "shared":
        try:
            payload = shared_related(pr.current_index(), record_id, min(limit, pr.MAX_LIMIT), db_rows, db_edges)
        except Exception:  # index or database trouble: the legacy ranking answers instead
            payload = None
        if payload is not None:
            return payload
        return base | {"results": legacy(record_id, limit), "engine": "legacy"}
    return base | {"results": legacy(record_id, limit)}  # default: byte-identical to the existing route
