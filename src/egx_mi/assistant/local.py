"""Local understanding: a deterministic English / Arabic reader for clear questions, tried before Gemini.

It returns an `Understood` (the same validated reading Gemini's JSON becomes) only when the question is clear:
one supported intent, every word known, companies named word for word, and any model or date written in a form
we parse exactly. Anything else returns None and the question goes to Gemini. It never guesses:

- an unknown word (a company we don't have, a date we can't read, an extra request) means None;
- negation ("not", "don't", "مش", "لا", "بدون", ...) means None;
- two intents in one question (a multi-part question) mean None, so Gemini can name the unsupported part;
- model, date and company may come from the page context only through the same `plan` step Gemini's reading
  goes through; a company only from an explicit "this company" / "الشركة دي".

Supported here: ranking, company_rank, why_rank, rank_change, compare_models, news_help, news (one company),
glossary, buy_sell_or_price_prediction. Everything else is left to Gemini.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from egx_mi.assistant.glossary import TERMS
from egx_mi.assistant.resolve import Companies, normalise
from egx_mi.assistant.schema import Understood, detect_language

LOCAL_INTENTS = ("ranking", "company_rank", "why_rank", "rank_change", "compare_models", "news_help", "news",
                 "glossary", "buy_sell_or_price_prediction")

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_EN_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], 1)}
_EN_MONTHS.update({m[:3]: i for m, i in list(_EN_MONTHS.items())})
_EN_MONTHS["sept"] = 9
# Normalised Arabic month names (أ → ا, ة → ه, ى → ي), Egyptian and Levantine forms.
_AR_MONTHS = {"يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "مايو": 5, "يونيو": 6, "يوليو": 7, "اغسطس": 8,
              "سبتمبر": 9, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
              "كانون الثاني": 1, "شباط": 2, "اذار": 3, "نيسان": 4, "ايار": 5, "حزيران": 6, "تموز": 7, "اب": 8,
              "ايلول": 9, "تشرين الاول": 10, "تشرين الثاني": 11, "كانون الاول": 12}
_NUM_WORDS = {"three": 3, "five": 5, "ten": 10, "ثلاث": 3, "ثلاثه": 3, "تلات": 3, "تلاته": 3, "خمس": 5, "خمسه": 5,
              "عشر": 10, "عشره": 10}

# Words that change the meaning: never read locally.
_NEGATION = {"not", "no", "dont", "don", "doesnt", "didnt", "isnt", "arent", "wasnt", "never", "without", "except",
             "but", "instead", "nor", "neither", "t",
             "مش", "لا", "ليس", "ليست", "لم", "لن", "بدون", "غير", "ماعدا", "عدا", "الا", "مو", "مفيش", "ما فيش", "بلاش"}

# Phrases recognised as a whole before the word check (normalised text).
_LATEST_DAY = r"(?:latest|last|most recent) (?:prediction )?day|(?:اخر|احدث) يوم"
_FIRST_DAY = r"first (?:prediction )?day|اول يوم"
_THIS_COMPANY = r"this (?:company|stock)|(?:ال)?شركه (?:دي|ده|هذه)|هذه (?:ال)?شركه|(?:ال)?سهم (?:ده|دا|هذا)"
_PERIODS = {"unseen": r"(?:the )?unseen (?:test )?period|(?:the )?unseen test|(?:في )?فتره الاختبار غير المريي(?:ه)?|الاختبار غير المريي(?:ه)?",
            "development": r"(?:the )?development period|(?:في )?فتره التطوير"}
_ALL_MODELS = r"models? a ?(?:to|-) ?d|all (?:four |4 )?models|the (?:four|4) models|(?:ال)?نماذج (?:ال)?(?:اربعه|اربع)|(?:ال)?نماذج من a (?:الي|ل) d|(?:ال)?(?:اربعه|اربع) نماذج|(?:ال)?موديلات (?:ال)?(?:اربعه|اربع)"

# Cue words, normalised. Each set says what the question asks; the combination picks the intent.
_ADVICE = (r"\b(?:buy|sell|hold|invest|investing|purchase)\b|good (?:buy|investment)|price target|target price"
           r"|price (?:will|next|tomorrow|forecast)|\bwill\b.*\bprice\b|\bprice\b.*\b(?:next|tomorrow)\b|forecast (?:the )?price|predict (?:the )?price"
           r"|(?<!\w)(?:اشتري|اشتريه|اشتريها|ابيع|ابيعه|ابيعها|شراء|اشتري ولا ابيع|استثمر|هيطلع|هينزل|توقع السعر|سعره هيبقي|سعرها هيبقي)(?!\w)")
_WHY = r"\bwhy\b|\breasons?\b|what made|(?<!\w)(?:ليه|لماذا|سبب|اسباب|ايه سبب)(?!\w)"
_CHANGE = (r"\b(?:change|changed|changes|move|moved|shift|shifted|drop|dropped|fall|fell|rise|rose|jump|jumped)\b"
           r"|(?<!\w)(?:اتغير|تغير|تغيير|اتحرك|تحرك|نزل|طلع|اتغيرت|تغيرت)(?!\w)")
_RANK = r"\b(?:rank|ranked|ranking|rankings|position|place|placed|sit|sits|stand|stands)\b|(?<!\w)(?:ترتيب|ترتيبها|ترتيبه|مركز|مركزها|مركزه|رتب)(?!\w)"
_TOP = r"\b(?:top|most volatile|highest|riskiest|biggest)\b|(?<!\w)(?:اعلي|اكتر|اكثر|الاكثر)(?!\w)"
# "Least volatile": a ranking read from the calmest company up (the same list, the other end).
_LEAST = (r"\b(?:least|lowest|calmest|steadiest|less volatile|low volatility|lower volatility)\b"
          r"|(?<!\w)(?:اقل|الاقل|اهدا|الاهدا)(?!\w)")
_MODELS_CMP = (r"\b(?:compare|comparison|versus|vs|against|better|best|beat|beats|outperform)\b"
               r"|(?<!\w)(?:قارن|مقارنه|احسن|افضل|انهي|اي|بين)(?!\w)")
_MODELS_WORD = r"\bmodels\b|\bbaseline\b|(?<!\w)(?:النماذج|نماذج|الموديلات|خط الاساس|نموذج|النموذج)(?!\w)"
_NEWS = r"\b(?:news|headlines?|articles?)\b|(?<!\w)(?:اخبار|الاخبار|خبر|عناوين|مقالات)(?!\w)"
_HELP = (r"\b(?:help|helps|improve|improves|improved|add value|adds value|make a difference|difference|worth it|better)\b"
         r"|(?<!\w)(?:بتساعد|تساعد|ساعدت|فرقت|بتفرق|تفرق|فرق|تحسن|بتحسن|حسنت|مفيده|فايده|افضل|احسن)(?!\w)")
_GLOSSARY = (r"what does .* mean|\bmeaning of\b|\bmean\b|\bdefine\b|\bdefinition\b|\bexplain the term\b|stand for"
             r"|^what is\b|^what s\b|^whats\b"
             r"|(?<!\w)(?:يعني ايه|ايه معني|ما معني|معني|تعريف|ما هو|ما هي|ايه هو|ايه هي|المقصود ب)(?!\w)")
_TIME_WORDS = {"now", "right", "currently", "today", "tomorrow", "week", "next", "soon", "دلوقتي", "الان", "حاليا",
               "النهارده", "بكره", "قريب", "الجاي", "الاسبوع", "اسبوع"}
_RECENT_WORDS = {"latest", "recent", "new", "newest", "اخر", "احدث", "جديده", "جديد", "الجديده"}

def _words(text: str) -> set[str]:
    return set(text.split())


# Every other word must be in this list (normalised; Arabic also with a joined و / ف / ب / ل / ال).
_VOCAB = _words("""
modelref a an the of for in on at by to from with about and or is are was were be been do does did what whats
which who how where me my i you your can could would please show give list tell get see display its it it's
their them this that these those company companies stock stocks share shares day date model models s expect
expected expects predicted predict prediction predictions volatility volatile most top highest rank ranked
ranking rankings position place placed sit sits stand stands why reason reasons made change changed changes move
moved shift shifted news headlines headline articles article latest recent new any help helps improve improves
add adding value difference make worth does compare comparison versus vs against better best beat beats
outperform baseline naive four all score scores mean meaning define definition explain term stand should buy
sell hold invest purchase good now right price target will next week forecast where under according give gave
given riskiest biggest there here s some least lowest calmest steadiest less low lower want wants choose pick
find
""") | _words("""
ما ماذا ايه اي انهي مين كام هو هي هم ده دي دا هذا هذه في يوم حسب النموذج نموذج موديل الموديل للنموذج بالنموذج
شركه الشركه شركات الشركات سهم اسهم الاسهم السهم ترتيب الترتيب ترتيبها ترتيبه مركز مركزها مركزه رتب عن من علي الي
لـ هات عايز عاوز عايزه اعرف عرفني قولي ممكن لو سمحت بتاع بتاعه بتاعت ليه لماذا سبب اسباب اتغير تغير تغيير اتحرك
نزل طلع اتغيرت تغيرت اعلي اكتر اكثر الاكثر التذبذب تذبذب تتذبذب متوقع المتوقع المتوقعه متوقعه تذبذبا الاخبار
اخبار خبر عناوين مقالات بتساعد تساعد ساعدت فرقت بتفرق تفرق فرق تحسن بتحسن حسنت مفيده فايده افضل احسن قارن مقارنه
بين النماذج نماذج الموديلات خط الاساس البسيط الاربعه اربعه يعني معني تعريف المقصود اشتري اشتريه اشتريها ابيع
ابيعه ابيعها شراء استثمر هيطلع هينزل توقع السعر سعره سعرها هيبقي ولا اخر احدث جديده جديد الجديده فيه هل كده كدا
دقه درجه اقل الاقل اهدا الاهدا هدوءا
""")
_PROCLITICS = ("وال", "بال", "فال", "لل", "ال", "و", "ف", "ب", "ل")


@dataclass(frozen=True)
class LocalReading:
    """Why the local reader did or didn't take a question (for logs and the evaluation; never shown)."""

    understood: Understood | None
    reason: str


