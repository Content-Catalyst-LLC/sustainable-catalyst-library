"""SC-RESEARCH-SOURCES-01: Open Library executor and unified discovery. Offline: synthetic fixtures shaped like the
documented Open Library responses; Core parity vectors vendored from Platform Core."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import external_research_sources as ers

VECTORS = json.loads((Path(ers.__file__).parent / "contracts" / "research-source-record-v1.vectors.json").read_text())

SEARCH = {"numFound": 1, "docs": [{
    "key": "/works/OL45804W", "title": "Fantastic Mr Fox", "author_name": ["Roald Dahl"], "author_key": ["OL34184A"],
    "first_publish_year": 1970, "edition_count": 189, "subject": ["Foxes", "Fiction"], "language": ["eng"],
    "cover_i": 6498519, "ebook_access": "borrowable", "has_fulltext": True, "ia": ["fantasticmrfox00dahl"]}]}
EDITION = {"key": "/books/OL7353617M", "title": "Fantastic Mr. Fox", "publishers": ["Puffin"], "publish_places": ["London"],
           "publish_date": "October 1, 1988", "edition_name": "2nd", "number_of_pages": 96, "isbn_10": ["0140328726"],
           "isbn_13": ["9780140328721"], "works": [{"key": "/works/OL45804W"}], "ocaid": "fantasticmrfox00dahl",
           "covers": [8739161], "physical_format": "Paperback"}
EDITIONS = {"size": 2, "entries": [EDITION, {"key": "/books/OL1M", "title": "Fantastic Mr Fox", "publishers": ["Knopf"],
                                             "publish_date": "1970", "works": [{"key": "/works/OL45804W"}]}]}
WORK = {"key": "/works/OL45804W", "title": "Fantastic Mr Fox", "description": {"value": "A fox outwits three farmers."},
        "subjects": ["Foxes"], "covers": [6498519]}


class Fake:
    def __init__(self, routes, status=None):
        self.routes, self.status, self.calls = routes, status or {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path in self.status:
            code = self.status[path]
            return httpx.Response(code, headers={"retry-after": "120"} if code == 429 else {})
        if path == "/isbn/9780140328721.json":
            return httpx.Response(302, headers={"location": "/books/OL7353617M.json"})
        if path.startswith("/b/id/"):
            return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"})
        if path in self.routes:
            return httpx.Response(200, json=self.routes[path])
        return httpx.Response(404, json={"error": "notfound"})


ROUTES = {"/search.json": SEARCH, "/works/OL45804W.json": WORK, "/works/OL45804W/editions.json": EDITIONS,
          "/books/OL7353617M.json": EDITION}


def provider(fake, *, covers=False, clock=None):
    t = [1000.0]
    gate = ers.ProviderGate(clock=clock or (lambda: t[0]), sleep=lambda s: t.__setitem__(0, t[0] + s))
    client = ers.OpenLibraryClient(contact="ops@example.org", transport=httpx.MockTransport(fake), gate=gate,
                                   wall_clock=lambda: t[0])
    return ers.OpenLibraryProvider(client, covers_enabled=covers, cover_route="/c"), t


# --- contract parity with Core -------------------------------------------------------------------------------

@pytest.mark.parametrize("vector", VECTORS["vectors"], ids=lambda v: v["record_class"])
def test_record_ids_and_dedup_keys_match_core(vector):
    assert ers.dedup_key(vector["record_class"], vector["identifiers"]) == vector["dedup_key"]
    assert ers.make_record_id(vector["provider_id"], vector["record_class"], vector["identifiers"]) == vector["record_id"]


def test_isbn_normalisation_validates_checksums():
    assert ers.isbn13("0-14-032872-6") == "9780140328721"
    assert ers.isbn13("978-0-14-032872-1") == "9780140328721"
    assert ers.isbn13("9780140328722") == ""  # bad check digit
    assert ers.isbn13("0140328725") == ""


# --- search / work / editions --------------------------------------------------------------------------------

def test_field_scoped_search_returns_conforming_work_records_with_separate_access():
    fake = Fake(ROUTES)
    books, _ = provider(fake)
    result = books.search("Roald Dahl", field="author")
    assert fake.calls[0].url.params["author"] == "Roald Dahl"
    assert fake.calls[0].headers["user-agent"].endswith("(ops@example.org)")
    work = result["items"][0]
    ers.check_record(work)
    assert work["record_class"] == "bibliographic-work"
    assert work["identifiers"] == {"openlibrary_work": "OL45804W"}
    assert work["metadata"]["edition_count"] == 189
    # A05 (live finding 2026-12-14): a work is not a manifestation, so it carries no access state or scan link;
    # the best-edition value is only an unlinked hint (it can belong to a translation).
    assert work["access"]["state"] == "unknown" and work["access"]["url"] is None
    assert "depends on the edition" in work["access"]["basis"] and "ebook_access=borrowable" in work["access"]["basis"]
    assert work["metadata"]["best_edition_ebook_access"] == "borrowable"
    assert work["metadata"].get("cover") is None  # covers off by default
    assert work["record_is_not_evidence"] is True
    assert {"q": "x"} == ers.OpenLibraryProvider.build_query("x", "any")
    assert ers.OpenLibraryProvider.build_query("Foxes", "subject") == {"subject": "Foxes"}
    with pytest.raises(ValueError):
        ers.OpenLibraryProvider.build_query("not-an-isbn", "isbn")


def test_editions_are_edition_level_records_citable_with_place_publisher_edition():
    books, _ = provider(Fake(ROUTES))
    result = books.editions("OL45804W")
    first = result["items"][0]
    ers.check_record(first)
    assert first["record_class"] == "bibliographic-edition"
    assert first["identifiers"]["isbn13"] == "9780140328721"
    assert first["metadata"]["publisher"] == "Puffin" and first["metadata"]["place"] == "London"
    assert first["metadata"]["edition"] == "2nd" and first["metadata"]["edition_status"] == "verified"
    assert first["contributors"] == [{"role": "author", "family": None, "given": None, "literal": "Roald Dahl", "identifiers": {}}]
    assert first["access"]["state"] == "unknown"  # scan exists; lending status not checked in list view
    assert result["items"][1]["access"]["state"] == "metadata-only"  # no scan at all
    assert first["relationships"][0] == {"relation": "edition-of", "target_class": "bibliographic-work", "target_identifier": "OL45804W"}


def test_isbn_lookup_follows_same_host_redirect_and_resolves_access():
    fake = Fake(ROUTES)
    books, _ = provider(fake)
    edition = books.by_isbn("0140328726")
    assert edition["identifiers"]["openlibrary_edition"] == "OL7353617M"
    # The work-level doc says "borrowable" but carries no per-edition availability: never inherit it.
    assert edition["access"]["state"] == "unknown"
    paths = [c.url.path for c in fake.calls]
    assert paths[:2] == ["/isbn/9780140328721.json", "/books/OL7353617M.json"]
    with pytest.raises(ValueError):
        books.by_isbn("123")


def test_edition_access_is_the_editions_own_not_the_works_best_edition():
    """Live finding 2026-12-13: OL7353617M (Puffin, English) inherited a Polish translation's scan from the work doc."""
    per_edition = {"numFound": 1, "docs": [{**SEARCH["docs"][0], "ebook_access": "borrowable", "ia": ["fantastycznypanl0000dahl"],
                   "editions": {"numFound": 1, "docs": [{"key": "/books/OL7353617M", "ebook_access": "printdisabled",
                                                         "ia": ["fantasticmrfoxpu00roal"]}]}}]}
    fake = Fake({**ROUTES, "/search.json": per_edition})
    books, _ = provider(fake)
    edition = books.edition("OL7353617M")
    assert edition["access"]["state"] == "full-text-restricted"
    assert edition["access"]["url"] == "https://archive.org/details/fantasticmrfox00dahl"  # the edition's own ocaid
    assert "fantastycznypanl" not in json.dumps(edition)
    q = [c for c in fake.calls if c.url.path == "/search.json"][0].url.params
    assert q["q"] == "edition_key:OL7353617M" and "editions.ebook_access" in q["fields"]
    assert "ebook_access" not in q["fields"].replace("editions.ebook_access", "")  # see live quirk in _single_edition


