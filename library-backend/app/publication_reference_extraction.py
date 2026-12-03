"""Bibliography extraction from published Sustainable Catalyst pages, as a producer for `library_citations`.

SC-DISCOVERY-01 B1 (reconciliation 2026-12-03; owner decisions D-A, D-C). This module does not add a store, graph
or identifier scheme: every relationship it finds is written through `citation_graph.upsert_citation` with
`extraction_method="parser"`, identifiers are normalised by `source_identity_resolution`, and external works stay
on the existing unresolved-identifier path (`cited_record_id` NULL). Nothing here creates public pages.

Entry classification (only the article body: the element whose class contains `entry-content`):

    citation         an entry under a bibliography heading (References, Bibliography, Works Cited, Sources, ...)
    further_reading  an entry under "Further Reading" (a recommendation, not a citation)
    navigational     Related Reading, the related-publications block, back-to-top, series strips, contents lists
    contextual       a link or DOI in the article prose
    non_reference    a line inside a bibliography that is plainly not a reference (lead-in ending ":", "Back to top")

Only `citation` (relation `cites`) and `further_reading` (relation `recommends`) become rows. A citation records
that a reference is documented in the article; it never says the cited work agrees with, supports or is supported
by the article.

Validated on a 50-page development sample and a 49-page held-out sample (self-reviewed, owner review pending):
docs/architecture/SC-DISCOVERY-01-R5-CITATIONS.md on Library PR #32.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.parse import urljoin, urlsplit

from .source_identity_resolution import dois_in, normalize_url

EXTRACTOR_VERSION = "sc-library-reference-extractor/1.0"
RELATION_FOR_KIND = {"citation": "cites", "further_reading": "recommends"}

SECTION_KINDS: dict[str, str] = {
    "references": "citation", "reference list": "citation", "bibliography": "citation", "works cited": "citation",
    "sources": "citation", "sources cited": "citation", "literature cited": "citation", "citations": "citation",
    "further reading": "further_reading", "suggested reading": "further_reading", "recommended reading": "further_reading",
    "related reading": "navigational", "related articles": "navigational", "related publications": "navigational",
    "contents": "navigational", "table of contents": "navigational", "on this page": "navigational",
}
# Site navigation components inside the article body. Content components (cc-source-*, cc-method-*, ...) stay.
SKIP_CLASSES = ("sc-related-publications", "cc-back-to-top", "cc-series-strip", "cc-pillar-gateway", "cc-pillar-link",
                "cc-github-repo", "sharedaddy", "jp-relatedposts", "wp-block-navigation")
SKIP_TAGS = {"script", "style", "nav", "noscript", "template", "svg", "button", "form"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_BACK = re.compile(r"^(back to (the )?top|top|return to top)\b", re.I)
_BIBLIOGRAPHIC_DATE = re.compile(r"\((?:1[5-9]|20)\d{2}[a-z]?\)|\b(?:1[5-9]|20)\d{2}\b|\bn\.\s?d\.", re.I)


def _absolute_url(href: str | None, base: str) -> str | None:
    href = str(href or "").strip()
    if not href or href.startswith("#"):
        return None
    return normalize_url(urljoin(base, href))


def not_a_reference(text: str) -> bool:
    t = re.sub(r"\s+", " ", text).strip()
    if dois_in(t):
        return False
    words = re.findall(r"[^\W\d_]{2,}", t)
    return not t or t.endswith(":") or bool(_BACK.match(t)) or len(words) < 2


def _heading_kind(text: str) -> str | None:
    key = re.sub(r"^[\d.\s]+", "", re.sub(r"\s+", " ", text).strip().rstrip(":").lower())
    return SECTION_KINDS.get(key)


@dataclass
class Entry:
    kind: str
    section: str
    ordinal: int
    text: str
    text_sha256: str
    line: int
    col: int
    hrefs: list[str] = field(default_factory=list)
    dois: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class _Parser(HTMLParser):
    def __init__(self, base_url: str, content_class: str | None):
        super().__init__(convert_charrefs=True)
        self.base, self.content_class = base_url, content_class
        self.stack: list[tuple[str, bool]] = []
        self.in_content = content_class is None
        self.content_depth = 0
        self.skip_depth = 0
        self.section, self.section_kind = "", None
        self.heading: list[str] | None = None
        self.entry: dict[str, Any] | None = None
        self.entry_tag = ""
        self.counters: dict[str, int] = {}
        self.link: dict[str, Any] | None = None
        self.prose_links = 0
        self.entries: list[Entry] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = a.get("class") or ""
        if tag in VOID:
            return
        opens_content = (not self.in_content and self.content_class is not None
                         and self.content_class in classes.split())
        opens_skip = self.in_content and (tag in SKIP_TAGS or tag == "aside" and "sc-related" in classes
                                          or any(c in classes for c in SKIP_CLASSES))
        self.stack.append((tag, opens_content or opens_skip))
        if opens_content:
            self.in_content, self.content_depth = True, len(self.stack)
            return
        if opens_skip:
            self.skip_depth = self.skip_depth or len(self.stack)
        if not self.in_content or self.skip_depth:
            return
        if tag in ("h2", "h3", "h4"):
            self.heading = []
            return
        if self.section_kind and self.entry is None and tag in ("li", "p", "dd"):
            self.counters[self.section] = self.counters.get(self.section, 0) + 1
            line, col = self.getpos()
            self.entry = {"text": [], "hrefs": [], "line": line, "col": col, "ordinal": self.counters[self.section]}
            self.entry_tag = tag
            return
        if tag == "a":
            href = _absolute_url(a.get("href"), self.base)
            if self.entry is not None:
                if href and href not in self.entry["hrefs"]:
                    self.entry["hrefs"].append(href)
            elif href:
                line, col = self.getpos()
                self.link = {"href": href, "text": [], "line": line, "col": col}

    def handle_endtag(self, tag):
        if tag in VOID or not self.stack:
            return
        idx = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i][0] == tag), None)
        if idx is None:
            return
        depth = idx + 1
        while len(self.stack) >= depth:
            t, _ = self.stack.pop()
            self._close(t, len(self.stack) + 1)

    def _close(self, tag, depth):
        if self.skip_depth and depth == self.skip_depth:
            self.skip_depth = 0
            return
        if self.in_content and self.content_class is not None and depth == self.content_depth:
            self._finish_entry()
            self.in_content = False
            return
        if self.skip_depth or not self.in_content:
            return
        if tag in ("h2", "h3", "h4") and self.heading is not None:
            text = re.sub(r"\s+", " ", "".join(self.heading)).strip()
            kind = _heading_kind(text)
            if tag == "h2" or kind:
                self._finish_entry()
                self.section, self.section_kind = text, kind
            self.heading = None
        elif self.entry is not None and tag == self.entry_tag:
            self._finish_entry()
        elif tag == "a" and self.link is not None:
            self._finish_link()

    def handle_data(self, data):
        if not self.in_content or self.skip_depth:
            return
        if self.heading is not None:
            self.heading.append(data)
        if self.entry is not None:
            self.entry["text"].append(data)
        elif self.link is not None:
            self.link["text"].append(data)
        elif self.heading is None and dois_in(data):
            line, col = self.getpos()
            self._emit("contextual", self.section, self._next_prose(), data, [], line, col)

    def _next_prose(self) -> int:
        self.prose_links += 1
        return self.prose_links

    def _emit(self, kind, section, ordinal, raw_text, hrefs, line, col):
        text = re.sub(r"\s+", " ", "".join(raw_text) if isinstance(raw_text, list) else raw_text).strip()
        dois: list[str] = []
        for source in [*hrefs, text]:
            for d in dois_in(source):
                if d not in dois:
                    dois.append(d)
        if not text and not hrefs:
            return
        self.entries.append(Entry(kind, section, ordinal, text, hashlib.sha256(text.encode()).hexdigest(), line, col,
                                  list(hrefs), dois))

    def _finish_entry(self):
        if self.entry is None:
            return
        e, self.entry = self.entry, None
        kind = self.section_kind or "contextual"
        if kind in ("citation", "further_reading") and not e["hrefs"] and not_a_reference("".join(e["text"])):
            kind = "non_reference"
        self._emit(kind, self.section, e["ordinal"], e["text"], e["hrefs"], e["line"], e["col"])

    def _finish_link(self):
        link, self.link = self.link, None
        self._emit("contextual", self.section, self._next_prose(), link["text"], [link["href"]], link["line"], link["col"])


def extract(html: str, base_url: str, *, content_class: str | None = "entry-content") -> list[Entry]:
    """Classified entries for one publication page. Deterministic for a given input."""
    parser = _Parser(base_url, content_class)
    parser.feed(html)
    parser.close()
    parser._finish_entry()
    return parser.entries


def _site_path(url: str, hosts: frozenset[str]) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    if host not in hosts:
        return None
    return parts.path.rstrip("/") + "/"


def citation_payloads(record_id: str, page_url: str, entries: Iterable[Entry], *, site_hosts: Iterable[str],
                      publication_paths: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Turn extracted entries into `CitationCreateRequest` payloads for one citing publication.

    publication_paths: {"/slug/": library record_id} for published Sustainable Catalyst publications.
    Returns (payloads, stats). Identity rules (from the R5 validation):
      DOI first (several DOIs in one entry: one payload each); then a link to a publication on this site, which
      counts only when the entry has a bibliographic date (a "Series position: ..." note is not a citation); then an
      external URL, unless it is a site root or shared by entries with different text on the same page (a
      publisher home page is evidence, not identity); otherwise the reference text alone (unresolved, `other`).
    """
    hosts = frozenset(h.removeprefix("www.") for h in site_hosts)
    entries = list(entries)
    stats: dict[str, int] = {}

    def bump(key: str) -> None:
        stats[key] = stats.get(key, 0) + 1

    texts_by_href: dict[str, set[str]] = {}
    for e in entries:
        if e.kind in RELATION_FOR_KIND:
            for h in e.hrefs:
                texts_by_href.setdefault(h, set()).add(e.text_sha256)
    ambiguous = {h for h, t in texts_by_href.items() if len(t) > 1}
    self_path = _site_path(normalize_url(page_url) or page_url, hosts)
    payloads: list[dict[str, Any]] = []
    for e in entries:
        bump(f"entries_{e.kind}")
        relation = RELATION_FOR_KIND.get(e.kind)
        if not relation:
            continue
        targets: list[tuple[str | None, str, str, str]] = []  # (cited_record_id, identifier_type, value, resolved_by)
        for doi in e.dois:
            targets.append((None, "doi", doi, "doi"))
        if not targets:
            site_pages = 0
            for href in e.hrefs:
                path = _site_path(href, hosts)
                if path is not None:
                    if path in publication_paths:
                        if path == self_path:
                            bump("self_citations_dropped")
                            break
                        if not _BIBLIOGRAPHIC_DATE.search(e.text):
                            bump("internal_links_without_bibliographic_form")
                            break
                        targets.append((publication_paths[path], "url", href, "internal-link"))
                        break
                    site_pages += 1
                    continue
                if "doi.org/" in href:
                    continue
                if href in ambiguous or urlsplit(href).path in ("", "/"):
                    bump("urls_not_used_as_identity")
                    continue
                targets.append((None, "url", href, "url"))
                break
            else:
                if not site_pages and e.text:
                    targets.append((None, "other", "", "text"))
        if not targets:
            bump("entries_without_target")
        for cited, id_type, value, how in targets:
            bump(f"{relation}_{how}")
            payloads.append({
                "citing_record_id": record_id,
                "cited_record_id": cited,
                "identifier_type": id_type,
                "identifier_value": value,
                "raw_citation": e.text,
                "relation_type": relation,
                "extraction_method": "parser",
                "confidence": 1.0,
                "locator": f"{e.section}#{e.ordinal}"[:500],
                "metadata": {"extractor": EXTRACTOR_VERSION, "page_url": page_url, "section": e.section,
                             "ordinal": e.ordinal, "text_sha256": e.text_sha256, "line": e.line, "col": e.col,
                             "hrefs": e.hrefs, "dois": e.dois, "resolved_by": how,
                             "external_work": cited is None},
            })
    return payloads, stats


