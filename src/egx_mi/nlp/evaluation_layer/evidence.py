"""
Evidence grounding (G3): is `evidence_text` a verbatim passage of the article?

Loop "Expected Output from the LLM": "Copy evidence_text verbatim from one continuous passage,
preserving wording and punctuation"; Python "verifies the quote". Matching levels, strongest first:

  exact         evidence is a substring of the article text as supplied
  normalized    equal after invisible / orthographic normalisation only: Unicode NFKC, bidi and
                zero-width controls, tatweel, Arabic diacritics, Arabic-Indic digits, quote glyphs,
                whitespace. Wording and punctuation are unchanged, so this is still verbatim.
  loose         equal after also folding letter variants (alef forms, alef maqsura, ta marbuta,
                hamza seats) and dropping punctuation. Wording kept; the quote is NOT verbatim.
  segmented     the evidence joins several passages with "..." and EVERY piece is an exact or
                normalized passage: grounded, but not the one continuous passage the contract asks for.
  approximate   >= approx_min_coverage of the evidence tokens occur, in order, in the article
                (token alignment, difflib). Sub-kinds: "spliced" (pieces of several passages, the
                contract requires one continuous passage) and "near" (paraphrase or edits).
  not_found     none of the above
  cannot_evaluate  evidence or article text missing

Only exact and normalized certify a quotation (configurable). Similarity never certifies a
fabricated quote: approximate is reported as not verbatim. Nothing is rewritten; the original
evidence text is kept. No model call, O(article tokens x evidence tokens) per record.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from typing import Optional

EXACT, NORMALIZED, LOOSE, SEGMENTED, APPROXIMATE, NOT_FOUND, CANNOT_EVALUATE = (
    "exact", "normalized", "loose", "segmented", "approximate", "not_found", "cannot_evaluate")
LEVELS = (EXACT, NORMALIZED, LOOSE, SEGMENTED, APPROXIMATE, NOT_FOUND, CANNOT_EVALUATE)
_ELLIPSIS = re.compile(r"\s*(?:\.{2,}|…)\s*")

_CONTROLS = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad]")
_DIACRITICS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_TATWEEL = "\u0640"
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_QUOTES = str.maketrans({"«": '"', "»": '"', "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "`": "'"})
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
_WS = re.compile(r"\s+")


def normalize_basic(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "")
    return _WS.sub(" ", _CONTROLS.sub("", s)).strip()


def normalize_orthographic(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = _CONTROLS.sub("", s).replace(_TATWEEL, "")
    s = _DIACRITICS.sub("", s).translate(_DIGITS).translate(_QUOTES)
    return _WS.sub(" ", s).strip()


def normalize_loose(s: str) -> str:
    s = normalize_orthographic(s).translate(_LETTERS)
    s = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in s)
    return _WS.sub(" ", s).strip()


@dataclass
class EvidenceMatch:
    level: str
    coverage: Optional[float] = None          # share of evidence tokens aligned (approximate level)
    kind: Optional[str] = None                # approximate: spliced | near
    location: Optional[str] = None            # headline | body | headline_and_body | unknown
    segments: int = 0                         # aligned article passages (>= 2 tokens each)
    evidence_chars: int = 0
    matched_article_excerpt: Optional[str] = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _location(start: int, end: int, headline_len: Optional[int]) -> str:
    if headline_len is None:
        return "unknown"
    if end <= headline_len:
        return "headline"
    if start >= headline_len:
        return "body"
    return "headline_and_body"


def match_evidence(evidence: Optional[str], article: Optional[str], headline: Optional[str] = None,
                   approx_min_coverage: float = 0.8, min_segment_tokens: int = 2) -> EvidenceMatch:
    if not isinstance(evidence, str) or not evidence.strip():
        return EvidenceMatch(CANNOT_EVALUATE, notes=["evidence missing"])
    if not isinstance(article, str) or not article.strip():
        return EvidenceMatch(CANNOT_EVALUATE, evidence_chars=len(evidence), notes=["article text missing"])
    n = len(evidence.strip())
    head = None
    if isinstance(headline, str) and headline.strip():
        head = headline
    for level, fn in ((EXACT, lambda s: s), (NORMALIZED, normalize_basic), (NORMALIZED, normalize_orthographic),
                      (LOOSE, normalize_loose)):
        a, e = fn(article), fn(evidence.strip())
        i = a.find(e) if e else -1
        if i >= 0:
            hl = len(fn(head)) if head else None
            # the headline is the first part of article_text when the adapter builds it as title + body
            if hl is not None and not a.startswith(fn(head)):
                hl = None
            return EvidenceMatch(level, 1.0, None, _location(i, i + len(e), hl), 1, n, a[i:i + len(e)][:300])
    pieces = [x for x in _ELLIPSIS.split(evidence.strip()) if len(x.strip()) >= 10]
    if len(pieces) >= 2:
        sub = [match_evidence(x, article, headline, approx_min_coverage, min_segment_tokens) for x in pieces]
        if all(m.level in (EXACT, NORMALIZED) for m in sub):
            return EvidenceMatch(SEGMENTED, 1.0, "ellipsis_joined", "unknown", len(pieces), n,
                                 " ... ".join((m.matched_article_excerpt or "")[:120] for m in sub),
                                 [f"piece levels: {[m.level for m in sub]}"])
    at, et = normalize_loose(article).split(), normalize_loose(evidence).split()
    if not et:
        return EvidenceMatch(NOT_FOUND, 0.0, evidence_chars=n)
    sm = SequenceMatcher(None, at, et, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size >= min_segment_tokens]
    matched = sum(b.size for b in blocks)
    cov = matched / len(et)
    if cov >= approx_min_coverage and blocks:
        # spliced: aligned blocks come from article passages that are not adjacent (gap > 3 tokens)
        gaps = [blocks[k + 1].a - (blocks[k].a + blocks[k].size) for k in range(len(blocks) - 1)]
        kind = "spliced" if any(g > 3 for g in gaps) else "near"
        first, last = blocks[0], blocks[-1]
        excerpt = " ".join(at[first.a:last.a + last.size])[:300]
        return EvidenceMatch(APPROXIMATE, round(cov, 4), kind, "unknown", len(blocks), n, excerpt)
    return EvidenceMatch(NOT_FOUND, round(cov, 4), None, None, len(blocks), n)
