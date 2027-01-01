"""The Gemini Decision 2 provider, with a mock HTTP transport: no real request is ever sent."""
import datetime as dt
import json

import httpx
import pytest

from egx_mi.assistant import decision as DP
from egx_mi.assistant import provider as P
from egx_mi.assistant.schema import parse_understood

NOW = dt.datetime(2027, 1, 1, 12, 0, tzinfo=dt.timezone.utc).timestamp()   # 04:00 Pacific
COMPANIES = [("ABUK", "Abu Qir Fertilizers", "أبوقير للأسمدة"), ("COMI", "Commercial International Bank", "البنك التجاري الدولي"),
             ("EKHO", "Egypt Kuwait Holding", None)]


def payload(question: str, previous=None) -> dict:
    return P.build_payload(question, companies=COMPANIES, first="2021-10-27", last="2022-06-22",
                           context={"page": "/risk-ranking", "model": "price"}, previous=previous)


def answers(intent="company_rank", p=0.97, companies=(0.98, 0.02, 0.01), **choices) -> dict:
    out = {"intent": {"type": "choice", "choice": intent, "probabilities": {intent: p}, "confidence": p}}
    for name, default in (("model", "none"), ("date_keyword", "none"), ("top_n", "none"), ("term", "none"),
                          ("period", "none"), ("unsupported_part", "none")):
        out[name] = {"type": "choice", "choice": choices.get(name, default), "confidence": 0.9}
    for i, v in enumerate(companies):
        out[f"company_{i}"] = {"type": "noul", "noul": v, "confidence": 0.9}
    return {"answers": out, "usage": {"total_output_tokens": 0}}


def provider(tmp_path, *responses):
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        out = queue.pop(0)
        if isinstance(out, Exception):
            raise out
        status, body = out
        return httpx.Response(status, json=body)

    slept: list[float] = []
    p = DP.DecisionProvider(api_key="test-key", quota=P.QuotaState(tmp_path / "quota.json"), clock=lambda: NOW,
                            sleep=slept.append, transport=httpx.MockTransport(handler))
    return p, seen, slept


def test_request_shape_fixed_options_and_no_key_in_body(tmp_path):
    p, seen, _ = provider(tmp_path, (200, answers()))
    p.understand(payload("What is ABUK's rank?"))
    req = seen[0]
    assert str(req.url) == DP.ENDPOINT
    assert req.headers["x-goog-api-key"] == "test-key"
    body = json.loads(req.content)
    assert "test-key" not in req.content.decode()
    assert body["model"] == "gemini-decision-2"
    assert body["input"].startswith("Question: What is ABUK's rank?")
    qs = body["questions"]
    assert set(qs["intent"]["criteria"]) == set(P.INTENT_HINTS)
    assert set(qs["model"]["criteria"]) == {"A", "B", "C", "D", "none"}
    assert set(qs["top_n"]["criteria"]) == {"none", *map(str, range(1, 16))}
    assert [k for k in qs if k.startswith("company_")] == ["company_0", "company_1", "company_2"]
    assert all(q["type"] == "noul" for k, q in qs.items() if k.startswith("company_"))
    assert all(2 <= len(q["criteria"]) <= 255 for q in qs.values() if q["type"] == "choice")
    assert all(len(k) <= 64 for q in qs.values() for k in q.get("criteria", {}))


def test_answers_become_a_valid_understanding(tmp_path):
    p, _, _ = provider(tmp_path, (200, answers("ranking", companies=(0.1, 0.2, 0.1), model="B", top_n="5",
                                               date_keyword="latest")))
    u = parse_understood(p.understand(payload("top 5 for model B on the latest day")), "top 5 for model B on the latest day")
    assert (u.intent, u.model, u.top_n, u.date_keyword, u.companies) == ("ranking", "B", 5, "latest", ())
    assert p.requests == 1


def test_companies_above_half_most_likely_first_at_most_three(tmp_path):
    p, _, _ = provider(tmp_path, (200, answers("compare_companies", companies=(0.6, 0.99, 0.49))))
    u = parse_understood(p.understand(payload("قارن البنك التجاري الدولي وأبوقير")), "قارن البنك التجاري الدولي وأبوقير")
    assert u.companies == ("COMI", "ABUK")
    assert u.language == "ar"


def test_an_unsure_intent_becomes_clarification(tmp_path):
    p, _, _ = provider(tmp_path, (200, answers("news", p=0.41)))
    assert json.loads(p.understand(payload("hmm ABUK?")))["intent"] == "clarification_needed"


@pytest.mark.parametrize("question, date, date_from", [
    ("ABUK rank on 2022-05-26", "2022-05-26", ""),
    ("why did ABUK move between 1 May 2022 and May 26, 2022", "2022-05-26", "2022-05-01"),
    ("ترتيب أبوقير يوم ٢٦ مايو ٢٠٢٢", "2022-05-26", ""),
    ("ABUK rank last week", "", ""),
])
def test_dates_are_read_locally_never_by_the_model(question, date, date_from):
    assert DP.read_dates(question) == (date, date_from)


def test_a_503_is_retried_once_after_a_short_wait(tmp_path):
    p, seen, slept = provider(tmp_path, (503, {}), (200, answers()))
    p.understand(payload("ABUK rank"))
    assert (len(seen), p.requests, slept) == (2, 2, [3.0])


def test_two_503s_give_up(tmp_path):
    p, _seen, _ = provider(tmp_path, (503, {}), (503, {}))
    with pytest.raises(P.ProviderUnavailable):
        p.understand(payload("ABUK rank"))
    assert p.requests == 2


@pytest.mark.parametrize("out", [(500, {}), (504, {}), (400, {"error": {"code": "safety", "message": "echoes the question"}}),
                                 httpx.ReadTimeout("slow")])
def test_other_failures_are_not_retried_and_never_echo_the_message(tmp_path, out):
    p, seen, _ = provider(tmp_path, out)
    with pytest.raises(P.ProviderUnavailable) as e:
        p.understand(payload("ABUK rank"))
    assert len(seen) == 1 and "echoes" not in str(e.value)


def test_a_daily_429_pauses_this_model_and_sends_nothing_more(tmp_path):
    p, seen, _ = provider(tmp_path, (429, {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota PerDay"}}))
    with pytest.raises(P.ProviderUnavailable):
        p.understand(payload("ABUK rank"))
    again, seen2, _ = provider(tmp_path)
    with pytest.raises(P.ProviderUnavailable, match="paused"):
        again.understand(payload("ABUK rank"))
    assert (len(seen), len(seen2), again.requests) == (1, 0, 0)
    saved = json.loads((tmp_path / "quota.json").read_text(encoding="utf-8"))
    assert list(saved) == ["gemini-decision-2"]


def test_a_missing_answer_is_unavailable_not_a_guess(tmp_path):
    body = answers()
    del body["answers"]["model"]
    p, _, _ = provider(tmp_path, (200, body))
    with pytest.raises(P.ProviderUnavailable):
        p.understand(payload("ABUK rank"))


def test_selected_by_env(monkeypatch):
    monkeypatch.setenv("DALIL_PROVIDER", "decision")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("DALIL_QUOTA_FILE", "off")
    p = P.provider_from_env()
    assert isinstance(p, DP.DecisionProvider) and p.model == "gemini-decision-2"
