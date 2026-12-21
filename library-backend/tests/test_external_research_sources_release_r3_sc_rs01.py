"""SC-RESEARCH-SOURCES-01 Open Library release r3: malformed provider bodies (A08 class, found in the r2 sanity check).

An Open Library response that is valid JSON but not the documented shape (non-object root, ``docs``/``entries`` not a
list, non-numeric counts) must degrade to the defined unavailable status (503, or section status "unavailable" on
/discover). Before r3 every public route, including Studio's default search (/discover), raised an unhandled 500.
Offline: Open Library is a mock transport; no provider calls.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import external_research_sources as ers
from tests.test_external_research_sources_sc_rs01 import ROUTES, SEARCH, Fake

BASE = "/api/library/v1/external"
RELEASE_FLAGS = {"openlibrary": True, "covers": False, "discovery": False, "core_url": "", "core_service_key": ""}
ROUTE_PATHS = ("/books/search?q=fox&field=title", "/books/isbn/0140328726", "/books/works/OL45804W",
               "/books/editions/OL7353617M", "/books/works/OL45804W/editions")
MALFORMED_BODIES = {
    "list root": b"[]",
    "string root": b'"x"',
    "null root": b"null",
    "number root": b"42",
    "docs not a list": b'{"docs": 5, "entries": 5, "numFound": 1}',
    "non-numeric counts": b'{"docs": [], "entries": [], "numFound": "many", "size": "many"}',
}


def fake_clock_gate():
    t = [1000.0]
    return ers.ProviderGate(clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))


def app_with(handler, gate=None):
    app = FastAPI()
    app.include_router(ers.build_router(RELEASE_FLAGS, ol_transport=httpx.MockTransport(handler), gate=gate or fake_clock_gate()))
    return TestClient(app, raise_server_exceptions=False)


def always(body: bytes):
    return lambda request: httpx.Response(200, content=body, headers={"content-type": "application/json"})


NON_OBJECT_ROOTS = ("list root", "string root", "null root", "number root")


@pytest.mark.parametrize("label", sorted(MALFORMED_BODIES))
def test_malformed_bodies_are_never_500(label):
    for path in ROUTE_PATHS:
        response = app_with(always(MALFORMED_BODIES[label])).get(BASE + path)  # fresh router: no cache, closed breaker
        if label in NON_OBJECT_ROOTS or path.startswith("/books/search") or path.endswith("/editions"):
            expected = {503}  # nothing usable: the defined unavailable status
        else:
            expected = {200, 404}  # an object root without the optional fields is a (sparse) record or not found
        assert response.status_code in expected, (label, path, response.status_code, response.text[:200])
        if response.status_code == 503:
            assert response.headers["retry-after"] == "60" and response.json()["detail"] == ers.MALFORMED


@pytest.mark.parametrize("label", sorted(MALFORMED_BODIES))
def test_default_search_reports_open_library_unavailable_for_malformed_bodies(label):
    response = app_with(always(MALFORMED_BODIES[label])).get(BASE + "/discover", params={"q": "fox", "classes": ""})
    assert response.status_code == 200
    sections = {s["source"]: s for s in response.json()["sections"]}
    assert sections["provider:openlibrary"]["status"] == "unavailable"
    assert sections["provider:openlibrary"]["message"] == ers.MALFORMED
    assert sections["core:research-sources"]["status"] == "disabled"


def test_non_object_root_counts_as_a_provider_failure():
    gate = fake_clock_gate()
    client = app_with(always(b"[]"), gate=gate)
    for _ in range(gate.failure_threshold):
        assert client.get(BASE + "/books/search", params={"q": "fox", "field": "title"}).status_code == 503
    assert gate.state()["circuit"] == "open"  # the breaker opens, as for any other provider failure


def test_one_malformed_doc_is_dropped_and_the_rest_of_the_page_serves():
    good = SEARCH["docs"][0]
    body = {**SEARCH, "docs": [{**good, "edition_count": "not-a-number"}, "not-an-object", good]}
    response = app_with(Fake({**ROUTES, "/search.json": body})).get(BASE + "/books/search", params={"q": "fox", "field": "title"})
    assert response.status_code == 200
    assert len(response.json()["items"]) == 1


def test_a_malformed_supporting_lookup_does_not_fail_the_primary_record():
    routes = {**ROUTES, "/search.json": {"docs": 5}}
    response = app_with(Fake(routes)).get(BASE + "/books/editions/OL7353617M")
    assert response.status_code == 200
    assert response.json()["record_class"] == "bibliographic-edition"


def test_invalid_input_is_still_a_400_not_a_provider_failure():
    client = app_with(always(b"[]"))
    assert client.get(BASE + "/books/search", params={"q": "12345", "field": "isbn"}).status_code == 400
    assert client.get(BASE + "/books/works/OL1M").status_code == 400


def test_malformed_body_falls_back_to_the_stale_cached_answer():
    now = [10_000.0]
    bodies = [b'{"docs": [], "numFound": 0}', b"[]"]
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=bodies[0]))
    client = ers.OpenLibraryClient(transport=transport, gate=fake_clock_gate(), wall_clock=lambda: now[0])
    first, meta = client._get("/search.json", {"q": "fox"}, ttl=60)
    assert first == {"docs": [], "numFound": 0} and meta["cache"] == "network"
    bodies.pop(0)
    now[0] += 3600  # past the fresh window, inside the stale window
    value, meta = client._get("/search.json", {"q": "fox"}, ttl=60)
    assert value == first and meta["cache"] == "stale" and meta["live_error"] == ers.MALFORMED
