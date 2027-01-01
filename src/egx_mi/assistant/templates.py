"""Fixed English and Arabic templates. Every value comes from a data function and is formatted here, as on the linked page.

No template receives model text. A required value that is missing raises Missing, and the caller shows the fixed
"not found" message instead: never a partial sentence. Numbers follow dashboard/lib/format.ts: en-US grouping,
the real minus sign, "+" only when signed, half away from zero on the exact value.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

from egx_mi.assistant import data as D
from egx_mi.assistant.glossary import TERMS
from egx_mi.assistant.plan import Clarify, Query
from egx_mi.assistant.resolve import KEY_TO_LETTER, KEY_TO_PARAM, Companies

# ── fixed messages (wording given in the task) ────────────────────────────────────────────────────────────
NOT_FOUND = {"en": "I can't find this in our data.", "ar": "لا أجد هذه المعلومة في بياناتنا."}
NOT_SUPPORTED = {"en": "I can only answer questions about the stocks in this app: their volatility rankings, news and model results.",
                 "ar": "يمكنني الإجابة فقط عن الأسئلة المتعلقة بالأسهم في هذا التطبيق: ترتيب التذبذب والأخبار ونتائج النماذج."}
ADVICE = {"en": "I don't give buy or sell advice or predict prices. I can show you the volatility ranking.",
          "ar": "لا أقدم نصائح بالشراء أو البيع ولا أتوقع الأسعار، ويمكنني عرض ترتيب الشركات حسب التذبذب."}
UNAVAILABLE = {"en": "Dalil is unavailable right now. The rest of the dashboard still works.",
               "ar": "دليل غير متاح حاليًا، وباقي لوحة المعلومات يعمل بشكل طبيعي."}

STUDY = {"en": "Historical study, Aug 2021 to Jul 2022.", "ar": "دراسة تاريخية، من أغسطس 2021 إلى يوليو 2022."}
UNSEEN_NOTE = {"en": "42 test days contain only about 2 independent 20-session windows, so treat these intervals as approximate.",
               "ar": "تضم أيام الاختبار، وعددها 42 يومًا، نحو نافذتين مستقلتين فقط من 20 جلسة، لذا تُعامل هذه النطاقات على أنها تقريبية."}
NO_EVIDENCE = {"en": "No evidence of improvement in this test period.", "ar": "لا يوجد دليل على تحسن في فترة الاختبار هذه."}
SOME_EVIDENCE = {"en": "Some evidence of improvement in this test period.", "ar": "يوجد بعض الدليل على تحسن في فترة الاختبار هذه."}
WHY_NOTE = {"en": "This explains why the model gave this rank, not why the real stock moved.",
            "ar": "هذا يشرح سبب الترتيب الذي أعطاه النموذج، وليس سبب حركة السهم الفعلية."}
OUTCOME_UNKNOWN = {"en": "The actual rank is not known yet: the 20 sessions after this day run past the end of the data.",
                   "ar": "الترتيب الفعلي غير معروف بعد: الجلسات العشرين بعد هذا اليوم تتجاوز نهاية البيانات."}
NOT_ADVICE = {"en": "This is not investment advice.", "ar": "هذا ليس نصيحة استثمارية."}
NEWS_AS_STORED = {"en": "Headlines and excerpts are shown as stored, not summarised or translated.",
                  "ar": "تظهر العناوين والمقتطفات كما خُزنت، دون تلخيص أو ترجمة."}
PART_SKIPPED = {
    "advice": {"en": "I left out the part that asks for buy or sell advice: I don't give advice.",
               "ar": "لم أُجب عن الجزء الخاص بنصيحة الشراء أو البيع: لا أقدم نصائح."},
    "price_prediction": {"en": "I left out the part that asks for a price prediction: I don't predict prices.",
                         "ar": "لم أُجب عن الجزء الخاص بتوقع السعر: لا أتوقع الأسعار."},
    "outside_app": {"en": "I left out the part about something outside this app's data.",
                    "ar": "لم أُجب عن الجزء الخاص بأمر خارج بيانات هذا التطبيق."},
    "code_or_changes": {"en": "I left out the part that asks to run code or change data: I can only read results.",
                        "ar": "لم أُجب عن الجزء الخاص بتشغيل أكواد أو تغيير البيانات: يمكنني قراءة النتائج فقط."},
}

MODEL_LABEL = {
    "price": ("Price", "السعر"), "sentiment": ("Price + news tone", "السعر + نبرة الأخبار"),
    "analysis": ("Price + news events", "السعر + أحداث الأخبار"), "newsOnly": ("News only", "الأخبار فقط"),
}
EARLY = {"sentiment", "analysis", "newsOnly"}
GROUP = {"red": ("High", "مرتفع"), "yellow": ("Medium", "متوسط"), "green": ("Low", "منخفض")}
FACTOR_AR = {
    "usual": "التذبذب طويل المدى", "recent": "التذبذب قصير المدى (أسبوع)", "month": "التذبذب متوسط المدى (شهر)",
    "trading": "نشاط التداول", "news": "نبرة الأخبار", "events": "أحداث الأخبار",
}
FEATURE_AR = {
    "range_60": "المدى اليومي بين أعلى وأدنى سعر، 60 جلسة", "vol_60": "التذبذب اليومي، 60 جلسة",
    "vol_all_history": "التذبذب اليومي، كامل التاريخ", "vol_5": "التذبذب اليومي، 5 جلسات",
    "range_5": "المدى اليومي بين أعلى وأدنى سعر، 5 جلسات", "vol_20": "التذبذب اليومي، 20 جلسة",
    "vol_10": "التذبذب اليومي، 10 جلسات", "range_20": "المدى اليومي بين أعلى وأدنى سعر، 20 جلسة",
    "downside_20": "تذبذب الهبوط، 20 جلسة", "largest_move_20": "أكبر حركة في يوم واحد، 20 جلسة",
    "traded_value_20": "متوسط قيمة التداول اليومية، 20 جلسة", "net_sentiment": "صافي النبرة",
    "negative_sentiment": "احتمال النبرة السلبية", "news_intensity": "عدد المقالات",
    "sentiment_dispersion": "اختلاف النبرة بين المقالات", "sentiment_trend": "النبرة مقارنة بآخر 5 جلسات",
    "sentiment_shock": "مفاجأة النبرة (20 جلسة)", "events_20": "الأحداث الإخبارية، 20 جلسة",
    "pending_events_20": "الأحداث المعلقة، 20 جلسة", "risk_signals_20": "الأحداث السلبية القوية، 20 جلسة",
    "event_tone_20": "نبرة الأحداث، 20 جلسة",
}
PERIOD = {"final_test": ("Unseen test", "الاختبار غير المرئي"), "development": ("Development", "فترة التطوير")}
MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
             "ديسمبر"]
MINUS, DASH = "\u2212", "—"
LRI, PDI, RLM = "\u2066", "\u2069", "\u200f"   # keep a number left-to-right inside Arabic text

# Pages a source link may point to. Every link is built here from typed values, never from model text.
PAGES = ("/", "/risk-ranking", "/risk-ranking/heatmap", "/explainability", "/model-comparison", "/companies",
         "/companies/compare", "/news", "/data-universe", "/news-analysis", "/nlp-quality")
DEFAULT_TOP = 5


class Missing(Exception):
    """A value a template needs is missing: show "not found", never a partial sentence."""


# ── answer shape ──────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Source:
    label: str
    href: str


@dataclass
class Button:
    label: str
    action: dict


@dataclass
class Story:
    """One stored article, shown exactly as stored."""

    date: str
    source: str
    title: str
    excerpt: str
    url: str


@dataclass
class Answer:
    status: str             # answer | not_found | refused | clarify | unavailable
    language: str
    intent: str
    text: str               # the direct answer
    understood: list[str] = field(default_factory=list)   # what Dalil understood (model, date, company), in words
    points: list[str] = field(default_factory=list)       # short reasons
    table: dict | None = None                             # {"head": [...], "rows": [[...]]}
    stories: list[Story] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    buttons: list[Button] = field(default_factory=list)   # follow-ups or clarification options
    mascot: str = "idle"    # happy only for an answer with data
    # Structured copy of numbers already in the answer, for the interface's cards (bars, lists). Display strings come
    # from the same formatter and pass the same check; raw numbers are only bar lengths, never shown as text.
    visual: dict | None = None
    # Small talk and greetings: {"id": reply id (never repeated twice in a row), "named": the same text with
    # "{name}" for the browser to fill in with the user's first name, at most once}. The name never reaches the API.
    talk: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Answer:
        """An answer this code produced earlier (the saved cache), rebuilt with its typed parts."""
        return cls(**{**d, "stories": [Story(**x) for x in d.get("stories", [])],
                      "sources": [Source(**x) for x in d.get("sources", [])],
                      "buttons": [Button(**x) for x in d.get("buttons", [])]})


# ── formatting (mirrors dashboard/lib/format.ts) ──────────────────────────────────────────────────────────
class Fmt:
    """Formats typed values and remembers every string it produced, so the check can prove where each number came from."""

    def __init__(self, lang: str):
        self.lang = lang
        self.values: set[str] = set()
        self.safe: set[str] = set()   # fixed vocabulary (measure names, company names) that may contain digits

    def _out(self, s: str, isolate: bool = True) -> str:
        self.values.add(s)
        return f"{LRI}{s}{PDI}" if self.lang == "ar" and isolate else s

    def label(self, s: str) -> str:
        self.safe.add(s)
        return s

    @staticmethod
    def fixed(x: float, digits: int, signed: bool) -> str:
        q = Decimal(abs(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        s = f"{q:,.{digits}f}"
        zero = q == 0
        if x < 0 and not zero:
            return MINUS + s
        return "+" + s if signed and not zero else s

    def pct(self, x: float | None, digits: int = 1, signed: bool = False) -> str:
        if x is None:
            raise Missing("pct")
        return self._out(self.fixed(x * 100, digits, signed) + "%")

    def num(self, x: float | None, digits: int = 2, signed: bool = False) -> str:
        if x is None:
            raise Missing("num")
        return self._out(self.fixed(x, digits, signed))

    def int(self, x: float | None) -> str:
        if x is None:
            raise Missing("int")
        return self._out(f"{round(x):,}")

    def egp(self, x: float | None, digits: int = 2) -> str:
        if x is None:
            raise Missing("egp")
        return self._out("EGP " + self.fixed(x, digits, False))

    def pts(self, x: float | None, signed: bool = True) -> str:
        """Score units x100, 1 decimal: "points" on the Explainability page."""
        if x is None:
            raise Missing("pts")
        return self._out(self.fixed(x * 100, 1, signed))

    def date(self, d: dt.date | None) -> str:
        if d is None:
            raise Missing("date")
        month = (MONTHS_AR if self.lang == "ar" else MONTHS_EN)[d.month - 1]
        out = self._out(f"{d.day} {month} {d.year}", isolate=False)  # Arabic dates read right to left
        return out + RLM if self.lang == "ar" else out   # so punctuation after the date stays with the Arabic text

    def measure(self, unit: str, v: float | None) -> str:
        """A measure in its own unit, as on Explainability; a missing news value is a dash, never zero."""
        if v is None:
            return DASH
        if unit == "egp":   # as on Explainability: EGP 43.6m / EGP 910k
            big = v >= 1e6
            return self._out("EGP " + self.fixed(v / (1e6 if big else 1e3), 1 if big else 0, False) + ("m" if big else "k"))
        if unit == "count":
            return self.int(v)
        if unit == "num":
            return self.num(v, 2, True)
        return self.pct(v)


def t(lang: str, en: str, ar: str) -> str:
    return ar if lang == "ar" else en


def tickers_ar(lang: str, tickers: list[str]) -> str:
    """Tickers in an Arabic sentence: each one isolated left to right, joined with Arabic commas, in order."""
    if lang != "ar":
        return ", ".join(tickers)
    return "، ".join(f"{LRI}{x}{PDI}" for x in tickers)


def model_name(lang: str, key: str) -> str:
    en, ar = MODEL_LABEL[key]
    return t(lang, f"Model {KEY_TO_LETTER[key]} ({en})", f"النموذج {KEY_TO_LETTER[key]} ({ar})")


def company_name(lang: str, companies: Companies, ticker: str) -> str:
    ref = companies.refs.get(ticker)
    if ref is None:
        raise Missing(ticker)
    name = (ref.name_ar or ref.name_en) if lang == "ar" else ref.name_en
    return f"{ticker} · {name}" if name else ticker  # names hold no digits; checked by the number check


def href(path: str, model: str | None = None, date: dt.date | None = None, company: str | None = None,
         extra: dict | None = None, anchor: str = "") -> str:
    if path not in PAGES and not (path.startswith("/companies/") and re.fullmatch(r"/companies/[A-Z]{3,5}", path)):
        raise ValueError(f"unknown page {path}")
    q: dict[str, str] = {}
    if model and KEY_TO_PARAM.get(model):
        q["model"] = KEY_TO_PARAM[model]
    if date:
        q["date"] = date.isoformat()
    if company:
        q["company"] = company
    q.update(extra or {})
    return path + (f"?{urlencode(q, safe=',')}" if q else "") + (f"#{anchor}" if anchor else "")


def _understood(q: Query, f: Fmt, companies: Companies) -> list[str]:
    lang, out = q.language, []
    page = t(lang, " (from this page)", " (من هذه الصفحة)")
    if q.model:
        out.append(model_name(lang, q.model) + (page if "model" in q.from_context else ""))
    if q.date_from and q.intent == "rank_change":
        out.append(t(lang, "From ", "من ") + f.date(q.date_from) + t(lang, " to ", " إلى ") + f.date(q.date))
    elif q.date:
        out.append(f.date(q.date) + (page if "date" in q.from_context else ""))
    for c in q.companies:
        out.append(company_name(lang, companies, c.ticker) + (page if "company" in q.from_context else ""))
    if q.order == "least":
        out.append(t(lang, "Least volatile first", "الأقل تذبذبًا أولًا"))
    return out


def _notes(q: Query, *extra: dict) -> list[str]:
    lang = q.language
    notes = [n[lang] for n in extra]
    if q.model in EARLY:
        notes.append(t(lang, f"Model {KEY_TO_LETTER[q.model]} is early research.",
                       f"النموذج {KEY_TO_LETTER[q.model]} بحث أولي."))
    if q.unsupported_part:
        notes.append(PART_SKIPPED[q.unsupported_part][lang])
    notes.append(STUDY[lang])
    return notes


def _act(q: Query, intent: str, **kw) -> dict:
    a = q.action()
    a.update({"intent": intent, "top_n": None, "term": None, "period": None, "date_from": None})
    a.update(kw)
    return a


def _btn(lang: str, en: str, ar: str, action: dict) -> Button:
    return Button(t(lang, en, ar), action)


def _plain_name(lang: str, companies: Companies, ticker: str) -> str | None:
    """The company's name without its ticker (the card shows the ticker separately)."""
    ref = companies.refs.get(ticker)
    if ref is None:
        raise Missing(ticker)
    return (ref.name_ar or ref.name_en) if lang == "ar" else ref.name_en


