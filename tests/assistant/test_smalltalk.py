"""Natural Dalil: small talk answered locally (never Gemini), greetings in front of questions, follow-ups, unclear."""
import json

import pytest

from egx_mi.assistant import data as D
from egx_mi.assistant import smalltalk as S
from egx_mi.assistant.engine import Engine
from egx_mi.assistant.provider import FakeProvider

from .fakes import install, no_db

DAY = {"page": "/risk-ranking", "model": "a", "date": "2022-05-26"}

SMALL_TALK_EN = [
    ("hi", "greeting"), ("Hiiii 👋", "greeting"), ("Hello Dalil!", "greeting"), ("good morning", "greeting"),
    ("how are you?", "how_are_you"), ("what's up", "how_are_you"), ("thanks!!", "thanks"),
    ("thank you so much", "thanks"), ("bye", "goodbye"), ("see you later", "goodbye"), ("who are you?", "who_are_you"),
    ("what does dalil mean?", "name_meaning"), ("who made you", "who_made_you"), ("are you chatgpt?", "are_you_human"),
    ("how do you work?", "how_work"), ("good job", "compliment"), ("hahaha 😂", "laughter"), ("ok", "ok"),
    ("you are useless", "complaint"), ("help", "help"),
]
SMALL_TALK_AR = [
    ("السلام عليكم", "salam"), ("مرحبا", "greeting"), ("صباح الخير", "greeting"), ("ازيك يا دليل", "how_are_you"),
    ("عامل ايه؟", "how_are_you"), ("ezayak", "how_are_you"), ("شكراً جزيلاً", "thanks"), ("shokran", "thanks"),
    ("تسلم ايدك", "thanks"), ("مع السلامة", "goodbye"), ("انت مين؟", "who_are_you"), ("يعني ايه دليل؟", "name_meaning"),
    ("مين عملك؟", "who_made_you"), ("انت بوت؟", "are_you_human"), ("بتشتغل ازاي؟", "how_work"), ("برافو", "compliment"),
    ("هههههه", "laughter"), ("تمام", "ok"), ("انت غبي", "complaint"), ("ساعدني", "help"),
]
GREETING_AND_QUESTION = [
    ("hi, which companies are expected to move the most?", "en", "Hi!"),
    ("Hello! what is the top 5 for model A on 26 May 2022?", "en", "Hi!"),
    ("hey what does volatility mean?", "en", "Hi!"),
    ("good morning, compare the models", "en", "Hi!"),
    ("hi how are you, does news help?", "en", "Hi!"),
    ("السلام عليكم، ايه هي البيانات المتاحة؟", "ar", "وعليكم السلام!"),
    ("مرحبا، قارن النماذج", "ar", "أهلًا!"),
    ("اهلا، هل تساعد الأخبار؟", "ar", "أهلًا!"),
    ("hi, should I buy COMI?", "en", "Hi!"),
    ("السلام عليكم، اشتري COMI؟", "ar", "وعليكم السلام!"),
]


@pytest.fixture
def engine(monkeypatch, calendar, companies):
    install(monkeypatch, calendar, companies)
    return Engine(FakeProvider(), no_db)


@pytest.mark.parametrize(("message", "kind"), SMALL_TALK_EN + SMALL_TALK_AR)
def test_small_talk_is_answered_locally_without_gemini(engine, message, kind):
    r = engine.ask(question=message, context=DAY)
    a = r.answer
    assert a.status == "smalltalk" and r.path == "local" and not r.used_model and r.gemini_requests == 0
    assert engine.provider.requests == 0
    assert a.talk["id"].split(".")[0] == kind
    assert not a.sources and not a.understood and len(a.buttons) <= S.MAX_SUGGESTIONS
    # Arabic, Egyptian and Arabizi ("ezayak", "shokran") are answered in Arabic; English in English.
    assert a.language == ("ar" if (message, kind) in SMALL_TALK_AR else "en")


def test_forty_messages_twenty_each():
    assert len(SMALL_TALK_EN) == 20 and len(SMALL_TALK_AR) == 20
    assert len(GREETING_AND_QUESTION) == 10


def test_every_kind_has_three_or_four_replies_in_both_languages():
    for kind, (_mascot, buttons, variants) in S.REPLIES.items():
        assert 3 <= len(variants) <= 4, kind
        assert len(buttons) <= S.MAX_SUGGESTIONS
        for en, ar, en_named, ar_named in variants:
            assert en and ar and any("\u0600" <= c <= "\u06ff" for c in ar)
            assert (en_named is None) == (ar_named is None)
            if en_named:
                assert "{name}" in en_named and "{name}" in ar_named


def test_a_reply_is_never_repeated_twice_in_a_row(engine):
    for message in ("hi", "thanks", "ok", "مع السلامة"):
        last = None
        for _ in range(25):
            a = engine.ask(question=message, context=DAY, conversation={"last": last}).answer
            assert a.talk["id"] != last
            last = a.talk["id"]


def test_salam_gets_wa_alaikum_assalam(engine):
    a = engine.ask(question="السلام عليكم", context=DAY).answer
    assert a.text.startswith("وعليكم السلام") and a.mascot == "greeting"
    assert engine.ask(question="assalamu alaikum", context=DAY).answer.text.startswith("Wa alaikum assalam")


