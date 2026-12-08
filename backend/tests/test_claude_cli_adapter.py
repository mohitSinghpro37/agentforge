"""Claude Code CLI adapter, exercised against a fake ``claude`` executable."""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from app.llm.adapters.claude_code_cli import ClaudeCodeCLIProvider
from app.llm.base_provider import ChatMessage, LLMRequest, ProviderConfig, ProviderError

FAKE = r'''
import json, os, sys
args = sys.argv[1:]
if args == ["--version"]:
    print("9.9.9 (Claude Code)"); sys.exit(0)
if os.environ.get("FAKE_CLAUDE_FAIL"):
    print("Invalid API key · Please run /login", file=sys.stderr); sys.exit(1)
stdin = sys.stdin.buffer.read().decode("utf-8")
system = ""
if "--append-system-prompt-file" in args:
    with open(args[args.index("--append-system-prompt-file") + 1], encoding="utf-8") as fh:
        system = fh.read()
with open(os.environ["FAKE_CLAUDE_LOG"], "w", encoding="utf-8") as fh:
    json.dump({"args": args, "stdin": stdin, "system": system, "cwd": os.getcwd()}, fh)
print("some log line")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "OK é",
                  "usage": {"input_tokens": 5, "output_tokens": 2}, "total_cost_usd": 0.001}))
'''


@pytest.fixture()
def fake_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ClaudeCodeCLIProvider, Path]:
    if os.name == "nt":
        pytest.skip("fake executable uses a POSIX shebang")
    script = tmp_path / "claude"
    script.write_text(f"#!{sys.executable}\n{FAKE}", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "log.json"
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.delenv("FAKE_CLAUDE_FAIL", raising=False)
    cfg = ProviderConfig(provider_type="claude_code_cli", name="cli", options={"cli_path": str(script)}, default_model="sonnet")
    return ClaudeCodeCLIProvider(cfg), log


def test_complete_passes_prompt_safely(fake_cli: tuple[ClaudeCodeCLIProvider, Path]) -> None:
    provider, log = fake_cli
    system = "Reply in JSON.\n" + "long line " * 5000
    resp = provider.complete(LLMRequest(model="sonnet", system=system,
                                        messages=[ChatMessage(role="user", content="Build it — naïve ünïcode")]))
    assert resp.text == "OK é" and resp.usage.input_tokens == 5 and resp.usage.reported
    seen = json.loads(log.read_text(encoding="utf-8"))
    assert "--tools=" in seen["args"] and "--allowedTools" not in seen["args"]
    assert seen["args"][seen["args"].index("--model") + 1] == "sonnet"
    assert seen["system"] == system and system not in seen["args"]  # system prompt via file, not argv
    assert seen["stdin"] == "Build it — naïve ünïcode"
    assert "agentforge-cli-" in seen["cwd"]


def test_health_check_makes_a_real_request(fake_cli: tuple[ClaudeCodeCLIProvider, Path]) -> None:
    provider, _ = fake_cli
    health = provider.health_check()
    assert health.ok and "9.9.9" in health.message and "signed in" in health.message


def test_sign_in_problem_is_reported(fake_cli: tuple[ClaudeCodeCLIProvider, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    provider, _ = fake_cli
    monkeypatch.setenv("FAKE_CLAUDE_FAIL", "1")
    health = provider.health_check()
    assert not health.ok and "sign in" in health.message.lower()
    with pytest.raises(ProviderError):
        provider.complete(LLMRequest(model="", messages=[ChatMessage(role="user", content="x")]))


def test_missing_binary_is_reported() -> None:
    p = ClaudeCodeCLIProvider(ProviderConfig(provider_type="claude_code_cli", name="cli",
                                             options={"cli_path": "/nonexistent/claude"}))
    assert not p.health_check().ok
