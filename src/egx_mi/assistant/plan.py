"""From a validated reading to a fully resolved query, or a question back with buttons. Never a guess.

- Model or date missing from the question: the page context is used, and the answer says so. No context: ask.
- A date the model has no prediction for: say so and offer the nearest prediction days. Never switch silently.
- A company that is unclear: ask with buttons. Unknown: say it is not in our data.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from egx_mi.assistant.glossary import TERMS
from egx_mi.assistant.resolve import (
    KEY_TO_LETTER,
    LETTER_TO_KEY,
    Companies,
    CompanyRef,
    match_date,
)
from egx_mi.assistant.schema import Understood

NEEDS_MODEL = {"ranking", "company_rank", "why_rank", "rank_change", "predicted_vs_actual", "compare_companies",
               "company_summary"}
NEEDS_DATE = NEEDS_MODEL
ONE_COMPANY = {"company_rank", "why_rank", "rank_change", "company_summary"}
OPTIONAL_COMPANY = {"predicted_vs_actual", "news"}
COMMON_TERMS = ("volatility_ranking", "volatility_group", "ndcg3", "naive_baseline", "unseen_test", "early_research")
CHANGE_GAP = 5  # prediction sessions between the two dates, as on the Explainability page


@dataclass(frozen=True)
class Calendar:
    """Each model's prediction days (from /v1/models) and the study window."""

    dates: dict[str, list[dt.date]]   # model key -> sorted prediction days
    study_start: dt.date
    study_end: dt.date


@dataclass(frozen=True)
class PageContext:
    page: str | None = None
    model: str | None = None          # model key
    date: dt.date | None = None
    date_is_default: bool = False     # the page shows the model's latest day because no date is chosen
    company: str | None = None        # ticker


@dataclass(frozen=True)
class Query:
    intent: str
    language: str
    model: str | None = None
    date: dt.date | None = None
    date_from: dt.date | None = None
    companies: tuple[CompanyRef, ...] = ()
    top_n: int | None = None
    term: str | None = None
    period: str | None = None
    unsupported_part: str | None = None
    order: str | None = None   # "least": ranking from the least volatile up
    from_context: frozenset[str] = frozenset()   # "model", "date", "company": taken from the page, shown as such

    def action(self) -> dict:
        """The same query as a structured action (for follow-up and clarification buttons)."""
        return {
            "intent": self.intent, "language": self.language,
            "model": KEY_TO_LETTER.get(self.model) if self.model else None,
            "date": self.date.isoformat() if self.date else None,
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "companies": [c.ticker for c in self.companies], "top_n": self.top_n, "term": self.term,
            "period": self.period, "order": self.order,
        }


@dataclass(frozen=True)
class Option:
    """A button: our own label and a structured action. Never model text."""

    label_en: str
    label_ar: str
    action: dict


@dataclass(frozen=True)
class Clarify:
    language: str
    reason: str   # "intent" | "model" | "date" | "date_unavailable" | "company" | "company_unknown" | "companies_count" | "no_earlier"
    options: tuple[Option, ...] = ()
    model: str | None = None
    asked_date: dt.date | None = None
    detail: dict = field(default_factory=dict)


def _fmt(d: dt.date) -> str:
    return f"{d.day} {d.strftime('%b')} {d.year}"


