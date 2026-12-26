"""G2 evidence attribution (v1.9): does the cited evidence support the ASSIGNED company?

A unit needs positive support. The company named somewhere in the article is not enough: in a market round-up the
evidence may describe another company. Only verified reference data, the headline and the article itself are used; no
alias is invented and an event of a subsidiary is never assumed to affect its parent.

Supported (never blocking)
  explicit             a verified name or ticker of the company in the evidence
  alias_in_article     a short or ambiguous reference alias, defined by the article itself (next to, or part of, a
                       verified name of the same company in the same article)
  shortened_name       the first words of a verified name that the same article gives in full
  contextual           "the company", "the general assembly", ... or a sentence without a subject ("It added that ..."),
                       whose nearest named organisation is the assigned company. The article is read backwards from the
                       quote; the headline decides only when no sentence near the quote names an organisation (v1.9)
  multi_company        "the company" and a named counterparty in a contract or transaction, in an article whose
                       headline names both of them
Not supported (blocking)
  other_antecedent     "the company" follows a sentence about another organisation, whatever the headline says
                                                                                                     -> uncertainty
  comparison_only      the quote is about another company; the assigned one is only its yardstick, or a former
                       employer in a biography                                                       -> uncertainty
  other_company        another known company is named and the assigned one is not                      -> error
  shared_story         the same, but the headline names the assigned company too: its role is not clear -> uncertainty
  market_wide          market, index or sector news without a reference to the company                -> uncertainty
  market_list          the company is named, but only in a price ranking or an index report, with no action or result
                       of its own in the quote                                                       -> uncertainty
  insufficient         nothing in the evidence identifies the company                                 -> uncertainty
  subsidiary_or_parent only a differently named entity of the group ("<name> <excluded suffix>")      -> uncertainty
  ambiguous_reference  only an ambiguous alias that the article does not define                       -> uncertainty
"""
from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from typing import Any

from .company_mentions import MentionMatcher, _starts_with, fold

SUPPORTED = ("explicit", "alias_in_article", "shortened_name", "contextual", "multi_company")
ERROR_CODES = {"other_company": "evidence_names_other_company", "shared_story": "evidence_target_unverified",
               "market_wide": "evidence_target_unverified", "market_list": "evidence_target_unverified",
               "insufficient": "evidence_target_unverified",
               "other_antecedent": "evidence_target_unverified",
               "comparison_only": "evidence_target_unverified",
               "subsidiary_or_parent": "company_reference_ambiguous",
               "ambiguous_reference": "company_reference_ambiguous"}
LOOK_BACK = 3                 # sentences read before the quote to find what "the company" refers to
SUBJECT_WORDS = 12            # the assigned company named this early is what its sentence is about
ORG_WORDS = 5                 # an unlisted organisation counts only as the subject: "وقعت شركة X", not "... مع شركة تقوم ب"
# "شركة X" / "البنك الاهلي"; not "للشركة", nor "الشركة الأم / المصدرة / التابعة", which refer to a company already named
_ORG = re.compile(r"(?<!\w)[وف]?[بلك]?(?:شركه|مجموعه|بنك|مصرف) \w{2,}|(?<!\w)[وفبك]?ال(?:شركه|مجموعه|بنك|مصرف) "
                  r"(?!الام(?!\w)|المصدر|التابع|المالك|القابض|الشقيق|الماضي|الحالي|المالي|المستقل|المجمع|المقيد)ال\w{3,}")
MIN_SINGLE_TOKEN = 5          # a one-word short form ("ابوقير") must be long and used by one company only


def _phrase(text: str, phrases: list[str]) -> str | None:
    """First configured phrase found as whole words (one attached Arabic clitic allowed; also with a following "في"
    typed without a space, a frequent slip in the source articles)."""
    for p in phrases:
        body = rf"(?:[وفبك]?{re.escape(p)}|[وف]?لل{re.escape(p[2:])})" if p.startswith("ال") else \
            rf"[وفبلك]?{re.escape(p)}"
        if re.search(rf"(?<!\w){body}(?:في)?(?!\w)", text):
            return p
    return None


def _verified_names(matcher: MentionMatcher, cid: str, as_of: date | None) -> list:
    return [a for a in matcher.by_company.get(cid, ()) if a.status in ("verified_safe", "verified_context")
            and not a.case_sensitive and a.valid_on(as_of)]


