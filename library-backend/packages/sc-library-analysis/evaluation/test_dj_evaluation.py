"""Synthetic checks for the D-J evaluation harness (needs networkx from requirements-evaluation.txt)."""
import pytest
from collections import Counter

nx = pytest.importorskip("networkx")
import dj_community_comparison as d  # noqa: E402


def _toy():
    # two dense topic groups joined by one weak tie, plus an untagged publication
    first = {f"p{i}": ["a1", "a2", "a3"] for i in range(5)} | {f"q{i}": ["b1", "b2", "b3"] for i in range(5)}
    first["bridge"] = ["a1", "b1"]; first["none"] = []
    meta = {p: {"field": "A" if p.startswith("p") else "B", "series": p[0], "title": p, "published": None} for p in first}
    d.DATA.update(ids=sorted(first), meta=meta, first14=first, pub_topics=first, topics={}, baseline=[])


def test_methods_find_the_two_groups_and_baseline_merges_them():
    _toy()
    g, counts = d.build_graph(d.DATA["ids"], min_count=1)
    comps = d.detect(g, "components", None, None)
    assert len(set(comps.values())) == 1  # one weak tie merges everything: the giant-component failure mode
    for method in ("louvain", "leiden"):
        part = d.detect(g, method, 1.0, 0)
        assert part["a1"] == part["a2"] == part["a3"] and part["b1"] == part["b2"] == part["b3"] and part["a1"] != part["b1"]
        assert d.detect(g, method, 1.0, 0) == part  # same seed, same partition


def test_threshold_two_removes_the_single_tie_and_weightings_are_defined():
    _toy()
    g2, _ = d.build_graph(d.DATA["ids"], min_count=2)
    assert len(set(d.detect(g2, "components", None, None).values())) == 2
    for w in d.WEIGHTINGS:
        g, _ = d.build_graph(d.DATA["ids"], weighting=w)
        assert all(e["w"] > 0 for _, _, e in g.edges(data=True))


def test_describe_reports_coverage_and_agreement():
    _toy()
    g, counts = d.build_graph(d.DATA["ids"])
    summary, assignment = d.describe(g, counts, d.detect(g, "leiden", 1.0, 0), d.DATA["ids"])
    assert summary["coverage"]["publications_without_topics"] == 1 and "none" not in assignment
    # the bridge publication has one topic in each group: counted as spanning, assigned by the documented tie rule
    assert summary["coverage"]["publications_spanning_several_communities"] == 1
    assert summary["agreement"]["field"]["purity"] == round(10 / 11, 6)
    assert summary["coherence"]["internal_evidence_share"] > 0.9


def _review_graph():
    # two groups of 12 publications, a bridge, and an untagged publication; tags as topics
    pub_topics = {f"a{i:02d}": ["t1", "t2", "t3"] for i in range(12)} | {f"b{i:02d}": ["u1", "u2", "u3"] for i in range(12)}
    pub_topics["bridge"] = ["t1", "u1"]; pub_topics["none"] = []
    pairs = Counter()
    for ts in pub_topics.values():
        for i, x in enumerate(sorted(set(ts))):
            for y in sorted(set(ts))[i + 1:]:
                pairs[(x, y)] += 1
    meta = {p: {"field": "A" if p.startswith("a") else "B", "series": p[0], "title": f"Title {p}"} for p in pub_topics}
    return {"publication_topics": pub_topics, "publication_meta": meta, "topics": {t: t.upper() for t in ["t1", "t2", "t3", "u1", "u2", "u3"]},
            "cooccurrence": [[a, b, n] for (a, b), n in sorted(pairs.items())]}


def _run(g, **kw):
    from sc_library_analysis import topic_communities as tc
    edges = [{"source": a, "target": b, "relationship_basis": "publication-topic-cooccurrence", "evidence_count": n} for a, b, n in g["cooccurrence"]]
    return tc.detect_topic_communities(g["publication_topics"], edges, **kw)


@pytest.mark.parametrize("kw", [{"method": "leiden", "resolution": 1.0}, {"method": "connected-components", "min_cooccurrence": 2}])
def test_review_page_keeps_safeguards_for_both_methods(kw):
    import community_review_maps as crm
    g = _review_graph(); r = _run(g, **kw)
    page = crm.build_page(g, r)
    assert crm.build_page(g, r) == page  # deterministic
    for text in ("Exploratory and descriptive", "not promoted to the knowledge graph", "without topics 1", "Title none",
                 "Expert review sample", "Judgement (coherent / mixed / spurious)", r["input_fingerprint_sha256"]):
        assert text in page, text
    sample = crm.review_sample(crm.community_rows(g, r)[0])
    assert {x["community"] for _, x in sample} == {c["id"] for c in r["communities"] if c["topics"] == 3}
    if kw["method"] == "leiden":
        assert "Topic stability distribution" in page and "least stable" in page
    else:
        assert "Not measured for this method" in page and "no stability stratum" in page


