"""No part of a question is dropped silently: outside companies, unknown models and unusable dates are named."""
import json

import pytest

from egx_mi.assistant import data as D
from egx_mi.assistant.engine import Engine
from egx_mi.assistant.provider import FakeProvider
from egx_mi.assistant.resolve import Outside

from .fakes import install, no_db

# Real EGX companies outside the prototype, as the database names them.
OUTSIDE = Outside([
    ("EFIH", ("e-Finance for Financial and Digital Investments", "اي فاينانس للاستثمارات المالية والرقمية")),
    ("TMGH", ("مجموعة طلعت مصطفى القابضة",)),
    ("UNIT", ("United Housing & Development",)),
])
DAY = {"page": "/risk-ranking", "model": None, "date": "2022-05-26"}


def reading(intent: str, lang: str = "en", companies=(), model: str = "A", date: str = "2022-05-26") -> str:
    return json.dumps({"intent": intent, "language": lang, "companies": list(companies), "model": model,
                       "date": date, "date_from": "", "date_keyword": "none", "top_n": 0, "term": "none",
                       "period": "none", "unsupported_part": "none"})


@pytest.fixture
def engine(monkeypatch, calendar, companies):
    install(monkeypatch, calendar, companies)
    base = D.reference(None)
    ref = D.Reference(base.calendar, base.companies, base.periods, base.horizon, base.version, OUTSIDE)
    monkeypatch.setattr(D, "reference", lambda conn: ref)
    return Engine(FakeProvider(), no_db, use_local=False)


def labels(a):
    return [b.label for b in a.buttons]


def test_a_dropped_company_is_named_and_the_rest_is_compared(engine):
    # The language model left EFIH out; our own check finds it in the database.
    engine.provider = FakeProvider(scripted=[reading("compare_companies", companies=["ABUK", "COMI"])])
    a = engine.ask(question="Compare ABUK, COMI and EFIH for model A on 26 May 2022", context=DAY).answer
    assert a.status == "answer" and a.intent == "compare_companies"
    assert [c["ticker"] for c in a.visual["cards"]] == ["COMI", "ABUK"] or len(a.visual["cards"]) == 2
    assert a.text.endswith("EFIH is listed on the Egyptian Exchange, but it is not one of the 15 companies this prototype studies, so Dalil has no ranking or news for it.")
    assert labels(a)[0] == "See the 15 companies"
    assert a.buttons[0].action == {"intent": "company_list", "language": "en"}


def test_two_dropped_companies_in_arabic(engine):
    engine.provider = FakeProvider(scripted=[reading("compare_companies", "ar", companies=["ABUK", "COMI"])])
    a = engine.ask(question="قارن بين ABUK و COMI و EFIH و TMGH للنموذج A يوم 26 مايو 2022", context=DAY).answer
    assert a.status == "answer"
    plain = a.text.replace("\u2066", "").replace("\u2069", "").replace("\u200f", "")
    assert plain.endswith("EFIH وTMGH مدرجة في البورصة المصرية، لكنها ليست ضمن الشركات الـ15 التي يدرسها هذا النموذج "
                          "الأولي، لذلك لا يوجد لدى دليل ترتيب أو أخبار لها.")
    assert labels(a)[0].replace("\u2066", "").replace("\u2069", "") == "عرض الشركات الـ15"


def test_only_one_valid_company_left_asks_for_another(engine):
    engine.provider = FakeProvider(scripted=[reading("compare_companies", companies=["ABUK"])])
    a = engine.ask(question="Compare ABUK with EFIH", context=DAY).answer
    assert a.status == "clarify"
    assert a.text.startswith("EFIH is listed on the Egyptian Exchange, but it is not one of the 15 companies this prototype studies, so Dalil has no ranking or news for it. Pick another company")
    assert labels(a)[0] == "See the 15 companies" and len(a.buttons) >= 2


