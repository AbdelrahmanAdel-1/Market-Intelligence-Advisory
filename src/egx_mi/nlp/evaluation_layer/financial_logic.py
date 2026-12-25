"""
G5 financial-logic rule engine: is a company-level polarity consistent with the financial
statement in its own evidence text?

Method (symbolic, local, no extra model call): find (financial variable, direction of change)
pairs in the evidence, attach context (negation, modality, condition, relation, target
mention, company exposure), apply rules that state what that change usually means for the
company, then compare with the predicted polarity. Outcomes:

  CONSISTENT      the evidence supports the polarity
  CONTRADICTION   a firm (hard) rule implies the opposite direction
  AMBIGUOUS       mixed signals, negation, condition, exposure unknown, neutral vs directional,
                  or only a soft rule disagrees
  NOT_APPLICABLE  no financial variable with a direction was found

The engine validates; it never rewrites the prediction. Insufficient context gives AMBIGUOUS,
never CONTRADICTION. Relevance scores are not used. The lexicon is small and provisional: a miss
gives NOT_APPLICABLE, so recall is limited (see the research notes).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any, Optional

from egx_mi.nlp.entity_linking import normalize

CONSISTENT, CONTRADICTION, AMBIGUOUS, NOT_APPLICABLE = "CONSISTENT", "CONTRADICTION", "AMBIGUOUS", "NOT_APPLICABLE"
HARD, SOFT, CONTEXT = "hard", "soft", "context_required"

# ----------------------------------------------------------------------------- lexicon (defaults)
DEFAULT_LEXICON: dict[str, Any] = {
    "variables": {
        "profit": ["أرباح", "ربح", "ربحية", "صافي الربح", "الأرباح الصافية"],
        "loss": ["خسائر", "خسارة"],
        "revenue": ["إيرادات", "مبيعات", "إيراد", "عائدات", "حجم الأعمال"],
        "cost": ["تكاليف", "تكلفة", "مصروفات", "نفقات", "أعباء"],
        "debt": ["ديون", "مديونية", "قروض", "قرض", "مديونيات"],
        "dividend": ["توزيعات", "توزيعات أرباح", "توزيع أرباح", "كوبون"],
        "interest_rate": ["سعر الفائدة", "أسعار الفائدة", "الفائدة"],
        "fx_usd": ["الدولار", "سعر الدولار", "سعر صرف الدولار"],
        "fx_egp": ["الجنيه", "الجنيه المصري", "قيمة الجنيه"],
        "commodity": ["النفط", "البترول", "الغاز", "الغاز الطبيعي", "المواد الخام", "الخامات", "الأسمدة",
                      "الألومنيوم", "الحديد", "السكر", "القمح"],
    },
    "directions": {
        "up": ["ارتفاع", "ارتفع", "ارتفعت", "يرتفع", "ترتفع", "زيادة", "زاد", "زادت", "يزيد", "تزيد", "نمو",
               "نما", "نمت", "ينمو", "تنمو", "قفز", "قفزت", "قفزة", "صعود", "صعد", "صعدت", "تضاعف",
               "تضاعفت", "رفع", "رفعت", "يرفع", "ترفع"],
        "down": ["انخفاض", "انخفض", "انخفضت", "ينخفض", "تنخفض", "تراجع", "تراجعت", "يتراجع", "تتراجع",
                 "هبوط", "هبط", "هبطت", "انكماش", "تقلص", "تقلصت", "خفض", "خفضت", "يخفض", "تخفض",
                 "تخفيض", "نقص", "تآكل", "تدني", "إلغاء", "وقف", "تعليق", "حجب"],
    },
    "variable_extra_directions": {"debt": {"down": ["سداد", "تسوية", "سددت"]},
                                  "dividend": {"up": ["إقرار", "صرف", "أقرت", "اعتماد"]}},
    "turnaround": {"positive": ["تحول إلى الربحية", "تحولت إلى الربحية", "التحول إلى الربح",
                                "تحول من الخسائر إلى الأرباح", "تحولت من الخسارة إلى الربح"],
                   "negative": ["تحول إلى الخسارة", "تحولت إلى الخسائر", "تحولت من الربح إلى الخسارة",
                                "تحول من الأرباح إلى الخسائر"]},
    "negation": ["لم", "لن", "لا", "ليس", "ليست", "غير", "دون", "عدم", "بدون"],
    "modality": ["توقع", "يتوقع", "تتوقع", "متوقع", "توقعات", "تستهدف", "يستهدف", "مستهدف", "تخطط",
                 "يخطط", "خطة", "يعتزم", "تعتزم", "قد", "ربما", "محتمل", "يرجح", "مرجح", "تقديرات", "مقترح",
                 "تدرس", "يدرس"],
    "conditional": ["إذا", "في حال", "في حالة", "شريطة", "بشرط", "لو", "حال"],
    "window_tokens": 4,
    "negation_window_tokens": 3,
}

_PFX = r"(?:و|ف)?(?:بال|لل|كال|ال|ب|ل|ك)?"
_SFX = r"(?:ها|ه|هم|هما|نا|ي|ات|ا|ين|ون)?"
_SPLIT = re.compile(r"[.!?؟؛;\n،,]+")

# ----------------------------------------------------------------------------- rule inventory
RULES: list[dict[str, Any]] = [
    {"id": "FL-01", "principle": "Profit up is positive for the company; profit down is negative.",
     "variables": ["profit"], "severity": HARD, "event_types": "any",
     "exceptions": "one-off gains; profit of another entity (relation indirect / company not named -> soft)",
     "ambiguity": "negation, condition, both directions in the evidence"},
    {"id": "FL-02", "principle": "Losses up are negative; losses down (narrowing) are positive.",
     "variables": ["loss"], "severity": HARD, "event_types": "any",
     "exceptions": "as FL-01", "ambiguity": "as FL-01"},
    {"id": "FL-03", "principle": "A turn from loss to profit is positive; from profit to loss negative.",
     "variables": ["turnaround"], "severity": HARD, "event_types": "any", "exceptions": "-", "ambiguity": "negation"},
    {"id": "FL-04", "principle": "Revenue is not profit: revenue change supports, never contradicts firmly.",
     "variables": ["revenue"], "severity": SOFT, "event_types": "any",
     "exceptions": "margins can fall while revenue rises", "ambiguity": "always soft"},
    {"id": "FL-05", "principle": "Costs up are negative for the company bearing them; costs down positive.",
     "variables": ["cost"], "severity": SOFT, "event_types": "any",
     "exceptions": "costs passed to customers; investment spending", "ambiguity": "always soft"},
    {"id": "FL-06", "principle": "Debt is not automatically negative; repayment/reduction is mildly positive.",
     "variables": ["debt"], "severity": "up: context_required, down: soft", "event_types": "any",
     "exceptions": "new debt can fund growth", "ambiguity": "debt increase -> AMBIGUOUS"},
    {"id": "FL-07", "principle": "Dividends are context-dependent: approval/increase mildly positive, cut/cancel mildly negative.",
     "variables": ["dividend"], "severity": SOFT, "event_types": "any",
     "exceptions": "retaining cash for growth", "ambiguity": "always soft"},
    {"id": "FL-08", "principle": "Interest-rate change depends on exposure (net borrower vs net lender).",
     "variables": ["interest_rate"], "severity": CONTEXT, "event_types": "any",
     "exceptions": "-", "ambiguity": "AMBIGUOUS unless company_exposures.interest_rate is supplied"},
    {"id": "FL-09", "principle": "EGP/USD moves depend on exposure (exporter vs importer).",
     "variables": ["fx_usd", "fx_egp"], "severity": CONTEXT, "event_types": "any",
     "exceptions": "hedging", "ambiguity": "AMBIGUOUS unless company_exposures.fx is supplied"},
    {"id": "FL-10", "principle": "Commodity price moves depend on exposure (producer vs consumer).",
     "variables": ["commodity"], "severity": CONTEXT, "event_types": "any",
     "exceptions": "-", "ambiguity": "AMBIGUOUS unless company_exposures.commodity is supplied"},
    {"id": "FL-11", "principle": "Negation is not inversion: 'did not rise' is not 'fell'.",
     "variables": "any", "severity": "makes the signal AMBIGUOUS", "event_types": "any",
     "exceptions": "-", "ambiguity": "-"},
    {"id": "FL-12", "principle": "Expected is not confirmed: modality downgrades a hard rule to soft.",
     "variables": "any", "severity": "hard -> soft", "event_types": "financial_guidance is always modal",
     "exceptions": "-", "ambiguity": "-"},
    {"id": "FL-13", "principle": "Conditional statements do not establish a direction.",
     "variables": "any", "severity": "makes the signal AMBIGUOUS", "event_types": "any",
     "exceptions": "-", "ambiguity": "-"},
    {"id": "FL-14", "principle": "Opposite firm signals in one evidence text are mixed, not a contradiction.",
     "variables": "any", "severity": "AMBIGUOUS", "event_types": "any", "exceptions": "-", "ambiguity": "-"},
    {"id": "FL-15", "principle": "Company impact is not article sentiment: an indirect relation or a target not "
                                 "named in the evidence downgrades hard to soft.",
     "variables": "any", "severity": "hard -> soft", "event_types": "any", "exceptions": "-", "ambiguity": "-"},
    {"id": "FL-16", "principle": "Neutral polarity with firm directional evidence is recorded, not rejected.",
     "variables": "any", "severity": "AMBIGUOUS", "event_types": "any", "exceptions": "-", "ambiguity": "-"},
]

_EXPOSURE_SIGN = {  # (variable, exposure) -> sign of company impact when the variable goes UP
    ("interest_rate", "net_borrower"): -1, ("interest_rate", "net_lender"): +1,
    ("fx_usd", "exporter"): +1, ("fx_usd", "importer"): -1,      # USD up = EGP down
    ("fx_egp", "exporter"): -1, ("fx_egp", "importer"): +1,
    ("commodity", "producer"): +1, ("commodity", "consumer"): -1,
}


@dataclass
class Signal:
    variable: str
    direction: Optional[str]          # up | down | None (turnaround carries its own sign)
    text: str
    implied: Optional[str] = None     # positive | negative | None
    strength: str = HARD              # hard | soft | context_required | ambiguous
    rule_id: str = ""
    notes: list[str] = field(default_factory=list)


@dataclass
class LogicResult:
    outcome: str
    severity: Optional[str]           # hard | soft for CONTRADICTION
    flags: list[str]
    signals: list[dict]
    rules_fired: list[str]
    explanation: str

    def to_dict(self) -> dict:
        return asdict(self)


# ----------------------------------------------------------------------------- matching
@lru_cache(maxsize=4096)
def _cue_regex(cue_tokens: tuple[str, ...]) -> list[re.Pattern]:
    return [re.compile(rf"{_PFX}{re.escape(t)}{_SFX}") for t in cue_tokens]


def _norm_tokens(text: str) -> list[str]:
    return re.findall(r"\w+", normalize(text or ""))


def _find(tokens: list[str], cues: list[str]) -> list[tuple[int, int, str]]:
    out = []
    for cue in cues:
        ct = tuple(_norm_tokens(cue))
        if not ct:
            continue
        pats = _cue_regex(ct)
        for i in range(len(tokens) - len(ct) + 1):
            if all(p.fullmatch(tokens[i + k]) for k, p in enumerate(pats)):
                out.append((i, i + len(ct), cue))
    return out


def _non_overlapping(spans: list[tuple[int, int, Any]]) -> list[tuple[int, int, Any]]:
    keep: list[tuple[int, int, Any]] = []
    for s in sorted(spans, key=lambda x: (-(x[1] - x[0]), x[0])):
        if all(s[1] <= k[0] or s[0] >= k[1] for k in keep):
            keep.append(s)
    return sorted(keep)


def _merged_lexicon(lex: Optional[dict]) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULT_LEXICON.items()}
    for k, v in (lex or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        elif v is not None:
            out[k] = v
    return out


def _clause_signals(tokens: list[str], lex: dict) -> list[Signal]:
    w = int(lex["window_tokens"])
    sigs: list[Signal] = []
    turns = []
    for sign, cues in lex["turnaround"].items():
        turns += [(a, b, ("turnaround", sign)) for a, b, _ in _find(tokens, cues)]
    var_spans = []
    for var, cues in lex["variables"].items():
        var_spans += [(a, b, ("var", var)) for a, b, _ in _find(tokens, cues)]
    spans = _non_overlapping(turns + var_spans)
    used_dir: set[int] = set()
    for a, b, (kind, val) in spans:
        if kind == "turnaround":
            sigs.append(Signal("turnaround", None, " ".join(tokens[a:b]), val, HARD, "FL-03"))
            continue
        extra = lex["variable_extra_directions"].get(val, {})
        dirs = []
        for d in ("up", "down"):
            for x, y, _ in _find(tokens, list(lex["directions"][d]) + list(extra.get(d, []))):
                if (y <= a and a - y <= w) or (x >= b and x - b <= w):
                    dirs.append((min(abs(a - y), abs(x - b)), x, y, d))
        dirs = [d for d in sorted(dirs) if d[1] not in used_dir]
        if not dirs:
            continue
        _, x, y, d = dirs[0]
        used_dir.add(x)
        lo, hi = min(a, x), max(b, y)
        sigs.append(Signal(val, d, " ".join(tokens[lo:hi]), notes=[f"span:{lo}-{hi}"]))
    return sigs


def _apply_variable_rules(s: Signal, exposures: dict) -> None:
    v, d = s.variable, s.direction
    up = d == "up"
    if v == "profit":
        s.rule_id, s.strength, s.implied = "FL-01", HARD, "positive" if up else "negative"
    elif v == "loss":
        s.rule_id, s.strength, s.implied = "FL-02", HARD, "negative" if up else "positive"
    elif v == "revenue":
        s.rule_id, s.strength, s.implied = "FL-04", SOFT, "positive" if up else "negative"
    elif v == "cost":
        s.rule_id, s.strength, s.implied = "FL-05", SOFT, "negative" if up else "positive"
    elif v == "debt":
        s.rule_id = "FL-06"
        s.strength, s.implied = (CONTEXT, None) if up else (SOFT, "positive")
    elif v == "dividend":
        s.rule_id, s.strength, s.implied = "FL-07", SOFT, "positive" if up else "negative"
    elif v in ("interest_rate", "fx_usd", "fx_egp", "commodity"):
        s.rule_id = {"interest_rate": "FL-08", "commodity": "FL-10"}.get(v, "FL-09")
        key = {"fx_usd": "fx", "fx_egp": "fx"}.get(v, v)
        exp = exposures.get(key)
        sign = _EXPOSURE_SIGN.get((v, exp)) if isinstance(exp, str) else None
        if sign is None:
            s.strength, s.implied = CONTEXT, None
            s.notes.append(f"exposure '{key}' unknown")
        else:
            s.strength = SOFT
            s.implied = "positive" if (sign > 0) == up else "negative"
            s.notes.append(f"exposure {key}={exp}")


def evaluate_financial_logic(evidence_text: str, polarity: str, *, event_type: Optional[str] = None,
                             relation: Optional[str] = None, target_aliases: Optional[list[str]] = None,
                             exposures: Optional[dict] = None, lexicon: Optional[dict] = None) -> LogicResult:
    lex = _merged_lexicon(lexicon)
    exposures = exposures or {}
    neg_w = int(lex["negation_window_tokens"])
    signals: list[Signal] = []
    for clause in _SPLIT.split(evidence_text or ""):
        toks = _norm_tokens(clause)
        if not toks:
            continue
        modal = bool(_find(toks, lex["modality"])) or event_type == "financial_guidance"
        cond = bool(_find(toks, lex["conditional"]))
        negs = [a for a, _, _ in _find(toks, lex["negation"])]
        for s in _clause_signals(toks, lex):
            if s.variable != "turnaround":
                _apply_variable_rules(s, exposures)
            span = next((n for n in s.notes if n.startswith("span:")), None)
            lo = int(span[5:].split("-")[0]) if span else 0
            hi = int(span[5:].split("-")[1]) if span else len(toks)
            if any(lo - neg_w <= n < hi for n in negs):
                s.strength, s.notes = "ambiguous", s.notes + ["FL-11 negation"]
            elif cond:
                s.strength, s.notes = "ambiguous", s.notes + ["FL-13 conditional"]
            elif modal and s.strength == HARD:
                s.strength, s.notes = SOFT, s.notes + ["FL-12 expected, not confirmed"]
            signals.append(s)
    flags: list[str] = []
    if any("FL-12" in n for s in signals for n in s.notes):
        flags.append("expected_not_confirmed")
    target_named = None
    if target_aliases:
        ev_norm = normalize(evidence_text or "")
        target_named = any(a and a in ev_norm for a in target_aliases)
    if relation == "indirect" or target_named is False:
        for s in signals:
            if s.strength == HARD:
                s.strength = SOFT
                s.notes.append("FL-15 " + ("indirect relation" if relation == "indirect" else "target not named in evidence"))
    fired = sorted({s.rule_id for s in signals if s.rule_id} |
                   {n.split()[0] for s in signals for n in s.notes if n.startswith("FL-")})
    sig_dicts = [asdict(s) for s in signals]
    directional = [s for s in signals if s.implied and s.strength in (HARD, SOFT)]
    if not signals:
        return LogicResult(NOT_APPLICABLE, None, flags, sig_dicts, fired, "no financial variable with a direction")
    if not directional:
        reasons = sorted({"exposure_unknown" if s.strength == CONTEXT else "negated_or_conditional"
                          for s in signals})
        return LogicResult(AMBIGUOUS, None, flags + reasons, sig_dicts, fired,
                           "financial variables found but their company impact is not determinable")
    hard = {s.implied for s in directional if s.strength == HARD}
    soft = {s.implied for s in directional if s.strength == SOFT}
    if len(hard) > 1:
        return LogicResult(AMBIGUOUS, None, flags + ["mixed_signals"], sig_dicts, fired + ["FL-14"],
                           "firm signals point in both directions")
    if hard:
        imp, sev = next(iter(hard)), HARD
        if soft - hard:
            flags.append("mixed_signals")
    elif len(soft) > 1:
        return LogicResult(AMBIGUOUS, None, flags + ["mixed_signals"], sig_dicts, fired + ["FL-14"],
                           "soft signals point in both directions")
    else:
        imp, sev = next(iter(soft)), SOFT
    if polarity == imp:
        return LogicResult(CONSISTENT, None, flags, sig_dicts, fired, f"evidence implies {imp} ({sev} rule)")
    if polarity == "neutral":
        return LogicResult(AMBIGUOUS, None, flags + ["neutral_despite_directional_evidence"], sig_dicts,
                           fired + ["FL-16"], f"evidence implies {imp} but polarity is neutral")
    return LogicResult(CONTRADICTION, sev, flags, sig_dicts, fired,
                       f"evidence implies {imp} ({sev} rule) but polarity is {polarity}")
