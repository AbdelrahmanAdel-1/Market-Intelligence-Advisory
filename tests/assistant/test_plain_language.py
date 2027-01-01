"""Plain language in Dalil (docs/glossary.md): no fixed text or template names Laya, JAIS or LLM.

The old names are still understood in questions; they are never written in answers.
"""
from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path

from egx_mi.assistant import glossary, templates
from egx_mi.assistant.local import _term
from egx_mi.assistant.resolve import normalise

TERMS = re.compile(r"\b(Laya|JAIS|LLM)\b")
ASSISTANT = Path(glossary.__file__).parent
# Modules whose string literals can reach the user. provider.py and decision.py are prompts sent to the model, never shown.
SHOWN = ("templates.py", "glossary.py", "engine.py", "plan.py", "local.py", "smalltalk.py")


def _literals(path: Path) -> list[str]:
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline):
        if tok.type == tokenize.STRING and not tok.string.lstrip("rbuRBUfF").startswith(('"""', "'''")):
            out.append(tok.string)
    return out


def test_no_technical_tool_names_in_shown_strings():
    found = [(p.name, s) for name in SHOWN if (p := ASSISTANT / name).exists() for s in _literals(p) if TERMS.search(s)]
    assert found == []


def test_glossary_and_labels_use_the_app_names():
    for key, (en, ar, def_en, def_ar, _href) in glossary.TERMS.items():
        for text in (en, ar, def_en, def_ar):
            assert not TERMS.search(text), (key, text)
    assert templates.MODEL_LABEL["sentiment"][0] == "Price + news tone"
    assert templates.MODEL_LABEL["analysis"][0] == "Price + news events"


def test_old_names_are_still_understood():
    for question, key in [("what is laya", "laya_sentiment"), ("what is JAIS", "jais_events"),
                          ("what is the naive baseline", "naive_baseline"), ("what is walk forward", "walk_forward"),
                          ("what is the simple rule", "naive_baseline"), ("what is news tone", "laya_sentiment"),
                          ("what are news events", "jais_events"), ("what does trained only on the past mean", "walk_forward")]:
        assert _term(normalise(question))[0] == key, question
