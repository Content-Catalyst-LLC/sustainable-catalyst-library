"""Explained publication recommendations, a reusable Library capability (SC-DISCOVERY-01).

The catalogue (``library_records``) is the only data source; this module adds no
catalogue, graph store, taxonomy or tracking. Every recommendation:

* is computed from public, published publication records only;
* is the same for every visitor: the module receives no visitor identity, history or cookies;
* carries machine-readable reasons, and each reason is true by construction
  (shared tags really are on both records, same series really is the same category,
  and the similar-text terms really occur in both records);
* is a *candidate*. Callers such as WordPress must revalidate live status,
  password protection and the current permalink before rendering a link.

Signals (no paid or external services):
  text   TF-IDF cosine over title, tags, abstract and the start of the body (local, lexical)
  tags   IDF-weighted overlap of normalized WordPress tags (a rare shared tag counts more)
  series same WordPress category (series / Article Map)
  field  same top-level category (Publications field), when the indexing packet carries it

The same index also builds a compact manifest that a browser can use for
opt-in, on-device personalization (R2) without sending reading history anywhere.
"""

from __future__ import annotations

import html
import math
import os
import re
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable

CONTRACT = "sc-library-recommendations/1.0"
MANIFEST_CONTRACT = "sc-library-recommendation-manifest/1.0"
SCORING_VERSION = "r1-2026.12.2"
PUBLICATION_TYPES = ("post",)
MAX_LIMIT = 12
DEFAULT_LIMIT = 6
MANIFEST_RELATED = 8
BODY_CHARS = 4000
TERMS_PER_DOC = 64
MIN_SCORE = 0.12
MAX_SAME_SERIES = 3
MMR_LAMBDA = 0.78
DUPLICATE_TITLE_SIMILARITY = 0.88
MIN_TERM_CHARS = 4
REFRESH_SECONDS = 60
WEIGHTS = {"text": 0.45, "tags": 0.30, "series": 0.15, "field": 0.05, "recency": 0.05}

STOPWORDS = frozenset(
    """a about above across after again against all also among an and any are as at be because been before being
    between both but by can could did do does doing during each either every for from further had has have having
    how however if in into is it its itself just may might more most much must not of on once one only or other
    our out over own same several should since so some such than that the their them then there these they this
    those through to too toward towards under until upon us use used uses using very was we were what when where
    whether which while who whom whose why will with within without would you your new many well like often
    across rather including include includes included different within between first second third two three
    article articles explains explain explores explore introduces introduce understand understanding way ways
    makes make made helps help shows show describes describe discusses discuss examines examine""".split()
)
TOKEN_RE = re.compile(r"[a-z][a-z0-9]+(?:-[a-z0-9]+)*")
NON_WORD_RE = re.compile(r"[^a-z0-9]+")


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Resource types (SC-DISCOVERY-01 R3). One catalogue, one scoring core; each type
# states whether it may seed a list, whether it may be recommended, how it is
# labelled, and how many items of it one list may hold. Only "publication" is
# enabled by default, so default output equals R1.
# ---------------------------------------------------------------------------

RESOURCE_TYPES_ENV = "SC_LIBRARY_DISCOVERY_RESOURCE_TYPES"


SUPPORT_GUIDE_TYPE = "sc_support_article"
SUPPORT_GUIDE_SCHEMA = "sc-library-support-guide/1.0"
# Knowledge-base article type -> resource kind. Troubleshooting, FAQ, known-issue and release-note
# articles are product support, not research resources, and are never eligible.
SUPPORT_GUIDE_KINDS = {
    "research-protocol": "method",
    "how-to": "guidance",
    "getting-started": "guidance",
    "reference": "guidance",
    "developer-reference": "guidance",
    "overview": "guidance",
}
SUPPORT_GUIDE_VERIFIED = ("verified", "verified_with_limitations")
SUPPORT_GUIDE_INTEGRITY = ("ready", "review")


@dataclass(frozen=True)
class ResourceType:
    kind: str
    object_types: tuple[str, ...]
    label: str
    seed: bool
    target: bool
    max_per_list: int
    contextual_only: bool  # recommended only on its own text/topic evidence, never on field, series or recency
    available: bool = True  # False: defined for the contract, but no eligible source yet (owner decision pending)


