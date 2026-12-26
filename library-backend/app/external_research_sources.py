"""SC-RESEARCH-SOURCES-01: Library-backend executor for bibliographic research sources (Open Library) and the unified
external discovery the Research Library, Research Hub and Workspace consume.

Authority: Core owns the record contract (``sc.core.research-source-record.v1``) and provider registry; this module
emits conforming records (parity vectors vendored from Core in ``contracts/``). The WordPress Open Library connector
(plugin 2.6.x) remains the WordPress UI path; this is the single Python executor (owner decision OL-D1).

Open Library terms (read 2026-12-13): identify with a User-Agent + contact, cache whenever possible, no bulk use of
the API, covers not to be crawled. Implemented: 1 request/second token bucket, TTL cache with stale fallback,
circuit breaker (3 failures → 10 minutes, or the provider's Retry-After), host pinning, size cap, and covers served
through this backend (cover-ID only) so visitors' addresses are never sent to a third party.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import quote, urlencode, urlparse

import httpx

from .research_source_contract import (  # A04: Core's contract, vendored verbatim (see that module)
    RECORD_CONTRACT,
    RECORD_CONTRACT_REVISION,
    RecordClass,
    dedup_key as _core_dedup_key,
    make_record_id as _core_make_record_id,
    validate_record as _core_validate_record,
)

EXECUTOR_VERSION = "library-backend+sc-research-sources-01"
OL_HOST = "openlibrary.org"
COVERS_HOST = "covers.openlibrary.org"
MAX_RESPONSE = 2_000_000
MAX_COVER = 400_000
MAX_RETRY_AFTER = 86_400.0   # honour a provider pause of up to a day
MIN_429_PAUSE = 60.0         # a 429 without a usable Retry-After still pauses the provider
OLID = re.compile(r"^OL[1-9]\d{0,9}[WMA]$")
SEARCH_FIELDS = ("key,title,subtitle,author_name,author_key,first_publish_year,edition_count,subject,isbn,"
                 "publisher,language,cover_i,ebook_access,has_fulltext,public_scan_b,ia")
RIGHTS = {"license_label": "Internet Archive asserts no new copyright; existing rights may apply",
          "attribution": "Open Library (Internet Archive)", "redistribution": "metadata-only",
          "terms_reference": "https://openlibrary.org/developers/licensing"}
RECORD_CLASSES = tuple(c.value for c in RecordClass)
LEGAL_CLASSES = ("judicial-opinion", "court-docket", "court-filing", "legislation", "regulation", "official-document")
# A02/A05: what the Library will pass on from Core (defence in depth; Core applies the same decision first).
CORE_PROVIDERS = frozenset({"provider:courtlistener", "provider:courtlistener-recap", "provider:govinfo"})
SERVABLE_REDISTRIBUTION = frozenset({"allowed", "metadata-only", "link-only"})


class ProviderUnavailable(RuntimeError):
    """Provider down, rate-limited or circuit open, with no cached answer to fall back on."""


class NotFound(LookupError):
    pass


class ProviderThrottled(ProviderUnavailable):
    """A08: the upstream (Core or its provider budget) asked us to wait; distinct from unavailable and from missing."""

    def __init__(self, message: str, retry_after: int = 60) -> None:
        super().__init__(message)
        self.retry_after = max(1, min(int(retry_after), 86400))


def _retry_after(header: str | None) -> int:
    raw = (header or "").strip()
    if raw.isdigit():
        return int(raw)
    try:
        from email.utils import parsedate_to_datetime
        return int((parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, IndexError):
        return 60


MALFORMED = "Open Library returned a malformed response"
CORE_MALFORMED = "Core research sources returned a malformed response"
_SHAPE_ERRORS = (TypeError, AttributeError, KeyError, IndexError, ValueError)


class _MalformedIsUnavailable:
    """A08 (r3): a provider body that is valid JSON but not the documented shape (non-object root, ``docs`` not a list,
    non-numeric counts...) is a provider failure, reported as unavailable (503 / section status), never a 500 or a 400.
    Use only around parsing that happens AFTER the caller's own input was validated."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, kind, exc, tb) -> bool:
        if kind is not None and issubclass(kind, _SHAPE_ERRORS) and not issubclass(kind, (NotFound, ProviderUnavailable)):
            raise ProviderUnavailable(MALFORMED) from exc
        return False


def _malformed() -> _MalformedIsUnavailable:
    return _MalformedIsUnavailable()


# ---------------------------------------------------------------------------------------------------------------
# Contract helpers (Core parity)

def dedup_key(record_class: str, identifiers: dict[str, str]) -> str | None:
    return _core_dedup_key(record_class, identifiers)


def make_record_id(provider_id: str, record_class: str, identifiers: dict[str, str]) -> str:
    return _core_make_record_id(provider_id, record_class, identifiers)


def check_record(record: dict[str, Any]) -> dict[str, Any]:
    """A04: the full Core contract (types, rights, provenance, access invariants, closed key sets), not a subset.
    Raises ValueError (pydantic's ValidationError is one). Returns the normalized record."""
    if not isinstance(record, dict):
        raise ValueError("a record must be an object")
    return _core_validate_record(record).model_dump(mode="json", by_alias=True)


def servable_core_record(record: dict[str, Any]) -> dict[str, Any]:
    """A Core legal/official record the Library may pass on: conforming, executed by Core, rights allow it."""
    item = check_record(record)
    if item["provider_id"] not in CORE_PROVIDERS or item["provenance"]["executor"] != "core-live-data":
        raise ValueError("not a Core-executed research source record")
    if item["rights"]["redistribution"] not in SERVABLE_REDISTRIBUTION:
        raise ValueError(f"rights do not allow redistribution ({item['rights']['redistribution']})")
    return item


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _text(value: Any, limit: int = 1000) -> str:
    if isinstance(value, list):
        value = next((v for v in value if v), "")
    if isinstance(value, dict):
        value = value.get("value") or ""
    return " ".join(str(value or "").split())[:limit]