def _defined_in_article(matcher: MentionMatcher, cid: str, alias: Any, ftext: str, as_of: date | None) -> bool:
    """The article itself ties the short alias to the company: it is part of a longer verified name used in the
    article, or stands directly next to a verified name."""
    for a in _verified_names(matcher, cid, as_of):
        if a.folded != alias.folded and a.rx.search(ftext) and re.search(
                rf"(?<!\w){re.escape(alias.folded)}(?!\w)", a.folded):
            return True
        if a.folded != alias.folded and a.status == "verified_safe" and re.search(
                rf"{re.escape(a.folded)} {re.escape(alias.folded)}(?!\w)", ftext):
            return True
    return False


def _weak_own_name(matcher: MentionMatcher, cid: str, text: str, article: str, as_of: date | None,
                   nouns: list[str]) -> tuple[str | None, str | None]:
    """(class, matched form) of a non-explicit own name in ``text``."""
    ftext, fart = fold(text), fold(article)
    own = matcher.by_company.get(cid, ())
    suffixes = {p for a in own for p in a.exclude_after}
    related = ambiguous = None
    for a in own:
        if a.status in ("unverified_candidate", "rejected") or not a.valid_on(as_of) \
                or len(matcher.owners.get(a.folded, ())) > 1:
            continue
        rx = re.compile(rf"(?<!\w){re.escape(a.folded)}(?!\w)") if a.case_sensitive else a.rx
        for m in rx.finditer(ftext):
            if any(_starts_with(ftext[m.end():].split()[:4], s) for s in suffixes):
                related = related or a.alias
            elif (a.case_sensitive and a.status == "verified_safe") or \
                    _defined_in_article(matcher, cid, a, fart, as_of):
                return "alias_in_article", a.alias
            else:
                ambiguous = ambiguous or a.alias
    for a in matcher.short_brands.get(cid, ()):          # upper case only: "WE" is also an English pronoun
        if a.valid_on(as_of) and re.search(rf"(?<![A-Za-z0-9]){re.escape(a.alias)}(?![A-Za-z0-9])", text):
            if _defined_in_article(matcher, cid, a, fart, as_of):
                return "alias_in_article", a.alias
            ambiguous = ambiguous or a.alias
    if related:
        return "subsidiary_or_parent", related
    for a in _verified_names(matcher, cid, as_of):
        toks = a.folded.split()
        if len(toks) < 2 or not a.rx.search(fart):
            continue
        for n in range(len(toks) - 1, 0, -1):
            short = " ".join(toks[:n])
            if n == 1 and (len(short) < MIN_SINGLE_TOKEN or _phrase(short, nouns)):
                continue
            if any(o == short or o.startswith(short + " ") for o, cs in matcher.owners.items() if cs - {cid}):
                continue                                     # another company's name starts the same way
            if re.search(rf"(?<!\w)[وفبلك]?{re.escape(short)}(?!\w)", ftext):
                return "shortened_name", short
    return ("ambiguous_reference", ambiguous) if ambiguous else (None, None)


@lru_cache(maxsize=64)
def _present(matcher: MentionMatcher, article: str) -> tuple[str, ...]:
    """Companies with any alias form in the article: only these can be named in one of its sentences."""
    ftext = fold(article)
    return tuple(c for c, al in matcher.by_company.items()
                 if any(a.rx.search(article if a.case_sensitive else ftext) for a in al))


def _other_companies(matcher: MentionMatcher, cid: str, text: str, as_of: date | None,
                     article: str | None = None) -> list[dict]:
    out = []
    for other in _present(matcher, article) if article else matcher.by_company:
        if other != cid:
            m = matcher.match(other, "", text, as_of)
            if m["grounded"]:
                out.append({"company_id": other, "alias": m["matched_alias"]})
    return out


def _sentences_before(article: str, evidence: str) -> list[str]:
    """The sentences before the quote in the original article, nearest first ([] when the quote is not found)."""
    squeeze = lambda t: re.sub(r"[ \t\u00a0]+", " ", t)
    art, ev = squeeze(article), squeeze(evidence).strip()
    k = art.rfind(ev) if ev else -1
    parts = [p.strip() for p in re.split(r"[.!?؟\n]+(?=\s|$)", art[:k]) if p.strip()] if k > 0 else []
    return parts[::-1]


