"""SC-DISCOVERY-01 R3: resource types (foundation documents, Research Hub articles) in the one scoring core.

Pure tests: synthetic fixtures, no database, no network.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library-backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import publication_recommendations as pr  # noqa: E402
from app import research_hub_source as hub  # noqa: E402
from test_sc_discovery_recommendations import BODY, corpus  # noqa: E402

FIXTURE = json.loads((Path(__file__).resolve().parent / "data" / "sc-discovery-research-hub-fixture.json").read_text())

REPRO = ("Reproducibility requires versioned notebooks, recorded instruments, archived datasets and rerunnable "
         "computational experiments, with soil chemistry and nitrogen cycling studies documented step by step.")
CHARTER = "The institutional charter sets out governance, stewardship, trustees and the public mission of the organisation."


def foundation(doc_id, title, body, **meta):
    metadata = {"wordpress_post_type": "sc_foundation_doc", "wordpress_noindex": False, "wordpress_password_protected": False}
    metadata.update(meta)
    return {
        "record_id": f"wordpress:1:sc_foundation_doc:{doc_id}",
        "object_type": "sc_foundation_doc",
        "title": title,
        "canonical_url": f"https://sustainablecatalyst.com/foundation-documents/{doc_id}/",
        "abstract": body,
        "body_text": body * 3,
        "visibility": "public",
        "publication_status": "published",
        "published_at": "2025-01-01T00:00:00Z",
        "source_updated_at": "2026-11-01T00:00:00Z",
        "topics": [],
        "tags": [],
        "metadata": metadata,
    }


def hub_records():
    records, excluded = hub.build_records(FIXTURE["list"], FIXTURE["details"], FIXTURE["hub_page"])
    return records, excluded


def full_rows():
    rows = corpus()
    rows.append(foundation(901, "Scientific Research and Reproducibility Standard", BODY["soil"] + " " + REPRO))
    rows.append(foundation(902, "Institutional Charter", CHARTER))  # important, but unrelated to every publication
    rows.append(foundation(903, "Noindex Foundation", BODY["soil"], wordpress_noindex=True))
    rows.extend(hub_records()[0])
    return rows


def kinds_of(result):
    return [r.get("resource_type", "publication") for r in result["results"]]


class ResourceTypeRegistry(unittest.TestCase):
    def test_default_is_publications_only_and_unknown_kinds_are_ignored(self):
        self.assertEqual(pr.enabled_kinds(""), ("publication",))
        self.assertEqual(pr.enabled_kinds("foundation, nonsense"), ("publication", "foundation"))
        # Knowledge-base kinds are defined but unavailable until the owner's decision is final.
        self.assertEqual(pr.enabled_kinds("method,guidance"), ("publication",))

    def test_labels_distinguish_every_type(self):
        labels = {k: t.label for k, t in pr.RESOURCE_TYPES.items()}
        self.assertEqual(len(set(labels.values())), len(labels))
        self.assertEqual(labels["foundation"], "Foundation document")
        self.assertEqual(labels["research_article"], "Research Hub article")


class DefaultIsR1(unittest.TestCase):
    def test_other_types_are_ignored_by_default_and_publication_lists_unchanged(self):
        plain = pr.build_index(corpus(), "a")
        mixed = pr.build_index(full_rows(), "b")
        self.assertEqual(set(plain.publications), set(mixed.publications))
        self.assertEqual(mixed.excluded["type_not_enabled"], 3 + 3)  # 3 foundation rows + 3 eligible Hub rows
        for rid in plain.publications:
            self.assertEqual(pr.related(plain, rid)["results"], pr.related(mixed, rid)["results"])

    def test_enabling_types_never_reorders_or_displaces_publications(self):
        plain = pr.build_index(corpus(), "a")
        typed = pr.build_index(full_rows(), "b", pr.enabled_kinds("foundation,research_article"))
        for rid in plain.publications:
            pubs = [r["record_id"] for r in pr.related(typed, rid)["results"] if "resource_type" not in r]
            self.assertEqual(pubs, [r["record_id"] for r in pr.related(plain, rid)["results"]], rid)


class FoundationDocuments(unittest.TestCase):
    def setUp(self):
        self.index = pr.build_index(full_rows(), "t", pr.enabled_kinds("foundation"))

    def test_eligibility_follows_wordpress_state(self):
        self.assertIn("wordpress:1:sc_foundation_doc:901", self.index.publications)
        self.assertNotIn("wordpress:1:sc_foundation_doc:903", self.index.publications)
        plain = pr.build_index(corpus(), "a")
        self.assertEqual(self.index.excluded["noindex"] - plain.excluded["noindex"], 1)  # the noindex foundation document

    def test_appears_only_on_contextual_evidence_and_after_publications(self):
        res = pr.related(self.index, "wordpress:1:post:1")
        kinds = kinds_of(res)
        self.assertIn("foundation", kinds)
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k != "publication"))  # publications first
        item = next(r for r in res["results"] if r.get("resource_type") == "foundation")
        self.assertEqual(item["resource_label"], "Foundation document")
        self.assertEqual(item["wordpress_post_id"], 901)
        self.assertTrue(item["reasons"])
        self.assertTrue(all(r["code"] in ("shared_tags", "similar_text") for r in item["reasons"]))  # never series/field

    def test_institutional_importance_alone_never_qualifies(self):
        for rid in [r for r, p in self.index.publications.items() if p.kind == "publication"]:
            titles = [r["title"] for r in pr.related(self.index, rid)["results"]]
            self.assertNotIn("Institutional Charter", titles, rid)

    def test_foundations_do_not_seed_lists_and_are_capped(self):
        self.assertEqual(pr.related(self.index, "wordpress:1:sc_foundation_doc:901")["state"], "not_a_seed_type")
        for rid in [r for r, p in self.index.publications.items() if p.kind == "publication"]:
            self.assertLessEqual(kinds_of(pr.related(self.index, rid)).count("foundation"), 1)

    def test_r2_manifest_stays_publications_only(self):
        m = pr.manifest(self.index)
        self.assertTrue(all(isinstance(row[0], int) for row in m["publications"]))
        self.assertEqual(len(m["publications"]), sum(1 for p in self.index.publications.values() if p.kind == "publication"))
        self.assertNotIn(901, [row[0] for row in m["publications"]])


class ResearchHubAdapter(unittest.TestCase):
    def test_only_listed_released_public_articles_become_records(self):
        records, excluded = hub_records()
        self.assertEqual(sorted(r["record_id"] for r in records), [
            "research-hub:article:synthetic-dragon-boat-ritual-survey",
            "research-hub:article:synthetic-river-phosphorus-monitoring",
            "research-hub:article:synthetic-soil-nitrogen-field-trial",
        ])
        self.assertEqual(dict(excluded), {
            "not_listed": 1, "not_released": 1, "withdrawn_or_missing": 1,
            "bad_identifier": 1, "not_public_approved": 1, "malformed": 1,
        })

    def test_record_contract(self):
        rec = next(r for r in hub_records()[0] if r["identifiers"]["research_slug"] == "synthetic-soil-nitrogen-field-trial")
        self.assertEqual(rec["object_type"], "research_article")
        self.assertEqual(rec["source_key"], "research-hub")
        self.assertEqual(rec["canonical_url"], "https://example.test/research-hub/?article=synthetic-soil-nitrogen-field-trial")
        self.assertEqual(rec["metadata"]["research_listed"], True)
        self.assertEqual(rec["topics"], ["Synthetic Soil Systems"])
        self.assertIn("nitrogen cycling", rec["body_text"])
        from app.models import RecordPacket  # the existing ingest contract accepts it unchanged
        RecordPacket.model_validate(rec)

    def test_identifiers_and_urls_are_strict(self):
        self.assertEqual(hub.record_id_for("a-b"), "research-hub:article:a-b")
        self.assertIsNone(pr.research_slug("research-hub:article:Bad_Slug"))
        self.assertEqual(pr.research_slug("research-hub:article:a-b"), "a-b")
        with self.assertRaises(ValueError):
            hub.record_id_for("../etc")
        for bad in ("http://example.test/research-hub/", "https://example.test/research-hub", "https://example.test/x?y=1/"):
            with self.assertRaises(ValueError):
                hub.check_hub_page(bad)

    def test_empty_hub_produces_nothing_and_removes_stale_records(self):
        records, excluded = hub.build_records({"items": []}, {}, FIXTURE["hub_page"])
        self.assertEqual(records, [])
        actions = hub.plan(["research-hub:article:old-one", "wordpress:1:post:1"], records)
        self.assertEqual(actions, {"upsert": [], "delete": ["research-hub:article:old-one"]})

    def test_unreadable_hub_changes_nothing(self):
        def down(url):
            return 503, None
        with self.assertRaises(hub.SourceUnavailable):
            hub.sync("https://research.example.test/public", FIXTURE["hub_page"], fetch=down, existing_ids=["research-hub:article:x"])

        def flaky(url):
            if url.endswith("/articles"):
                return 200, FIXTURE["list"]
            return 500, None
        with self.assertRaises(hub.SourceUnavailable):
            hub.sync("https://research.example.test/public", FIXTURE["hub_page"], fetch=flaky, existing_ids=[])

    def test_sync_dry_run_reads_public_routes_only(self):
        seen = []

        def fake(url):
            seen.append(url)
            if url.endswith("/articles"):
                return 200, FIXTURE["list"]
            slug = url.rsplit("/", 1)[1]
            detail = FIXTURE["details"].get(slug)
            return (410, {"code": "withdrawn"}) if detail is None else (200, detail)
        report = hub.sync("https://research.example.test/public/", FIXTURE["hub_page"], fetch=fake,
                          existing_ids=["research-hub:article:synthetic-withdrawn-article"])
        self.assertFalse(report["applied"])
        self.assertEqual(report["listed_articles"], 3)
        self.assertEqual(report["plan"]["delete"], ["research-hub:article:synthetic-withdrawn-article"])
        self.assertTrue(all(u.startswith("https://research.example.test/public/articles") for u in seen))
        self.assertNotIn("Synthetic_Bad_Slug", " ".join(seen))  # invalid slugs are never requested


class ResearchHubInScoring(unittest.TestCase):
    def setUp(self):
        self.index = pr.build_index(full_rows(), "t", pr.enabled_kinds("research_article"))

    def test_core_revalidates_hub_records(self):
        rows = full_rows()
        bad = dict(next(r for r in rows if r.get("object_type") == "research_article"))
        bad["metadata"] = dict(bad["metadata"], research_listed=False)
        bad["record_id"] = "research-hub:article:unlisted-copy"
        bad["canonical_url"] = "https://example.test/research-hub/?article=unlisted-copy"
        idx = pr.build_index(rows + [bad], "t", pr.enabled_kinds("research_article"))
        self.assertNotIn("research-hub:article:unlisted-copy", idx.publications)
        self.assertEqual(idx.excluded["research_not_listed"], 1)

    def test_publication_seed_gets_relevant_hub_articles_with_type_and_slug(self):
        res = pr.related(self.index, "wordpress:1:post:1")
        hub_items = [r for r in res["results"] if r.get("resource_type") == "research_article"]
        self.assertTrue(hub_items)
        self.assertLessEqual(len(hub_items), 2)
        self.assertTrue(all(r["wordpress_post_id"] is None and r["research_slug"] for r in hub_items))
        self.assertNotIn("synthetic-dragon-boat-ritual-survey", [r["research_slug"] for r in hub_items])

    def test_hub_article_can_seed_related_publications(self):
        res = pr.related(self.index, "research-hub:article:synthetic-soil-nitrogen-field-trial")
        self.assertEqual(res["state"], "ok")
        titles = [r["title"] for r in res["results"]]
        self.assertIn("Soil Chemistry, Nutrient Cycles, and Land Systems", titles)
        for r in res["results"]:
            if "resource_type" not in r:
                self.assertFalse(any(x["code"] in ("same_series", "same_field") for x in r["reasons"]))

    def test_readiness_reports_types(self):
        ready = pr.readiness(self.index)
        self.assertEqual(ready["resource_types"]["research_article"]["eligible"], 3)
        self.assertEqual(ready["eligible_publications"], sum(1 for p in self.index.publications.values() if p.kind == "publication"))


if __name__ == "__main__":
    unittest.main()
