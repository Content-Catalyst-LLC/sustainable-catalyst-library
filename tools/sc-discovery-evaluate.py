#!/usr/bin/env python3
"""SC-DISCOVERY-01 offline measurement harness (D6).

Evaluates explained publication recommendations against the current production
``related_records`` algorithm (category x2 + tag overlap, newest first) on a
packet file: a JSON list of Library ingest record packets, e.g. built from
public WordPress REST data. No database, no network, no visitor data.

Usage:
  python3 tools/sc-discovery-evaluate.py PACKETS.json [--out report.json] [--review review.csv] [--limit 6]

Metrics (all computed for both algorithms where meaningful):
  coverage          seeds with >=1 / >=3 recommendations; catalogue reach (share of
                    publications recommended from at least one other page); Gini of exposure
  topical agreement share of recommendations sharing the seed's series or >=1 tag
                    (relevance proxy; the human review sample is the real relevance gate)
  diversity         distinct series and fields per list; share of lists with a cross-series item;
                    mean intra-list text similarity (lower = more varied)
  duplicates        self links, duplicate URLs, near-identical titles (trigram >= 0.88) in a list
  explanations      every reason re-derived independently from the packet data (must be 100%)
  graph accuracy    series/field claims agree with the packet's WordPress category path
  latency           index build time; per-seed p50/p95/max
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library-backend"))

from app import publication_recommendations as pr  # noqa: E402


def baseline_related(rows_by_id: dict, rid: str, limit: int) -> list[str]:
    """Replica of library-backend/app/query.py related_records (production today)."""
    seed = rows_by_id[rid]
    st, sg = set(seed.get("topics") or []), set(seed.get("tags") or [])
    scored = []
    for other_id, row in rows_by_id.items():
        if other_id == rid:
            continue
        affinity = 2 * len(st & set(row.get("topics") or [])) + len(sg & set(row.get("tags") or []))
        if affinity > 0:
            scored.append((affinity, row.get("source_updated_at") or "", row.get("published_at") or "", other_id))
    scored.sort(key=lambda x: (-x[0], x[1], x[2]), reverse=False)
    scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    return [x[3] for x in scored[:limit]]


def gini(values: list[int]) -> float:
    values = sorted(values)
    n = len(values)
    total = sum(values)
    if not n or not total:
        return 0.0
    cum = sum((i + 1) * v for i, v in enumerate(values))
    return (2 * cum) / (n * total) - (n + 1) / n


def text_of(row: dict) -> str:
    """Article prose only (tags excluded): similar-text terms must occur in both articles' text."""
    return " ".join([pr.clean_text(row.get("title", "")), pr.clean_text(row.get("abstract", "")),
                     pr.clean_text(str(row.get("body_text", ""))[: pr.BODY_CHARS])]).casefold()


def verify_reason(reason: dict, seed_row: dict, other_row: dict, other_pub: pr.Publication) -> bool:
    code = reason.get("code")
    if code == "shared_tags":
        seed_keys = {pr.normalize_tag(t) for t in seed_row.get("tags") or []}
        other_keys = {pr.normalize_tag(t) for t in other_row.get("tags") or []}
        return bool(reason["tags"]) and all(pr.normalize_tag(t) in seed_keys and pr.normalize_tag(t) in other_keys for t in reason["tags"])
    if code == "same_series":
        s1 = pr._taxonomy(seed_row)[1].casefold()
        s2 = pr._taxonomy(other_row)[1].casefold()
        return bool(s1) and s1 == s2 == reason["series"].casefold()
    if code == "same_field":
        f1 = pr._taxonomy(seed_row)[0].casefold()
        f2 = pr._taxonomy(other_row)[0].casefold()
        return bool(f1) and f1 == f2 == reason["field"].casefold()
    if code == "similar_text":
        a, b = text_of(seed_row), text_of(other_row)
        return bool(reason["terms"]) and all(t.casefold() in a and t.casefold() in b for t in reason["terms"])
    return False


