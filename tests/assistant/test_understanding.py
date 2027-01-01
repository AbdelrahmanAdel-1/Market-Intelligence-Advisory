"""Phase 1: the closed intent list, strict validation, company/model/date resolution and clarification."""
import datetime as dt
import json

import pytest

from egx_mi.assistant.plan import Clarify, PageContext, Query, plan
from egx_mi.assistant.provider import FakeProvider, build_payload
from egx_mi.assistant.schema import (
    INTENTS,
    InvalidUnderstanding,
    Understood,
    json_schema,
    parse_understood,
)


def raw(**kw) -> str:
    base = {"intent": "ranking", "language": "en", "companies": [], "model": "none", "date": "", "date_from": "",
            "date_keyword": "none", "top_n": 0, "term": "none", "period": "none", "unsupported_part": "none"}
    base.update(kw)
    return json.dumps(base)


def test_sixteen_intents_and_schema_enums():
    assert len(INTENTS) == 16
    s = json_schema()
    assert s["properties"]["intent"]["enum"] == list(INTENTS)
    assert set(s["required"]) == set(s["properties"])


@pytest.mark.parametrize("bad", [
    "not json", "[]", '{"intent": "ranking"} trailing', raw(intent="give_advice"), raw(model="E"),
    raw(date="31/07/2022"), raw(date="2022-02-30"), raw(term="made_up_term"), raw(top_n=99), raw(top_n="3"),
    raw(companies="COMI"), json.dumps({**json.loads(raw()), "answer": "COMI is rank 1"}),
    raw(companies=["x" * 80]), raw(unsupported_part="yes please"), raw(period="later"),
])
def test_invalid_model_output_is_rejected(bad):
    with pytest.raises(InvalidUnderstanding):
        parse_understood(bad, "question")


def test_language_is_decided_by_our_code_not_the_model():
    assert parse_understood(raw(language="en"), "ترتيب الشركات").language == "ar"
    assert parse_understood(raw(language="ar"), "show the ranking").language == "en"


def test_sentinels_become_none():
    u = parse_understood(raw(model="B", date="2022-05-26", top_n=5), "q")
    assert (u.model, u.date, u.top_n, u.term, u.unsupported_part) == ("B", dt.date(2022, 5, 26), 5, None, None)


@pytest.mark.parametrize("mention,ticker", [
    ("COMI", "COMI"), ("comi", "COMI"), ("CIB", "COMI"), ("Commercial International Bank", "COMI"),
    ("البنك التجاري الدولي", "COMI"), ("التجارى الدولى", "COMI"), ("Abu Qir", "ABUK"), ("أبو قير", "ABUK"),
    ("ابوقير", "ABUK"), ("EFG Hermes", "HRHO"), ("هيرميس", "HRHO"), ("Palm Hills", "PHDC"), ("بالم هيلز", "PHDC"),
    ("السويدي", "SWDY"), ("Elsewedy", "SWDY"), ("سيدي كرير", "SKPC"), ("Delta Sugar", "SUGR"), ("ايبيكو", "PHAR"),
    ("المصرية للاتصالات", "ETEL"), ("Telecom Egypt", "ETEL"), ("ابن سينا", "ISPH"), ("مدينة مصر", "MASR"),
])
def test_companies_resolve_in_both_languages(companies, mention, ticker):
    m = companies.match(mention)
    assert m.company is not None and m.company.ticker == ticker


def test_unknown_company_is_not_guessed(companies):
    m = companies.match("Apple")
    assert m.company is None and m.candidates == ()


def test_close_spelling_asks_instead_of_guessing(companies):
    m = companies.match("Palm Hils")
    assert m.company is None and [c.ticker for c in m.candidates] == ["PHDC"]


def test_scan_finds_names_in_order(companies):
    found = companies.scan("compare Palm Hills with CIB and السويدي")
    assert [c.ticker for c in found] == ["PHDC", "COMI", "SWDY"]


def u(**kw) -> Understood:
    return Understood(**{"intent": "ranking", "language": "en", **kw})