RESOURCE_TYPES: dict[str, ResourceType] = {
    "publication": ResourceType("publication", PUBLICATION_TYPES, "Publication", True, True, MAX_LIMIT, False),
    "foundation": ResourceType("foundation", ("sc_foundation_doc",), "Foundation document", False, True, 1, True),
    "research_article": ResourceType("research_article", ("research_article",), "Research Hub article", True, True, 2, True),
    # Owner decision 3: published, verified knowledge-base guides and protocols only (see support_guide_problem).
    "method": ResourceType("method", (SUPPORT_GUIDE_TYPE,), "Research protocol", False, True, 1, True),
    "guidance": ResourceType("guidance", (SUPPORT_GUIDE_TYPE,), "Technical guidance", False, True, 1, True),
}
DEFAULT_RESOURCE_KINDS = ("publication",)
CONTEXTUAL_MIN_TEXT = 0.15  # same bar R1 uses for a "similar text" reason
CONTEXTUAL_MIN_TAGS = 0.34
RESEARCH_SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def enabled_kinds(value: str | None = None) -> tuple[str, ...]:
    """Kinds from a comma list (default: the environment). Publications are always on; unknown or unavailable kinds are ignored."""
    raw = os.environ.get(RESOURCE_TYPES_ENV, "") if value is None else value
    wanted = {part.strip() for part in raw.split(",") if part.strip()}
    return tuple(k for k, t in RESOURCE_TYPES.items() if t.available and (k == "publication" or k in wanted))


def kind_for_object_type(object_type: str) -> str | None:
    """Kind for a one-to-one object type. Knowledge-base articles need their metadata: see kind_for_row."""
    if object_type == SUPPORT_GUIDE_TYPE:
        return None
    for kind, rtype in RESOURCE_TYPES.items():
        if object_type in rtype.object_types:
            return kind
    return None


def object_types_for(kinds: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(o for k in kinds for o in RESOURCE_TYPES[k].object_types))


def support_guide_problem(metadata: dict[str, Any], today: str | None = None) -> str | None:
    """Why a knowledge-base article may not be recommended (None: eligible).

    Mirrors the knowledge base's own governance: lifecycle ``published`` (so the legacy guides, which
    are in ``review``, stay out), a verified state with a verification date, not superseded, review
    not overdue, integrity ``ready`` or ``review``, and a research-relevant article type.
    WordPress applies the same rule live at render time.
    """
    guide = metadata.get("support_guide")
    if not isinstance(guide, dict) or guide.get("schema") != SUPPORT_GUIDE_SCHEMA:
        return "guide_no_governance"
    if guide.get("lifecycle") != "published":
        return "guide_not_published_lifecycle"
    if guide.get("verification_state") not in SUPPORT_GUIDE_VERIFIED or not guide.get("last_verified_at"):
        return "guide_not_verified"
    if guide.get("superseded") is not False:
        return "guide_superseded"
    next_review = str(guide.get("next_review_at") or "")
    if next_review and next_review < (today or time.strftime("%Y-%m-%d", time.gmtime())):
        return "guide_review_overdue"
    if guide.get("integrity_state") not in SUPPORT_GUIDE_INTEGRITY:
        return "guide_integrity"
    if guide.get("kind") not in ("method", "guidance") or guide.get("kind") != support_guide_kind(guide.get("article_types")):
        return "guide_type_not_research"
    return None


def support_guide_kind(article_types: Any) -> str | None:
    """A protocol is a method; otherwise the first research-relevant guide type is guidance."""
    types = [t for t in article_types if isinstance(t, str)] if isinstance(article_types, list) else []
    if "research-protocol" in types:
        return "method"
    return "guidance" if any(SUPPORT_GUIDE_KINDS.get(t) == "guidance" for t in types) else None


def kind_for_row(object_type: str, metadata: dict[str, Any]) -> str | None:
    if object_type == SUPPORT_GUIDE_TYPE:
        guide = metadata.get("support_guide") if isinstance(metadata.get("support_guide"), dict) else {}
        return support_guide_kind(guide.get("article_types"))
    return kind_for_object_type(object_type)


def clean_text(value: Any) -> str:
    """Decode HTML entities left by WordPress (e.g. ``&amp;``) and collapse whitespace."""
    return " ".join(html.unescape(str(value or "")).split())


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "is", "us", "ys", "as", "os", "ics")):
        return word[:-1]
    return word


def normalize_tag(value: Any) -> str:
    """Case-, entity-, punctuation- and plural-insensitive tag key."""
    words = NON_WORD_RE.sub(" ", clean_text(value).casefold()).split()
    return " ".join(_singular(w) for w in words)


