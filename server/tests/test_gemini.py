"""Gemini adapter: the request limit (429) is retried in the adapter, and the wait is announced to the caller."""
from types import SimpleNamespace

import pytest
from google.genai import errors

from app.agent import waiting
from app.agent.providers import gemini
from app.agent.types import Msg, ProviderError


def _resp(text):
    part = SimpleNamespace(text=text, thought=False, function_call=None, thought_signature=None)
    cand = SimpleNamespace(content=SimpleNamespace(parts=[part]), finish_reason=None)
    return SimpleNamespace(candidates=[cand], usage_metadata=None)


def _limit(delay="7s"):
    return errors.ClientError(429, {"error": {"code": 429, "message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED",
                                              "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                           "retryDelay": delay}]}})


def _provider(monkeypatch, answers):
    p = gemini.GeminiProvider("gemini-test", "key")
    calls = iter(answers)

    def generate_content(**_):
        a = next(calls)
        if isinstance(a, Exception):
            raise a
        return a
    p.client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    slept = []
    monkeypatch.setattr(gemini.time, "sleep", slept.append)
    return p, slept


def test_rate_limit_is_retried_and_announced(monkeypatch):
    p, slept = _provider(monkeypatch, [_limit("7s"), _limit("200s"), _resp("ok")])
    seen = []
    with waiting.on_rate_limit(seen.append):
        turn = p.complete("sys", [Msg(role="user", text="hi")], [])
    assert turn.text == "ok"
    assert seen == slept == [7.0, 60]          # retryDelay from the answer, at most a minute


def test_rate_limit_gives_up_with_an_unavailable_error(monkeypatch):
    p, slept = _provider(monkeypatch, [_limit("") for _ in range(len(gemini.RATE_LIMIT_WAITS) + 1)])
    with pytest.raises(ProviderError) as e:
        p.complete("sys", [Msg(role="user", text="hi")], [])
    assert e.value.status == 429 and e.value.unavailable
    assert slept == list(gemini.RATE_LIMIT_WAITS)


def test_other_errors_are_not_retried(monkeypatch):
    p, slept = _provider(monkeypatch, [errors.ClientError(400, {"error": {"code": 400, "message": "bad"}})])
    with pytest.raises(ProviderError):
        p.complete("sys", [Msg(role="user", text="hi")], [])
    assert slept == []


def test_the_analysis_shows_the_wait(monkeypatch):
    from app.food import llm
    monkeypatch.setattr(llm.model, "label", lambda: "Gemini")
    steps = []
    llm.rate_limit_notice(lambda icon, text, level="info": steps.append((icon, text, level)))(20)
    assert steps and steps[0][0] == "⏳" and "20" in steps[0][1] and steps[0][2] == "warn"