def test_redirect_off_host_is_refused():
    def handler(request):
        return httpx.Response(302, headers={"location": "https://evil.example/x.json"})
    books, _ = provider(handler)
    with pytest.raises(ers.ProviderUnavailable):
        books.edition("OL7353617M")


# --- rate limit, cache, circuit, stale fallback --------------------------------------------------------------

def test_one_request_per_second_and_cache_hits_make_no_request():
    fake = Fake(ROUTES)
    books, t = provider(fake)
    start = t[0]
    books.search("fox")
    books.work("OL45804W")  # 2 requests (work + author lookup)
    assert t[0] - start >= 2.0  # 3 requests spaced at 1/s by the token bucket
    calls = len(fake.calls)
    books.search("fox")
    assert len(fake.calls) == calls  # fresh cache


def test_429_opens_circuit_then_stale_cache_serves_and_reports():
    fake = Fake(ROUTES)
    books, t = provider(fake)
    books.search("fox")
    t[0] += 13 * 3600  # cache now stale
    fake.status["/search.json"] = 429
    result = books.search("fox")
    assert result["cache"] == "stale" and "429" in result["live_error"]
    with pytest.raises(ers.ProviderUnavailable):
        books.search("never cached")  # circuit open (Retry-After 120), nothing cached
    assert books.client.gate.state()["circuit"] == "open"


