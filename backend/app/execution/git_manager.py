"""Minimal git integration: init, commit per completed task, history."""
from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "AgentForge", "GIT_AUTHOR_EMAIL": "agentforge@localhost",
    "GIT_COMMITTER_NAME": "AgentForge", "GIT_COMMITTER_EMAIL": "agentforge@localhost",
    "GIT_TERMINAL_PROMPT": "0",
}


def git_available() -> bool:
    return shutil.which("git") is not None


def _git(root: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    import os

    env = {**{k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "SYSTEMROOT", "USERPROFILE")}, **_GIT_ENV}
    return subprocess.run(  # noqa: S603
        ["git", *args], cwd=str(root), capture_output=True, text=True, timeout=timeout, env=env, check=False
    )


def is_repo(root: Path) -> bool:
    return (root / ".git").exists()


def init_repo(root: Path) -> bool:
    if not git_available():
        return False
    if is_repo(root):
        return True
    r = _git(root, "init", "-q", "-b", "main")
    if r.returncode != 0:
        r = _git(root, "init", "-q")
    if r.returncode != 0:
        logger.warning("git init failed: %s", r.stderr)
        return False
    gi = root / ".gitignore"
    if not gi.exists():
        gi.write_text("node_modules/\n__pycache__/\n.venv/\ndist/\nbuild/\n.env\n*.agentforge.tmp\n")
    return True


def commit_paths(root: Path, paths: list[str], message: str) -> str | None:
    """Commit the given paths (only those). Returns the commit hash or None."""
    if not git_available() or not is_repo(root) or not paths:
        return None
    r = _git(root, "add", "--", *paths)
    if r.returncode != 0:
        logger.warning("git add failed: %s", r.stderr)
        return None
    r = _git(root, "commit", "-q", "-m", message, "--", *paths)
    if r.returncode != 0:
        if "nothing to commit" not in (r.stdout + r.stderr):
            logger.warning("git commit failed: %s", r.stderr or r.stdout)
        return None
    h = _git(root, "rev-parse", "HEAD")
    return h.stdout.strip() or None


def log(root: Path, limit: int = 50, path: str | None = None) -> list[dict[str, str]]:
    if not git_available() or not is_repo(root):
        return []
    args = ["log", f"-n{limit}", "--pretty=format:%H%x1f%an%x1f%aI%x1f%s"]
    if path:
        args += ["--", path]
    r = _git(root, *args)
    out = []
    for line in r.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 4:
            out.append({"hash": parts[0], "author": parts[1], "date": parts[2], "message": parts[3]})
    return out


def status_porcelain(root: Path) -> list[str]:
    if not git_available() or not is_repo(root):
        return []
    return [ln for ln in _git(root, "status", "--porcelain").stdout.splitlines() if ln.strip()]