_POSSESSIVE = re.compile(r"(?<=[^\W\d_])['\u2019\u02bc]s\b", re.IGNORECASE)
_IN_WORD_APOSTROPHE = re.compile(r"(?<=[^\W\d_])['\u2019\u02bc](?=[^\W\d_])")


def fold(text: str) -> str:
    """Case- and accent-insensitive text for tokenizing, so words are never split into fragments:
    "Schrödinger's" -> "schrodinger", "Qur'anic" -> "quranic"."""
    text = _IN_WORD_APOSTROPHE.sub("", _POSSESSIVE.sub("", text))
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def tokens(text: str) -> list[str]:
    return [
        _singular(t)
        for t in TOKEN_RE.findall(fold(text))
        if len(t) > 2 and t not in STOPWORDS and not t.isdigit()
    ]


def _title_key(title: str) -> str:
    return " ".join(NON_WORD_RE.sub(" ", clean_text(title).casefold()).split())


def _trigrams(value: str) -> set[str]:
    padded = f"  {value} "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def title_similarity(a: str, b: str) -> float:
    ta, tb = _trigrams(_title_key(a)), _trigrams(_title_key(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _iso(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value or "")[:32]


def wordpress_post_id(record_id: str) -> int | None:
    match = re.fullmatch(r"wordpress:\d+:post:(\d+)", record_id or "")
    return int(match.group(1)) if match else None


def wordpress_object_id(record_id: str, object_type: str) -> int | None:
    match = re.fullmatch(r"wordpress:\d+:" + re.escape(object_type) + r":(\d+)", record_id or "")
    return int(match.group(1)) if match else None


def research_slug(record_id: str) -> str | None:
    """research-hub:article:<slug> -> slug (the Research Hub's public identifier)."""
    prefix = "research-hub:article:"
    slug = (record_id or "")[len(prefix):] if (record_id or "").startswith(prefix) else ""
    return slug if slug and len(slug) <= 150 and RESEARCH_SLUG_RE.fullmatch(slug) else None


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------

@dataclass
class Publication:
    record_id: str
    post_id: int | None
    title: str
    url: str
    field: str
    series: str
    tags: list[str]
    tag_keys: dict[str, str]  # normalized key -> display form
    published_at: str
    updated_at: str
    vector: dict[str, float] = field(default_factory=dict)
    surface: dict[str, str] = field(default_factory=dict)  # normalized token -> most frequent display form
    forms: dict[str, frozenset[str]] = field(default_factory=dict)  # normalized token -> every form seen
    title_key: str = ""
    kind: str = "publication"
    slug: str = ""  # research_article: the Hub's public slug
    area: str = ""  # research_article: the Hub research area title
    version: str = ""  # research_article: the Hub's public version (WordPress compares it to its live listing)


@dataclass
class RecommendationIndex:
    publications: dict[str, Publication]
    tag_idf: dict[str, float]
    postings: dict[str, list[tuple[str, float]]]
    tag_postings: dict[str, list[str]]
    series_members: dict[str, list[str]]
    fingerprint: str
    built_at: float
    excluded: Counter
    kinds: tuple[str, ...] = DEFAULT_RESOURCE_KINDS


def _taxonomy(row: dict[str, Any]) -> tuple[str, str]:
    """(field, series) from the indexing packet; falls back to the assigned category."""
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    taxonomy = metadata.get("publication_taxonomy") if isinstance(metadata.get("publication_taxonomy"), dict) else {}
    topics = [clean_text(t) for t in (row.get("topics") or []) if clean_text(t)]
    series = clean_text(taxonomy.get("series")) or (topics[0] if topics else "")
    field_name = clean_text(taxonomy.get("field"))
    return field_name, series


def _eligible(row: dict[str, Any], kinds: Iterable[str] = DEFAULT_RESOURCE_KINDS) -> str | None:
    """Return an exclusion reason, or None when the row may be recommended."""
    if row.get("visibility") != "public" or row.get("publication_status") != "published":
        return "not_public"
    object_type = str(row.get("object_type") or "")
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    kind = kind_for_row(object_type, metadata)
    if object_type == SUPPORT_GUIDE_TYPE and kind is None:
        return "guide_type_not_research" if {"method", "guidance"} & set(kinds) else "type_not_enabled"
    if kind not in set(kinds):
        return "not_publication" if kind is None or kind == "publication" else "type_not_enabled"
    if kind in ("method", "guidance"):
        problem = support_guide_problem(metadata)
        if problem:
            return problem
    record_id = str(row.get("record_id") or "")
    url = str(row.get("canonical_url") or "")
    if kind == "research_article":
        # The Research Hub is the authority: only a listed, released article in a public-approved area.
        if not research_slug(record_id):
            return "bad_research_identifier"
        if metadata.get("research_listed") is not True or metadata.get("research_visibility") != "public-approved":
            return "research_not_listed"
        if metadata.get("research_state") not in ("published", "updated", "active-research"):
            return "research_not_released"
        if "?article=" + research_slug(record_id) not in url:
            return "research_bad_canonical"
    else:
        if metadata.get("wordpress_password_protected") is True:
            return "password_protected"
        if metadata.get("wordpress_noindex") is True:
            return "noindex"
        if not wordpress_object_id(record_id, object_type):
            return "not_wordpress_post"
    if not url.startswith(("https://", "http://")):  # callers link via their own live permalink
        return "no_canonical_url"
    if not clean_text(row.get("title")):
        return "no_title"
    return None


def build_index(rows: Iterable[dict[str, Any]], fingerprint: str = "",
                kinds: Iterable[str] = DEFAULT_RESOURCE_KINDS) -> RecommendationIndex:
    kinds = tuple(kinds)
    raw_counts: dict[str, Counter] = {}
    surfaces: dict[str, dict[str, Counter]] = {}
    publications: dict[str, Publication] = {}
    excluded: Counter = Counter()
    df: Counter = Counter()
    tag_df: Counter = Counter()

    for row in rows:
        reason = _eligible(row, kinds)
        if reason:
            excluded[reason] += 1
            continue
        record_id = str(row["record_id"])
        title = clean_text(row.get("title"))
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        kind = kind_for_row(str(row.get("object_type")), metadata) or "publication"
        field_name, series = _taxonomy(row)
        if kind == "research_article":
            field_name, series = "", ""  # Hub areas are not the publication taxonomy; never credited as series/field
        tag_display = [clean_text(t) for t in (row.get("tags") or []) if clean_text(t)]
        tag_keys: dict[str, str] = {}
        for display in tag_display:
            key = normalize_tag(display)
            if key and key not in tag_keys:
                tag_keys[key] = display
        pub = Publication(
            record_id=record_id,
            post_id=wordpress_object_id(record_id, str(row.get("object_type"))),
            title=title,
            url=str(row.get("canonical_url")),
            field=field_name,
            series=series,
            tags=tag_display,
            tag_keys=tag_keys,
            published_at=_iso(row.get("published_at")),
            updated_at=_iso(row.get("source_updated_at")),
            title_key=_title_key(title),
            kind=kind,
            slug=research_slug(record_id) or "",
            area=clean_text(metadata.get("research_area_title")) if kind == "research_article" else "",
            version=clean_text(metadata.get("research_version")) if kind == "research_article" else "",
        )
        prose = [title] * 3 + [
            clean_text(row.get("abstract")),
            clean_text(str(row.get("body_text") or "")[:BODY_CHARS]),
        ]
        counts: Counter = Counter()
        doc_surface: dict[str, Counter] = defaultdict(Counter)
        # Tag text strengthens the vector but never supplies display terms: a
        # "similar text" reason only shows words that occur in both articles' prose.
        for part, displayable in [(p, True) for p in prose] + [(t, False) for t in list(tag_keys.values()) * 2]:
            for raw in TOKEN_RE.findall(fold(part)):
                if len(raw) <= 2 or raw in STOPWORDS or raw.isdigit():
                    continue
                key = _singular(raw)
                counts[key] += 1
                if displayable:
                    doc_surface[key][raw] += 1
        raw_counts[record_id] = counts
        surfaces[record_id] = doc_surface
        if kind == "publication":
            # Term weights come from publications only, so enabling another resource type
            # never re-weights (and so never reorders) publication-to-publication results.
            df.update(counts.keys())
            tag_df.update(tag_keys.keys())
        publications[record_id] = pub

    n = max(1, sum(1 for p in publications.values() if p.kind == "publication"))
    idf = {term: math.log((1 + n) / (1 + count)) + 1.0 for term, count in df.items()}
    tag_idf = {tag: math.log((1 + n) / (1 + count)) + 1.0 for tag, count in tag_df.items()}
    postings: dict[str, list[tuple[str, float]]] = defaultdict(list)
    tag_postings: dict[str, list[str]] = defaultdict(list)
    series_members: dict[str, list[str]] = defaultdict(list)

    for record_id, counts in raw_counts.items():
        default_idf = math.log(1 + n) + 1.0  # a term no publication uses
        weights = {t: (1.0 + math.log(c)) * idf.get(t, default_idf) for t, c in counts.items() if df[t] < n}  # skip terms in every doc
        top = dict(sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))[:TERMS_PER_DOC])
        norm = math.sqrt(sum(w * w for w in top.values())) or 1.0
        vector = {t: w / norm for t, w in top.items()}
        pub = publications[record_id]
        pub.vector = vector
        pub.surface = {t: surfaces[record_id][t].most_common(1)[0][0] for t in vector if surfaces[record_id].get(t)}
        pub.forms = {t: frozenset(surfaces[record_id][t]) for t in vector if surfaces[record_id].get(t)}
        for term, weight in vector.items():
            postings[term].append((record_id, weight))
        for tag in pub.tag_keys:
            tag_postings[tag].append(record_id)
        if pub.series and pub.kind == "publication":
            series_members[pub.series.casefold()].append(record_id)

    return RecommendationIndex(
        publications=publications,
        tag_idf=tag_idf,
        postings=dict(postings),
        tag_postings=dict(tag_postings),
        series_members=dict(series_members),
        fingerprint=fingerprint,
        built_at=time.time(),
        excluded=excluded,
        kinds=kinds,
    )


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(w * b.get(t, 0.0) for t, w in a.items())