# --- covers --------------------------------------------------------------------------------------------------

def test_covers_are_proxied_by_cover_id_only_when_enabled():
    books, _ = provider(Fake(ROUTES), covers=True)
    work = books.search("fox")["items"][0]
    assert work["metadata"]["cover"] == {"cover_id": 6498519, "url": "/c/6498519-M.jpg", "served_by": "library-backend-proxy"}
    body, ctype = books.cover(6498519, "M")
    assert ctype == "image/jpeg" and body.startswith(b"\xff\xd8")
    with pytest.raises(ValueError):
        books.cover(1, "XL")
    off, _ = provider(Fake(ROUTES))
    with pytest.raises(ers.NotFound):
        off.cover(6498519, "M")


# --- routes and unified discovery ----------------------------------------------------------------------------

def core_record(provider_id="provider:govinfo", record_class="legislation", identifiers=None, title="Inflation Reduction Act of 2022",
                redistribution="metadata-only", **over):
    """A complete Core-produced record (A04: partial records are no longer accepted anywhere)."""
    ids = identifiers or {"govinfo_package": "PLAW-117publ169", "public_law": "117-169"}
    endpoint = "https://api.govinfo.gov/search" if provider_id == "provider:govinfo" else "https://www.courtlistener.com/api/rest/v4/search/"
    record = {"schema": ers.RECORD_CONTRACT, "record_class": record_class, "provider_id": provider_id, "identifiers": ids,
              "title": title, "issued": "2022-08-16", "metadata": {"issuing_body": "Congress", "court": "scotus"},
              "access": {"state": "metadata-only", "url": None, "checked_at": "2026-12-13T00:00:00Z", "basis": "fixture"},
              "rights": {"license_label": "x", "attribution": "y", "redistribution": redistribution, "terms_reference": "ref"},
              "provenance": {"provider_id": provider_id, "executor": "core-live-data", "executor_version": "t", "endpoint": endpoint,
                             "retrieved_at": "2026-12-13T00:00:00Z", "response_sha256": "0" * 64}}
    record.update(over)
    record["record_id"] = ers.make_record_id(record["provider_id"], record["record_class"], record["identifiers"])
    return record


def app_with(config, ol=None, core=None):
    app = FastAPI()
    gate = ers.ProviderGate(sleep=lambda s: None)
    app.include_router(ers.build_router(config, ol_transport=httpx.MockTransport(ol or Fake(ROUTES)),
                                        core_transport=httpx.MockTransport(core) if core else None, gate=gate))
    return TestClient(app)