def summarize(lists: dict[str, list[str]], rows_by_id: dict, index: pr.RecommendationIndex) -> dict:
    n = len(lists)
    counts = Counter()
    exposure = Counter()
    distinct_series, distinct_fields, intra_sim = [], [], []
    agree = total = cross = dup = 0
    for rid, recs in lists.items():
        seed = index.publications.get(rid)
        if len(recs) >= 1:
            counts["ge1"] += 1
        if len(recs) >= 3:
            counts["ge3"] += 1
        exposure.update(recs)
        pubs = [index.publications[r] for r in recs if r in index.publications]
        if pubs:
            distinct_series.append(len({p.series for p in pubs}))
            distinct_fields.append(len({p.field for p in pubs}))
            if seed and any(p.series.casefold() != seed.series.casefold() for p in pubs):
                cross += 1
            sims = [pr._cosine(a.vector, b.vector) for i, a in enumerate(pubs) for b in pubs[i + 1:]]
            if sims:
                intra_sim.append(statistics.mean(sims))
        for i, p in enumerate(pubs):
            total += 1
            if seed and (p.series.casefold() == seed.series.casefold() or set(p.tag_keys) & set(seed.tag_keys)):
                agree += 1
            if seed and pr.is_duplicate(seed, p):
                dup += 1
            if any(pr.is_duplicate(p, q) for q in pubs[i + 1:]):
                dup += 1
    reach = len(exposure) / max(1, len(index.publications))
    return {
        "seeds": n,
        "seeds_with_ge1": counts["ge1"], "seeds_with_ge1_pct": round(100 * counts["ge1"] / max(1, n), 2),
        "seeds_with_ge3": counts["ge3"], "seeds_with_ge3_pct": round(100 * counts["ge3"] / max(1, n), 2),
        "catalogue_reach_pct": round(100 * reach, 2),
        "exposure_gini": round(gini([exposure.get(r, 0) for r in index.publications]), 4),
        "max_exposure": max(exposure.values()) if exposure else 0,
        "topical_agreement_pct": round(100 * agree / max(1, total), 2),
        "mean_distinct_series": round(statistics.mean(distinct_series), 3) if distinct_series else 0,
        "mean_distinct_fields": round(statistics.mean(distinct_fields), 3) if distinct_fields else 0,
        "lists_with_cross_series_pct": round(100 * cross / max(1, len(distinct_series)), 2),
        "mean_intra_list_similarity": round(statistics.mean(intra_sim), 4) if intra_sim else 0,
        "duplicate_or_self_links": dup,
        "recommendations": total,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("packets")
    ap.add_argument("--out")
    ap.add_argument("--review", help="write a stratified human-review sample (CSV)")
    ap.add_argument("--review-size", type=int, default=30)
    ap.add_argument("--limit", type=int, default=pr.DEFAULT_LIMIT)
    args = ap.parse_args()

    rows = json.loads(Path(args.packets).read_text())
    rows_by_id = {r["record_id"]: r for r in rows}
    t0 = time.perf_counter()
    index = pr.build_index(rows, "evaluation")
    build_s = time.perf_counter() - t0

    r1_lists, timings, results = {}, [], {}
    reason_total = reason_ok = 0
    reason_codes = Counter()
    graph_claims = graph_ok = 0
    failures = []
    for rid in index.publications:
        t = time.perf_counter()
        res = pr.related(index, rid, args.limit)
        timings.append((time.perf_counter() - t) * 1000)
        results[rid] = res
        r1_lists[rid] = [x["record_id"] for x in res["results"]]
        for item in res["results"]:
            other_row = rows_by_id[item["record_id"]]
            for reason in item["reasons"]:
                reason_total += 1
                reason_codes[reason["code"]] += 1
                if verify_reason(reason, rows_by_id[rid], other_row, index.publications[item["record_id"]]):
                    reason_ok += 1
                elif len(failures) < 20:
                    failures.append({"seed": rid, "item": item["record_id"], "reason": reason})
            # graph accuracy: series/field labels equal the WordPress category path in the packet
            graph_claims += 1
            path = ((other_row.get("metadata") or {}).get("publication_taxonomy") or {}).get("path") or []
            if not path or (item["series"] == path[-1] and item["field"] == path[0]):
                graph_ok += 1
            if not item["reasons"]:
                failures.append({"seed": rid, "item": item["record_id"], "reason": "no reason"})

    base_lists = {rid: baseline_related(rows_by_id, rid, args.limit) for rid in index.publications}
    timings.sort()
    report = {
        "schema": "sc-discovery-01-evaluation/1.0",
        "scoring_version": pr.SCORING_VERSION,
        "packets": len(rows),
        "eligible": len(index.publications),
        "excluded": dict(index.excluded),
        "limit": args.limit,
        "r1": summarize(r1_lists, rows_by_id, index),
        "baseline_production_related": summarize(base_lists, rows_by_id, index),
        "explanations": {
            "reasons": reason_total,
            "verified": reason_ok,
            "accuracy_pct": round(100 * reason_ok / max(1, reason_total), 3),
            "by_code": dict(reason_codes),
            "failures_sample": failures[:20],
        },
        "graph_relationship_accuracy_pct": round(100 * graph_ok / max(1, graph_claims), 3),
        "latency_ms": {
            "index_build_s": round(build_s, 3),
            "p50": round(timings[len(timings) // 2], 2),
            "p95": round(timings[int(len(timings) * 0.95)], 2),
            "max": round(timings[-1], 2),
        },
    }
    out = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(out)
    print(out)

    if args.review:
        rng = random.Random(20261202)
        by_field: dict[str, list[str]] = {}
        for rid, pub in index.publications.items():
            by_field.setdefault(pub.field or "(none)", []).append(rid)
        sample: list[str] = []
        fields = sorted(by_field)
        while len(sample) < args.review_size and any(by_field.values()):
            for f in fields:
                if by_field[f] and len(sample) < args.review_size:
                    sample.append(by_field[f].pop(rng.randrange(len(by_field[f]))))
        with open(args.review, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["seed_field", "seed_series", "seed_title", "seed_url", "rank", "recommended_title",
                        "recommended_url", "recommended_series", "why", "relevant (y/n)", "reason accurate (y/n)", "notes"])
            for rid in sample:
                res = results[rid]
                seed = res.get("seed") or {}
                for item in res["results"] or [{}]:
                    why = "; ".join(
                        f"{r['code']}: {', '.join(r.get('tags') or r.get('terms') or [r.get('series') or r.get('field') or ''])}"
                        for r in item.get("reasons", [])
                    )
                    w.writerow([seed.get("field"), seed.get("series"), seed.get("title"), rows_by_id[rid]["canonical_url"],
                                item.get("rank", ""), item.get("title", "(no recommendations)"), item.get("canonical_url", ""),
                                item.get("series", ""), why, "", "", ""])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
