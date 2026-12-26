"""Arabic-aware, sentence-aware, lossless article chunking."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Protocol, Sequence

BIDI_CONTROLS = frozenset(("\u202a", "\u200f", "\u061c"))
SENTENCE_END = ".!?؟"
_SENTENCE_RE = re.compile(rf".*?[{re.escape(SENTENCE_END)}](?:\s+|$)|.+$", re.DOTALL)

class TokenizerProtocol(Protocol):
    def encode(self, text: str) -> Sequence[Any]: ...

@dataclass(frozen=True)
class ArticleChunk:
    article_id: str | int
    chunk_index: int
    chunk_text: str
    token_count: int
    is_title_included: bool

def normalize_text(text: str) -> str:
    without_controls = "".join(char for char in text if char not in BIDI_CONTROLS)
    return " ".join(unicodedata.normalize("NFC", without_controls).split())

def _token_count(tokenizer: TokenizerProtocol, text: str) -> int:
    return len(tokenizer.encode(text))

def _split_sentences(text: str) -> list[str]:
    return [match.group(0) for match in _SENTENCE_RE.finditer(text) if match.group(0)]

def _split_oversized(text: str, tokenizer: TokenizerProtocol, maximum: int) -> list[str]:
    if _token_count(tokenizer, text) <= maximum:
        return [text]
    parts = list(re.finditer(r"\S+(?:\s+|$)", text))
    if not parts:
        raise ValueError("Cannot split an oversized whitespace-free sentence")
    segments, start, current_end = [], parts[0].start(), parts[0].start()
    for part in parts:
        candidate = text[start:part.end()]
        if _token_count(tokenizer, candidate) <= maximum:
            current_end = part.end()
            continue
        if current_end == start:
            raise ValueError("A single whitespace-delimited token exceeds max_tokens")
        segments.append(text[start:current_end])
        start, current_end = current_end, part.end()
    if current_end > start:
        segments.append(text[start:current_end])
    return segments

def chunk_article(article_id: str | int, title: str, body: str, tokenizer: TokenizerProtocol, *, target_tokens: int = 700, max_tokens: int = 760, overlap_tokens: int = 0, min_preferred_tokens: int = 100) -> list[ArticleChunk]:
    """Create deterministic, non-overlapping chunks whose concatenation is exact."""
    if target_tokens <= 0 or max_tokens <= 0 or target_tokens > max_tokens:
        raise ValueError("Require 0 < target_tokens <= max_tokens")
    if overlap_tokens != 0:
        raise ValueError("Stage 1 supports overlap_tokens=0 only")
    if min_preferred_tokens < 0:
        raise ValueError("min_preferred_tokens must be non-negative")
    title, body = title or "", body or ""
    source = f"{title}\n\n{body}" if title and body else title or body
    if not source:
        return []
    title_prefix = f"{title}\n\n" if title and body else title
    if title_prefix and _token_count(tokenizer, title_prefix) > max_tokens:
        raise ValueError("Title must remain intact but exceeds max_tokens")
    units = [title_prefix] if title_prefix else []
    for unit in (_split_sentences(body) if body else []):
        units.extend(_split_oversized(unit, tokenizer, max_tokens))
    if not units:
        units = _split_oversized(source, tokenizer, max_tokens)
    chunks, current = [], ""
    for unit in units:
        candidate = current + unit
        if current and _token_count(tokenizer, candidate) > target_tokens:
            chunks.append(current)
            current = unit
        else:
            current = candidate
        if _token_count(tokenizer, current) > max_tokens:
            raise ValueError("Generated chunk exceeds max_tokens")
    if current:
        chunks.append(current)
    merged = []
    for chunk in chunks:
        if merged and _token_count(tokenizer, merged[-1]) < min_preferred_tokens and _token_count(tokenizer, merged[-1] + chunk) <= max_tokens:
            merged[-1] += chunk
        else:
            merged.append(chunk)
    if "".join(merged) != source:
        raise AssertionError("Chunk reconstruction is not lossless")
    return [ArticleChunk(article_id, index, chunk, _token_count(tokenizer, chunk), index == 0 and bool(title_prefix)) for index, chunk in enumerate(merged)]