def _strings(x) -> list[str]:
    """Every string inside a visual (numbers for bar lengths are not shown as text)."""
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, (list, tuple)):
        return [s for v in x for s in _strings(v)]
    return []


def _group(lang: str, light: str) -> str:
    en, ar = GROUP[light]
    return t(lang, en, ar)


def _rank_of(lang: str, f: Fmt, rank: int, total: int) -> str:
    return f.int(rank) + t(lang, " of ", " من ") + f.int(total)


# ── one template per intent ───────────────────────────────────────────────────────────────────────────────
def ranking(q: Query, day: D.Day, f: Fmt, companies: Companies) -> Answer:
    lang, n = q.language, min(q.top_n or DEFAULT_TOP, day.total)
    least = q.order == "least"
    rows = list(reversed(day.rows))[:n] if least else day.rows[:n]
    if not rows:
        raise Missing("rows")
    head = [t(lang, "Rank", "الترتيب"), t(lang, "Company", "الشركة"), t(lang, "Group", "المجموعة"),
            t(lang, "Daily volatility", "التذبذب اليومي")]
    body = [[f.int(r.rank), company_name(lang, companies, r.ticker), _group(lang, r.light),
             DASH if r.daily_volatility is None else "±" + f.pct(r.daily_volatility)] for r in rows]
    if least:
        text = t(lang, f"{model_name(lang, q.model)}: the {f.int(n)} companies expected to move the least on "
                       f"{f.date(day.date)}: {', '.join(r.ticker for r in rows)}.",
                 f"الشركات الـ{f.int(n)} الأقل في التذبذب المتوقع حسب {model_name(lang, q.model)} يوم "
                 f"{f.date(day.date)}: {tickers_ar(lang, [r.ticker for r in rows])}.")
    else:
        text = t(lang, f"{model_name(lang, q.model)} top {f.int(n)} for expected volatility on {f.date(day.date)}: "
                       f"{', '.join(r.ticker for r in rows)}.",
                 f"أعلى {f.int(n)} شركات في التذبذب المتوقع حسب {model_name(lang, q.model)} يوم {f.date(day.date)}: "
                 f"{tickers_ar(lang, [r.ticker for r in rows])}.")
    points = [t(lang, "Rank 1 = the largest expected price swings over the next 20 sessions, in either direction.",
                "الترتيب 1 = أكبر تقلبات سعرية متوقعة خلال الجلسات العشرين التالية، صعودًا أو هبوطًا."),
              t(lang, "Daily volatility: how much the price typically moved in a day over the last 20 sessions.",
                "التذبذب اليومي: مقدار تحرك السعر المعتاد في اليوم خلال آخر 20 جلسة.")]
    # Companies the question named that the list does not show: where each one stands that day (bug hunt B4).
    shown = {r.ticker for r in rows}
    for c in q.companies:
        r = next((r for r in day.rows if r.ticker == c.ticker), None)
        if c.ticker in shown:
            continue
        if r is None:
            points.append(t(lang, f"{c.ticker} has no rank on {f.date(day.date)}.",
                            f"{RLM}{c.ticker} ليس له ترتيب يوم {f.date(day.date)}."))
        else:
            points.append(t(lang, f"{c.ticker} is ranked {f.int(r.rank)} of {f.int(day.total)} that day.",
                            f"ترتيب {c.ticker} في ذلك اليوم هو {f.int(r.rank)} من {f.int(day.total)}."))
    top = rows[0].ticker
    visual = {"kind": "ranking", "order": "least" if least else "most", "date": f.date(day.date),
              "total": f.int(day.total), "rows": [
        {"rank": f.int(r.rank), "ticker": r.ticker, "name": _plain_name(lang, companies, r.ticker), "light": r.light,
         "group": _group(lang, r.light),
         "volatility": None if r.daily_volatility is None else "±" + f.pct(r.daily_volatility),
         "value": r.daily_volatility} for r in rows]}
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), points, {"head": head, "rows": body},
                  notes=_notes(q, NOT_ADVICE), visual=visual,
                  sources=[Source(t(lang, "Open in Rankings", "افتح في الترتيب"), href("/risk-ranking", q.model, day.date, anchor="risk-day"))],
                  buttons=[_btn(lang, f"Why is {top} first?", f"لماذا {top} في المركز الأول؟",
                                _act(q, "why_rank", companies=[top])),
                           _btn(lang, "Predicted vs actual", "المتوقع مقابل الفعلي", _act(q, "predicted_vs_actual",
                                                                                          companies=[]))],
                  mascot="happy")