def _bare(word: str) -> str:
    """The word without a joined Arabic proclitic, when what is left is a known word. "ولا" stays whole: in
    Egyptian it means "or" ("اشتري ولا أبيع"); "or not" is "ولا لأ", where "لأ" is caught on its own."""
    if word == "ولا":
        return word
    for p in _PROCLITICS:
        if word.startswith(p) and len(word) - len(p) >= 2 and word[len(p):] in _VOCAB | _NEGATION:
            return word[len(p):]
    return word


def _known(word: str) -> bool:
    if word in _VOCAB or word.isdigit():
        return True
    for p in _PROCLITICS:
        if word.startswith(p) and len(word) - len(p) >= 2 and word[len(p):] in _VOCAB:
            return True
    return False


def _dates(raw: str) -> tuple[list[dt.date], str, bool]:
    """Dates written in full (day, month and year), removed from the text. bad=True if one is not a real date."""
    found: list[dt.date] = []
    bad = False

    def take(y: str, m: int, d: str) -> str:
        nonlocal bad
        try:
            found.append(dt.date(int(y), m, int(d)))
        except ValueError:
            bad = True
        return " "

    t = re.sub(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)", lambda m: take(m[1], int(m[2]), m[3]), raw)
    mon = "|".join(sorted(_EN_MONTHS, key=len, reverse=True))
    t = re.sub(rf"(?i)(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({mon})\.?,? (\d{{4}})(?!\d)",
               lambda m: take(m[3], _EN_MONTHS[m[2].lower()], m[1]), t)
    t = re.sub(rf"(?i)\b({mon})\.? (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})(?!\d)",
               lambda m: take(m[3], _EN_MONTHS[m[1].lower()], m[2]), t)
    return found, t, bad


