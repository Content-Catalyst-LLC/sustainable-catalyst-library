"""SC-RESEARCH-SOURCES-01 GovInfo release track r2: Codex final re-review (2026-12-16) residuals, Library side.

A07: Core's ``scan_truncated`` reaches the public discovery response; a truncated scan is never reported as "ok".
A08: the Core envelope is validated at the Library boundary. A valid JSON body that is not the documented object
(non-object root, ``items`` not a list, non-bool ``scan_truncated``, non-object ``item``) or invalid JSON degrades to
the defined unavailable status (discovery section "unavailable"; record route 503 + Retry-After), never a 500.
Offline: Core is a mock transport.
"""
from __future__ import annotations

import json

import httpx
import pytest

from app import external_research_sources as ers
from tests.test_external_research_sources_sc_rs01 import app_with, core_record

CFG = {"openlibrary": False, "discovery": True, "core_url": "https://core.internal", "core_service_key": "svc"}
DISCOVER = "/api/library/v1/external/discover"
RECORD = "/api/library/v1/external/records/rsr:" + "1" * 40

MALFORMED_LISTINGS = {
    "list root": b"[]",
    "string root": b'"x"',
    "null root": b"null",
    "number root": b"42",
    "items not a list": b'{"items": 5}',
    "scan_truncated not a bool": b'{"items": [], "scan_truncated": "yes"}',
    "total not an int": b'{"items": [], "total": "3"}',
    "invalid json": b"{",
}
MALFORMED_RECORDS = {
    "list root": b"[]",
    "null root": b"null",
    "no item": b"{}",
    "item not an object": b'{"item": [1]}',
    "invalid json": b"{",
}


def core_answers(body: bytes):
    return lambda request: httpx.Response(200, content=body, headers={"content-type": "application/json"})


@pytest.mark.parametrize("label", sorted(MALFORMED_LISTINGS))
def test_malformed_core_listing_is_an_unavailable_section_not_a_500(label):
    client = app_with(CFG, core=core_answers(MALFORMED_LISTINGS[label]))
    response = client.get(DISCOVER, params={"q": "air", "classes": "legislation"})
    assert response.status_code == 200, (label, response.status_code, response.text[:200])
    section = response.json()["sections"][0]
    assert section["source"] == "core:research-sources" and section["status"] == "unavailable"
    assert section["message"] == ers.CORE_MALFORMED and section["items"] == []


@pytest.mark.parametrize("label", sorted(MALFORMED_RECORDS))
def test_malformed_core_record_envelope_is_503_not_500(label):
    client = app_with(CFG, core=core_answers(MALFORMED_RECORDS[label]))
    response = client.get(RECORD)
    assert response.status_code == 503, (label, response.status_code, response.text[:200])
    assert response.headers["retry-after"] == "60"


def test_a_truncated_core_scan_is_reported_incomplete_not_ok():
    law = core_record()
    answers = {"scan_truncated": True}

    def core(request):
        return httpx.Response(200, json={"items": [law], "total": 1, "scan_truncated": answers["scan_truncated"]})

    client = app_with(CFG, core=core)
    section = client.get(DISCOVER, params={"q": "air", "classes": "legislation"}).json()["sections"][0]
    assert section["status"] == "incomplete" and section["scan_truncated"] is True and section["complete"] is False
    assert section["total"] == 1 and section["total_is_lower_bound"] is True
    assert [i["record_id"] for i in section["items"]] == [law["record_id"]]  # what was found is still shown
    assert "more matching records may exist" in section["message"]

    answers["scan_truncated"] = False
    complete = client.get(DISCOVER, params={"q": "air", "classes": "legislation"}).json()["sections"][0]
    assert complete["status"] == "ok" and "scan_truncated" not in complete and complete["total_is_lower_bound"] is False


def test_core_answers_without_the_new_fields_stay_ok():
    law = core_record()
    client = app_with(CFG, core=lambda request: httpx.Response(200, json={"items": [law]}))
    section = client.get(DISCOVER, params={"q": "air", "classes": "legislation"}).json()["sections"][0]
    assert section["status"] == "ok" and len(section["items"]) == 1 and "total" not in section


def test_a_valid_record_still_serves_and_an_unservable_one_is_missing():
    law = core_record()
    good = app_with(CFG, core=lambda request: httpx.Response(200, json={"item": law}))
    assert good.get("/api/library/v1/external/records/" + law["record_id"]).status_code == 200
    unservable = app_with(CFG, core=lambda request: httpx.Response(200, content=json.dumps({"item": {"x": 1}}).encode()))
    assert unservable.get(RECORD).status_code == 404  # an object that is not a servable record: dropped, as before
