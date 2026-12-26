import unicodedata

import pytest

from egx_mi.nlp.laya.chunking import chunk_article, normalize_text


class FakeTokenizer:
    def encode(self, text):
        return text.split()


TOKENIZER = FakeTokenizer()


def test_normalization_removes_controls_and_uses_nfc():
    assert normalize_text("ا\u200f  ب\u202a\u061c") == "ا ب"
    assert normalize_text("\u064a\u064e") == unicodedata.normalize("NFC", "\u064a\u064e")


def test_title_is_intact_and_reconstruction_is_lossless():
    title, body = "عنوان الخبر", "جملة أولى. جملة ثانية؟ رقم 10.5% ومبلغ 2 مليون جنيه."
    chunks = chunk_article("a", title, body, TOKENIZER, target_tokens=6, max_tokens=8)
    assert chunks[0].is_title_included
    assert "".join(chunk.chunk_text for chunk in chunks) == f"{title}\n\n{body}"
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.token_count <= 8 for chunk in chunks)


def test_arabic_and_english_sentence_boundaries():
    chunks = chunk_article("a", "Title", "عربي؟ English! Final.", TOKENIZER, target_tokens=2, max_tokens=3)
    assert "".join(chunk.chunk_text for chunk in chunks) == "Title\n\nعربي؟ English! Final."
    assert len(chunks) >= 2


def test_oversized_sentence_splits_on_whitespace_without_loss():
    body = " ".join(f"كلمة{i}" for i in range(20)) + "."
    chunks = chunk_article("a", "T", body, TOKENIZER, target_tokens=5, max_tokens=6)
    assert "".join(chunk.chunk_text for chunk in chunks) == f"T\n\n{body}"
    assert all(chunk.token_count <= 6 for chunk in chunks)


def test_empty_article_and_nonzero_overlap_are_rejected():
    assert chunk_article("a", "", "", TOKENIZER) == []
    with pytest.raises(ValueError, match="overlap"):
        chunk_article("a", "T", "Body.", TOKENIZER, overlap_tokens=1)