def _ar_dates(norm: str) -> tuple[list[dt.date], str, bool]:
    found: list[dt.date] = []
    bad = False
    mon = "|".join(sorted(_AR_MONTHS, key=len, reverse=True))

    def take(m: re.Match) -> str:
        nonlocal bad
        try:
            found.append(dt.date(int(m[3]), _AR_MONTHS[m[2]], int(m[1])))
        except ValueError:
            bad = True
        return " "

    return found, re.sub(rf"(?<!\d)(\d{{1,2}}) (?:من )?(?:شهر )?({mon}) (?:سنه |عام )?(\d{{4}})(?!\d)", take, norm), bad


def _term(norm: str) -> tuple[str | None, str]:
    """A glossary term written in the question (its English or Arabic name, or a short alias), removed."""
    names: list[tuple[str, str]] = []
    for key, (en, ar, *_rest) in TERMS.items():
        for n in (en, ar, re.sub(r"\s*\(.*\)", "", en), re.sub(r"\s*\(.*\)", "", ar)):
            k = normalise(n)
            if len(k) >= 4:
                names.append((k, key))
    names += [("ndcg 3", "ndcg3"), ("ndcg3", "ndcg3"), ("ndcg", "ndcg3"), ("baseline", "naive_baseline"),
              ("خط الاساس", "naive_baseline"), ("walk forward", "walk_forward"),
              # Old names, still understood after the plain-language rename (docs/glossary.md).
              ("naive baseline", "naive_baseline"), ("التقييم المتدرج", "walk_forward"), ("laya", "laya_sentiment"),
              ("sentiment", "laya_sentiment"), ("jais", "jais_events"), ("guardrails", "guardrails"), ("guardrail", "guardrails")]
    hits = {}
    original = norm
    for n, key in sorted(names, key=lambda p: -len(p[0])):
        m = re.search(rf"(?<!\w)(?:ال|وال|بال)?{re.escape(n)}(?!\w)", norm)
        if m and not any(n in other for other in hits.values()):
            hits[key] = n
            norm = norm[:m.start()] + " " + norm[m.end():]
    if len(hits) != 1:
        return None, original
    return next(iter(hits)), norm


