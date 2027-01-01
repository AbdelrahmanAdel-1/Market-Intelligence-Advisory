"""Phase 2: answers from templates and data functions only. No database, no Gemini (fake provider)."""
import datetime as dt
import json
import re

import pytest

from egx_mi.assistant import templates as T
from egx_mi.assistant.engine import Engine, understood_from_action
from egx_mi.assistant.provider import FakeProvider

from .fakes import install, no_db

MODELS = {"A": "price", "B": "sentiment", "C": "analysis", "D": "newsOnly"}
ARABIC = re.compile(r"[\u0600-\u06FF]")
DATE = "2022-05-26"


@pytest.fixture
def engine(monkeypatch, calendar, companies):
    state = install(monkeypatch, calendar, companies)
    e = Engine(FakeProvider(), no_db)
    e.state = state
    return e


def ask_action(e, lang="en", **action):
    action.setdefault("intent", "ranking")
    return e.ask(action={"language": lang, **action}, context=None)


DATA_INTENTS = [
    ("ranking", {}), ("company_rank", {"companies": ["ABUK"]}), ("why_rank", {"companies": ["ABUK"]}),
    ("rank_change", {"companies": ["ABUK"]}), ("predicted_vs_actual", {}), ("predicted_vs_actual", {"companies": ["COMI"]}),
    ("compare_companies", {"companies": ["COMI", "SWDY"]}), ("company_summary", {"companies": ["PHDC"]}),
]


@pytest.mark.parametrize("letter", list(MODELS))
@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("intent,extra", DATA_INTENTS)
def test_every_model_intent_answers_in_both_languages(engine, letter, lang, intent, extra):
    r = ask_action(engine, lang, intent=intent, model=letter, date=DATE, **extra)
    a = r.answer
    assert a.status == "answer", a.text
    assert a.sources and all(s.href.startswith("/") for s in a.sources)
    assert_follow_ups(a, r.query)
    assert a.understood and any(T.MODEL_LABEL[MODELS[letter]][0 if lang == "en" else 1] in u for u in a.understood)
    assert bool(ARABIC.search(a.text)) == (lang == "ar")
    assert T.STUDY[lang] in a.notes
    early = f"Model {letter} is early research." if lang == "en" else f"النموذج {letter} بحث أولي."
    assert (early in a.notes) == (letter != "A")
    model_param = {"A": None, "B": "sentiment", "C": "analysis", "D": "news-only"}[letter]
    if model_param:
        assert any(f"model={model_param}" in s.href for s in a.sources)


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("intent,extra", [("compare_models", {}), ("news_help", {}), ("news", {"companies": ["COMI"]}),
                                          ("news", {}), ("available_data", {}), ("glossary", {"term": "ndcg3"}),
                                          ("capabilities", {})])
def test_model_free_intents(engine, lang, intent, extra):
    r = ask_action(engine, lang, intent=intent, **extra)
    a = r.answer
    assert a.status == "answer" and a.sources
    assert_follow_ups(a, r.query)
    assert bool(ARABIC.search(a.text)) == (lang == "ar")


def test_values_and_rounding_match_the_dashboard(engine):
    a = ask_action(engine, intent="company_rank", model="A", date=DATE, companies=["GBCO"]).answer
    assert "1 of 15" in a.text and "±4.3%" in " ".join(a.points)      # 0.04321 -> 4.3%
    a = ask_action(engine, intent="news_help").answer
    assert a.table["rows"][0][1:] == ["−0.042", "[−0.072, −0.011]"]   # 3 decimals, real minus sign
    assert T.NO_EVIDENCE["en"] in a.text and T.UNSEEN_NOTE["en"] in a.notes
    a = ask_action(engine, intent="compare_models").answer
    assert [r[1] for r in a.table["rows"]] == ["0.74", "0.70", "0.71", "0.43", "0.59", "0.35"]
    a = ask_action(engine, intent="why_rank", model="A", date=DATE, companies=["ABUK"]).answer
    assert "1.2 points below" in a.text and ["Average daily trading value, 20 sessions", "EGP 43.6m", "EGP 9.1m", "+2.0"] in a.table["rows"]
    assert T.WHY_NOTE["en"] in a.notes


