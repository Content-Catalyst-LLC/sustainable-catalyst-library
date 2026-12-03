"""Identifier normalisation: DOIs and URLs.

DOIs are case-insensitive (DOI Handbook 2.4); the normal form is lowercase with resolver and "doi:" prefixes removed,
percent-decoding applied once, and trailing sentence punctuation removed. Compatible with the Library backend's
`citation_graph.normalize_identifier('doi', ...)` for clean DOIs, so stored citation keys agree.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

DOI_PATTERN = re.compile(r'10\.\d{4,9}/[^\s"<>]+', re.IGNORECASE)
_DOI_FULL = re.compile(r'^10\.\d{4,9}/\S+$')
# Visible text and decoded hrefs never contain markup, so "<" and ">" may be part of a DOI there (SICI DOIs such as
# 10.1002/(SICI)1099-0984(199603)10:1<61::AID-PER246>3.0.CO;2-D, often percent-encoded as %3C/%3E in links).
# DOI_PATTERN keeps excluding them because the validator applies it to raw HTML.
_DOI_IN_TEXT = re.compile(r'10\.\d{4,9}/[^\s"]+', re.IGNORECASE)
_DOI_PREFIX = re.compile(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*|urn:doi:)', re.IGNORECASE)
_TRAILING = '.,;:\'"]>}'
_TRACKING = re.compile(r'^(utm_[a-z]+|fbclid|gclid|mc_cid|mc_eid|ref|source)$', re.IGNORECASE)


def normalize_doi(value: str | None) -> str | None:
    """Return the normal form of a DOI, or None when the value is not a DOI."""
    raw = unquote(' '.join(str(value or '').split())).strip()
    raw = _DOI_PREFIX.sub('', raw).strip()
    while raw and raw[-1] in _TRAILING:
        raw = raw[:-1]
    while raw.endswith(')') and raw.count(')') > raw.count('('):  # "(see doi:10.1/x)" keeps balanced parentheses
        raw = raw[:-1]
    raw = raw.lower()
    return raw if _DOI_FULL.match(raw) else None


def dois_in(text: str | None) -> list[str]:
    """Distinct normalised DOIs found in free text or in an href, in order of first appearance."""
    out: list[str] = []
    for match in _DOI_IN_TEXT.finditer(unquote(str(text or ''))):
        doi = normalize_doi(match.group(0))
        if doi and doi not in out:
            out.append(doi)
    return out


def normalize_url(href: str | None, base: str = '') -> str | None:
    """Absolute http(s) URL, lowercase host without "www.", no fragment, tracking parameters removed.
    Returns None for anchors, mailto:, javascript: and other non-web links."""
    href = str(href or '').strip()
    if not href or href.startswith('#'):
        return None
    parts = urlsplit(urljoin(base, href))
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        return None
    host = parts.netloc.lower()
    host = host[4:] if host.startswith('www.') else host
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k)])
    path = parts.path.rstrip('/') or '/'  # "/a/b" and "/a/b/" identify the same resource
    return urlunsplit(('https', host, path, query, ''))


def site_path(url: str | None, hosts: frozenset[str] | set[str]) -> str | None:
    """Path of a normalised URL on one of the given site hosts ("/slug/"), else None."""
    if not url:
        return None
    parts = urlsplit(url)
    if parts.netloc not in hosts:
        return None
    return parts.path.rstrip('/') + '/'