def test_method_comparison_profiles_graphs_and_runtime_styles(tmp_path):
    import community_method_comparison as cmc
    g = _review_graph()
    lei = _run(g, method="leiden", resolution=1.0); base = _run(g, method="connected-components", min_cooccurrence=1)
    result = cmc.build(g, lei, base)
    base_s, lei_s = result["summaries"]
    assert base_s["method"] == "connected-components" and base_s["topic_stability_median"] is None and lei_s["topic_stability_median"] is not None
    assert len(result["profiles"]) == 2 and len(result["graphs"]) == 3
    assert sorted(p["memberships"]["primary"] for p in result["profiles"]) == [12, 13]  # bridge goes to one community (tie rule)
    for p in result["profiles"]:
        assert p["memberships"]["primary"] in (12, 13) and p["representative_publications"] and p["strongest_relationships"]
        assert p["baseline"]["leiden_communities_merged"] == 2  # the bridge publication merges both groups at threshold 1
        assert p["baseline"]["weakest_tie_examples"] == [["T1", "U1"]] or p["baseline"]["weakest_tie_examples"] == [["U1", "T1"]]
        assert not any(k.startswith("_") for k in p)
    for gr in result["graphs"]:
        assert gr["schema"] == "sc-shared-research-graph/1.0" and gr["boundaries"]["promotedToKnowledgeGraph"] is False
        assert {n["kind"] for n in gr["nodes"]} <= {"community", "topic", "publication"}
        assert all(e["explicit"] is False for e in gr["edges"])
        ids = {n["id"] for n in gr["nodes"]}
        assert all(e["source"] in ids and e["target"] in ids for e in gr["edges"])
    html_page = cmc.page(result, "assets/runtime.js", "assets/runtime.css")
    assert "Owner review, local only" in html_page and "SCSharedResearchGraphRuntime" in html_page and "</script><" not in html_page.split('id="graphs">')[1].split("</script>")[0]
    css = cmc.extract_runtime_css(".a{x:1}.sgr-head{y:2}@media(max-width:9px){.b{z:3}.sgr-x{w:4}}.shared-research-graph{v:5}")
    assert css == ".sgr-head{y:2}\n@media(max-width:9px){.sgr-x{w:4}}\n.shared-research-graph{v:5}"


def test_lens_demos_share_one_result_and_keep_safeguards(tmp_path):
    import json
    import community_lens_demos as demos
    import community_review_maps as crm
    g = _review_graph()
    r = _run(g, method="leiden", resolution=1.0)
    old = crm.SAMPLE_MIN_PUBLICATIONS
    crm.SAMPLE_MIN_PUBLICATIONS = 1
    try:
        demo = demos.build(g, r)
    finally:
        crm.SAMPLE_MIN_PUBLICATIONS = old
    graphs = [demo["graphs"]["overview"], demo["graphs"]["workspaceProject"], *demo["graphs"]["communities"].values()]
    assert demo["sample"] and set(demo["graphs"]["communities"]) == {s["community"] for s in demo["sample"]}
    # one analytical result behind every lens
    assert {x["graphFingerprint"] for x in graphs} == {r["input_fingerprint_sha256"]}
    assert all(x["analysis"]["method"] == "leiden" and x["contractRevision"] == "1.1" for x in graphs)
    assert all(e["explicit"] is False for x in graphs for e in x["edges"])
    assert all(x["guardrails"]["promoted_to_knowledge_graph"] is False for x in graphs)
    assert "pending" in demo["reviewStatus"] and "not been completed" in demo["reviewStatus"]
    assert {s["recordId"] for s in demo["project"]["sources"]} <= set(r["publication_memberships"])
    pages = demos.pages()
    assert set(pages) == {"library.html", "research-hub.html", "workspace.html"}
    for html in pages.values():  # every lens loads the one shared runtime and the one data file
        assert "sc-shared-research-graph-runtime-v3840.js" in html and "data/community-graphs.json" in html
        assert "innerHTML" not in html.split("<script>", 1)[1]  # corpus text is set with textContent only