def _recency(pub: Publication) -> float:
    stamp = pub.updated_at or pub.published_at
    try:
        then = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    age_days = max(0.0, (datetime.now(then.tzinfo) - then).total_seconds() / 86400.0)
    return math.exp(-age_days / 365.0)


def is_duplicate(seed: Publication, other: Publication) -> bool:
    if seed.record_id == other.record_id or seed.url.rstrip("/") == other.url.rstrip("/"):
        return True
    if seed.title_key and seed.title_key == other.title_key:
        return True
    return title_similarity(seed.title, other.title) >= DUPLICATE_TITLE_SIMILARITY


def _components(index: RecommendationIndex, seed: Publication, other: Publication) -> dict[str, Any]:
    text = _cosine(seed.vector, other.vector)
    shared = [k for k in seed.tag_keys if k in other.tag_keys]
    seed_tag_weight = sum(index.tag_idf.get(k, 1.0) for k in seed.tag_keys) or 1.0
    tag_score = min(1.0, sum(index.tag_idf.get(k, 1.0) for k in shared) / seed_tag_weight)
    # Field, series and recency are publication-to-publication signals. Any other type is
    # related only on its own evidence (shared text, shared topics): never on importance or age.
    both_publications = seed.kind == "publication" and other.kind == "publication"
    same_series = both_publications and bool(seed.series) and seed.series.casefold() == other.series.casefold()
    same_field = both_publications and bool(seed.field) and seed.field.casefold() == other.field.casefold()
    recency = _recency(other) if both_publications else 0.0
    score = (
        WEIGHTS["text"] * text
        + WEIGHTS["tags"] * tag_score
        + WEIGHTS["series"] * (1.0 if same_series else 0.0)
        + WEIGHTS["field"] * (1.0 if same_field else 0.0)
        + WEIGHTS["recency"] * recency
    )
    return {
        "score": score,
        "text": text,
        "tag_score": tag_score,
        "shared_tags": sorted(shared, key=lambda k: (-index.tag_idf.get(k, 1.0), k)),
        "same_series": same_series,
        "same_field": same_field,
        "recency": recency,
    }


