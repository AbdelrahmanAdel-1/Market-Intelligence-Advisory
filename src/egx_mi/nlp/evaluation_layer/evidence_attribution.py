"""G2 evidence attribution (v1.2): does the cited evidence support the ASSIGNED company?

A unit needs positive support. The company named somewhere in the article is not enough: in a market round-up the
evidence may describe another company. Only verified reference data, the headline and the article itself are used; no
alias is invented and an event of a subsidiary is never assumed to affect its parent.

Supported (never blocking)
  explicit             a verified name or ticker of the company in the evidence
  alias_in_article     a short or ambiguous reference alias, defined by the article itself (next to, or part of, a
                       verified name of the same company in the same article)
  shortened_name       the first words of a verified name that the same article gives in full
  contextual           "the company", "the general assembly", ... in an article whose headline names the company, or
                       opening a quote whose preceding sentence names the assigned company and no other one
  multi_company        "the company" and a named counterparty in a contract or transaction, in an article whose
                       headline names both of them
Not supported (blocking)
  other_company        another known company is named and the assigned one is not                      -> error
  shared_story         the same, but the headline names the assigned company too: its role is not clear -> uncertainty
  market_wide          market, index or sector news without a reference to the company                -> uncertainty
  insufficient         nothing in the evidence identifies the company                                 -> uncertainty
  subsidiary_or_parent only a differently named entity of the group ("<name> <excluded suffix>")      -> uncertainty
  ambiguous_reference  only an ambiguous alias that the article does not define                       -> uncertainty
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from .company_mentions import MentionMatcher, _starts_with, fold

SUPPORTED = ("explicit", "alias_in_article", "shortened_name", "contextual", "multi_company")
ERROR_CODES = {"other_company": "evidence_names_other_company", "shared_story": "evidence_target_unverified",
               "market_wide": "evidence_target_unverified",
               "insufficient": "evidence_target_unverified", "subsidiary_or_parent": "company_reference_ambiguous",
               "ambiguous_reference": "company_reference_ambiguous"}
OPENING_WORDS = 4             # "the company" must open the quote ("وأوضحت الشركة في بيان") to point backwards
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


def _other_companies(matcher: MentionMatcher, cid: str, text: str, as_of: date | None) -> list[dict]:
    out = []
    for other in matcher.by_company:
        if other != cid:
            m = matcher.match(other, "", text, as_of)
            if m["grounded"]:
                out.append({"company_id": other, "alias": m["matched_alias"]})
    return out


def _preceding_sentence(article: str, evidence: str) -> str:
    """The sentence right before the quote in the original article ("" when the quote is not found or opens it)."""
    squeeze = lambda t: re.sub(r"[ \t\u00a0]+", " ", t)
    art, ev = squeeze(article), squeeze(evidence).strip()
    k = art.find(ev)
    parts = [p for p in re.split(r"[.!?؟\n]+(?=\s|$)", art[:k]) if p.strip()] if ev and k > 0 else []
    return parts[-1] if parts else ""


def classify_evidence(matcher: MentionMatcher, cid: str, evidence: str, title: str | None, article: str | None,
                      as_of: date | None, rules: dict) -> dict:
    """-> {class, supported, matched, other_companies, headline_names_company, reason}"""
    nouns = [fold(x) for x in rules.get("contextual_references") or []]
    market = [fold(x) for x in rules.get("market_wide_terms") or []]
    title, article = title or "", "\n".join(x for x in (title, article) if x)
    out = {"class": "explicit", "supported": True, "matched": None, "other_companies": [],
           "headline_names_company": None, "reason": "the evidence names the company"}
    own = matcher.match(cid, "", evidence, as_of)
    if own["grounded"]:
        return {**out, "matched": own["matched_alias"]}
    weak, form = _weak_own_name(matcher, cid, evidence, article, as_of, nouns)
    out.update(matched=form, other_companies=_other_companies(matcher, cid, evidence, as_of))
    if weak in SUPPORTED:
        return {**out, "class": weak, "reason": f"the evidence uses '{form}', which the article ties to the company"}
    names_it = lambda text: matcher.match(cid, "", text, as_of)["grounded"] or \
        _weak_own_name(matcher, cid, text, article, as_of, nouns)[0] in SUPPORTED
    in_title = names_it(title)
    out["headline_names_company"] = in_title
    fev = fold(evidence)
    noun = _phrase(fev, nouns)
    others_in_title = {o["company_id"] for o in _other_companies(matcher, cid, title, as_of)}
    opens_with_noun = _phrase(" ".join(fev.split()[:OPENING_WORDS]), nouns)
    before = _preceding_sentence(article, evidence) if opens_with_noun else ""
    deal = _phrase(fev, [fold(x) for x in rules.get("transaction_terms") or []])
    names = ", ".join(f"{o['company_id']} ('{o['alias']}')" for o in out["other_companies"])
    if weak == "subsidiary_or_parent":
        cls, why = weak, (f"the evidence names '{form}' only as part of a differently named group entity: whether the "
                          "event concerns the assigned company is not established")
    elif noun and in_title and not others_in_title:
        return {**out, "class": "contextual", "matched": noun,
                "reason": f"'{noun}' in the evidence refers to the company named in the headline"}
    elif before and not out["other_companies"] and names_it(before) and not _other_companies(matcher, cid, before, as_of):
        return {**out, "class": "contextual", "matched": opens_with_noun,
                "reason": f"'{opens_with_noun}' opens the evidence and refers to the company named in the sentence before it"}
    elif noun and deal and in_title and others_in_title & {o["company_id"] for o in out["other_companies"]}:
        return {**out, "class": "multi_company", "matched": noun,
                "reason": f"'{noun}' and {names} are the two sides of one transaction ('{deal}') that the headline names"}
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
