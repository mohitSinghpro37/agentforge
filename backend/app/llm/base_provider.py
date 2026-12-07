"""Provider adapter interface.

Every LLM backend (HTTP API, local server, CLI) is wrapped in a ``BaseProvider``
subclass. Agents never talk to vendors directly; they build ``LLMRequest`` objects
and receive ``LLMResponse`` objects. Providers declare their capabilities so the
rest of the platform never assumes features a backend does not have.
"""
from __future__ import annotations

import abc
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal


class ProviderError(Exception):
    """Base error. ``retryable`` tells the engine whether a retry may help."""

    def __init__(self, message: str, *, retryable: bool = False, status_code: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class ProviderUnavailableError(ProviderError):
    """Provider not configured / binary missing / service unreachable."""


class ProviderAuthError(ProviderError):
    pass


class ProviderRateLimitError(ProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=True, status_code=429)


class ProviderRefusalError(ProviderError):
    pass


@dataclass
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class LLMRequest:
    model: str
    messages: list[ChatMessage]
    system: str = ""
    temperature: float | None = None
    max_tokens: int = 8000
    tools: list[ToolSpec] = field(default_factory=list)
    timeout_seconds: int = 300
    # Ask for a JSON object response where the provider supports a JSON mode.
    json_mode: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    reported: bool = True  # False when the provider did not return usage data

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str
    model: str
    usage: TokenUsage
    finish_reason: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: dict[str, Any] | None = None
    provider_cost_usd: float | None = None  # when the provider itself reports cost (e.g. Claude Code CLI)


@dataclass
class ProviderCapabilities:
    streaming: bool = False
    tool_calling: bool = False
    json_mode: bool = False
    list_models: bool = False
    usage_reporting: bool = True
    system_prompt: bool = True
    temperature: bool = True
    local: bool = False

    def as_dict(self) -> dict[str, bool]:
        return dict(self.__dict__)


@dataclass
class HealthStatus:
    ok: bool
    message: str
    latency_ms: float | None = None
    models: list[str] = field(default_factory=list)


@dataclass
class ProviderConfig:
    """Resolved runtime configuration (credentials already decrypted)."""

    provider_type: str
    name: str
    base_url: str | None = None
    api_key: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    default_model: str | None = None


class BaseProvider(abc.ABC):
    provider_type: str = "base"
    display_name: str = "Base"
    capabilities = ProviderCapabilities()
    requires_api_key: bool = True
    default_base_url: str | None = None
    suggested_models: list[str] = []

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @property
    def base_url(self) -> str | None:
        return (self.config.base_url or self.default_base_url or "").rstrip("/") or None

    def _require_key(self) -> str:
        if not self.config.api_key:
            raise ProviderAuthError(
                f"Provider '{self.config.name}' has no API key configured "
                "(set one in Provider Settings or point it at an environment variable)."
            )
        return self.config.api_key

    @abc.abstractmethod
    def complete(self, request: LLMRequest) -> LLMResponse:
        """Run a single non-streaming completion."""

    def stream(self, request: LLMRequest) -> Iterator[str]:
        """Yield text chunks. Default: one chunk from ``complete``."""
        yield self.complete(request).text

    def list_models(self) -> list[str]:
        return list(self.suggested_models)

    def health_check(self) -> HealthStatus:
        """Default health check: list models (cheap, no token spend)."""
        import time

        start = time.perf_counter()
        try:
            models = self.list_models()
        except ProviderError as exc:
            return HealthStatus(ok=False, message=str(exc))
        except Exception as exc:  # noqa: BLE001 - surface any failure to the user
            return HealthStatus(ok=False, message=f"{type(exc).__name__}: {exc}")
        return HealthStatus(
            ok=True,
            message="Connected",
            latency_ms=round((time.perf_counter() - start) * 1000, 1),
            models=models,
        )
