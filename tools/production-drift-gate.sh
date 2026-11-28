#!/usr/bin/env bash
# Production drift gate for the WordPress Library plugin (SC-SEO-STAB-01).
#
# release/production-baseline.sha256 records every file of the plugin exactly as it runs in production
# after the last recorded release. Before deploying a build, hash the LIVE plugin directory and pipe it in:
#
#   (cd <live>/wp-content/plugins/sustainable-catalyst-library && find . -type f | LC_ALL=C sort | xargs sha256sum) \
#     | tools/production-drift-gate.sh
#
# Exit 0: production matches the baseline, so deploying main cannot overwrite an unrecorded production fix.
# Exit 1: production holds changes main does not (hotfixes, manual edits). Port them into main and refresh the
#         baseline (tools/production-drift-gate.sh --write) before deploying.
#   --write   regenerate the baseline from this checkout's plugin directory (after a recorded release).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="$ROOT/release/production-baseline.sha256"
PLUGIN="$ROOT/sustainable-catalyst-library"
hash_tree() { (cd "$1" && find . -type f ! -name '.DS_Store' | LC_ALL=C sort | xargs shasum -a 256); }
norm() { awk '{h=$1; $1=""; sub(/^ +\*?/, ""); print h "  " $0}' | LC_ALL=C sort -k2; }

if [ "${1:-}" = "--write" ]; then hash_tree "$PLUGIN" > "$BASE"; echo "baseline written: $(wc -l < "$BASE") files"; exit 0; fi
[ -t 0 ] && { sed -n 2,16p "$0"; exit 2; }
live=$(mktemp); base=$(mktemp); trap 'rm -f "$live" "$base"' EXIT
norm > "$live"; norm < "$BASE" > "$base"
[ -s "$live" ] || { echo "ABORT: empty live listing" >&2; exit 2; }
python3 - "$base" "$live" <<'PY'
import sys
def load(p):
    d = {}
    for line in open(p):
        h, _, f = line.rstrip("\n").partition("  ")
        if f: d[f] = h
    return d
base, live = load(sys.argv[1]), load(sys.argv[2])
changed = sorted(f for f in base.keys() & live.keys() if base[f] != live[f])
added = sorted(live.keys() - base.keys())
removed = sorted(base.keys() - live.keys())
for label, items in (("CHANGED in production", changed), ("ONLY in production", added), ("MISSING from production", removed)):
    for f in items: print(f"{label}: {f}")
if changed or added or removed:
    print(f"DRIFT: {len(changed)} changed, {len(added)} production-only, {len(removed)} missing. Port production changes into main before deploying.")
    sys.exit(1)
print(f"PASS: production matches the recorded baseline ({len(base)} files)")
PY