def _head(text: str, words: int = SUBJECT_WORDS) -> str:
    return " ".join(text.split()[:words])


def _antecedent(before: list[str], title: str, names_it, others) -> tuple[str, str]:
    """What an unnamed subject refers to: ("own" | "other" | "both" | "none", the deciding sentence).

    The nearest sentence that names an organisation decides. The headline is asked last. A sentence that names both
    companies is settled by a headline that names only the assigned one."""
    ftitle = fold(title)
    for sentence in before[:LOOK_BACK]:
        if fold(sentence) == ftitle:
            break
        own, other = names_it(sentence), others(sentence)
        if own and not other:
            # named late, after another organisation, it is not what the sentence is about
            if names_it(_head(sentence)) or not _ORG.search(fold(_head(sentence, ORG_WORDS))):
                return "own", sentence
            return "other", sentence
        if own and other:
            return ("own" if names_it(title) and not others(title) else "both"), sentence
        if other or _ORG.search(fold(_head(sentence, ORG_WORDS))):
            return "other", sentence
    if names_it(title):
        return ("both" if others(title) else "own"), title
    return "none", ""


def _comparison_only(matcher: MentionMatcher, cid: str, evidence: str, as_of: date | None, others: list[dict],
                     terms: list[str]) -> str | None:
    """The comparison or biography term when every own mention follows one and another company leads the quote."""
    ftext, found = fold(evidence), None
    spans = [m.span() for a in _verified_names(matcher, cid, as_of) for m in a.rx.finditer(ftext)]
    if not spans or not others or not terms:
        return None
    lead = min((m.start() for o in others for a in _verified_names(matcher, o["company_id"], as_of)
                for m in a.rx.finditer(ftext)), default=None)
    if lead is None or lead > min(x for x, _ in spans):
        return None
    for start, end in spans:
        if any(x <= start and end <= y and (x, y) != (start, end) for x, y in spans):
            continue                                                # part of a longer own name
        left = " ".join(ftext[:start].split()[-4:])
        tail = re.sub(r" (?:شركه|مجموعه|بنك|سهم|ارباح|نتايج)$", "", left)
        # "مقارنة ب", "السابق ل": the last letter is attached to the company name
        hit = next((t for t in terms if (tail.endswith(t[:-2]) and ftext[start] == t[-1] if t[-2:-1] == " "
                                         else tail.endswith(t))), None)
        if hit is None:
            return None
        found = hit
    return found


def _market_list(evidence: str, rules: dict) -> str | None:
    """The ranking or index term of a quote that reports no action or result of a company."""
    text = fold(evidence)
    for p in rules.get("profit_taking_terms") or []:                # "جني أرباح" is a price move, not a profit
        text = re.sub(rf"(?<!\w){re.escape(fold(p))}(?!\w)", " ", text)
    term = _phrase(text, [fold(x) for x in rules.get("market_list_terms") or []])
    return None if term is None or _phrase(text, [fold(x) for x in rules.get("company_action_terms") or []]) else term


def classify_evidence(matcher: MentionMatcher, cid: str, evidence: str, title: str | None, article: str | None,
                      as_of: date | None, rules: dict) -> dict:
    """-> {class, supported, matched, other_companies, headline_names_company, reason}"""
    out = _classify(matcher, cid, evidence, title, article, as_of, rules)
    term = _market_list(evidence, rules) if out["supported"] else None
    if term is None:
        return out
    return {**out, "class": "market_list", "supported": False,
            "reason": f"the evidence is a price ranking or an index report ('{term}'): the company is only listed in "
                      "it, and no action or result of the company is stated"}


