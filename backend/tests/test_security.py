"""Security boundaries: path traversal, command policy, secret handling, redaction."""
from __future__ import annotations

import pytest

from app.core.security import decrypt_secrets, encrypt_secrets, mask_secret, redact, register_runtime_secret
from app.execution.sandbox import Verdict, evaluate_command
from app.execution.workspace_manager import PathViolation, Workspace, validate_workspace_root


@pytest.fixture
def ws(tmp_path):  # type: ignore[no-untyped-def]
    w = Workspace(tmp_path / "ws")
    w.ensure()
    return w


@pytest.mark.parametrize("bad", [
    "../escape.txt", "a/../../escape.txt", "/etc/passwd", "C:\\Windows\\x.txt", "a\x00b", "..", "",
])
def test_workspace_rejects_traversal(ws, bad) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PathViolation):
        ws.resolve(bad)


def test_workspace_rejects_symlink_escape(ws, tmp_path) -> None:  # type: ignore[no-untyped-def]
    outside = tmp_path / "outside"
    outside.mkdir()
    (ws.root / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathViolation):
        ws.resolve("link/file.txt")


@pytest.mark.parametrize("protected", [".git/config", ".env", "secrets/id_rsa", "certs/server.pem"])
def test_workspace_protects_sensitive_files(ws, protected) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PathViolation):
        ws.check_writable(protected)


def test_workspace_write_and_read(ws) -> None:  # type: ignore[no-untyped-def]
    ws.write_text("src/app.py", "print('hi')\n")
    assert ws.read_text("src/app.py") == "print('hi')\n"
    assert "src/app.py" in ws.list_paths()


def test_workspace_root_must_be_inside_allowed_roots(settings, tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PathViolation):
        validate_workspace_root("/etc")
    with pytest.raises(PathViolation):
        validate_workspace_root("relative/path")
    ok = validate_workspace_root(settings.resolved_workspaces_root / "proj-x")
    assert ok.name == "proj-x"


@pytest.mark.parametrize("argv,verdict", [
    (["python", "-m", "pytest", "-q"], Verdict.ALLOW),
    (["npm", "run", "build"], Verdict.ALLOW),
    (["git", "status"], Verdict.ALLOW),
    (["npm", "install"], Verdict.REQUIRE_APPROVAL),
    (["pip", "install", "requests"], Verdict.REQUIRE_APPROVAL),
    (["git", "push", "origin", "main"], Verdict.REQUIRE_APPROVAL),
    (["docker", "compose", "up", "-d"], Verdict.REQUIRE_APPROVAL),
    (["some-unknown-tool"], Verdict.REQUIRE_APPROVAL),
    (["python", "-m", "pytest", "../other"], Verdict.REQUIRE_APPROVAL),
    (["rm", "-rf", "/"], Verdict.DENY),
    (["bash", "-c", "echo hi"], Verdict.DENY),
    (["sudo", "ls"], Verdict.DENY),
    (["curl", "http://example.com"], Verdict.DENY),
    (["python", "-m", "pytest", "; rm -rf ."], Verdict.DENY),
    (["echo", "$(whoami)"], Verdict.DENY),
    ([], Verdict.DENY),
    (None, Verdict.DENY),
])
def test_command_policy(argv, verdict) -> None:  # type: ignore[no-untyped-def]
    assert evaluate_command(argv).verdict == verdict


def test_secrets_roundtrip_and_masking() -> None:
    token = encrypt_secrets({"api_key": "sk-test-1234567890abcdef"})
    assert "sk-test" not in token
    assert decrypt_secrets(token)["api_key"] == "sk-test-1234567890abcdef"
    masked = mask_secret("sk-test-1234567890abcdef")
    assert masked and "1234567890" not in masked


def test_redaction_of_known_patterns_and_runtime_secrets() -> None:
    text = "key=sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWX and Authorization: Bearer abcdefghijklmnopqrstuvwxyz123"
    out = redact(text)
    assert "ABCDEFGHIJKLMNOP" not in out
    assert "abcdefghijklmnopqrstuvwxyz123" not in out
    register_runtime_secret("my-very-custom-secret-value")
    assert "my-very-custom-secret-value" not in redact("leaked: my-very-custom-secret-value")