def company_rank(q: Query, day: D.Day, f: Fmt, companies: Companies) -> Answer:
    lang, ticker = q.language, q.companies[0].ticker
    r = day.row(ticker)
    text = t(lang, f"{model_name(lang, q.model)} ranked {ticker} {_rank_of(lang, f, r.rank, day.total)} for expected "
                   f"volatility on {f.date(day.date)} ({_group(lang, r.light)} group).",
             f"رتّب {model_name(lang, q.model)} شركة {ticker} في المركز {_rank_of(lang, f, r.rank, day.total)} في "
             f"التذبذب المتوقع يوم {f.date(day.date)} (مجموعة {_group(lang, r.light)}).")
    points = [t(lang, "Rank 1 = the largest expected price swings over the next 20 sessions.",
                "الترتيب 1 = أكبر تقلبات سعرية متوقعة خلال الجلسات العشرين التالية.")]
    if r.daily_volatility is not None:
        points.append(t(lang, f"Daily volatility over the last 20 sessions: ±{f.pct(r.daily_volatility)}.",
                        f"التذبذب اليومي خلال آخر 20 جلسة: ±{f.pct(r.daily_volatility)}."))
    extra = [NOT_ADVICE]
    if r.actual_rank is not None:
        points.append(t(lang, f"20 sessions later its actual rank was {_rank_of(lang, f, r.actual_rank, day.total)}.",
                        f"بعد 20 جلسة كان ترتيبها الفعلي {_rank_of(lang, f, r.actual_rank, day.total)}."))
    else:
        extra.insert(0, OUTCOME_UNKNOWN)
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), points, notes=_notes(q, *extra),
                  sources=[Source(t(lang, "Open in Rankings", "افتح في الترتيب"),
                                  href("/risk-ranking", q.model, day.date, ticker, anchor="risk-day"))],
                  buttons=[_btn(lang, f"Why is {ticker} ranked here?", f"لماذا هذا ترتيب {ticker}؟",
                                _act(q, "why_rank")),
                           _btn(lang, "Why did its rank change?", "لماذا تغيّر ترتيبها؟", _act(q, "rank_change"))],
                  mascot="happy")


def why_rank(q: Query, w: D.Why, f: Fmt, companies: Companies) -> Answer:
    lang, ticker = q.language, w.ticker
    side = t(lang, "above" if w.from_average >= 0 else "below", "أعلى من" if w.from_average >= 0 else "أقل من")
    text = t(lang, f"{model_name(lang, q.model)} ranked {ticker} {_rank_of(lang, f, w.rank, w.total)} on "
                   f"{f.date(w.date)}. Its volatility score is {f.pts(abs(w.from_average), False)} points {side} that "
                   f"day's average company.",
             f"رتّب {model_name(lang, q.model)} شركة {ticker} في المركز {_rank_of(lang, f, w.rank, w.total)} يوم "
             f"{f.date(w.date)}. درجة التذبذب لديها {f.pts(abs(w.from_average), False)} نقطة {side} متوسط الشركات في "
             f"ذلك اليوم.")
    points = []
    for g in [g for g in w.groups if abs(g.push) >= 0.0005][:3]:
        label = g.label_en if lang == "en" else FACTOR_AR.get(g.id)
        if label is None:
            raise Missing(g.id)
        f.label(label)
        verb = t(lang, "raises" if g.push > 0 else "lowers", "يرفع" if g.push > 0 else "يخفض")
        points.append(t(lang, f"{label} {verb} the score by {f.pts(abs(g.push), False)} points.",
                        f"عامل «{label}» {verb} الدرجة بمقدار {f.pts(abs(g.push), False)} نقطة."))
    head = [t(lang, "Measure", "المقياس"), ticker, t(lang, "Peer median", "وسيط الشركات"),
            t(lang, "Effect (points)", "الأثر (نقاط)")]
    rows = []
    for p in w.features[:5]:
        label = p.label_en if lang == "en" else FEATURE_AR.get(p.id)
        if label is None:
            raise Missing(p.id)
        f.label(label)
        rows.append([label, f.measure(p.unit, p.value), f.measure(p.unit, p.median), f.pts(p.push)])
    if not points or not rows:
        raise Missing("pushes")
    bars = []
    for g in [g for g in w.groups if abs(g.push) >= 0.0005][:5]:
        label = g.label_en if lang == "en" else FACTOR_AR.get(g.id)
        if label is None:
            raise Missing(g.id)
        bars.append({"label": f.label(label), "display": f.pts(g.push), "value": g.push})
    visual = {"kind": "why", "ticker": ticker, "name": _plain_name(lang, companies, ticker), "rank": f.int(w.rank),
              "total": f.int(w.total), "light": w.light, "group": _group(lang, w.light),
              "from_average": f.pts(w.from_average), "bars": bars}
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), points, {"head": head, "rows": rows},
                  visual=visual,
                  notes=_notes(q, WHY_NOTE, {"en": "Points: 100 points is the full width of the volatility score scale.",
                                             "ar": "النقاط: 100 نقطة هي العرض الكامل لمقياس درجة التذبذب."}),
                  sources=[Source(t(lang, "Open why here in Explainability", "افتح سبب الترتيب في التفسير"),
                                  href("/explainability", q.model, w.date, ticker, anchor="why"))],
                  buttons=[_btn(lang, "Why did its rank change?", "لماذا تغيّر ترتيبها؟", _act(q, "rank_change")),
                           _btn(lang, f"{ticker} summary", f"ملخص {ticker}", _act(q, "company_summary"))],
                  mascot="happy")


def rank_change(q: Query, c: D.RankChange, f: Fmt, companies: Companies) -> Answer:
    lang, ticker = q.language, c.ticker
    moved = c.rank_from - c.rank_to
    if moved == 0:
        where = t(lang, "unchanged", "دون تغيير")
    else:
        where = t(lang, f"{'up' if moved > 0 else 'down'} {f.int(abs(moved))} place{'s' if abs(moved) != 1 else ''}",
                  f"{'صعود' if moved > 0 else 'هبوط'} {f.int(abs(moved))} {'مركز' if abs(moved) == 1 else 'مراكز'}")
    text = t(lang, f"{model_name(lang, q.model)} placed {ticker} {_rank_of(lang, f, c.rank_from, c.total)} on "
                   f"{f.date(c.date_from)} and {_rank_of(lang, f, c.rank_to, c.total)} on {f.date(c.date_to)} ({where}).",
             f"وضع {model_name(lang, q.model)} شركة {ticker} في المركز {_rank_of(lang, f, c.rank_from, c.total)} يوم "
             f"{f.date(c.date_from)} وفي المركز {_rank_of(lang, f, c.rank_to, c.total)} يوم {f.date(c.date_to)} ({where}).")
    points = []
    if c.score_change:
        up = c.score_change > 0
        points.append(t(lang, f"Its score {'rose' if up else 'fell'} by {f.pts(abs(c.score_change), False)} points, "
                              f"from {f.pts(c.score_from, False)} to {f.pts(c.score_to, False)}.",
                        f"{'ارتفعت' if up else 'انخفضت'} درجتها بمقدار {f.pts(abs(c.score_change), False)} نقطة، من "
                        f"{f.pts(c.score_from, False)} إلى {f.pts(c.score_to, False)}."))
    else:
        points.append(t(lang, "Its score did not change.", "لم تتغير درجتها."))
    ups = sorted((p for p in c.parts if p.total > 0), key=lambda p: -p.total)[:2]
    downs = sorted((p for p in c.parts if p.total < 0), key=lambda p: p.total)[:2]
    for group, en, ar in ((ups, "Raised most by", "أكثر ما رفعها"), (downs, "Lowered most by", "أكثر ما خفضها")):
        if group:
            labels = []
            for p in group:
                label = p.label_en.lower() if lang == "en" else FEATURE_AR.get(p.feature)
                if label is None:
                    raise Missing(p.feature)
                f.label(label)
                labels.append(f"{label} ({f.pts(p.total)})")
            points.append(t(lang, f"{en}: {' and '.join(labels)} points.", f"{ar}: {' و'.join(labels)} نقطة."))
    if c.price_total is not None and c.news_total is not None:
        points.append(t(lang, f"Price inputs add {f.pts(c.price_total)} points and news inputs {f.pts(c.news_total)} "
                              "points to the change.",
                        f"أضافت مدخلات السعر {f.pts(c.price_total)} نقطة ومدخلات الأخبار {f.pts(c.news_total)} نقطة "
                        "إلى التغير."))
    if c.refitted:
        points.append(t(lang, f"The model was refitted between the two days; the new weights account for "
                              f"{f.pts(c.weights_and_intercept)} points.",
                        f"أُعيد تدريب النموذج بين اليومين؛ والأوزان الجديدة مسؤولة عن {f.pts(c.weights_and_intercept)} نقطة."))
    if c.mainly == "others" and moved:
        points.append(t(lang, f"The rank moved mainly because other companies' scores changed: with its new score "
                              f"against their earlier scores it would have been {_rank_of(lang, f, c.counterfactual, c.total)}.",
                        f"تحرك الترتيب أساسًا لأن درجات الشركات الأخرى تغيرت: بدرجتها الجديدة مقابل درجاتهم السابقة "
                        f"كانت ستكون في المركز {_rank_of(lang, f, c.counterfactual, c.total)}."))
    elif c.mainly == "own" and moved:
        points.append(t(lang, "The rank moved mainly because of its own score change.",
                        "تحرك الترتيب أساسًا بسبب تغير درجتها هي."))
    extra = {"en": "These figures describe the model's arithmetic, not real-world causes.",
             "ar": "تصف هذه الأرقام حسابات النموذج، وليس أسبابًا في الواقع."}
    bars = []
    for p in sorted((p for p in c.parts if abs(p.total) >= 0.0005), key=lambda p: -abs(p.total))[:5]:
        label = p.label_en if lang == "en" else FEATURE_AR.get(p.feature)
        if label is None:
            raise Missing(p.feature)
        bars.append({"label": f.label(label), "display": f.pts(p.total), "value": p.total})
    visual = {"kind": "rank_change", "ticker": ticker, "name": _plain_name(lang, companies, ticker),
              "from_date": f.date(c.date_from), "to_date": f.date(c.date_to), "rank_from": f.int(c.rank_from),
              "rank_to": f.int(c.rank_to), "total": f.int(c.total), "moved": "up" if moved > 0 else "down" if moved < 0 else "same",
              "moved_label": where, "bars": bars}
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), points, notes=_notes(q, extra),
                  visual=visual,
                  sources=[Source(t(lang, "Open the rank change in Explainability", "افتح تغير الترتيب في التفسير"),
                                  href("/explainability", q.model, c.date_to, ticker,
                                       {"from": c.date_from.isoformat()}, "change"))],
                  buttons=[_btn(lang, f"Why is {ticker} ranked here?", f"لماذا هذا ترتيب {ticker}؟",
                                _act(q, "why_rank")),
                           _btn(lang, f"{ticker} summary", f"ملخص {ticker}", _act(q, "company_summary"))],
                  mascot="happy")


