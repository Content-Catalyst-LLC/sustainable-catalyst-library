from __future__ import annotations

import sys
import types

from fastapi.testclient import TestClient

if "psycopg" not in sys.modules:
    psycopg = types.ModuleType("psycopg"); psycopg.__path__ = []
    rows = types.ModuleType("psycopg.rows"); rows.dict_row = object()
    types_pkg = types.ModuleType("psycopg.types"); types_pkg.__path__ = []
    json_pkg = types.ModuleType("psycopg.types.json")
    class Jsonb:
        def __init__(self, value): self.value = value
    json_pkg.Jsonb = Jsonb
    pool_pkg = types.ModuleType("psycopg_pool")
    class ConnectionPool:
        pass
    pool_pkg.ConnectionPool = ConnectionPool
    sys.modules.update({
        "psycopg": psycopg,
        "psycopg.rows": rows,
        "psycopg.types": types_pkg,
        "psycopg.types.json": json_pkg,
        "psycopg_pool": pool_pkg,
    })
"""SC-DISCOVERY-01 B4: public corpus citation read on the existing citation API (SC-010)."""
import datetime as dt

from app import citation_graph, main, provenance_graph_service as pgs

STATE = {"citations": 3, "citing_records": 2, "citations_updated_at": dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc),
         "records_indexed_at": dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc), "max_citation_id": 30}


def row(cid, citing, cited=None, kind="doi", value="10.1000/x", license_=None, relation="cites"):
    return {"citation_id": cid, "citation_key": "k" * 64, "citing_record_id": citing, "cited_record_id": cited,
            "identifier_type": kind, "identifier_value": value, "relation_type": relation,
            "extraction_method": "parser", "confidence": 1.0, "locator": "references#1", "resolution_status": "unresolved",
            "citation_metadata": {"extractor": "b1", "section": "references", "ordinal": 1, "text_sha256": "a" * 64,
                                  "resolved_by": "doi", "page_url": "https://example.org/p", "hrefs": ["https://x"]},
            "updated_at": dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc), "citing_url": "https://example.org/p",
            "source_key": "wordpress-1", "citing_revision": 4, "citing_content_hash": "b" * 64,
            "record_license": license_, "source_license": None, "field": "Natural Science", "series": "Physics"}


ROWS = [row(10, "wordpress:1:post:1"), row(20, "wordpress:1:post:1", cited="wordpress:1:post:2", kind="url",
                                              value="https://example.org/q"),
        row(30, "wordpress:1:post:3", kind="url", value="https://www.Example.org/Path", license_={"id": "CC-BY-4.0"})]


def client(monkeypatch, rows=ROWS, state=STATE):
    seen = {}
    monkeypatch.setattr(citation_graph, "corpus_citation_state", lambda relation="cites": dict(state))

    def fake_rows(*, relation="cites", after=0, limit=2000):
        seen.update(relation=relation, after=after, limit=limit)
        return [r for r in rows if r["citation_id"] > after][:limit]
    monkeypatch.setattr(citation_graph, "corpus_citation_rows", fake_rows)
    return TestClient(main.app), seen


def test_corpus_read_needs_no_parameters_and_keeps_identity_license_provenance_revision(monkeypatch):
    c, seen = client(monkeypatch)
    r = c.get("/api/library/v1/citations")
    assert r.status_code == 200
    body = r.json()
    assert body["schema"] == "sc-library-corpus-citations/1.0" and body["page"]["count"] == 3
    assert seen == {"relation": "cites", "after": 0, "limit": 2000}
    first, resolved, licensed = body["items"]
    assert first["cited"]["external_work"] is True and resolved["cited"]["external_work"] is False
    recs = body["citing_records"]
    assert set(recs) == {"wordpress:1:post:1", "wordpress:1:post:3"}  # each citing record once per page
    one = recs[first["citing_record_id"]]
    assert one["revision"] == 4 and one["content_hash"] == "b" * 64 and one["canonical_url"] == "https://example.org/p"
    assert one["license"] is None and one["license_recorded"] is False  # never inferred
    lic = recs[licensed["citing_record_id"]]
    assert lic["license"] == {"id": "CC-BY-4.0"} and lic["license_recorded"] is True
    assert licensed["cited"]["overlap_identity"] == "url:example.org/Path"  # same identity rule as B3
    assert first["provenance"]["text_sha256"] == "a" * 64 and "page_url" not in first["provenance"]
    assert body["guardrails"]["accepts_project_or_interest_parameters"] is False


def test_private_context_parameters_are_refused(monkeypatch):
    c, _ = client(monkeypatch)
    for q in ("project_id=p1", "interests=soil", "question=x", "user=a"):
        r = c.get(f"/api/library/v1/citations?{q}")
        assert r.status_code == 400 and "unsupported parameters" in r.json()["detail"]
    assert c.get("/api/library/v1/citations?relation=private").status_code == 422


def test_paging_and_conditional_caching(monkeypatch):
    c, seen = client(monkeypatch, state={**STATE, "max_citation_id": 30})
    p1 = c.get("/api/library/v1/citations?limit=2")
    assert p1.json()["page"]["next_after"] == 20
    p2 = c.get("/api/library/v1/citations?limit=2&after=20")
    assert [i["citation_id"] for i in p2.json()["items"]] == [30] and p2.json()["page"]["next_after"] is None
    etag = p1.headers["etag"]
    assert p1.headers["cache-control"] == "public, max-age=3600"
    assert c.get("/api/library/v1/citations?limit=2", headers={"If-None-Match": etag}).status_code == 304
    assert c.get("/api/library/v1/citations?limit=2&after=20").headers["etag"] != etag  # per page
    c.get("/api/library/v1/citations?limit=999999")
    assert seen["limit"] == pgs.CORPUS_PAGE_MAX


def test_fingerprint_changes_with_the_corpus():
    a = pgs.corpus_fingerprint(STATE, "cites")
    assert a == pgs.corpus_fingerprint(dict(STATE), "cites")
    assert a != pgs.corpus_fingerprint({**STATE, "citations": 4}, "cites")
    assert a != pgs.corpus_fingerprint({**STATE, "records_indexed_at": dt.datetime(2026, 12, 4)}, "cites")
    assert a != pgs.corpus_fingerprint(STATE, "all")


def test_scope_sql_is_public_and_published_on_both_ends():
    scope = " ".join(citation_graph._CORPUS_SCOPE.split())
    assert "r.visibility='public' AND r.publication_status='published'" in scope
    assert "c.cited_record_id IS NULL OR (d.visibility='public' AND d.publication_status='published')" in scope
    assert "c.resolution_status <> 'rejected'" in scope


def test_per_record_route_still_matches(monkeypatch):
    monkeypatch.setattr(main, "library_record_citations", lambda rid, direction="both", limit=100: {"record_id": rid})
    r = TestClient(main.app).get("/api/library/v1/citations/wordpress:1:post:1")
    assert r.json() == {"record_id": "wordpress:1:post:1"}
