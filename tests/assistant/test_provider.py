"""The Gemini provider's request discipline, with a fake SDK client: no real request is ever sent."""
import datetime as dt
import json

import pytest
from google.genai import errors

from egx_mi.assistant import provider as P

NOW = dt.datetime(2027, 1, 1, 12, 0, tzinfo=dt.timezone.utc).timestamp()   # 04:00 Pacific


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, **_kw):
        self.calls += 1
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return type("R", (), {"text": out})()


@pytest.fixture
def sdk(monkeypatch):
    holder = {}

    def install(*outcomes):
        models = FakeModels(outcomes)
        holder["models"] = models
        monkeypatch.setattr("google.genai.Client", lambda **_kw: type("C", (), {"models": models})())
        return models
    return install


def provider(tmp_path, **kw):
    slept = []
    p = P.GeminiProvider(api_key="test-key", quota=P.QuotaState(tmp_path / "quota.json"), clock=lambda: NOW,
                         sleep=slept.append, **kw)
    return p, slept


def busy():
    return errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "high demand"}})


def quota(details):
    return errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota",
                                              "details": details}})


def test_a_503_is_retried_once_after_a_short_wait(sdk, tmp_path):
    models = sdk(busy(), '{"intent": "ranking"}')
    p, slept = provider(tmp_path)
    assert p.understand({"q": 1}) == '{"intent": "ranking"}'
    assert models.calls == 2 and p.requests == 2 and slept == [p.retry_wait_s]


def test_two_503s_give_up_after_two_requests(sdk, tmp_path):
    models = sdk(busy(), busy())
    p, _ = provider(tmp_path)
    with pytest.raises(P.ProviderUnavailable):
        p.understand({})
    assert models.calls == 2


@pytest.mark.parametrize("err", [errors.ServerError(500, {"error": {"code": 500}}), TimeoutError("slow")])
def test_other_failures_are_not_retried(sdk, tmp_path, err):
    models = sdk(err)
    p, slept = provider(tmp_path)
    with pytest.raises(P.ProviderUnavailable):
        p.understand({})
    assert models.calls == 1 and slept == []


def test_a_daily_429_pauses_until_midnight_pacific_and_survives_a_restart(sdk, tmp_path):
    models = sdk(quota([{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                         "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]))
    p, slept = provider(tmp_path)
    with pytest.raises(P.ProviderUnavailable, match="daily"):
        p.understand({})
    assert models.calls == 1 and slept == []                       # never retried
    saved = json.loads((tmp_path / "quota.json").read_text())[p.model]
    assert saved["until"] == dt.datetime(2027, 1, 2, 8, 0, tzinfo=dt.timezone.utc).timestamp()  # 00:00 PST
    assert "test-key" not in (tmp_path / "quota.json").read_text()
    again, _ = provider(tmp_path)                                  # a new process reads the pause
    models = sdk('{"intent": "ranking"}')
    with pytest.raises(P.ProviderUnavailable, match="paused"):
        again.understand({})
    assert models.calls == 0 and again.requests == 0


def test_the_pause_is_per_model(sdk, tmp_path):
    sdk(quota([]))
    p, _ = provider(tmp_path)
    with pytest.raises(P.ProviderUnavailable):
        p.understand({})
    models = sdk('{"intent": "ranking"}')
    lite, _ = provider(tmp_path, model="gemini-3.5-flash-lite")
    assert lite.understand({}) == '{"intent": "ranking"}' and models.calls == 1


def test_a_per_minute_429_pauses_for_the_delay_given():
    until, reason = P.quota_pause('{"@type": "RetryInfo", "retryDelay": "34s"} '
                                  'GenerateRequestsPerMinutePerProjectPerModel-FreeTier', NOW)
    assert reason == "per minute" and until == NOW + 35


def test_a_429_that_says_nothing_is_treated_as_daily():
    until, reason = P.quota_pause("{}", NOW)
    assert reason.startswith("daily") and until == P.next_quota_reset(NOW)


def test_quota_resets_at_midnight_pacific_in_summer_too():
    summer = dt.datetime(2026, 7, 1, 20, 0, tzinfo=dt.timezone.utc).timestamp()   # 13:00 PDT
    assert P.next_quota_reset(summer) == dt.datetime(2026, 7, 2, 7, 0, tzinfo=dt.timezone.utc).timestamp()


def test_thinking_level_per_model(tmp_path):
    from google.genai import types
    flash, _ = provider(tmp_path)
    assert flash._config(types).thinking_config.thinking_level == types.ThinkingLevel.LOW
    lite, _ = provider(tmp_path, model="gemini-3.5-flash-lite")
    assert lite._config(types).thinking_config is None              # the docs name no levels: model default
    forced, _ = provider(tmp_path, model="gemini-3.5-flash-lite", thinking="minimal")
    assert forced._config(types).thinking_config.thinking_level == types.ThinkingLevel.MINIMAL


def test_gemini_model_is_selectable(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("DALIL_QUOTA_FILE", "off")
    assert P.GeminiProvider.from_env().model == "gemini-3.5-flash-lite"
    monkeypatch.delenv("GEMINI_MODEL")
    assert P.GeminiProvider.from_env().model == P.DEFAULT_MODEL == "gemini-3.8-flash"
    monkeypatch.setenv("DALIL_PROVIDER", "off")
    assert P.provider_from_env() is None
