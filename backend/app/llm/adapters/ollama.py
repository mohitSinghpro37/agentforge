"""Ollama local model adapter."""
from __future__ import annotations

from app.llm.base_provider import BaseProvider, LLMRequest, LLMResponse, ProviderCapabilities, TokenUsage
from app.llm.http_utils import request_json


class OllamaProvider(BaseProvider):
    provider_type = "ollama"
    display_name = "Ollama (local)"
    default_base_url = "http://127.0.0.1:11434"
    requires_api_key = False
    capabilities = ProviderCapabilities(streaming=False, tool_calling=False, json_mode=True, list_models=True, local=True)

    def complete(self, request: LLMRequest) -> LLMResponse:
        messages = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages += [{"role": m.role, "content": m.content} for m in request.messages]
        options: dict = {"num_predict": request.max_tokens}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if self.config.options.get("num_ctx"):
            options["num_ctx"] = int(self.config.options["num_ctx"])
        payload: dict = {"model": request.model, "messages": messages, "stream": False, "options": options}
        if request.json_mode:
            payload["format"] = "json"
        data = request_json("POST", f"{self.base_url}/api/chat", self.display_name, json=payload, timeout=request.timeout_seconds)
        reported = "prompt_eval_count" in data or "eval_count" in data
        return LLMResponse(
            text=(data.get("message") or {}).get("content", ""),
            model=data.get("model", request.model),
            usage=TokenUsage(data.get("prompt_eval_count", 0), data.get("eval_count", 0), reported=reported),
            finish_reason=data.get("done_reason"),
        )

    def list_models(self) -> list[str]:
        data = request_json("GET", f"{self.base_url}/api/tags", self.display_name, timeout=10)
        return sorted(m.get("name", "") for m in data.get("models", []))
