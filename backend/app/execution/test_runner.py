"""Language-aware validation: syntax checks plus detection of build / test commands."""
from __future__ import annotations

import ast
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from app.execution.process_manager import run_command
from app.execution.workspace_manager import Workspace


@dataclass
class SyntaxIssue:
    path: str
    line: int | None
    message: str


@dataclass
class SyntaxReport:
    checked: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)  # path -> reason
    issues: list[SyntaxIssue] = field(default_factory=list)


def check_syntax(ws: Workspace, paths: list[str]) -> SyntaxReport:
    rep = SyntaxReport()
    node = shutil.which("node")
    for rel in paths:
        try:
            p = ws.resolve(rel)
        except Exception:  # noqa: BLE001
            continue
        if not p.is_file():
            continue
        suffix = p.suffix.lower()
        try:
            if suffix == ".py":
                ast.parse(p.read_text(encoding="utf-8"), filename=rel)
                rep.checked.append(rel)
            elif suffix == ".json":
                json.loads(p.read_text(encoding="utf-8"))
                rep.checked.append(rel)
            elif suffix in (".js", ".mjs", ".cjs"):
                if not node:
                    rep.skipped[rel] = "node not installed"
                    continue
                r = run_command(["node", "--check", rel], ws.root, timeout=60)
                if r.exit_code != 0:
                    rep.issues.append(SyntaxIssue(rel, None, r.output.strip()[-500:] or r.error or "syntax error"))
                rep.checked.append(rel)
            elif suffix in (".yml", ".yaml"):
                try:
                    import yaml  # type: ignore[import-untyped]
                except ImportError:
                    rep.skipped[rel] = "PyYAML not installed"
                    continue
                yaml.safe_load(p.read_text(encoding="utf-8"))
                rep.checked.append(rel)
            elif suffix in (".ts", ".tsx", ".jsx", ".java", ".kt", ".cs", ".go", ".vue"):
                rep.skipped[rel] = f"{suffix} files are validated by the build stage"
        except SyntaxError as exc:
            rep.issues.append(SyntaxIssue(rel, exc.lineno, exc.msg))
            rep.checked.append(rel)
        except (ValueError, UnicodeDecodeError) as exc:
            rep.issues.append(SyntaxIssue(rel, getattr(exc, "lineno", None), str(exc)[:300]))
            rep.checked.append(rel)
        except Exception as exc:  # noqa: BLE001 - yaml errors etc.
            rep.issues.append(SyntaxIssue(rel, None, f"{type(exc).__name__}: {str(exc)[:300]}"))
            rep.checked.append(rel)
    return rep


@dataclass
class PlannedCommand:
    name: str
    workdir: str  # relative to workspace
    argv: list[str]
    skip_reason: str | None = None


def _component_dirs(ws: Workspace) -> list[Path]:
    dirs = [ws.root]
    for child in sorted(ws.root.iterdir()) if ws.root.is_dir() else []:
        if child.is_dir() and not child.name.startswith(".") and child.name not in ("node_modules", "docs"):
            dirs.append(child)
    return dirs


def detect_build_commands(ws: Workspace, *, allow_network_builds: bool = False) -> list[PlannedCommand]:
    cmds: list[PlannedCommand] = []
    for d in _component_dirs(ws):
        rel = d.relative_to(ws.root).as_posix() or "."
        if (d / "requirements.txt").exists() or (d / "pyproject.toml").exists():
            cmds.append(PlannedCommand(f"python compile ({rel})", rel, ["python", "-m", "compileall", "-q", "."]))
        pkg = d / "package.json"
        if pkg.exists():
            try:
                scripts = json.loads(pkg.read_text()).get("scripts", {})
            except ValueError:
                scripts = {}
            if "build" in scripts:
                skip = None
                if not shutil.which("npm"):
                    skip = "npm is not installed"
                elif not (d / "node_modules").exists():
                    skip = "node_modules missing: dependency installation needs approval (npm install)"
                cmds.append(PlannedCommand(f"npm build ({rel})", rel, ["npm", "run", "build"], skip))
        for marker, name, argv, tool in (
            ("pom.xml", "maven compile", ["mvn", "-q", "compile"], "mvn"),
            ("build.gradle", "gradle build", ["gradle", "build", "-x", "test"], "gradle"),
            ("build.gradle.kts", "gradle build", ["gradle", "build", "-x", "test"], "gradle"),
            ("go.mod", "go build", ["go", "build", "./..."], "go"),
        ):
            if (d / marker).exists():
                skip = None if shutil.which(tool) else f"{tool} is not installed"
                if skip is None and tool in ("mvn", "gradle") and not allow_network_builds:
                    skip = f"{tool} downloads dependencies; enable network builds in project settings"
                cmds.append(PlannedCommand(f"{name} ({rel})", rel, argv, skip))
        if any(d.glob("*.csproj")) or any(d.glob("*.sln")):
            skip = None if shutil.which("dotnet") else "dotnet is not installed"
            if skip is None and not allow_network_builds:
                skip = "dotnet restore downloads packages; enable network builds in project settings"
            cmds.append(PlannedCommand(f"dotnet build ({rel})", rel, ["dotnet", "build"], skip))
    return cmds


def detect_test_commands(ws: Workspace) -> list[PlannedCommand]:
    cmds: list[PlannedCommand] = []
    for d in _component_dirs(ws):
        rel = d.relative_to(ws.root).as_posix() or "."
        has_py_tests = (d / "tests").is_dir() and any((d / "tests").rglob("test_*.py"))
        if has_py_tests:
            cmds.append(PlannedCommand(f"pytest ({rel})", rel, ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]))
        pkg = d / "package.json"
        if pkg.exists():
            try:
                scripts = json.loads(pkg.read_text()).get("scripts", {})
            except ValueError:
                scripts = {}
            if "test" in scripts:
                skip = None
                if not shutil.which("npm"):
                    skip = "npm is not installed"
                elif not (d / "node_modules").exists():
                    skip = "node_modules missing: dependency installation needs approval (npm install)"
                cmds.append(PlannedCommand(f"npm test ({rel})", rel, ["npm", "test"], skip))
        if (d / "go.mod").exists():
            cmds.append(PlannedCommand(f"go test ({rel})", rel, ["go", "test", "./..."], None if shutil.which("go") else "go is not installed"))
    return cmds