def _texts(value: Any, limit: int = 20, size: int = 300) -> list[str]:
    out = []
    for item in value if isinstance(value, list) else []:
        text = _text(item.get("name") if isinstance(item, dict) else item, size)
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _olid(key: Any) -> str:
    value = str(key or "").rstrip("/").rsplit("/", 1)[-1]
    return value if OLID.fullmatch(value) else ""


def _year_text(value: Any) -> str | None:
    match = re.search(r"\b(1[4-9]\d\d|20\d\d)\b", str(value or ""))
    return match.group(1) if match else None


def isbn13(value: Any) -> str:
    """ISBN-10 or -13 (hyphens/spaces allowed) as a checksum-valid ISBN-13, else ''."""
    raw = re.sub(r"[\s-]", "", str(value or "")).upper()
    if re.fullmatch(r"\d{9}[\dX]", raw):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(raw))
        if total % 11:
            return ""
        core = "978" + raw[:9]
    elif re.fullmatch(r"97[89]\d{10}", raw):
        core = raw[:12]
    else:
        return ""
    check = (10 - sum((1 if i % 2 == 0 else 3) * int(c) for i, c in enumerate(core)) % 10) % 10
    full = core + str(check)
    return full if len(raw) == 10 or full == raw else ""


def _access_from_search(doc: dict[str, Any], checked: str, basis_scope: str) -> dict[str, Any]:
    """Open Library ``ebook_access``: public | borrowable | printdisabled | no_ebook (absent = unknown)."""
    state = _text(doc.get("ebook_access"), 40)
    ia = _text(doc.get("ia"), 200)
    if state == "public" and ia:
        return {"state": "full-text-public", "url": f"https://archive.org/details/{quote(ia)}", "checked_at": checked,
                "basis": f"Open Library ebook_access=public ({basis_scope})"}
    if state == "borrowable" and ia:
        return {"state": "full-text-borrowable", "url": f"https://archive.org/details/{quote(ia)}", "checked_at": checked,
                "basis": f"Open Library ebook_access=borrowable: controlled digital lending, account and loan required ({basis_scope})"}
    if state == "printdisabled" and ia:
        return {"state": "full-text-restricted", "url": f"https://archive.org/details/{quote(ia)}", "checked_at": checked,
                "basis": f"Open Library ebook_access=printdisabled: print-disabled patrons only ({basis_scope})"}
    if state == "no_ebook":
        return {"state": "metadata-only", "url": None, "checked_at": checked, "basis": f"Open Library ebook_access=no_ebook ({basis_scope})"}
    return {"state": "unknown", "url": None, "checked_at": checked, "basis": f"Open Library did not report ebook_access ({basis_scope})"}


def _work_access(doc: dict[str, Any], checked: str) -> dict[str, Any]:
    """A work is not a manifestation (Codex A05). Open Library's work-level ``ebook_access``/``ia`` describe its *best
    available edition*, which can be another language or translation (live: the English work linked a Polish scan).
    So a work record never carries an access state or scan link; readers choose an edition, whose own availability is
    looked up. The best-edition value is kept only as an unlinked hint in metadata."""
    reported = _text(doc.get("ebook_access"), 40)
    hint = f"; Open Library reports ebook_access={reported} for its best available edition, which may be another edition or language" if reported else ""
    return {"state": "unknown", "url": None, "checked_at": checked,
            "basis": f"Work-level record: availability depends on the edition{hint}. Choose an edition to check access."}


# ---------------------------------------------------------------------------------------------------------------
# Transport: rate limit, cache, circuit

class TTLCache:
    def __init__(self, max_entries: int = 2000) -> None:
        self.max_entries = max_entries
        self.data: OrderedDict[str, tuple[float, float, Any]] = OrderedDict()  # key -> (fresh_until, stale_until, value)
        self.lock = threading.Lock()

    def get(self, key: str, now: float, allow_stale: bool = False) -> tuple[Any, bool] | None:
        with self.lock:
            entry = self.data.get(key)
            if entry is None:
                return None
            fresh_until, stale_until, value = entry
            if now <= fresh_until:
                self.data.move_to_end(key)
                return value, False
            if allow_stale and now <= stale_until:
                return value, True
            return None

    def put(self, key: str, value: Any, now: float, ttl: float, stale: float) -> None:
        with self.lock:
            self.data[key] = (now + ttl, now + ttl + stale, value)
            self.data.move_to_end(key)
            while len(self.data) > self.max_entries:
                self.data.popitem(last=False)


@dataclass
class ProviderGate:
    """Token bucket (``rate`` per second, burst 1) and a circuit breaker."""
    rate: float = 1.0
    failure_threshold: int = 3
    cooldown: float = 600.0
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    max_wait: float = 5.0
    _next: float = 0.0
    _failures: int = 0
    _open_until: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)
    requests: int = 0

    def acquire(self) -> None:
        with self._lock:
            now = self.clock()
            if now < self._open_until:
                raise ProviderUnavailable("Open Library is paused after errors or a rate limit; try again later")
            wait = self._next - now
            if wait > self.max_wait:
                raise ProviderUnavailable("Open Library request queue is full; try again shortly")
            self._next = max(now, self._next) + 1.0 / self.rate
        if wait > 0:
            self.sleep(wait)
            with self._lock:  # A08: a breaker that opened while this request waited stops it before dispatch
                if self.clock() < self._open_until:
                    raise ProviderUnavailable("Open Library is paused after errors or a rate limit; try again later")
        self.requests += 1

    def success(self) -> None:
        with self._lock:
            self._failures = 0

    def failure(self, retry_after: float = 0.0) -> None:
        with self._lock:
            self._failures += 1
            if retry_after or self._failures >= self.failure_threshold:
                self._open_until = self.clock() + max(retry_after, self.cooldown if self._failures >= self.failure_threshold else 0)

    def state(self) -> dict[str, Any]:
        now = self.clock()
        return {"circuit": "open" if now < self._open_until else "closed", "consecutive_failures": self._failures,
                "requests_made": self.requests, "rate_per_second": self.rate}


