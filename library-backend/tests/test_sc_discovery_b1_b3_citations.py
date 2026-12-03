"""SC-DISCOVERY-01 B1 (parser producer for library_citations) and B3 (shared-reference measures).

Behaviours pinned during the R5 validation (Library #32, docs/architecture/SC-DISCOVERY-01-R5-CITATIONS.md).
No database: B1 is checked through its dry-run payloads, B3 through the pure measure function.
"""
from app.citation_graph import RELATION_TYPES, CitationCreateRequest, shared_reference_measures
from app.publication_reference_extraction import citation_payloads, extract, ingest_publication_references, not_a_reference

SITE = "https://sustainablecatalyst.com"
HOSTS = {"sustainablecatalyst.com"}
PATHS = {"/one/": "wordpress:1:post:1", "/two/": "wordpress:1:post:2", "/three/": "wordpress:1:post:3"}


def page(body="", refs="", further="", related="", after_refs=""):
    return f'''<html><body><nav><a href="/menu/">Menu</a></nav>
<div class="entry-content wp-block-post-content">{body}
<h2 id="related-reading">Related Reading</h2><ul>{related}</ul>
<p class="cc-back-to-top"><a href="#top">Back to top</a></p>
<h2 id="further-reading">Further Reading</h2><ul>{further}</ul>
<h2 id="references">References</h2><ul>{refs}</ul>{after_refs}
<aside class="sc-related-publications"><a class="sc-related-publications__link" href="/other/">Other</a></aside>
</div><footer><a href="https://example.org/footer">Footer</a></footer></body></html>'''


def payloads(refs="", further="", record="wordpress:1:post:1", url=SITE + "/one/"):
    out, stats = citation_payloads(record, url, extract(page(refs=refs, further=further), url), site_hosts=HOSTS,
                                   publication_paths=PATHS)
    return out, stats


def test_sections_and_page_chrome():
    html = page('<p>See <a href="https://example.org/ctx">context</a> and doi 10.1000/body1.</p>',
                refs="<li>Smith, A. (2020) A Book. London: Press.</li>"
                     '<li>Jones, B. (2019) Paper. <a href="https://doi.org/10.1000/ABC">doi</a></li>',
                further='<li>Agency (n.d.) Guide. <a href="https://agency.gov/guide">link</a></li>',
                related='<li><a href="/chemistry/">Chemistry</a></li>',
                after_refs='<div class="cc-series-strip"><p><a href="/prev/">Previous Article</a></p></div>')
    es = extract(html, SITE + "/page/")
    kinds = {(e.kind, e.section) for e in es}
    assert ("citation", "References") in kinds and ("further_reading", "Further Reading") in kinds
    assert ("navigational", "Related Reading") in kinds
    cites = [e for e in es if e.kind == "citation"]
    assert [e.ordinal for e in cites] == [1, 2] and cites[1].dois == ["10.1000/abc"]
    hrefs = {h for e in es for h in e.hrefs}
    assert not any(x in h for h in hrefs for x in ("menu", "footer", "/other", "/prev"))
    assert not_a_reference("Using the Chemistry article-map sequence:") and not not_a_reference("Hafez. Divan.")


def test_payloads_go_through_the_existing_citation_contract():
    out, _ = payloads(refs="<li>A (2020). doi:10.1000/a</li><li>Smith (2020) Book. London.</li>",
                      further="<li>B (2021). doi:10.1000/b</li>")
    assert {(p["identifier_type"], p["identifier_value"], p["relation_type"]) for p in out} == {
        ("doi", "10.1000/a", "cites"), ("other", "", "cites"), ("doi", "10.1000/b", "recommends")}
    for p in out:
        req = CitationCreateRequest(**p)  # validates against the Library's own model
        assert req.extraction_method == "parser" and req.cited_record_id is None
        assert p["metadata"]["external_work"] is True and p["metadata"]["text_sha256"]
    assert "recommends" in RELATION_TYPES


def test_internal_links_resolve_only_with_bibliographic_form_and_self_citations_drop():
    out, stats = payloads(refs='<li>Sustainable Catalyst (2025) Two. <a href="/two/">link</a></li>'
                               '<li>One (2024). <a href="/one">self</a></li>'
                               '<li>Series position: this article follows <a href="/two/">Two</a>.</li>')
    assert [(p["cited_record_id"], p["metadata"]["resolved_by"]) for p in out] == [("wordpress:1:post:2", "internal-link")]
    assert stats["internal_links_without_bibliographic_form"] == 1 and stats["self_citations_dropped"] == 1


