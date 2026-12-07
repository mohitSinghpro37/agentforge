"""OpenAI adapter request shaping, without network access."""
from __future__ import annotations

from typing import Any

import pytest

from app.llm.adapters import openai as oa
from app.llm.base_provider import ChatMessage, LLMRequest, ProviderConfig, ProviderError

OK = {"model": "m", "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
      "usage": {"prompt_tokens": 3, "completion_tokens": 2}}


def _req() -> LLMRequest:
    return LLMRequest(model="m", messages=[ChatMessage(role="user", content="hi")], temperature=0.2, max_tokens=100)


def test_openai_uses_max_completion_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(oa, "request_json", lambda *a, **k: (sent.append(dict(k["json"])), OK)[1])
    p = oa.OpenAIProvider(ProviderConfig(provider_type="openai", name="o", api_key="sk-x"))
    resp = p.complete(_req())
    assert resp.usage.input_tokens == 3
    assert sent[0]["max_completion_tokens"] == 100 and "max_tokens" not in sent[0]


def test_compatible_keeps_max_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(oa, "request_json", lambda *a, **k: (sent.append(dict(k["json"])), OK)[1])
    oa.GroqProvider(ProviderConfig(provider_type="groq", name="g", api_key="k")).complete(_req())
    assert sent[0]["max_tokens"] == 100


def test_retries_without_unsupported_temperature(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []

    def fake(*a: Any, **k: Any) -> dict[str, Any]:
        sent.append(dict(k["json"]))
        if "temperature" in k["json"]:
            raise ProviderError("OpenAI: HTTP 400: Unsupported value: 'temperature'", status_code=400)
        return OK

    monkeypatch.setattr(oa, "request_json", fake)
    oa.OpenAIProvider(ProviderConfig(provider_type="openai", name="o", api_key="sk-x")).complete(_req())
    assert len(sent) == 2 and "temperature" not in sent[1]