def _shared_terms(seed: Publication, other: Publication, limit: int = 3, exclude: Iterable[str] = ()) -> list[str]:
    """Distinctive words that occur in both records, strongest first (display forms)."""
    skip = {_singular(w) for w in exclude}
    contributions = sorted(
        ((seed.vector[t] * other.vector[t], t) for t in seed.vector.keys() & other.vector.keys()
         if t not in skip and len(t) >= MIN_TERM_CHARS),
        reverse=True,
    )
    chosen: list[str] = []
    for _, term in contributions:
        common = seed.forms.get(term, frozenset()) & other.forms.get(term, frozenset())
        if not common:
            continue  # only singular in one and plural in the other: not shown, so the reason stays literally true
        display = seed.surface[term] if seed.surface.get(term) in common else sorted(common, key=len)[0]
        if any(display.startswith(c[:5]) or c.startswith(display[:5]) for c in chosen):
            continue  # "idea" / "ideas", "probability" / "probabilistic"
        chosen.append(display)
        if len(chosen) == limit:
            break
    return chosen


def reasons_for(index: RecommendationIndex, seed: Publication, other: Publication, parts: dict[str, Any]) -> list[dict[str, Any]]:
    """Machine-readable, verifiable reasons ordered by contribution."""
    reasons: list[tuple[float, dict[str, Any]]] = []
    if parts["shared_tags"]:
        keys = parts["shared_tags"][:3]
        reasons.append((WEIGHTS["tags"] * parts["tag_score"], {
            "code": "shared_tags",
            "tags": [other.tag_keys[k] for k in keys],
            "tag_keys": keys,
        }))
    if parts["same_series"]:
        reasons.append((WEIGHTS["series"], {"code": "same_series", "series": other.series}))
    elif parts["same_field"]:
        reasons.append((WEIGHTS["field"], {"code": "same_field", "field": other.field}))
    if parts["text"] >= 0.15:
        context_words = {w for k in parts["shared_tags"] for w in k.split()}
        context_words |= set(TOKEN_RE.findall(fold(f"{other.series} {other.field}")))
        terms = _shared_terms(seed, other, exclude=context_words)
        if terms:
            reasons.append((WEIGHTS["text"] * parts["text"], {"code": "similar_text", "terms": terms}))
    reasons.sort(key=lambda item: -item[0])
    return [reason for _, reason in reasons]