def predicted_vs_actual(q: Query, day: D.Day, f: Fmt, companies: Companies) -> Answer:
    lang = q.language
    src = [Source(t(lang, "Open in Rankings", "افتح في الترتيب"),
                  href("/risk-ranking", q.model, day.date, q.companies[0].ticker if q.companies else None,
                                anchor="risk-day"))]
    buttons = [_btn(lang, "Show the ranking", "اعرض الترتيب", _act(q, "ranking", companies=[])),
               _btn(lang, "Compare the models", "قارن النماذج", _act(q, "compare_models", model=None, date=None,
                                                                    companies=[]))]
    if q.companies:
        ticker = q.companies[0].ticker
        r = day.row(ticker)
        if r.actual_rank is None:
            text = t(lang, f"{model_name(lang, q.model)} ranked {ticker} {_rank_of(lang, f, r.rank, day.total)} on "
                           f"{f.date(day.date)}. The actual rank is not known yet.",
                     f"رتّب {model_name(lang, q.model)} شركة {ticker} في المركز {_rank_of(lang, f, r.rank, day.total)} "
                     f"يوم {f.date(day.date)}. الترتيب الفعلي غير معروف بعد.")
            return Answer("answer", lang, q.intent, text, _understood(q, f, companies),
                          notes=_notes(q, OUTCOME_UNKNOWN), sources=src, buttons=buttons)
        off = abs(r.actual_rank - r.rank)
        text = t(lang, f"{model_name(lang, q.model)} ranked {ticker} {_rank_of(lang, f, r.rank, day.total)} on "
                       f"{f.date(day.date)}; 20 sessions later it was actually "
                       f"{_rank_of(lang, f, r.actual_rank, day.total)} ({f.int(off)} place{'s' if off != 1 else ''} away).",
                 f"رتّب {model_name(lang, q.model)} شركة {ticker} في المركز {_rank_of(lang, f, r.rank, day.total)} يوم "
                 f"{f.date(day.date)}؛ وبعد 20 جلسة كان ترتيبها الفعلي {_rank_of(lang, f, r.actual_rank, day.total)} "
                 f"(فرق {f.int(off)} {'مركز' if off == 1 else 'مراكز'}).")
        points = []
        if r.largest_fall is not None:
            points.append(t(lang, f"Largest fall that followed: {f.pct(-r.largest_fall)}.",
                            f"أكبر هبوط تلا ذلك: {f.pct(-r.largest_fall)}."))
        visual = {"kind": "pva", "date": f.date(day.date), "total": f.int(day.total), "rows": [
            {"ticker": ticker, "name": _plain_name(lang, companies, ticker), "predicted": f.int(r.rank),
             "actual": f.int(r.actual_rank), "off": f.int(off), "off_value": off}]}
        return Answer("answer", lang, q.intent, text, _understood(q, f, companies), points,
                      notes=_notes(q, NOT_ADVICE), sources=src, buttons=buttons, mascot="happy", visual=visual)
    if any(r.actual_rank is None for r in day.rows):
        text = t(lang, f"The actual ranks for {f.date(day.date)} are not known yet.",
                 f"الترتيب الفعلي ليوم {f.date(day.date)} غير معروف بعد.")
        return Answer("answer", lang, q.intent, text, _understood(q, f, companies), notes=_notes(q, OUTCOME_UNKNOWN),
                      sources=src, buttons=buttons)
    model_top = [r.ticker for r in day.rows[:3]]
    actual_top = [r.ticker for r in sorted(day.rows, key=lambda r: r.actual_rank)[:3]]
    hits = len(set(model_top) & set(actual_top))
    sep = t(lang, ", ", "، ")
    if lang == "ar":   # each ticker isolated, so the list reads right to left in rank order
        model_top, actual_top = [tickers_ar(lang, [x]) for x in model_top], [tickers_ar(lang, [x]) for x in actual_top]
    text = t(lang, f"On {f.date(day.date)}, {model_name(lang, q.model)} put {sep.join(model_top)} in its top 3. "
                   f"The 3 that actually moved most over the next 20 sessions were {sep.join(actual_top)}: "
                   f"{f.int(hits)} of 3 match.",
             f"يوم {f.date(day.date)} وضع {model_name(lang, q.model)} الشركات {sep.join(model_top)} في أعلى 3. "
             f"والشركات الثلاث الأكثر تحركًا فعليًا خلال الجلسات العشرين التالية كانت {sep.join(actual_top)}: "
             f"تطابق {f.int(hits)} من 3.")
    head = [t(lang, "Company", "الشركة"), t(lang, "Model rank", "ترتيب النموذج"), t(lang, "Actual rank", "الترتيب الفعلي")]
    rows = [[company_name(lang, companies, r.ticker), f.int(r.rank), f.int(r.actual_rank)] for r in day.rows[:5]]
    visual = {"kind": "pva", "date": f.date(day.date), "total": f.int(day.total), "rows": [
        {"ticker": r.ticker, "name": _plain_name(lang, companies, r.ticker), "predicted": f.int(r.rank),
         "actual": f.int(r.actual_rank), "off": f.int(abs(r.actual_rank - r.rank)),
         "off_value": abs(r.actual_rank - r.rank)} for r in day.rows[:5]]}
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), table={"head": head, "rows": rows},
                  notes=_notes(q, NOT_ADVICE), sources=src, buttons=buttons, mascot="happy", visual=visual)


def compare_companies(q: Query, day: D.Day, f: Fmt, companies: Companies) -> Answer:
    lang = q.language
    rows = [day.row(c.ticker) for c in q.companies]
    known = all(r.actual_rank is not None for r in rows)
    head = [t(lang, "Company", "الشركة"), t(lang, "Rank", "الترتيب"), t(lang, "Group", "المجموعة"),
            t(lang, "Daily volatility", "التذبذب اليومي")] + ([t(lang, "Actual rank", "الترتيب الفعلي")] if known else [])
    body = [[company_name(lang, companies, r.ticker), _rank_of(lang, f, r.rank, day.total), _group(lang, r.light),
             DASH if r.daily_volatility is None else "±" + f.pct(r.daily_volatility)]
            + ([f.int(r.actual_rank)] if known else []) for r in rows]
    first = min(rows, key=lambda r: r.rank)
    text = t(lang, f"On {f.date(day.date)}, {model_name(lang, q.model)} expects {first.ticker} to move the most of "
                   f"these {f.int(len(rows))} (rank {_rank_of(lang, f, first.rank, day.total)}).",
             f"يوم {f.date(day.date)} يتوقع {model_name(lang, q.model)} أن تكون {first.ticker} الأكثر تحركًا بين هذه "
             f"الشركات، وعددها {f.int(len(rows))}، إذ تحتل المركز {_rank_of(lang, f, first.rank, day.total)}.")
    tickers = ",".join(r.ticker for r in rows)
    visual = {"kind": "companies", "date": f.date(day.date), "total": f.int(day.total), "cards": [
        {"ticker": r.ticker, "name": _plain_name(lang, companies, r.ticker), "rank": f.int(r.rank), "light": r.light,
         "group": _group(lang, r.light), "volatility": None if r.daily_volatility is None else "±" + f.pct(r.daily_volatility),
         "value": r.daily_volatility, "actual": f.int(r.actual_rank) if known else None} for r in rows]}
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), table={"head": head, "rows": body},
                  visual=visual,
                  notes=_notes(q, *([] if known else [OUTCOME_UNKNOWN]), NOT_ADVICE),
                  sources=[Source(t(lang, "Open in Compare companies", "افتح في مقارنة الشركات"),
                                  href("/companies/compare", q.model, day.date, rows[0].ticker, {"companies": tickers}, "differences"))],
                  buttons=[_btn(lang, f"Why is {first.ticker} ranked here?", f"لماذا هذا ترتيب {first.ticker}؟",
                                _act(q, "why_rank", companies=[first.ticker])),
                           _btn(lang, "Show the full ranking", "اعرض الترتيب كاملًا", _act(q, "ranking", companies=[]))],
                  mascot="happy")


