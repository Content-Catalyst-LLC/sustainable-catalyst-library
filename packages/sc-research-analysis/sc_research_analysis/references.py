"""Reference extraction from publication HTML, with provenance.

Only the article body is read: the element whose class contains `entry-content` (WordPress), or the whole document
when the caller passes `content_selector=None`. Inside it, every entry is classified by the section it sits in:

    citation         an entry under a bibliography heading (References, Bibliography, Works Cited, Sources, ...)
    further_reading  an entry under "Further Reading" (a recommendation, not a citation)
    navigational     an entry under "Related Reading", the R1 related-publications block, back-to-top links,
                     table-of-contents style lists; never a scholarly relationship
    contextual       a link or DOI inside the article prose

Every entry keeps the original evidence: the section heading as written, the entry's ordinal in that section, the
exact visible text, its SHA-256, the source line and column, and every href. Nothing is inferred from text alone:
links come from href attributes, DOIs from href attributes or the visible text.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser

from .identifiers import dois_in, normalize_url

EXTRACTOR_VERSION = 'sc-reference-extractor/1.0'

SECTION_KINDS: dict[str, str] = {
    'references': 'citation', 'reference list': 'citation', 'bibliography': 'citation', 'works cited': 'citation',
    'sources': 'citation', 'sources cited': 'citation', 'literature cited': 'citation', 'citations': 'citation',
    'further reading': 'further_reading', 'suggested reading': 'further_reading', 'recommended reading': 'further_reading',
    'related reading': 'navigational', 'related articles': 'navigational', 'related publications': 'navigational',
    'contents': 'navigational', 'table of contents': 'navigational', 'on this page': 'navigational',
}
# Site navigation components inside the article body (never scholarly relationships). Content components such as
# cc-source-* (primary-source quotations), cc-method-*, cc-example-* and cc-table-* stay in scope.
SKIP_CLASSES = ('sc-related-publications', 'cc-back-to-top', 'cc-series-strip', 'cc-pillar-gateway', 'cc-pillar-link',
                'cc-github-repo', 'sharedaddy', 'jp-relatedposts', 'wp-block-navigation')
SKIP_TAGS = {'script', 'style', 'nav', 'noscript', 'template', 'svg', 'button', 'form'}
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


_BACK = re.compile(r'^(back to top|top|return to top)\b', re.IGNORECASE)


def not_a_reference(text: str) -> bool:
    """An entry in a bibliography section that is plainly not a bibliographic entry: a lead-in line ending with a
    colon, a back-to-top link label, or fewer than two words (code-fence debris, stray symbols)."""
    t = re.sub(r'\s+', ' ', text).strip()
    if dois_in(t):
        return False  # an identifier makes it a reference, however terse
    words = re.findall(r'[^\W\d_]{2,}', t)
    return not t or t.endswith(':') or bool(_BACK.match(t)) or len(words) < 2


def _heading_kind(text: str) -> str | None:
    key = re.sub(r'^[\d.\s]+', '', re.sub(r'\s+', ' ', text).strip().rstrip(':').lower())
    return SECTION_KINDS.get(key)


@dataclass
class Entry:
    kind: str                 # citation | further_reading | navigational | contextual | non_reference
    section: str              # heading text as written ("" before the first heading)
    ordinal: int              # 1-based position within the section (entries) or within the page (contextual links)
    text: str                 # exact visible text of the entry (whitespace collapsed)
    text_sha256: str
    line: int                 # source position of the entry's opening tag
    col: int
    hrefs: list[str] = field(default_factory=list)   # normalised absolute URLs, in order
    dois: list[str] = field(default_factory=list)    # normalised DOIs from hrefs and visible text

    def as_dict(self) -> dict:
        return asdict(self)


class _Parser(HTMLParser):
    def __init__(self, base_url: str, content_class: str | None):
        super().__init__(convert_charrefs=True)
        self.base, self.content_class = base_url, content_class
        self.stack: list[tuple[str, bool]] = []       # (tag, opens a region: content / skip)
        self.in_content = content_class is None
        self.content_depth = 0
        self.skip_depth = 0
        self.section, self.section_kind = '', None
        self.heading: list[str] | None = None
        self.entry: dict | None = None                # open <li>/<p> in a classified section
        self.entry_tag = ''
        self.counters: dict[str, int] = {}
        self.link: dict | None = None                 # open <a> in prose
        self.prose_links = 0
        self.entries: list[Entry] = []

    # -- structure ----------------------------------------------------------------------------------------------
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = a.get('class') or ''
        if tag in VOID:
            return
        opens_content = (not self.in_content and self.content_class is not None
                         and self.content_class in classes.split())
        opens_skip = self.in_content and (tag in SKIP_TAGS or tag == 'aside' and 'sc-related' in classes
                                          or any(c in classes for c in SKIP_CLASSES))
        self.stack.append((tag, opens_content or opens_skip))
        if opens_content:
            self.in_content, self.content_depth = True, len(self.stack)
            return
        if opens_skip:
            self.skip_depth = self.skip_depth or len(self.stack)
        if not self.in_content or self.skip_depth:
            return
        if tag in ('h2', 'h3', 'h4'):
            self.heading = []
            return
        if self.section_kind and self.entry is None and tag in ('li', 'p', 'dd'):
            self.counters[self.section] = self.counters.get(self.section, 0) + 1
            line, col = self.getpos()
            self.entry = {'text': [], 'hrefs': [], 'line': line, 'col': col, 'ordinal': self.counters[self.section]}
            self.entry_tag = tag
            return
        if tag == 'a':
            href = normalize_url(a.get('href'), self.base)
            if self.entry is not None:
                if href and href not in self.entry['hrefs']:
                    self.entry['hrefs'].append(href)
            elif href:
                line, col = self.getpos()
                self.link = {'href': href, 'text': [], 'line': line, 'col': col}

    def handle_endtag(self, tag):
        if tag in VOID or not self.stack:
            return
        # tolerate unclosed children: pop to the matching tag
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
        if tag in ('h2', 'h3', 'h4') and self.heading is not None:
            text = re.sub(r'\s+', ' ', ''.join(self.heading)).strip()
            kind = _heading_kind(text)
            if tag == 'h2' or kind:                     # an h2 always starts a new section
                self._finish_entry()
                self.section, self.section_kind = text, kind
            self.heading = None
        elif self.entry is not None and tag == self.entry_tag:
            self._finish_entry()
        elif tag == 'a' and self.link is not None:
            self._finish_link()

    def handle_data(self, data):
        if not self.in_content or self.skip_depth:
            return
        if self.heading is not None:
            self.heading.append(data)
        if self.entry is not None:
            self.entry['text'].append(data)
        elif self.link is not None:
            self.link['text'].append(data)
        elif self.heading is None and dois_in(data):  # a bare DOI in prose
            line, col = self.getpos()
            self._emit('contextual', self.section, self._next_prose(), data, [], line, col)

    # -- entries ------------------------------------------------------------------------------------------------
    def _next_prose(self) -> int:
        self.prose_links += 1
        return self.prose_links

    def _emit(self, kind, section, ordinal, raw_text, hrefs, line, col):
        text = re.sub(r'\s+', ' ', ''.join(raw_text) if isinstance(raw_text, list) else raw_text).strip()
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
        kind = self.section_kind or 'contextual'
        if kind in ('citation', 'further_reading') and not e['hrefs'] and not_a_reference(''.join(e['text'])):
            kind = 'non_reference'
        self._emit(kind, self.section, e['ordinal'], e['text'], e['hrefs'], e['line'], e['col'])

    def _finish_link(self):
        link, self.link = self.link, None
        self._emit('contextual', self.section, self._next_prose(), link['text'], [link['href']], link['line'], link['col'])


def extract(html: str, base_url: str, *, content_class: str | None = 'entry-content') -> list[Entry]:
    """Extract classified entries from one publication page. Deterministic for a given input."""
    parser = _Parser(base_url, content_class)
    parser.feed(html)
    parser.close()
    parser._finish_entry()
    return parser.entries
