"""SC-SEO-STAB-01: main's WordPress plugin tree must equal the recorded production baseline.

A change to any plugin file must refresh release/production-baseline.sha256 in the same PR
(tools/production-drift-gate.sh --write), so the baseline always describes what main deploys and the
drift gate can detect production-only edits before a deployment overwrites them.
"""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "sustainable-catalyst-library"
BASELINE = ROOT / "release" / "production-baseline.sha256"


def _baseline():
    rows = {}
    for line in BASELINE.read_text().splitlines():
        digest, _, path = line.partition("  ")
        rows[path.lstrip("*")] = digest
    return rows


def test_plugin_tree_matches_production_baseline():
    recorded = _baseline()
    actual = {
        "./" + str(p.relative_to(PLUGIN)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in PLUGIN.rglob("*") if p.is_file() and p.name != ".DS_Store"
    }
    changed = sorted(f for f in recorded.keys() & actual.keys() if recorded[f] != actual[f])
    assert not changed, f"plugin files differ from release/production-baseline.sha256 (run tools/production-drift-gate.sh --write): {changed[:10]}"
    assert actual.keys() == recorded.keys(), (
        f"added {sorted(actual.keys() - recorded.keys())[:10]}, removed {sorted(recorded.keys() - actual.keys())[:10]}"
    )


def test_drift_gate_detects_production_only_change(tmp_path):
    import subprocess
    listing = BASELINE.read_text()
    ok = subprocess.run(["bash", str(ROOT / "tools/production-drift-gate.sh")], input=listing, text=True, capture_output=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    first = listing.splitlines()[0]
    drifted = listing.replace(first, "0" * 64 + first[64:], 1)
    bad = subprocess.run(["bash", str(ROOT / "tools/production-drift-gate.sh")], input=drifted, text=True, capture_output=True)
    assert bad.returncode == 1 and "CHANGED in production" in bad.stdout
