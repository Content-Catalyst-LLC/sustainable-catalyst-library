"""SC-RESEARCH-SOURCES-01 — remediation of Codex Phase A findings (Library side): A04 shared contract and cache
evidence, A02 service access to Core, A05 rights through the proxy. Offline: httpx.MockTransport fixtures only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from app import external_research_sources as ers
from app import research_source_contract as contract

from tests.test_external_research_sources_sc_rs01 import EDITION, ROUTES, SEARCH, WORK, Fake, app_with, core_record

VECTORS_PATH = Path(ers.__file__).parent / "contracts" / "research-source-record-v1.vectors.json"
VECTORS = json.loads(VECTORS_PATH.read_text())
# sha256 of Core's export at the vendored revision (Core backend/contracts/research-source-record-v1.vectors.json).
CORE_VECTORS_SHA256 = "f543c6ad167f4bfac5b6f0571f3c4324c68ffaef85eabe801bb89c6376e71020"


# --- A04: one versioned contract, the same decisions -----------------------------------------------------------

def test_vendored_vectors_are_cores_export_byte_for_byte_at_the_pinned_revision():
    assert hashlib.sha256(VECTORS_PATH.read_bytes()).hexdigest() == CORE_VECTORS_SHA256
    assert VECTORS["contract_revision"] == contract.RECORD_CONTRACT_REVISION == "1.1"


def test_vendored_contract_module_is_unedited():
    text = Path(contract.__file__).read_text()
    span = text[text.index("class RecordClass(str, Enum):"):]
    assert hashlib.sha256(span.encode()).hexdigest() == contract.VENDORED_SPAN_SHA256


@pytest.mark.parametrize("entry", VECTORS["valid_records"], ids=lambda e: e["name"])
def test_library_accepts_every_record_core_accepts(entry):
    ers.check_record(entry["record"])


@pytest.mark.parametrize("entry", VECTORS["invalid_records"], ids=lambda e: e["name"])
def test_library_rejects_every_record_core_rejects(entry):
    with pytest.raises(ValueError):
        ers.check_record(entry["record"])


# --- A04: cache keeps the evidence of the original response --------------------------------------------------

class Recording(Fake):
    """Remembers the exact body bytes of each 200 response, so digests can be checked independently."""

    def __init__(self, routes, status=None):
        super().__init__(routes, status)
        self.bodies = {}

    def __call__(self, request):
        response = super().__call__(request)
        if response.status_code == 200 and not request.url.path.startswith("/b/id/"):
            self.bodies.setdefault(str(request.url), response.content)
        return response


def provider(fake):
    t = [1_800_000_000.0]
    gate = ers.ProviderGate(clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    client = ers.OpenLibraryClient(transport=httpx.MockTransport(fake), gate=gate, wall_clock=lambda: t[0])
    return ers.OpenLibraryProvider(client), t


def test_a_fresh_cache_hit_keeps_the_body_digest_retrieval_time_and_endpoint():
    """The reviewer's two-call mock: both results must carry SHA-256 of the fixed response body."""
    fake = Recording(ROUTES)
    books, t = provider(fake)
    first = books.search("fox")
    t[0] += 120
    second = books.search("fox")
    assert len([c for c in fake.calls if c.url.path == "/search.json"]) == 1
    body_sha = hashlib.sha256(next(iter(fake.bodies.values()))).hexdigest()
    p1, p2 = first["items"][0]["provenance"], second["items"][0]["provenance"]
    assert p1["response_sha256"] == p2["response_sha256"] == body_sha
    assert p1["retrieved_at"] == p2["retrieved_at"]  # served later, retrieved once
    assert p1["endpoint"] == p2["endpoint"] and p1["endpoint"].startswith("https://openlibrary.org/search.json?")
    assert (p1["cache_status"], p2["cache_status"]) == ("network", "fresh-cache")
    assert (first["cache_age_seconds"], second["cache_age_seconds"]) == (0, 120)
    assert first["items"][0]["access"]["checked_at"] == second["items"][0]["access"]["checked_at"]


def test_stale_fallback_is_marked_stale_and_still_carries_the_original_evidence():
    fake = Recording(ROUTES)
    books, t = provider(fake)
    first = books.search("fox")["items"][0]["provenance"]
    t[0] += 13 * 3600
    fake.status["/search.json"] = 503
    result = books.search("fox")
    stale = result["items"][0]["provenance"]
    assert result["cache"] == "stale" and stale["cache_status"] == "stale-cache"
    assert stale["response_sha256"] == first["response_sha256"] and stale["retrieved_at"] == first["retrieved_at"]
    assert result["cache_age_seconds"] == 13 * 3600