@pytest.mark.parametrize("x,digits,signed,out", [
    (4.25, 1, False, "4.3"), (-0.0004, 3, True, "0.000"), (-0.04159, 3, True, "−0.042"), (0.0, 1, True, "0.0"),
    (1234.5, 1, False, "1,234.5"), (0.315, 2, True, "+0.32"), (-2.5, 0, False, "−3"),
])
def test_fixed_mirrors_format_ts(x, digits, signed, out):
    assert T.Fmt.fixed(x, digits, signed) == out


def test_missing_news_value_is_a_dash_not_zero(engine):
    a = ask_action(engine, intent="why_rank", model="B", date=DATE, companies=["ABUK"]).answer
    row = next(r for r in a.table["rows"] if r[0] == "Net tone")
    assert row[1] == "—"


def test_unknown_outcome_says_so(engine):
    a = ask_action(engine, intent="predicted_vs_actual", model="A", date="2022-07-31", companies=["COMI"]).answer
    assert a.status == "answer" and T.OUTCOME_UNKNOWN["en"] in a.notes and "actually" not in a.text


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("which,intent,extra", [
    ("day", "ranking", {"model": "A", "date": DATE}), ("why", "why_rank", {"model": "C", "date": DATE, "companies": ["ABUK"]}),
    ("scores", "compare_models", {}), ("news_help", "news_help", {}), ("company", "company_summary",
                                                                       {"model": "A", "date": DATE, "companies": ["COMI"]}),
])
def test_missing_data_gives_the_fixed_not_found_message(engine, lang, which, intent, extra):
    engine.state["missing"].add(which)
    a = ask_action(engine, lang, intent=intent, **extra).answer
    assert a.status == "not_found" and a.text == T.NOT_FOUND[lang] and a.table is None and not a.points


def test_missing_template_value_never_gives_a_partial_sentence(engine, monkeypatch):
    monkeypatch.delitem(T.FEATURE_AR, "vol_60")
    a = ask_action(engine, "ar", intent="why_rank", model="A", date=DATE, companies=["ABUK"]).answer
    assert a.status == "not_found" and a.text == T.NOT_FOUND["ar"]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_refusals_use_the_fixed_messages(engine, lang):
    assert ask_action(engine, lang, intent="buy_sell_or_price_prediction").answer.text == T.ADVICE[lang]
    a = ask_action(engine, lang, intent="not_supported").answer
    assert a.text == T.NOT_SUPPORTED[lang] and a.status == "refused" and a.mascot == "idle"


def test_unsupported_part_is_named(engine):
    r = engine.ask(question="top 3 and should I buy?", context={"page": "/risk-ranking", "date": DATE})
    assert r.answer.status == "refused"   # the fake reads "buy" first: refused, not a partial answer
    engine.provider = FakeProvider(scripted=[json.dumps({
        "intent": "ranking", "language": "en", "companies": [], "model": "A", "date": DATE, "date_from": "",
        "date_keyword": "none", "top_n": 3, "term": "none", "period": "none", "unsupported_part": "advice"})])
    a = engine.ask(question="top 3 and tell me what to buy", context=None).answer
    assert a.status == "answer" and T.PART_SKIPPED["advice"]["en"] in a.notes


def assert_follow_ups(a, query):
    """2 to 4 related questions, no duplicate label, none that repeats the question just answered."""
    assert 2 <= len(a.buttons) <= T.MAX_FOLLOW_UPS
    labels = [b.label for b in a.buttons]
    assert len(set(labels)) == len(labels)
    def key(action):
        return action.get("intent"), tuple(action.get("companies") or ()), action.get("term")
    keys = [key(b.action) for b in a.buttons]
    assert key(query) not in keys and len(set(keys)) == len(keys)   # no repeat of this question, no two alike