def retry_after_seconds(value: str | None, now_epoch: float) -> float:
    """A08: Retry-After as delay-seconds or an HTTP-date (RFC 9110 10.2.3), bounded to [0, MAX_RETRY_AFTER].
    Anything unparseable gives 0 (the caller still applies its own minimum pause)."""
    value = (value or "").strip()
    if not value:
        return 0.0
    if value.isdigit():
        seconds = float(value)
    else:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError, OverflowError):
            return 0.0
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = when.timestamp() - now_epoch
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


class _Fetched:
    __slots__ = ("status_code", "headers", "content")

    def __init__(self, status_code: int, headers: httpx.Headers, content: bytes) -> None:
        self.status_code, self.headers, self.content = status_code, headers, content


class OpenLibraryClient:
    def __init__(self, *, contact: str = "", transport: httpx.BaseTransport | None = None, gate: ProviderGate | None = None,
                 cache: TTLCache | None = None, timeout: float = 8.0, wall_clock: Callable[[], float] = time.time) -> None:
        agent = f"SustainableCatalystLibrary/{EXECUTOR_VERSION}"
        self.user_agent = agent + (f" ({contact})" if contact else "")
        self.client = httpx.Client(transport=transport, timeout=timeout, follow_redirects=False,
                                   headers={"User-Agent": self.user_agent, "Accept": "application/json"})
        self.gate = gate or ProviderGate()
        self.cache = cache or TTLCache()
        self.wall = wall_clock

    def _send(self, url: str, cap: int) -> _Fetched:
        """A08: stream the body and stop at ``cap`` (declared Content-Length first, then the bytes actually read),
        so an oversized response is never buffered whole. Non-200 bodies are not read."""
        with self.client.stream("GET", url) as response:
            if response.status_code != 200:
                return _Fetched(response.status_code, response.headers, b"")
            declared = response.headers.get("content-length", "").strip()
            if declared.isdigit() and int(declared) > cap:
                raise ProviderUnavailable("Open Library response exceeded the size limit")
            chunks, size = [], 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > cap:
                    raise ProviderUnavailable("Open Library response exceeded the size limit")
                chunks.append(chunk)
            return _Fetched(response.status_code, response.headers, b"".join(chunks))

    def _get(self, path: str, params: dict[str, Any] | None, *, ttl: float, stale: float = 7 * 86400,
             host: str = OL_HOST, binary: bool = False, redirects: int = 2) -> tuple[Any, dict[str, Any]]:
        """Returns (value, meta). A04: ``meta`` always describes the provider response the value came from — its
        final endpoint (after same-host redirects), the SHA-256 of its body and when it was retrieved — whether the
        value is served from the network, the fresh cache or the stale cache. ``cache`` reports which, and
        ``cache_age_seconds`` how old the cached response is; staleness never rewrites the evidence."""
        query = urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
        url = f"https://{host}{path}" + (f"?{query}" if query else "")
        key = ("bin:" if binary else "json:") + url
        now = self.wall()

        def served(hit: tuple[Any, dict[str, Any]], cache: str, **extra: Any) -> tuple[Any, dict[str, Any]]:
            value, evidence = hit
            return value, {**evidence, "cache": cache, "requested": url,
                           "cache_age_seconds": max(0, int(now - evidence["retrieved_epoch"])), **extra}

        hit = self.cache.get(key, now)
        if hit:
            return served(hit[0], "fresh")
        cap = MAX_COVER if binary else MAX_RESPONSE
        try:
            self.gate.acquire()
            response = self._send(url, cap)
            hops = 0
            while response.status_code in (301, 302, 303, 307, 308) and hops < redirects:
                target = httpx.URL(url).join(response.headers.get("location", ""))
                if target.scheme != "https" or target.host != host:
                    raise ProviderUnavailable("Open Library redirected outside its host")
                hops += 1
                self.gate.acquire()
                url = str(target)
                response = self._send(url, cap)
            if response.status_code == 404:
                self.gate.success()
                raise NotFound(url)
            if response.status_code == 429 or response.status_code >= 500:
                retry = retry_after_seconds(response.headers.get("retry-after"), self.wall())
                self.gate.failure(max(retry, MIN_429_PAUSE) if response.status_code == 429 else retry)
                raise ProviderUnavailable(f"Open Library returned {response.status_code}")
            if response.status_code != 200:
                self.gate.failure()
                raise ProviderUnavailable(f"Open Library returned {response.status_code}")
            body = response.content
            value = (body, response.headers.get("content-type", "")) if binary else json.loads(body)
            if not binary and not isinstance(value, dict):  # A08 (r3): every Open Library JSON API answers an object
                self.gate.failure()
                raise ProviderUnavailable(MALFORMED)
            self.gate.success()
        except (NotFound, ProviderUnavailable) as exc:
            if isinstance(exc, ProviderUnavailable):
                stale_hit = self.cache.get(key, now, allow_stale=True)
                if stale_hit:
                    return served(stale_hit[0], "stale", live_error=str(exc))
            raise
        except (httpx.HTTPError, ValueError) as exc:
            self.gate.failure()
            stale_hit = self.cache.get(key, now, allow_stale=True)
            if stale_hit:
                return served(stale_hit[0], "stale", live_error="Open Library unreachable")
            raise ProviderUnavailable("Open Library unreachable") from exc
        evidence = {"endpoint": url, "sha256": hashlib.sha256(body).hexdigest(), "retrieved_epoch": now,
                    "retrieved_at": datetime.fromtimestamp(now, timezone.utc).isoformat()}
        self.cache.put(key, (value, evidence), now, ttl, stale)
        return served((value, evidence), "network")


# ---------------------------------------------------------------------------------------------------------------
# Open Library provider → Core records

