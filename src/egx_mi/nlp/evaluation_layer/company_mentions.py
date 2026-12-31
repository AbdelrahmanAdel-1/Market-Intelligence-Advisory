"""
G2 company-mention matching (Option D, approved in v0.7).

Deterministic, no model inference. The alias reference is DATA (one or more CSV files supplied by the caller);
no alias is written in this module. Rules:

* text folding: entity_linking.normalize() + hamza/yaa/taa-marbuta folding, tatweel removed, punctuation -> space,
  whitespace collapsed ("الشرقية - ايسترن" == "الشرقيه – ايسترن");
* Arabic aliases: whole-word / whole-phrase match; one attached clitic is allowed (و ف ب ل ك and their pairs; for an
  alias starting with ال also لل / بال / وال ...). No partial-name or fuzzy matching;
* English names: case-insensitive whole phrase;
* tickers and acronyms (case_sensitive): upper-case whole token on the original text; tickers (financial_context)
  also need a market cue (config) near the token;
* historical validity: an alias counts only if valid_from <= publication date <= valid_to;
* ambiguity: an alias string known for more than one company never grounds; a match lying inside a longer alias of
  another company is discarded; aliases with status ambiguous are reported, never grounding;
* context-dependent aliases (verified_context): preceded_by / exclude_after phrases. An alias with
  exclusion_scope = article is not used anywhere in an article where one of its occurrences was excluded (there the
  short name may be shorthand for the excluded entity, e.g. "التجاري الدولي" in a CI Brokerage ranking);
* only verified_safe and verified_context aliases can ground; unverified_candidate and rejected rows never do.

Reference CSV columns: company_id, alias (required); verification_status, alias_type, language, valid_from,
valid_to, preceded_by, exclude_after (phrases separated by "|"), exclusion_scope (occurrence | article),
financial_context, case_sensitive, source (optional). A row without verification_status (a plain Company Master export) is a verified name, or a ticker when
it is 2-6 capitals/digits (optionally ".CA"). A later row for the same company and folded alias replaces an earlier
one (reference-data corrections are applied as an overlay file).
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from egx_mi.nlp.entity_linking import normalize as normalize_arabic

STATUSES = ("verified_safe", "verified_context", "ambiguous", "unverified_candidate", "rejected")
GROUNDING_STATUSES = ("verified_safe", "verified_context")
DEFAULT_CUES = ("سهم", "اسهم", "البورصه", "رمز", "كود", "egx", "ticker", "shares", "stock")
DEFAULT_CUE_WINDOW = 60
_TICKER = re.compile(r"[A-Z0-9]{2,6}(\.CA)?")
_PUNCT = re.compile(r"[^\w\s]|_", re.UNICODE)
_FOLD = ((re.compile("[أإآٱ]"), "ا"), (re.compile("ى"), "ي"), (re.compile("ة"), "ه"), (re.compile("ؤ"), "و"),
         (re.compile("ئ"), "ي"), (re.compile("\u0640"), ""),
         # the same letters typed with Persian / Urdu code points
         (re.compile("[\u06cc\u06d2]"), "ي"), (re.compile("\u06a9"), "ك"), (re.compile("[\u06be\u06c1\u06d5]"), "ه"))
_LET = "\u0621-\u064Aa-zA-Z0-9"
_CLITIC = "وفبلك"


def fold(text: str) -> str:
    s = normalize_arabic(text or "")
    for rx, rep in _FOLD:
        s = rx.sub(rep, s)
    s = _PUNCT.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def _date(v) -> Optional[date]:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip()[:10]) if v not in (None, "") else None
    except ValueError as exc:
        raise ValueError(f"invalid alias validity date {v!r}") from exc


def _bool(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "y")


def _phrases(v) -> tuple:
    if isinstance(v, (list, tuple)):
        items = v
    else:
        items = str(v or "").split("|")
    return tuple(p for p in (fold(x) for x in items) if p)


@dataclass
class MentionAlias:
    company_id: str
    alias: str
    status: str = "verified_safe"
    alias_type: str = "name"
    language: str = ""
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    preceded_by: tuple = ()
    exclude_after: tuple = ()
    financial_context: bool = False
    case_sensitive: bool = False
    source: str = ""
    exclusion_scope: str = "occurrence"
    status_defaulted: bool = False          # no verification_status in the reference: status taken from alias form
    folded: str = ""
    rx: re.Pattern = field(default=None, repr=False)

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"alias {self.alias!r}: unknown verification_status {self.status!r}")
        if self.exclusion_scope not in ("occurrence", "article"):
            raise ValueError(f"alias {self.alias!r}: exclusion_scope must be occurrence or article")
        self.folded = fold(self.alias)
        self.preceded_by = _phrases(self.preceded_by)
        self.exclude_after = _phrases(self.exclude_after)
        if self.case_sensitive:
            self.rx = re.compile(rf"(?<![A-Za-z0-9]){re.escape(self.alias.strip())}(?![A-Za-z0-9])")
        elif re.fullmatch(r"[a-z0-9 .&]+", self.folded):
            self.rx = re.compile(rf"(?<![a-z0-9]){re.escape(self.folded)}(?![a-z0-9])")
        else:
            f = re.escape(self.folded)
            if self.folded.startswith("ال"):
                rest = re.escape(self.folded[2:])
                body = rf"(?:(?:[وفبك]|وب|ول|فب|فل|وك)?{f}|(?:لل|ولل|فلل|بال|وال|فال|كال|وبال){rest})"
            else:
                body = rf"(?:[وفبلك]|وب|ول|فب|فل|وك)?{f}"
            self.rx = re.compile(rf"(?<![{_LET}]){body}(?![{_LET}])")

    def valid_on(self, d: Optional[date]) -> bool:
        if d is None:
            return True
        return (self.valid_from is None or d >= self.valid_from) and (self.valid_to is None or d <= self.valid_to)

    @property
    def usable(self) -> bool:
        return len(self.folded) >= 3 or self.case_sensitive


def _ends_with(tokens: list[str], phrase: str) -> bool:
    p = phrase.split()
    if len(tokens) < len(p):
        return False
    last = tokens[-len(p):]
    if last == p:
        return True
    first = last[0]
    return first[:1] in _CLITIC and [first[1:]] + last[1:] == p


def _starts_with(tokens: list[str], phrase: str) -> bool:
    p = phrase.split()
    return tokens[:len(p)] == p


class MentionMatcher:
    """Built once per run from the alias reference; match() is read-only and thread-safe."""

    def __init__(self, aliases: Iterable[MentionAlias], cues: Iterable[str] = DEFAULT_CUES,
                 cue_window: int = DEFAULT_CUE_WINDOW, source: str = "in-memory"):
        aliases = list(aliases)
        self.source = source
        self.cues = tuple(fold(c) for c in cues)
        self.cue_window = int(cue_window)
        self.by_company: dict[str, list[MentionAlias]] = {}
        # two-letter ambiguous brands ("WE"): never matched on their own, only when the article defines them (G2
        # evidence attribution)
        self.short_brands: dict[str, list[MentionAlias]] = {}
        owners: dict[str, set] = {}
        for a in aliases:
            if a.status == "ambiguous" and not a.usable and a.alias.isascii() and a.alias.isupper():
                self.short_brands.setdefault(a.company_id, []).append(a)
            if a.usable:
                self.by_company.setdefault(a.company_id, []).append(a)
            if a.status != "rejected" and len(a.folded) >= 3:
                owners.setdefault(a.folded, set()).add(a.company_id)
        self.owners = owners
        self.covering: dict[tuple, list[re.Pattern]] = {}
        for cid, al in self.by_company.items():
            for a in al:
                self.covering[(cid, a.folded)] = [
                    re.compile(rf"(?<![{_LET}]){re.escape(f)}(?![{_LET}])") for f, cs in owners.items()
                    if f != a.folded and a.folded and a.folded in f and cs - {cid}]

    # ------------------------------------------------------------------------------------------- construction
    @classmethod
    def from_rows(cls, rows: Iterable[dict], **kw) -> "MentionMatcher":
        merged: dict[tuple, MentionAlias] = {}
        for row in rows:
            cid, alias = (row.get("company_id") or "").strip(), (row.get("alias") or "").strip()
            if not cid or not alias:
                continue
            status = (row.get("verification_status") or "").strip()
            defaulted = not status
            atype = (row.get("alias_type") or "").strip()
            is_ticker = atype.endswith("ticker") or (not status and bool(_TICKER.fullmatch(alias)))
            if not status:
                status = "verified_context" if is_ticker else "verified_safe"
            fc = row.get("financial_context")
            cs = row.get("case_sensitive")
            a = MentionAlias(
                cid, alias, status, atype or ("ticker" if is_ticker else "name"), (row.get("language") or "").strip(),
                _date(row.get("valid_from")), _date(row.get("valid_to")), row.get("preceded_by") or (),
                row.get("exclude_after") or (),
                _bool(fc) if fc not in (None, "") else is_ticker,
                _bool(cs) if cs not in (None, "") else is_ticker,
                (row.get("source") or "").strip(), (row.get("exclusion_scope") or "").strip() or "occurrence",
                defaulted)
            merged[(cid, a.folded if not a.case_sensitive else alias)] = a      # later rows override
        return cls(merged.values(), **kw)

    @classmethod
    def from_csv(cls, paths, **kw) -> "MentionMatcher":
        paths = [paths] if isinstance(paths, (str, Path)) else list(paths)
        rows = []
        for p in paths:
            with Path(p).open(encoding="utf-8-sig", newline="") as fh:
                rd = csv.DictReader(fh)
                if not rd.fieldnames or not {"company_id", "alias"} <= set(rd.fieldnames):
                    raise ValueError(f"{p}: alias reference needs company_id and alias columns")
                rows.extend(rd)
        return cls.from_rows(rows, source=";".join(Path(p).name for p in paths), **kw)

    @classmethod
    def from_mapping(cls, mapping: dict, **kw) -> "MentionMatcher":
        """{company_id: [alias, ...]} (library callers / tests). Plain strings are verified names; a value of 2-6
        capitals is a ticker (needs upper case + market cue)."""
        return cls.from_rows(({"company_id": c, "alias": a} for c, names in mapping.items() for a in names or ()),
                             source="mapping", **kw)

    def summary(self) -> dict:
        """Reference statistics recorded in run_meta (explicit dependency, no silent defaults)."""
        als = [a for v in self.by_company.values() for a in v]
        st: dict[str, int] = {}
        for a in als:
            st[a.status] = st.get(a.status, 0) + 1
        return {"source": self.source, "usable_aliases": len(als), "companies": len(self.by_company),
                "companies_with_grounding_alias": sum(self.has_aliases(c) for c in self.by_company),
                "by_status": dict(sorted(st.items())),
                "status_defaulted": sum(a.status_defaulted for a in als),
                "with_validity_window": sum(bool(a.valid_from or a.valid_to) for a in als)}

    def has_aliases(self, company_id: str) -> bool:
        return any(a.status in GROUNDING_STATUSES for a in self.by_company.get(company_id, ()))

    def names(self, company_id: str) -> list[str]:
        return [a.folded for a in self.by_company.get(company_id, ()) if a.status in GROUNDING_STATUSES]

    # ------------------------------------------------------------------------------------------- matching
    def _latin_ok(self, a: MentionAlias, orig: str, m: re.Match) -> tuple[bool, str]:
        if not a.financial_context:
            return True, "upper-case whole token"
        if orig[m.end(): m.end() + 3] == ".CA":
            return True, "upper-case ticker with .CA suffix"
        win = fold(orig[max(0, m.start() - self.cue_window): m.end() + self.cue_window])
        if any(c in win for c in self.cues):          # cue as a token or inside one (السهم, اسهم, stocks)
            return True, "upper-case ticker with a market cue"
        return False, "ticker without a market cue nearby"

    def _context(self, a: MentionAlias, ftext: str, m: re.Match) -> tuple[bool, str, bool]:
        """(ok, rule, excluded_by_exclude_after)"""
        after = ftext[m.end():].split()[:4]
        for p in a.exclude_after:
            if _starts_with(after, p):
                return False, f"followed by '{p}' (a different entity)", True
        if a.preceded_by:
            before = ftext[:m.start()].split()[-4:]
            hit = next((p for p in a.preceded_by if _ends_with(before, p)), None)
            if hit is None:
                return False, f"not preceded by {list(a.preceded_by)}", False
            return True, f"preceded by '{hit}'", False
        return True, "context rule satisfied", False

    def match(self, company_id: str, title: Optional[str], text: Optional[str], as_of: Optional[date]) -> dict:
        """title: headline (may be empty); text: the article text (title + body, or body)."""
        title, text = title or "", text or ""
        orig = text if (title and title in text) else f"{title}\n{text}" if title else text
        ftitle, ftext = fold(title), fold(orig)
        out = {"status": "not_found", "grounded": False, "matched_alias": None, "alias_status": None,
               "alias_status_defaulted": None, "alias_source": None, "location": None, "rule": None, "historical_validity": "not_checked",
               "ambiguous": False, "ambiguous_aliases": [], "historical_invalid_aliases": [],
               "context_failed": [], "covered_by_other_company": []}
        als = self.by_company.get(company_id, [])
        if not any(a.status in GROUNDING_STATUSES or a.status == "ambiguous" for a in als):
            out["status"] = "no_aliases"
            return out
        grounding, excluded = [], set()
        for a in als:
            if a.status in ("unverified_candidate", "rejected"):
                continue
            target = orig if a.case_sensitive else ftext
            for m in a.rx.finditer(target):
                if a.status == "ambiguous" or len(self.owners.get(a.folded, ())) > 1:
                    if a.alias not in out["ambiguous_aliases"]:
                        out["ambiguous_aliases"].append(a.alias)
                    break
                if not a.valid_on(as_of):
                    if a.alias not in out["historical_invalid_aliases"]:
                        out["historical_invalid_aliases"].append(a.alias)
                    break
                if not a.case_sensitive and any(_covers(p, ftext, m) for p in self.covering.get((company_id, a.folded), ())):
                    out["covered_by_other_company"].append(a.alias)
                    continue
                if a.case_sensitive:
                    ok, rule, excl = (*self._latin_ok(a, orig, m), False)
                elif a.status == "verified_context":
                    ok, rule, excl = self._context(a, ftext, m)
                else:
                    ok, rule, excl = True, "verified alias, whole-word match", False
                if excl and a.exclusion_scope == "article":
                    excluded.add(id(a))
                if not ok:
                    out["context_failed"].append({"alias": a.alias, "why": rule})
                    continue
                grounding.append((a, m, rule))
        grounding = [g for g in grounding if id(g[0]) not in excluded]
        if grounding:
            grounding.sort(key=lambda g: (g[0].status != "verified_safe", g[1].start()))
            a, m, rule = grounding[0]
            in_title = bool(ftitle) and (a.rx.search(title) if a.case_sensitive else a.rx.search(ftitle))
            out.update(status="grounded" if a.status == "verified_safe" else "grounded_context", grounded=True,
                       matched_alias=a.alias, alias_status=a.status, alias_status_defaulted=a.status_defaulted,
                       alias_source=a.source or self.source,
                       location="headline" if in_title else "body", rule=rule,
                       historical_validity=("valid" if (a.valid_from or a.valid_to) and as_of else
                                            "no_window" if not (a.valid_from or a.valid_to) else "not_checked"))
        else:
            for a in als:
                if id(a) in excluded:
                    out["context_failed"].append({"alias": a.alias, "why": "the article also names a different "
                                                  "entity starting with this name; not used as shorthand"})
            if out["ambiguous_aliases"]:
                out["status"] = "ambiguous_only"
            elif out["historical_invalid_aliases"]:
                out["status"] = "historical_only"
                out["historical_validity"] = "invalid"
        out["ambiguous"] = bool(out["ambiguous_aliases"])
        return out


def _covers(p: re.Pattern, ftext: str, m: re.Match) -> bool:
    return any(mm.start() <= m.start() and mm.end() >= m.end() for mm in p.finditer(ftext))