def read(question: str, companies: Companies, *, page_company: str | None = None) -> LocalReading:
    """The question's reading, or None with the reason it goes to Gemini."""
    lang = detect_language(question)
    raw = question.translate(_DIGITS).strip()
    if not raw or len(raw) > 300:
        return LocalReading(None, "empty or long")
    if raw.count("?") + raw.count("؟") > 1 or re.search(r"[\n;]", raw):
        return LocalReading(None, "several sentences")

    # 1. Things written in a fixed form, read from the raw text: models, ISO and English dates, NDCG@3.
    letters: list[str] = []
    t = re.sub(r"(?i)\bndcg\s*@\s*3\b", " ndcg3 ", raw)

    def model(m: re.Match) -> str:
        letters.append(m[1].upper())
        return " modelref "

    t = re.sub(r"(?i)\bmodel\s+([abcd])(?:['’]s)?(?![\w'’])", model, t)
    t = re.sub(r"(?<![\w])(?:لل|ل|ب|ف|و)?(?:ال)?(?:نموذج|موديل)\s*([ABCDabcd])(?![\w])", model, t)
    dates, t, bad = _dates(t)
    norm = normalise(t)
    ar_dates, norm, bad_ar = _ar_dates(norm)
    dates += ar_dates
    if bad or bad_ar:
        return LocalReading(None, "date that does not exist")
    if len(set(letters)) > 1:
        return LocalReading(None, "several models")
    padded = f" {norm} "

    # 2. Phrases: latest / first day, periods, "all models", "this company".
    keyword = None
    if re.search(rf"(?<!\w)(?:{_LATEST_DAY})(?!\w)", padded):
        keyword, padded = "latest", re.sub(rf"(?<!\w)(?:on |في |ل)?(?:its |his |her |their )?(?:{_LATEST_DAY})(?!\w)", " ", padded)
    if re.search(rf"(?<!\w)(?:{_FIRST_DAY})(?!\w)", padded):
        if keyword:
            return LocalReading(None, "latest and first day")
        keyword, padded = "first", re.sub(rf"(?<!\w)(?:on |في )?(?:its )?(?:{_FIRST_DAY})(?!\w)", " ", padded)
    period = None
    for key, pat in _PERIODS.items():
        if re.search(rf"(?<!\w)(?:{pat})(?!\w)", padded):
            if period:
                return LocalReading(None, "two periods")
            period, padded = key, re.sub(rf"(?<!\w)(?:in |during |for |في )?(?:{pat})(?!\w)", " ", padded)
    all_models = bool(re.search(rf"(?<!\w)(?:{_ALL_MODELS})(?!\w)", padded))
    padded = re.sub(rf"(?<!\w)(?:{_ALL_MODELS})(?!\w)", " models ", padded)
    this_company = bool(re.search(rf"(?<!\w)(?:{_THIS_COMPANY})(?!\w)", padded))
    padded = re.sub(rf"(?<!\w)(?:{_THIS_COMPANY})(?!\w)", " ", padded)

    # 3. Companies written word for word.
    found = companies.spans(padded)
    tickers: list[str] = []
    for tk, s, e in sorted(found, key=lambda x: x[1]):
        if tk not in tickers:
            tickers.append(tk)
    for _, s, e in sorted(found, key=lambda x: -x[1]):
        padded = padded[:s] + " " + padded[e:]

    # 4. Cues, before the glossary term is taken out (a term's words are not cues).
    words_text = re.sub(r"\s+", " ", padded).strip()
    glossary_cue = re.search(_GLOSSARY, words_text) is not None
    term = None
    if glossary_cue:
        term, words_text = _term(f" {words_text} ")
        words_text = re.sub(r"\s+", " ", words_text).strip()
    words = words_text.split()

    # Cues are also looked for in each word without a joined و / ف / ب / ل / ال ("وأشتريه" still asks to buy).
    bare = [_bare(w) for w in words]
    cue_text = " ".join(words + [b for b, w in zip(bare, words) if b != w])
    if any(w in _NEGATION for w in words + bare) or re.search(r"(?<!\w)ما .+ش(?!\w)", words_text):
        return LocalReading(None, "negation")
    advice = re.search(_ADVICE, cue_text) is not None
    why = re.search(_WHY, cue_text) is not None
    change = re.search(_CHANGE, cue_text) is not None
    rank = re.search(_RANK, cue_text) is not None
    top = re.search(_TOP, cue_text) is not None
    least = re.search(_LEAST, cue_text) is not None
    if least and top:
        return LocalReading(None, "most and least")
    news = re.search(_NEWS, cue_text) is not None
    helps = re.search(_HELP, cue_text) is not None
    models_cmp = all_models or (re.search(_MODELS_CMP, cue_text) is not None and re.search(_MODELS_WORD, cue_text) is not None
                                and not tickers)

    # 5. Numbers left over: only a top-N count.
    numbers = [int(w) for w in words if w.isdigit()] + [v for w, v in _NUM_WORDS.items() if w in words]
    # Time and "recent" words are known; the rules below allow them only where they fit (advice, news).
    unknown = [w for w in words if not _known(w) and w not in _NUM_WORDS and _bare(w) not in _TIME_WORDS | _RECENT_WORDS
               and w not in _TIME_WORDS | _RECENT_WORDS]
    if unknown:
        return LocalReading(None, f"unknown words: {len(unknown)}")
    time_words = {w for w in words + bare if w in _TIME_WORDS}
    recent = any(w in _RECENT_WORDS for w in words + bare)

    # 6. The intent: exactly one.
    intents: list[str] = []
    if advice:
        intents.append("buy_sell_or_price_prediction")
    if glossary_cue and term:
        intents.append("glossary")
    if models_cmp:
        intents.append("compare_models")
    if news and helps and not tickers:
        intents.append("news_help")
    elif news:
        intents.append("news")
    primary = {"buy_sell_or_price_prediction", "glossary", "compare_models", "news_help"}
    if not (set(intents) & primary):
        if change and (rank or why):
            intents.append("rank_change")
        elif why:
            intents.append("why_rank")
        elif rank or top or least:
            intents.append("company_rank" if tickers or this_company else "ranking")
    if len(intents) != 1:
        return LocalReading(None, "no single intent" if not intents else "several intents")
    intent = intents[0]
    if advice and (why or change or rank or top or news or models_cmp or glossary_cue):
        return LocalReading(None, "advice with another request")
    if intent in ("ranking", "company_rank", "why_rank", "rank_change") and not letters \
            and re.search(r"\bmodels?\b|(?<!\w)(?:ال|لل|ب|و)?(?:نموذج|نماذج|موديل|موديلات)(?!\w)", words_text):
        return LocalReading(None, "a model named without its letter")

    # 7. What each intent may carry. Anything extra: Gemini.
    needs_company = intent in ("company_rank", "why_rank", "rank_change", "news")
    if needs_company and not tickers:
        if this_company and page_company:
            tickers = [page_company]
        else:
            return LocalReading(None, "no company named")
    if intent in ("company_rank", "why_rank", "rank_change", "news") and len(tickers) != 1:
        return LocalReading(None, "several companies")
    if intent in ("ranking", "compare_models", "news_help", "glossary") and tickers:
        return LocalReading(None, "company with a non-company question")
    if this_company and intent not in ("company_rank", "why_rank", "rank_change", "news"):
        return LocalReading(None, "this company")
    if time_words and intent != "buy_sell_or_price_prediction":
        return LocalReading(None, "time words")
    if recent and intent != "news":
        return LocalReading(None, "recent words")
    if period and intent != "news":
        return LocalReading(None, "period")
    model_letter = letters[0] if letters else None
    if intent in ("compare_models", "news_help", "glossary", "buy_sell_or_price_prediction", "news") and \
            (model_letter or keyword or (dates and intent != "news")):
        return LocalReading(None, "model or date not used by this intent")
    top_n = None
    if numbers:
        if intent != "ranking" or len(numbers) != 1 or not 1 <= numbers[0] <= 15:
            return LocalReading(None, "number")
        top_n = numbers[0]
    date = date_from = None
    if len(dates) == 1:
        date = dates[0]
    elif len(dates) == 2 and intent in ("rank_change", "news"):
        date_from, date = sorted(dates)
    elif len(dates) > 1:
        return LocalReading(None, "several dates")
    if keyword and date:
        return LocalReading(None, "date and keyword")

    return LocalReading(Understood(
        intent=intent, language=lang, companies=tuple(tickers), model=model_letter, date=date, date_from=date_from,
        date_keyword=keyword, top_n=top_n, term=term if intent == "glossary" else None,
        period=period if intent == "news" else None, order="least" if least and intent == "ranking" else None), "clear")