def plan(u: Understood, ctx: PageContext, cal: Calendar, companies: Companies, question: str) -> Query | Clarify:
    lang = u.language
    if u.intent in ("buy_sell_or_price_prediction", "not_supported", "capabilities", "glossary", "compare_models",
                    "news_help", "available_data", "clarification_needed", "company_list"):
        if u.intent == "clarification_needed":
            return Clarify(lang, "intent")
        if u.intent == "glossary" and u.term is None:   # which term? ask, never guess
            return Clarify(lang, "term", tuple(
                Option(TERMS[k][0], TERMS[k][1], {"intent": "glossary", "language": lang, "term": k})
                for k in COMMON_TERMS))
        return Query(u.intent, lang, term=u.term, period=u.period, unsupported_part=u.unsupported_part)

    used: set[str] = set()
    base = {"intent": u.intent, "language": lang, "top_n": u.top_n, "term": u.term, "period": u.period,
            "unsupported_part": u.unsupported_part, "order": u.order}

    # ── companies ──
    picked: list[CompanyRef] = []
    for mention in u.companies:
        m = companies.match(mention)
        if m.company:
            if m.company not in picked:
                picked.append(m.company)
        elif m.candidates:
            return Clarify(lang, "company", tuple(_with_company(u, ctx, c, picked) for c in m.candidates[:4]))
        else:
            return Clarify(lang, "company_unknown", detail={"total": len(companies.refs)})
    for c in companies.scan(question):  # our own cross-check: names written word for word
        if c not in picked and len(picked) < 3:
            picked.append(c)
    need_company = u.intent in ONE_COMPANY or u.intent == "compare_companies"
    if need_company and not picked and ctx.company and ctx.company in companies.refs:
        picked.append(companies.refs[ctx.company])
        used.add("company")
    if u.intent in ONE_COMPANY and not picked:
        return Clarify(lang, "company", tuple(_with_company(u, ctx, c, []) for c in companies.refs.values()))
    if u.intent in ONE_COMPANY and len(picked) > 1:
        return Clarify(lang, "company", tuple(_with_company(u, ctx, c, []) for c in picked))
    if u.intent == "compare_companies" and len(picked) < 2:
        others = [c for c in companies.refs.values() if c not in picked]
        return Clarify(lang, "companies_count", tuple(_with_company(u, ctx, c, picked) for c in others))

    if u.intent == "news":
        return _news_query(u, ctx, cal, picked, base, used)

    # ── model ──
    model = LETTER_TO_KEY.get(u.model) if u.model else None
    if model is None and ctx.model in cal.dates:
        model, _ = ctx.model, used.add("model")
    if model is None:
        return Clarify(lang, "model", tuple(Option(f"Model {L}", f"النموذج {L}", {**_action(u, picked), "model": L})
                                            for L in "ABCD"))
    valid = cal.dates[model]

    # ── date ──
    date = u.date
    if date is None and u.date_keyword == "latest":
        date = valid[-1]
    elif date is None and u.date_keyword == "first":
        date = valid[0]
    elif date is None and ctx.date_is_default and ctx.date is None:
        date, _ = valid[-1], used.add("date")
    elif date is None and ctx.date is not None:
        date, _ = ctx.date, used.add("date")
    if date is None:
        base = {**_action(u, picked), "model": KEY_TO_LETTER[model]}
        return Clarify(lang, "date", (
            Option(f"Latest day ({_fmt(valid[-1])})", f"آخر يوم ({_fmt(valid[-1])})", {**base, "date": valid[-1].isoformat()}),
            Option(f"First day ({_fmt(valid[0])})", f"أول يوم ({_fmt(valid[0])})", {**base, "date": valid[0].isoformat()}),
        ), model=model)
    hit = match_date(date, valid)
    if hit.date is None:
        return Clarify(lang, "date_unavailable", tuple(
            Option(_fmt(d), _fmt(d), {**_action(u, picked), "model": KEY_TO_LETTER[model], "date": d.isoformat()})
            for d in hit.nearest), model=model, asked_date=date)

    date_from = None
    if u.intent == "rank_change":
        i = valid.index(date)
        if u.date_from is not None:
            earlier = [d for d in valid if d < date]
            near = match_date(u.date_from, earlier)
            if near.date is None:
                if not earlier:
                    return Clarify(lang, "no_earlier", model=model, asked_date=date)
                return Clarify(lang, "date_unavailable", tuple(
                    Option(_fmt(d), _fmt(d), {**_action(u, picked), "model": KEY_TO_LETTER[model],
                                              "date": date.isoformat(), "date_from": d.isoformat()})
                    for d in near.nearest), model=model, asked_date=u.date_from)
            date_from = near.date
        elif i == 0:
            return Clarify(lang, "no_earlier", model=model, asked_date=date)
        else:
            date_from = valid[max(0, i - CHANGE_GAP)]

    return Query(**base, model=model, date=date, date_from=date_from, companies=tuple(picked),
                 from_context=frozenset(used))


def _news_query(u: Understood, ctx: PageContext, cal: Calendar, picked: list[CompanyRef], base: dict,
                used: set[str]) -> Query | Clarify:
    lo, hi = u.date_from, u.date
    if lo and hi and lo > hi:
        lo, hi = hi, lo
    if hi is not None and lo is None:
        lo = hi  # a single day
    for d in (lo, hi):
        if d is not None and not (cal.study_start <= d <= cal.study_end):
            return Clarify(u.language, "date_unavailable", (), asked_date=d,
                           detail={"first": cal.study_start, "last": cal.study_end})
    if not picked and lo is None and ctx.company:
        pass  # a news question without company or period: the latest study-period headlines, not the page company
    return Query(**base, date=hi, date_from=lo, companies=tuple(picked[:1]), from_context=frozenset(used))


def _action(u: Understood, picked: list[CompanyRef]) -> dict:
    return {"intent": u.intent, "language": u.language, "model": u.model,
            "date": u.date.isoformat() if u.date else None,
            "date_from": u.date_from.isoformat() if u.date_from else None,
            "companies": [c.ticker for c in picked], "top_n": u.top_n, "term": u.term, "period": u.period,
            "order": u.order}


def _with_company(u: Understood, ctx: PageContext, c: CompanyRef, picked: list[CompanyRef]) -> Option:
    tickers = [p.ticker for p in picked if p.ticker != c.ticker] + [c.ticker]
    return Option(f"{c.ticker} · {c.name_en}", f"{c.ticker} · {c.name_ar or c.name_en}",
                  {**_action(u, []), "companies": tickers[-3:]})
