"""Anthropic Claude adapter built on the official ``anthropic`` Python SDK."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.llm.base_provider import (
    BaseProvider,
    LLMRequest,
    LLMResponse,
    ProviderAuthError,
    ProviderCapabilities,
    ProviderError,
    ProviderRateLimitError,
    ProviderRefusalError,
    ProviderUnavailableError,
    TokenUsage,
    ToolCall,
)

# Models that accept the server-side refusal fallback parameter.
_FALLBACK_MODELS = ("claude-fable-5", "claude-opus-5", "claude-sonnet-5-5", "claude-mythos-5")


class AnthropicProvider(BaseProvider):
    provider_type = "anthropic"
    display_name = "Anthropic Claude API"
    default_base_url = None  # SDK default
    capabilities = ProviderCapabilities(
        streaming=True, tool_calling=True, json_mode=False, list_models=True, temperature=False
    )
    suggested_models = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]

    def _client(self, timeout: float):  # type: ignore[no-untyped-def]
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise ProviderUnavailableError("The 'anthropic' package is not installed") from exc
        kwargs: dict[str, Any] = {"api_key": self._require_key(), "timeout": timeout, "max_retries": 2}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        return anthropic.Anthropic(**kwargs)

    def _params(self, request: LLMRequest) -> dict[str, Any]:
        opts = self.config.options
        params: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        }
        if request.system:
            params["system"] = request.system
        # Current Claude models think adaptively; "none" omits the parameter for
        # older models that need a different configuration.
        thinking = opts.get("thinking", "adaptive")
        if thinking == "adaptive":
            params["thinking"] = {"type": "adaptive"}
        effort = opts.get("effort")
        if effort:
            params["output_config"] = {"effort": effort}
        # Sampling parameters are rejected by current models; only send when the
        # operator explicitly enables it for an older model.
        if opts.get("send_temperature") and request.temperature is not None:
            params["temperature"] = request.temperature
        if request.tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in request.tools
            ]
        return params

    def _use_fallback(self, model: str) -> bool:
        return bool(self.config.options.get("refusal_fallback", True)) and model.startswith(_FALLBACK_MODELS)

    def _translate(self, exc: Exception) -> ProviderError:
        import anthropic

        if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
            return ProviderAuthError(f"Anthropic: authentication failed: {exc.message}", status_code=exc.status_code)
        if isinstance(exc, anthropic.RateLimitError):
            return ProviderRateLimitError(f"Anthropic: rate limited: {exc.message}")
        if isinstance(exc, anthropic.NotFoundError):
            return ProviderError(f"Anthropic: not found (check model name): {exc.message}", status_code=404)
        if isinstance(exc, anthropic.APIStatusError):
            return ProviderError(
                f"Anthropic: HTTP {exc.status_code}: {exc.message}",
                retryable=exc.status_code >= 500,
                status_code=exc.status_code,
            )
        if isinstance(exc, anthropic.APITimeoutError):
            return ProviderError("Anthropic: request timed out", retryable=True)
        if isinstance(exc, anthropic.APIConnectionError):
            return ProviderUnavailableError(f"Anthropic: connection error: {exc}", retryable=True)
        return ProviderError(f"Anthropic: {type(exc).__name__}: {exc}")

    def complete(self, request: LLMRequest) -> LLMResponse:
        import anthropic

        client = self._client(request.timeout_seconds)
        params = self._params(request)
        try:
            # Streaming avoids HTTP timeouts on long generations.
            if self._use_fallback(request.model):
                with client.beta.messages.stream(
                    **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
                ) as stream:
                    message = stream.get_final_message()
            else:
                with client.messages.stream(**params) as stream:
                    message = stream.get_final_message()
        except anthropic.AnthropicError as exc:
            raise self._translate(exc) from exc

        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise ProviderRefusalError(f"Anthropic: the model declined this request (category: {category})")

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in message.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {})))
        usage = message.usage
        return LLMResponse(
            text="".join(text_parts),
            model=message.model,
            usage=TokenUsage(
                input_tokens=(usage.input_tokens or 0)
                + (getattr(usage, "cache_read_input_tokens", 0) or 0)
                + (getattr(usage, "cache_creation_input_tokens", 0) or 0),
                output_tokens=usage.output_tokens or 0,
            ),
            finish_reason=message.stop_reason,
            tool_calls=tool_calls,
        )

    def stream(self, request: LLMRequest) -> Iterator[str]:
        import anthropic

        client = self._client(request.timeout_seconds)
        try:
            with client.messages.stream(**self._params(request)) as stream:
                yield from stream.text_stream
        except anthropic.AnthropicError as exc:
            raise self._translate(exc) from exc

    def list_models(self) -> list[str]:
        import anthropic

        try:
            return [m.id for m in self._client(20).models.list()]
        except anthropic.AnthropicError as exc:
            raise self._translate(exc) from exc
