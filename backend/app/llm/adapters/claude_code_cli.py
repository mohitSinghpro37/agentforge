"""Claude Code CLI adapter.

Runs ``claude -p`` in non-interactive print mode with JSON output. The CLI is
used as a pure text-completion backend: AgentForge applies file changes itself
through its workspace manager, so the CLI is invoked with tools disabled
(``--allowedTools ""``) unless the operator explicitly opts in.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

from app.llm.base_provider import (
    BaseProvider,
    HealthStatus,
    LLMRequest,
    LLMResponse,
    ProviderCapabilities,
    ProviderError,
    ProviderUnavailableError,
    TokenUsage,
)


class ClaudeCodeCLIProvider(BaseProvider):
    provider_type = "claude_code_cli"
    display_name = "Claude Code CLI"
    requires_api_key = False
    capabilities = ProviderCapabilities(
        streaming=False, tool_calling=False, json_mode=False, list_models=False, temperature=False, local=True
    )
    suggested_models = ["opus", "sonnet", "haiku"]

    def _binary(self) -> str:
        path = self.config.options.get("cli_path") or shutil.which("claude")
        if not path or not (os.path.isfile(path) or shutil.which(path)):
            raise ProviderUnavailableError(
                "Claude Code CLI ('claude') was not found on PATH. Install it and sign in, "
                "or set cli_path in the provider options."
            )
        return path

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        if self.config.api_key:
            env["ANTHROPIC_API_KEY"] = self.config.api_key
        return env

    def complete(self, request: LLMRequest) -> LLMResponse:
        binary = self._binary()
        prompt = "\n\n".join(
            (f"[{m.role.upper()}]\n{m.content}" if len(request.messages) > 1 else m.content) for m in request.messages
        )
        cmd = [binary, "-p", "--output-format", "json"]
        if request.model:
            cmd += ["--model", request.model]
        if request.system:
            cmd += ["--append-system-prompt", request.system]
        if not self.config.options.get("allow_cli_tools"):
            cmd += ["--allowedTools", ""]
        cwd = request.metadata.get("workspace") if self.config.options.get("run_in_workspace") else None
        try:
            proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
                cmd, input=prompt, capture_output=True, text=True,
                timeout=request.timeout_seconds, env=self._env(), cwd=cwd, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ProviderError(f"Claude Code CLI timed out after {request.timeout_seconds}s", retryable=True) from exc
        if proc.returncode != 0:
            raise ProviderError(f"Claude Code CLI exited with {proc.returncode}: {(proc.stderr or proc.stdout)[-800:]}")
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            # Older CLI versions / text output: return as-is, usage unknown.
            return LLMResponse(text=proc.stdout, model=request.model, usage=TokenUsage(reported=False))
        if data.get("is_error"):
            raise ProviderError(f"Claude Code CLI reported an error: {data.get('result')}")
        usage = data.get("usage") or {}
        return LLMResponse(
            text=data.get("result", ""),
            model=request.model,
            usage=TokenUsage(
                input_tokens=(usage.get("input_tokens") or 0)
                + (usage.get("cache_read_input_tokens") or 0)
                + (usage.get("cache_creation_input_tokens") or 0),
                output_tokens=usage.get("output_tokens") or 0,
                reported=bool(usage),
            ),
            finish_reason=data.get("subtype"),
            provider_cost_usd=data.get("total_cost_usd"),
        )

    def health_check(self) -> HealthStatus:
        try:
            binary = self._binary()
            proc = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=20, check=False)  # noqa: S603
        except ProviderError as exc:
            return HealthStatus(ok=False, message=str(exc))
        except (OSError, subprocess.TimeoutExpired) as exc:
            return HealthStatus(ok=False, message=f"Could not run Claude Code CLI: {exc}")
        if proc.returncode != 0:
            return HealthStatus(ok=False, message=f"claude --version failed: {proc.stderr[-300:]}")
        return HealthStatus(
            ok=True,
            message=f"Found {proc.stdout.strip()} (authentication is verified on first use)",
            models=self.suggested_models,
        )
