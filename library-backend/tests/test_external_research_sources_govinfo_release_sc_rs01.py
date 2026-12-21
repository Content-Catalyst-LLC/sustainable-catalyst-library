"""SC-RESEARCH-SOURCES-01 GovInfo release track: Codex Phase A A07-A09, Library side (Core records chain). Offline."""
from __future__ import annotations

import httpx

from tests.test_external_research_sources_sc_rs01 import app_with, core_record

CFG = {"openlibrary": False, "discovery": True, "core_url": "https://core.internal", "core_service_key": "svc"}
RECORD = "/api/library/v1/external/records/"


def test_class_filter_is_sent_to_core_before_its_pagination():
    seen = []
    law = core_record()
    reg = core_record(record_class="regulation", identifiers={"govinfo_package": "CFR-2023-title40-vol2",
                                                               "cfr_section": "40 CFR 50.1 (2023)"}, title="40 CFR 50.1")

    def core(request):
        seen.append(request)
        wanted = request.url.params.get_list("record_class")
        return httpx.Response(200, json={"items": [r for r in (law, reg) if not wanted or r["record_class"] in wanted]})

    client = app_with(CFG, core=core)
    body = client.get("/api/library/v1/external/discover?q=air&classes=regulation,legislation&limit=1").json()
    assert sorted(seen[0].url.params.get_list("record_class")) == ["legislation", "regulation"]
    assert seen[0].url.params["limit"] == "1"
    section = body["sections"][0]
    assert section["status"] == "ok" and len(section["items"]) == 1
    client.get("/api/library/v1/external/discover?q=air")  # no classes: all legal classes, no filter sent
    assert seen[1].url.params.get_list("record_class") == []


def test_throttled_unavailable_and_missing_are_distinct_through_the_chain():
    responses = {"status": 429, "headers": {"retry-after": "120"}}

    def core(request):
        return httpx.Response(responses["status"], headers=responses.get("headers", {}), json={"detail": "x"})

    client = app_with(CFG, core=core)
    section = client.get("/api/library/v1/external/discover?q=air&classes=legislation").json()["sections"][0]
    assert section["status"] == "throttled" and section["retry_after"] == 120
    throttled = client.get(RECORD + "rsr:" + "1" * 40)
    assert throttled.status_code == 429 and throttled.headers["retry-after"] == "120"

    responses.update(status=503, headers={})
    assert client.get("/api/library/v1/external/discover?q=air&classes=legislation").json()["sections"][0]["status"] == "unavailable"
    down = client.get(RECORD + "rsr:" + "1" * 40)
    assert down.status_code == 503 and down.headers["retry-after"] == "60"

    responses.update(status=404)
    assert client.get(RECORD + "rsr:" + "1" * 40).status_code == 404
    off = client.get("/api/library/v1/external/discover?q=air&classes=legislation").json()["sections"][0]
    assert off["status"] == "unavailable" and "not enabled" in off["message"]


def test_oversized_core_responses_are_refused_while_streaming():
    big = b'{"items": [' + b'"x",' * 600_000 + b'"x"]}'

    def core(request):
        return httpx.Response(200, stream=httpx.ByteStream(big), headers={"content-type": "application/json"})

    client = app_with(CFG, core=core)
    section = client.get("/api/library/v1/external/discover?q=air&classes=legislation").json()["sections"][0]
    assert section["status"] == "unavailable" and "too large" in section["message"]
    assert client.get(RECORD + "rsr:" + "1" * 40).status_code == 503

    declared = app_with(CFG, core=lambda r: httpx.Response(200, content=big))
    assert declared.get(RECORD + "rsr:" + "1" * 40).status_code == 503


def test_main_app_error_responses_are_noindex_and_not_cached(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    for path in ("/api/library/v1/external/sources", "/api/library/v1/external/discover?q=air",
                 "/api/library/v1/external/records/rsr:" + "1" * 40):
        response = client.get(path)
        assert response.status_code == 404  # flags are off in the default environment
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert response.headers["cache-control"] == "no-store"
