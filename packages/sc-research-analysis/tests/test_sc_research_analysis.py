"""sc-research-analysis: identifiers, reference extraction, citation graph, shared-reference analysis.

Each test pins a behaviour established during the R5 validation (docs/architecture/SC-DISCOVERY-01-R5-CITATIONS.md).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sc_research_analysis.analysis import bibliographic_coupling, co_citation, interdisciplinary  # noqa: E402
from sc_research_analysis.graph import GraphBuilder  # noqa: E402
from sc_research_analysis.identifiers import dois_in, normalize_doi, normalize_url  # noqa: E402
from sc_research_analysis.references import extract, not_a_reference  # noqa: E402

SITE = 'https://sustainablecatalyst.com'


def page(body: str, refs: str = '', further: str = '', related: str = '', after_refs: str = '') -> str:
    return f'''<html><body><nav><a href="/menu/">Menu</a></nav>
<div class="entry-content wp-block-post-content">{body}
<h2 id="related-reading">Related Reading</h2><ul>{related}</ul>
<p class="cc-back-to-top"><a href="#top">Back to top ↑</a></p>
<h2 id="further-reading">Further Reading</h2><ul>{further}</ul>
<h2 id="references">References</h2><ul>{refs}</ul>{after_refs}
<aside class="sc-related-publications"><a class="sc-related-publications__link" href="/other/">Other</a></aside>
</div><footer><a href="https://example.org/footer">Footer</a></footer></body></html>'''


# --- identifiers -------------------------------------------------------------------------------------------------

def test_doi_normalisation_variants_agree():
    forms = ['10.1037/0022-3514.92.6.1087', 'doi:10.1037/0022-3514.92.6.1087', 'https://doi.org/10.1037/0022-3514.92.6.1087',
             'http://dx.doi.org/10.1037/0022-3514.92.6.1087.', 'https://doi.org/10.1037%2F0022-3514.92.6.1087',
             'DOI: 10.1037/0022-3514.92.6.1087;']
    assert {normalize_doi(f) for f in forms} == {'10.1037/0022-3514.92.6.1087'}
    sici = '10.1002/(SICI)1097-0258(19980115)17:1<1::AID-SIM1>3.0.CO;2-X'  # SICI DOIs legitimately contain < >
    assert normalize_doi(sici) == sici.lower()
    encoded = 'https://doi.org/10.1002/(SICI)1099-0984(199603)10:1%3C61::AID-PER246%3E3.0.CO;2-D'  # held-out page 6735
    assert dois_in(encoded) == ['10.1002/(sici)1099-0984(199603)10:1<61::aid-per246>3.0.co;2-d']
    assert normalize_doi('(see 10.1000/xyz)') is None and dois_in('(see 10.1000/xyz)') == ['10.1000/xyz']
    assert normalize_doi('10.1016/S0140-6736(20)30183-5') == '10.1016/s0140-6736(20)30183-5'  # balanced parentheses kept
    assert normalize_doi('not a doi') is None


def test_url_normalisation():
    assert normalize_url('/a/b/', SITE + '/x/') == 'https://sustainablecatalyst.com/a/b'
    assert normalize_url('http://www.Example.org/p/?utm_source=x&id=3#frag') == 'https://example.org/p?id=3'
    assert normalize_url('#top') is None and normalize_url('mailto:a@b.c') is None


# --- extraction --------------------------------------------------------------------------------------------------

def test_sections_classify_entries_and_page_chrome_is_ignored():
    html = page('<p>See <a href="https://example.org/ctx">context</a> and doi 10.1000/body1.</p>',
                refs='<li>Smith, A. (2020) A Book. London: Press.</li>'
                     '<li>Jones, B. (2019) ‘Paper’, J, 1, pp. 1–2. <a href="https://doi.org/10.1000/ABC">doi</a></li>',
                further='<li>Agency (n.d.) Guide. <a href="https://agency.gov/guide">link</a></li>',
                related='<li><a href="/chemistry/">Chemistry</a></li>',
                after_refs='<div class="cc-series-strip"><p><a href="/prev/">← Previous Article</a></p></div>')
    es = extract(html, SITE + '/page/')
    kinds = [(e.kind, e.section) for e in es]
    assert ('citation', 'References') in kinds and ('further_reading', 'Further Reading') in kinds
    assert ('navigational', 'Related Reading') in kinds
    cites = [e for e in es if e.kind == 'citation']
    assert [e.ordinal for e in cites] == [1, 2] and cites[1].dois == ['10.1000/abc']
    assert all(e.text_sha256 and e.line for e in cites)
    hrefs = {h for e in es for h in e.hrefs}
    assert not any('menu' in h or 'footer' in h or '/other' in h or '/prev' in h for h in hrefs)  # nav, footer, R1 block, strip
    assert {d for e in es if e.kind == 'contextual' for d in e.dois} == {'10.1000/body1'}


def test_non_references_in_a_bibliography_are_set_aside():
    assert not_a_reference('Using the Chemistry article-map sequence:') and not_a_reference('Back to top')
    assert not_a_reference('“`html') and not not_a_reference('Hafez. Divan.') and not not_a_reference('A. doi:10.1000/x')
    es = extract(page('', refs='<li>Back to top</li><li>Hafez. Divan.</li>'), SITE + '/p/')
    assert [(e.kind, e.text) for e in es if e.section == 'References'] == [('non_reference', 'Back to top'), ('citation', 'Hafez. Divan.')]


# --- graph -------------------------------------------------------------------------------------------------------

PUBS = {1: {'url': SITE + '/one/', 'title': 'One', 'field': 'Natural Science'},
        2: {'url': SITE + '/two/', 'title': 'Two', 'field': 'Psychology'},
        3: {'url': SITE + '/three/', 'title': 'Three', 'field': 'Natural Science', 'doi': '10.9999/sc.3'}}


def build(pages):
    b = GraphBuilder(PUBS, {'sustainablecatalyst.com'})
    for pid, refs in pages.items():
        b.add_page(pid, PUBS[pid]['url'], extract(page('', refs=refs), PUBS[pid]['url']))
    return b.graph()


def test_external_dois_dedupe_across_pages_and_stay_external():
    g = build({1: '<li>Paper. https://doi.org/10.1000/X</li>', 2: '<li>Paper (again). doi:10.1000/x.</li>'})
    node = g.nodes['doi:10.1000/x']
    assert node.external and node.type == 'doi'
    assert {(e.source, e.target) for e in g.edges.values()} == {('sc:1', 'doi:10.1000/x'), ('sc:2', 'doi:10.1000/x')}
    assert all(e.relation == 'cites' for e in g.edges.values())


def test_internal_links_and_internal_dois_resolve_to_publications_and_self_citations_drop():
    g = build({1: '<li>Sustainable Catalyst (2025) Two. <a href="/two/">link</a></li><li>Three. doi 10.9999/SC.3</li>'
                  '<li>One (2024). <a href="/one">self</a></li>'
                  '<li>Series position: this article follows <a href="/two/">Two</a>.</li>'})
    assert {e.target for e in g.edges.values()} == {'sc:2', 'sc:3'}
    assert g.stats['internal_links_without_bibliographic_form'] == 1  # a series note is not a citation
    assert g.stats['self_citations_dropped'] == 1 and not g.nodes['sc:2'].external


def test_generic_or_shared_links_are_evidence_not_identity():
    refs = ('<li>Knox (2003) Archetype. <a href="https://routledge.com/">Routledge</a></li>'
            '<li>Samuels (1985) Post-Jungians. <a href="https://routledge.com/">Routledge</a></li>'
            '<li>ILO (1948) C87. <a href="https://normlex.ilo.org/db">db</a></li>'
            '<li>ILO (1949) C98. <a href="https://normlex.ilo.org/db">db</a></li>'
            '<li>Rawls (1971) Theory. <a href="https://hup.harvard.edu/books/9780674000780">HUP</a></li>')
    g = build({1: refs})
    targets = {e.target for e in g.edges.values()}
    assert len(targets) == 5 and 'url:https://hup.harvard.edu/books/9780674000780' in targets
    assert not any(t in ('url:https://routledge.com/', 'url:https://normlex.ilo.org/db') for t in targets)
    ev = next(e for e in g.edges.values() if 'Knox' in e.evidence[0]['text']).evidence[0]
    assert ev['hrefs'] == ['https://routledge.com/'] and ev['resolved_by'] == 'text'


def test_further_reading_is_a_separate_relation_and_navigation_never_becomes_an_edge():
    b = GraphBuilder(PUBS, {'sustainablecatalyst.com'})
    html = page('<p><a href="/two/">Two</a></p>', refs='<li>A. doi:10.1000/a</li>',
                further='<li>B. doi:10.1000/b</li>', related='<li><a href="/three/">Three</a></li>')
    b.add_page(1, PUBS[1]['url'], extract(html, PUBS[1]['url']))
    rel = {(e.target, e.relation) for e in b.graph().edges.values()}
    assert rel == {('doi:10.1000/a', 'cites'), ('doi:10.1000/b', 'recommends')}


def test_duplicate_entries_merge_into_one_edge_with_all_evidence():
    g = build({1: '<li>A. doi:10.1000/a</li><li>A again. https://doi.org/10.1000/A</li>'})
    (edge,) = g.edges.values()
    assert [ev['ordinal'] for ev in edge.evidence] == [1, 2] and g.stats['duplicate_entries_merged'] == 1


# --- analysis ----------------------------------------------------------------------------------------------------

def test_bibliographic_coupling_and_co_citation_with_evidence():
    g = build({1: '<li>A. doi:10.1000/a</li><li>B. doi:10.1000/b</li><li>C. doi:10.1000/c</li>',
               2: '<li>A. doi:10.1000/a</li><li>B. doi:10.1000/b</li>',
               3: '<li>A. doi:10.1000/a</li><li>Z. doi:10.1000/z</li>'})
    bc = bibliographic_coupling(g)
    top = bc['pairs'][0]
    assert (top['a'], top['b'], top['shared']) == ('sc:1', 'sc:2', 2)
    assert top['evidence'] == ['doi:10.1000/a', 'doi:10.1000/b'] and top['salton'] == round(2 / (3 * 2) ** 0.5, 4)
    assert top['cross_field'] is True  # Natural Science x Psychology
    cc = co_citation(g, min_count=2)
    assert [(p['a'], p['b'], p['count'], p['evidence']) for p in cc['pairs']] == [
        ('doi:10.1000/a', 'doi:10.1000/b', 2, ['sc:1', 'sc:2'])]
    inter = interdisciplinary(bc, g)
    assert inter['cross_field_pairs'] >= 1 and 'Natural Science | Psychology' in inter['field_pairs']


def test_hub_references_are_skipped_and_reported():
    g = build({1: '<li>A. doi:10.1000/a</li>', 2: '<li>A. doi:10.1000/a</li>', 3: '<li>A. doi:10.1000/a</li>'})
    bc = bibliographic_coupling(g, max_citers=2)
    assert bc['pairs'] == [] and bc['hubs_skipped'] == ['doi:10.1000/a']


def test_deterministic_output():
    pages = {1: '<li>A. doi:10.1000/a</li><li>B. doi:10.1000/b</li>', 2: '<li>A. doi:10.1000/a</li>'}
    assert build(pages).to_dict() == build(pages).to_dict()
