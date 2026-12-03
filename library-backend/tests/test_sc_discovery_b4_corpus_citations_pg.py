"""SC-DISCOVERY-01 B4 against a real, disposable PostgreSQL (CI service or local). Skipped without SC_TEST_DATABASE_URL.

Loads app/schema.sql into an empty database, inserts public, private, internal and draft fixtures, and runs the real
corpus SQL: only public, published citing records appear; a row citing a non-public record is excluded entirely;
rejected rows are excluded; keyset paging returns every row exactly once.
"""
import os
from pathlib import Path

import pytest

DSN = os.environ.get("SC_TEST_DATABASE_URL")
# The app reads DATABASE_URL once at import, so the disposable database must be the process's DATABASE_URL too.
pytestmark = pytest.mark.skipif(not DSN or os.environ.get("DATABASE_URL") != DSN,
                                reason="set SC_TEST_DATABASE_URL and DATABASE_URL to the same disposable database")


@pytest.fixture(scope="module")
def db():
    import psycopg
    from psycopg.types.json import Jsonb
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        conn.execute((Path(__file__).resolve().parents[1] / "app" / "schema.sql").read_text())
        conn.execute("INSERT INTO library_sources(source_key,name,source_type,metadata) VALUES ('wp','SC','wordpress',%s)",
                     (Jsonb({"license": {"id": "CC-BY-4.0"}}),))
        for rid, vis, status in (("pub:1", "public", "published"), ("pub:2", "public", "published"),
                                 ("priv:1", "private", "published"), ("int:1", "internal", "published"),
                                 ("draft:1", "public", "draft")):
            conn.execute("INSERT INTO library_records(record_id,source_key,object_type,title,visibility,publication_status,content_hash)"
                         " VALUES (%s,'wp','publication',%s,%s,%s,%s)", (rid, rid, vis, status, "0" * 64))
        rows = [("a", "pub:1", None, "doi", "10.1/a", "cites", "unresolved"),
                ("b", "pub:1", "pub:2", "url", "https://x/p2", "cites", "resolved"),
                ("c", "pub:2", None, "doi", "10.1/a", "recommends", "unresolved"),
                ("d", "pub:2", "priv:1", "url", "https://x/private", "cites", "resolved"),   # cites a private record
                ("e", "pub:2", "int:1", "url", "https://x/internal", "cites", "resolved"),   # cites an internal record
                ("f", "priv:1", None, "doi", "10.1/secret", "cites", "unresolved"),           # private citing record
                ("g", "draft:1", None, "doi", "10.1/draft", "cites", "unresolved"),           # draft citing record
                ("h", "pub:2", None, "doi", "10.1/rejected", "cites", "rejected")]
        for key, citing, cited, kind, value, rel, res in rows:
            conn.execute("INSERT INTO library_citations(citation_key,citing_record_id,cited_record_id,identifier_type,identifier_value,relation_type,extraction_method,resolution_status)"
                         " VALUES (%s,%s,%s,%s,%s,%s,'parser',%s)", (key * 64, citing, cited, kind, value, rel, res))
    yield


def test_only_public_published_rows_and_exact_paging(db):
    from app import provenance_graph_service as pgs
    every = pgs.corpus_citations(relation="all", limit=5000)
    keys = sorted(i["citation_key"][0] for i in every["items"])
    assert keys == ["a", "b", "c"]  # d, e (cite non-public records), f, g (non-public citing), h (rejected) excluded
    assert every["corpus"]["citations"] == 3 and set(every["citing_records"]) == {"pub:1", "pub:2"}
    text = str(every)
    assert "secret" not in text and "priv:1" not in text and "int:1" not in text and "draft:1" not in text
    assert every["citing_records"]["pub:1"]["license"] == {"id": "CC-BY-4.0"}  # from the source, as recorded
    seen, after = [], 0
    while True:
        page = pgs.corpus_citations(relation="all", after=after, limit=1)
        seen += [i["citation_id"] for i in page["items"]]
        if page["page"]["next_after"] is None:
            break
        after = page["page"]["next_after"]
    assert sorted(seen) == sorted(i["citation_id"] for i in every["items"]) and len(seen) == len(set(seen))
    cites = pgs.corpus_citations(relation="cites", limit=5000)
    assert {i["relation_type"] for i in cites["items"]} == {"cites"} and cites["corpus"]["citations"] == 2
