"""Credential encryption and secret redaction."""
from __future__ import annotations

import json
import os
import re
import stat
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


@lru_cache
def _fernet() -> Fernet:
    settings = get_settings()
    key = settings.secret_key
    if not key:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        key_file = settings.data_dir / "secret.key"
        if key_file.exists():
            key = key_file.read_text().strip()
        else:
            key = Fernet.generate_key().decode()
            key_file.write_text(key)
            try:
                os.chmod(key_file, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:  # pragma: no cover - Windows ACLs differ
                pass
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_secrets(data: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt_secrets(token: str | None) -> dict[str, Any]:
    if not token:
        return {}
    try:
        return json.loads(_fernet().decrypt(token.encode()).decode())
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Stored credentials could not be decrypted (secret key changed?)") from exc


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) <= 8:
        return "••••"
    return f"{value[:3]}••••{value[-4:]}"


# Patterns for well-known secret shapes. Used both for log redaction and the
# security scanner.
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai_key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{20,}")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("groq_key", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("bearer_token", re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.=]{20,}")),
]
_ASSIGNMENT = re.compile(
    r"(?i)((?:api[_-]?key|secret|password|passwd|token|access[_-]?key)[\"']?\s*[:=]\s*[\"']?)([^\s\"']{8,})"
)

_runtime_secrets: set[str] = set()


def register_runtime_secret(value: str | None) -> None:
    """Remember a decrypted credential so it is redacted wherever it appears."""
    if value and len(value) >= 6:
        _runtime_secrets.add(value)


def redact(text: str | None) -> str:
    if not text:
        return text or ""
    out = text
    for secret in _runtime_secrets:
        out = out.replace(secret, "[REDACTED]")
    for _, pat in SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    out = _ASSIGNMENT.sub(lambda m: m.group(1) + "[REDACTED]", out)
    return out


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if re.search(r"(?i)(api_?key|secret|password|token)", str(k)) else redact_obj(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    return obj
