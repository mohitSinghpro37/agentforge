"""Deterministic static checks used by the quality gates (no LLM needed):
secret detection, insecure coding patterns and duplicate-code detection."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.core.enums import Severity
from app.core.security import SECRET_PATTERNS


@dataclass
class StaticFinding:
    category: str
    severity: str
    title: str
    explanation: str
    file_path: str
    line: int | None
    suggested_fix: str
    cwe: str | None = None


_CODE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".cs", ".go", ".rb", ".php", ".vue", ".yml", ".yaml", ".json", ".env.example", ".properties", ".toml", ".cfg", ".ini")

# (regex, suffixes, severity, title, cwe, fix)
_INSECURE: list[tuple[re.Pattern[str], tuple[str, ...], str, str, str, str]] = [
    (re.compile(r"\beval\s*\("), (".py", ".js", ".ts", ".jsx", ".tsx"), Severity.HIGH, "Use of eval()", "CWE-95", "Avoid eval; parse input explicitly."),
    (re.compile(r"\bexec\s*\("), (".py",), Severity.HIGH, "Use of exec()", "CWE-95", "Avoid exec on dynamic input."),
    (re.compile(r"subprocess\.\w+\([^)]*shell\s*=\s*True"), (".py",), Severity.HIGH, "subprocess with shell=True", "CWE-78", "Pass an argv list without shell=True."),
    (re.compile(r"\bos\.system\s*\("), (".py",), Severity.HIGH, "os.system call", "CWE-78", "Use subprocess.run with an argv list."),
    (re.compile(r"pickle\.loads?\s*\("), (".py",), Severity.MEDIUM, "Unsafe deserialization (pickle)", "CWE-502", "Use JSON or a safe format for untrusted data."),
    (re.compile(r"yaml\.load\s*\((?![^)]*SafeLoader)"), (".py",), Severity.MEDIUM, "yaml.load without SafeLoader", "CWE-502", "Use yaml.safe_load."),
    (re.compile(r"(?i)(execute|cursor\.execute|query)\s*\(\s*f?[\"'][^\"']*(SELECT|INSERT|UPDATE|DELETE)[^\"']*[\"']\s*(%|\+|\.format)"), (".py", ".js", ".ts", ".java"), Severity.HIGH, "SQL built with string formatting", "CWE-89", "Use parameterized queries."),
    (re.compile(r"(?i)f[\"'][^\"']*\b(SELECT|INSERT|UPDATE|DELETE)\b[^\"']*\{"), (".py",), Severity.HIGH, "SQL built with f-string", "CWE-89", "Use parameterized queries."),
    (re.compile(r"dangerouslySetInnerHTML"), (".jsx", ".tsx"), Severity.MEDIUM, "dangerouslySetInnerHTML", "CWE-79", "Render text, or sanitize HTML with a vetted library."),
    (re.compile(r"\.innerHTML\s*="), (".js", ".ts", ".jsx", ".tsx"), Severity.MEDIUM, "Assignment to innerHTML", "CWE-79", "Use textContent or framework rendering."),
    (re.compile(r"verify\s*=\s*False"), (".py",), Severity.MEDIUM, "TLS verification disabled", "CWE-295", "Keep certificate verification enabled."),
    (re.compile(r"(?i)\bDEBUG\s*=\s*True"), (".py",), Severity.LOW, "Debug mode enabled", "CWE-489", "Read DEBUG from environment; default to False."),
    (re.compile(r"hashlib\.(md5|sha1)\s*\("), (".py",), Severity.LOW, "Weak hash function", "CWE-328", "Use SHA-256, or bcrypt/argon2 for passwords."),
    (re.compile(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']\s*\]"), (".py",), Severity.MEDIUM, "CORS allows any origin", "CWE-942", "Restrict allowed origins."),
    (re.compile(r"(?i)password\s*=\s*[\"'][^\"'{}$]{4,}[\"']"), (".py", ".js", ".ts", ".java", ".yml", ".yaml", ".properties"), Severity.HIGH, "Hardcoded password", "CWE-798", "Read credentials from environment variables / a secret store."),
]


def scan_security(files: dict[str, str]) -> list[StaticFinding]:
    out: list[StaticFinding] = []
    for path, content in files.items():
        lower = path.lower()
        for lineno, line in enumerate(content.splitlines(), 1):
            for name, pat in SECRET_PATTERNS:
                if pat.search(line):
                    out.append(StaticFinding("secret", Severity.CRITICAL, f"Possible exposed secret ({name})",
                                             "A value matching a credential pattern is committed to the workspace.",
                                             path, lineno, "Remove the secret, rotate it, and load it from the environment.", "CWE-798"))
            if not lower.endswith(_CODE_SUFFIXES):
                continue
            for pat, suffixes, sev, title, cwe, fix in _INSECURE:
                if lower.endswith(suffixes) and pat.search(line) and "noqa" not in line:
                    out.append(StaticFinding("insecure_pattern", sev, title, f"Line: {line.strip()[:160]}", path, lineno, fix, cwe))
    return out


def _normalize(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def find_duplicates(files: dict[str, str], window: int = 8) -> list[StaticFinding]:
    """Flags identical blocks of ``window`` non-trivial lines appearing in two places."""
    seen: dict[str, tuple[str, int]] = {}
    out: list[StaticFinding] = []
    reported: set[tuple[str, str]] = set()
    for path, content in files.items():
        if not path.endswith((".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".cs", ".go", ".kt")):
            continue
        lines = [(i + 1, _normalize(ln)) for i, ln in enumerate(content.splitlines())]
        lines = [(n, ln) for n, ln in lines if len(ln) > 3 and not ln.startswith(("#", "//", "import ", "from "))]
        for i in range(len(lines) - window + 1):
            block = "\n".join(ln for _, ln in lines[i : i + window])
            h = hashlib.sha1(block.encode()).hexdigest()  # noqa: S324 - fingerprint, not security
            if h in seen:
                other_path, other_line = seen[h]
                key = (path, other_path)
                if key in reported or (other_path == path and abs(other_line - lines[i][0]) < window):
                    continue
                reported.add(key)
                out.append(StaticFinding("duplication", Severity.LOW, "Duplicated code block",
                                         f"{window}+ identical lines also appear in {other_path}:{other_line}.",
                                         path, lines[i][0], "Extract the shared logic into a reusable function/module."))
            else:
                seen[h] = (path, lines[i][0])
    return out[:20]