def ingest_publication_references(record_id: str, page_url: str, html: str, *, site_hosts: Iterable[str],
                                  publication_paths: dict[str, str], dry_run: bool = True) -> dict[str, Any]:
    """Extract one page and write its references through `upsert_citation`.

    Re-running is idempotent (the citation key is stable). Rows this producer wrote earlier for the same citing
    record that are no longer on the page are removed; rows from any other extraction method are never touched.
    dry_run (default) returns the payloads without touching the database.
    """
    payloads, stats = citation_payloads(record_id, page_url, extract(html, page_url), site_hosts=site_hosts,
                                        publication_paths=publication_paths)
    result: dict[str, Any] = {"schema": "sc-library-reference-ingest/1.0", "extractor": EXTRACTOR_VERSION,
                              "record_id": record_id, "dry_run": dry_run, "payloads": len(payloads), "stats": stats}
    if dry_run:
        result["items"] = payloads
        return result
    from .citation_graph import CitationCreateRequest, upsert_citation
    from .db import get_pool

    keys: list[str] = []
    for p in payloads:
        row = upsert_citation(CitationCreateRequest(**p))["citation"]
        keys.append(str(row["citation_key"]).strip())
    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM library_citations WHERE citing_record_id=%s AND extraction_method='parser' "
            "AND NOT (citation_key = ANY(%s))",
            (record_id, keys),
        )
        result["removed_stale"] = cur.rowcount
        conn.commit()
    result["written"] = len(keys)
    return result
