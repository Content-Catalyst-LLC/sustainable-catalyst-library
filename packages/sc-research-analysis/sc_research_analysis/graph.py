"""Citation graph construction from extracted entries.

Nodes
    internal   a Sustainable Catalyst publication           id "sc:<post_id>"
    doi        an external work identified by a DOI          id "doi:<normalised doi>"
    url        an external web resource identified by URL    id "url:<normalised url>"
    text       a reference with no identifier                id "text:<sha256 of normalised text>"[:24]
               (preserved, never merged by similarity; only byte-identical normalised text dedupes)

External nodes carry `external: True` and are never represented as Sustainable Catalyst works. A DOI that is
also an internal publication's DOI resolves to the internal node.

Edges (directed, citing -> cited)
    cites       from a `citation` entry (bibliography sections)
    recommends  from a `further_reading` entry (kept apart: a reading recommendation is not a citation)
Navigational and contextual links never become edges.

Every edge keeps the evidence of every entry that produced it (page, section, ordinal, text, hash, line), so each
relationship can be traced to the original text. Duplicate entries pointing at the same target collapse into one
edge with several evidence items.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from urllib.parse import urlsplit

from .identifiers import normalize_url, site_path
from .references import EXTRACTOR_VERSION, Entry

GRAPH_SCHEMA = 'sc-research-citation-graph/1.0'
EDGE_KIND = {'citation': 'cites', 'further_reading': 'recommends'}
_NORM_TEXT = re.compile(r'[\W_]+', re.UNICODE)
_BIBLIOGRAPHIC_DATE = re.compile(r'\((?:1[5-9]|20)\d{2}[a-z]?\)|\b(?:1[5-9]|20)\d{2}\b|\bn\.\s?d\.', re.IGNORECASE)


@dataclass
class Node:
    id: str
    type: str                       # internal | doi | url | text
    external: bool
    label: str = ''
    post_id: int | None = None
    field: str = ''
    identifier: str = ''


@dataclass
class Edge:
    source: str
    target: str
    relation: str                   # cites | recommends
    evidence: list[dict] = field(default_factory=list)


@dataclass
class Graph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: dict[tuple[str, str, str], Edge] = field(default_factory=dict)
    stats: dict[str, int] = field(default_factory=dict)

    def bump(self, key: str, n: int = 1) -> None:
        self.stats[key] = self.stats.get(key, 0) + n

    def out(self, node_id: str, relation: str = 'cites') -> set[str]:
        return {e.target for (s, _t, r), e in self.edges.items() if s == node_id and r == relation}

    def to_dict(self) -> dict:
        return {'schema': GRAPH_SCHEMA, 'extractor': EXTRACTOR_VERSION,
                'nodes': [vars(n) for n in sorted(self.nodes.values(), key=lambda n: n.id)],
                'edges': [{'source': e.source, 'target': e.target, 'relation': e.relation, 'evidence': e.evidence}
                          for e in sorted(self.edges.values(), key=lambda e: (e.source, e.relation, e.target))],
                'stats': dict(sorted(self.stats.items()))}


def text_key(text: str) -> str:
    return 'text:' + hashlib.sha256(_NORM_TEXT.sub(' ', text.casefold()).strip().encode()).hexdigest()[:24]


class GraphBuilder:
    """Accumulates pages into one graph.

    publications: {post_id: {"url": canonical url, "title": str, "field": str, "doi": optional DOI}}
    site_hosts:   hosts whose paths identify internal publications (e.g. {"sustainablecatalyst.com"})
    """

    def __init__(self, publications: dict[int, dict], site_hosts: set[str]):
        self.g = Graph()
        self.hosts = frozenset(site_hosts)
        self.by_path: dict[str, int] = {}
        self.by_doi: dict[str, int] = {}
        for pid, pub in publications.items():
            path = site_path(normalize_url(pub['url']), self.hosts)
            if path:
                self.by_path[path] = pid
            if pub.get('doi'):
                self.by_doi[pub['doi']] = pid
            self.g.nodes[f'sc:{pid}'] = Node(f'sc:{pid}', 'internal', False, pub.get('title', ''), pid,
                                             pub.get('field', ''), pub['url'])

    def _target(self, entry: Entry, ambiguous: frozenset[str] = frozenset()) -> list[tuple[str, Node | None, str]]:
        """Targets for one entry, most specific identifier first: DOI, internal page, URL, then text."""
        found: list[tuple[str, Node | None, str]] = []
        for doi in entry.dois:
            if doi in self.by_doi:
                found.append((f'sc:{self.by_doi[doi]}', None, 'doi->internal'))
            else:
                found.append((f'doi:{doi}', Node(f'doi:{doi}', 'doi', True, entry.text[:300], identifier=doi), 'doi'))
        if found:
            return found[:1] if len(entry.dois) == 1 else found  # several DOIs in one entry: each is a distinct work
        site_pages = 0
        for href in entry.hrefs:
            path = site_path(href, self.hosts)
            if path is not None:
                if path in self.by_path:
                    if not _BIBLIOGRAPHIC_DATE.search(entry.text):
                        self.g.bump('internal_links_without_bibliographic_form')
                        return []  # a note such as "Series position: ..." that links a sibling article, not a citation
                    return [(f'sc:{self.by_path[path]}', None, 'internal-link')]
                site_pages += 1
                continue  # a site page that is not a publication (hub, category): not a citable work
            if 'doi.org/' in href:
                continue
            if href in ambiguous or urlsplit(href).path in ('', '/'):
                self.g.bump('urls_not_used_as_identity')
                continue  # a site root, or a link several different entries share: evidence, not identity
            return [(f'url:{href}', Node(f'url:{href}', 'url', True, entry.text[:300], identifier=href), 'url')]
        if site_pages:
            return []  # only links to non-publication site pages: navigation inside a reference list
        if entry.text:
            key = text_key(entry.text)
            return [(key, Node(key, 'text', True, entry.text[:300]), 'text')]
        return []

    def add_page(self, post_id: int, page_url: str, entries: list[Entry]) -> None:
        source = f'sc:{post_id}'
        texts_by_href: dict[str, set[str]] = {}
        for entry in entries:
            if entry.kind in EDGE_KIND:
                for href in entry.hrefs:
                    texts_by_href.setdefault(href, set()).add(entry.text_sha256)
        ambiguous = frozenset(h for h, t in texts_by_href.items() if len(t) > 1)
        for entry in entries:
            self.g.bump(f'entries_{entry.kind}')
            relation = EDGE_KIND.get(entry.kind)
            if not relation:
                continue
            targets = self._target(entry, ambiguous)
            if not targets:
                self.g.bump('entries_navigation_in_reference_section' if entry.hrefs else 'entries_without_target')
            for target_id, node, how in targets:
                if target_id == source:
                    self.g.bump('self_citations_dropped')
                    continue
                if node is not None and target_id not in self.g.nodes:
                    self.g.nodes[target_id] = node
                key = (source, target_id, relation)
                edge = self.g.edges.get(key)
                if edge is None:
                    edge = self.g.edges[key] = Edge(source, target_id, relation)
                else:
                    self.g.bump('duplicate_entries_merged')
                self.g.bump(f'resolved_{relation}_{how}')
                edge.evidence.append({'page': page_url, 'section': entry.section, 'ordinal': entry.ordinal,
                                      'text': entry.text, 'text_sha256': entry.text_sha256, 'line': entry.line,
                                      'hrefs': entry.hrefs, 'dois': entry.dois, 'resolved_by': how})

    def graph(self) -> Graph:
        return self.g