def test_redirected_lookup_records_the_final_endpoint_on_network_and_cache_hits():
    fake = Recording(ROUTES)
    books, t = provider(fake)
    a = books.by_isbn("9780140328721")["provenance"]
    t[0] += 5
    b = books.by_isbn("9780140328721")["provenance"]
    assert a["endpoint"] == b["endpoint"] == "https://openlibrary.org/books/OL7353617M.json"
    assert a["response_sha256"] == b["response_sha256"] == hashlib.sha256(fake.bodies["https://openlibrary.org/books/OL7353617M.json"]).hexdigest()


def test_lookups_that_supply_author_names_or_access_are_retained_as_evidence():
    per_edition = {"numFound": 1, "docs": [{**SEARCH["docs"][0], "editions": {"numFound": 1, "docs": [
        {"key": "/books/OL7353617M", "ebook_access": "printdisabled", "ia": ["fantasticmrfox00dahl"]}]}}]}
    fake = Recording({**ROUTES, "/search.json": per_edition})
    books, _ = provider(fake)
    edition = books.edition("OL7353617M")
    support = edition["provenance"]["supporting_lookups"]
    assert len(support) == 1 and support[0]["purpose"] == "author-names-and-access"
    assert support[0]["endpoint"].startswith("https://openlibrary.org/search.json?q=edition_key%3AOL7353617M")
    assert support[0]["response_sha256"] == hashlib.sha256(fake.bodies[support[0]["endpoint"]]).hexdigest()
    assert edition["access"]["checked_at"] == support[0]["retrieved_at"]  # access dated by the response it came from
    work = books.work("OL45804W")
    assert work["provenance"]["supporting_lookups"][0]["purpose"] == "author-names-and-access"
    assert work["access"]["state"] == "unknown" and work["access"]["url"] is None  # A05: a work is not a manifestation
    editions = books.editions("OL45804W")["items"]
    assert all(e["provenance"]["supporting_lookups"][0]["purpose"] == "author-names" for e in editions)
    for record in [edition, work, *editions]:
        ers.check_record(record)


def test_a_record_without_any_supporting_lookup_says_so():
    fake = Recording({**ROUTES, "/search.json": {"numFound": 0, "docs": []}})
    books, _ = provider(fake)
    edition = books.edition("OL7353617M")
    assert edition["provenance"]["supporting_lookups"] == [] and edition["contributors"] == []


# --- A02 / A05: service credential to Core; rights flow through the proxy --------------------------------------

def test_core_section_fails_closed_without_the_service_credential():
    calls = []
    client = app_with({"openlibrary": False, "discovery": True, "core_url": "https://core.internal"},
                      core=lambda r: calls.append(r) or httpx.Response(200, json={"items": []}))
    body = client.get("/api/library/v1/external/discover?q=inflation&classes=legislation").json()
    assert body["sections"] == [{"source": "core:research-sources", "status": "not-configured", "items": []}]
    assert client.get("/api/library/v1/external/records/rsr:" + "1" * 40).status_code == 404
    assert calls == []


def test_records_whose_rights_do_not_allow_redistribution_never_leave_the_library():
    ok = core_record()
    unknown = core_record("provider:courtlistener", "judicial-opinion", {"courtlistener_cluster": "2812209"}, "Obergefell v. Hodges",
                          redistribution="unknown")
    restricted = core_record(identifiers={"govinfo_package": "PLAW-117publ170"}, title="Restricted Act", redistribution="restricted")
    foreign = dict(core_record(identifiers={"govinfo_package": "PLAW-117publ171"}, title="Not from Core"))
    foreign["provenance"] = {**foreign["provenance"], "executor": "library-backend"}

    def core(request):
        if request.url.path.startswith("/v1/research-sources/records/"):
            rid = request.url.path.rsplit("/", 1)[-1]
            match = [r for r in (ok, unknown, restricted, foreign) if r["record_id"] == rid]
            return httpx.Response(200, json={"item": match[0]}) if match else httpx.Response(404)
        return httpx.Response(200, json={"items": [ok, unknown, restricted, foreign]})

    client = app_with({"openlibrary": False, "discovery": True, "core_url": "https://core.internal", "core_service_key": "svc"}, core=core)
    body = client.get("/api/library/v1/external/discover?q=act").json()
    core_section = next(x for x in body["sections"] if x["source"] == "core:research-sources")
    assert [r["title"] for r in core_section["items"]] == ["Inflation Reduction Act of 2022"]
    assert client.get(f"/api/library/v1/external/records/{ok['record_id']}").status_code == 200
    for blocked in (unknown, restricted, foreign):
        assert client.get(f"/api/library/v1/external/records/{blocked['record_id']}").status_code == 404
    served = client.get(f"/api/library/v1/external/records/{ok['record_id']}").json()["item"]
    assert served["rights"]["redistribution"] == "metadata-only"  # the restriction travels with the record