def compare_models(q: Query, unseen: D.ModelScores, dev: D.ModelScores, f: Fmt, companies: Companies) -> Answer:
    lang = q.language
    if any(unseen.ndcg3.get(k) is None for k in D.MODEL_KEYS) or unseen.baseline is None or unseen.random is None:
        raise Missing("scores")
    head = [t(lang, "Model", "النموذج"), "", ""]
    head[1] = t(lang, "Unseen test (", "الاختبار غير المرئي (") + f.int(unseen.days) + t(lang, " days)", " يومًا)")
    head[2] = t(lang, "Development (", "فترة التطوير (") + f.int(dev.days) + t(lang, " days)", " يومًا)")

    def cell(v: float | None) -> str:
        return DASH if v is None else f.num(v, 2)

    rows = [[model_name(lang, k), cell(unseen.ndcg3[k]), cell(dev.ndcg3.get(k))] for k in D.MODEL_KEYS]
    rows.append([t(lang, "Simple rule", "القاعدة البسيطة"), cell(unseen.baseline), cell(dev.baseline)])
    rows.append([t(lang, "Random order", "ترتيب عشوائي"), cell(unseen.random), cell(dev.random)])
    best = max(D.MODEL_KEYS, key=lambda k: unseen.ndcg3[k])
    text = t(lang, f"On the unseen test days, {model_name(lang, best)} has the highest top-3 score "
                   f"({f.num(unseen.ndcg3[best], 2)}), against {f.num(unseen.baseline, 2)} for the simple rule and "
                   f"{f.num(unseen.random, 2)} for a random order.",
             f"في أيام الاختبار غير المرئي، حقق {model_name(lang, best)} أعلى درجة لأعلى 3 "
             f"({f.num(unseen.ndcg3[best], 2)})، مقابل {f.num(unseen.baseline, 2)} للقاعدة البسيطة و"
             f"{f.num(unseen.random, 2)} للترتيب العشوائي.")
    points = [t(lang, "Top-3 score: 1.00 means the model's top 3 were exactly the 3 that moved most.",
                "درجة أعلى 3: القيمة 1.00 تعني أن أعلى 3 لدى النموذج كانت بالضبط الثلاث الأكثر تحركًا."),
              t(lang, "Models B, C and D are early research.", "النماذج B وC وD بحث أولي.")]
    f.values.update({"1.00", "3"})
    visual = {"kind": "models", "period": head[1], "bars": [
        {"key": k, "letter": KEY_TO_LETTER[k], "label": model_name(lang, k), "value": unseen.ndcg3[k],
         "display": f.num(unseen.ndcg3[k], 2), "early": k in EARLY} for k in D.MODEL_KEYS],
        "baseline": {"label": t(lang, "Simple rule", "القاعدة البسيطة"), "value": unseen.baseline,
                     "display": f.num(unseen.baseline, 2)},
        "random": {"label": t(lang, "Random order", "ترتيب عشوائي"), "value": unseen.random,
                   "display": f.num(unseen.random, 2)}}
    return Answer("answer", lang, q.intent, text, [], points, {"head": head, "rows": rows}, visual=visual,
                  notes=[UNSEEN_NOTE[lang], STUDY[lang]] + ([PART_SKIPPED[q.unsupported_part][lang]] if q.unsupported_part else []),
                  sources=[Source(t(lang, "Open in Model comparison", "افتح في مقارنة النماذج"), href("/model-comparison", anchor="all-models")),
                           Source(t(lang, "Open in Overview", "افتح في النظرة العامة"), href("/", anchor="does-news-help"))],
                  buttons=[_btn(lang, "Does news help?", "هل تساعد الأخبار؟", _act(q, "news_help", model=None, date=None, companies=[])),
                           _btn(lang, "What is the top-3 score?", "ما درجة أعلى 3؟",
                                _act(q, "glossary", model=None, date=None, companies=[], term="ndcg3"))],
                  mascot="happy")


def news_help(q: Query, h: D.NewsHelp, f: Fmt, companies: Companies) -> Answer:
    lang = q.language
    verdict = (SOME_EVIDENCE if h.any_better else NO_EVIDENCE)[lang]
    days = h.unseen[0].days
    text = t(lang, f"{verdict} On the same {f.int(days)} unseen days, every news model scored lower than model A "
                   "(prices only)." if not h.any_better else
                   f"{verdict} At least one news model scored higher than model A on the same {f.int(days)} unseen days.",
             f"{verdict} في أيام الاختبار غير المرئي نفسها ({f.int(days)} يومًا)، سجل كل نموذج أخبار درجة أقل من "
             "النموذج A (السعر فقط)." if not h.any_better else
             f"{verdict} سجل نموذج أخبار واحد على الأقل درجة أعلى من النموذج A في أيام الاختبار غير المرئي نفسها "
             f"({f.int(days)} يومًا).")
    head = [t(lang, "Model", "النموذج"), t(lang, "Difference from model A", "الفرق عن النموذج A"),
            t(lang, "95% range", "نطاق 95%")]
    rows = [[model_name(lang, d.model), f.num(d.mean, 3, True), f"[{f.num(d.low, 3, True)}, {f.num(d.high, 3, True)}]"]
            for d in h.unseen]
    points = [t(lang, "Each figure is a news model's top-3 score minus model A's; a range entirely below zero means a "
                      "lower score than prices alone.",
                "كل رقم هو درجة أعلى 3 لنموذج الأخبار مطروحًا منها درجة النموذج A؛ والنطاق الأقل من الصفر بالكامل "
                "يعني درجة أقل من السعر وحده."),
              t(lang, "Ranges: 20-day block bootstrap.", "النطاقات: إعادة معاينة بكتل من 20 يومًا.")]
    f.values.update({"95%", "20", "3"})
    visual = {"kind": "news_help", "days": f.int(days), "rows": [
        {"key": d.model, "letter": KEY_TO_LETTER[d.model], "label": model_name(lang, d.model), "mean": d.mean,
         "low": d.low, "high": d.high, "display": f.num(d.mean, 3, True),
         "range": f"[{f.num(d.low, 3, True)}, {f.num(d.high, 3, True)}]"} for d in h.unseen]}
    return Answer("answer", lang, q.intent, text, [], points, {"head": head, "rows": rows}, visual=visual,
                  notes=[UNSEEN_NOTE[lang], t(lang, "Models B, C and D are early research.", "النماذج B وC وD بحث أولي."),
                         STUDY[lang]] + ([PART_SKIPPED[q.unsupported_part][lang]] if q.unsupported_part else []),
                  sources=[Source(t(lang, "Open \"Does news help?\" in Overview", "افتح \"هل تساعد الأخبار؟\" في النظرة العامة"),
                                  href("/", anchor="does-news-help")),
                           Source(t(lang, "Open in Model comparison", "افتح في مقارنة النماذج"), href("/model-comparison", anchor="all-models"))],
                  buttons=[_btn(lang, "Compare the models", "قارن النماذج", _act(q, "compare_models", model=None, date=None, companies=[])),
                           _btn(lang, "What is the unseen test?", "ما الاختبار غير المرئي؟",
                                _act(q, "glossary", model=None, date=None, companies=[], term="unseen_test"))],
                  mascot="happy")


def company_summary(q: Query, c: D.CompanyFacts, day: D.Day, f: Fmt, companies: Companies) -> Answer:
    lang, ticker = q.language, c.ticker
    r = day.row(ticker)
    text = t(lang, f"{company_name(lang, companies, ticker)} ({c.industry}). {model_name(lang, q.model)} ranked it "
                   f"{_rank_of(lang, f, r.rank, day.total)} for expected volatility on {f.date(day.date)} "
                   f"({_group(lang, r.light)} group).",
             f"{company_name(lang, companies, ticker)}. رتّبها {model_name(lang, q.model)} في المركز "
             f"{_rank_of(lang, f, r.rank, day.total)} في التذبذب المتوقع يوم {f.date(day.date)} "
             f"(مجموعة {_group(lang, r.light)}).")
    points = []
    if c.last_close is not None and c.last_date is not None:
        points.append(t(lang, f"Last close: {f.egp(c.last_close)} on {f.date(c.last_date)}.",
                        f"آخر سعر إغلاق: {f.egp(c.last_close)} يوم {f.date(c.last_date)}."))
    if c.year_change is not None:
        points.append(t(lang, f"Change over the study year: {f.pct(c.year_change, 1, True)} (adjusted).",
                        f"التغير خلال سنة الدراسة: {f.pct(c.year_change, 1, True)} (معدّل)."))
    if c.articles:
        points.append(t(lang, f"News: {f.int(c.articles)} articles on {f.int(c.news_days)} days"
                              + (f", {f.pct(c.negative_share, 0)} read as negative." if c.negative_share is not None else "."),
                        f"الأخبار: {f.int(c.articles)} مقالًا في {f.int(c.news_days)} يومًا"
                        + (f"، {f.pct(c.negative_share, 0)} منها سلبية النبرة." if c.negative_share is not None else ".")))
    else:
        points.append(t(lang, "No articles in the study year (not the same as neutral news).",
                        "لا توجد مقالات في سنة الدراسة (وهذا لا يعني أن الأخبار محايدة)."))
    if r.daily_volatility is not None:
        points.append(t(lang, f"Daily volatility over the last 20 sessions: ±{f.pct(r.daily_volatility)}.",
                        f"التذبذب اليومي خلال آخر 20 جلسة: ±{f.pct(r.daily_volatility)}."))
    return Answer("answer", lang, q.intent, text, _understood(q, f, companies), points, notes=_notes(q, NOT_ADVICE),
                  sources=[Source(t(lang, f"Open the {ticker} company page", f"افتح صفحة {ticker}"), href(f"/companies/{ticker}")),
                           Source(t(lang, "Open in Rankings", "افتح في الترتيب"), href("/risk-ranking", q.model, day.date, ticker, anchor="risk-day"))],
                  buttons=[_btn(lang, f"Why is {ticker} ranked here?", f"لماذا هذا ترتيب {ticker}؟", _act(q, "why_rank")),
                           _btn(lang, f"News for {ticker}", f"أخبار {ticker}",
                                _act(q, "news", model=None, date=None))],
                  mascot="happy")