MODEL_FREE = [("compare_models", {}), ("news_help", {}), ("news", {"companies": ["COMI"]}), ("news", {}),
              ("available_data", {}), ("glossary", {"term": "ndcg3"}), ("capabilities", {})]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_follow_up_buttons_are_valid_actions(engine, lang):
    asked = [{"intent": i, "model": "B", "date": DATE, **e} for i, e in DATA_INTENTS] + [{"intent": i, **e} for i, e in MODEL_FREE]
    for kw in asked:
        a = ask_action(engine, lang, **kw).answer
        assert all(bool(ARABIC.search(b.label)) == (lang == "ar") for b in a.buttons)
        for b in a.buttons:
            understood_from_action(b.action)          # raises if not a valid action
            assert ask_action(engine, **b.action).answer.status in ("answer", "clarify")


def test_clarification_buttons_lead_to_answers(engine):
    a = ask_action(engine, intent="ranking", date="2022-07-31", model="B").answer
    assert a.status == "clarify" and [b.label for b in a.buttons] == ["22 Jun 2022"]
    assert ask_action(engine, **a.buttons[0].action).answer.status == "answer"
    a = ask_action(engine, intent="glossary").answer
    assert a.status == "clarify" and len(a.buttons) == 6


def test_page_context_is_used_and_shown(engine):
    a = engine.ask(question="top 3", context={"page": "/risk-ranking", "model": "analysis", "date": DATE}).answer
    assert a.status == "answer" and any("(from this page)" in u for u in a.understood)
    a = engine.ask(question="top 3", context={"page": "/news"}).answer
    assert a.status == "clarify" and len(a.buttons) == 4   # no model on this page: ask


def test_cache_hits_skip_the_model(engine):
    ctx = {"page": "/risk-ranking", "date": DATE}
    engine.ask(question="what can you do?", context=ctx)
    r = engine.ask(question="what can you do?", context=ctx)
    assert r.cached and r.path == "cache" and engine.provider.requests == 1


def test_check_rejects_an_unsourced_number_and_a_foreign_link():
    f = T.Fmt("en")
    ok = T.Answer("answer", "en", "ranking", f"Rank {f.int(7)} of {f.int(15)}.")
    T.check(ok, f)
    with pytest.raises(T.CheckFailed):
        T.check(T.Answer("answer", "en", "ranking", "Rank 7 of 15, price target 99.5."), f)
    with pytest.raises(T.CheckFailed):
        T.check(T.Answer("answer", "en", "ranking", "x", sources=[T.Source("x", "https://evil.example/")]), f)


def test_date_formats_in_both_languages():
    assert T.Fmt("en").date(dt.date(2022, 5, 26)) == "26 May 2022"
    assert T.Fmt("ar").date(dt.date(2022, 5, 26)) == "26 مايو 2022\u200f"


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_ranking_and_why_carry_a_visual_with_the_same_numbers(engine, lang):
    r = ask_action(engine, lang, intent="ranking", model="A", date=DATE, top_n=5).answer
    v = r.visual
    assert v["kind"] == "ranking" and len(v["rows"]) == 5
    assert [row["ticker"] for row in v["rows"]] == re.findall(r"[A-Z]{3,5}", r.text)[-5:]
    table_vol = [row[3] for row in r.table["rows"]]
    assert [row["volatility"] or T.DASH for row in v["rows"]] == table_vol
    assert all(row["light"] in ("red", "yellow", "green") for row in v["rows"])
    w = ask_action(engine, lang, intent="why_rank", model="A", date=DATE, companies=["ABUK"]).answer.visual
    assert w["kind"] == "why" and w["ticker"] == "ABUK" and 1 <= len(w["bars"]) <= 5
    assert all(isinstance(b["value"], float) and b["display"] for b in w["bars"])


def test_answers_without_a_card_have_no_visual(engine):
    assert ask_action(engine, "en", intent="capabilities").answer.visual is None
    assert ask_action(engine, "en", intent="glossary", term="ndcg3").answer.visual is None


