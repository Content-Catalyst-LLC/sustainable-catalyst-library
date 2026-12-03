"""SC-DISCOVERY-01 R3: Research Hub articles as a catalogue source.

Turns the Research Hub's *public* article views into ordinary Library catalogue records
(``object_type="research_article"``, ``source_key="research-hub"``) so the one scoring core
(``publication_recommendations``) can relate them to publications. No new index, store or engine.

Authority stays with Research:
  * only articles the Hub lists as released (``listed: true``) in a public-approved area, in a
    released state, become eligible records;
  * an article that is unlisted, withdrawn (404/410), superseded or malformed is removed from the
    catalogue on the next sync;
  * if the Hub cannot be read, nothing is changed (no mass removal on an outage), and WordPress
    still revalidates every Hub link at render time.

Identifiers: ``record_id = "research-hub:article:<slug>"``; the destination is the Hub page's own
canonical URL for the article, ``<hub page>?article=<slug>`` (as the Research bridge emits it).

Operation (disabled until configured):
    python -m app.research_hub_source --source <public articles API base> --hub-page <https URL ending in />
                                      [--apply]      # default is a dry run
Environment equivalents: SC_LIBRARY_RESEARCH_HUB_SOURCE, SC_LIBRARY_RESEARCH_HUB_PAGE.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from typing import Any

SOURCE_KEY = "research-hub"
OBJECT_TYPE = "research_article"
RECORD_PREFIX = "research-hub:article:"
DETAIL_SCHEMA = "sc-research-public-article/1.0"
RELEASED_STATES = ("published", "updated", "active-research")
KNOWN_STATES = RELEASED_STATES + ("superseded",)
SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_ARTICLES = 500
MAX_BODY_CHARS = 200_000
SOURCE_ENV = "SC_LIBRARY_RESEARCH_HUB_SOURCE"
PAGE_ENV = "SC_LIBRARY_RESEARCH_HUB_PAGE"


class SourceUnavailable(RuntimeError):
    """The Hub could not be read reliably; the caller must change nothing."""


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", value).strip()[:limit] if isinstance(value, str) else ""


def valid_slug(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 150 and SLUG_RE.fullmatch(value) is not None


def record_id_for(slug: str) -> str:
    if not valid_slug(slug):
        raise ValueError("invalid Research Hub slug")
    return RECORD_PREFIX + slug


def article_url(hub_page: str, slug: str) -> str:
    """The Hub's canonical URL for one listed article (matches the bridge's add_query_arg)."""
    return hub_page + "?article=" + slug


def check_hub_page(hub_page: str) -> str:
    if not re.fullmatch(r"https://[a-z0-9.-]+(?::\d+)?/(?:[a-z0-9-]+/)*", hub_page or ""):
        raise ValueError("hub page must be an https URL ending in '/'")
    return hub_page


def list_item_problem(item: Any) -> str | None:
    """Validate one entry of the public article list (contracts/public-article.schema.json)."""
    if not isinstance(item, dict):
        return "malformed"
    if not valid_slug(item.get("slug")) or not valid_slug(item.get("area_slug")):
        return "bad_identifier"
    if not _text(item.get("title"), 1000):
        return "no_title"
    if "visibility" in item and item.get("visibility") != "public-approved":
        return "not_public_approved"
    if item.get("state") not in KNOWN_STATES:
        return "unknown_state"
    if item.get("state") not in RELEASED_STATES:
        return "not_released"
    return None


def detail_problem(slug: str, detail: Any) -> str | None:
    """Validate the article view the Hub page itself renders (sc-research-public-article/1.0)."""
    if detail is None:
        return "withdrawn_or_missing"
    if not isinstance(detail, dict) or detail.get("schema") != DETAIL_SCHEMA:
        return "malformed"
    if detail.get("slug") != slug or not isinstance(detail.get("revision"), int) or not isinstance(detail.get("sections"), list):
        return "malformed"
    if detail.get("listed") is not True:
        return "not_listed"
    return None


def build_records(list_payload: Any, details: Mapping[str, Any], hub_page: str) -> tuple[list[dict[str, Any]], Counter]:
    """Catalogue packets for every eligible article, plus counted exclusion reasons.

    ``details`` maps slug -> the article view (dict) or None when the Hub answered 404/410.
    """
    check_hub_page(hub_page)
    if not isinstance(list_payload, dict) or not isinstance(list_payload.get("items"), list):
        raise SourceUnavailable("article list is malformed")
    records: list[dict[str, Any]] = []
    excluded: Counter = Counter()
    seen: set[str] = set()
    for item in list_payload["items"][:MAX_ARTICLES]:
        problem = list_item_problem(item)
        slug = item.get("slug") if isinstance(item, dict) else None
        if problem is None and slug in seen:
            problem = "duplicate"
        if problem is None:
            problem = detail_problem(slug, details.get(slug))
        if problem:
            excluded[problem] += 1
            continue
        seen.add(slug)
        detail = details[slug]
        area = detail.get("area") if isinstance(detail.get("area"), dict) else {}
        area_title = _text(area.get("title"), 300) or item["area_slug"]
        body = "\n\n".join(
            part for section in detail["sections"] if isinstance(section, dict)
            for part in (_text(section.get("heading"), 300), _text(section.get("body"), 60000)) if part
        )[:MAX_BODY_CHARS]
        records.append({
            "record_id": record_id_for(slug),
            "source_key": SOURCE_KEY,
            "object_type": OBJECT_TYPE,
            "title": _text(detail.get("title"), 1000) or _text(item.get("title"), 1000),
            "canonical_url": article_url(hub_page, slug),
            "abstract": _text(detail.get("summary"), 10000) or _text(item.get("summary"), 10000),
            "body_text": body,
            "language": "en",
            "visibility": "public",
            "publication_status": "published",
            "published_at": _text(detail.get("releasedAt"), 40) or None,
            "source_updated_at": _text(item.get("updated_at"), 40) or _text(detail.get("releasedAt"), 40) or None,
            "authors": [],
            "topics": [area_title],
            "tags": [],
            "identifiers": {"research_slug": slug, "research_area": item["area_slug"]},
            "metadata": {
                "research_listed": True,
                "research_visibility": "public-approved",
                "research_state": item["state"],
                "research_version": _text(item.get("version"), 64),
                "research_revision": detail["revision"],
                "research_area_title": area_title,
            },
        })
    return records, excluded


def plan(existing_ids: Iterable[str], records: list[dict[str, Any]]) -> dict[str, list[str]]:
    """What a sync would do: upsert every eligible record, delete Hub records no longer eligible."""
    keep = {r["record_id"] for r in records}
    existing = {rid for rid in existing_ids if rid.startswith(RECORD_PREFIX)}
    return {"upsert": sorted(keep), "delete": sorted(existing - keep)}


# ---------------------------------------------------------------------------
# Reading the Hub (public routes only) and applying to the catalogue
# ---------------------------------------------------------------------------

Fetch = Callable[[str], tuple[int, Any]]


def http_fetch(timeout: float = 15.0) -> Fetch:
    import httpx  # backend dependency; imported lazily so the module stays importable in tests

    client = httpx.Client(timeout=timeout, follow_redirects=False, headers={"Accept": "application/json"})

    def fetch(url: str) -> tuple[int, Any]:
        response = client.get(url)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, None

    return fetch


def read_hub(source: str, fetch: Fetch) -> tuple[Any, dict[str, Any]]:
    """Read the public list and each listed article. Any doubt about the list aborts the sync."""
    base = source.rstrip("/")
    status, payload = fetch(base + "/articles")
    if status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise SourceUnavailable(f"article list unavailable (HTTP {status})")
    details: dict[str, Any] = {}
    for item in payload["items"][:MAX_ARTICLES]:
        slug = item.get("slug") if isinstance(item, dict) else None
        if not valid_slug(slug) or slug in details:
            continue
        code, body = fetch(f"{base}/articles/{slug}")
        if code in (404, 410):
            details[slug] = None
        elif code == 200:
            details[slug] = body
        else:
            raise SourceUnavailable(f"article {slug} unavailable (HTTP {code})")
    return payload, details


def _existing_ids() -> list[str]:
    from .db import get_pool

    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT record_id FROM library_records WHERE source_key = %s", (SOURCE_KEY,))
        return [row["record_id"] for row in cur.fetchall()]


def apply(records: list[dict[str, Any]], deletions: list[str]) -> dict[str, Any]:
    from .models import RecordBatch
    from .repository import delete_record, ingest_records

    result: dict[str, Any] = {"upserted": 0, "deleted": 0}
    if records:
        batch = RecordBatch.model_validate({
            "schema": "sc-library-backend-ingest/1.0",
            "source": {"source_key": SOURCE_KEY, "name": "Research Hub", "source_type": "research-hub"},
            "records": records,
        })
        digest = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
        result["ingest"] = ingest_records(batch, digest)
        result["upserted"] = len(records)
    for record_id in deletions:
        result["deleted"] += 1 if delete_record(record_id) else 0
    return result


def sync(source: str, hub_page: str, *, do_apply: bool = False, fetch: Fetch | None = None,
         existing_ids: Iterable[str] | None = None) -> dict[str, Any]:
    payload, details = read_hub(source, fetch or http_fetch())
    records, excluded = build_records(payload, details, hub_page)
    existing = list(existing_ids) if existing_ids is not None else _existing_ids()
    actions = plan(existing, records)
    report: dict[str, Any] = {
        "schema": "sc-library-research-hub-sync/1.0",
        "applied": False,
        "listed_articles": len(records),
        "excluded": dict(excluded),
        "plan": actions,
    }
    if do_apply:
        report["result"] = apply(records, actions["delete"])
        report["applied"] = True
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", default=os.environ.get(SOURCE_ENV, ""))
    ap.add_argument("--hub-page", default=os.environ.get(PAGE_ENV, ""))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    if not args.source or not args.hub_page:
        print(json.dumps({"state": "not_configured"}))
        return 0
    try:
        report = sync(args.source, args.hub_page, do_apply=args.apply)
    except SourceUnavailable as exc:
        print(json.dumps({"state": "source_unavailable", "detail": str(exc), "changed": False}))
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
