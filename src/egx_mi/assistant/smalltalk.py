"""Small talk, answered locally with fixed replies: never sent to Gemini.

Greetings, how are you, thanks, goodbye, who are you, the name's meaning, who made Dalil, are you human, how Dalil
works, compliments, laughter, ok, complaints and help, in English, Arabic, Egyptian Arabic and Arabic in English
letters ("ezayak", "shokran"), with stretched letters ("hiiii") and emojis.

- `split(message)` finds small talk at the start or end of a message and returns what is left: a greeting in front
  of a real question gets a short greeting and the real answer; small talk never hides a question.
- `reply(kind, lang, last)` picks one of 3-4 fixed replies per kind, never the one given last.
- The user's first name is never seen here: greeting replies carry a "{name}" form that the browser fills in, at
  most once per conversation, so the name never reaches the API or Gemini.
- Dalil says plainly that it is a digital assistant, that Gemini may help understand questions, and never claims
  feelings.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

# ── reading ────────────────────────────────────────────────────────────────────────────────────────────────
_AR_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")   # harakat and tatweel


EMOJI = {"👋": " hi ", "🙋": " hi ", "🙏": " thanks ", "👍": " ok ", "👌": " ok ", "✅": " ok ", "😂": " haha ",
         "🤣": " haha ", "😄": " haha ", "😆": " haha ", "😅": " haha ", "❤": " great ", "🔥": " great ",
         "👏": " great ", "💯": " great ", "😍": " great ", "😡": " bad bot ", "👎": " bad bot "}


def _emoji(text: str) -> str:
    """Emojis that carry small talk become words; the rest are dropped later with other symbols."""
    for e, w in EMOJI.items():
        text = text.replace(e, w)
    return text


def _norm(text: str) -> str:
    s = _emoji(text).lower()
    s = _AR_DIACRITICS.sub("", s)
    s = s.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي", "’": "'",
                                   "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7",
                                   "٨": "8", "٩": "9"}))
    s = s.replace("'", "")
    # Emojis, punctuation and symbols become spaces; letters (Latin or Arabic) and digits (Arabizi 2, 3, 5, 7) stay.
    s = re.sub(r"[^\w\s]|_", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _pattern(phrase: str) -> str:
    """A phrase as a regex that accepts stretched letters: 'hello' matches 'helloooo', 'heloo', 'hhello'."""
    words = []
    for w in _norm(phrase).split():
        collapsed = re.sub(r"(.)\1+", r"\1", w)
        words.append("".join(re.escape(c) + "+" for c in collapsed))
    return r"\s*".join(words) if len(words) == 1 else r"\s+".join(words)


# Ordered from the most to the least specific: the first kind found in a message decides the reply.
PHRASES: dict[str, tuple[str, ...]] = {
    "salam": ("السلام عليكم", "سلام عليكم", "السلام عليكم ورحمه الله", "السلام عليكم ورحمه الله وبركاته",
              "assalamu alaikum", "assalamualaikum", "salam alaikum", "salamu alaikum", "salam alaykum",
              "el salamo 3aleko", "salamo 3aleko", "salam 3alekom", "salam 3aleko", "asalamo alaykom"),
    "complaint": ("you are stupid", "youre stupid", "you are useless", "youre useless", "useless", "stupid bot",
                  "you suck", "this is wrong", "thats wrong", "that is wrong", "wrong answer", "not helpful",
                  "you are dumb", "youre dumb", "dumb", "idiot", "terrible", "bad bot", "you are bad",
                  "انت غبي", "غبي", "فاشل", "انت فاشل", "مش مفيد", "مش فاهم حاجه", "وحش", "اجابه غلط", "غلط",
                  "مالكش لازمه", "ghaby", "enta ghaby", "fashel", "mesh mofeed"),
    "are_you_human": ("are you human", "are you a human", "are you a bot", "are you a robot", "are you real",
                      "are you chatgpt", "are you chat gpt", "are you gpt", "are you gemini", "are you an ai",
                      "are you ai", "is this a bot", "are you a person",
                      "انت انسان", "انت بني ادم", "انت بوت", "انت روبوت", "انت حقيقي", "انت شات جي بي تي",
                      "انت chatgpt", "انت جيميناي", "انت ذكاء اصطناعي", "enta bot", "enta insan", "inta bot",
                      "enta robot", "enta chatgpt"),
    "who_made_you": ("who made you", "who created you", "who built you", "who developed you", "who designed you",
                     "who programmed you", "who is behind you", "مين عملك", "مين صنعك", "من صنعك", "من طورك",
                     "مين طورك", "مين برمجك", "من برمجك", "من صممك", "مين صممك", "meen 3amalak", "min 3amalak",
                     "meen 3emlak"),
    "name_meaning": ("what does dalil mean", "what does your name mean", "why are you called dalil",
                     "why dalil", "meaning of dalil", "what is the meaning of dalil", "what does the name dalil mean",
                     "يعني ايه دليل", "معني دليل", "ما معني اسمك", "ما معني دليل", "ليه اسمك دليل", "اسمك معناه ايه",
                     "لماذا اسمك دليل", "ya3ni eh dalil", "dalil ya3ni eh"),
    "who_are_you": ("who are you", "what are you", "what is dalil", "who is dalil", "introduce yourself",
                    "tell me about yourself", "انت مين", "مين انت", "من انت", "انت ايه", "ما هو دليل", "مين دليل",
                    "عرفني بنفسك", "عرف نفسك", "enta meen", "inta min", "meen enta", "enta min"),
    "how_work": ("how do you work", "how does dalil work", "how do you answer", "where do your answers come from",
                 "how do you get your answers", "how does this work", "ازاي بتشتغل", "بتشتغل ازاي", "كيف تعمل",
                 "ازاي بتجاوب", "بتجيب الاجابات منين", "بتجيب المعلومات منين", "كيف تجيب", "bteshtaghal ezay",
                 "ezay bteshtaghal"),
    "how_are_you": ("how are you", "how r u", "how are u", "hows it going", "how is it going", "how are things",
                    "how are you doing", "how do you do", "whats up", "what is up", "sup", "wassup",
                    "كيف حالك", "كيفك", "ازيك", "ازيكم", "عامل ايه", "عامله ايه", "اخبارك ايه", "ايه الاخبار",
                    "اخبارك", "شلونك", "ezayak", "ezayek", "ezzayak", "izzayak", "3amel eh", "3amla eh",
                    "akhbarak eh", "kifak", "keefak"),
    "thanks": ("thanks", "thank you", "thx", "ty", "thank u", "thanks a lot", "thank you so much", "many thanks",
               "appreciate it", "cheers", "شكرا", "شكرا جزيلا", "متشكر", "متشكرين", "تسلم", "تسلمي", "تسلم ايدك",
               "الف شكر", "مرسي", "شكرا يا دليل", "shokran", "shukran", "merci", "mersi", "tslam", "teslam",
               "motashakker", "shokran gazilan"),
    "goodbye": ("bye", "goodbye", "good bye", "see you", "see ya", "see you later", "good night", "take care",
                "bye bye", "مع السلامه", "باي", "تصبح علي خير", "اشوفك بعدين", "سلام عليكم ومع السلامه",
                "يلا باي", "ma3a elsalama", "ma3 elsalama", "yalla bye", "tesba7 3ala 5eer"),
    "help": ("help", "help me", "i need help", "can you help", "can you help me", "ساعدني", "مساعده",
             "محتاج مساعده", "ممكن تساعدني", "عايز مساعده", "sa3edni", "help ya dalil"),
    "compliment": ("you are great", "youre great", "you are smart", "youre smart", "good job", "well done",
                   "nice", "awesome", "great", "amazing", "love it", "i love it", "perfect", "excellent",
                   "nice work", "great job", "brilliant",
                   "شاطر", "برافو", "جميل", "رائع", "ممتاز", "حلو", "تحفه", "عظيم", "جامد", "انت شاطر",
                   "حلو اوي", "gamed", "helw", "bravo", "ente shater", "enta shater", "shater"),
    "laughter": ("haha", "hahaha", "lol", "lmao", "hehe", "هههه", "ههه", "خخخ", "هه"),
    "greeting": ("hi", "hello", "hey", "hiya", "hey there", "hi there", "hello there", "good morning",
                 "good evening", "good afternoon", "morning", "yo", "greetings", "مرحبا", "مرحبا بك", "اهلا",
                 "اهلا وسهلا", "اهلين", "هاي", "هلا", "صباح الخير", "مساء الخير", "صباح النور", "ahlan", "marhaba",
                 "hala", "sabah el kheir", "sabah elkheir", "sabah el 5eer", "masa el kheir", "salam", "سلام"),
    "ok": ("ok", "okay", "k", "alright", "sure", "fine", "got it", "i see", "cool", "understood", "noted",
           "تمام", "ماشي", "اوكي", "اوك", "طيب", "حاضر", "فهمت", "تمام كده", "tamam", "mashy", "mashi", "tayeb",
           "okk"),
}
# Words that may surround small talk without making it a question ("thanks a lot Dalil!").
FILLERS = ("dalil", "ya dalil", "دليل", "يا دليل", "please", "plz", "pls", "so much", "a lot", "very much", "again",
           "جدا", "كتير", "اوي", "خالص", "قوي", "بجد", "friend", "man", "bro", "يا صاحبي", "يا باشا", "there", "too",
           "oh", "ah", "wow", "و", "and")
# Kinds that may stand in front of a real question (and are then acknowledged briefly), or after it.
LEADING = ("salam", "greeting", "how_are_you", "thanks", "ok", "compliment", "laughter")
TRAILING = ("thanks", "ok")
_KINDS = tuple(PHRASES)
_RX = {k: [re.compile(rf"(?<![\w]){_pattern(p)}(?![\w])") for p in sorted(ps, key=len, reverse=True)]
       for k, ps in PHRASES.items()}
_FILLER_RX = [re.compile(rf"(?<![\w]){_pattern(p)}(?![\w])") for p in sorted(FILLERS, key=len, reverse=True)]


# Arabic written in English letters: small talk in it is answered in Arabic.
ARABIZI = {"ezayak", "ezayek", "ezzayak", "izzayak", "3amel", "3amla", "akhbarak", "kifak", "keefak", "shokran",
           "shukran", "tslam", "teslam", "motashakker", "mersi", "ahlan", "marhaba", "hala", "sabah", "masa", "ma3a",
           "ma3", "yalla", "tesba7", "sa3edni", "meen", "enta", "inta", "ente", "ghaby", "fashel", "mesh", "gamed",
           "helw", "shater", "tamam", "mashy", "mashi", "tayeb", "ya3ni", "bteshtaghal", "ezay", "insan", "gazilan",
           "3amalak", "3emlak", "elsalama", "elkheir", "5eer", "kheir"}


def arabizi(message: str) -> bool:
    """True when the message is written in Arabic with English letters ("ezayak", "shokran ya dalil")."""
    return any(re.sub(r"(.)\1+", r"\1", w) in {re.sub(r"(.)\1+", r"\1", a) for a in ARABIZI}
               for w in _norm(message).split())


@dataclass(frozen=True)
class Split:
    kinds: tuple[str, ...] = ()     # small talk found, most specific first
    rest: str = ""                  # what is left to answer as a question ("" = the whole message was small talk)
    lead: str | None = None         # the kind to acknowledge in front of the real answer (a greeting), if any

    @property
    def whole(self) -> bool:
        return bool(self.kinds) and not self.rest

    @property
    def kind(self) -> str | None:
        return self.kinds[0] if self.kinds else None


def split(message: str) -> Split:
    """Small talk in a message: the whole message, or at its start / end with a question left over."""
    norm = _norm(message)
    if not norm or len(norm) > 160:
        return Split()
    # The whole message: every word is small talk or filler.
    found: list[str] = []
    left = norm
    for kind in _KINDS:
        for rx in _RX[kind]:
            if rx.search(left):
                left = rx.sub(" ", left)
                if kind not in found:
                    found.append(kind)
    for rx in _FILLER_RX:
        left = rx.sub(" ", left)
    if found and not left.strip():
        return Split(tuple(sorted(found, key=_KINDS.index)))
    # Small talk in front of (or after) a question: strip it from the original text, keep the question as typed.
    rest, kinds = _emoji(message).strip(), []
    for _ in range(3):
        changed = False
        head = _strip_head(rest, kinds)
        if head is not None:
            rest, changed = head, True
        tail = _strip_tail(rest, kinds)
        if tail is not None:
            rest, changed = tail, True
        if not changed:
            break
    if not kinds or not _norm(rest):
        return Split()
    lead = next((k for k in ("salam", "greeting", "how_are_you") if k in kinds), None)
    return Split(tuple(sorted(kinds, key=_KINDS.index)), rest.strip(), lead)


def _strip_head(text: str, kinds: list[str]) -> str | None:
    """Remove one small-talk phrase (and fillers) at the start of the original text, if there is one."""
    for kind in LEADING:
        for phrase in sorted(PHRASES[kind], key=len, reverse=True):
            m = re.match(rf"^[\W_]*{_raw_pattern(phrase)}(?![\w])[\W_]*", text, flags=re.IGNORECASE)
            if m:
                kinds.append(kind) if kind not in kinds else None
                rest = text[m.end():]
                for filler in ("ya dalil", "dalil", "يا دليل", "دليل"):
                    rest = re.sub(rf"^{re.escape(filler)}(?![\w])[\W_]*", "", rest, flags=re.IGNORECASE)
                return rest
    return None


def _strip_tail(text: str, kinds: list[str]) -> str | None:
    for kind in TRAILING:
        for phrase in sorted(PHRASES[kind], key=len, reverse=True):
            m = re.search(rf"(?<![\w])[\W_]*{_raw_pattern(phrase)}(?:\s+(?:ya dalil|dalil|يا دليل|دليل))?[\W_]*$",
                          text, flags=re.IGNORECASE)
            if m and m.start() > 0:
                kinds.append(kind) if kind not in kinds else None
                return text[:m.start()]
    return None


def _raw_pattern(phrase: str) -> str:
    """Like _pattern, for the text as typed: Arabic letter variants and stretched letters accepted."""
    variants = {"ا": "[اأإآ]", "ه": "[هة]", "ي": "[يى]"}
    words = []
    for w in _norm(phrase).split():
        collapsed = re.sub(r"(.)\1+", r"\1", w)
        words.append("".join((variants.get(c) or re.escape(c)) + "+" + "[\u064B-\u0652\u0640]*" for c in collapsed))
    return r"[\s\W_]+".join(words)


# ── replies ────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Reply:
    id: str
    text: str
    named: str | None = None          # the same reply with "{name}", filled in by the browser at most once
    mascot: str = "idle"
    buttons: list[tuple[str, str, dict]] = field(default_factory=list)   # (label_en, label_ar, action)


def _b(en: str, ar: str, **action) -> tuple[str, str, dict]:
    return en, ar, action


TOP5 = _b("Which companies may move most?", "أكثر الشركات المتوقع تذبذبها؟", intent="ranking", top_n=5)
MODELS = _b("Compare the models", "قارن النماذج", intent="compare_models")
NEWS = _b("Does news help?", "هل تساعد الأخبار؟", intent="news_help")
CAN = _b("What can Dalil do?", "ماذا يستطيع دليل أن يفعل؟", intent="capabilities")
DATA = _b("What data is available?", "ما البيانات المتاحة؟", intent="available_data")
LIST = _b("Which companies are covered?", "ما الشركات المشمولة؟", intent="company_list")

HONEST_EN = ("I'm Dalil, the digital assistant of this app. I answer from the app's own data with fixed, checked "
             "sentences. Google Gemini may help me understand some questions, but it never writes my answers.")
HONEST_AR = ("أنا دليل، المساعد الرقمي لهذا التطبيق. أجيب من بيانات التطبيق نفسه بجمل ثابتة ومُراجَعة. قد يساعدني "
             "Google Gemini في فهم بعض الأسئلة، لكنه لا يكتب إجاباتي أبدًا.")

# kind -> (mascot, buttons, [(en, ar, en_named | None, ar_named | None), ...])
REPLIES: dict[str, tuple[str, list, list[tuple[str, str, str | None, str | None]]]] = {
    "greeting": ("greeting", [TOP5, MODELS, CAN], [
        ("Hi! I'm Dalil. Want to see which companies are expected to move the most?",
         "أهلًا! أنا دليل. تحب تعرف أكتر الشركات المتوقع تذبذبها؟",
         "Hi {name}! I'm Dalil. Want to see which companies are expected to move the most?",
         "أهلًا يا {name}! أنا دليل. تحب تعرف أكتر الشركات المتوقع تذبذبها؟"),
        ("Hello! I can explain rankings, companies and the models. Where should we start?",
         "مرحبًا! أقدر أشرح الترتيب والشركات والنماذج. نبدأ منين؟",
         "Hello {name}! I can explain rankings, companies and the models. Where should we start?",
         "مرحبًا يا {name}! أقدر أشرح الترتيب والشركات والنماذج. نبدأ منين؟"),
        ("Hey! Ask me about a ranking, a company or a model.",
         "أهلًا بيك! اسألني عن ترتيب أو شركة أو نموذج.",
         "Hey {name}! Ask me about a ranking, a company or a model.",
         "أهلًا بيك يا {name}! اسألني عن ترتيب أو شركة أو نموذج."),
        ("Hi there! Pick a question below or type your own.",
         "أهلًا وسهلًا! اختر سؤالًا من تحت أو اكتب سؤالك.",
         "Hi {name}! Pick a question below or type your own.",
         "أهلًا وسهلًا يا {name}! اختر سؤالًا من تحت أو اكتب سؤالك."),
    ]),
    "salam": ("greeting", [TOP5, MODELS, CAN], [
        ("Wa alaikum assalam! I'm Dalil. Want to see which companies are expected to move the most?",
         "وعليكم السلام! أنا دليل. تحب تعرف أكتر الشركات المتوقع تذبذبها؟",
         "Wa alaikum assalam, {name}! I'm Dalil. Want to see which companies are expected to move the most?",
         "وعليكم السلام يا {name}! أنا دليل. تحب تعرف أكتر الشركات المتوقع تذبذبها؟"),
        ("Wa alaikum assalam! How can I help with the rankings today?",
         "وعليكم السلام ورحمة الله! أقدر أساعدك إزاي في الترتيب النهارده؟",
         "Wa alaikum assalam, {name}! How can I help with the rankings today?",
         "وعليكم السلام ورحمة الله يا {name}! أقدر أساعدك إزاي في الترتيب النهارده؟"),
        ("Wa alaikum assalam! Ask me about a ranking, a company or a model.",
         "وعليكم السلام! اسألني عن ترتيب أو شركة أو نموذج.",
         "Wa alaikum assalam, {name}! Ask me about a ranking, a company or a model.",
         "وعليكم السلام يا {name}! اسألني عن ترتيب أو شركة أو نموذج."),
    ]),
    "how_are_you": ("greeting", [TOP5, MODELS, CAN], [
        ("I'm a digital assistant, so no feelings to report, but I'm ready. What would you like to check?",
         "أنا مساعد رقمي، فمعنديش مشاعر أحكي عنها، لكني جاهز. تحب نشوف إيه؟", None, None),
        ("All systems working. Want to see which companies are expected to move the most?",
         "كل حاجة شغالة تمام. تحب تشوف أكتر الشركات المتوقع تذبذبها؟", None, None),
        ("Ready to help! Ask me about a ranking, a company or a model.",
         "جاهز للمساعدة! اسألني عن ترتيب أو شركة أو نموذج.", None, None),
    ]),
    "thanks": ("happy", [TOP5, MODELS, NEWS], [
        ("You're welcome! Anything else?", "العفو! أي خدمة تانية؟", None, None),
        ("Glad that helped. Want to look at something else?", "يسعدني إن ده ساعدك. تحب نشوف حاجة تانية؟", None, None),
        ("Any time. Ask me another question whenever you like.", "في أي وقت. اسألني سؤال تاني وقت ما تحب.", None, None),
        ("My pleasure! I'm here if you need more.", "بكل سرور! أنا هنا لو احتجت حاجة.", None, None),
    ]),
    "goodbye": ("greeting", [], [
        ("Goodbye! Come back any time.", "مع السلامة! ارجع في أي وقت.", None, None),
        ("See you later! The dashboard will be here.", "أشوفك بعدين! لوحة المعلومات هتفضل هنا.", None, None),
        ("Bye for now. Take care!", "باي دلوقتي. خلي بالك من نفسك!", None, None),
    ]),
    "who_are_you": ("greeting", [CAN, TOP5, MODELS], [
        (HONEST_EN, HONEST_AR, None, None),
        ("I'm Dalil, a digital assistant, not a person. I read this app's results and explain them in plain words; "
         "Google Gemini may help me understand some questions.",
         "أنا دليل، مساعد رقمي ولست إنسانًا. أقرأ نتائج هذا التطبيق وأشرحها بكلام بسيط، وقد يساعدني Google Gemini "
         "في فهم بعض الأسئلة.", None, None),
        ("I'm Dalil: I explain the expected volatility rankings, the companies and the models in this app.",
         "أنا دليل: أشرح ترتيب التذبذب المتوقع والشركات والنماذج في هذا التطبيق.", None, None),
    ]),
    "name_meaning": ("greeting", [CAN, TOP5], [
        ("Dalil (دليل) is Arabic for \"guide\". I guide you through the rankings and the research in this app.",
         "دليل يعني المرشد. أرشدك خلال الترتيب والبحث في هذا التطبيق.", None, None),
        ("My name means \"guide\" in Arabic, and that's my job here: guiding you through the results.",
         "اسمي يعني المرشد، ودي وظيفتي هنا: أرشدك خلال النتائج.", None, None),
        ("\"Dalil\" means guide, and also evidence: every answer links to the page it comes from.",
         "\"دليل\" يعني المرشد، ويعني كمان البرهان: كل إجابة مربوطة بالصفحة اللي جت منها.", None, None),
    ]),
    "who_made_you": ("idle", [CAN, DATA], [
        ("I was built by the NexaForge team as part of this graduation project.",
         "صنعني فريق NexaForge كجزء من مشروع التخرج هذا.", None, None),
        ("The NexaForge team made me for this app. I only answer from its data.",
         "فريق NexaForge عملني لهذا التطبيق. أنا أجيب من بياناته فقط.", None, None),
        ("I'm part of the NexaForge graduation project: a digital assistant for this app's results.",
         "أنا جزء من مشروع تخرج NexaForge: مساعد رقمي لنتائج هذا التطبيق.", None, None),
    ]),
    "are_you_human": ("idle", [CAN, TOP5], [
        ("No, I'm a digital assistant, not a person. Google Gemini may help me understand questions, but my answers "
         "are fixed sentences filled with this app's data.",
         "لا، أنا مساعد رقمي ولست إنسانًا. قد يساعدني Google Gemini في فهم الأسئلة، لكن إجاباتي جمل ثابتة "
         "مملوءة ببيانات هذا التطبيق.", None, None),
        ("I'm not a person and I'm not ChatGPT: I'm Dalil, this app's digital assistant.",
         "أنا لست إنسانًا ولا ChatGPT: أنا دليل، المساعد الرقمي لهذا التطبيق.", None, None),
        ("I'm a digital assistant. I don't chat about everything: I explain this app's rankings and research.",
         "أنا مساعد رقمي. لا أتكلم في كل شيء: أشرح ترتيب هذا التطبيق وبحثه.", None, None),
    ]),
    "how_work": ("idle", [CAN, DATA], [
        ("I work out what you're asking (Google Gemini may help with that), read the answer from this app's data, "
         "and write it with fixed, checked sentences. Every answer links to its page.",
         "أفهم سؤالك (وقد يساعدني Google Gemini في ذلك)، ثم أقرأ الإجابة من بيانات هذا التطبيق، وأكتبها بجمل "
         "ثابتة ومُراجَعة. كل إجابة مربوطة بصفحتها.", None, None),
        ("Three steps: understand the question, read the numbers from the app's data, fill in a fixed sentence. "
         "Nothing is made up.",
         "ثلاث خطوات: أفهم السؤال، وأقرأ الأرقام من بيانات التطبيق، وأملأ جملة ثابتة. لا شيء مختلق.", None, None),
        ("My answers are templates filled with the app's own numbers, and each number is checked before you see it.",
         "إجاباتي قوالب مملوءة بأرقام التطبيق نفسه، وكل رقم يُراجَع قبل أن تراه.", None, None),
    ]),
    "compliment": ("happy", [TOP5, MODELS, NEWS], [
        ("Thanks! Want to look at something else?", "شكرًا! تحب نشوف حاجة تانية؟", None, None),
        ("Glad it's useful. What's next?", "يسعدني إنه مفيد. إيه الخطوة الجاية؟", None, None),
        ("Thank you! Ask me anything about the rankings.", "شكرًا ليك! اسألني أي حاجة عن الترتيب.", None, None),
    ]),
    "laughter": ("happy", [TOP5, MODELS], [
        ("Glad you're enjoying it! Anything you'd like to check?", "مبسوط إنك مستمتع! تحب تشوف حاجة؟", None, None),
        ("Ha! Want to see a ranking next?", "ههه! تحب تشوف ترتيب؟", None, None),
        ("Good to hear. What would you like to look at?", "حلو! تحب نشوف إيه؟", None, None),
    ]),
    "ok": ("idle", [TOP5, MODELS, NEWS], [
        ("Okay. What would you like to see next?", "تمام. تحب تشوف إيه بعد كده؟", None, None),
        ("Got it. I'm here when you have a question.", "تمام. أنا هنا لما يكون عندك سؤال.", None, None),
        ("Alright! Pick a question below or type your own.", "ماشي! اختر سؤالًا من تحت أو اكتب سؤالك.", None, None),
    ]),
    "complaint": ("idle", [CAN, TOP5, MODELS], [
        ("Sorry about that. I can only answer from this app's data. Try one of these, or ask in other words.",
         "آسف على ده. أقدر أجيب من بيانات التطبيق فقط. جرّب واحدًا من دول، أو اسأل بطريقة تانية.", None, None),
        ("I'm sorry that wasn't helpful. Tell me which company, model or day you mean and I'll try again.",
         "آسف إن ده ما ساعدش. قولّي تقصد أي شركة أو نموذج أو يوم وأحاول تاني.", None, None),
        ("Thanks for saying so. I answer best about rankings, companies and the models.",
         "شكرًا إنك قلت. أجاوب أحسن عن الترتيب والشركات والنماذج.", None, None),
    ]),
    "help": ("greeting", [TOP5, MODELS, CAN], [
        ("Of course. I can explain rankings, companies, the models and the news. Here are good places to start:",
         "أكيد. أقدر أشرح الترتيب والشركات والنماذج والأخبار. دي بدايات كويسة:", None, None),
        ("Happy to help. Ask about a ranking, a company or a model, or pick one of these:",
         "بكل سرور. اسأل عن ترتيب أو شركة أو نموذج، أو اختر واحدًا من دول:", None, None),
        ("Sure! Try one of these questions, or type your own:", "أكيد! جرّب سؤالًا من دول، أو اكتب سؤالك:", None, None),
    ]),
}
LEAD = {   # the short greeting in front of a real answer
    "greeting": ("Hi!", "أهلًا!"),
    "salam": ("Wa alaikum assalam!", "وعليكم السلام!"),
    "how_are_you": ("Hi! Ready to help.", "أهلًا! جاهز للمساعدة."),
}
LEAD_NAMED = {
    "greeting": ("Hi {name}!", "أهلًا يا {name}!"),
    "salam": ("Wa alaikum assalam, {name}!", "وعليكم السلام يا {name}!"),
    "how_are_you": ("Hi {name}! Ready to help.", "أهلًا يا {name}! جاهز للمساعدة."),
}
MAX_SUGGESTIONS = 3


def reply(kind: str, lang: str, last: str | None = None, rng: random.Random | None = None) -> Reply:
    """One of the fixed replies for this kind, never the one given last (`last` is its id)."""
    mascot, buttons, variants = REPLIES[kind]
    choices = [i for i in range(len(variants)) if f"{kind}.{i}" != last]
    i = (rng or random).choice(choices)
    en, ar, en_named, ar_named = variants[i]
    ar_lang = lang == "ar"
    return Reply(f"{kind}.{i}", ar if ar_lang else en, (ar_named if ar_lang else en_named), mascot,
                 buttons[:MAX_SUGGESTIONS])


# ── unclear messages ─────────────────────────────────────────────────────────────────────────────────────────
UNCLEAR = [
    ("I'm not sure what you mean. Do you want a ranking, a company, or a model comparison?",
     "مش متأكد تقصد إيه. تحب ترتيب، أو شركة، أو مقارنة بين النماذج؟"),
    ("I didn't quite get that. Is it about a ranking, a company, or the models?",
     "ما فهمتش قصدك كويس. السؤال عن ترتيب، ولا شركة، ولا النماذج؟"),
    ("Could you say a bit more? For example, which company or which model you mean.",
     "ممكن توضّح أكتر؟ مثلًا أي شركة أو أي نموذج تقصد."),
]
GUIDE = ("Here's a quick guide. I answer three kinds of questions. A ranking: \"Which companies may move most?\" "
         "A company: \"Why is COMI ranked where it is?\" The models: \"Which model scored best?\" "
         "Pick one below or type your own.",
         "دليل سريع: أجيب عن ثلاثة أنواع من الأسئلة. الترتيب: \"أكثر الشركات المتوقع تذبذبها؟\" "
         "شركة: \"ليه COMI في الترتيب ده؟\" النماذج: \"أي نموذج حقق أفضل نتيجة؟\" "
         "اختر سؤالًا من تحت أو اكتب سؤالك.")


def unclear(lang: str, streak: int, last: str | None = None, rng: random.Random | None = None) -> tuple[str, str]:
    """(id, text) for a message Dalil could not read: a specific question, and after 2 in a row a short guide."""
    if streak >= 1 and last != "unclear.guide":
        return "unclear.guide", GUIDE[1 if lang == "ar" else 0]
    choices = [i for i in range(len(UNCLEAR)) if f"unclear.{i}" != last]
    i = (rng or random).choice(choices)
    return f"unclear.{i}", UNCLEAR[i][1 if lang == "ar" else 0]