def news(q: Query, n: D.NewsList, f: Fmt, companies: Companies) -> Answer:
    lang = q.language
    who = company_name(lang, companies, n.ticker) if n.ticker else None
    if n.date_from and n.date_to and n.date_from != n.date_to:
        when = t(lang, f" from {f.date(n.date_from)} to {f.date(n.date_to)}", f" من {f.date(n.date_from)} إلى {f.date(n.date_to)}")
    elif n.date_to:
        when = t(lang, f" on {f.date(n.date_to)}", f" يوم {f.date(n.date_to)}")
    else:
        when = t(lang, " in the study year", " في سنة الدراسة")
    understood = ([who] if who else []) + ([when.strip()] if n.date_to else [])
    extra = {"company": n.ticker} if n.ticker else {}
    if n.date_from:
        extra["from"] = n.date_from.isoformat()
    if n.date_to:
        extra["to"] = n.date_to.isoformat()
    src = [Source(t(lang, "Open in News articles", "افتح في مقالات الأخبار"), href("/news", extra=extra, anchor="feed"))]
    if n.total == 0 or not n.items:
        text = t(lang, f"No stored articles{' about ' + who if who else ''}{when}.",
                 f"لا توجد مقالات مخزنة{' عن ' + who if who else ''}{when}.")
        return Answer("answer", lang, q.intent, text, understood,
                      notes=[t(lang, "No news is not the same as neutral news.", "غياب الأخبار لا يعني أنها محايدة."),
                             STUDY[lang]], sources=src,
                      buttons=[_btn(lang, "What data is available?", "ما البيانات المتاحة؟",
                                    _act(q, "available_data", companies=[], date=None))])
    text = t(lang, f"{f.int(n.total)} stored article{'s' if n.total != 1 else ''}{' about ' + who if who else ''}{when}. "
                   f"The {f.int(len(n.items))} most recent:",
             f"{f.int(n.total)} مقالًا مخزنًا{' عن ' + who if who else ''}{when}. أحدث {f.int(len(n.items))}:")
    stories = [Story(f.date(i.date), i.source, i.title, i.excerpt, i.url) for i in n.items]
    buttons = ([_btn(lang, f"{n.ticker} summary", f"ملخص {n.ticker}", _act(q, "company_summary"))] if n.ticker else
               [_btn(lang, "What data is available?", "ما البيانات المتاحة؟", _act(q, "available_data", companies=[], date=None))])
    buttons.append(_btn(lang, "Does news help?", "هل تساعد الأخبار؟", _act(q, "news_help", companies=[], date=None)))
    return Answer("answer", lang, q.intent, text, understood, stories=stories,
                  notes=[NEWS_AS_STORED[lang], STUDY[lang]] + ([PART_SKIPPED[q.unsupported_part][lang]] if q.unsupported_part else []),
                  sources=src, buttons=buttons, mascot="happy")


def available_data(q: Query, a: D.Available, f: Fmt, companies: Companies) -> Answer:
    lang = q.language
    text = t(lang, f"The study covers {f.int(a.companies)} companies from {f.date(a.study_start)} to "
                   f"{f.date(a.study_end)}, with {f.int(a.prices)} daily prices and {f.int(a.articles)} articles.",
             f"تغطي الدراسة {f.int(a.companies)} شركة من {f.date(a.study_start)} إلى {f.date(a.study_end)}، "
             f"مع {f.int(a.prices)} سعرًا يوميًا و{f.int(a.articles)} مقالًا.")
    head = [t(lang, "Model", "النموذج"), t(lang, "Prediction days", "أيام التنبؤ"), t(lang, "First", "الأول"),
            t(lang, "Last", "الأخير")]
    rows = [[model_name(lang, m.model), f.int(m.days), f.date(m.first), f.date(m.last)] for m in a.models]
    return Answer("answer", lang, q.intent, text, [], [], {"head": head, "rows": rows},
                  notes=[t(lang, "Models B, C and D are early research.", "النماذج B وC وD بحث أولي."), STUDY[lang]],
                  sources=[Source(t(lang, "Open in Data", "افتح في البيانات"), href("/data-universe", anchor="database"))],
                  buttons=[_btn(lang, "Latest ranking (model A)", "أحدث ترتيب (النموذج A)",
                                {**_act(q, "ranking"), "model": "A", "date": a.models[0].last.isoformat(), "companies": []}),
                           _btn(lang, "Compare the models", "قارن النماذج", _act(q, "compare_models"))],
                  mascot="happy")


