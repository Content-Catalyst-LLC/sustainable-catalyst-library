#!/usr/bin/env python3
"""SC-DISCOVERY-01 R3-B: compare the explorer's legacy "Related" ranking with the shared engine.

Runs in-process against a local catalogue (DATABASE_URL), every publication as a seed:

  DATABASE_URL=... python3 dev/discovery-local/compare_explorer.py --out report.json [--limit 6] [--review-per-field 2]

Measures, for both rankings with the same signals from the shared core:
  relevance (text similarity, tag overlap, share of results with a verifiable connection), relationship
  accuracy (documented vs suggested), interdisciplinary reach, diversity, coverage, duplicates,
  explanation accuracy (every shown reason re-checked against the records), latency and queries.
Writes a side-by-side review sample per field for human relevance review.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "library-backend"))
from app import explorer_related as ex  # noqa: E402
from app import publication_recommendations as pr  # noqa: E402
from app import query  # noqa: E402
from app.db import get_pool  # noqa: E402


def pct(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 2) if values else None


def load_texts(index):
    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT record_id,title,abstract,left(body_text,%s) AS body_text,tags,object_type FROM library_records", (pr.BODY_CHARS,))
        return {r["record_id"]: r for r in cur.fetchall()}


def verify_reason(reason, seed_row, other_row, seed, other):
    code = reason["code"]
    if code == "shared_tags":
        a = {pr.normalize_tag(t) for t in seed_row.get("tags") or []}
        b = {pr.normalize_tag(t) for t in other_row.get("tags") or []}
        return bool(reason.get("tags")) and all(pr.normalize_tag(t) in a and pr.normalize_tag(t) in b for t in reason["tags"])
    if code == "same_series":
        return bool(seed.series) and seed.series == other.series == reason.get("series")
    if code == "same_field":
        return bool(seed.field) and seed.field == other.field == reason.get("field") and seed.series != other.series
    if code == "similar_text":
        def text(r):
            return pr.fold(" ".join(str(r.get(k) or "") for k in ("title", "abstract", "body_text")))
        ta, tb = text(seed_row), text(other_row)
        # a shown term must be a whole word (or its plural) in both records, never a fragment
        whole = lambda t, s: re.search(r"(?<![^\W_])" + re.escape(t) + r"(?:s|es)?(?![^\W_])", s) is not None
        return bool(reason.get("terms")) and all(whole(t, ta) and whole(t, tb) for t in reason["terms"])
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--review-per-field", type=int, default=2)
    args = ap.parse_args()

    index = pr.current_index(force=True)
    texts = load_texts(index)
    seeds = sorted(rid for rid, p in index.publications.items() if p.kind == "publication")
    calls = Counter()
    rows_loader, edges_loader = ex.db_rows, ex.db_edges

    def counted_rows(ids):
        calls["shared_rows_query"] += 1
        return rows_loader(ids)

    def counted_edges(seed, ids):
        calls["shared_edges_query"] += 1
        return edges_loader(seed, ids)

    per = {"legacy": defaultdict(list), "shared": defaultdict(list)}
    by_field = defaultdict(lambda: {"legacy": defaultdict(list), "shared": defaultdict(list)})
    shown = {"legacy": Counter(), "shared": Counter()}
    reason_checks, reason_fail, fail_examples = Counter(), Counter(), []
    engine_used = Counter()
    documented = 0
    review = defaultdict(list)
    random.seed(20261203)

    for rid in seeds:
        seed = index.publications[rid]
        t0 = time.perf_counter()
        legacy = query.related_records(rid, args.limit)
        t1 = time.perf_counter()
        shared_payload = ex.shared_related(index, rid, args.limit, counted_rows, counted_edges)
        t2 = time.perf_counter()
        engine_used["shared" if shared_payload else "legacy_fallback"] += 1
        shared = shared_payload["results"] if shared_payload else legacy
        per["legacy"]["latency_ms"].append((t1 - t0) * 1000)
        per["shared"]["latency_ms"].append((t2 - t1) * 1000 + (0 if shared_payload else (t1 - t0) * 1000))
        for name, results in (("legacy", legacy), ("shared", shared)):
            m = per[name]
            f = by_field[seed.field or "(none)"][name]
            ids = [r["record_id"] for r in results]
            m["count"].append(len(ids)); f["count"].append(len(ids))
            shown[name].update(ids)
            others = [index.publications.get(i) for i in ids]
            pubs = [o for o in others if o is not None and o.kind == "publication"]
            m["non_publication"].append(sum(1 for o in others if o is None or o.kind != "publication"))
            texts_sim, tags, explainable, cross, fields, series = [], [], 0, 0, set(), set()
            for o in pubs:
                parts = pr._components(index, seed, o)
                texts_sim.append(parts["text"]); tags.append(parts["tag_score"])
                if parts["shared_tags"] or parts["same_series"] or parts["text"] >= 0.15:
                    explainable += 1
                if o.field and seed.field and o.field != seed.field:
                    cross += 1
                fields.add(o.field); series.add(o.series)
            for key, value in (("text_similarity", texts_sim), ("tag_overlap", tags)):
                if value:
                    m[key].append(statistics.mean(value)); f[key].append(statistics.mean(value))
            if ids:
                m["verifiable_share"].append(explainable / len(ids)); f["verifiable_share"].append(explainable / len(ids))
                m["cross_field_share"].append(cross / len(ids)); f["cross_field_share"].append(cross / len(ids))
                m["distinct_series"].append(len(series)); m["distinct_fields"].append(len(fields))
            if len(pubs) > 1:
                m["intra_list_similarity"].append(statistics.mean(pr._cosine(a.vector, b.vector) for a, b in combinations(pubs, 2)))
            urls = [r.get("canonical_url") for r in results]
            titles = [pr.clean_text(r.get("title")).casefold() for r in results]
            dup = sum(1 for a, b in combinations(pubs, 2) if pr.is_duplicate(a, b))
            m["duplicates"].append(dup + (len(urls) - len(set(urls))) + (len(titles) - len(set(titles))))
            m["seed_in_own_list"].append(int(rid in ids))
        if shared_payload:
            for r in shared_payload["results"]:
                documented += int("documented" in r["evidence"])
                other = index.publications.get(r["record_id"])
                for reason in r["reasons"]:
                    reason_checks[reason["code"]] += 1
                    ok = other is not None and verify_reason(reason, texts[rid], texts[r["record_id"]], seed, other)
                    if not ok:
                        reason_fail[reason["code"]] += 1
                        if len(fail_examples) < 10:
                            fail_examples.append({"seed": rid, "other": r["record_id"], "reason": reason})
        review[seed.field].append(rid)

    def summary(m):
        out = {}
        for key, values in m.items():
            if key == "latency_ms":
                out[key] = {"p50": pct(values, .5), "p95": pct(values, .95), "max": round(max(values), 2)}
            elif values:
                out[key] = round(statistics.mean(values), 4)
        out["seeds_with_0"] = sum(1 for c in m["count"] if c == 0)
        out["seeds_with_lt3"] = sum(1 for c in m["count"] if c < 3)
        return out

    catalogue = len(index.publications)
    report = {
        "schema": "sc-discovery-r3b-explorer-comparison/1.0",
        "seeds": len(seeds),
        "limit": args.limit,
        "engine_used": dict(engine_used),
        "legacy": summary(per["legacy"]) | {"distinct_records_shown": len(shown["legacy"])},
        "shared": summary(per["shared"]) | {"distinct_records_shown": len(shown["shared"])},
        "overlap_jaccard_mean": None,
        "queries_per_request": {"legacy": 1, "shared": round((calls["shared_rows_query"] + calls["shared_edges_query"]) / max(1, engine_used["shared"]), 2),
                                "shared_index_rebuild": "in memory; rebuilt only when the catalogue fingerprint changes"},
        "explanations": {"checked": dict(reason_checks), "failed": dict(reason_fail), "examples": fail_examples},
        "relationships": {"documented_results": documented, "library_edges": None},
        "catalogue_publications": catalogue,
        "by_field": {},
    }
    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM library_edges")
        report["relationships"]["library_edges"] = int(cur.fetchone()["n"])
    for field, data in sorted(by_field.items()):
        report["by_field"][field] = {name: {k: round(statistics.mean(v), 3) for k, v in d.items() if v} for name, d in data.items()}
        report["by_field"][field]["seeds"] = len(data["legacy"]["count"])

    jac = []
    samples = []
    for field, rids in sorted(review.items()):
        for rid in random.sample(rids, min(args.review_per_field, len(rids))):
            legacy = query.related_records(rid, args.limit)
            payload = ex.shared_related(index, rid, args.limit, ex.db_rows, ex.db_edges)
            samples.append({
                "field": field,
                "seed": index.publications[rid].title,
                "legacy": [r["title"] for r in legacy],
                "shared": [{"title": r["title"], "evidence": r["evidence"], "reasons": r["reasons"]} for r in (payload or {}).get("results", [])],
            })
    for rid in seeds:
        a = {r["record_id"] for r in query.related_records(rid, args.limit)}
        payload = ex.shared_related(index, rid, args.limit, ex.db_rows, ex.db_edges)
        b = {r["record_id"] for r in (payload or {}).get("results", [])} or a
        jac.append(len(a & b) / len(a | b) if a | b else 1.0)
    report["overlap_jaccard_mean"] = round(statistics.mean(jac), 4)
    report["review_sample"] = samples
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({k: v for k, v in report.items() if k not in ("by_field", "review_sample")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