class OpenLibraryProvider:
    provider_id = "provider:openlibrary"

    def __init__(self, client: OpenLibraryClient, *, covers_enabled: bool = False, cover_route: str = "") -> None:
        self.client = client
        self.covers_enabled = covers_enabled
        self.cover_route = cover_route

    _CACHE_STATUS = {"network": "network", "fresh": "fresh-cache", "stale": "stale-cache"}

    def _prov(self, meta: dict[str, Any], supporting: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """A04: provenance is the evidence of the response the record came from (never a hash of the URL, never the
        time it was served), plus every further response that supplied author names or access."""
        return {"provider_id": self.provider_id, "executor": "library-backend", "executor_version": EXECUTOR_VERSION,
                "endpoint": meta["endpoint"], "retrieved_at": meta["retrieved_at"], "response_sha256": meta["sha256"],
                "cache_status": self._CACHE_STATUS[meta["cache"]], "supporting_lookups": supporting or []}

    @staticmethod
    def _supporting(meta: dict[str, Any] | None, purpose: str) -> list[dict[str, Any]]:
        if not meta:
            return []
        return [{"purpose": purpose, "endpoint": meta["endpoint"], "retrieved_at": meta["retrieved_at"],
                 "response_sha256": meta["sha256"]}]

    def _cover(self, cover_id: Any) -> dict[str, Any] | None:
        if not self.covers_enabled or not str(cover_id or "").isdigit() or int(cover_id) <= 0:
            return None
        return {"cover_id": int(cover_id), "url": f"{self.cover_route}/{int(cover_id)}-M.jpg", "served_by": "library-backend-proxy"}

    def _record(self, record_class: str, identifiers: dict[str, Any], **fields: Any) -> dict[str, Any]:
        ids = {k: str(v) for k, v in identifiers.items() if v not in (None, "", [])}
        record = {"schema": RECORD_CONTRACT, "record_id": make_record_id(self.provider_id, record_class, ids),
                  "record_class": record_class, "provider_id": self.provider_id, "identifiers": ids,
                  "contributors": [], "subjects": [], "relationships": [], "rights": dict(RIGHTS),
                  "record_is_not_evidence": True, "metadata_availability_is_not_full_text": True, **fields}
        record["metadata"] = {k: v for k, v in (record.get("metadata") or {}).items() if v not in (None, "", [])}
        return check_record(record)

    @staticmethod
    def build_query(q: str, field: str) -> dict[str, str]:
        q = " ".join(q.split())[:300]
        if field == "title":
            return {"title": q}
        if field == "author":
            return {"author": q}
        if field == "subject":
            return {"subject": q}
        if field == "isbn":
            isbn = isbn13(q)
            if not isbn:
                raise ValueError("Not a valid ISBN-10 or ISBN-13")
            return {"isbn": isbn}
        return {"q": q}

    def search(self, q: str, *, field: str = "any", limit: int = 10, page: int = 1) -> dict[str, Any]:
        params = {**self.build_query(q, field), "fields": SEARCH_FIELDS, "limit": max(1, min(limit, 20)),
                  "page": max(1, min(page, 50))}
        data, meta = self.client._get("/search.json", params, ttl=12 * 3600)
        with _malformed():
            return self._search_result(q, field, params, data, meta)

    def _search_result(self, q: str, field: str, params: dict[str, Any], data: dict[str, Any],
                       meta: dict[str, Any]) -> dict[str, Any]:
        retrieved = meta["retrieved_at"]
        records = []
        docs = data.get("docs") or []
        if not isinstance(docs, list):
            raise ProviderUnavailable(MALFORMED)
        for doc in docs:
            if not isinstance(doc, dict):
                continue
            try:
                record = self._search_record(doc, meta, retrieved)
            except _SHAPE_ERRORS:
                continue  # one malformed doc is dropped, never repaired; the rest of the page still serves
            if record is not None:
                records.append(record)
        return {"provider": self.provider_id, "query": q, "field": field, "page": params["page"],
                "total": int(data.get("numFound") or data.get("num_found") or 0), "items": records, "cache": meta["cache"],
                "cache_age_seconds": meta["cache_age_seconds"],
                **({"live_error": meta["live_error"]} if meta.get("live_error") else {})}

    def _search_record(self, doc: dict[str, Any], meta: dict[str, Any], retrieved: str) -> dict[str, Any] | None:
        work = _olid(doc.get("key"))
        title = _text(doc.get("title"), 1500)
        if not work or not title:
            return None
        subtitle = _text(doc.get("subtitle"), 500)
        authors = _texts(doc.get("author_name"), 30)
        author_keys = [x for x in (doc.get("author_key") or []) if isinstance(x, str)]
        return self._record(
            "bibliographic-work", {"openlibrary_work": work},
            title=title + (f": {subtitle}" if subtitle else ""),
            contributors=[{"role": "author", "literal": a, "identifiers": {"openlibrary_author": author_keys[i]} if i < len(author_keys) and _olid(author_keys[i]) else {}}
                          for i, a in enumerate(authors)],
            issued=_year_text(doc.get("first_publish_year")),
            subjects=_texts(doc.get("subject"), 25),
            metadata={"edition_count": int(doc.get("edition_count") or 0), "first_publish_year": doc.get("first_publish_year"),
                      "languages": _texts(doc.get("language"), 10, 10), "record_url": f"https://openlibrary.org/works/{work}",
                      "publishers_sample": _texts(doc.get("publisher"), 5), "cover": self._cover(doc.get("cover_i")),
                      "citation_note": "Cite a specific edition: choose one from this work's editions.",
                      "best_edition_ebook_access": _text(doc.get("ebook_access"), 40) or None},
            access=_work_access(doc, retrieved),
            provenance=self._prov(meta),
            relationships=[{"relation": "authored-by", "target_class": "person", "target_identifier": k}
                           for k in author_keys[:30] if _olid(k)],
        )

    def work(self, olid: str) -> dict[str, Any]:
        if not OLID.fullmatch(olid) or not olid.endswith("W"):
            raise ValueError("Not an Open Library work id")
        data, meta = self.client._get(f"/works/{olid}.json", None, ttl=7 * 86400)
        names, names_meta = self.client._get("/search.json", {"q": f"key:/works/{olid}", "fields": "author_name,author_key,edition_count,ebook_access,ia,first_publish_year", "limit": 1}, ttl=7 * 86400)
        with _malformed():
            return self._work_record(olid, data, meta, names, names_meta)

    def _work_record(self, olid: str, data: dict[str, Any], meta: dict[str, Any], names: dict[str, Any],
                     names_meta: dict[str, Any]) -> dict[str, Any]:
        docs = names.get("docs") if isinstance(names, dict) else None  # a malformed supporting search supplies nothing
        doc = docs[0] if isinstance(docs, list) and docs and isinstance(docs[0], dict) else {}
        description = _text(data.get("description"), 4000)
        return self._record(
            "bibliographic-work", {"openlibrary_work": olid}, title=_text(data.get("title"), 1500) or olid,
            contributors=[{"role": "author", "literal": a} for a in _texts(doc.get("author_name"), 30)],
            issued=_year_text(doc.get("first_publish_year") or data.get("first_publish_date")),
            subjects=_texts(data.get("subjects"), 25),
            metadata={"description": description, "edition_count": int(doc.get("edition_count") or 0),
                      "record_url": f"https://openlibrary.org/works/{olid}", "cover": self._cover((data.get("covers") or [None])[0])},
            access=_work_access(doc, names_meta["retrieved_at"]),
            provenance=self._prov(meta, self._supporting(names_meta, "author-names-and-access")))

    def _edition_record(self, data: dict[str, Any], meta: dict[str, Any], retrieved: str, availability: dict | None,
                        authors: list[str], supporting: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        olid = _olid(data.get("key"))
        if not olid:
            raise NotFound("edition without key")
        isbns = [isbn13(x) for x in (data.get("isbn_13") or []) + (data.get("isbn_10") or [])]
        isbns = [x for i, x in enumerate(isbns) if x and x not in isbns[:i]]
        works = [_olid(w.get("key")) for w in data.get("works") or [] if isinstance(w, dict)]
        ocaid = _text(data.get("ocaid"), 200)
        if availability is not None:
            access = availability
        elif not ocaid:
            access = {"state": "metadata-only", "url": None, "checked_at": retrieved, "basis": "No Internet Archive scan (no ocaid) for this edition"}
        else:
            access = {"state": "unknown", "url": None, "checked_at": retrieved,
                      "basis": "An Internet Archive scan exists (ocaid); open/borrow status not checked for list views"}
        title = _text(data.get("title"), 1500)
        subtitle = _text(data.get("subtitle"), 500)
        if not authors and data.get("by_statement"):
            authors = [_text(data.get("by_statement"), 300)]
        return self._record(
            "bibliographic-edition",
            {"openlibrary_edition": olid, "isbn13": isbns[0] if isbns else "", "oclc": _text(data.get("oclc_numbers"), 40),
             "lccn": _text(data.get("lccn"), 40)},
            title=(title + (f": {subtitle}" if subtitle else "")) or olid,
            contributors=[{"role": "author", "literal": _text(a, 300)} for a in authors if _text(a, 300)],
            issued=_year_text(data.get("publish_date")),
            subjects=_texts(data.get("subjects"), 25),
            metadata={"publisher": _text(data.get("publishers"), 300), "place": _text(data.get("publish_places"), 200),
                      "publish_date": _text(data.get("publish_date"), 60), "edition": _text(data.get("edition_name"), 120),
                      "pages": data.get("number_of_pages"), "physical_format": _text(data.get("physical_format"), 80),
                      "isbns": isbns[:10], "languages": [_olid(x.get("key")) or _text(x.get("key"), 40).rsplit("/", 1)[-1]
                                                         for x in data.get("languages") or [] if isinstance(x, dict)][:5],
                      "work": works[0] if works else "", "edition_status": "verified",
                      "record_url": f"https://openlibrary.org/books/{olid}", "cover": self._cover((data.get("covers") or [None])[0])},
            access=access, provenance=self._prov(meta, supporting),
            relationships=[{"relation": "edition-of", "target_class": "bibliographic-work", "target_identifier": w} for w in works if w])

    def editions(self, work_olid: str, *, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        if not OLID.fullmatch(work_olid) or not work_olid.endswith("W"):
            raise ValueError("Not an Open Library work id")
        data, meta = self.client._get(f"/works/{work_olid}/editions.json", {"limit": max(1, min(limit, 50)), "offset": max(0, min(offset, 5000))}, ttl=7 * 86400)
        retrieved = meta["retrieved_at"]
        work_doc, work_meta = self._lookup(f"key:/works/{work_olid}")
        authors = _texts((work_doc or {}).get("author_name"), 30)
        supporting = self._supporting(work_meta, "author-names") if authors else []
        items = []
        with _malformed():
            entries = data.get("entries") or []
            if not isinstance(entries, list):
                raise ProviderUnavailable(MALFORMED)
            for row in entries:
                if isinstance(row, dict):
                    try:
                        items.append(self._edition_record(row, meta, retrieved, None, authors, supporting))
                    except (NotFound, *_SHAPE_ERRORS):
                        continue  # a malformed edition row is dropped, never repaired
            total = int(data.get("size") or len(items))
        return {"provider": self.provider_id, "work": work_olid, "total": total,
                "items": items, "cache": meta["cache"], "cache_age_seconds": meta["cache_age_seconds"]}

    def _lookup(self, query: str, fields: str = "author_name,author_key,ebook_access,ia") -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """One search.json call for author names and access (batch endpoint, as Open Library asks), with the
        evidence of that response (A04: retained as a supporting lookup whenever it supplies record content)."""
        try:
            data, meta = self.client._get("/search.json", {"q": query, "fields": fields, "limit": 1}, ttl=86400)
        except (ProviderUnavailable, NotFound):
            return None, None
        docs = data.get("docs") or []
        return (docs[0], meta) if isinstance(docs, list) and docs and isinstance(docs[0], dict) else (None, meta)

    def _single_edition(self, data: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
        retrieved = meta["retrieved_at"]
        olid = _olid(data.get("key"))
        # Live 2026-12-13: asking for the work-level ebook_access/ia as well makes Open Library return an empty
        # editions block, so the edition lookup asks only for author names and the edition sub-document.
        doc, lookup_meta = self._lookup(f"edition_key:{olid}", "key,author_name,author_key,editions,editions.key,editions.ebook_access,editions.ia") if olid else (None, None)
        access = None
        # Availability must be the edition's own: the work-level ebook_access/ia describe the best edition of the work,
        # which may be another language or printing (live test 2026-12-13: OL7353617M got a Polish translation's scan).
        sub = [e for e in (((doc or {}).get("editions") or {}).get("docs") or [])
               if isinstance(e, dict) and _olid(e.get("key")) == olid]
        if sub:
            own = dict(sub[0])
            scan = _text(data.get("ocaid"), 200) or next(iter(_texts(own.get("ia"), 1)), "")
            own["ia"] = [scan] if scan else []
            access = _access_from_search(own, lookup_meta["retrieved_at"], "reported for this edition")
            if access["state"] != "metadata-only" and not scan:
                access = {"state": "unknown", "url": None, "checked_at": lookup_meta["retrieved_at"],
                          "basis": "Open Library reports availability for this edition but no scan identifier"}
        authors = _texts((doc or {}).get("author_name"), 30)
        purpose = "author-names-and-access" if sub and authors else "access" if sub else "author-names" if authors else ""
        supporting = self._supporting(lookup_meta, purpose) if purpose else []
        return self._edition_record(data, meta, retrieved, access, authors, supporting)

    def edition(self, olid: str) -> dict[str, Any]:
        if not OLID.fullmatch(olid) or not olid.endswith("M"):
            raise ValueError("Not an Open Library edition id")
        data, meta = self.client._get(f"/books/{olid}.json", None, ttl=7 * 86400)
        with _malformed():
            return self._single_edition(data, meta)

    def by_isbn(self, isbn: str) -> dict[str, Any]:
        normalized = isbn13(isbn)
        if not normalized:
            raise ValueError("Not a valid ISBN-10 or ISBN-13")
        data, meta = self.client._get(f"/isbn/{normalized}.json", None, ttl=7 * 86400)
        with _malformed():
            return self._single_edition(data, meta)

    def cover(self, cover_id: int, size: str) -> tuple[bytes, str]:
        if not self.covers_enabled:
            raise NotFound("covers disabled")
        if size not in ("S", "M", "L") or not 0 < cover_id < 10**10:
            raise ValueError("Invalid cover request")
        (body, ctype), _ = self.client._get(f"/b/id/{cover_id}-{size}.jpg", {"default": "false"}, ttl=30 * 86400,
                                            host=COVERS_HOST, binary=True)
        if not ctype.startswith("image/jpeg"):
            raise NotFound("not a cover image")
        return body, "image/jpeg"


# ---------------------------------------------------------------------------------------------------------------
# Unified external discovery (Library = discovery host; Core legal records are read, never fetched live here)

class CoreRecordsClient:
    """Reads Core's persisted research-source records with the service credential (A02: X-SC-Service-Key; Core's
    research routes do not depend on public reads). Every record is re-validated against the full contract and the
    rights-aware boundary at this read boundary (A04/A05); anything else is dropped, never repaired."""

    def __init__(self, base_url: str, *, service_key: str, transport: httpx.BaseTransport | None = None,
                 timeout: float = 5.0) -> None:
        if not service_key:
            raise ValueError("Core research-source service key is not configured")
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(transport=transport, timeout=timeout, follow_redirects=False,
                                   headers={"Accept": "application/json", "User-Agent": f"SustainableCatalystLibrary/{EXECUTOR_VERSION}",
                                            "X-SC-Service-Key": service_key})

    def _get_json(self, path: str, params: list[tuple[str, Any]] | None = None) -> dict[str, Any]:
        """A08: missing (404), throttled (429 + Retry-After) and unavailable are distinct; the body is read in chunks
        and refused once it passes MAX_RESPONSE (a declared Content-Length over the cap is refused unread)."""
        with self.client.stream("GET", self.base_url + path, params=params) as response:
            if response.status_code == 404:
                raise NotFound(path)
            if response.status_code == 429:
                raise ProviderThrottled("Core research sources are throttled", _retry_after(response.headers.get("retry-after")))
            if response.status_code != 200:
                raise ProviderUnavailable(f"Core research sources returned {response.status_code}")
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_RESPONSE:
                raise ProviderUnavailable("Core research sources response is too large")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE:
                    raise ProviderUnavailable("Core research sources response is too large")
        try:
            payload = json.loads(bytes(body))
        except ValueError as exc:
            raise ProviderUnavailable(CORE_MALFORMED) from exc
        if not isinstance(payload, dict):  # A08 (r2): the envelope is validated here, never trusted downstream
            raise ProviderUnavailable(CORE_MALFORMED)
        return payload

    def search_page(self, q: str, *, limit: int, record_classes: list[str] | None = None) -> dict[str, Any]:
        """A07: the class filter is sent to Core, which applies it before pagination (repeatable record_class).
        A07 (r2): Core's ``scan_truncated`` is kept, so an incomplete answer is never presented as complete.
        A08 (r2): an envelope that is not {"items": [...], "scan_truncated": bool, ...} is unavailable."""
        classes = [c for c in (record_classes or []) if c in LEGAL_CLASSES]
        params: list[tuple[str, Any]] = [("q", q), ("limit", limit)] + [("record_class", c) for c in classes]
        try:
            payload = self._get_json("/v1/research-sources/records", params)
        except NotFound as exc:
            raise ProviderUnavailable("Core research sources are not enabled") from exc
        items = payload.get("items", [])
        truncated = payload.get("scan_truncated", False)
        total = payload.get("total")
        if not isinstance(items, list) or not isinstance(truncated, bool) or (
                total is not None and (isinstance(total, bool) or not isinstance(total, int))):
            raise ProviderUnavailable(CORE_MALFORMED)
        out = []
        for item in items:
            try:
                record = servable_core_record(item)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue  # a non-conforming or non-redistributable record is dropped, never repaired
            if not classes or record["record_class"] in classes:
                out.append(record)
        return {"items": out, "scan_truncated": truncated, "total": total}

    def search(self, q: str, *, limit: int, record_class: str | None = None,
               record_classes: list[str] | None = None) -> list[dict[str, Any]]:
        return self.search_page(q, limit=limit, record_classes=record_classes or ([record_class] if record_class else None))["items"]

    def get(self, record_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"rsr:[0-9a-f]{40}", record_id):
            raise NotFound(record_id)
        payload = self._get_json("/v1/research-sources/records/" + record_id)
        raw = payload.get("item")
        if not isinstance(raw, dict):  # A08 (r2): a 200 without an object item is a malformed envelope, not "missing"
            raise ProviderUnavailable(CORE_MALFORMED)
        try:
            item = servable_core_record(raw)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise NotFound(record_id) from exc
        if item["record_id"] != record_id:
            raise ProviderUnavailable("Core returned a different record")
        return item


def unified_discover(q: str, *, books: OpenLibraryProvider | None, core: CoreRecordsClient | None, classes: list[str],
                     limit: int = 10, core_status: str = "disabled") -> dict[str, Any]:
    """Fan out by record class; each source reports its own status, so one failure never empties the page."""
    sections, seen = [], set()
    want_books = any(c.startswith("bibliographic") for c in classes) or not classes
    want_legal = [c for c in classes if c in LEGAL_CLASSES] if classes else list(LEGAL_CLASSES)
    if want_books:
        if books is None:
            sections.append({"source": "provider:openlibrary", "status": "disabled", "items": []})
        else:
            try:
                result = books.search(q, limit=limit)
                items = [r for r in result["items"] if r["record_id"] not in seen]
                seen.update(r["record_id"] for r in items)
                sections.append({"source": "provider:openlibrary", "status": "ok" if result["cache"] != "stale" else "stale",
                                 "total": result["total"], "items": items})
            except ProviderUnavailable as exc:
                sections.append({"source": "provider:openlibrary", "status": "unavailable", "message": str(exc), "items": []})
            except ValueError as exc:
                sections.append({"source": "provider:openlibrary", "status": "invalid-query", "message": str(exc), "items": []})
    if want_legal:
        if core is None:
            sections.append({"source": "core:research-sources", "status": core_status, "items": []})
        else:
            try:
                items = []
                page = core.search_page(q, limit=limit, record_classes=want_legal if classes else None)
                for record in page["items"]:
                    if record["record_class"] in want_legal and record["record_id"] not in seen:
                        seen.add(record["record_id"])
                        items.append(record)
                section = {"source": "core:research-sources", "status": "ok", "items": items[:limit],
                           "note": "Persisted legal and official records; no live court or GovInfo request was made."}
                if page["scan_truncated"]:  # A07 (r2): never present a partial scan as a complete answer
                    section.update(status="incomplete", scan_truncated=True, complete=False,
                                   message="Core examined only part of the stored records; more matching records may "
                                           "exist. Refine the query or the record classes.")
                if page["total"] is not None:
                    section.update(total=page["total"], total_is_lower_bound=page["scan_truncated"])
                sections.append(section)
            except ProviderThrottled as exc:
                sections.append({"source": "core:research-sources", "status": "throttled", "retry_after": exc.retry_after,
                                 "message": str(exc)[:200], "items": []})
            except (ProviderUnavailable, httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError) as exc:
                sections.append({"source": "core:research-sources", "status": "unavailable",
                                 "message": (str(exc) if isinstance(exc, (ProviderUnavailable, httpx.HTTPError)) else CORE_MALFORMED)[:200],
                                 "items": []})
    return {"schema": "sc-library-external-discovery/1.0", "record_contract": RECORD_CONTRACT,
            "record_contract_revision": RECORD_CONTRACT_REVISION, "query": q,
            "classes": classes, "sections": sections}


def _secret(name: str) -> str:
    """A credential from NAME or from the file named by NAME_FILE (never logged, never defaulted)."""
    value = os.getenv(name, "").strip()
    path = os.getenv(name + "_FILE", "").strip()
    if not value and path:
        try:
            with open(path, encoding="utf-8") as handle:
                value = handle.read().strip()
        except OSError:
            value = ""
    return value


def settings_from_env() -> dict[str, Any]:
    flag = lambda name: os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}  # noqa: E731
    return {"openlibrary": flag("SC_LIBRARY_OPENLIBRARY_API"), "covers": flag("SC_LIBRARY_OPENLIBRARY_COVERS"),
            "discovery": flag("SC_LIBRARY_EXTERNAL_DISCOVERY"),
            "contact": os.getenv("SC_LIBRARY_OPENLIBRARY_CONTACT", "").strip(),
            "core_url": os.getenv("SC_LIBRARY_CORE_RESEARCH_SOURCES_URL", "").strip(),
            "core_service_key": _secret("SC_LIBRARY_CORE_SERVICE_KEY"),
            "per_client_per_minute": int(os.getenv("SC_LIBRARY_EXTERNAL_PER_CLIENT_PER_MINUTE", "30") or 30)}


# ---------------------------------------------------------------------------------------------------------------
# Routes (mounted under /api/library/v1/external; every route 404s unless its flag is on, /discover answers when books or discovery is on; never indexable)

class ClientLimiter:
    """Per-client sliding window (requests per minute); 0 disables. Process-local, bounded memory."""

    def __init__(self, per_minute: int, clock=time.monotonic):
        self.per_minute, self.clock, self.hits = max(0, per_minute), clock, {}
        self.lock = threading.Lock()

    def allow(self, client: str) -> bool:
        if not self.per_minute:
            return True
        now = self.clock()
        with self.lock:
            if len(self.hits) > 10000:
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < 60}
            window = [t for t in self.hits.get(client, []) if now - t < 60]
            if len(window) >= self.per_minute:
                self.hits[client] = window
                return False
            window.append(now)
            self.hits[client] = window
            return True


def build_router(config: dict[str, Any] | None = None, *, ol_transport: httpx.BaseTransport | None = None,
                 core_transport: httpx.BaseTransport | None = None, gate: ProviderGate | None = None):
    from fastapi import APIRouter, Depends, HTTPException, Query, Request
    from fastapi.responses import JSONResponse, Response

    cfg = settings_from_env() if config is None else config
    prefix = "/api/library/v1/external"
    per_client = ClientLimiter(int(cfg.get("per_client_per_minute", 30)))

    def _client_budget(request) -> None:
        """The Library origin is public: one client must not exhaust the shared 1 req/s Open Library allowance."""
        if not per_client.allow(request.client.host if request.client else "unknown"):
            raise HTTPException(status_code=429, detail="Too many requests; try again in a minute",
                                headers={"Retry-After": "60", **headers})

    _client_budget.__annotations__ = {"request": Request, "return": None}  # module uses postponed annotations
    router = APIRouter(prefix=prefix, tags=["external-research-sources"], dependencies=[Depends(_client_budget)])
    headers = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "private, max-age=300"}
    client = OpenLibraryClient(contact=cfg.get("contact", ""), transport=ol_transport, gate=gate) if cfg.get("openlibrary") else None
    books = OpenLibraryProvider(client, covers_enabled=bool(cfg.get("covers")), cover_route=prefix + "/books/covers") if client else None
    core = None
    core_status = "disabled"
    if cfg.get("discovery") and cfg.get("core_url"):
        if cfg.get("core_service_key"):
            core = CoreRecordsClient(cfg["core_url"], service_key=cfg["core_service_key"], transport=core_transport)
        else:
            core_status = "not-configured"  # A02: fails closed without the service credential

    def _books() -> OpenLibraryProvider:
        if books is None:
            raise HTTPException(status_code=404, detail="Not found")
        return books

    def _call(fn, *args, **kwargs):
        try:
            return JSONResponse(fn(*args, **kwargs), headers=headers)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except NotFound as exc:
            raise HTTPException(status_code=404, detail="Not found in Open Library") from exc
        except ProviderUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "60"}) from exc

    @router.get("/sources")
    def sources():
        if books is None and not cfg.get("discovery"):
            raise HTTPException(status_code=404, detail="Not found")
        return JSONResponse({"schema": "sc-library-external-sources/1.0", "record_contract": RECORD_CONTRACT, "providers": [
            {"provider_id": "provider:openlibrary", "enabled": books is not None, "covers": bool(books and books.covers_enabled),
             "identified": bool(cfg.get("contact")), **(client.gate.state() if client else {})},
            {"provider_id": "core:research-sources", "enabled": core is not None, "status": "ok" if core else core_status,
             "serving": "persisted records only (CourtListener, RECAP archive, GovInfo)"}]}, headers=headers)

    @router.get("/books/search")
    def book_search(q: str = Query(..., min_length=2, max_length=300),
                    field: str = Query(default="any", pattern="^(any|title|author|subject|isbn)$"),
                    limit: int = Query(default=10, ge=1, le=20), page: int = Query(default=1, ge=1, le=50)):
        return _call(_books().search, q, field=field, limit=limit, page=page)

    @router.get("/books/works/{olid}")
    def book_work(olid: str):
        return _call(_books().work, olid)

    @router.get("/books/works/{olid}/editions")
    def book_editions(olid: str, limit: int = Query(default=20, ge=1, le=50), offset: int = Query(default=0, ge=0, le=5000)):
        return _call(_books().editions, olid, limit=limit, offset=offset)

    @router.get("/books/editions/{olid}")
    def book_edition(olid: str):
        return _call(_books().edition, olid)

    @router.get("/books/isbn/{isbn}")
    def book_isbn(isbn: str):
        return _call(_books().by_isbn, isbn)

    @router.get("/books/covers/{cover_id}-{size}.jpg")
    def book_cover(cover_id: int, size: str):
        provider = _books()
        try:
            body, ctype = provider.cover(cover_id, size)
        except (NotFound, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Not found") from exc
        except ProviderUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(body, media_type=ctype, headers={"Cache-Control": "public, max-age=2592000", "X-Robots-Tag": "noindex"})

    @router.get("/records/{record_id}")
    def external_record(record_id: str):
        if core is None:
            raise HTTPException(status_code=404, detail="Not found")
        try:
            return JSONResponse({"record_contract": RECORD_CONTRACT, "item": core.get(record_id)}, headers=headers)
        except NotFound as exc:
            raise HTTPException(status_code=404, detail="Not found") from exc
        except ProviderThrottled as exc:
            raise HTTPException(status_code=429, detail="Core research sources are throttled; retry later",
                                headers={"Retry-After": str(exc.retry_after)}) from exc
        except (ProviderUnavailable, httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError) as exc:
            raise HTTPException(status_code=503, detail="Core research sources unavailable",
                                headers={"Retry-After": "60"}) from exc

    @router.get("/discover")
    def discover(q: str = Query(..., min_length=2, max_length=300), classes: str = Query(default="", max_length=300),
                 limit: int = Query(default=10, ge=1, le=20)):
        if books is None and not cfg.get("discovery"):  # Codex High: books-only releases answer with the books section
            raise HTTPException(status_code=404, detail="Not found")
        wanted = [c for c in (x.strip() for x in classes.split(",")) if c in RECORD_CLASSES]
        return JSONResponse(unified_discover(q, books=books, core=core, classes=wanted, limit=limit, core_status=core_status),
                            headers=headers)

    return router
