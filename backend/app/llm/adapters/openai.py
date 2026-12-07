"""OpenAI Chat Completions adapter, also the base for OpenAI-compatible APIs
(Groq, Azure OpenAI, custom endpoints)."""
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx

from app.llm.base_provider import (
    BaseProvider,
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
    ProviderError,
    TokenUsage,
    ToolCall,
)
from app.llm.http_utils import raise_for_status, request_json


class OpenAIProvider(BaseProvider):
    provider_type = "openai"
    display_name = "OpenAI"
    default_base_url = "https://api.openai.com/v1"
    capabilities = ProviderCapabilities(streaming=True, tool_calling=True, json_mode=True, list_models=True)
    suggested_models: list[str] = []  # discovered via /models
    # OpenAI's own API accepts max_completion_tokens for every chat model and reasoning models
    # reject max_tokens. Compatible servers (Groq, vLLM, Azure on older API versions) may not.
    prefer_max_completion_tokens = True

    # -- hooks for subclasses -------------------------------------------------
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._require_key()}", "Content-Type": "application/json"}

    def _chat_url(self, model: str) -> str:
        return f"{self.base_url}/chat/completions"

    def _models_url(self) -> str:
        return f"{self.base_url}/models"

    def _params(self) -> dict[str, str] | None:
        return None

    def _payload(self, request: LLMRequest, stream: bool = False) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages += [{"role": m.role, "content": m.content} for m in request.messages]
        payload: dict[str, Any] = {"model": request.model, "messages": messages, "max_tokens": request.max_tokens}
        if self.prefer_max_completion_tokens or self.config.options.get("use_max_completion_tokens"):
            payload["max_completion_tokens"] = payload.pop("max_tokens")
        if request.temperature is not None and not self.config.options.get("omit_temperature"):
            payload["temperature"] = request.temperature
        if request.json_mode and self.capabilities.json_mode and not self.config.options.get("disable_json_mode"):
            payload["response_format"] = {"type": "json_object"}
        if request.tools:
            payload["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                for t in request.tools
            ]
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        return payload

    # -- interface -------------------------------------------------------------
    def _post_chat(self, request: LLMRequest) -> dict[str, Any]:
        payload = self._payload(request)
        try:
            return request_json(
                "POST", self._chat_url(request.model), self.display_name,
                headers=self._headers(), json=payload, params=self._params(),
                timeout=request.timeout_seconds,
            )
        except ProviderError as exc:
            # Some models (e.g. reasoning models) only accept the default temperature.
            if exc.status_code == 400 and "temperature" in str(exc) and "temperature" in payload:
                payload.pop("temperature")
                return request_json(
                    "POST", self._chat_url(request.model), self.display_name,
                    headers=self._headers(), json=payload, params=self._params(),
                    timeout=request.timeout_seconds,
                )
            raise

    def complete(self, request: LLMRequest) -> LLMResponse:
        data = self._post_chat(request)
        try:
            choice = data["choices"][0]
        except (KeyError, IndexError) as exc:
            raise ProviderError(f"{self.display_name}: response has no choices") from exc
        msg = choice.get("message") or {}
        tool_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {"_raw": fn.get("arguments")}
            tool_calls.append(ToolCall(id=tc.get("id", ""), name=fn.get("name", ""), arguments=args))
        usage = data.get("usage")
        return LLMResponse(
            text=msg.get("content") or "",
            model=data.get("model", request.model),
            usage=TokenUsage(
                input_tokens=(usage or {}).get("prompt_tokens", 0),
                output_tokens=(usage or {}).get("completion_tokens", 0),
                reported=usage is not None,
            ),
            finish_reason=choice.get("finish_reason"),
            tool_calls=tool_calls,
        )

    def stream(self, request: LLMRequest) -> Iterator[str]:
        with httpx.Client(timeout=request.timeout_seconds) as client:
            with client.stream(
                "POST", self._chat_url(request.model), headers=self._headers(),
                json=self._payload(request, stream=True), params=self._params(),
            ) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    raise_for_status(resp, self.display_name)
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        delta = json.loads(chunk)["choices"][0]["delta"].get("content")
                    except (ValueError, KeyError, IndexError):
                        continue
                    if delta:
                        yield delta

    def list_models(self) -> list[str]:
        data = request_json("GET", self._models_url(), self.display_name, headers=self._headers(), params=self._params(), timeout=20)
        return sorted(m.get("id", "") for m in data.get("data", []) if m.get("id"))


class OpenAICompatibleProvider(OpenAIProvider):
    """Any server exposing the OpenAI Chat Completions API (vLLM, LM Studio, LiteLLM, ...)."""

    prefer_max_completion_tokens = False
    provider_type = "openai_compatible"
    display_name = "OpenAI-compatible"
    default_base_url = None
    requires_api_key = False

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _chat_url(self, model: str) -> str:
        if not self.base_url:
            raise ProviderError("OpenAI-compatible provider requires a base URL")
        return super()._chat_url(model)


class GroqProvider(OpenAIProvider):
    prefer_max_completion_tokens = False
    provider_type = "groq"
    display_name = "Groq"
    default_base_url = "https://api.groq.com/openai/v1"


class AzureOpenAIProvider(OpenAIProvider):
    """Azure OpenAI: base_url is the resource endpoint, model is the deployment name."""

    prefer_max_completion_tokens = False
    provider_type = "azure_openai"
    display_name = "Azure OpenAI"
    default_base_url = None
    capabilities = ProviderCapabilities(streaming=True, tool_calling=True, json_mode=True, list_models=False)

    def _headers(self) -> dict[str, str]:
        return {"api-key": self._require_key(), "Content-Type": "application/json"}

    def _params(self) -> dict[str, str]:
        return {"api-version": self.config.options.get("api_version", "2024-10-21")}

    def _chat_url(self, model: str) -> str:
        if not self.base_url:
            raise ProviderError("Azure OpenAI requires the resource endpoint as base URL")
        return f"{self.base_url}/openai/deployments/{model}/chat/completions"

    def list_models(self) -> list[str]:
        # Deployments are not listable with a data-plane key; use configured ones.
        deployments = self.config.options.get("deployments") or []
        if self.config.default_model and self.config.default_model not in deployments:
            deployments = [self.config.default_model, *deployments]
        return list(deployments)

    def health_check(self):  # type: ignore[no-untyped-def]
        from app.llm.base_provider import HealthStatus, LLMRequest as Req, ChatMessage

        model = self.config.default_model
        if not model:
            return HealthStatus(ok=False, message="Set a default deployment name to test Azure OpenAI")
        try:
            self.complete(Req(model=model, messages=[ChatMessage("user", "ping")], max_tokens=5, timeout_seconds=30))
        except ProviderError as exc:
            return HealthStatus(ok=False, message=str(exc))
        return HealthStatus(ok=True, message="Deployment responded", models=[model])