def _candidates(index: RecommendationIndex, seed: Publication) -> set[str]:
    found: Counter = Counter()
    for term, weight in seed.vector.items():
        for record_id, other_weight in index.postings.get(term, ()):
            found[record_id] += weight * other_weight
    pool = {rid for rid, _ in found.most_common(400)}
    for tag in seed.tag_keys:
        pool.update(index.tag_postings.get(tag, ()))
    if seed.series:
        pool.update(index.series_members.get(seed.series.casefold(), ()))
    pool.discard(seed.record_id)
    return pool


def _contextually_relevant(parts: dict[str, Any]) -> bool:
    return parts["text"] >= CONTEXTUAL_MIN_TEXT or (bool(parts["shared_tags"]) and parts["tag_score"] >= CONTEXTUAL_MIN_TAGS)


def related(index: RecommendationIndex, record_id: str, limit: int = DEFAULT_LIMIT,
            target_kinds: Iterable[str] | None = None) -> dict[str, Any]:
    limit = max(1, min(int(limit), MAX_LIMIT))
    targets = set(index.kinds if target_kinds is None else target_kinds) & set(index.kinds)
    seed = index.publications.get(record_id)
    base = {
        "schema": CONTRACT,
        "scoring_version": SCORING_VERSION,
        "catalogue_fingerprint": index.fingerprint,
        "record_id": record_id,
        "personalized": False,
        "visitor_data_used": False,
    }
    if seed is None:
        return base | {"state": "not_eligible", "results": []}
    if not RESOURCE_TYPES[seed.kind].seed:
        return base | {"state": "not_a_seed_type", "results": []}

    # 1. Publications: exactly the R1 list. Other resource types never compete for these slots,
    #    so enabling a type cannot reorder or displace a publication.
    scored: list[tuple[float, Publication, dict[str, Any]]] = []
    for candidate_id in _candidates(index, seed):
        other = index.publications[candidate_id]
        if other.kind != "publication" or "publication" not in targets or is_duplicate(seed, other):
            continue
        parts = _components(index, seed, other)
        if parts["score"] < MIN_SCORE:
            continue
        if not parts["shared_tags"] and not parts["same_series"] and parts["text"] < 0.15:
            continue  # nothing explainable connects them
        scored.append((parts["score"], other, parts))
    scored.sort(key=lambda item: (-item[0], item[1].record_id))

    # Diversity: maximal marginal relevance plus a per-series cap, so readers see
    # adjacent research rather than six near-identical articles.
    selected: list[tuple[float, Publication, dict[str, Any]]] = []
    series_count: Counter = Counter()
    pool = scored[:60]
    while pool and len(selected) < limit:
        best_i, best_value = -1, -1e9
        for i, (score, other, _parts) in enumerate(pool):
            if series_count[other.series.casefold()] >= MAX_SAME_SERIES and other.series:
                continue
            if any(is_duplicate(other, chosen) for _, chosen, _ in selected):
                continue
            redundancy = max((_cosine(other.vector, chosen.vector) for _, chosen, _ in selected), default=0.0)
            value = MMR_LAMBDA * score - (1 - MMR_LAMBDA) * redundancy
            if value > best_value:
                best_i, best_value = i, value
        if best_i < 0:
            break
        choice = pool.pop(best_i)
        selected.append(choice)
        series_count[choice[1].series.casefold()] += 1

    # 2. Other resource types: a separate, labelled group after the publications. Each item must
    #    stand on its own evidence about this seed (shared distinctive text or topics, with a shown
    #    reason). Institutional importance, field, series and recency never qualify an item.
    for kind in RESOURCE_TYPES:
        rtype = RESOURCE_TYPES[kind]
        if kind == "publication" or kind not in targets or not rtype.target:
            continue
        group: list[tuple[float, Publication, dict[str, Any]]] = []
        for other in index.publications.values():
            if other.kind != kind or is_duplicate(seed, other):
                continue
            parts = _components(index, seed, other)
            if not _contextually_relevant(parts):
                continue
            if not reasons_for(index, seed, other, parts):
                continue  # relevant, but nothing we can truthfully show
            group.append((parts["score"], other, parts))
        group.sort(key=lambda item: (-item[0], item[1].record_id))
        for item in group:
            if sum(1 for _, chosen, _ in selected if chosen.kind == kind) >= rtype.max_per_list:
                break
            if not any(is_duplicate(item[1], chosen) for _, chosen, _ in selected):
                selected.append(item)

    results = []
    for rank, (score, other, parts) in enumerate(selected, 1):
        extra: dict[str, Any] = {}
        if other.kind != "publication":  # additive fields; publication results keep their R1 shape
            extra = {"resource_type": other.kind, "resource_label": RESOURCE_TYPES[other.kind].label}
            if other.kind == "research_article":
                extra |= {"research_slug": other.slug, "research_area": other.area, "research_version": other.version}
        results.append({
            "rank": rank,
            "record_id": other.record_id,
            "wordpress_post_id": other.post_id,
            **extra,
            "title": other.title,
            "canonical_url": other.url,
            "field": other.field,
            "series": other.series,
            "source_updated_at": other.updated_at,
            "score": round(score, 4),
            "signals": {
                "text_similarity": round(parts["text"], 4),
                "tag_overlap": round(parts["tag_score"], 4),
                "same_series": parts["same_series"],
                "same_field": parts["same_field"],
            },
            "reasons": reasons_for(index, seed, other, parts),
        })
    return base | {
        "state": "ok" if results else "no_qualifying_candidates",
        "seed": {"record_id": seed.record_id, "title": seed.title, "field": seed.field, "series": seed.series,
                 "source_updated_at": seed.updated_at},
        "results": results,
    }


