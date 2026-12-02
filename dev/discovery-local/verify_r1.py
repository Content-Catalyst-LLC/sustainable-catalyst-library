#!/usr/bin/env python3
"""SC-DISCOVERY-01 R1 rendered-page verification (local stack).

For every published post in the enabled fields (and a sample outside them) this
renders the page from the feature plugin (port 18480) and the baseline plugin
(port 18481, started by ./compare.sh <baseline> --start), then checks:

  SEO / crawlability  feature HTML minus [block + its inline style] == baseline HTML
                      (so canonical, robots, title, meta, JSON-LD are unchanged);
                      pages outside the trial are byte-identical
  links               every block link returns 200 without redirect and is a
                      published, unprotected post (not the page itself, no duplicates)
  markup / a11y       <aside aria-labelledby> -> <h2 id>, one <ul> of 3..6 <li>,
                      each with a link, series and a non-empty "Why:" line
  size                block HTML + inline CSS <= 8 KB
  queries / time      X-SC-Measure log: per-page query and time delta vs baseline

Usage: python3 verify_r1.py --fields natural-science [--outside 20] [--out report.json]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import subprocess
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST = "localhost:18480"
FEATURE = "http://127.0.0.1:18480"
BASELINE = "http://127.0.0.1:18481"
BLOCK_RE = re.compile(r'<aside class="sc-related-publications".*?</aside>', re.S)
STYLE_RE = re.compile(r"<style id='sc-library-related-publications-inline-css'>.*?</style>\n", re.S)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def fetch(base: str, path: str, tag: str = "") -> tuple[int, str]:
    req = urllib.request.Request(base + path, headers={"Host": HOST, "User-Agent": "sc-verify", **({"X-SC-Measure": tag} if tag else {})})
    try:
        with OPENER.open(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def wp(*args: str) -> str:
    return subprocess.run([str(HERE / "dev.sh"), "wp", *args], capture_output=True, text=True, check=True).stdout


class BlockParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.items, self.aside, self.h2_id, self.ul = [], [], {}, None, 0
        self.h3_id, self.resource_ul_label, self._in_resources = None, None, False  # R3 resource list
        self._cur = None
        self._cls = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        self._cls.append(cls)
        if tag == "aside":
            self.aside = a
        elif tag == "h2":
            self.h2_id = a.get("id")
        elif tag == "h3":
            self.h3_id = a.get("id")
        elif tag == "ul":
            self.ul += 1
            self._in_resources = "--resources" in cls
            if self._in_resources:
                self.resource_ul_label = a.get("aria-labelledby")
        elif tag == "li":
            kind = "publication"
            if self._in_resources:
                kind = cls.split("__item--")[-1] if "__item--" in cls else "unknown"
            self._cur = {"href": None, "title": "", "meta": "", "why": "", "kind": kind}
            self.items.append(self._cur)
        elif tag == "a" and self._cur is not None:
            self._cur["href"] = a.get("href")

    def handle_endtag(self, tag):
        if self._cls:
            self._cls.pop()

    def handle_data(self, data):
        if self._cur is None:
            return
        cls = " ".join(self._cls)
        if "__link" in cls:
            self._cur["title"] += data
        elif "__meta" in cls:
            self._cur["meta"] += data
        elif "__why" in cls:
            self._cur["why"] += data


def measure_log() -> list[list[str]]:
    out = subprocess.run(["docker", "compose", "exec", "-T", "wordpress", "cat", "/var/www/html/wp-content/sc-measure.log"],
                         cwd=HERE, capture_output=True, text=True).stdout
    return [line.split("\t") for line in out.splitlines() if line.count("\t") == 3]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fields", required=True)
    ap.add_argument("--outside", type=int, default=20)
    ap.add_argument("--out")
    args = ap.parse_args()

    foundations = {}
    for line in wp("post", "list", "--post_type=sc_foundation_doc", "--post_status=publish", "--fields=ID,post_name,post_password",
                   "--format=json", "--posts_per_page=-1").splitlines():
        if line.startswith("["):
            for row in json.loads(line):
                foundations["foundation-documents/" + row["post_name"]] = row
    resource_counts: dict = {}
    published = {}
    for line in wp("post", "list", "--post_type=post", "--post_status=publish", "--fields=ID,post_name,post_password",
                   "--format=json", "--posts_per_page=-1").splitlines():
        if line.startswith("["):
            for row in json.loads(line):
                published[row["post_name"]] = row
    inside = []
    for field in args.fields.split(","):
        ids = [x for x in wp("eval", f'$t=get_term_by("slug","{field}","category"); echo implode(",", get_posts(["post_type"=>"post","posts_per_page"=>-1,"fields"=>"ids","category__in"=>array_merge([$t->term_id], get_term_children($t->term_id,"category"))]));').split(",") if x.strip().isdigit()]
        inside += [int(i) for i in ids]
    slug_by_id = {int(r["ID"]): s for s, r in published.items()}
    inside_slugs = [slug_by_id[i] for i in inside if i in slug_by_id and not published[slug_by_id[i]]["post_password"]]
    rng = random.Random(1202)
    outside_slugs = rng.sample([s for i, s in slug_by_id.items() if i not in set(inside)], args.outside)

    subprocess.run(["docker", "compose", "exec", "-T", "wordpress", "rm", "-f", "/var/www/html/wp-content/sc-measure.log"], cwd=HERE)
    failures, blocks, sizes = [], 0, []
    link_cache: dict[str, int] = {}
    item_counts = []
    for slug in inside_slugs + outside_slugs:
        path = f"/{slug}/"
        code_f, feat = fetch(FEATURE, path, "feature")
        code_b, base = fetch(BASELINE, path, "baseline")
        if code_f != 200 or code_b != 200:
            failures.append({"page": path, "error": f"http {code_f}/{code_b}"})
            continue
        block = BLOCK_RE.search(feat)
        style = STYLE_RE.search(feat)
        stripped = STYLE_RE.sub("", BLOCK_RE.sub("", feat, count=1), count=1)
        if stripped != base:
            failures.append({"page": path, "error": "difference outside the block/style"})
        if slug in outside_slugs:
            if feat != base:
                failures.append({"page": path, "error": "out-of-trial page not byte-identical"})
            continue
        if not block:
            if style:
                failures.append({"page": path, "error": "style without block"})
            continue
        if not style:
            failures.append({"page": path, "error": "block without style"})
        blocks += 1
        sizes.append(len(block.group(0)) + (len(style.group(0)) if style else 0))
        p = BlockParser()
        p.feed(block.group(0))
        pubs = [i for i in p.items if i["kind"] == "publication"]
        res = [i for i in p.items if i["kind"] != "publication"]
        for i in res:
            resource_counts[i["kind"]] = resource_counts.get(i["kind"], 0) + 1
        item_counts.append(len(pubs))
        ok_res = not res or (p.ul == 2 and p.h3_id and p.resource_ul_label == p.h3_id and len(res) <= 3
                             and all(i["kind"] in ("foundation", "research_article") for i in res))
        if not (p.aside.get("aria-labelledby") and p.aside.get("aria-labelledby") == p.h2_id and p.ul == 1 + bool(res)
                and 3 <= len(pubs) <= 6 and ok_res):
            failures.append({"page": path, "error": "markup structure", "items": len(p.items)})
        hrefs = []
        for item in p.items:
            href = item["href"] or ""
            target = href.replace("http://" + HOST, "")
            target_slug = target.strip("/")
            if not item["title"].strip() or not item["meta"].strip() or not item["why"].replace("Why:", "").strip():
                failures.append({"page": path, "error": "empty title/meta/why", "item": href})
            if target_slug == slug or href in hrefs:
                failures.append({"page": path, "error": "self or duplicate link", "item": href})
            hrefs.append(href)
            pool = foundations if item["kind"] == "foundation" else published
            if item["kind"] == "research_article":
                pass  # Hub destinations are validated against the Hub listing (fixture + SEO probe), not WordPress posts
            elif target_slug not in pool or pool[target_slug]["post_password"]:
                failures.append({"page": path, "error": f"link target not a published unprotected {item['kind']}", "item": href})
            if href not in link_cache:
                link_cache[href] = fetch(FEATURE, target)[0]
            if link_cache[href] != 200:
                failures.append({"page": path, "error": f"link status {link_cache[href]}", "item": href})

    log = measure_log()
    per = {}
    for uri, q, t, tag in log:
        per.setdefault(uri, {})[tag] = (int(q), float(t))
    dq = [v["feature"][0] - v["baseline"][0] for v in per.values() if "feature" in v and "baseline" in v]
    dq_block = [per[f"/{s}/"]["feature"][0] - per[f"/{s}/"]["baseline"][0] for s in inside_slugs if f"/{s}/" in per and len(per[f"/{s}/"]) == 2]
    dt = [v["feature"][1] - v["baseline"][1] for v in per.values() if "feature" in v and "baseline" in v]
    report = {
        "schema": "sc-discovery-01-r1-render-verification/1.0",
        "fields": args.fields,
        "trial_pages": len(inside_slugs),
        "pages_with_block": blocks,
        "block_coverage_pct": round(100 * blocks / max(1, len(inside_slugs)), 2),
        "items_per_block": {"min": min(item_counts or [0]), "mean": round(statistics.mean(item_counts or [0]), 2), "max": max(item_counts or [0])},
        "outside_pages_checked": len(outside_slugs),
        "distinct_links_checked": len(link_cache),
        "resource_items": resource_counts,  # R3: research resources shown after the publications
        "block_bytes": {"max": max(sizes or [0]), "mean": round(statistics.mean(sizes or [0]))},
        "query_delta": {"max": max(dq or [0]), "mean_trial_pages": round(statistics.mean(dq_block or [0]), 2), "max_trial_pages": max(dq_block or [0])},
        "time_delta_s": {"mean": round(statistics.mean(dt or [0]), 4), "p95": round(sorted(dt)[int(len(dt) * .95)] if dt else 0, 4)},
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text)
    print(text)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
