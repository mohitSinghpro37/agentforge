"""Project workspace boundaries and safe file operations.

All file access by agents and the API goes through ``Workspace``. It resolves
paths strictly inside the project root and refuses anything that escapes it
(``..``, absolute paths, drive letters, symlinks pointing outside, NUL bytes),
as well as sensitive locations such as ``.git`` internals and real ``.env`` files.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.core.config import get_settings


class WorkspaceError(Exception):
    pass


class PathViolation(WorkspaceError):
    pass


MAX_FILE_BYTES = 2_000_000
IGNORED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache", ".mypy_cache", "target", ".next"}
_DENY_WRITE = [
    re.compile(r"(^|/)\.git(/|$)"),
    re.compile(r"(^|/)\.env$"),            # real env files hold secrets; use .env.example
    re.compile(r"(^|/)\.env\.(?!example$|sample$|template$)[^/]+$"),
    re.compile(r"(^|/)id_(rsa|ed25519|ecdsa)(\.pub)?$"),
    re.compile(r"\.(pem|key|p12|pfx)$"),
]
_SYSTEM_DIRS_POSIX = ("/", "/bin", "/boot", "/dev", "/etc", "/lib", "/proc", "/root", "/sbin", "/sys", "/usr", "/var")

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def project_lock(project_id: str) -> threading.Lock:
    """Serializes file writes and git operations within one project."""
    with _locks_guard:
        return _locks.setdefault(project_id, threading.Lock())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_workspace_root(path: str | Path, *, must_exist: bool = False) -> Path:
    """Validate a user-selected project directory."""
    raw = str(path)
    if "\x00" in raw:
        raise PathViolation("Path contains NUL byte")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        raise PathViolation("Workspace path must be absolute")
    p = p.resolve()
    if os.name != "nt" and str(p) in _SYSTEM_DIRS_POSIX:
        raise PathViolation(f"Refusing to use system directory {p}")
    if os.name == "nt" and (len(p.parts) <= 1 or "windows" in str(p).lower().split(os.sep)[:2]):
        raise PathViolation(f"Refusing to use system directory {p}")
    if p == Path.home().resolve():
        raise PathViolation("Refusing to use the home directory itself as a workspace")
    settings = get_settings()
    roots = [settings.resolved_workspaces_root, *[Path(r).expanduser().resolve() for r in settings.allowed_workspace_roots]]
    if not any(p == r or r in p.parents for r in roots):
        allowed = ", ".join(str(r) for r in roots)
        raise PathViolation(
            f"Workspace {p} is outside the allowed roots ({allowed}). "
            "Add its parent to AGENTFORGE_ALLOWED_WORKSPACE_ROOTS to use an existing repository."
        )
    if must_exist and not p.is_dir():
        raise WorkspaceError(f"Directory {p} does not exist")
    return p


@dataclass
class FileInfo:
    path: str
    size: int
    sha256: str | None = None


class Workspace:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    # -- path validation -------------------------------------------------------
    def resolve(self, rel_path: str) -> Path:
        if rel_path is None or not str(rel_path).strip():
            raise PathViolation("Empty path")
        raw = str(rel_path).replace("\\", "/").strip()
        if "\x00" in raw:
            raise PathViolation("Path contains NUL byte")
        if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw) or raw.startswith("~"):
            raise PathViolation(f"Absolute paths are not allowed: {rel_path}")
        parts = PurePosixPath(raw).parts
        if any(part == ".." for part in parts):
            raise PathViolation(f"Parent directory references are not allowed: {rel_path}")
        candidate = (self.root / Path(*parts)).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise PathViolation(f"Path escapes the workspace: {rel_path}")
        return candidate

    def relative(self, abs_path: Path) -> str:
        return abs_path.resolve().relative_to(self.root).as_posix()

    def check_writable(self, rel_path: str) -> Path:
        p = self.resolve(rel_path)
        rel = self.relative(p) if p != self.root else ""
        for pat in _DENY_WRITE:
            if pat.search(rel):
                raise PathViolation(f"Writing to '{rel}' is not permitted (sensitive path)")
        return p

    # -- operations ------------------------------------------------------------
    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def exists(self, rel_path: str) -> bool:
        return self.resolve(rel_path).is_file()

    def read_text(self, rel_path: str, max_bytes: int = MAX_FILE_BYTES) -> str:
        p = self.resolve(rel_path)
        if not p.is_file():
            raise WorkspaceError(f"File not found: {rel_path}")
        if p.stat().st_size > max_bytes:
            raise WorkspaceError(f"File too large to read: {rel_path}")
        return p.read_text(encoding="utf-8", errors="replace")

    def read_bytes(self, rel_path: str) -> bytes:
        p = self.resolve(rel_path)
        if not p.is_file():
            raise WorkspaceError(f"File not found: {rel_path}")
        return p.read_bytes()

    def file_sha(self, rel_path: str) -> str | None:
        p = self.resolve(rel_path)
        return sha256_bytes(p.read_bytes()) if p.is_file() else None

    def write_text(self, rel_path: str, content: str) -> tuple[Path, str]:
        p = self.check_writable(rel_path)
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise WorkspaceError(f"File too large: {rel_path}")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".agentforge.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)
        return p, sha256_bytes(data)

    def delete(self, rel_path: str) -> None:
        p = self.check_writable(rel_path)
        if p.is_file():
            p.unlink()

    def iter_files(self, max_files: int = 2000) -> Iterator[FileInfo]:
        count = 0
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
            for name in sorted(filenames):
                full = Path(dirpath) / name
                if full.is_symlink():
                    continue
                try:
                    size = full.stat().st_size
                except OSError:
                    continue
                yield FileInfo(path=full.relative_to(self.root).as_posix(), size=size)
                count += 1
                if count >= max_files:
                    return

    def list_paths(self) -> list[str]:
        return [f.path for f in self.iter_files()]