def test_a_one_company_question_about_an_outside_company_never_answers_about_the_page_company(engine):
    engine.provider = FakeProvider(scripted=[reading("why_rank", companies=[])])
    a = engine.ask(question="Why is EFIH ranked here?", context={"page": "/companies/ABUK"}).answer
    assert a.status == "not_found" and "ABUK" not in a.text
    assert a.text == "EFIH is listed on the Egyptian Exchange, but it is not one of the 15 companies this prototype studies, so Dalil has no ranking or news for it."
    assert labels(a)[0] == "See the 15 companies"


def test_an_outside_company_the_model_could_not_match_is_named(engine):
    engine.provider = FakeProvider(scripted=[reading("company_rank", companies=["e-Finance"])])
    a = engine.ask(question="Where does e-Finance for Financial and Digital Investments rank?", context=DAY).answer
    assert a.status == "not_found" and a.text == "EFIH is listed on the Egyptian Exchange, but it is not one of the 15 companies this prototype studies, so Dalil has no ranking or news for it."


def test_words_that_look_like_tickers_are_not_companies(engine):
    engine.provider = FakeProvider(scripted=[reading("ranking")])
    a = engine.ask(question="Top 5 companies as a unit for model A on 26 May 2022", context=DAY).answer
    assert a.status == "answer" and "prototype" not in a.text and "See the 15 companies" not in labels(a)
    engine.provider = FakeProvider(scripted=[reading("ranking")])
    a = engine.ask(question="Top 5 with XYZQ for model A on 26 May 2022", context=DAY).answer   # not in the database
    assert "prototype" not in a.text


def test_our_own_companies_are_never_called_outside(engine):
    engine.provider = FakeProvider(scripted=[reading("compare_companies", companies=["ABUK", "COMI"])])
    a = engine.ask(question="Compare ABUK and COMI for model A on 26 May 2022", context=DAY).answer
    assert a.status == "answer" and "prototype" not in a.text


def test_an_unknown_model_is_named(engine):
    engine.provider = FakeProvider(scripted=[reading("ranking", model="none")])
    a = engine.ask(question="Top 5 for model E on 26 May 2022", context=DAY).answer
    assert a.status == "answer"
    assert a.text.endswith("There is no model E: this prototype has 4 models, A to D.")
    engine.provider = FakeProvider(scripted=[reading("ranking", "ar", model="none")])
    a = engine.ask(question="أعلى 5 شركات في النموذج F يوم 26 مايو 2022", context=DAY).answer
    plain = a.text.replace("\u2066", "").replace("\u2069", "")
    assert plain.endswith("لا يوجد نموذج F: في هذا النموذج الأولي 4 نماذج، من A إلى D.")


def test_a_date_that_was_not_used_is_named(engine):
    engine.provider = FakeProvider(scripted=[reading("compare_models", model="none", date="")])
    a = engine.ask(question="Compare the models on 26 May 2022 please", context=None).answer
    assert a.status == "answer" and a.text.endswith("The date 26 May 2022 in your question was not used here.")


def test_an_impossible_date_is_named(engine):
    engine.provider = FakeProvider(scripted=[reading("ranking")])
    a = engine.ask(question="Top 5 for model A on 30 February 2022", context=DAY).answer
    assert a.text.endswith("One date in your question is not a real calendar date, so it was not used.")


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_see_the_companies_lists_them_from_the_data(engine, lang):
    a = engine.ask(action={"intent": "company_list", "language": lang}, context=None).answer
    assert a.status == "answer" and len(a.points) == 15
    assert a.points[0].startswith("ABUK · ")
    assert a.sources[0].href == "/companies"


def test_dalil_describes_its_scope_as_the_prototype(engine):
    en = engine.ask(action={"intent": "capabilities", "language": "en"}, context=None).answer
    ar = engine.ask(action={"intent": "capabilities", "language": "ar"}, context=None).answer
    assert "15 companies in this prototype" in en.text
    assert "15 شركة في هذا النموذج الأولي" in ar.text


