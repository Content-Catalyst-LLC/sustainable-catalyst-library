#!/usr/bin/env python3
"""Alternating feature/baseline timing (TTFB + total) over a fixed page sample.
Usage: perf.py <label> <rounds> <slug>...   (baseline must be started: compare.sh <dir> --start)"""
import json, statistics, subprocess, sys
label, rounds, slugs = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
def t(port, slug):
    out = subprocess.run(["curl", "-s", "-o", "/dev/null", "-H", "Host: localhost:18480", "-w", "%{time_starttransfer} %{time_total} %{size_download}",
                          f"http://127.0.0.1:{port}/{slug}/"], capture_output=True, text=True).stdout.split()
    return float(out[0]), float(out[1]), int(out[2])
for s in slugs: t(18480, s); t(18481, s)  # warm opcache/object cache
res = {"feature": [], "baseline": []}; size = {}
for r in range(rounds):
    for s in slugs:
        order = (("feature", 18480), ("baseline", 18481)) if r % 2 == 0 else (("baseline", 18481), ("feature", 18480))
        for name, port in order:
            ttfb, total, n = t(port, s); res[name].append(ttfb); size.setdefault(name, {})[s] = n
def pct(v, p): v = sorted(v); return round(v[min(len(v) - 1, int(len(v) * p))] * 1000, 1)
out = {"label": label, "samples_per_side": len(res["feature"]), "pages": len(slugs),
       **{k: {"ttfb_ms_p50": pct(v, .5), "ttfb_ms_p95": pct(v, .95), "ttfb_ms_mean": round(statistics.mean(v) * 1000, 1),
              "html_bytes_mean": round(statistics.mean(size[k].values()))} for k, v in res.items()}}
out["delta_ttfb_ms_p50"] = round(out["feature"]["ttfb_ms_p50"] - out["baseline"]["ttfb_ms_p50"], 1)
out["delta_html_bytes_mean"] = out["feature"]["html_bytes_mean"] - out["baseline"]["html_bytes_mean"]
print(json.dumps(out, indent=1))
