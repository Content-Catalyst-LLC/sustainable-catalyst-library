"""SC-RESEARCH-SOURCES-01 Open Library release r2: the two findings left open by the Codex final re-review (2026-12-16).

High: Studio's default search (field=any) calls /discover; under the release flags (books API on, discovery off) the
route must answer with the Open Library section instead of 404.
A08: the Open Library client streams bodies against the size cap, honours HTTP-date Retry-After, and never dispatches
a queued request after the breaker opened during its wait.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import external_research_sources as ers
from tests.test_external_research_sources_sc_rs01 import ROUTES, Fake, provider

BASE = "/api/library/v1/external"


def app_with(config, ol=None):
    app = FastAPI()
    app.include_router(ers.build_router(config, ol_transport=httpx.MockTransport(ol or Fake(ROUTES)),
                                        gate=ers.ProviderGate(sleep=lambda s: None)))
    return TestClient(app)


# --- High: default search under the release (books-only) flags ---------------------------------------------------

RELEASE_FLAGS = {"openlibrary": True, "covers": False, "discovery": False, "core_url": "", "core_service_key": ""}


def test_discover_answers_with_books_under_release_flags():
    response = app_with(RELEASE_FLAGS).get(BASE + "/discover", params={"q": "fox", "classes": ""})
    assert response.status_code == 200 and response.headers["x-robots-tag"].startswith("noindex")
    sections = {s["source"]: s for s in response.json()["sections"]}
    assert sections["provider:openlibrary"]["status"] == "ok" and sections["provider:openlibrary"]["items"]
    assert sections["provider:openlibrary"]["items"][0]["record_class"] == "bibliographic-work"
    assert sections["core:research-sources"] == {"source": "core:research-sources", "status": "disabled", "items": []}


def test_discover_books_only_never_reaches_core_even_if_a_core_url_is_set():
    calls = []
    app = FastAPI()
    app.include_router(ers.build_router({**RELEASE_FLAGS, "core_url": "http://core.invalid", "core_service_key": "k"},
                                        ol_transport=httpx.MockTransport(Fake(ROUTES)),
                                        core_transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(500)),
                                        gate=ers.ProviderGate(sleep=lambda s: None)))
    body = TestClient(app).get(BASE + "/discover", params={"q": "fox", "classes": "legislation"}).json()
    assert body["sections"] == [{"source": "core:research-sources", "status": "disabled", "items": []}]
    assert calls == [] and TestClient(app).get(BASE + "/records/rsr:" + "0" * 40).status_code == 404


def test_discover_still_404_when_every_source_is_off():
    assert app_with({"openlibrary": False, "discovery": False}).get(BASE + "/discover?q=fox").status_code == 404


# --- A08: size cap is enforced while streaming ---------------------------------------------------------------------

class CountingStream(httpx.SyncByteStream):
    def __init__(self, chunks):
        self.chunks, self.read = chunks, 0

    def __iter__(self):
        for chunk in self.chunks:
            self.read += 1
            yield chunk


def test_declared_oversize_is_refused_before_the_body_is_read():
    stream = CountingStream([b"x" * 1000] * 3000)
    fake = lambda r: httpx.Response(200, headers={"content-length": str(ers.MAX_RESPONSE + 1)}, stream=stream)  # noqa: E731
    books, _ = provider(fake)
    with pytest.raises(ers.ProviderUnavailable, match="size limit"):
        books.search("fox")
    assert stream.read == 0


def test_undeclared_oversize_stops_at_the_cap():
    chunk = 100_000
    stream = CountingStream([b"x" * chunk] * 100)  # 10 MB, no Content-Length
    books, _ = provider(lambda r: httpx.Response(200, stream=stream))
    with pytest.raises(ers.ProviderUnavailable, match="size limit"):
        books.search("fox")
    assert stream.read == ers.MAX_RESPONSE // chunk + 1  # reading stopped at the first chunk past the cap


def test_cover_cap_is_streamed_too():
    stream = CountingStream([b"\xff" * 100_000] * 50)
    books, _ = provider(lambda r: httpx.Response(200, headers={"content-type": "image/jpeg"}, stream=stream), covers=True)
    with pytest.raises(ers.ProviderUnavailable):
        books.cover(6498519, "M")
    assert stream.read == ers.MAX_COVER // 100_000 + 1


# --- A08: Retry-After forms ----------------------------------------------------------------------------------------

def test_retry_after_parses_seconds_and_http_dates_and_bounds_them():
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    epoch = now.timestamp()
    assert ers.retry_after_seconds("120", epoch) == 120
    assert ers.retry_after_seconds(format_datetime(now + timedelta(minutes=5), usegmt=True), epoch) == 300
    assert ers.retry_after_seconds("Mon, 21 Dec 2026 12:05:00 GMT", epoch) == 300
    assert ers.retry_after_seconds(format_datetime(now - timedelta(minutes=5), usegmt=True), epoch) == 0
    assert ers.retry_after_seconds("99999999", epoch) == ers.MAX_RETRY_AFTER
    for junk in ("", None, "soon", "-5", "1.5"):
        assert ers.retry_after_seconds(junk, epoch) == 0


@pytest.mark.parametrize("header,pause", [("http-date", 300), ("garbage", ers.MIN_429_PAUSE), ("", ers.MIN_429_PAUSE)])
def test_429_pauses_the_provider_for_the_http_date_or_a_minimum(header, pause):
    t = [datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc).timestamp()]
    value = format_datetime(datetime.fromtimestamp(t[0] + 300, timezone.utc), usegmt=True) if header == "http-date" else header
    fake = Fake(ROUTES)
    fake429 = lambda r: fake.calls.append(r) or httpx.Response(429, headers={"retry-after": value} if value else {})  # noqa: E731
    gate = ers.ProviderGate(clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    client = ers.OpenLibraryClient(transport=httpx.MockTransport(fake429), gate=gate, wall_clock=lambda: t[0])
    books = ers.OpenLibraryProvider(client)
    with pytest.raises(ers.ProviderUnavailable):
        books.search("fox")
    t[0] += pause - 1
    with pytest.raises(ers.ProviderUnavailable, match="paused"):
        books.search("other")
    assert len(fake.calls) == 1  # still paused: nothing dispatched
    t[0] += 2
    with pytest.raises(ers.ProviderUnavailable, match="429"):
        books.search("third")  # pause over: one new request goes out
    assert len(fake.calls) == 2


def test_5xx_with_http_date_retry_after_opens_the_breaker():
    t = [datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc).timestamp()]
    later = format_datetime(datetime.fromtimestamp(t[0] + 90, timezone.utc), usegmt=True)
    gate = ers.ProviderGate(clock=lambda: t[0], sleep=lambda s: None)
    client = ers.OpenLibraryClient(transport=httpx.MockTransport(lambda r: httpx.Response(503, headers={"retry-after": later})),
                                   gate=gate, wall_clock=lambda: t[0])
    with pytest.raises(ers.ProviderUnavailable):
        ers.OpenLibraryProvider(client).search("fox")
    assert gate.state()["circuit"] == "open"


# --- A08: breaker opening during a queued wait ---------------------------------------------------------------------

def test_request_queued_behind_the_bucket_is_not_sent_if_the_breaker_opens_while_it_waits():
    t = [1000.0]
    gate = ers.ProviderGate(clock=lambda: t[0])

    def sleep(seconds):  # another request fails with a 429 while this one waits for its slot
        gate.failure(120)
        t[0] += seconds

    gate.sleep = sleep
    gate.acquire()  # first slot, no wait
    sent_before = gate.requests
    with pytest.raises(ers.ProviderUnavailable, match="paused"):
        gate.acquire()  # waits 1 s, breaker opens meanwhile
    assert gate.requests == sent_before


def test_queued_requests_through_the_client_are_not_dispatched_after_a_concurrent_429():
    fake = Fake(ROUTES)
    t = [1000.0]
    gate = ers.ProviderGate(clock=lambda: t[0])
    gate.sleep = lambda s: (gate.failure(120), t.__setitem__(0, t[0] + s))
    client = ers.OpenLibraryClient(transport=httpx.MockTransport(fake), gate=gate, wall_clock=lambda: t[0])
    books = ers.OpenLibraryProvider(client)
    books.search("fox")  # first request, no wait
    with pytest.raises(ers.ProviderUnavailable, match="paused"):
        books.search("badger")  # would wait for its slot; breaker opened during the wait
    assert len(fake.calls) == 1


def test_normal_paced_requests_still_flow_when_the_breaker_stays_closed():
    fake = Fake(ROUTES)
    books, t = provider(fake)
    start = t[0]
    books.search("fox")
    books.search("badger")
    books.search("otter")
    assert len(fake.calls) == 3 and t[0] - start >= 2.0