def glossary(q: Query, f: Fmt, latest: dt.date) -> Answer:
    lang = q.language
    if q.term not in TERMS:
        raise Missing("term")
    name_en, name_ar, mean_en, mean_ar, page = TERMS[q.term]
    text = t(lang, f"{name_en}: {mean_en}", f"{name_ar}: {mean_ar}")
    return Answer("answer", lang, q.intent, text, [t(lang, name_en, name_ar)], notes=[STUDY[lang]],
                  sources=[Source(t(lang, "Open where it is used", "افتح مكان استخدامه"), href(page))],
                  buttons=[_btn(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟", _act(q, "capabilities")),
                           _btn(lang, "Latest ranking (model A)", "أحدث ترتيب (النموذج A)",
                                {**_act(q, "ranking"), "model": "A", "date": latest.isoformat(), "companies": []})],
                  mascot="happy")


CAN_DO = [
    ("Show the volatility ranking for a model and day", "عرض ترتيب التذبذب لنموذج ويوم"),
    ("Give one company's rank and explain why the model ranked it there", "إعطاء ترتيب شركة وشرح سبب ترتيب النموذج لها"),
    ("Explain why a rank changed between two days", "شرح سبب تغير الترتيب بين يومين"),
    ("Compare predicted and actual ranks, companies, or models A to D and the simple rule",
     "مقارنة الترتيب المتوقع بالفعلي، أو مقارنة الشركات، أو النماذج من A إلى D والقاعدة البسيطة"),
    ("Say whether news helped in this study", "توضيح ما إذا كانت الأخبار قد ساعدت في هذه الدراسة"),
    ("List stored headlines for a company or period, and say what data the app holds",
     "عرض العناوين المخزنة لشركة أو فترة، وتوضيح البيانات المتاحة في التطبيق"),
    ("Explain a term used in the app", "شرح مصطلح مستخدم في التطبيق"),
]


def capabilities(q: Query, latest: dt.date) -> Answer:
    lang = q.language
    text = t(lang, "I answer only from this app's data and results, and every answer shows its source. "
                   "The data covers 15 companies in this prototype.",
             "أجيب فقط من بيانات هذا التطبيق ونتائجه، وكل إجابة تعرض مصدرها. "
             "تغطي البيانات 15 شركة في هذا النموذج الأولي.")
    return Answer("answer", lang, q.intent, text, [], [t(lang, en, ar) for en, ar in CAN_DO],
                  notes=[t(lang, "I don't give buy or sell advice, predict prices, search the web or change data.",
                           "لا أقدم نصائح بالشراء أو البيع، ولا أتوقع الأسعار، ولا أبحث في الإنترنت، ولا أغير البيانات."),
                         STUDY[lang]],
                  sources=[Source(t(lang, "Open in Overview", "افتح في النظرة العامة"), href("/"))],
                  buttons=[_btn(lang, "Latest ranking (model A)", "أحدث ترتيب (النموذج A)",
                                {**_act(q, "ranking"), "model": "A", "date": latest.isoformat(), "companies": []}),
                           _btn(lang, "Does news help?", "هل تساعد الأخبار؟", _act(q, "news_help"))])


def refusal(q: Query, latest: dt.date) -> Answer:
    lang = q.language
    msg = ADVICE if q.intent == "buy_sell_or_price_prediction" else NOT_SUPPORTED
    return Answer("refused", lang, q.intent, msg[lang],
                  buttons=[_btn(lang, "Latest ranking (model A)", "أحدث ترتيب (النموذج A)",
                                {**_act(q, "ranking"), "model": "A", "date": latest.isoformat(), "companies": []}),
                           _btn(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟", _act(q, "capabilities"))])


def not_found(lang: str, intent: str, understood: list[str] | None = None) -> Answer:
    return Answer("not_found", lang, intent, NOT_FOUND[lang], understood or [],
                  buttons=[Button(t(lang, "What data is available?", "ما البيانات المتاحة؟"),
                                  {"intent": "available_data", "language": lang}),
                           Button(t(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟"),
                                  {"intent": "capabilities", "language": lang})])


def unavailable(lang: str, buttons: list[Button] | None = None) -> Answer:
    return Answer("unavailable", lang, "none", UNAVAILABLE[lang], buttons=buttons or [], mascot="error")


def fallback_buttons(lang: str, model: str, day: dt.date) -> list[Button]:
    """Questions that work without Gemini (structured actions), offered with the "unavailable" message."""
    when = Fmt(lang).date(day)
    return [
        Button(t(lang, f"Model {model}: top 5 on {when}", f"النموذج {model}: أعلى 5 شركات يوم {when}"),
               {"intent": "ranking", "language": lang, "model": model, "date": day.isoformat(), "top_n": 5}),
        Button(t(lang, "Compare the models", "قارن بين النماذج"), {"intent": "compare_models", "language": lang}),
        Button(t(lang, "Does news help?", "هل تساعد الأخبار؟"), {"intent": "news_help", "language": lang}),
        Button(t(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟"), {"intent": "capabilities", "language": lang}),
    ]


# ── clarifying questions ──────────────────────────────────────────────────────────────────────────────────
def clarify(c: Clarify, f: Fmt, study: tuple[dt.date, dt.date]) -> Answer:
    lang = c.language
    buttons = [Button(o.label_ar if lang == "ar" else o.label_en, {**o.action, "language": lang}) for o in c.options]
    if c.reason in ("date", "date_unavailable"):   # date labels in the answer language, through the formatter
        for i, b in enumerate(buttons):
            key = "date_from" if c.asked_date is not None and b.action.get("date_from") and \
                b.action.get("date") != c.asked_date.isoformat() else "date"
            day = dt.date.fromisoformat(b.action[key])
            if c.reason == "date":
                b.label = (t(lang, "Latest day (", "آخر يوم (") if i == 0 else t(lang, "First day (", "أول يوم (")) \
                    + f.date(day) + ")"
            else:
                b.label = f.date(day)
    if c.reason == "intent":
        text = t(lang, "I'm not sure what you are asking. Here are questions I can answer:",
                 "لست متأكدًا مما تسأل عنه. هذه أسئلة يمكنني الإجابة عنها:")
        buttons = [Button(t(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟"), {"intent": "capabilities", "language": lang}),
                   Button(t(lang, "Compare the models", "قارن النماذج"), {"intent": "compare_models", "language": lang}),
                   Button(t(lang, "Does news help?", "هل تساعد الأخبار؟"), {"intent": "news_help", "language": lang}),
                   Button(t(lang, "What data is available?", "ما البيانات المتاحة؟"), {"intent": "available_data", "language": lang})]
    elif c.reason == "model":
        text = t(lang, "Which model do you mean?", "أي نموذج تقصد؟")
        for b in buttons:
            b.label = model_name(lang, LETTER_KEY[b.action["model"]])
    elif c.reason == "date":
        text = t(lang, f"Which day for {model_name(lang, c.model)}?", f"أي يوم تقصد بالنسبة إلى {model_name(lang, c.model)}؟")
    elif c.reason == "date_unavailable" and c.model:
        text = t(lang, f"{model_name(lang, c.model)} has no ranking for {f.date(c.asked_date)}. Nearest prediction days:",
                 f"لا يوجد ترتيب من {model_name(lang, c.model)} يوم {f.date(c.asked_date)}. أقرب أيام التنبؤ:")
    elif c.reason == "date_unavailable":
        text = t(lang, f"{f.date(c.asked_date)} is outside the study period ({f.date(study[0])} to {f.date(study[1])}).",
                 f"يوم {f.date(c.asked_date)} خارج فترة الدراسة (من {f.date(study[0])} إلى {f.date(study[1])}).")
    elif c.reason == "company":
        text = t(lang, "Which company do you mean?", "أي شركة تقصد؟")
    elif c.reason == "term":
        text = t(lang, "Which term do you mean?", "أي مصطلح تقصد؟")
    elif c.reason == "company_unknown":
        text = unknown_sentence(lang, f, [], (c.detail or {}).get("total", 15))
        return Answer("not_found", lang, "clarification_needed", text,
                      sources=[Source(t(lang, "Open the Companies page", "افتح صفحة الشركات"), href("/companies"))],
                      buttons=[see_companies(lang, f, (c.detail or {}).get("total", 15))])
    elif c.reason == "best_company":
        text = t(lang, "I can't say which company is best: Dalil ranks companies by expected volatility (how much their "
                       "price may swing), not by what is best to buy. Do you want the most or the least volatile "
                       "companies, or a comparison of the models?",
                 "لا أستطيع تحديد أفضل شركة: يرتب دليل الشركات حسب التذبذب المتوقع (مقدار تقلب سعرها المحتمل)، وليس "
                 "حسب الأفضل للشراء. هل تريد الشركات الأعلى تذبذبًا أم الأقل تذبذبًا، أم مقارنة بين النماذج؟")
    elif c.reason == "companies_count":
        text = t(lang, "Pick another company to compare (2 or 3 in total):", "اختر شركة أخرى للمقارنة (2 أو 3 إجمالًا):")
    elif c.reason == "no_earlier":
        text = t(lang, f"{f.date(c.asked_date)} is the first prediction day of {model_name(lang, c.model)}, so there is "
                       "no earlier day to compare with.",
                 f"يوم {f.date(c.asked_date)} هو أول يوم تنبؤ في {model_name(lang, c.model)}، فلا يوجد يوم سابق للمقارنة.")
    else:
        raise Missing(c.reason)
    return Answer("clarify", lang, "clarification_needed", text, buttons=buttons)


# ── small talk and unclear messages (fixed replies, smalltalk.py) ─────────────────────────────────────────
LETTER_KEY = {v: k for k, v in KEY_TO_LETTER.items()}


def _talk_buttons(lang: str, buttons: list[tuple[str, str, dict]]) -> list[Button]:
    return [Button(t(lang, en, ar), {**action, "language": lang}) for en, ar, action in buttons]


def smalltalk(r, lang: str) -> Answer:
    """A fixed small-talk reply: no question icon, understood chips or sources; at most 3 suggestions."""
    return Answer("smalltalk", lang, "smalltalk", r.text, buttons=_talk_buttons(lang, r.buttons), mascot=r.mascot,
                  talk={"id": r.id, "named": r.named})


def unclear(lang: str, reply_id: str, text: str, buttons: list[tuple[str, str, dict]]) -> Answer:
    return Answer("clarify", lang, "clarification_needed", text, buttons=_talk_buttons(lang, buttons),
                  mascot="confused", talk={"id": reply_id, "named": None})


def with_lead(a: Answer, lead: str, named: str) -> Answer:
    """A greeting in front of a real answer ("Hi! ..."), with the named form for the browser."""
    a.text = f"{lead} {a.text}"
    a.talk = {"id": None, "named": f"{named} {a.text[len(lead) + 1:]}"}
    return a


# ── the check before anything is shown ────────────────────────────────────────────────────────────────────
NUMBER = re.compile(r"[−+±]?\d+(?:,\d{3})*(?:\.\d+)?%?")
FIXED_TEXT = (list(NOT_FOUND.values()) + list(NOT_SUPPORTED.values()) + list(ADVICE.values()) + list(STUDY.values())
              + list(UNSEEN_NOTE.values()) + list(OUTCOME_UNKNOWN.values()) + [s for en, ar in CAN_DO for s in (en, ar)])
CONSTANT_NUMBERS = {"1", "2", "3", "5", "15", "20", "42", "100", "2021", "2022", "95%"}


class CheckFailed(Exception):
    pass


# ── related questions (shown after an answer, like suggested follow-ups in a chat) ──────────────────────────
MAX_FOLLOW_UPS = 4


def _related(q: Query) -> list[Button]:
    """Next questions people tend to ask after this one. Each is a structured action answered from our data
    (no Gemini request); labels hold tickers and words only, never a number."""
    lang = q.language
    x = q.companies[0].ticker if q.companies else None
    study = {"model": None, "date": None, "companies": []}   # model-free questions about the whole study

    def co(intent: str, en: str, ar: str) -> Button:
        return _btn(lang, en, ar, _act(q, intent, companies=[x]))

    def term(key: str, en: str, ar: str) -> Button:
        return _btn(lang, en, ar, _act(q, "glossary", term=key, **study))

    models = _btn(lang, "Compare the models", "قارن النماذج", _act(q, "compare_models", **study))
    news_help = _btn(lang, "Does news help?", "هل تساعد الأخبار؟", _act(q, "news_help", **study))
    vs_actual = _btn(lang, "Predicted vs what happened", "المتوقع مقابل ما حدث",
                     _act(q, "predicted_vs_actual", companies=[]))
    if x:
        per_company = {
            "company_rank": [co("rank_change", f"Why did {x}'s rank change?", f"لماذا تغيّر ترتيب {x}؟"),
                             co("company_summary", f"{x} summary", f"ملخص {x}"),
                             co("news", f"News for {x}", f"أخبار {x}")],
            "why_rank": [co("predicted_vs_actual", f"Predicted vs actual for {x}", f"المتوقع مقابل الفعلي لـ {x}"),
                         co("news", f"News for {x}", f"أخبار {x}"),
                         co("company_summary", f"{x} summary", f"ملخص {x}")],
            "rank_change": [co("why_rank", f"Why is {x} ranked here?", f"لماذا هذا ترتيب {x}؟"),
                            co("news", f"News for {x}", f"أخبار {x}"),
                            co("predicted_vs_actual", f"Predicted vs actual for {x}", f"المتوقع مقابل الفعلي لـ {x}")],
            "company_summary": [co("rank_change", f"Why did {x}'s rank change?", f"لماذا تغيّر ترتيب {x}؟"),
                                co("news", f"News for {x}", f"أخبار {x}"),
                                co("predicted_vs_actual", f"Predicted vs actual for {x}", f"المتوقع مقابل الفعلي لـ {x}")],
            "news": [co("why_rank", f"Why is {x} ranked here?", f"لماذا هذا ترتيب {x}؟"), news_help],
            "predicted_vs_actual": [co("why_rank", f"Why is {x} ranked here?", f"لماذا هذا ترتيب {x}؟"),
                                    co("rank_change", f"Why did {x}'s rank change?", f"لماذا تغيّر ترتيب {x}؟")],
        }
        if q.intent in per_company:
            return per_company[q.intent]
    return {
        "ranking": [vs_actual, models, news_help],
        "predicted_vs_actual": [models, news_help],
        "compare_companies": [vs_actual, models],
        "compare_models": [term("ndcg3", "What is the top-3 score?", "ما درجة ترتيب أول ثلاث شركات؟"),
                           term("unseen_test", "What is the unseen test?", "ما فترة الاختبار غير المرئية؟")],
        "news_help": [term("unseen_test", "What is the unseen test?", "ما فترة الاختبار غير المرئية؟"),
                      term("net_tone", "What is net tone?", "ما صافي النبرة؟")],
        "news": [news_help],
        "available_data": [models, news_help],
        "glossary": [models, news_help],
    }.get(q.intent, [])


def with_related(a: Answer, q: Query) -> Answer:
    """Adds related questions after the template's own follow-ups: no duplicates, none that repeats this question."""
    if a.status != "answer":
        return a
    def key(action: dict) -> tuple:
        return action.get("intent"), tuple(action.get("companies") or ()), action.get("term")

    seen = {key(q.action()), *(key(b.action) for b in a.buttons)}
    labels = {b.label for b in a.buttons}
    for b in _related(q):
        if len(a.buttons) >= MAX_FOLLOW_UPS:
            break
        if key(b.action) in seen or b.label in labels:
            continue
        a.buttons.append(b)
        seen.add(key(b.action))
        labels.add(b.label)
    return a


def check(a: Answer, f: Fmt, allowed_text: tuple[str, ...] = ()) -> Answer:
    """Every number shown must come from a formatter (or be a fixed constant of a fixed sentence); every link is ours."""
    for s in a.sources:
        path = s.href.split("?")[0].split("#")[0]
        if not (path in PAGES or re.fullmatch(r"/companies/[A-Z]{3,5}", path)):
            raise CheckFailed(f"source {s.href}")
    for st in a.stories:
        if not st.url.startswith(("https://", "http://")):
            raise CheckFailed("story url")
    shown = [a.text, *a.points, *a.notes, *a.understood, *(b.label for b in a.buttons)]
    if a.table:
        shown += [*a.table["head"], *(c for row in a.table["rows"] for c in row)]
    if a.visual:
        shown += _strings(a.visual)
    known = {tok.lstrip("±+−") for v in f.values for tok in NUMBER.findall(v)}
    fixed = {tok.lstrip("±+−") for x in allowed_text for tok in NUMBER.findall(x)}
    for text in shown:
        plain = text.replace(LRI, "").replace(PDI, "").replace(RLM, "")
        for safe in sorted(f.safe, key=len, reverse=True):
            plain = plain.replace(safe, " ")
        for token in NUMBER.findall(plain):
            bare = token.lstrip("±+−")
            if bare not in known and bare not in fixed and bare not in CONSTANT_NUMBERS:
                raise CheckFailed(f"unsourced number {token!r}")
    return a


# ── parts of a question that could not be used (never dropped silently) ─────────────────────────────────────
def _join(lang: str, items: list[str]) -> str:
    if lang == "ar":
        return items[0] + "".join(f" و{x}" for x in items[1:])
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" and {items[-1]}"


def outside_sentence(lang: str, f: Fmt, tickers: list[str], total: int) -> str:
    """"EFIH is listed on the Egyptian Exchange, but ..." Tickers were found in our database, never guessed."""
    n, who = f.int(total), _join(lang, tickers)
    if len(tickers) == 1:
        return t(lang, f"{who} is listed on the Egyptian Exchange, but it is not one of the {n} companies this "
                       "prototype studies, so Dalil has no ranking or news for it.",
                 f"{RLM}{who} مدرجة في البورصة المصرية، لكنها ليست ضمن الشركات الـ{n} التي يدرسها هذا النموذج "
                 "الأولي، لذلك لا يوجد لدى دليل ترتيب أو أخبار لها.")
    return t(lang, f"{who} are listed on the Egyptian Exchange, but they are not among the {n} companies this "
                   "prototype studies, so Dalil has no ranking or news for them.",
             f"{RLM}{who} مدرجة في البورصة المصرية، لكنها ليست ضمن الشركات الـ{n} التي يدرسها هذا النموذج "
             "الأولي، لذلك لا يوجد لدى دليل ترتيب أو أخبار لها.")


def unknown_sentence(lang: str, f: Fmt, words: list[str], total: int) -> str:
    """A name we have no data on at all. `words` are the user's own capital words (never a reader's text); with
    none, the company is not named back."""
    n = f.int(total)
    if words:
        who = _join(lang, words)
        first = t(lang, f"{who} {'is' if len(words) == 1 else 'are'} not in our data.",
                  f"{RLM}{who} ليست في بياناتنا.")
    else:
        first = t(lang, "That company is not in our data.", "هذه الشركة ليست في بياناتنا.")
    return first + " " + t(lang, f"Dalil covers only the Egyptian stock market (EGX), and this prototype studies {n} "
                                 "EGX companies.",
                           f"يعمل دليل على سوق الأسهم المصري (EGX) فقط، ويدرس هذا النموذج الأولي {n} شركة مدرجة فيه.")


def foreign_sentence(lang: str, f: Fmt, names: list[str], total: int) -> str:
    """"Apple is not listed on the Egyptian Exchange. ..." Names come from our fixed list, never guessed."""
    n, who = f.int(total), _join(lang, names)
    if lang == "ar":
        verb = "ليست مدرجة" if len(names) == 1 else "ليستا مدرجتين" if len(names) == 2 else "ليست مدرجة"
        return (f"{RLM}{who} {verb} في البورصة المصرية. يعمل دليل على سوق الأسهم المصري (EGX) فقط، "
                f"ويدرس هذا النموذج الأولي {n} شركة مدرجة فيه.")
    verb = "is" if len(names) == 1 else "are"
    return (f"{who} {verb} not listed on the Egyptian Exchange. Dalil covers the Egyptian stock market (EGX) only, "
            f"and this prototype studies {n} EGX companies.")


def foreign_only(lang: str, f: Fmt, names: list[str], total: int) -> Answer:
    """Every company asked about is outside Egypt: say which market we cover, offer the list, answer nothing else."""
    return Answer("not_found", lang, "not_supported", foreign_sentence(lang, f, names, total),
                  sources=[Source(t(lang, "Open the Companies page", "افتح صفحة الشركات"), href("/companies"))],
                  buttons=[see_companies(lang, f, total),
                           Button(t(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟"),
                                  {"intent": "capabilities", "language": lang})])


def model_sentence(lang: str, f: Fmt, letters: list[str]) -> str:
    who = _join(lang, [t(lang, f"model {x}", f"نموذج {x}") for x in letters])
    return t(lang, f"There is no {who}: this prototype has {f.int(4)} models, A to D.",
             f"لا يوجد {who}: في هذا النموذج الأولي {f.int(4)} نماذج، من A إلى D.")


def date_sentence(lang: str, f: Fmt, days: list[dt.date]) -> str:
    when = _join(lang, [f.date(d) for d in days])
    return t(lang, f"The date {when} in your question was not used here.",
             f"لم يُستخدم تاريخ {when} الوارد في سؤالك هنا.")


TOP_ZERO = {"en": "There is no top 0, so the usual top 5 is shown.",
            "ar": "لا توجد قائمة بأعلى 0، لذلك تظهر أعلى 5 كالمعتاد."}
BAD_DATE = {"en": "One date in your question is not a real calendar date, so it was not used.",
            "ar": "أحد التواريخ في سؤالك ليس تاريخًا صحيحًا في التقويم، لذلك لم يُستخدم."}


def see_companies(lang: str, f: Fmt, total: int) -> Button:
    return Button(t(lang, f"See the {f.int(total)} companies", f"عرض الشركات الـ{f.int(total)}"),
                  {"intent": "company_list", "language": lang})


def with_dropped(a: Answer, f: Fmt, sentences: list[str], total: int | None) -> Answer:
    """Says what could not be used. An answer keeps its result first; a question back says it before asking."""
    if not sentences:
        return a
    said = " ".join(sentences)
    a.text = f"{a.text} {said}" if a.status == "answer" else f"{said} {a.text}"
    if total is not None and not any(b.action.get("intent") == "company_list" for b in a.buttons):
        a.buttons = [see_companies(a.language, f, total), *a.buttons][:MAX_FOLLOW_UPS]
    return a


def outside_only(lang: str, f: Fmt, tickers: list[str], total: int, intent: str, listed: bool = True) -> Answer:
    """Every company asked about is outside the prototype: say so, offer the list, never answer about another one.
    `listed`: the tickers are other EGX companies in our database; otherwise names we have no data on."""
    text = outside_sentence(lang, f, tickers, total) if listed else unknown_sentence(lang, f, tickers, total)
    return Answer("not_found", lang, intent, text, sources=[Source(t(lang, "Open the Companies page", "افتح صفحة الشركات"), href("/companies"))],
                  buttons=[see_companies(lang, f, total),
                           Button(t(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟"),
                                  {"intent": "capabilities", "language": lang})])


def company_list(q: Query, companies: Companies, f: Fmt) -> Answer:
    """The prototype's companies, from the data (tickers and official names)."""
    lang = q.language
    refs = sorted(companies.refs.values(), key=lambda c: c.ticker)
    text = t(lang, f"This prototype covers {f.int(len(refs))} companies:",
             f"يغطي هذا النموذج الأولي {f.int(len(refs))} شركة:")
    points = [f"{c.ticker} · {(c.name_ar or c.name_en) if lang == 'ar' else c.name_en}" for c in refs]
    return Answer("answer", lang, q.intent, text, [], points, notes=[STUDY[lang]],
                  sources=[Source(t(lang, "Open the Companies page", "افتح صفحة الشركات"), href("/companies"))],
                  buttons=[_btn(lang, "Compare two companies", "قارن بين شركتين", _act(q, "compare_companies")),
                           _btn(lang, "What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟", _act(q, "capabilities"))],
                  mascot="happy")
