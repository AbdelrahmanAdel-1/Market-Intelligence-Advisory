import copy
from datetime import datetime, timezone
from pathlib import Path

import pytest

from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.config import load_config

EVIDENCE = "اقترح مجلس إدارة شركة ابوقير للاسمدة والصناعات الكيماوية، توزيعات نقدية للمساهمين بقيمة 1.5 مليار جنيه"
TEXT = "ابوقير للاسمدة\n\n" + EVIDENCE + " عن العام المالي 2020-2021 بواقع كوبون 1.2 جنيه للسهم."
CID = "EGXCO_EGS38191C010"
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
# G2 company-mention reference (a required dependency): in-memory for library calls, CSV for file runs.
ALIASES = {CID: ["ابوقير للاسمدة"]}
ALIAS_CSV = Path(__file__).parent / "fixtures" / "g2_mention_reference_TEST.csv"


@pytest.fixture(scope="session")
def base_cfg():
    return load_config()


@pytest.fixture
def cfg(base_cfg):
    return copy.deepcopy(base_cfg)


def make_article(**kw):
    a = {"article_id": "17407", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "collected_at": "2021-09-01T11:00:00+02:00",
         "source": "Al Mal", "url": "https://example.test/17407", "company_ids": [CID]}
    a.update(kw)
    return a


def make_event(**kw):
    """Official contract (Loop "Expected Output from the LLM"): raw event with numeric intensity."""
    e = {"event_type": "dividends", "event_status": "proposed", "evidence_text": EVIDENCE, "time_horizon": "short",
         "affected_companies": [{"company_id": CID, "sentiment_polarity": "positive", "sentiment_intensity": 0.6}],
         "confidence": 0.9}
    e.update(kw)
    return e


def make_company(**kw):
    c = {"company_id": CID, "sentiment_polarity": "positive", "sentiment_intensity": 0.6}
    c.update(kw)
    return c


def make_laya(pos=0.7, neg=0.1, neu=0.2, **kw):
    r = {"article_id": "17407", "sentiment_positive_probability": pos, "sentiment_negative_probability": neg,
         "sentiment_neutral_probability": neu, "predicted_sentiment": "positive", "model_id": "laya",
         "model_version": "v1", "prompt_version": "laya-sentiment-v1", "processing_status": "success"}
    r.update(kw)
    return r


def packets_for(event=None, company=None, article=None, laya="default", output=None, attempt=0, envelope=None,
                versions=None):
    ev = event if event is not None else make_event()
    if company is not None:
        ev = dict(ev, affected_companies=[company])
    out = output if output is not None else {"events": [ev]}
    lay = make_laya(article_id=(article or make_article()).get("article_id")) if laya == "default" else laya
    return build_packets(article or make_article(), out, lay, versions or {"model_name": "qwen3.5:9b"}, attempt,
                         envelope=envelope)


# Metadata with which an empty events array is a verified "no event" result (v1.2).
NO_EVENT = {"generation_status": "success", "pipeline_completeness": {
    "status": "complete", "candidate_events": 0, "emitted_events": 0, "dropped": []}}


def with_universe(cfg, *extra):
    """The PoC universe plus invented test companies."""
    cfg["guardrails"]["G2_target_grounding"]["poc_company_universe"] += [{"company_id": c, "ticker": "TEST"} for c in extra]
    return cfg


def without_evidence_attribution(cfg):
    """Tests of other rules whose second evidence passage does not name the company."""
    cfg["guardrails"]["G2_target_grounding"]["evidence_attribution"]["enabled"] = False
    return cfg


def without_mention_check(cfg):
    """Tests of other guardrails whose fixture text does not name every target company: the G2 mention check is
    switched off explicitly (entity_mention not_applicable) instead of silently lacking a reference."""
    cfg["guardrails"]["G2_target_grounding"]["require_alias_in_text"] = False
    return cfg


@pytest.fixture
def ctx():
    return {"now": NOW, "company_aliases": ALIASES}


# ----------------------------------------------------------------------------- v0.9 Feedback Layer / Loop 1
JAIS = "jais3-7b-sft"
TE = "EGXCO_EGS48031C016"


class ScriptedProvider:
    """Deterministic test double of a same-model correction provider (tests only; never a production provider).
    script items: an output object/string, an exception instance to raise, or a CorrectionResponse."""
    capability = "scripted (test double)"

    def __init__(self, script, model_name=JAIS, metadata=None):
        self.script, self.model_name, self.metadata, self.calls = list(script), model_name, metadata or {}, []

    def correct(self, request):
        from egx_mi.nlp.evaluation_layer.correction import CorrectionResponse
        self.calls.append(request)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, CorrectionResponse):
            return item
        return CorrectionResponse("ok", output=item, model_name=self.model_name, model_version="test",
                                  latency_s=0.01, metadata=dict(self.metadata))


def jais_envelope(output, **kw):
    e = {"article_id": "17407", "model_name": JAIS, "model_version": "test", "prompt_version": "p",
         "output": output, "pipeline_stage_retry_limit": 3}
    e.update(kw)
    return e


def run_loop(cfg, ctx, output, script=None, *, article=None, laya="default", repo=None, provider=None,
             envelope=None, providers="default"):
    from egx_mi.nlp.evaluation_layer.correction import ProviderRegistry
    from egx_mi.nlp.evaluation_layer.feedback_repository import (
        InMemoryFeedbackRepository,
    )
    from egx_mi.nlp.evaluation_layer.loop1 import Loop1Orchestrator
    repo = repo if repo is not None else InMemoryFeedbackRepository(allow_synthetic=True)
    prov = provider if provider is not None else ScriptedProvider(script or [])
    reg = ProviderRegistry({JAIS: prov}) if providers == "default" else providers
    orch = Loop1Orchestrator(cfg, ctx, repo, reg, synthetic=True)
    out = orch.process_article(article or make_article(), envelope or jais_envelope(output),
                               make_laya() if laya == "default" else laya)
    return out, repo, prov
