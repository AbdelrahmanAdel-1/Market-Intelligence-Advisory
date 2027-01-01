"""Dalil's flow: understand > validate > resolve > read data > template > check.

Understanding comes from one of three paths, all ending in the same validated `Understood` and the same plan,
data functions and templates:
- button: a structured action from one of our own buttons (no reading at all);
- local: our deterministic English / Arabic reader (local.py), only for clear questions;
- gemini: the language model, for everything else.
Gemini's reply is parsed into `Understood` and never shown: the only text the user sees comes from templates.py,
filled with values from data.py. Any failure ends in a fixed message.

The answer cache is kept in memory and, when a file is given, on disk (hashed keys and our own answers only: no
question text, no user). It is emptied when the data version or the assistant code (templates included) changes.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from egx_mi.assistant import data as D
from egx_mi.assistant import local as L
from egx_mi.assistant import smalltalk as S
from egx_mi.assistant import templates as T
from egx_mi.assistant.glossary import TERMS
from egx_mi.assistant.plan import (
    NEEDS_MODEL,
    ONE_COMPANY,
    Clarify,
    Option,
    PageContext,
    Query,
    plan,
)
from egx_mi.assistant.provider import Provider, ProviderUnavailable, build_payload
from egx_mi.assistant.resolve import KEY_TO_LETTER, LETTER_TO_KEY, foreign_companies, normalise, unknown_tickers
from egx_mi.assistant.schema import (
    InvalidUnderstanding,
    Understood,
    detect_language,
    parse_understood,
)

log = logging.getLogger("egx_mi.dalil")

MODEL_PAGES = ("/", "/risk-ranking", "/explainability", "/companies/compare", "/risk-ranking/heatmap")
PARAM_TO_KEY = {"sentiment": "sentiment", "news": "sentiment", "b": "sentiment", "analysis": "analysis", "c": "analysis",
                "news-only": "newsOnly", "newsonly": "newsOnly", "d": "newsOnly", "price": "price", "a": "price"}
# Intents whose answer never depends on a company: a company the reader flags does not change them.
NO_COMPANY_NEEDED = ("buy_sell_or_price_prediction", "glossary", "capabilities", "compare_models", "news_help")
ACTION_KEYS = {"intent", "language", "model", "date", "date_from", "companies", "top_n", "term", "period", "order"}
REFERENCE_TTL_S = 300.0
# A local reading may end in these questions back: they state facts about the data, not doubts about the question.
LOCAL_CLARIFY_OK = ("date_unavailable", "no_earlier")
_CODE_FILES = ("data.py", "engine.py", "glossary.py", "local.py", "plan.py", "resolve.py", "schema.py", "smalltalk.py",
               "templates.py")


def code_version() -> str:
    """A hash of the code that shapes answers (templates included): a change empties the saved cache."""
    h = hashlib.sha256()
    here = Path(__file__).parent
    for name in _CODE_FILES:
        h.update((here / name).read_bytes())
    return h.hexdigest()[:16]


class BadRequest(Exception):
    """The structured part of a request (action, context, previous) is not valid."""


@dataclass
class Result:
    answer: T.Answer
    query: dict | None        # the validated query, sent back by the client as "previous" for a follow-up question
    used_model: bool          # whether Gemini was asked (a request may or may not have been sent; see gemini_requests)
    cached: bool = False
    path: str = "none"        # button | local | gemini | cache | none
    gemini_requests: int = 0  # requests actually sent to Gemini for this answer


Step = Callable[[str, dict], None]


def page_context(raw: dict | None, companies: set[str]) -> PageContext:
    """The page the user is on, validated. A model page without ?model shows model A and its latest day."""
    raw = raw or {}
    page = raw.get("page")
    page = page if isinstance(page, str) and page.startswith("/") and len(page) <= 80 else None
    company = raw.get("company")
    if page and page.startswith("/companies/") and page.count("/") == 2 and page[11:].upper() in companies:
        company = page[11:]
    company = company.upper() if isinstance(company, str) and company.upper() in companies else None
    model = PARAM_TO_KEY.get(str(raw.get("model") or "").lower())
    date = None
    if isinstance(raw.get("date"), str):
        try:
            date = dt.date.fromisoformat(raw["date"])
        except ValueError:
            date = None
    # Company pages show model A's latest rank, so they count as model pages too.
    on_model_page = page in MODEL_PAGES or bool(page and page.startswith("/companies/") and page.count("/") == 2
                                                 and page != "/companies/compare")
    if on_model_page and model is None:
        model = "price"
    return PageContext(page=page, model=model, date=date, date_is_default=on_model_page and date is None,
                       company=company)


def understood_from_action(action: dict, language: str | None = None) -> Understood:
    """A button's action, validated like model output. Only our own keys; tickers stay tickers."""
    if not isinstance(action, dict) or set(action) - ACTION_KEYS - {"unsupported_part"}:
        raise BadRequest("unknown action keys")
    fields = {k: v for k, v in action.items() if v not in (None, "", [])}
    fields.pop("unsupported_part", None)   # never carried by a button
    fields.setdefault("language", language or "en")
    if "companies" in fields:
        if not isinstance(fields["companies"], list) or not all(isinstance(c, str) for c in fields["companies"]):
            raise BadRequest("companies")
        fields["companies"] = tuple(fields["companies"])
    try:
        return Understood(**fields)
    except ValidationError:
        raise BadRequest("invalid action") from None