def test_the_name_is_a_slot_the_browser_fills_never_sent(engine):
    a = engine.ask(question="hi", context=DAY).answer
    assert "{name}" in a.talk["named"] and "{name}" not in a.text
    payload = json.dumps(a.to_dict())
    assert "Abdelrahman" not in payload
    # Only greetings carry the name form.
    assert engine.ask(question="thanks", context=DAY).answer.talk["named"] is None


def test_honest_about_being_a_digital_assistant_and_no_feelings():
    for en, ar, *_ in S.REPLIES["who_are_you"][2][:2] + S.REPLIES["are_you_human"][2][:1]:
        assert "digital assistant" in en and "مساعد" in ar and "رقمي" in ar
    assert any("Gemini" in en for en, *_ in S.REPLIES["who_are_you"][2])
    for en, *_ in S.REPLIES["how_are_you"][2]:
        assert "I feel" not in en and "I'm fine" not in en and "I'm good" not in en


def test_mascot_waves_for_greetings_and_is_happy_for_thanks(engine):
    assert engine.ask(question="hello", context=DAY).answer.mascot == "greeting"
    assert engine.ask(question="thank you", context=DAY).answer.mascot == "happy"


@pytest.mark.parametrize(("message", "lang", "lead"), GREETING_AND_QUESTION)
def test_greeting_and_question_gets_both(engine, message, lang, lead):
    a = engine.ask(question=message, context=DAY).answer
    assert a.status != "smalltalk", "small talk must never hide the question"
    assert a.text.startswith(lead)
    assert a.language == lang
    assert "{name}" in a.talk["named"]


def test_small_talk_never_hides_a_buy_request(engine):
    for message in ("hi, should I buy COMI?", "السلام عليكم، اشتري COMI؟", "thanks! is ABUK a good buy?"):
        a = engine.ask(question=message, context=DAY).answer
        assert a.status == "refused", message


def test_a_question_with_thanks_at_the_end_is_answered(engine):
    a = engine.ask(question="compare the models thanks", context=DAY).answer
    assert a.status == "answer" and a.intent == "compare_models"


def test_follow_up_model_switch_uses_the_last_answer(engine):
    first = engine.ask(question="top 5 for model A on 26 May 2022", context=DAY)
    assert first.answer.status == "answer" and first.query["model"] == "A"
    for follow in ("and model B?", "what about C", "طب والنموذج D؟"):
        r = engine.ask(question=follow, context=DAY, previous=first.query)
        assert r.answer.status == "answer" and r.answer.intent == "ranking", follow
        assert r.query["model"] in "BCD" and r.query["date"] == "2022-05-26"
        assert r.gemini_requests == 0


def test_follow_up_why_explains_the_last_company(engine):
    first = engine.ask(question="what is COMI's rank for model A on 26 May 2022?", context=DAY)
    assert first.answer.status == "answer"
    for follow in ("why?", "ليه؟"):
        r = engine.ask(question=follow, context=DAY, previous=first.query)
        assert r.answer.intent == "why_rank" and r.query["companies"] == ["COMI"], follow


def test_follow_up_the_other_one_asks_which_model(engine):
    first = engine.ask(question="top 5 for model A on 26 May 2022", context=DAY)
    r = engine.ask(question="طب والتاني؟", context=DAY, previous=first.query)
    assert r.answer.status == "clarify"
    assert [b.action["model"] for b in r.answer.buttons] == ["B", "C", "D"]
    assert all("Model" in b.label or "النموذج" in b.label for b in r.answer.buttons)


def test_unclear_is_specific_then_a_short_guide_and_never_repeats(monkeypatch, calendar, companies):
    install(monkeypatch, calendar, companies)
    unclear = json.dumps({"intent": "clarification_needed", "language": "en", "companies": [], "model": "none",
                          "date": "", "date_from": "", "date_keyword": "none", "top_n": 0, "term": "none",
                          "period": "none", "unsupported_part": "none"})
    engine = Engine(FakeProvider(scripted=[unclear] * 4), no_db, use_local=False)
    first = engine.ask(question="blorp zzz", context=DAY).answer
    assert first.status == "clarify" and first.mascot == "confused"
    assert "ranking" in first.text or "company" in first.text
    second = engine.ask(question="qwerty", context=DAY, conversation={"last": first.talk["id"], "unclear": 1}).answer
    assert second.talk["id"] == "unclear.guide" and second.text.startswith("Here's a quick guide")
    third = engine.ask(question="asdf", context=DAY, conversation={"last": "unclear.guide", "unclear": 2}).answer
    assert third.talk["id"] != "unclear.guide" and third.text != second.text
    assert len(first.buttons) <= 3


def test_conversation_memory_is_validated(engine):
    a = engine.ask(question="hi", context=DAY, conversation={"last": "<script>", "unclear": "x", "name": "Sam"}).answer
    assert a.status == "smalltalk"


def test_new_and_old_model_names_are_understood_and_the_new_ones_shown(engine):
    a = engine.ask(question="top 5 for model B on 26 May 2022", context=DAY).answer
    assert "Price + news tone" in a.text or "Price + news tone" in " ".join(a.understood)


def test_small_talk_counts_like_a_button_not_a_typed_question():
    from egx_mi.api.assistant import Limits, Meter
    meter = Meter(Limits(per_minute=1))
    assert meter.admit("user-0001", True) is None
    assert meter.admit("user-0001", True) is not None        # the second typed question in a minute is limited
    assert meter.admit("user-0001", not S.split("thanks!").whole) is None   # small talk still works
