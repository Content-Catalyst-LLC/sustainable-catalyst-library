"""SC-DISCOVERY-01 R1: explained publication recommendations (pure scoring core, no database)."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library-backend"))

from app import publication_recommendations as pr  # noqa: E402

BODY = {
    "soil": "Soil chemistry covers nitrogen cycling, phosphorus availability, cation exchange and soil organic carbon in land systems.",
    "water": "Water chemistry covers nitrogen runoff, phosphorus loading, dissolved oxygen and contaminant monitoring in rivers.",
    "air": "Atmospheric chemistry covers ozone, aerosols, nitrogen oxides and greenhouse gases in the climate system.",
    "agri": "Agriculture depends on nitrogen fertilizer, phosphorus cycles and soil fertility in food systems.",
    "myth": "Dragon boat festivals honour legendary poets through ritual races, rice dumplings and seasonal offerings.",
}


def rec(post_id, title, body, series, field, tags, **meta):
    metadata = {
        "wordpress_post_type": "post",
        "wordpress_status": "publish",
        "publication_taxonomy": {"field": field, "series": series, "path": [field, series]},
    }
    metadata.update(meta)
    return {
        "record_id": f"wordpress:1:post:{post_id}",
        "object_type": "post",
        "title": title,
        "canonical_url": f"https://sustainablecatalyst.com/{post_id}-slug/",
        "abstract": body,
        "body_text": body * 3,
        "visibility": "public",
        "publication_status": "published",
        "published_at": "2026-04-30T04:18:47Z",
        "source_updated_at": "2026-05-01T04:18:47Z",
        "topics": [series.replace("&", "&amp;")],
        "tags": tags,
        "metadata": metadata,
    }


def corpus():
    return [
        rec(1, "Soil Chemistry, Nutrient Cycles, and Land Systems", BODY["soil"], "Chemistry", "Natural Science",
            ["soil chemistry", "Nutrient Cycles", "Phosphorus", "nitrogen cycling"]),
        rec(2, "Water Chemistry and Environmental Monitoring", BODY["water"], "Chemistry", "Natural Science",
            ["water quality", "Phosphorus", "nitrogen cycling"]),
        rec(3, "Atmospheric Chemistry and Climate Processes", BODY["air"], "Chemistry", "Natural Science",
            ["atmosphere", "nitrogen oxides"]),
        rec(4, "Nutrient Cycles, Agriculture, and Ecological Stress", BODY["agri"], "Sustainable Development",
            "Sustainable Systems", ["nutrient cycles", "phosphorus", "Agriculture"]),
        rec(5, "The Dragon Boat Festival, Ritual Memory, and Legendary Origins", BODY["myth"],
            "Chinese Myth, Folklore & Legend", "Mythology", ["Chinese festivals"]),
        # republished duplicate of 1 ("-2" slug) must never be recommended next to its original
        rec(6, "Soil Chemistry, Nutrient Cycles, and Land Systems", BODY["soil"], "Chemistry", "Natural Science",
            ["soil chemistry", "Phosphorus"]),
        # ineligible records
        rec(7, "Protected Soil Draft", BODY["soil"], "Chemistry", "Natural Science", ["Phosphorus"],
            wordpress_password_protected=True),
        rec(8, "Noindex Soil Note", BODY["soil"], "Chemistry", "Natural Science", ["Phosphorus"], wordpress_noindex=True),
        {**rec(9, "Soil Page", BODY["soil"], "Chemistry", "Natural Science", ["Phosphorus"]), "object_type": "page",
         "record_id": "wordpress:1:page:9"},
        {**rec(10, "Withdrawn Soil", BODY["soil"], "Chemistry", "Natural Science", ["Phosphorus"]),
         "publication_status": "withdrawn"},
    ]


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.index = pr.build_index(corpus(), "fixture")

    def ids(self, record_id, limit=6):
        return [r["record_id"] for r in pr.related(self.index, record_id, limit)["results"]]

    def test_ineligible_records_are_excluded_from_index_and_results(self):
        self.assertEqual(dict(self.index.excluded), {"password_protected": 1, "noindex": 1, "not_publication": 1, "not_public": 1})
        for bad in ("wordpress:1:post:7", "wordpress:1:post:8", "wordpress:1:page:9", "wordpress:1:post:10"):
            self.assertNotIn(bad, self.ids("wordpress:1:post:1"))
        self.assertEqual(pr.related(self.index, "wordpress:1:post:7")["state"], "not_eligible")

    def test_no_self_links_or_duplicate_titles(self):
        ids = self.ids("wordpress:1:post:1")
        self.assertNotIn("wordpress:1:post:1", ids)
        self.assertNotIn("wordpress:1:post:6", ids)
        self.assertNotIn("wordpress:1:post:1", self.ids("wordpress:1:post:6"))

    def test_relevant_items_rank_and_unrelated_items_do_not_appear(self):
        ids = self.ids("wordpress:1:post:1")
        self.assertIn("wordpress:1:post:2", ids)
        self.assertIn("wordpress:1:post:4", ids)  # cross-series, shares tags and vocabulary
        self.assertNotIn("wordpress:1:post:5", ids)  # nothing explainable connects them

    def test_every_reason_is_verifiable(self):
        rows = {r["record_id"]: r for r in corpus()}
        for seed_id in self.index.publications:
            for item in pr.related(self.index, seed_id)["results"]:
                self.assertTrue(item["reasons"], item)
                seed, other = rows[seed_id], rows[item["record_id"]]
                for reason in item["reasons"]:
                    if reason["code"] == "shared_tags":
                        for tag in reason["tags"]:
                            self.assertIn(pr.normalize_tag(tag), {pr.normalize_tag(t) for t in seed["tags"]})
                            self.assertIn(pr.normalize_tag(tag), {pr.normalize_tag(t) for t in other["tags"]})
                    elif reason["code"] == "same_series":
                        self.assertEqual(reason["series"], other["metadata"]["publication_taxonomy"]["series"])
                        self.assertEqual(seed["metadata"]["publication_taxonomy"]["series"], reason["series"])
                    elif reason["code"] == "similar_text":
                        for term in reason["terms"]:
                            self.assertIn(term, (seed["title"] + seed["abstract"]).casefold())
                            self.assertIn(term, (other["title"] + other["abstract"]).casefold())

    def test_entities_are_decoded_and_series_from_taxonomy(self):
        pub = self.index.publications["wordpress:1:post:5"]
        self.assertEqual(pub.series, "Chinese Myth, Folklore & Legend")
        self.assertEqual(pr.clean_text("Risk &amp; Resilience"), "Risk & Resilience")

    def test_fallback_series_from_topics_without_taxonomy(self):
        row = rec(11, "Fallback", BODY["soil"], "Chemistry", "Natural Science", ["x"])
        row["metadata"].pop("publication_taxonomy")
        index = pr.build_index([row], "f")
        self.assertEqual(index.publications[row["record_id"]].series, "Chemistry")
        self.assertEqual(index.publications[row["record_id"]].field, "")

    def test_series_cap_and_determinism(self):
        rows = [rec(100 + i, f"Chemistry topic {i} nitrogen phosphorus", BODY["soil"] + f" variant{i}", "Chemistry",
                    "Natural Science", ["Phosphorus", "nitrogen cycling"]) for i in range(10)]
        rows.append(rec(200, "Nutrient Cycles in Agriculture", BODY["agri"], "Sustainable Development",
                        "Sustainable Systems", ["Phosphorus"]))
        index = pr.build_index(rows, "cap")
        first = pr.related(index, "wordpress:1:post:100", 6)
        second = pr.related(index, "wordpress:1:post:100", 6)
        self.assertEqual(first, second)
        series = [r["series"] for r in first["results"]]
        self.assertLessEqual(series.count("Chemistry"), pr.MAX_SAME_SERIES)

    def test_contract_declares_no_visitor_data(self):
        result = pr.related(self.index, "wordpress:1:post:1")
        self.assertEqual(result["schema"], pr.CONTRACT)
        self.assertFalse(result["personalized"])
        self.assertFalse(result["visitor_data_used"])
        ready = pr.readiness(self.index)
        self.assertEqual(ready["external_services"], [])
        self.assertFalse(ready["guardrails"]["click_optimized"])

    def test_limit_is_bounded(self):
        self.assertLessEqual(len(pr.related(self.index, "wordpress:1:post:1", 999)["results"]), pr.MAX_LIMIT)

    def test_manifest_is_compact_and_consistent(self):
        manifest = pr.manifest(self.index)
        self.assertEqual(manifest["schema"], pr.MANIFEST_CONTRACT)
        ids = {row[0] for row in manifest["publications"]}
        self.assertEqual(ids, {p.post_id for p in self.index.publications.values()})
        for seed, related in manifest["related"].items():
            self.assertIn(int(seed), ids)
            for post_id, score, codes in related:
                self.assertIn(post_id, ids)
                self.assertTrue(all(0 <= c < len(manifest["reason_codes"]) for c in codes))
        self.assertNotIn("visitor", json.dumps(manifest["publications"]))

    def test_plural_only_terms_are_not_displayed(self):
        a = rec(300, "Energy carriers", "Energy carriers and fuels move electricity.", "Energy", "Tech", ["energy"])
        b = rec(301, "Energy carrier systems", "An energy carrier stores fuel for electricity.", "Energy", "Tech", ["energy"])
        index = pr.build_index([a, b], "plural")
        for item in pr.related(index, a["record_id"])["results"]:
            for reason in item["reasons"]:
                if reason["code"] == "similar_text":
                    for term in reason["terms"]:
                        self.assertIn(term, b["abstract"].casefold() + b["title"].casefold())



class SharedNormalizationContract(unittest.TestCase):
    """WordPress (PHP) and the backend (Python) must normalize tags identically."""

    def test_vectors(self):
        data = json.loads((Path(__file__).parent / "data" / "sc-discovery-tag-normalization.json").read_text())
        for case in data["cases"]:
            self.assertEqual(pr.normalize_tag(case["input"]), case["expected"], case["input"])



class Tokenizer(unittest.TestCase):
    def test_accents_and_apostrophes_never_split_words(self):
        from app.publication_recommendations import tokens
        self.assertEqual(tokens("Schrödinger equation"), ["schrodinger", "equation"])
        self.assertEqual(tokens("Qur\u2019anic and Qur'anic manuscripts"), ["quranic", "quranic", "manuscript"])
        self.assertEqual(tokens("Schrodinger"), tokens("Schrödinger"))
        self.assertEqual(tokens("Schrödinger\u2019s cat and Newton's laws"), ["schrodinger", "cat", "newton", "laws"])
        for term in tokens("Gödel, Erdős, Poincaré, naïve café, Ṭabarī"):
            self.assertTrue(term.isascii() and len(term) > 2, term)


if __name__ == "__main__":
    unittest.main()
