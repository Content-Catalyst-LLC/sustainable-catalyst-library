"""Shared-reference measures: bibliographic coupling (Kessler 1963) and co-citation (Small 1973).

Pure functions over citation rows already read from `library_citations` (the Library citation authority, SC-010).
Moved from `citation_graph` under D-D (SC-013); `citation_graph.shared_references()` keeps the database read.
Measures describe documented citation overlap only: never agreement, support or topical equivalence.
"""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Any

SHARED_REFERENCE_CONTRACT = "sc-library-shared-reference-measures/1.0"


def reference_identity(row: dict[str, Any]) -> str | None:
    """Identity of the cited work for overlap measures: the Library record when resolved, else the identifier."""
    if row.get("cited_record_id"):
        return f"record:{row['cited_record_id']}"
    kind = str(row.get("identifier_type") or "")
    value = str(row.get("identifier_value") or "").strip()
    if kind == "url" and value:
        # http/https and a leading "www." name one resource. Paths stay case-sensitive (RFC 3986 3.3): merging
        # /Publications/GFSR with /publications/gfsr would be a guess, and identities are never guessed.
        m = re.match(r"^https?://(?:www\.)?([^/?#]+)(.*)$", value, re.I)
        return "url:" + (m.group(1).lower() + m.group(2) if m else value)
    value = value.lower()
    if kind in {"doi", "pmid", "pmcid", "isbn", "issn", "arxiv"} and value:
        return f"{kind}:{value}"
    return None


def shared_reference_measures(rows: list[dict[str, Any]], *, min_shared: int = 2, max_citers: int = 50,
                              groups: dict[str, dict[str, str]] | None = None, limit: int = 1000) -> dict[str, Any]:
    """Pure computation over citation rows (citing_record_id, cited_record_id, identifier_type, identifier_value,
    relation_type). `groups` optionally maps record_id -> {"field": ..., "series": ...} so pairs can be reported as
    within-series, same field / other series, or cross-field. Deterministic for a given input."""
    import math
    from itertools import combinations

    refs: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if str(row.get("relation_type") or "cites") != "cites":
            continue
        ident = reference_identity(row)
        if ident:
            refs[str(row["citing_record_id"])].add(ident)
    citers: dict[str, set[str]] = defaultdict(set)
    for citing, idents in refs.items():
        for ident in idents:
            citers[ident].add(citing)
    n = max(len(refs), 1)
    hubs = sorted(r for r, c in citers.items() if len(c) > max_citers)
    hub_set = set(hubs)
    groups = groups or {}

    def relation(a: str, b: str) -> str:
        ga, gb = groups.get(a) or {}, groups.get(b) or {}
        if ga.get("series") and ga.get("series") == gb.get("series"):
            return "same-series"
        if ga.get("field") and ga.get("field") == gb.get("field"):
            return "same-field-other-series"
        if ga.get("field") and gb.get("field"):
            return "cross-field"
        return "unknown"

    shared: dict[tuple[str, str], set[str]] = defaultdict(set)
    for ident, cs in citers.items():
        if ident in hub_set:
            continue
        for a, b in combinations(sorted(cs), 2):
            shared[(a, b)].add(ident)
    coupling = []
    for (a, b), s in shared.items():
        if len(s) < min_shared:
            continue
        A, B = refs[a], refs[b]
        coupling.append({
            "a": a, "b": b, "shared": len(s),
            "salton": round(len(s) / math.sqrt(len(A) * len(B)), 4),
            "jaccard": round(len(s) / len(A | B), 4),
            "idf": round(sum(math.log(n / len(citers[r])) for r in s), 4),
            "relation": relation(a, b),
            "evidence": sorted(s),
        })
    coupling.sort(key=lambda p: (-p["salton"], -p["shared"], p["a"], p["b"]))

    pair_count: dict[tuple[str, str], set[str]] = defaultdict(set)
    for citing, idents in refs.items():
        for x, y in combinations(sorted(idents - hub_set), 2):
            pair_count[(x, y)].add(citing)
    cocitation = [{"a": x, "b": y, "count": len(c), "evidence": sorted(c)}
                  for (x, y), c in pair_count.items() if len(c) >= min_shared]
    cocitation.sort(key=lambda p: (-p["count"], p["a"], p["b"]))

    foundational = [{"work": r, "citing_publications": len(citers[r])}
                    for r in sorted(citers, key=lambda r: (-len(citers[r]), r))[:25]]
    relation_counts: dict[str, int] = defaultdict(int)
    for p in coupling:
        relation_counts[p["relation"]] += 1
    return {
        "schema": SHARED_REFERENCE_CONTRACT,
        "measures": {"shared": "Kessler coupling strength", "salton": "shared / sqrt(|A||B|)",
                     "jaccard": "shared / |A ∪ B|", "idf": "sum of log(N / citers) over shared references"},
        "parameters": {"min_shared": min_shared, "max_citers": max_citers, "relation": "cites",
                       "identifier_types": "resolved records and persistent identifiers; text-only references excluded"},
        "citing_publications": len(refs),
        "hubs": hubs,
        "coupling": {"pairs": len(coupling), "by_relation": dict(sorted(relation_counts.items())), "items": coupling[:limit]},
        "cocitation": {"pairs": len(cocitation), "items": cocitation[:limit]},
        "foundational_works": foundational,
        "interpretation": "Documented citation overlap only. Not agreement, support, or topical equivalence.",
        "guardrails": {"llm_inferred_citations": False, "agreement_inferred": False, "external_works_presented_as_library_works": False},
    }