def manifest(index: RecommendationIndex, per_publication: int = MANIFEST_RELATED) -> dict[str, Any]:
    """Compact public data for on-device personalization (no visitor data in or out)."""
    # The R2 manifest stays publications-only (seeds and targets keyed by WordPress post id).
    pubs = sorted((p for p in index.publications.values() if p.kind == "publication"), key=lambda p: p.post_id or 0)
    fields = sorted({p.field for p in pubs if p.field})
    series = sorted({p.series for p in pubs if p.series})
    field_ix = {name: i for i, name in enumerate(fields)}
    series_ix = {name: i for i, name in enumerate(series)}
    reason_codes = ["shared_tags", "same_series", "same_field", "similar_text"]
    rows, related_rows = [], {}
    for pub in pubs:
        rows.append([
            pub.post_id,
            pub.title,
            pub.url,
            field_ix.get(pub.field, -1),
            series_ix.get(pub.series, -1),
            list(pub.tag_keys.values())[:6],
            pub.published_at[:10],
        ])
        result = related(index, pub.record_id, per_publication, target_kinds=("publication",))
        related_rows[str(pub.post_id)] = [
            [r["wordpress_post_id"], round(r["score"], 3), [reason_codes.index(x["code"]) for x in r["reasons"]]]
            for r in result["results"]
        ]
    return {
        "schema": MANIFEST_CONTRACT,
        "scoring_version": SCORING_VERSION,
        "catalogue_fingerprint": index.fingerprint,
        "personalized": False,
        "visitor_data_used": False,
        "columns": ["wordpress_post_id", "title", "url", "field", "series", "tags", "published"],
        "fields": fields,
        "series": series,
        "reason_codes": reason_codes,
        "publications": rows,
        "related": related_rows,
    }


