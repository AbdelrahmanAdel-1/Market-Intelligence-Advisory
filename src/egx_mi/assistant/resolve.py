"""Resolve companies, models and dates in code. Never guess: unclear means ask, unavailable means say so."""
from __future__ import annotations

import bisect
import datetime as dt
import difflib
import re
from dataclasses import dataclass

from egx_mi.assistant.schema import ModelLetter

LETTER_TO_KEY: dict[str, str] = {"A": "price", "B": "sentiment", "C": "analysis", "D": "newsOnly"}
KEY_TO_LETTER: dict[str, str] = {v: k for k, v in LETTER_TO_KEY.items()}
# The dashboard's ?model= values (lib/models.ts MODEL_PARAM): A has none.
KEY_TO_PARAM: dict[str, str | None] = {"price": None, "sentiment": "sentiment", "analysis": "analysis",
                                       "newsOnly": "news-only"}

# Extra names people use, on top of the ticker and the official English and Arabic names from the database.
# Reviewed list (docs/dalil-arabic-review.md); a name that could mean two companies is never added.
ALIASES: dict[str, tuple[str, ...]] = {
    "ABUK": ("abu qir", "abuqir", "abu qir fertilizers", "ابوقير", "ابو قير", "أبو قير", "أبوقير"),
    "ASCM": ("ascom", "ascom mining", "اسكوم", "أسكوم", "اسيك للتعدين"),
    "COMI": ("cib", "commercial international bank", "التجاري الدولي", "البنك التجاري الدولي", "سي اي بي", "سى اى بى"),
    "EAST": ("eastern", "eastern company", "eastern tobacco", "الشرقية للدخان", "ايسترن", "إيسترن", "الشرقية"),
    "EGAL": ("egypt aluminium", "egypt aluminum", "egyptalum", "مصر للالومنيوم", "مصر للألومنيوم", "الالومنيوم", "الألومنيوم"),
    "ETEL": ("telecom egypt", "المصرية للاتصالات"),
    "GBCO": ("gb auto", "gb corp", "gb corporation", "جي بي اوتو", "جي بي أوتو", "جي بي كوربوريشن", "جى بى"),
    "HRHO": ("efg hermes", "efg", "hermes", "هيرميس", "هرميس", "اي اف جي", "إي إف جي"),
    "ISPH": ("ibn sina", "ibnsina", "ibn sina pharma", "ابن سينا"),
    "MASR": ("madinet masr", "madinet nasr", "مدينة مصر", "مدينة نصر"),
    "PHAR": ("eipico", "ايبيكو", "إيبيكو", "المصرية الدولية للصناعات الدوائية"),
    "PHDC": ("palm hills", "palm hills developments", "بالم هيلز"),
    "SKPC": ("sidi kerir", "sidi kerir petrochemicals", "sidpec", "سيدي كرير", "سيدى كرير", "سيدبك"),
    "SUGR": ("delta sugar", "دلتا للسكر", "الدلتا للسكر", "دلتا سكر"),
    "SWDY": ("elsewedy", "el sewedy", "elsewedy electric", "sewedy", "السويدي", "السويدى"),
}

