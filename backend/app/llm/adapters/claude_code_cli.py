"""Claude Code CLI adapter.

Runs ``claude -p`` in non-interactive print mode with JSON output. The CLI is
used as a pure text-completion backend: AgentForge applies file changes itself
through its workspace manager, so the CLI is invoked with its built-in tools
disabled (``--tools=``) unless the operator explicitly opts in.

The CLI uses whatever sign-in it already has (a Claude subscription login or
an API key), so AgentForge never stores a credential for it. The system prompt
is passed through a temporary file and the conversation through stdin, which
keeps long prompts clear of command-line length and quoting limits (notably
Windows ``.cmd`` shims).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.core.security import redact
from app.llm.base_provider import (
    BaseProvider,
    ChatMessage,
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
        with tempfile.TemporaryDirectory(prefix="agentforge-cli-") as tmp:
            cmd = [binary, "-p", "--output-format", "json", "--no-session-persistence"]
            if request.model:
                cmd += ["--model", request.model]
            if request.system:
                system_file = Path(tmp) / "system-prompt.txt"
                system_file.write_text(request.system, encoding="utf-8")
                cmd += ["--append-system-prompt-file", str(system_file)]
            if not self.config.options.get("allow_cli_tools"):
                cmd += ["--tools="]
            # An empty working directory keeps the CLI from picking up CLAUDE.md files or
            # project settings from wherever AgentForge was started.
            cwd = request.metadata.get("workspace") if self.config.options.get("run_in_workspace") else tmp
            try:
                proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
                    cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=request.timeout_seconds, env=self._env(), cwd=cwd, check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ProviderError(f"Claude Code CLI timed out after {request.timeout_seconds}s", retryable=True) from exc
            except OSError as exc:
                raise ProviderUnavailableError(f"Could not run Claude Code CLI: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[-800:]
            hint = " Run `claude` once in a terminal and sign in." if "login" in detail.lower() or "auth" in detail.lower() else ""
            raise ProviderError(f"Claude Code CLI exited with {proc.returncode}: {redact(detail)}{hint}")
        data = _parse_result(proc.stdout)
        if data is None:
            # Older CLI versions / text output: return as-is, usage unknown.
            return LLMResponse(text=proc.stdout, model=request.model, usage=TokenUsage(reported=False))
        if data.get("is_error"):
            raise ProviderError(f"Claude Code CLI reported an error: {redact(str(data.get('result')))}")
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
        """Checks the binary, then makes one tiny request so a missing sign-in shows up here."""
        try:
            binary = self._binary()
            proc = subprocess.run([binary, "--version"], capture_output=True, text=True, encoding="utf-8",  # noqa: S603
                                  errors="replace", timeout=30, check=False)
        except ProviderError as exc:
            return HealthStatus(ok=False, message=str(exc))
        except (OSError, subprocess.TimeoutExpired) as exc:
            return HealthStatus(ok=False, message=f"Could not run Claude Code CLI: {exc}")
        if proc.returncode != 0:
            return HealthStatus(ok=False, message=f"claude --version failed: {proc.stderr[-300:]}")
        version = proc.stdout.strip()
        try:
            reply = self.complete(LLMRequest(
                model=self.config.default_model or "", timeout_seconds=120, max_tokens=20,
                messages=[ChatMessage(role="user", content="Reply with the single word OK.")],
            ))
        except ProviderError as exc:
            return HealthStatus(ok=False, message=f"Found {version}, but a test request failed: {exc}")
        return HealthStatus(ok=True, message=f"{version}: signed in, test reply {reply.text.strip()[:40]!r}",
                            models=self.suggested_models)


def _parse_result(stdout: str) -> dict | None:
    """The JSON result object; tolerates log lines printed before it."""
    try:
        data = json.loads(stdout)
        return data if isinstance(data, dict) else None
    except ValueError:
        pass
    for line in reversed(stdout.strip().splitlines()):
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if isinstance(data, dict) and ("result" in data or "is_error" in data):
                return data
    return None