def readiness(index: RecommendationIndex | None) -> dict[str, Any]:
    pubs = [p for p in index.publications.values() if p.kind == "publication"] if index else []
    with_field = sum(1 for p in pubs if p.field)
    by_kind = Counter(p.kind for p in index.publications.values()) if index else Counter()
    return {
        "schema": "sc-library-recommendations-readiness/1.0",
        "state": "ready" if index and index.publications else "empty",
        "scoring_version": SCORING_VERSION,
        "catalogue_fingerprint": index.fingerprint if index else "",
        "eligible_publications": len(pubs),
        "excluded": dict(index.excluded) if index else {},
        "taxonomy_field_coverage": round(with_field / len(pubs), 4) if pubs else 0.0,
        "resource_types": {k: {"label": RESOURCE_TYPES[k].label, "eligible": by_kind.get(k, 0)}
                           for k in (index.kinds if index else DEFAULT_RESOURCE_KINDS)},
        "signals": sorted(WEIGHTS),
        "external_services": [],
        "guardrails": {
            "personalized": False,
            "visitor_data_used": False,
            "visitor_profiles_stored": False,
            "paid_or_external_embeddings": False,
            "recommendation_is_publication_authority": False,
            "callers_must_revalidate_publication_state": True,
            "reasons_are_verifiable": True,
            "click_optimized": False,
        },
    }


# ---------------------------------------------------------------------------
# Catalogue loading (PostgreSQL), cached by catalogue fingerprint
# ---------------------------------------------------------------------------

_LOCK = threading.Lock()
_STATE: dict[str, Any] = {"index": None, "checked": 0.0, "manifest": None}


def _fingerprint(cur, kinds: Iterable[str] = DEFAULT_RESOURCE_KINDS) -> str:
    cur.execute(
        """SELECT count(*) AS n, coalesce(max(indexed_at)::text,'') AS last, coalesce(sum(revision),0) AS revs
           FROM library_records
           WHERE visibility='public' AND publication_status='published' AND object_type = ANY(%s)""",
        (object_types_for(kinds),),
    )
    row = cur.fetchone()
    suffix = "" if tuple(kinds) == DEFAULT_RESOURCE_KINDS else ":" + "+".join(kinds)
    return f"{row['n']}:{row['revs']}:{row['last']}{suffix}"


def _load_rows(cur, kinds: Iterable[str] = DEFAULT_RESOURCE_KINDS) -> list[dict[str, Any]]:
    cur.execute(
        """SELECT record_id, object_type, title, canonical_url, abstract, left(body_text, %s) AS body_text,
                  visibility, publication_status, published_at, source_updated_at, topics, tags, metadata
           FROM library_records
           WHERE visibility='public' AND publication_status='published' AND object_type = ANY(%s)
           ORDER BY record_id""",
        (BODY_CHARS, object_types_for(kinds)),
    )
    return list(cur.fetchall())


def current_index(force: bool = False) -> RecommendationIndex:
    from .db import get_pool  # local import keeps the scoring core importable without a database

    now = time.time()
    with _LOCK:
        index = _STATE["index"]
        if index is not None and not force and now - _STATE["checked"] < REFRESH_SECONDS:
            return index
        kinds = enabled_kinds()
        with get_pool().connection() as conn, conn.cursor() as cur:
            fingerprint = _fingerprint(cur, kinds)
            if index is None or force or fingerprint != index.fingerprint:
                index = build_index(_load_rows(cur, kinds), fingerprint, kinds)
                _STATE["index"] = index
                _STATE["manifest"] = None
        _STATE["checked"] = now
        return index


def current_manifest() -> dict[str, Any]:
    index = current_index()
    with _LOCK:
        cached = _STATE["manifest"]
        if cached is not None and cached["catalogue_fingerprint"] == index.fingerprint:
            return cached
    built = manifest(index)
    with _LOCK:
        _STATE["manifest"] = built
    return built
