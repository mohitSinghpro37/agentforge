"""Registry of provider adapter classes and factory for configured providers."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from app.core.security import decrypt_secrets, register_runtime_secret
from app.llm.adapters.anthropic import AnthropicProvider
from app.llm.adapters.claude_code_cli import ClaudeCodeCLIProvider
from app.llm.adapters.gemini import GeminiProvider
from app.llm.adapters.mock import MockProvider
from app.llm.adapters.ollama import OllamaProvider
from app.llm.adapters.openai import AzureOpenAIProvider, GroqProvider, OpenAICompatibleProvider, OpenAIProvider
from app.llm.base_provider import BaseProvider, ProviderConfig, ProviderUnavailableError

if TYPE_CHECKING:
    from app.models.provider import LLMProvider

PROVIDER_CLASSES: dict[str, type[BaseProvider]] = {
    cls.provider_type: cls
    for cls in (
        AnthropicProvider, ClaudeCodeCLIProvider, OpenAIProvider, AzureOpenAIProvider, GroqProvider,
        GeminiProvider, OllamaProvider, OpenAICompatibleProvider, MockProvider,
    )
}

# Environment variables consulted when a provider has no stored key / env var name.
DEFAULT_ENV_VARS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "azure_openai": "AZURE_OPENAI_API_KEY",
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
}


def register_provider_class(cls: type[BaseProvider]) -> None:
    """Extension point for custom providers."""
    PROVIDER_CLASSES[cls.provider_type] = cls


def provider_type_catalog() -> list[dict]:
    return [
        {
            "type": t,
            "display_name": c.display_name,
            "requires_api_key": c.requires_api_key,
            "default_base_url": c.default_base_url,
            "capabilities": c.capabilities.as_dict(),
            "suggested_models": c.suggested_models,
            "default_env_var": DEFAULT_ENV_VARS.get(t),
        }
        for t, c in PROVIDER_CLASSES.items()
    ]


def resolve_api_key(row: LLMProvider) -> tuple[str | None, str]:
    """Returns (key, source). Source is 'stored', 'env:<NAME>' or 'none'."""
    secrets = decrypt_secrets(row.encrypted_credentials)
    if secrets.get("api_key"):
        return secrets["api_key"], "stored"
    env_name = row.credential_env_var or DEFAULT_ENV_VARS.get(row.provider_type)
    if env_name and os.environ.get(env_name):
        return os.environ[env_name], f"env:{env_name}"
    return None, "none"


def build_provider(row: LLMProvider) -> BaseProvider:
    cls = PROVIDER_CLASSES.get(row.provider_type)
    if cls is None:
        raise ProviderUnavailableError(f"Unknown provider type '{row.provider_type}'")
    key, _ = resolve_api_key(row)
    register_runtime_secret(key)
    return cls(
        ProviderConfig(
            provider_type=row.provider_type,
            name=row.name,
            base_url=row.base_url,
            api_key=key,
            options=dict(row.config or {}),
            default_model=row.default_model,
        )
    )
