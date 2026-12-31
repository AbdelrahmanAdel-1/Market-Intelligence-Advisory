"""Dalil's flow: understand (Gemini, or a button's structured action) > validate > resolve > read data > template > check.

Gemini's reply is parsed into `Understood` and never shown: the only text the user sees comes from templates.py,
filled with values from data.py. Any failure ends in a fixed message.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from pydantic import ValidationError

from egx_mi.assistant import data as D
from egx_mi.assistant import templates as T
from egx_mi.assistant.glossary import TERMS
from egx_mi.assistant.plan import Clarify, PageContext, Query, plan
from egx_mi.assistant.provider import Provider, ProviderUnavailable, build_payload
from egx_mi.assistant.resolve import LETTER_TO_KEY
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
ACTION_KEYS = {"intent", "language", "model", "date", "date_from", "companies", "top_n", "term", "period"}
REFERENCE_TTL_S = 300.0


class BadRequest(Exception):
    """The structured part of a request (action, context, previous) is not valid."""


@dataclass
class Result:
    answer: T.Answer
    query: dict | None        # the validated query, sent back by the client as "previous" for a follow-up question
    used_model: bool          # whether Gemini was called
    cached: bool = False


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


class Engine:
    def __init__(self, provider: Provider | None, connect: Callable[[], AbstractContextManager],
                 cache_size: int = 256):
        self.provider = provider
        self.connect = connect
        self._ref: tuple[float, D.Reference] | None = None
        self._cache: OrderedDict[str, tuple[T.Answer, dict | None]] = OrderedDict()
        self._cache_size = cache_size
        self._lock = threading.Lock()

    # ── reference data (companies, prediction days), refreshed every few minutes ──
    def reference(self, conn) -> D.Reference:
        now = time.monotonic()
        if self._ref is None or now - self._ref[0] > REFERENCE_TTL_S:
            self._ref = (now, D.reference(conn))
        return self._ref[1]

    def ask(self, *, question: str | None = None, action: dict | None = None, context: dict | None = None,
            previous: dict | None = None) -> Result:
        lang = detect_language(question) if question else (action or {}).get("language", "en")
        if lang not in ("en", "ar"):
            raise BadRequest("language")
        try:
            with self.connect() as conn:
                ref = self.reference(conn)
                ctx = page_context(context, set(ref.companies.refs))
                prev = understood_from_action(previous, lang).model_dump(mode="json") if previous else None
                key = json.dumps([question, action, ctx.__dict__, prev, ref.version], default=str, ensure_ascii=False)
                with self._lock:
                    hit = self._cache.get(key)
                    if hit:
                        self._cache.move_to_end(key)
                        return Result(hit[0], hit[1], False, cached=True)
                used_model = False
                if action is not None:
                    u = understood_from_action(action, lang)
                else:
                    if self.provider is None:
                        return Result(T.unavailable(lang), None, False)
                    payload = build_payload(question or "", companies=[(c.ticker, c.name_en, c.name_ar)
                                                                       for c in ref.companies.refs.values()],
                                            first=ref.calendar.study_start.isoformat(),
                                            last=ref.calendar.study_end.isoformat(), context=_ctx_for_model(ctx),
                                            previous=prev)
                    used_model = True
                    try:
                        raw = self.provider.understand(payload)
                    except ProviderUnavailable as e:
                        log.warning("dalil provider unavailable: %s", e)
                        return Result(T.unavailable(lang), None, True)
                    try:
                        u = parse_understood(raw, question or "")
                    except InvalidUnderstanding:
                        u = Understood(intent="clarification_needed", language=lang)
                answer, query = self._answer(conn, u, ctx, ref, question or "")
        except BadRequest:
            raise
        except Exception:   # database down, unexpected error: the fixed message, never details
            log.exception("dalil failed")
            return Result(T.unavailable(lang), None, False)
        if answer.status in ("answer", "refused", "clarify", "not_found"):
            with self._lock:
                self._cache[key] = (answer, query)
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
        return Result(answer, query, used_model)

    def _answer(self, conn, u: Understood, ctx: PageContext, ref: D.Reference, question: str
                ) -> tuple[T.Answer, dict | None]:
        f = T.Fmt(u.language)
        planned = plan(u, ctx, ref.calendar, ref.companies, question)
        study = (ref.calendar.study_start, ref.calendar.study_end)
        if isinstance(planned, Clarify):
            return T.check(T.clarify(planned, f, study), f), None
        q = planned
        if q.intent == "news" and q.period:
            span = next((p for p in ref.periods.get("price", [])
                         if p.key == ("final_test" if q.period == "unseen" else "development")), None)
            if span:
                q = Query(**{**q.__dict__, "date_from": span.first, "date": span.last})
        latest = ref.calendar.dates["price"][-1]
        try:
            a = self._render(conn, q, f, ref, latest)
            allowed = T.FIXED_TEXT + ([TERMS[q.term][2], TERMS[q.term][3]] if q.intent == "glossary" and q.term else [])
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
            "glossary": lambda: T.glossary(q, f, latest),
            "capabilities": lambda: T.capabilities(q, latest),
            "buy_sell_or_price_prediction": lambda: T.refusal(q, latest),
            "not_supported": lambda: T.refusal(q, latest),
        }.get(q.intent)
        if render is None:
            raise T.Missing(q.intent)
        return render()


def _ctx_for_model(ctx: PageContext) -> dict:
    """The page context as the model may see it: page path, model letter, date, ticker. Nothing about the user."""
    letter = next((k for k, v in LETTER_TO_KEY.items() if v == ctx.model), None)
    return {"page": ctx.page, "model": letter, "date": ctx.date.isoformat() if ctx.date else None,
            "company": ctx.company}
