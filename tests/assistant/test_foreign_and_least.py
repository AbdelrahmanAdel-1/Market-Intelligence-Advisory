"""Companies outside Egypt get the market we cover; "least volatile" gets the ranking from the calmest up."""
import json

import pytest

from egx_mi.assistant import data as D
from egx_mi.assistant import local as L
from egx_mi.assistant.engine import Engine
from egx_mi.assistant.provider import FakeProvider
from egx_mi.assistant.resolve import Outside, foreign_companies

from .fakes import install, no_db

DAY = {"page": "/risk-ranking", "model": None, "date": "2022-05-26"}


def reading(intent: str, lang: str = "en", companies=()) -> str:
    return json.dumps({"intent": intent, "language": lang, "companies": list(companies), "model": "A",
                       "date": "2022-05-26", "date_from": "", "date_keyword": "none", "top_n": 0, "term": "none",
                       "period": "none", "unsupported_part": "none"})


@pytest.fixture
def engine(monkeypatch, calendar, companies):
    install(monkeypatch, calendar, companies)
    base = D.reference(None)
    ref = D.Reference(base.calendar, base.companies, base.periods, base.horizon, base.version,
                      Outside([("EFIH", ("e-Finance for Financial and Digital Investments",))]))
    monkeypatch.setattr(D, "reference", lambda conn: ref)
    return Engine(FakeProvider(), no_db, use_local=True)


@pytest.mark.parametrize("question", ["why apple not exist in the ranking", "What is the rank of AAPL?",
                                      "Compare Tesla and Microsoft"])
def test_foreign_company_gets_the_market_we_cover_without_gemini(engine, question):
    r = engine.ask(question=question, context=DAY)
    assert r.answer.status == "not_found" and r.path == "local" and engine.provider.requests == 0
    assert "not listed on the Egyptian Exchange" in r.answer.text
    assert "Egyptian stock market (EGX)" in r.answer.text and "15 EGX companies" in r.answer.text


def test_foreign_company_in_arabic(engine):
    a = engine.ask(question="ليه أبل مش موجودة في الترتيب؟", context=DAY).answer
    assert "أبل ليست مدرجة في البورصة المصرية" in a.text and "سوق الأسهم المصري" in a.text


def test_foreign_company_on_a_company_page_is_not_answered_about_the_page(engine):
    a = engine.ask(question="rank of apple", context={**DAY, "page": "/companies/COMI", "company": "COMI"}).answer
    assert a.status == "not_found" and "COMI" not in a.text


def test_foreign_next_to_one_of_ours_answers_ours_and_names_the_other(engine):
    engine.provider = FakeProvider(scripted=[reading("company_rank", companies=["COMI"])])
    a = engine.ask(question="Where do COMI and Apple rank on 26 May 2022?", context=DAY).answer
    assert a.status == "answer" and "Apple is not listed on the Egyptian Exchange" in a.text


def test_ordinary_words_are_not_foreign():
    assert foreign_companies("Which companies may move most?", "en") == []
    assert foreign_companies("What can Dalil do?", "en") == []


@pytest.mark.parametrize("question", ["i want the least volatile company",
                                      "how can i choose the company that is least volatile?",
                                      "lowest volatility companies", "الشركات الأقل تذبذبا"])
def test_least_volatile_is_the_calmest_ranking(engine, question):
    r = engine.ask(question=question, context=DAY)
    assert r.path == "local" and r.answer.status == "answer", r.answer.text
    assert r.answer.visual["order"] == "least"


def test_least_is_kept_when_another_reader_drops_it(engine):
    engine.use_local = False
    engine.provider = FakeProvider(scripted=[reading("ranking")])
    a = engine.ask(question="i want the least volatile company", context=DAY).answer
    assert a.visual["order"] == "least"
    engine.provider = FakeProvider(scripted=[reading("clarification_needed")])
    a = engine.ask(question="how can i choose the company that is least volatile?", context=DAY).answer
    assert a.visual["order"] == "least"


def test_most_volatile_is_unchanged(engine):
    a = engine.ask(question="most volatile companies", context=DAY).answer
    assert a.visual["order"] == "most"
    assert not L.asks_least("most volatile companies")


# Any other company: the reader only says yes or no ("another company is named"); the name is never repeated.
def other(intent: str, lang: str = "en") -> str:
    return json.dumps({**json.loads(reading(intent, lang)), "other_company": True})


@pytest.mark.parametrize("question, lang, start", [
    ("why is zara not in the ranking", "en", "That company is not in our data."),
    ("وليه شركة جهينة مش موجودة؟", "ar", "هذه الشركة ليست في بياناتنا."),
])
def test_any_other_company_gets_the_market_we_cover(engine, question, lang, start):
    engine.use_local = False
    engine.provider = FakeProvider(scripted=[other("available_data", lang)])
    a = engine.ask(question=question, context=DAY).answer
    assert a.status == "not_found" and a.text.startswith(start)
    assert "zara" not in a.text.lower() and "جهينة" not in a.text
    assert ("(EGX)" in a.text) and ("15" in a.text)


def test_other_company_flag_is_ignored_when_one_of_ours_is_named(engine):
    engine.use_local = False
    engine.provider = FakeProvider(scripted=[json.dumps({**json.loads(reading("company_rank", companies=["COMI"])),
                                                         "other_company": True})])
    a = engine.ask(question="Where does COMI rank on 26 May 2022?", context=DAY).answer
    assert a.status == "answer"


def test_other_company_flag_does_not_turn_a_refusal_into_no_data(engine):
    engine.use_local = False
    engine.provider = FakeProvider(scripted=[other("buy_sell_or_price_prediction")])
    a = engine.ask(question="should i buy zara shares", context=DAY).answer
    assert "not in our data" not in a.text


def test_a_name_the_reader_could_not_match_gets_the_market_we_cover(engine):
    engine.use_local = False
    engine.provider = FakeProvider(scripted=[reading("company_rank", companies=["Juhayna"])])
    a = engine.ask(question="where does juhayna rank", context=DAY).answer
    assert a.status == "not_found" and a.text.startswith("That company is not in our data.") and "(EGX)" in a.text


def test_decision_reader_sends_the_other_company_question_and_reads_it():
    from egx_mi.assistant import decision as Dn
    payload = {"question": "why is zara not here", "companies": [{"ticker": "COMI", "en": "CIB", "ar": None}]}
    assert Dn.build_questions(payload)["other_company"]["type"] == "noul"
    base = {k: {"choice": "none"} for k in ("model", "date_keyword", "top_n", "term", "period", "unsupported_part")}
    base["intent"] = {"choice": "available_data", "probabilities": {"available_data": 0.9}}
    for p, want in ((0.9, True), (0.6, False)):
        out = json.loads(Dn.to_understood_json({**base, "other_company": {"noul": p}, "company_0": {"noul": 0.1}},
                                               payload))
        assert out["other_company"] is want