def best_company(lang: str) -> Clarify:
    """Dalil ranks by volatility, not by what is best to buy: most volatile, least volatile, or compare the models."""
    return Clarify(lang, "best_company", (
        Option("Most volatile", "الأعلى تذبذبًا", {"intent": "ranking", "language": lang, "top_n": 5}),
        Option("Least volatile", "الأقل تذبذبًا", {"intent": "ranking", "language": lang, "top_n": 5, "order": "least"}),
        Option("Compare models", "قارن النماذج", {"intent": "compare_models", "language": lang}),
    ))


class Engine:
    def __init__(self, provider: Provider | None, connect: Callable[[], AbstractContextManager],
                 cache_size: int = 256, *, cache_file: Path | None = None, use_local: bool = True,
                 gemini_gate: Callable[[], bool] | None = None):
        self.provider = provider
        self.connect = connect
        self.use_local = use_local
        self.gemini_gate = gemini_gate     # False: Gemini is not asked (the app's daily budget is used up)
        self._ref: tuple[float, D.Reference] | None = None
        self._cache: OrderedDict[str, tuple[T.Answer, dict | None]] = OrderedDict()
        self._cache_size = cache_size
        self._cache_file = cache_file
        self._code = code_version()
        self._data_version: str | None = None
        self._lock = threading.Lock()
        self._load_cache()

    # ── saved cache ──
    def _load_cache(self) -> None:
        if not self._cache_file or not self._cache_file.exists():
            return
        try:
            saved = json.loads(self._cache_file.read_text(encoding="utf-8"))
            if saved.get("code") != self._code:
                return   # templates or code changed: start empty
            self._data_version = saved.get("data")
            for key, answer, query in saved.get("entries", [])[-self._cache_size:]:
                self._cache[key] = (T.Answer.from_dict(answer), query)
        except Exception:   # noqa: BLE001 - a damaged file is ignored and overwritten
            log.warning("dalil cache file ignored")
            self._cache.clear()

    def _save_cache(self) -> None:
        if not self._cache_file:
            return
        try:
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_file.with_suffix(".tmp")
            entries = [[k, a.to_dict(), q] for k, (a, q) in self._cache.items()]
            tmp.write_text(json.dumps({"code": self._code, "data": self._data_version, "entries": entries},
                                      ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._cache_file)
        except OSError:
            log.warning("dalil cache file not saved")

    def _check_data_version(self, version: str) -> None:
        with self._lock:
            if self._data_version != version:
                self._cache.clear()
                self._data_version = version
                self._save_cache()

    # ── reference data (companies, prediction days), refreshed every few minutes ──
    def reference(self, conn) -> D.Reference:
        now = time.monotonic()
        if self._ref is None or now - self._ref[0] > REFERENCE_TTL_S:
            self._ref = (now, D.reference(conn))
        return self._ref[1]

    def ask(self, *, question: str | None = None, action: dict | None = None, context: dict | None = None,
            previous: dict | None = None, conversation: dict | None = None, on_step: Step | None = None) -> Result:
        """Answer one question or button. `on_step(name, detail)` is called as each real step starts:
        understand (via button / local / gemini), check, data, verify; or cache.
        `conversation` is what the browser remembers of this chat: the last fixed reply's id (never repeated twice in
        a row) and how many unclear messages came just before. Nothing about the user."""
        lang = detect_language(question) if question else (action or {}).get("language", "en")
        if lang not in ("en", "ar"):
            raise BadRequest("language")

        def step(name: str, **detail) -> None:
            if on_step:
                on_step(name, detail)

        path, sent = "none", 0
        conv = _conversation(conversation)
        # Small talk is answered here with fixed replies, never by Gemini. A greeting in front of a question gets a
        # short greeting and the real answer to the rest; small talk never hides a question.
        talk = S.split(question) if question and action is None else S.Split()
        if talk.whole:
            reply_lang = "ar" if lang == "en" and S.arabizi(question or "") else lang
            return Result(T.smalltalk(S.reply(talk.kind, reply_lang, conv["last"]), reply_lang), None, False,
                          path="local")
        asked = talk.rest or question
        try:
            with self.connect() as conn:
                ref = self.reference(conn)
                self._check_data_version(ref.version)
                ctx = page_context(context, set(ref.companies.refs))
                prev = understood_from_action(previous, lang).model_dump(mode="json") if previous else None
                reader = f"{getattr(self.provider, 'name', 'none')}:{getattr(self.provider, 'model', '')}:{self.use_local}"
                raw_key = json.dumps([question, action, ctx.__dict__, prev, ref.version, reader], default=str,
                                     ensure_ascii=False)   # a fake or another model never shares answers
                key = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()   # the saved cache holds no question text
                with self._lock:
                    hit = self._cache.get(key)
                    if hit:
                        self._cache.move_to_end(key)
                        step("cache")
                        return Result(hit[0], hit[1], False, cached=True, path="cache")
                used_model = False
                planned: Query | Clarify | None = None
                if action is not None:
                    path = "button"
                    step("understand", via="button")
                    u = understood_from_action(action, lang)
                else:
                    # "Why is Apple not in the ranking?": only companies outside Egypt are named. Say which market
                    # Dalil covers, before any reading (no Gemini request), never answer about another company.
                    foreign = foreign_companies(asked or "", lang)
                    if foreign and not ref.companies.spans(f" {normalise(asked or '')} ") \
                            and not ref.outside.scan(asked or "", ref.companies):
                        f = T.Fmt(lang)
                        total = len(ref.companies.refs)
                        step("understand", via="local")
                        return Result(T.check(T.foreign_only(lang, f, foreign, total), f), None, False, path="local")
                    # "Which company is best?": never choose; explain and offer three structured options.
                    # "why?", "and model B?": the last confirmed answer, when it is clear what changes.
                    follow = _follow_up(asked or "", prev, lang)
                    reading = ((Understood(intent="clarification_needed", language=lang), best_company(lang))
                               if L.asks_best(asked or "") else follow if follow else self._local(asked or "", ctx, ref))
                    if reading is not None:
                        path = "local"
                        u, planned = reading
                        step("understand", via="local")
                    else:
                        path = "gemini"
                        if self.provider is None or (self.gemini_gate is not None and not self.gemini_gate()):
                            return Result(self._unavailable(lang, ctx, ref), None, False, path=path)
                        payload = build_payload(asked or "", companies=[(c.ticker, c.name_en, c.name_ar)
                                                                           for c in ref.companies.refs.values()],
                                                first=ref.calendar.study_start.isoformat(),
                                                last=ref.calendar.study_end.isoformat(), context=_ctx_for_model(ctx),
                                                previous=prev)
                        used_model = True
                        step("understand", via="gemini")
                        before = getattr(self.provider, "requests", 0)
                        try:
                            raw = self.provider.understand(payload)
                        except ProviderUnavailable as e:
                            sent = getattr(self.provider, "requests", 0) - before
                            log.warning("dalil provider unavailable: %s", e)
                            return Result(self._unavailable(lang, ctx, ref), None, True, path=path, gemini_requests=sent)
                        sent = getattr(self.provider, "requests", 0) - before
                        try:
                            u = parse_understood(raw, asked or "")
                        except InvalidUnderstanding:
                            u = Understood(intent="clarification_needed", language=lang)
                        # The reader says another company is named and none of ours is: say we have no data on it
                        # and which market Dalil covers. Never a name from the reader; only the user's own capitals.
                        if u.other_company and not u.companies and u.intent not in NO_COMPANY_NEEDED \
                                and not ref.companies.spans(f" {normalise(asked or '')} ") \
                                and not ref.outside.scan(asked or "", ref.companies):
                            f = T.Fmt(lang)
                            words = unknown_tickers(asked or "", ref.companies, ref.outside)
                            a = T.outside_only(lang, f, words, len(ref.companies.refs), "not_supported", listed=False)
                            return Result(T.check(a, f), None, True, path=path, gemini_requests=sent)
                # Our own cross-check: "the least volatile company" is the ranking from the calmest up, never the
                # usual most-volatile list, whichever reader took it.
                if action is None and L.asks_least(asked or "") and u.order is None and not u.companies \
                        and u.intent in ("ranking", "clarification_needed"):
                    u, planned = u.model_copy(update={"intent": "ranking", "order": "least"}), None
                answer, query = self._answer(conn, u, ctx, ref, asked or "", planned=planned, step=step, conv=conv)
                if talk.lead:
                    lead, named = S.LEAD[talk.lead], S.LEAD_NAMED[talk.lead]
                    i = 1 if answer.language == "ar" else 0
                    answer = T.with_lead(answer, lead[i], named[i])
        except BadRequest:
            raise
        except Exception:   # database down, unexpected error: the fixed message, never details
            log.exception("dalil failed")
            return Result(T.unavailable(lang), None, False, path=path, gemini_requests=sent)
        # Fixed replies that rotate (unclear messages) are not cached, so the same one never comes back twice in a row.
        if answer.status in ("answer", "refused", "clarify", "not_found") and not (answer.talk or {}).get("id"):
            with self._lock:
                self._cache[key] = (answer, query)
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
                self._save_cache()
        return Result(answer, query, used_model, path=path, gemini_requests=sent)

    def _local(self, question: str, ctx: PageContext, ref: D.Reference) -> tuple[Understood, Query | Clarify] | None:
        """The local reading, kept only if planning it needs no question back (other than a stated fact)."""
        if not self.use_local or not question:
            return None
        reading = L.read(question, ref.companies, page_company=ctx.company)
        if reading.understood is None:
            return None
        planned = plan(reading.understood, ctx, ref.calendar, ref.companies, question)
        if isinstance(planned, Clarify) and planned.reason not in LOCAL_CLARIFY_OK:
            return None
        return reading.understood, planned

    def _unavailable(self, lang: str, ctx: PageContext, ref: D.Reference) -> T.Answer:
        """The fixed message, with buttons that work without Gemini."""
        model = ctx.model if ctx.model in ref.calendar.dates else "price"
        day = ctx.date if ctx.date in ref.calendar.dates[model] else ref.calendar.dates[model][-1]
        return T.unavailable(lang, T.fallback_buttons(lang, KEY_TO_LETTER[model], day))

    def _answer(self, conn, u: Understood, ctx: PageContext, ref: D.Reference, question: str,
                planned: Query | Clarify | None = None, step: Callable[..., None] = lambda *_a, **_k: None,
                conv: dict | None = None) -> tuple[T.Answer, dict | None]:
        f = T.Fmt(u.language)
        step("check")
        if planned is None:
            planned = plan(u, ctx, ref.calendar, ref.companies, question)
        study = (ref.calendar.study_start, ref.calendar.study_end)
        dropped = _dropped(question, ref)
        total = len(ref.companies.refs)
        if isinstance(planned, Clarify) and planned.reason == "intent" and not (dropped.outside or dropped.models):
            conv = conv or {"last": None, "unclear": 0}
            reply_id, text = S.unclear(u.language, conv["unclear"], conv["last"])
            return T.check(T.unclear(u.language, reply_id, text, [S.TOP5, S.LIST, S.MODELS]), f), None
        if isinstance(planned, Clarify):
            named = dropped.outside or (dropped.unknown if planned.reason == "company_unknown" else [])
            if named and planned.reason in ("company_unknown", "company") and u.intent != "compare_companies":
                return T.check(T.outside_only(u.language, f, named, total, u.intent, bool(dropped.outside)), f), None
            a = T.clarify(planned, f, study)
            return T.check(T.with_dropped(a, f, dropped.sentences(u.language, f, total, None),
                                          total if dropped.outside or dropped.foreign else None), f), None
        q = planned
        # A one-company question whose company is outside the prototype: never answer about the page's company.
        if (dropped.outside or dropped.unknown) and q.intent in ONE_COMPANY and "company" in q.from_context:
            named = dropped.outside or dropped.unknown
            return T.check(T.outside_only(q.language, f, named, total, q.intent, bool(dropped.outside)), f), q.action()
        if q.intent == "news" and q.period:
            span = next((p for p in ref.periods.get("price", [])
                         if p.key == ("final_test" if q.period == "unseen" else "development")), None)
            if span:
                q = Query(**{**q.__dict__, "date_from": span.first, "date": span.last})
        latest = ref.calendar.dates["price"][-1]
        try:
            step("data", via=q.intent)   # which answer is being prepared, for the interface's label
            a = T.with_related(self._render(conn, q, f, ref, latest), q)
            a = T.with_dropped(a, f, dropped.sentences(q.language, f, total, q), total if dropped.outside or dropped.foreign else None)
            step("verify")
            allowed = T.FIXED_TEXT + list(T.TOP_ZERO.values()) + ([TERMS[q.term][2], TERMS[q.term][3]] if q.intent == "glossary" and q.term else [])
            return T.check(a, f, tuple(allowed)), q.action()
        except (D.NotFound, T.Missing):
            return T.not_found(q.language, q.intent, T._understood(q, T.Fmt(q.language), ref.companies)), q.action()
        except T.CheckFailed as e:
            log.error("dalil check failed: %s", e)
            return T.not_found(q.language, q.intent), q.action()

    @staticmethod
    def _render(conn, q: Query, f: T.Fmt, ref: D.Reference, latest: dt.date) -> T.Answer:
        c = ref.companies
        one = q.companies[0].ticker if q.companies else None
        render = {
            "ranking": lambda: T.ranking(q, D.day(conn, q.model, q.date), f, c),
            "company_rank": lambda: T.company_rank(q, D.day(conn, q.model, q.date), f, c),
            "why_rank": lambda: T.why_rank(q, D.why(conn, q.model, q.date, one), f, c),
            "rank_change": lambda: T.rank_change(q, D.rank_change(conn, q.model, one, q.date, q.date_from), f, c),
            "predicted_vs_actual": lambda: T.predicted_vs_actual(q, D.day(conn, q.model, q.date), f, c),
            "compare_companies": lambda: T.compare_companies(q, D.day(conn, q.model, q.date), f, c),
            "compare_models": lambda: T.compare_models(q, D.model_scores(conn, "final_test"),
                                                       D.model_scores(conn, "development"), f, c),
            "news_help": lambda: T.news_help(q, D.news_help(conn), f, c),
            "company_summary": lambda: T.company_summary(q, D.company(conn, one), D.day(conn, q.model, q.date), f, c),
            "news": lambda: T.news(q, D.news(conn, one, q.date_from, q.date), f, c),
            "available_data": lambda: T.available_data(q, D.available(conn, ref), f, c),
            "company_list": lambda: T.company_list(q, c, f),
            "glossary": lambda: T.glossary(q, f, latest),
            "capabilities": lambda: T.capabilities(q, latest),
            "buy_sell_or_price_prediction": lambda: T.refusal(q, latest),
            "not_supported": lambda: T.refusal(q, latest),
        }.get(q.intent)
        if render is None:
            raise T.Missing(q.intent)
        return render()


@dataclass(frozen=True)
class Dropped:
    """Parts of a typed question that no reading could use: outside companies, unknown models, unusable dates."""

    outside: list[str]
    models: list[str]
    dates: list[dt.date]
    bad_date: bool
    # Ticker-like words that are no company at all (bug hunt B3). Named only where the page's company would
    # otherwise be answered instead; elsewhere an unknown word is left alone, never called a company.
    unknown: list[str] = field(default_factory=list)
    top_zero: bool = False
    foreign: list[str] = field(default_factory=list)   # well-known companies outside Egypt, by name

    def sentences(self, lang: str, f: T.Fmt, total: int, q: Query | None) -> list[str]:
        out = []
        if self.outside:
            out.append(T.outside_sentence(lang, f, self.outside, total))
        if self.foreign:
            out.append(T.foreign_sentence(lang, f, self.foreign, total))
        if self.models:
            out.append(T.model_sentence(lang, f, self.models))
        if q is not None and self.dates:
            unused = [d for d in self.dates if d not in (q.date, q.date_from)]
            if unused:
                out.append(T.date_sentence(lang, f, unused))
        if self.bad_date:
            out.append(T.BAD_DATE[lang])
        if self.top_zero and q is not None and q.intent == "ranking" and not q.top_n:
            out.append(T.TOP_ZERO[lang])   # bug hunt B11: never turned into the top 5 silently
        return out


_TOP_ZERO = re.compile(r"\btop\s*0+(?!\s*[.,]?\d)|(?:أعلى|اعلى|أكثر|اكثر|أول|اول)\s*[0٠]+(?![\d٠-٩])", re.IGNORECASE)


def _dropped(question: str, ref: D.Reference) -> Dropped:
    if not question:
        return Dropped([], [], [], False)
    dates, bad = L.written_dates(question)
    return Dropped(ref.outside.scan(question, ref.companies), L.unknown_models(question), dates, bad,
                   unknown_tickers(question, ref.companies, ref.outside), bool(_TOP_ZERO.search(question)),
                   foreign_companies(question, L.detect_language(question)))


def _conversation(raw: dict | None) -> dict:
    """The browser's memory of this chat, validated: the last fixed reply's id and the unclear streak."""
    raw = raw if isinstance(raw, dict) else {}
    last = raw.get("last")
    last = last if isinstance(last, str) and re.fullmatch(r"[a-z_]{2,20}\.(?:\d|guide)", last) else None
    streak = raw.get("unclear")
    streak = streak if isinstance(streak, int) and not isinstance(streak, bool) and 0 <= streak <= 20 else 0
    return {"last": last, "unclear": streak}


_WHY = re.compile(r"^(?:and |so |but |ok |okay )?(?:why|how come|why is that|why so)[\s?!.]*$"
                  r"|^(?:طب |طيب |و|طب و)?(?:ليه|لماذا|ليش|لماذا ذلك|ليه كده|ليه كدا)[\s?!.؟]*$", re.IGNORECASE)
_OTHER = re.compile(r"^(?:and |what about |how about )?(?:the )?other (?:one|model|ones)[\s?!.]*$"
                    r"|^(?:طب |طيب )?(?:و)?(?:ال)?(?:تاني|ثاني|تانى|ثانى|اخر|آخر|نموذج التاني|نموذج الثاني|النموذج التاني"
                    r"|النموذج الثاني|النموذج الآخر|النموذج الاخر)[\s?!.؟]*$", re.IGNORECASE)
_SWITCH = re.compile(r"^(?:and |what about |how about |same for |now |and for |for )?(?:model |the model )?([A-Da-d])"
                     r"[\s?!.]*$|^(?:طب |طيب )?(?:و|وماذا عن |طب و|طيب و|وايه عن )\s*(?:ال)?(?:نموذج|موديل)?\s*([A-Da-d])"
                     r"[\s?!.؟]*$", re.IGNORECASE)


def _follow_up(text: str, prev: dict | None, lang: str) -> tuple[Understood, Clarify | None] | None:
    """A short follow-up read against the last confirmed answer: "why?", "and model B?", "the other one?".
    Only when it is clear what changes; otherwise one specific question back, or the normal reading."""
    if not prev:
        return None
    t = text.strip()
    base = {k: v for k, v in prev.items() if v not in (None, "", []) and k in ACTION_KEYS}
    base["language"] = lang
    intent = prev.get("intent")
    if _WHY.match(t):
        companies = prev.get("companies") or []
        if intent in ("ranking", "company_rank", "rank_change", "company_summary", "predicted_vs_actual") \
                and len(companies) <= 1:
            fields = {k: v for k, v in base.items() if k in ("language", "model", "date", "companies")}
            fields["companies"] = tuple(companies)
            return Understood(intent="why_rank", **fields), None
        return None
    m = _SWITCH.match(t)
    letter = (m.group(1) or m.group(2)) if m else None
    if letter and intent in NEEDS_MODEL | {"compare_companies"}:
        fields = {**base, "model": letter.upper()}
        fields["companies"] = tuple(fields.get("companies") or ())
        return Understood(**fields), None
    if _OTHER.match(t) and intent in NEEDS_MODEL and prev.get("model"):
        others = [x for x in "ABCD" if x != prev["model"]]
        opts = tuple(Option(f"Model {x}", f"النموذج {x}", {**base, "model": x}) for x in others)
        return Understood(intent="clarification_needed", language=lang), Clarify(lang, "model", opts)
    return None


def _ctx_for_model(ctx: PageContext) -> dict:
    """The page context as the model may see it: page path, model letter, date, ticker. Nothing about the user."""
    letter = next((k for k, v in LETTER_TO_KEY.items() if v == ctx.model), None)
    return {"page": ctx.page, "model": letter, "date": ctx.date.isoformat() if ctx.date else None,
            "company": ctx.company}
