"""Google Gemini (Generative Language API) adapter."""
from __future__ import annotations

from app.llm.base_provider import BaseProvider, LLMRequest, LLMResponse, ProviderCapabilities, ProviderError, TokenUsage
from app.llm.http_utils import request_json


class GeminiProvider(BaseProvider):
    provider_type = "gemini"
    display_name = "Google Gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"
    capabilities = ProviderCapabilities(streaming=False, tool_calling=False, json_mode=True, list_models=True)

    def _headers(self) -> dict[str, str]:
        # Key in a header (not the query string) so it never lands in URL logs.
        return {"x-goog-api-key": self._require_key(), "Content-Type": "application/json"}

    def complete(self, request: LLMRequest) -> LLMResponse:
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in request.messages
        ]
        gen: dict = {"maxOutputTokens": request.max_tokens}
        if request.temperature is not None:
            gen["temperature"] = request.temperature
        if request.json_mode:
            gen["responseMimeType"] = "application/json"
        payload: dict = {"contents": contents, "generationConfig": gen}
        if request.system:
            payload["systemInstruction"] = {"parts": [{"text": request.system}]}
        model = request.model if request.model.startswith("models/") else f"models/{request.model}"
        data = request_json(
            "POST", f"{self.base_url}/{model}:generateContent", self.display_name,
            headers=self._headers(), json=payload, timeout=request.timeout_seconds,
        )
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason")
            raise ProviderError(f"Gemini returned no candidates (blockReason={reason})")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        usage = data.get("usageMetadata")
        return LLMResponse(
            text="".join(p.get("text", "") for p in parts),
            model=request.model,
            usage=TokenUsage(
                input_tokens=(usage or {}).get("promptTokenCount", 0),
                output_tokens=(usage or {}).get("candidatesTokenCount", 0),
                reported=usage is not None,
            ),
            finish_reason=candidates[0].get("finishReason"),
        )

    def list_models(self) -> list[str]:
        data = request_json("GET", f"{self.base_url}/models", self.display_name, headers=self._headers(), timeout=20)
        return sorted(
            m["name"].removeprefix("models/")
            for m in data.get("models", [])
            if "generateContent" in (m.get("supportedGenerationMethods") or [])
        )
