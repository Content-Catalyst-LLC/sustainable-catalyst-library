"""SC-DISCOVERY-01 R3-B: explorer "Related" from the shared engine. Pure tests: no database, no network."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library-backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import explorer_related as ex  # noqa: E402
from app import publication_recommendations as pr  # noqa: E402
from test_sc_discovery_recommendations import corpus  # noqa: E402

SEED = "wordpress:1:post:1"


def catalogue_rows(rows):
    """What library_records returns for the explorer (legacy field set)."""
    table = {}
    for r in rows:
        table[r["record_id"]] = {f: r.get(f) for f in ex.ROW_FIELDS} | {"object_type": r.get("object_type", "post"), "source_key": "wordpress-main"}
    return table


class ExplorerShared(unittest.TestCase):
    def setUp(self):
        self.rows = corpus()
        self.index = pr.build_index(self.rows, "t")
        self.table = catalogue_rows(self.rows)
        self.load_rows = lambda ids: {i: self.table[i] for i in ids if i in self.table}
        self.no_edges = lambda seed, ids: []

    def test_ranking_and_reasons_come_from_the_shared_engine(self):
        payload = ex.shared_related(self.index, SEED, 6, self.load_rows, self.no_edges)
        engine = pr.related(self.index, SEED, 6)
        self.assertEqual(payload["engine"], "shared")
        self.assertEqual(payload["schema"], "sc-library-related/1.0")
        self.assertEqual([r["record_id"] for r in payload["results"]], [r["record_id"] for r in engine["results"]])
        self.assertEqual([r["rank"] for r in payload["results"]], list(range(1, len(payload["results"]) + 1)))

    def test_identifiers_and_canonical_urls_come_from_the_catalogue(self):
        payload = ex.shared_related(self.index, SEED, 6, self.load_rows, self.no_edges)
        for r in payload["results"]:
            row = self.table[r["record_id"]]
            for field in ex.ROW_FIELDS:
                self.assertEqual(r[field], row[field], field)

    def test_evidence_classes_are_never_conflated(self):
        payload = ex.shared_related(self.index, SEED, 6, self.load_rows, self.no_edges)
        for r in payload["results"]:
            self.assertNotIn("documented", r["evidence"])  # no recorded edges: nothing is "established"
            self.assertEqual(r["relationships"], [])
            for reason in r["reasons"]:
                expected = "classification" if reason["code"] in ("same_series", "same_field") else "inferred"
                self.assertEqual(reason["evidence"], expected)
            self.assertEqual(sorted({x["evidence"] for x in r["reasons"]}), sorted(r["evidence"]))

    def test_documented_relationships_only_from_recorded_edges_with_the_seed(self):
        target = ex.shared_related(self.index, SEED, 6, self.load_rows, self.no_edges)["results"][0]["record_id"]
        edges = [
            {"source_record_id": SEED, "target_record_id": target, "relation": "extends", "directed": True, "provenance": {"source": "editorial review"}},
            {"source_record_id": target, "target_record_id": SEED, "relation": "cites", "directed": True, "provenance": {}},
            {"source_record_id": "wordpress:1:post:99", "target_record_id": target, "relation": "cites"},  # not with the seed
            {"source_record_id": SEED, "target_record_id": target, "relation": "  "},  # no relation
        ]
        payload = ex.shared_related(self.index, SEED, 6, self.load_rows, lambda s, ids: edges)
        first = payload["results"][0]
        self.assertEqual(first["evidence"][0], "documented")
        self.assertEqual(first["relationships"], [
            {"relation": "extends", "direction": "outgoing", "provenance_source": "editorial review"},
            {"relation": "cites", "direction": "incoming"},
        ])
        for r in payload["results"][1:]:
            self.assertNotIn("documented", r["evidence"])

    def test_records_no_longer_public_or_duplicate_urls_are_dropped(self):
        payload = ex.shared_related(self.index, SEED, 6, self.load_rows, self.no_edges)
        ids = [r["record_id"] for r in payload["results"]]
        hidden = ids[0]
        dup_table = dict(self.table)
        dup_table[ids[2]] = dict(dup_table[ids[2]], canonical_url=dup_table[ids[1]]["canonical_url"])
        loader = lambda want: {i: dup_table[i] for i in want if i in dup_table and i != hidden}
        out = ex.shared_related(self.index, SEED, 6, loader, self.no_edges)
        out_ids = [r["record_id"] for r in out["results"]]
        self.assertNotIn(hidden, out_ids)
        self.assertNotIn(ids[2], out_ids)
        self.assertEqual(len({r["canonical_url"] for r in out["results"]}), len(out_ids))

    def test_non_seed_types_and_empty_lists_fall_back_to_legacy(self):
        self.assertIsNone(ex.shared_related(self.index, "wordpress:1:page:5", 6, self.load_rows, self.no_edges))
        self.assertIsNone(ex.shared_related(self.index, SEED, 6, lambda ids: {}, self.no_edges))

    def test_route_default_is_the_legacy_payload_unchanged(self):
        legacy = lambda rid, limit: [{"record_id": "x", "affinity": 3}]
        self.assertEqual(ex.related_payload(SEED, 6, "legacy", legacy),
                         {"schema": "sc-library-related/1.0", "record_id": SEED, "results": [{"record_id": "x", "affinity": 3}]})

    def test_route_shared_falls_back_to_legacy_when_the_index_is_unavailable(self):
        original = pr.current_index
        pr.current_index = lambda: (_ for _ in ()).throw(RuntimeError("database down"))
        try:
            out = ex.related_payload(SEED, 6, "shared", lambda rid, limit: [{"record_id": "x"}])
        finally:
            pr.current_index = original
        self.assertEqual(out["engine"], "legacy")
        self.assertEqual(out["results"], [{"record_id": "x"}])


if __name__ == "__main__":
    unittest.main()
