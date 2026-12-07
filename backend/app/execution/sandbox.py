"""Command execution policy.

Agents may *propose* commands; this module decides whether a command is
allowed automatically, needs human approval, or is denied. Commands are always
argv lists (never shell strings) and never run through a shell.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class Verdict(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass
class PolicyDecision:
    verdict: Verdict
    reason: str


_SHELL_META = re.compile(r"[;&|`$<>\n\r]|\$\(")

# (program, required argv prefix after program) -> safe, workspace-local, no network expected
_AUTO_ALLOW: list[tuple[str, tuple[str, ...]]] = [
    ("python", ("-m", "pytest")),
    ("python", ("-m", "compileall")),
    ("python", ("-m", "py_compile")),
    ("python3", ("-m", "pytest")),
    ("pytest", ()),
    ("node", ("--check",)),
    ("npm", ("test",)),
    ("npm", ("run", "test")),
    ("npm", ("run", "build")),
    ("npm", ("run", "lint")),
    ("npx", ("tsc",)),
    ("npx", ("vitest", "run")),
    ("mvn", ("-q", "test")),
    ("mvn", ("test",)),
    ("mvn", ("-q", "compile")),
    ("gradle", ("test",)),
    ("./gradlew", ("test",)),
    ("dotnet", ("build",)),
    ("dotnet", ("test",)),
    ("go", ("build",)),
    ("go", ("test",)),
    ("go", ("vet",)),
    ("cargo", ("test",)),
    ("cargo", ("build",)),
    ("git", ("status",)),
    ("git", ("diff",)),
    ("git", ("log",)),
    ("docker", ("compose", "config")),
]

# Need explicit human approval: installs dependencies (network), deploys, or mutates outside.
_APPROVAL: list[tuple[str, tuple[str, ...], str]] = [
    ("pip", ("install",), "installs dependencies (network access)"),
    ("python", ("-m", "pip", "install"), "installs dependencies (network access)"),
    ("npm", ("install",), "installs dependencies (network access)"),
    ("npm", ("ci",), "installs dependencies (network access)"),
    ("yarn", (), "package manager (network access)"),
    ("pnpm", (), "package manager (network access)"),
    ("mvn", (), "maven goals may download dependencies"),
    ("gradle", (), "gradle tasks may download dependencies"),
    ("dotnet", ("restore",), "restores dependencies (network access)"),
    ("go", ("mod",), "module download (network access)"),
    ("docker", ("compose", "up"), "deployment"),
    ("docker", ("compose", "down"), "stops deployment"),
    ("docker", ("build",), "builds images"),
    ("git", ("push",), "publishes code to an external repository"),
    ("git", ("commit",), "creates commits"),
    ("git", ("checkout",), "changes working tree"),
    ("git", ("reset",), "destructive git operation"),
]

_DENY_PROGRAMS = {
    "rm", "rmdir", "del", "format", "mkfs", "dd", "shutdown", "reboot", "sudo", "su", "chmod", "chown",
    "curl", "wget", "nc", "ncat", "ssh", "scp", "sh", "bash", "zsh", "cmd", "powershell", "pwsh",
    "eval", "kill", "pkill", "apt", "apt-get", "yum", "dnf", "brew", "choco", "winget",
}


def _matches(argv: list[str], program: str, prefix: tuple[str, ...]) -> bool:
    return argv[0] == program and tuple(argv[1 : 1 + len(prefix)]) == prefix


def evaluate_command(argv: list[str] | None) -> PolicyDecision:
    if not argv or not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
        return PolicyDecision(Verdict.DENY, "Command must be a non-empty list of strings")
    if any(_SHELL_META.search(a) for a in argv):
        return PolicyDecision(Verdict.DENY, "Shell metacharacters are not allowed")
    prog = argv[0].replace("\\", "/").split("/")[-1].lower().removesuffix(".exe")
    norm = [prog if not argv[0].startswith("./") else argv[0], *argv[1:]]
    if prog in _DENY_PROGRAMS:
        return PolicyDecision(Verdict.DENY, f"Program '{prog}' is not permitted")
    if any(".." in a.replace("\\", "/").split("/") or a.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", a) for a in argv[1:]):
        return PolicyDecision(Verdict.REQUIRE_APPROVAL, "Arguments reference paths outside the workspace")
    for p, pre in _AUTO_ALLOW:
        if _matches(norm, p, pre):
            return PolicyDecision(Verdict.ALLOW, "Allowed by execution policy")
    for p, pre, why in _APPROVAL:
        if _matches(norm, p, pre):
            return PolicyDecision(Verdict.REQUIRE_APPROVAL, f"Requires approval: {why}")
    return PolicyDecision(Verdict.REQUIRE_APPROVAL, "Command is not on the allow-list")
