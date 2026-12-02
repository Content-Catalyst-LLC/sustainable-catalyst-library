#!/usr/bin/env python3
"""SC-DISCOVERY-01 R3: prove that resource types leave publication results intact.

  python3 dev/discovery-local/compare_types.py PACKETS.json [EXTRA_PACKETS.json ...] \
      [--baseline-module DIR] [--kinds foundation,research_article] [--out report.json]

1. Default configuration vs the R1 module in DIR (optional): every related() list identical.
2. With extra packets and --kinds: for every publication seed, the list with types enabled,
   minus its non-publication items, must be a prefix-preserving subsequence of the publications-only
   list (a resource can take a slot; it can never reorder publications). Reports how often each type
   appears, and every appearance with its reasons, for human relevance review.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "library-backend"))
from app import publication_recommendations as pr  # noqa: E402


def load_module(directory: str):
    spec = importlib.util.spec_from_file_location("r1_baseline", Path(directory) / "app" / "publication_recommendations.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


def manifest_delta(a: dict, b: dict) -> dict:
    """Exact comparison, except related scores (rounded to 3 places) which drift with the clock via recency."""
    keys = sorted(k for k in set(a) | set(b) if k != "related" and a.get(k) != b.get(k))
    structural, max_delta = 0, 0.0
    for pid in set(a["related"]) | set(b["related"]):
        ra, rb = a["related"].get(pid, []), b["related"].get(pid, [])
        if [(x[0], x[2]) for x in ra] != [(y[0], y[2]) for y in rb]:
            structural += 1
            continue
        for x, y in zip(ra, rb):
            max_delta = max(max_delta, abs(x[1] - y[1]))
    return {"other_keys_different": keys, "related_lists_different": structural, "max_score_delta": round(max_delta, 4)}


def ids(result: dict) -> list[str]:
    return [r["record_id"] for r in result["results"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("packets")
    ap.add_argument("extra", nargs="*")
    ap.add_argument("--baseline-module")
    ap.add_argument("--kinds", default="")
    ap.add_argument("--out")
    args = ap.parse_args()

    rows = json.loads(Path(args.packets).read_text())
    extra = [r for path in args.extra for r in json.loads(Path(path).read_text())]
    report: dict = {"publications": 0}

    default = pr.build_index(rows + extra, "default")  # extra rows must be ignored by default
    seeds = [rid for rid, p in default.publications.items() if p.kind == "publication"]
    report["publications"] = len(seeds)
    report["default_ignores_other_types"] = len(default.publications) == len(seeds)

    if args.baseline_module:
        old = load_module(args.baseline_module)
        old_index = old.build_index(rows, "default")
        diffs = [rid for rid in seeds if ids(old.related(old_index, rid)) != ids(pr.related(default, rid))]
        same_reasons = all(
            [r["reasons"] for r in old.related(old_index, rid)["results"]] == [r["reasons"] for r in pr.related(default, rid)["results"]]
            for rid in seeds[:400]
        )
        old_manifest = old.manifest(old_index)
        new_manifest = pr.manifest(default)
        report["default_vs_r1"] = {
            "lists_compared": len(seeds),
            "lists_different": len(diffs),
            "reasons_identical_first_400": same_reasons,
            "manifest_identical": old_manifest == new_manifest,
            "manifest_delta": manifest_delta(old_manifest, new_manifest),
            "examples": diffs[:5],
        }

    if args.kinds:
        kinds = pr.enabled_kinds(args.kinds)
        typed = pr.build_index(rows + extra, "typed", kinds)
        appearances: Counter = Counter()
        lists_with: Counter = Counter()
        violations, samples = [], []
        for rid in seeds:
            base_ids = ids(pr.related(default, rid))
            res = pr.related(typed, rid)
            pubs_only = [r["record_id"] for r in res["results"] if "resource_type" not in r]
            # The publication part of the list is exactly the publications-only list.
            if pubs_only != base_ids:
                violations.append(rid)
            kinds_here = Counter(r.get("resource_type", "publication") for r in res["results"])
            for kind, count in kinds_here.items():
                if kind != "publication":
                    appearances[kind] += count
                    lists_with[kind] += 1
            for r in res["results"]:
                if "resource_type" in r:
                    samples.append({
                        "seed": typed.publications[rid].title,
                        "resource": r["title"],
                        "type": r["resource_type"],
                        "rank": r["rank"],
                        "score": r["score"],
                        "reasons": r["reasons"],
                    })
        resource_seeds = {}
        for rid, p in typed.publications.items():
            if p.kind != "publication":
                res = pr.related(typed, rid)
                resource_seeds[p.kind] = resource_seeds.get(p.kind, Counter())
                resource_seeds[p.kind][res["state"]] += 1
        report["typed"] = {
            "kinds": list(kinds),
            "eligible": dict(Counter(p.kind for p in typed.publications.values())),
            "excluded": dict(typed.excluded),
            "order_violations": len(violations),
            "violation_examples": violations[:5],
            "appearances": dict(appearances),
            "lists_with_type": dict(lists_with),
            "resource_seed_states": {k: dict(v) for k, v in resource_seeds.items()},
            "manifest_publications_only": all(isinstance(row[0], int) for row in pr.manifest(typed)["publications"]),
            "samples": samples,
        }

    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text)
    summary = {k: v for k, v in report.items() if k != "typed"}
    if "typed" in report:
        summary["typed"] = {k: v for k, v in report["typed"].items() if k != "samples"}
    print(json.dumps(summary, indent=2))
    ok = report.get("default_ignores_other_types", False)
    ok = ok and report.get("default_vs_r1", {}).get("lists_different", 0) == 0
    ok = ok and report.get("typed", {}).get("order_violations", 0) == 0
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
