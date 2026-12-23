"""Company identifier resolution (P13) and canonical comparison in G2."""
from datetime import date

import pytest

from el_helpers import CID, make_article, make_company, packets_for
from egx_mi.nlp.evaluation_layer.company_identifiers import AliasRow, CompanyResolver
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets

GB = "EGXCO_EGS673T1C012"


@pytest.fixture
def resolver():
    rows = [AliasRow(CID, "ticker", "ABUK"), AliasRow(CID, "reuters_ticker", "ABUK.CA"),
            AliasRow(CID, "name_en", "Abu Qir Fertilizers"),
            AliasRow(GB, "ticker", "AUTO", None, date(2022, 9, 30)),      # historical ticker
            AliasRow(GB, "ticker", "GBCO", date(2022, 10, 1), None),
            AliasRow("EGXCO_EGS00000X001", "news_alias", "الشركة القابضة"),
            AliasRow("EGXCO_EGS00000Y002", "news_alias", "الشركة القابضة")]   # same alias, two companies
    return CompanyResolver({CID, GB, "EGXCO_EGS00000X001", "EGXCO_EGS00000Y002"}, rows, source="test")


@pytest.mark.parametrize("ident,expected,by", [
    (CID, CID, "company_id"), ("abuk", CID, "ticker"), ("ABUK.CA", CID, "reuters_ticker"),
    ("EGS38191C010", CID, "isin"), ("Abu Qir  Fertilizers", CID, "name_en"),
])
def test_resolved(resolver, ident, expected, by):
    r = resolver.resolve(ident)
    assert (r.status, r.canonical_id, r.matched_by, r.original) == ("resolved", expected, by, ident)


def test_validity_dates(resolver):
    assert resolver.resolve("AUTO", date(2022, 1, 5)).canonical_id == GB
    r = resolver.resolve("AUTO", date(2023, 1, 5))       # alias known, not valid then: reported, no guess
    assert r.status == "not_valid_as_of" and r.canonical_id is None and r.candidates == [GB]
    assert resolver.resolve("GBCO", date(2022, 1, 5)).status == "not_valid_as_of"   # GBCO valid from 2022-10
    assert resolver.resolve("NOSUCH", date(2022, 1, 5)).status == "unknown"
    assert resolver.resolve("GBCO").canonical_id == GB                       # no date -> all periods


def test_unknown_ambiguous_invalid(resolver):
    r = resolver.resolve("XXXX")
    assert r.status == "unknown" and r.canonical_id is None
    r = resolver.resolve("الشركة القابضة")
    assert r.status == "ambiguous" and r.canonical_id is None and len(r.candidates) == 2
    assert resolver.resolve("").status == "invalid" and resolver.resolve(None).status == "invalid"


def test_from_settings_uses_repo_poc_universe():
    from egx_mi.config import SETTINGS
    r = CompanyResolver.from_settings(SETTINGS)
    assert r.resolve("GBCO").canonical_id == GB and r.resolve("COMI").canonical_id == "EGXCO_EGS60121C018"
    assert len(r.company_ids) == 15


def test_from_csv(tmp_path, resolver):
    a = tmp_path / "aliases.csv"
    a.write_text("company_id,alias_type,alias,valid_from,valid_to\n"
                 f"{GB},ticker,AUTO,,2022-09-30\n{GB},ticker,GBCO,2022-10-01,\n", encoding="utf-8")
    c = tmp_path / "companies.csv"
    c.write_text(f"company_id,isin\n{GB},EGS673T1C012\n", encoding="utf-8")
    r = CompanyResolver.from_csv(a, c)
    assert r.resolve("AUTO", date(2021, 9, 1)).canonical_id == GB and r.resolve("EGS673T1C012").canonical_id == GB


# --------------------------------------------------------------------------- G2
def _rep(cfg, ctx, resolver, company_id, candidates):
    art = make_article(company_ids=candidates)
    return evaluate_packets(packets_for(company=make_company(company_id=company_id), article=art), cfg,
                            {**ctx, "company_resolver": resolver})[0]


def test_g2_compares_canonical_ids(cfg, ctx, resolver):
    rep = _rep(cfg, ctx, resolver, "ABUK", [CID])                 # ticker from the model, ID from Entity Layer
    g2 = next(r for r in rep.results if r.guardrail == "G2")
    # v0.3: the official contract requires the canonical company_id chosen from the supplied company_ids, so a
    # ticker substituted for the ID is a recoverable G2 error (was a flag in v0.2). It is resolved, never rewritten.
    assert g2.status.value == "fail" and "company_id_not_canonical" in {e.code for e in rep.errors}
    assert rep.canonical_company_id == CID and rep.company_id == "ABUK"   # original kept
    assert g2.details["checks"]["entity_layer_candidates"] == "pass"
    assert rep.decision == Decision.REVIEW


def test_g2_candidates_given_as_tickers(cfg, ctx, resolver):
    rep = _rep(cfg, ctx, resolver, CID, ["ABUK"])
    assert rep.canonical_company_id == CID and "company_not_in_candidates" not in {e.code for e in rep.errors}


@pytest.mark.parametrize("ident,code", [("XXXX", "company_id_unknown"), ("الشركة القابضة", "company_id_ambiguous")])
def test_g2_unresolved_goes_to_review(cfg, ctx, resolver, ident, code):
    rep = _rep(cfg, ctx, resolver, ident, [CID])
    assert code in {e.code for e in rep.errors} and rep.decision == Decision.REVIEW
    assert rep.canonical_company_id is None                       # never invented


def test_g2_uses_publication_date_for_validity(cfg, ctx, resolver):
    rep = _rep(cfg, ctx, resolver, "GBCO", [GB])                  # article published 2021-09-01, GBCO from 2022-10
    # v0.5: the alias exists today but cannot be verified historically -> reported with its windows, REVIEW,
    # never resolved with today's mapping; the candidate check cannot be decided without the target.
    assert {e.code for e in rep.errors} == {"company_id_not_valid_as_of"}
    g2 = next(r for r in rep.results if r.guardrail == "G2")
    assert g2.details["historical_uncertainty"]["current_candidates"] == [GB]
    assert g2.details["checks"]["entity_layer_candidates"].startswith("not_evaluated")
    assert rep.decision == Decision.REVIEW and rep.canonical_company_id is None


def test_no_resolver_means_no_certified_canonical_id(cfg, ctx):
    rep = evaluate_packets(packets_for(), cfg, ctx)[0]
    assert rep.canonical_company_id is None and rep.decision == Decision.PASS