def test_model_and_date_from_page_context_are_marked(calendar, companies):
    q = plan(u(), PageContext(model="analysis", date=dt.date(2022, 5, 26)), calendar, companies, "top 3")
    assert isinstance(q, Query) and q.model == "analysis" and q.date == dt.date(2022, 5, 26)
    assert q.from_context == {"model", "date"}


def test_page_default_date_is_the_models_latest_day(calendar, companies):
    q = plan(u(), PageContext(model="sentiment", date_is_default=True), calendar, companies, "ranking")
    assert q.date == calendar.dates["sentiment"][-1]


def test_no_model_and_no_context_asks_with_four_buttons(calendar, companies):
    c = plan(u(), PageContext(), calendar, companies, "ranking")
    assert isinstance(c, Clarify) and c.reason == "model"
    assert [o.action["model"] for o in c.options] == ["A", "B", "C", "D"]


def test_no_date_and_no_context_asks(calendar, companies):
    c = plan(u(model="A"), PageContext(), calendar, companies, "ranking")
    assert isinstance(c, Clarify) and c.reason == "date"


@pytest.mark.parametrize("letter", ["B", "C", "D"])
def test_unavailable_date_offers_nearest_days_never_switches(calendar, companies, letter):
    c = plan(u(model=letter, date=dt.date(2022, 7, 31)), PageContext(), calendar, companies, "ranking")
    assert isinstance(c, Clarify) and c.reason == "date_unavailable"
    assert [o.action["date"] for o in c.options] == ["2022-06-22"]


def test_date_in_gap_offers_both_sides(calendar, companies):
    c = plan(u(model="A", date=dt.date(2022, 4, 1)), PageContext(), calendar, companies, "ranking")
    assert [o.action["date"] for o in c.options] == ["2022-03-16", "2022-04-17"]


def test_one_company_intent_without_company_asks_with_all_fifteen(calendar, companies):
    c = plan(u(intent="why_rank", model="A", date=dt.date(2022, 5, 26)), PageContext(), calendar, companies, "why?")
    assert c.reason == "company" and len(c.options) == 15


def test_company_from_page_context(calendar, companies):
    q = plan(u(intent="why_rank"), PageContext(model="price", date=dt.date(2022, 5, 26), company="ABUK"),
             calendar, companies, "why is it ranked here?")
    assert q.companies[0].ticker == "ABUK" and "company" in q.from_context


def test_compare_needs_two(calendar, companies):
    c = plan(u(intent="compare_companies", companies=("COMI",), model="A", date=dt.date(2022, 5, 26)),
             PageContext(), calendar, companies, "compare COMI")
    assert c.reason == "companies_count" and len(c.options) == 14


def test_rank_change_defaults_to_five_prediction_days_earlier(calendar, companies):
    q = plan(u(intent="rank_change", companies=("ABUK",), model="A", date=dt.date(2022, 5, 26)),
             PageContext(), calendar, companies, "why did ABUK change")
    valid = calendar.dates["price"]
    assert q.date_from == valid[valid.index(dt.date(2022, 5, 26)) - 5]


def test_rank_change_on_first_day_says_no_earlier(calendar, companies):
    c = plan(u(intent="rank_change", companies=("ABUK",), model="B", date=dt.date(2021, 10, 27)),
             PageContext(), calendar, companies, "change")
    assert c.reason == "no_earlier"


def test_refusals_need_no_resolution(calendar, companies):
    for intent in ("buy_sell_or_price_prediction", "not_supported"):
        assert plan(u(intent=intent), PageContext(), calendar, companies, "x").intent == intent


def test_payload_carries_no_user_details():
    p = build_payload("q", companies=[("COMI", "CIB", None)], first="2021-10-27", last="2022-07-31",
                      context={"model": "price", "user": "someone@example.com", "page": "/"}, previous=None)
    assert "someone@example.com" not in json.dumps(p) and set(p["page_context"]) == {"page", "model", "date", "company"}


def test_fake_provider_scripted_and_rules():
    f = FakeProvider(scripted=["garbage"])
    assert f.understand({"question": "x", "companies": []}) == "garbage"
    out = json.loads(f.understand({"question": "should I buy COMI?", "companies": [{"ticker": "COMI"}]}))
    assert out["intent"] == "buy_sell_or_price_prediction"