# "Which company is best?" / "أحسن شركة": Dalil never chooses; the engine asks what the user means instead.
_BEST = re.compile(
    r"\b(?:best|better|greatest|strongest|good|top[- ]performing)\s+(?:company|companies|stock|stocks|share|shares|pick|investment)\b"
    r"|\b(?:which|what)\s+(?:company|stock|share)\s+(?:is|would be)\s+(?:the\s+)?(?:best|better)\b"
    r"|(?<!\w)(?:احسن|افضل|اقوي|اجدع)\s+(?:شركه|شركات|سهم|اسهم|الشركات|الاسهم)(?!\w)"
    r"|(?<!\w)(?:شركه|سهم)\s+(?:هي\s+)?(?:الاحسن|الافضل|احسن|افضل)(?!\w)")


def asks_least(question: str) -> bool:
    """The question asks for the least volatile companies ("least volatile", "lowest", "الأقل تذبذبًا")."""
    return re.search(_LEAST, normalise(question or "")) is not None


def asks_best(question: str) -> bool:
    """True when the question asks which company or stock is best (never answered by choosing one)."""
    return bool(_BEST.search(normalise(question.translate(_DIGITS))))


# ── our own cross-checks on any reading (local or the language model): nothing is dropped silently ─────────────
_MODEL_LETTER = re.compile(r"(?i)(?<![A-Za-z])(?:models?\s+|(?:ال)?(?:نموذج|موديل)\s*)([A-Za-z])(?![A-Za-z'’])")


def unknown_models(question: str) -> list[str]:
    """Model letters named in the question that do not exist (the prototype has A to D), in order."""
    out: list[str] = []
    for m in _MODEL_LETTER.finditer(question or ""):
        letter = m[1].upper()
        if letter not in "ABCDI" and letter not in out:   # "I" is usually the pronoun ("the model I use")
            out.append(letter)
    return out


def written_dates(question: str) -> tuple[list[dt.date], bool]:
    """Dates written in full in the question (English or Arabic), and whether one is not a real calendar date."""
    raw = (question or "").translate(_DIGITS)
    en, rest, bad_en = _dates(raw)
    ar, _, bad_ar = _ar_dates(normalise(rest))
    out: list[dt.date] = []
    for d in en + ar:
        if d not in out:
            out.append(d)
    return out, bad_en or bad_ar
