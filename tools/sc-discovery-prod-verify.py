#!/usr/bin/env python3
"""SC-DISCOVERY-01 R1 production verification (read-only, public HTTP only).

  capture  <urls.txt> <out.json>              SEO signature of each page before release
  compare  <before.json> <out.json> [--expect-block]
                                              re-fetch, compare SEO signatures, check the block

The SEO signature is: HTTP status, final URL, canonical, robots meta, <title>, meta description,
Open Graph/Twitter meta, and a hash of every JSON-LD block. After release, every signature must be
unchanged. With --expect-block, each page must carry one related-publications block with 3-6 links,
and each link must return 200 without redirect, be self-canonical and indexable.

Requests go through curl (the site's WAF rejects Python's default client), sequentially, one per
second by default (--delay). Nothing is written to the site.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
import time
from pathlib import Path

UA = "sc-discovery-verify/1.0 (read-only)"
BLOCK_RE = re.compile(r'<aside class="sc-related-publications".*?</aside>', re.S)
HREF_RE = re.compile(r'<a class="sc-related-publications__link" href="([^"]+)"')


def fetch(url: str) -> tuple[int, str, str]:
    proc = subprocess.run(["curl", "-s", "-A", UA, "--max-time", "30", "-w", "\n%{http_code} %{redirect_url}", url],
                          capture_output=True, text=True)
    body, _, tail = proc.stdout.rpartition("\n")
    code, _, redirect = tail.partition(" ")
    return int(code or 0), redirect.strip(), body


def _meta(body: str, attr: str, name: str) -> str:
    m = re.search(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', body)
    return html.unescape(m.group(1)) if m else ""


def signature(code: int, redirect: str, body: str) -> dict:
    head = body.split("</head>", 1)[0]
    canonical = re.search(r'<link rel="canonical" href="([^"]*)"', head)
    title = re.search(r"<title>(.*?)</title>", head, re.S)
    social = sorted(set(re.findall(r'<meta (?:property|name)="((?:og|twitter|article):[^"]+)" content="([^"]*)"', head)))
    jsonld = [hashlib.sha256(b.strip().encode()).hexdigest()[:16]
              for b in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', body, re.S)]
    return {
        "status": code, "redirect": redirect,
        "canonical": canonical.group(1) if canonical else "",
        "robots": _meta(head, "name", "robots"),
        "title": html.unescape(title.group(1).strip()) if title else "",
        "description": _meta(head, "name", "description"),
        "social": ["%s=%s" % pair for pair in social if pair[0] not in ("article:modified_time", "og:updated_time")],
        "jsonld": jsonld,
    }


def capture(args) -> int:
    urls = [u.strip() for u in Path(args.urls).read_text().splitlines() if u.strip()]
    out = {}
    for u in urls:
        code, redirect, body = fetch(u)
        out[u] = signature(code, redirect, body)
        time.sleep(args.delay)
    Path(args.out).write_text(json.dumps({"schema": "sc-discovery-prod-signature/1.0", "captured": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pages": out}, indent=1))
    bad = [u for u, s in out.items() if s["status"] != 200 or s["redirect"] or s["canonical"] != u or "noindex" in s["robots"]]
    print(json.dumps({"pages": len(out), "not_200_canonical_indexable": bad[:20], "problems": len(bad)}, indent=1))
    return 0 if not bad else 1


def compare(args) -> int:
    before = json.loads(Path(args.before).read_text())["pages"]
    failures, blocks, link_status = [], 0, {}
    for u, old in before.items():
        code, redirect, body = fetch(u)
        new = signature(code, redirect, body)
        changed = {k: [old[k], new[k]] for k in old if old[k] != new[k]}
        if changed:
            failures.append({"page": u, "error": "seo_signature_changed", "fields": changed})
        block = BLOCK_RE.findall(body)
        if args.expect_block:
            if len(block) != 1:
                failures.append({"page": u, "error": f"blocks={len(block)}"})
            else:
                blocks += 1
                links = HREF_RE.findall(block[0])
                if not 3 <= len(links) <= 6 or len(set(links)) != len(links) or u in links:
                    failures.append({"page": u, "error": "link_count_or_duplicate", "links": links})
                for link in links:
                    if link not in link_status:
                        time.sleep(args.delay)
                        lc, lr, lb = fetch(link)
                        ls = signature(lc, lr, lb)
                        link_status[link] = "ok" if (lc == 200 and not lr and ls["canonical"] == link and "noindex" not in ls["robots"]) else f"{lc} {lr} canonical={ls['canonical']} robots={ls['robots']}"
                    if link_status[link] != "ok":
                        failures.append({"page": u, "error": "bad_link", "link": link, "detail": link_status[link]})
        elif block:
            failures.append({"page": u, "error": "unexpected_block"})
        time.sleep(args.delay)
    report = {"schema": "sc-discovery-prod-compare/1.0", "checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "pages": len(before), "pages_with_block": blocks, "distinct_links": len(link_status),
              "failures": failures, "result": "PASS" if not failures else "FAIL"}
    Path(args.out).write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "failures"} | {"failures": failures[:10]}, indent=1))
    return 0 if not failures else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture"); c.add_argument("urls"); c.add_argument("out")
    d = sub.add_parser("compare"); d.add_argument("before"); d.add_argument("out"); d.add_argument("--expect-block", action="store_true")
    for p in (c, d):
        p.add_argument("--delay", type=float, default=1.0)
    args = ap.parse_args()
    return capture(args) if args.cmd == "capture" else compare(args)


if __name__ == "__main__":
    sys.exit(main())
