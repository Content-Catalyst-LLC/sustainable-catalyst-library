"""SC-DISCOVERY-01 B2: one DOI rule set for the Library (source identity + citation graph).

Edge cases established in the R5 extraction validation (development and held-out samples).
"""
from app.citation_graph import normalize_identifier
from app.source_identity_resolution import dois_in, normalize_doi

SICI = "10.1002/(SICI)1097-0258(19980115)17:1<1::AID-SIM1>3.0.CO;2-X"


def test_doi_forms_agree():
    forms = ["10.1037/0022-3514.92.6.1087", "doi:10.1037/0022-3514.92.6.1087", "DOI: 10.1037/0022-3514.92.6.1087;",
             "https://doi.org/10.1037/0022-3514.92.6.1087", "http://dx.doi.org/10.1037/0022-3514.92.6.1087.",
             "https://doi.org/10.1037%2F0022-3514.92.6.1087", "urn:doi:10.1037/0022-3514.92.6.1087"]
    assert {normalize_doi(f) for f in forms} == {"10.1037/0022-3514.92.6.1087"}
    assert {normalize_identifier("doi", f) for f in forms} == {"10.1037/0022-3514.92.6.1087"}


def test_parentheses_and_sici():
    assert normalize_doi("10.1016/S0140-6736(20)30183-5") == "10.1016/s0140-6736(20)30183-5"  # balanced kept
    assert normalize_doi("(see 10.1000/xyz)") is None and dois_in("(see 10.1000/xyz)") == ["10.1000/xyz"]
    assert normalize_doi(SICI) == SICI.casefold()
    encoded = "https://doi.org/10.1002/(SICI)1099-0984(199603)10:1%3C61::AID-PER246%3E3.0.CO;2-D"
    assert dois_in(encoded) == ["10.1002/(sici)1099-0984(199603)10:1<61::aid-per246>3.0.co;2-d"]


def test_non_dois_unchanged_in_citation_graph():
    assert normalize_doi("not a doi") is None and normalize_doi("10.1/x") is None  # registrant needs >= 4 digits
    assert normalize_identifier("doi", "Not A DOI") == "not a doi"  # declared value kept, as before B2
    assert normalize_identifier("pmid", "PMID: 12345") == "12345"
