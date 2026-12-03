"""Synthetic checks for the D-J evaluation harness (needs networkx from requirements-evaluation.txt)."""
import pytest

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