def test_generic_or_shared_links_are_evidence_not_identity():
    out, stats = payloads(refs='<li>Knox (2003) Archetype. <a href="https://routledge.com/">Routledge</a></li>'
                               '<li>ILO (1948) C87. <a href="https://normlex.ilo.org/db">db</a></li>'
                               '<li>ILO (1949) C98. <a href="https://normlex.ilo.org/db">db</a></li>'
                               '<li>Rawls (1971) Theory. <a href="https://hup.harvard.edu/books/9780674000780">HUP</a></li>')
    by_type = sorted((p["identifier_type"], p["identifier_value"]) for p in out)
    assert by_type == [("other", ""), ("other", ""), ("other", ""), ("url", "https://hup.harvard.edu/books/9780674000780")]
    assert stats["urls_not_used_as_identity"] == 3


def test_dry_run_is_the_default_and_touches_no_database():
    html = page(refs="<li>A (2020). doi:10.1000/a</li>")
    r = ingest_publication_references("wordpress:1:post:1", SITE + "/one/", html, site_hosts=HOSTS, publication_paths=PATHS)
    assert r["dry_run"] is True and r["payloads"] == 1 and r["items"][0]["identifier_value"] == "10.1000/a"


def rows(spec):
    return [{"citing_record_id": c, "cited_record_id": None, "identifier_type": "doi", "identifier_value": d,
             "relation_type": "cites"} for c, ds in spec.items() for d in ds]


def test_coupling_cocitation_thresholds_and_groups():
    data = rows({"p1": ["10.1/a", "10.1/b", "10.1/c"], "p2": ["10.1/a", "10.1/b"], "p3": ["10.1/a", "10.1/z"]})
    groups = {"p1": {"field": "Natural Science", "series": "S1"}, "p2": {"field": "Psychology", "series": "S9"},
              "p3": {"field": "Natural Science", "series": "S1"}}
    r = shared_reference_measures(data, min_shared=2, groups=groups)
    (pair,) = r["coupling"]["items"]  # p1~p3 share one reference: below the threshold
    assert (pair["a"], pair["b"], pair["shared"], pair["relation"]) == ("p1", "p2", 2, "cross-field")
    assert pair["salton"] == round(2 / (3 * 2) ** 0.5, 4) and pair["evidence"] == ["doi:10.1/a", "doi:10.1/b"]
    assert [(p["a"], p["b"], p["count"]) for p in r["cocitation"]["items"]] == [("doi:10.1/a", "doi:10.1/b", 2)]
    assert r["guardrails"]["agreement_inferred"] is False
    r1 = shared_reference_measures(data, min_shared=1, groups=groups)
    assert r1["coupling"]["by_relation"] == {"cross-field": 2, "same-series": 1}  # p1~p2, p2~p3; p1~p3


def test_hubs_text_only_and_recommendations_are_excluded():
    data = rows({"p1": ["10.1/h"], "p2": ["10.1/h"], "p3": ["10.1/h"]})
    data.append({"citing_record_id": "p1", "cited_record_id": None, "identifier_type": "other", "identifier_value": "",
                 "relation_type": "cites"})
    data.append({"citing_record_id": "p2", "cited_record_id": None, "identifier_type": "doi", "identifier_value": "10.1/r",
                 "relation_type": "recommends"})
    r = shared_reference_measures(data, min_shared=1, max_citers=2)
    assert r["hubs"] == ["doi:10.1/h"] and r["coupling"]["pairs"] == 0
    assert r["foundational_works"][0] == {"work": "doi:10.1/h", "citing_publications": 3}
    assert shared_reference_measures(data, min_shared=1) == shared_reference_measures(data, min_shared=1)


def test_url_identity_folds_scheme_and_www_but_keeps_path_case():
    from app.citation_graph import reference_identity
    ident = lambda v: reference_identity({"identifier_type": "url", "identifier_value": v})
    assert ident("http://www.IMF.org/en/Publications/GFSR") == ident("https://imf.org/en/Publications/GFSR")
    assert ident("https://imf.org/en/Publications/GFSR") != ident("https://imf.org/en/publications/gfsr")
    assert reference_identity({"identifier_type": "doi", "identifier_value": "10.1000/ABC"}) == "doi:10.1000/abc"