def test_check_covers_the_visual():
    f = T.Fmt("en")
    ok = T.Answer("answer", "en", "ranking", "x", visual={"kind": "ranking", "rows": [{"rank": f.int(3), "value": 0.5}]})
    T.check(ok, f)   # raw bar lengths are not shown text
    with pytest.raises(T.CheckFailed):
        T.check(T.Answer("answer", "en", "ranking", "x", visual={"kind": "ranking", "rows": [{"rank": "97"}]}), f)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_least_volatile_ranking_reads_from_the_bottom(engine, lang):
    most = ask_action(engine, lang, intent="ranking", model="A", date=DATE, top_n=15).answer.visual["rows"]
    least = ask_action(engine, lang, intent="ranking", model="A", date=DATE, top_n=5, order="least").answer
    assert [r["ticker"] for r in least.visual["rows"]] == [r["ticker"] for r in most][::-1][:5]
    assert least.visual["order"] == "least" and least.status == "answer"


@pytest.mark.parametrize("question, lang", [
    ("Which company is the best?", "en"), ("what is the best stock", "en"), ("Give me the best companies", "en"),
    ("ايه أحسن شركة؟", "ar"), ("أفضل سهم في البورصة", "ar"), ("انهي شركة الأحسن", "ar"),
])
def test_best_company_is_never_chosen(engine, question, lang):
    r = engine.ask(question=question, context=None)
    a = r.answer
    assert a.status == "clarify" and r.gemini_requests == 0 and a.language == lang
    assert [b.action.get("order") for b in a.buttons] == [None, "least", None]
    assert [b.action["intent"] for b in a.buttons] == ["ranking", "ranking", "compare_models"]
    assert ("volatility" in a.text) if lang == "en" else ("التذبذب" in a.text)
    for b in a.buttons:   # each option answers, from a page with a model and a day
        assert engine.ask(action=b.action, context={"page": "/risk-ranking"}).answer.status == "answer"


@pytest.mark.parametrize("question", ["Which model is best?", "top 5 companies", "best model"])
def test_best_model_and_top_questions_are_not_caught(engine, question):
    from egx_mi.assistant import local as L
    assert not L.asks_best(question)


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("intent, extra, kind", [
    ("rank_change", {"companies": ["ABUK"]}, "rank_change"),
    ("predicted_vs_actual", {"companies": ["COMI"]}, "pva"),
    ("predicted_vs_actual", {}, "pva"),
    ("compare_companies", {"companies": ["COMI", "SWDY"]}, "companies"),
])
def test_other_cards_carry_a_visual(engine, lang, intent, extra, kind):
    a = ask_action(engine, lang, intent=intent, model="A", date=DATE, **extra).answer
    assert a.status == "answer" and a.visual and a.visual["kind"] == kind


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_model_cards_carry_all_four_models(engine, lang):
    m = ask_action(engine, lang, intent="compare_models").answer.visual
    assert m["kind"] == "models" and [b["letter"] for b in m["bars"]] == ["A", "B", "C", "D"]
    assert m["baseline"]["display"] and m["random"]["display"]
    h = ask_action(engine, lang, intent="news_help").answer.visual
    assert h["kind"] == "news_help" and [r["letter"] for r in h["rows"]] == ["B", "C", "D"]
    assert all(r["low"] <= r["mean"] <= r["high"] for r in h["rows"])


def test_available_counts_prices_in_the_study_year_only(monkeypatch, calendar, companies):
    """Bug hunt B10: the price rows before Aug 2021 only warm the models up; "from 1 Aug 2021 ... N daily prices"
    counts the study year (3,645 rows), not the 4,770 stored since Apr 2021."""
    import datetime as dt
    from types import SimpleNamespace as NS

    from egx_mi.assistant import data as D
    summary = NS(data=NS(poc=NS(companies=15, prices=NS(rows=4770), articles=NS(rows=1803, first=dt.date(2021, 8, 1),
                                                                                last=dt.date(2022, 7, 31)))))
    monkeypatch.setattr(D, "_call", lambda fn, conn: summary)
    seen = {}

    class Conn:
        def execute(self, sql, params):
            seen["params"] = params
            return NS(fetchone=lambda: {"n": 3645})

    ref = NS(calendar=calendar)
    a = D.available(Conn(), ref)
    assert a.prices == 3645
    assert seen["params"] == (calendar.study_start, calendar.study_end)
