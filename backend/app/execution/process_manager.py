"""Runs validated commands with timeouts, output caps, a scrubbed environment
and (on POSIX) resource limits. Optionally inside a Docker container with no
network access."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.core.security import redact

_running: dict[str, subprocess.Popen] = {}
_running_lock = threading.Lock()

# Only these variables are passed to child processes; API keys never are.
_ENV_ALLOW = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
              "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "COMSPEC", "PATHEXT", "JAVA_HOME", "GOPATH", "GOROOT",
              "DOTNET_ROOT", "NODE_PATH", "VIRTUAL_ENV", "PYTHONPATH"}


@dataclass
class CommandResult:
    argv: list[str]
    exit_code: int | None
    output: str
    duration: float
    timed_out: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and self.error is None


def _scrubbed_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV_ALLOW}
    # Best-effort network restriction for local mode: point proxies at a dead port
    # so well-behaved tools fail fast instead of reaching the internet.
    if get_settings().sandbox_mode == "local":
        env.update({"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9",
                    "http_proxy": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9",
                    "NO_PROXY": "localhost,127.0.0.1", "PIP_NO_INDEX": "1", "npm_config_offline": "true"})
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["CI"] = "1"
    if extra:
        env.update(extra)
    return env


def _preexec():  # type: ignore[no-untyped-def]  # pragma: no cover - POSIX only
    import resource

    os.setsid()
    cpu = 600
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_FSIZE, (200 * 1024 * 1024, 200 * 1024 * 1024))
    try:
        resource.setrlimit(resource.RLIMIT_NPROC, (512, 512))
    except (ValueError, OSError):
        pass


def _resolve_program(argv: list[str]) -> list[str]:
    if argv[0] in ("python", "python3"):
        return [sys.executable, *argv[1:]]
    return argv


def _docker_wrap(argv: list[str], cwd: Path) -> list[str]:
    s = get_settings()
    image = s.sandbox_docker_image_node if argv[0] in ("npm", "npx", "node") else s.sandbox_docker_image_python
    return ["docker", "run", "--rm", "--network", "none", "--memory", "2g", "--cpus", "2", "--pids-limit", "512",
            "-v", f"{cwd}:/workspace", "-w", "/workspace", image, *argv]


def run_command(
    argv: list[str],
    cwd: Path,
    *,
    timeout: int | None = None,
    run_key: str | None = None,
    env: dict[str, str] | None = None,
    allow_network: bool = False,
) -> CommandResult:
    settings = get_settings()
    timeout = timeout or settings.command_timeout_seconds
    use_docker = settings.sandbox_mode == "docker" and not allow_network
    if use_docker:
        if not shutil.which("docker"):
            return CommandResult(argv, None, "", 0.0, error="sandbox_mode=docker but docker is not installed")
        real = _docker_wrap(argv, cwd)
    else:
        real = _resolve_program(argv)
        if shutil.which(real[0]) is None and not Path(real[0]).exists():
            return CommandResult(argv, None, "", 0.0, error=f"Program '{argv[0]}' is not installed or not on PATH")
    child_env = _scrubbed_env(env)
    if allow_network:
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "PIP_NO_INDEX", "npm_config_offline"):
            child_env.pop(k, None)
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS"):
            if k in os.environ:
                child_env[k] = os.environ[k]
    start = time.perf_counter()
    kwargs: dict = {"cwd": str(cwd), "env": child_env, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    if os.name == "posix" and not use_docker:
        kwargs["preexec_fn"] = _preexec
    elif os.name == "nt":  # pragma: no cover
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    try:
        proc = subprocess.Popen(real, **kwargs)  # noqa: S603 - argv list, policy-checked, no shell
    except OSError as exc:
        return CommandResult(argv, None, "", 0.0, error=f"Failed to start: {exc}")
    if run_key:
        with _running_lock:
            _running[run_key] = proc
    timed_out = False
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill(proc)
        out, _ = proc.communicate()
    finally:
        if run_key:
            with _running_lock:
                _running.pop(run_key, None)
    text = (out or b"").decode("utf-8", errors="replace")
    cap = settings.max_command_output_bytes
    if len(text) > cap:
        text = text[: cap // 2] + "\n... [output truncated] ...\n" + text[-cap // 2 :]
    return CommandResult(argv, proc.returncode, redact(text), round(time.perf_counter() - start, 2), timed_out)


def _kill(proc: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), 9)
        else:  # pragma: no cover
            proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()


def cancel_running(run_key_prefix: str) -> int:
    with _running_lock:
        targets = [(k, p) for k, p in _running.items() if k.startswith(run_key_prefix)]
    for _, p in targets:
        _kill(p)
    return len(targets)
