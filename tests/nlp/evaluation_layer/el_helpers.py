import copy
from datetime import datetime, timezone

import pytest

from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.config import load_config

EVIDENCE = "اقترح مجلس إدارة شركة ابوقير للاسمدة والصناعات الكيماوية، توزيعات نقدية للمساهمين بقيمة 1.5 مليار جنيه"
TEXT = "ابوقير للاسمدة\n\n" + EVIDENCE + " عن العام المالي 2020-2021 بواقع كوبون 1.2 جنيه للسهم."
CID = "EGXCO_EGS38191C010"
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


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
    e = {"event_type": "dividend", "event_description": "Abu Qir proposed a EGP 1.5 billion cash dividend.",
         "impact_subject": [], "impact_scope": "firm_level", "time_horizon": "short", "confidence": 0.9,
         "evidence_text": EVIDENCE,
         "affected_companies": [{"company_id": CID, "relation": "direct", "sentiment_polarity": "positive",
                                 "sentiment_intensity": "moderate"}]}
    e.update(kw)
    return e


def make_company(**kw):
    c = {"company_id": CID, "relation": "direct", "sentiment_polarity": "positive", "sentiment_intensity": "moderate"}
    c.update(kw)
    return c


def make_laya(pos=0.7, neg=0.1, neu=0.2, **kw):
    r = {"article_id": "17407", "sentiment_positive_probability": pos, "sentiment_negative_probability": neg,
         "sentiment_neutral_probability": neu, "predicted_sentiment": "positive", "model_id": "laya",
         "model_version": "v1", "prompt_version": "laya-sentiment-v1", "processing_status": "success"}
    r.update(kw)
    return r


def packets_for(event=None, company=None, article=None, laya="default", output=None, attempt=0):
    ev = event if event is not None else make_event()
    if company is not None:
        ev = dict(ev, affected_companies=[company])
    out = output if output is not None else {"article_id": "17407", "news_type": "direct", "events": [ev]}
    lay = make_laya() if laya == "default" else laya
    return build_packets(article or make_article(), out, lay, {"model_name": "qwen3.5:9b"}, attempt)


@pytest.fixture
def ctx():
    return {"now": NOW}