def _classify(matcher: MentionMatcher, cid: str, evidence: str, title: str | None, article: str | None,
              as_of: date | None, rules: dict) -> dict:
    nouns = [fold(x) for x in rules.get("contextual_references") or []]
    market = [fold(x) for x in rules.get("market_wide_terms") or []]
    title, article = title or "", "\n".join(x for x in (title, article) if x)
    out = {"class": "explicit", "supported": True, "matched": None, "other_companies": [],
           "headline_names_company": None, "reason": "the evidence names the company"}
    own = matcher.match(cid, "", evidence, as_of)
    if own["grounded"]:
        terms = [t for t in (fold(x) for x in rules.get("comparison_terms") or []) if t[:-2] in fold(evidence)]
        others = _other_companies(matcher, cid, evidence, as_of, article) if terms else []
        term = _comparison_only(matcher, cid, evidence, as_of, others, terms)
        if term is None:
            return {**out, "matched": own["matched_alias"]}
        return {**out, "class": "comparison_only", "supported": False, "matched": own["matched_alias"],
                "other_companies": others,
                "reason": f"the evidence is about {others[0]['company_id']} ('{others[0]['alias']}'); the assigned "
                          f"company is only mentioned after '{term}'"}
    others = _other_companies(matcher, cid, evidence, as_of, article)
    weak, form = _weak_own_name(matcher, cid, evidence, article, as_of, nouns)
    out.update(matched=form, other_companies=others)
    if weak in SUPPORTED:
        return {**out, "class": weak, "reason": f"the evidence uses '{form}', which the article ties to the company"}
    names_it = lambda text: matcher.match(cid, "", text, as_of)["grounded"] or \
        _weak_own_name(matcher, cid, text, article, as_of, nouns)[0] in SUPPORTED
    in_title = names_it(title)
    out["headline_names_company"] = in_title
    fev = fold(evidence)
    noun = _phrase(fev, nouns)
    in_text = lambda text: _other_companies(matcher, cid, text, as_of, article)
    others_in_title = {o["company_id"] for o in in_text(title)}
    # "It added that ...", "Net profit rose ...": no subject and no organisation in the quote
    first = fev.split()[0] if fev else ""
    implied = None
    if not (noun or others or _ORG.search(fev) or _phrase(fev, market)):
        implied = next((v for v in (fold(x) for x in rules.get("implied_subject_verbs") or [])
                        if re.fullmatch(rf"[وف]{re.escape(v)}ت?", first)), None)
    antecedent, source = "none", ""
    if noun or implied:
        before = _sentences_before(article, evidence)
        at = re.search(rf"(?<!\w)\w*{re.escape(noun.removeprefix('ال'))}", fev) if noun else None
        lead = fev[:at.start()] if at else ""
        # inside the quote, a company named before "the company" is the one it refers to
        antecedent, source = ("other", evidence) \
            if (others and in_text(lead)) or _ORG.search(_head(lead, ORG_WORDS)) else \
            _antecedent(before if noun else before[:1], title if noun else "", names_it, in_text)
    deal = _phrase(fev, [fold(x) for x in rules.get("transaction_terms") or []])
    names = ", ".join(f"{o['company_id']} ('{o['alias']}')" for o in out["other_companies"])
    if weak == "subsidiary_or_parent":
        cls, why = weak, (f"the evidence names '{form}' only as part of a differently named group entity: whether the "
                          "event concerns the assigned company is not established")
    elif antecedent == "own" and (not others or in_title and not others_in_title):
        where = "the headline" if source is title else f"the text before it: {source[:120]}"
        return {**out, "class": "contextual", "matched": noun or implied, "antecedent": source[:300],
                "reason": f"'{noun or implied}' in the evidence refers to the company named in {where}"}
    elif noun and deal and in_title and others_in_title & {o["company_id"] for o in out["other_companies"]}:
        return {**out, "class": "multi_company", "matched": noun,
                "reason": f"'{noun}' and {names} are the two sides of one transaction ('{deal}') that the headline names"}
    elif antecedent == "other" and not others:
        cls, why = "other_antecedent", (f"'{noun or implied}' refers to another organisation, named in: {source[:120]}")
    elif out["other_companies"] and in_title:
        cls, why = "shared_story", (f"the evidence names {names}; the headline also names the assigned company, but the "
                                    "evidence does not show its part in this event")
    elif out["other_companies"]:
        cls, why = "other_company", f"the evidence names {names} and does not name the assigned company"
    elif weak:
        cls, why = weak, f"the evidence uses '{form}', an ambiguous name that the article does not define"
    elif not noun and _phrase(fev, market):
        cls, why = "market_wide", "the evidence is market, index or sector news and does not refer to the company"
    else:
        cls, why = "insufficient", ("nothing in the evidence identifies the assigned company"
                                    + ("" if in_title else ", and the headline does not name it either"))
    return {**out, "class": cls, "supported": False, "reason": why}