_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670\u0640]")  # harakat, superscript alef, tatweel
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalise(text: str) -> str:
    """Lower-case, strip Arabic diacritics and punctuation, unify alef / yeh / teh marbuta forms."""
    t = _DIACRITICS.sub("", text.lower())
    t = re.sub("[أإآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = _PUNCT.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


@dataclass(frozen=True)
class CompanyRef:
    ticker: str
    name_en: str
    name_ar: str | None


@dataclass(frozen=True)
class CompanyMatch:
    """Exactly one company, or candidates to ask about, or nothing."""

    company: CompanyRef | None
    candidates: tuple[CompanyRef, ...] = ()


class Companies:
    """The 15 POC companies with every name they can be asked by."""

    def __init__(self, refs: list[CompanyRef]):
        self.refs = {r.ticker: r for r in refs}
        self._names: list[tuple[str, str]] = []  # (normalised name, ticker)
        for r in refs:
            names = {r.ticker, r.name_en, *ALIASES.get(r.ticker, ())}
            if r.name_ar:
                names.add(r.name_ar)
                names.update(p for p in re.split(r"\s+-\s+|\(|\)", r.name_ar) if len(p.strip()) >= 4)
            for n in names:
                key = normalise(n)
                if key:
                    self._names.append((key, r.ticker))
        self._names.sort(key=lambda p: -len(p[0]))

    def match(self, mention: str) -> CompanyMatch:
        m = normalise(mention)
        if not m:
            return CompanyMatch(None)
        if not any(n == m for n, _ in self._names):
            spelled = self.scan(mention)   # "والسويدي" -> SWDY: a joined proclitic, written word for word
            if len(spelled) == 1:
                return CompanyMatch(spelled[0])
        exact = {t for n, t in self._names if n == m}
        if len(exact) == 1:
            return CompanyMatch(self.refs[exact.pop()])
        contained = {t for n, t in self._names if len(n) >= 3 and (_word_in(n, m) or (len(m) >= 4 and _word_in(m, n)))}
        if len(contained) == 1:
            return CompanyMatch(self.refs[contained.pop()])
        if len(contained) > 1:
            return CompanyMatch(None, tuple(self.refs[t] for t in sorted(contained)))
        close = {t for n, t in self._names if difflib.SequenceMatcher(None, m, n).ratio() >= 0.8}
        if len(close) == 1:
            return CompanyMatch(None, (self.refs[close.pop()],))  # close but not certain: ask
        return CompanyMatch(None, tuple(self.refs[t] for t in sorted(close)))

    def scan(self, question: str) -> list[CompanyRef]:
        """Companies named word for word in the question, in the order they appear (our own cross-check)."""
        found: dict[str, int] = {}
        for t, start, _ in self.spans(f" {normalise(question)} "):
            found.setdefault(t, start)
        return [self.refs[t] for t, _ in sorted(found.items(), key=lambda p: p[1])]

    def spans(self, text: str) -> list[tuple[str, int, int]]:
        """Every company name written word for word in already-normalised `text`: (ticker, start, end), longest names first."""
        out: list[tuple[str, int, int]] = []
        for n, t in self._names:
            if len(n) < 3:
                continue
            for hit in re.finditer(_with_proclitic(n), text):
                if any(s < hit.end() and hit.start() < e for _, s, e in out):
                    continue
                out.append((t, hit.start(), hit.end()))
        return out


_PROCLITIC = "(?:و|ف|ب|ل|وب|ول|فب|فل)?"   # Arabic "and", "so", "with", "for" written joined to the next word


def _with_proclitic(name: str) -> str:
    """A name as a whole word, also when an Arabic proclitic is joined to it (والسويدي, لابن سينا, للتجاري)."""
    plain = re.escape(name)
    if not re.match(r"[\u0600-\u06FF]", name):
        return rf"(?<!\w){plain}(?!\w)"
    alts = [rf"{_PROCLITIC}{plain}"]
    if name.startswith("ال"):
        alts.append(rf"(?:و|ف)?لل{re.escape(name[2:])}")
    return rf"(?<!\w)(?:{'|'.join(alts)})(?!\w)"


def _word_in(needle: str, hay: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", hay) is not None


def model_key(letter: ModelLetter | None) -> str | None:
    return LETTER_TO_KEY.get(letter) if letter else None


@dataclass(frozen=True)
class DateMatch:
    """A valid prediction day, or the nearest valid days to offer."""

    date: dt.date | None
    nearest: tuple[dt.date, ...] = ()


def match_date(wanted: dt.date, valid: list[dt.date]) -> DateMatch:
    """Exact prediction day, or the nearest one before and after (never switched silently)."""
    if not valid:
        return DateMatch(None)
    if wanted in valid:
        return DateMatch(wanted)
    i = bisect.bisect_left(valid, wanted)
    near = [valid[j] for j in (i - 1, i) if 0 <= j < len(valid)]
    return DateMatch(None, tuple(sorted(set(near))))


# ── companies outside the prototype ───────────────────────────────────────────────────────────────────────
# Tickers of other EGX companies that are also ordinary words: found only when written in capitals.
_WORDLIKE = {"AMER", "ARAB", "BONY", "CERA", "CIRA", "COPR", "CRST", "ECAP", "ELEC", "ELKA", "EXPA", "FAIT", "GOUR",
             "HELI", "MCRO", "MENA", "NAHO", "ODIN", "OLFI", "POUL", "RAYA", "REAC", "ROTO", "SAUD", "SPIN", "TALM",
             "UNIP", "UNIT", "VALU"}


class Outside:
    """Real EGX companies in our database that are not among the prototype's companies.

    Used as our own cross-check, so a company named in a question is never dropped silently: if a reader (local
    or the language model) leaves it out, the answer says it is not in the prototype. Only names and tickers that
    exist in the database count; an unknown word is never treated as a company.
    """

    def __init__(self, rows: list[tuple[str, tuple[str, ...]]] = ()):   # (ticker, other names)
        self.tickers = {t.upper() for t, _ in rows}
        self._names: list[tuple[str, str]] = sorted(
            ((key, t.upper()) for t, names in rows for n in names if len(key := normalise(n)) >= 5),
            key=lambda p: -len(p[0]))

    def scan(self, question: str, ours: Companies) -> list[str]:
        """Tickers of outside companies named in the question, in order, never one of ours."""
        found: dict[str, int] = {}
        for m in re.finditer(r"(?<![A-Za-z])([A-Za-z]{3,5})(?![A-Za-z])", question):
            tok = m[1]
            up = tok.upper()
            if up in ours.refs or up not in self.tickers:
                continue
            if tok == up or up not in _WORDLIKE:
                found.setdefault(up, m.start())
        text = f" {normalise(question)} "
        taken = [(s, e) for _, s, e in ours.spans(text)]
        for n, t in self._names:
            if t in ours.refs:
                continue
            for hit in re.finditer(_with_proclitic(n), text):
                if any(s < hit.end() and hit.start() < e for s, e in taken):
                    continue
                taken.append((hit.start(), hit.end()))
                found.setdefault(t, 10_000 + hit.start())
        return [t for t, _ in sorted(found.items(), key=lambda p: p[1])]


# Capital words that are terms, currencies or common abbreviations, never a company ticker.
_KNOWN_CAPS = {
    "NDCG", "EGX", "EGP", "USD", "EUR", "GBP", "SAR", "AED", "LLM", "JAIS", "LAYA", "RMSE", "MAE", "MSE", "ISIN",
    "API", "CEO", "CFO", "CTO", "IPO", "ETF", "GDP", "CBE", "EPS", "ROE", "ROA", "FAQ", "PDF", "CSV", "URL", "USA",
    "UAE", "KSA", "IMF", "EU", "POC", "FYI", "ASAP", "THE", "AND", "NOT", "WHY", "HOW", "WHAT", "TOP", "SVM", "OLS",
    "PASS", "REJECT", "REVIEW", "NLP", "OHLC", "VWAP", "YTD", "QOQ", "YOY", "EBIT", "NAV", "AUM", "ESG", "RSI", "MACD",
}


def unknown_tickers(question: str, ours: Companies, outside: Outside) -> list[str]:
    """Ticker-like words written in capitals that are none of ours, no real EGX company and no known term.

    Bug hunt B3: on a company page, "rank of XYZW" must not be answered about the page's company. The word is
    not claimed to be a company; the answer only says it is not one of the prototype's companies. A question
    written all in capitals is skipped, since there every word looks like a ticker.
    """
    words = re.findall(r"[A-Za-z]+", question or "")
    if len(words) >= 3 and all(w.isupper() for w in words):
        return []
    found: list[str] = []
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Z]{3,5})(?![A-Za-z0-9])", question or ""):
        tok = m[1]
        if tok in ours.refs or tok in outside.tickers or tok in _KNOWN_CAPS or tok in FOREIGN_TICKERS or tok in found:
            continue
        hit = ours.match(tok)
        if hit.company or hit.candidates:   # one of ours by a short name (CIB) or a near spelling: asked about as usual
            continue
        found.append(tok)
    return found