# Bug hunt B3: a ticker-like word that is not any known company must not be answered as the page's company.
@pytest.mark.parametrize("question, lang", [
    ("What is the rank of XYZW on 26 May 2022?", "en"),
    ("ما ترتيب XYZW يوم 26 مايو 2022؟", "ar"),
])
def test_an_unknown_ticker_never_answers_about_the_page_company(engine, question, lang):
    engine.provider = FakeProvider(scripted=[reading("company_rank", lang, companies=[])])
    a = engine.ask(question=question, context={"page": "/companies/ABUK", "date": "2022-05-26"}).answer
    assert a.status == "not_found" and "ABUK" not in a.text and "XYZW" in a.text
    assert "(EGX)" in a.text   # names the market Dalil covers


def test_an_unknown_ticker_is_caught_on_the_local_path_too(monkeypatch, calendar, companies):
    install(monkeypatch, calendar, companies)
    local = Engine(FakeProvider(), no_db, use_local=True)
    a = local.ask(question="rank of XYZW on 2022-05-26", context={"page": "/companies/ABUK"}).answer
    assert a.status == "not_found" and "ABUK" not in a.text and "XYZW" in a.text
    assert "(EGX)" in a.text   # names the market Dalil covers


@pytest.mark.parametrize("question", [
    "What is NDCG?", "Explain the EGX30 benchmark", "Why is ABUK ranked here? Model A, in EGP terms",
    "WHY IS IT RANKED HERE",
])
def test_known_capital_words_are_not_unknown_companies(question, companies):
    from egx_mi.assistant.resolve import unknown_tickers
    assert unknown_tickers(question, companies, OUTSIDE) == []


def test_unknown_tickers_leaves_out_ours_and_real_outside_companies(companies):
    from egx_mi.assistant.resolve import unknown_tickers
    assert unknown_tickers("Compare ABUK, EFIH and XYZW", companies, OUTSIDE) == ["XYZW"]


# Bug hunt B4: a ranking question that names companies says where each named company stands.
def test_a_ranking_that_names_companies_gives_their_ranks(engine):
    engine.provider = FakeProvider(scripted=[reading("ranking", companies=["COMI", "ABUK"])])
    a = engine.ask(question="Top 3 for model A on 26 May 2022, and where are COMI and ABUK?", context=DAY).answer
    assert a.status == "answer" and a.intent == "ranking"
    shown = [r["ticker"] for r in a.visual["rows"]]
    for t in ("COMI", "ABUK"):
        assert t in shown or any(p.startswith(f"{t} is ranked ") for p in a.points), a.points


def test_a_ranking_that_names_companies_gives_their_ranks_in_arabic(engine):
    engine.provider = FakeProvider(scripted=[reading("ranking", "ar", companies=["COMI", "ABUK"])])
    a = engine.ask(question="ما ترتيب COMI وABUK يوم 26 مايو 2022؟", context=DAY).answer
    shown = [r["ticker"] for r in a.visual["rows"]]
    plain = [p.replace("\u2066", "").replace("\u2069", "").replace("\u200f", "") for p in a.points]
    for t in ("COMI", "ABUK"):
        assert t in shown or any(p.startswith(f"ترتيب {t} ") for p in plain), plain


# Bug hunt B11: "top 0" is not silently turned into the top 5.
@pytest.mark.parametrize("question, expected", [
    ("Show the top 0 companies for model A on 26 May 2022", "There is no top 0"),
    ("أعلى 0 شركات للنموذج A يوم 26 مايو 2022", "لا توجد قائمة بأعلى 0"),
])
def test_top_zero_is_named(engine, question, expected):
    lang = "ar" if expected.startswith("لا") else "en"
    engine.provider = FakeProvider(scripted=[reading("ranking", lang)])
    a = engine.ask(question=question, context=DAY).answer
    assert a.status == "answer" and expected in a.text.replace("\u2066", "").replace("\u2069", "")