def test_routes_404_when_flags_off_and_never_indexable_when_on():
    off = app_with({"openlibrary": False, "discovery": False})
    for path in ("/api/library/v1/external/books/search?q=fox", "/api/library/v1/external/discover?q=fox",
                 "/api/library/v1/external/sources", "/api/library/v1/external/books/covers/1-M.jpg"):
        assert off.get(path).status_code == 404
    on = app_with({"openlibrary": True, "discovery": False})
    response = on.get("/api/library/v1/external/books/search?q=fox&field=title")
    assert response.status_code == 200 and response.headers["x-robots-tag"].startswith("noindex")
    assert on.get("/api/library/v1/external/books/isbn/abc").status_code == 400
    assert on.get("/api/library/v1/external/books/editions/OL999M").status_code == 404


def test_unified_discovery_merges_books_and_persisted_legal_records_and_survives_a_down_source():
    legal = core_record()
    bogus = dict(legal, record_id="rsr:" + "0" * 40)

    def core(request):
        assert request.url.path == "/v1/research-sources/records"
        assert request.headers["x-sc-service-key"] == "svc"  # A02: service credential, not public reads
        return httpx.Response(200, json={"items": [legal, bogus]})

    cfg = {"openlibrary": True, "discovery": True, "core_url": "https://core.internal", "core_service_key": "svc"}
    client = app_with(cfg, core=core)
    body = client.get("/api/library/v1/external/discover?q=inflation").json()
    sections = {s["source"]: s for s in body["sections"]}
    assert sections["provider:openlibrary"]["status"] == "ok"
    assert [r["title"] for r in sections["core:research-sources"]["items"]] == ["Inflation Reduction Act of 2022"]  # bogus dropped
    assert "no live court or GovInfo request" in sections["core:research-sources"]["note"]

    def core_one(request):
        if request.url.path.endswith(legal["record_id"]):
            return httpx.Response(200, json={"item": legal})
        if request.url.path.startswith("/v1/research-sources/records/"):
            return httpx.Response(404)
        return core(request)
    single = app_with(cfg, core=core_one)
    assert single.get(f"/api/library/v1/external/records/{legal['record_id']}").json()["item"]["title"] == "Inflation Reduction Act of 2022"
    assert single.get("/api/library/v1/external/records/rsr:" + "1" * 40).status_code == 404
    assert single.get("/api/library/v1/external/records/not-an-id").status_code == 404

    down = app_with(cfg, ol=Fake(ROUTES, status={"/search.json": 503}), core=core)
    body = down.get("/api/library/v1/external/discover?q=inflation&classes=bibliographic-work,legislation").json()
    sections = {s["source"]: s for s in body["sections"]}
    assert sections["provider:openlibrary"]["status"] == "unavailable"
    assert len(sections["core:research-sources"]["items"]) == 1


def test_no_pacer_url_can_pass_the_executor_check():
    record = core_record("provider:courtlistener-recap", "court-filing", {"courtlistener_recap_document": "1"}, "Complaint",
                         metadata={"court": "dcd", "docket_number": "1:23-cv-1", "link": "https://ecf.dcd.uscourts.gov/doc1/1"},
                         access={"state": "filing-not-in-archive", "url": None, "checked_at": "2026-12-13T00:00:00Z", "basis": "fixture"})
    with pytest.raises(ValueError, match="PACER"):
        ers.check_record(record)


def test_public_routes_are_limited_per_client():
    """library.* is public: one client cannot use up the shared Open Library allowance."""
    t = [0.0]
    lim = ers.ClientLimiter(3, clock=lambda: t[0])
    assert [lim.allow("a") for _ in range(4)] == [True, True, True, False]
    assert lim.allow("b")
    t[0] = 61.0
    assert lim.allow("a")
    assert ers.ClientLimiter(0).allow("a")


def test_router_returns_429_after_the_per_client_budget():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(ers.build_router({"openlibrary": True, "per_client_per_minute": 2}, ol_transport=httpx.MockTransport(Fake(ROUTES)),
                                        gate=ers.ProviderGate(rate=1000.0)))
    c = TestClient(app)
    codes = [c.get("/api/library/v1/external/books/search", params={"q": "fox"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