# ── well-known companies outside Egypt ────────────────────────────────────────────────────────────────────────
# (English name, Arabic name, names and tickers to look for). Names are matched as whole words in the normalised
# question; tickers only when written in capitals. A fixed list, so nothing is guessed: any other word is left alone.
_FOREIGN: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Apple", "أبل", ("apple", "ابل"), ("AAPL",)),
    ("Microsoft", "مايكروسوفت", ("microsoft", "مايكروسوفت", "ميكروسوفت"), ("MSFT",)),
    ("Google", "جوجل", ("google", "alphabet", "جوجل", "قوقل", "غوغل"), ("GOOG", "GOOGL")),
    ("Amazon", "أمازون", ("amazon", "امازون"), ("AMZN",)),
    ("Tesla", "تسلا", ("tesla", "تسلا", "تيسلا"), ("TSLA",)),
    ("Meta", "ميتا", ("meta", "facebook", "ميتا", "فيسبوك", "فيس بوك"), ("META",)),
    ("Nvidia", "إنفيديا", ("nvidia", "انفيديا", "نفيديا"), ("NVDA",)),
    ("Netflix", "نتفليكس", ("netflix", "نتفليكس"), ("NFLX",)),
    ("Samsung", "سامسونج", ("samsung", "سامسونج", "سامسونغ"), ()),
    ("Toyota", "تويوتا", ("toyota", "تويوتا"), ()),
    ("Saudi Aramco", "أرامكو", ("aramco", "ارامكو"), ()),
    ("Alibaba", "علي بابا", ("alibaba", "علي بابا"), ("BABA",)),
    ("Intel", "إنتل", ("intel", "انتل"), ("INTC",)),
    ("Coca-Cola", "كوكاكولا", ("coca cola", "cocacola", "كوكاكولا", "كوكا كولا"), ()),
    ("PepsiCo", "بيبسيكو", ("pepsico", "pepsi", "بيبسي", "بيبسيكو"), ()),
    ("Nike", "نايكي", ("nike", "نايكي"), ("NKE",)),
    ("Walmart", "وولمارت", ("walmart", "وولمارت"), ("WMT",)),
    ("Disney", "ديزني", ("disney", "ديزني"), ()),
    ("Boeing", "بوينج", ("boeing", "بوينج", "بوينغ"), ()),
    ("Sony", "سوني", ("sony", "سوني"), ()),
    ("Uber", "أوبر", ("uber", "اوبر"), ()),
    ("IBM", "IBM", ("ibm",), ("IBM",)),
    ("Oracle", "أوراكل", ("oracle", "اوراكل"), ("ORCL",)),
    ("JPMorgan", "جي بي مورجان", ("jpmorgan", "jp morgan", "جي بي مورجان"), ("JPM",)),
    ("PayPal", "باي بال", ("paypal", "باي بال"), ("PYPL",)),
    ("Exxon Mobil", "إكسون موبيل", ("exxon", "exxonmobil", "اكسون"), ("XOM",)),
)
FOREIGN_TICKERS = {tk for *_, tks in _FOREIGN for tk in tks}


def foreign_companies(question: str, lang: str) -> list[str]:
    """Names of well-known non-Egyptian companies in the question, in the question's language, in order."""
    text = f" {normalise(question or '')} "
    found: dict[str, int] = {}
    for en, ar, names, tickers in _FOREIGN:
        label = ar if lang == "ar" else en
        for n in names:
            hit = re.search(_with_proclitic(normalise(n)), text)
            if hit:
                found.setdefault(label, hit.start())
        for tk in tickers:
            hit = re.search(rf"(?<![A-Za-z0-9]){tk}(?![A-Za-z0-9])", question or "")
            if hit:
                found.setdefault(label, hit.start())
    return [n for n, _ in sorted(found.items(), key=lambda p: p[1])]
