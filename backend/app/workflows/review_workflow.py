"""Quality gates: syntax, build, tests, code quality, security, architecture, acceptance.

A task is only completed when every *required* gate passed (or was legitimately
skipped because the tooling does not apply) and no open finding is at or above
the project's blocking severity. Failures create a corrective task for the
responsible developer agent; review history is preserved.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.actions import execute_and_record
from app.agents.agent_factory import resolve_config
from app.agents.base_agent import AgentRunner
from app.agents.communication import find_project_agent, send_message
from app.agents.context import build_context
from app.core.enums import (
    SEVERITY_RANK,
    ExecutionStatus,
    ReviewStage,
    ReviewStatus,
    Severity,
    TaskStatus,
    TaskType,
    UserActionType,
)
from app.core.events import event_bus
from app.database.session import session_scope
from app.execution.test_runner import check_syntax, detect_build_commands, detect_test_commands
from app.execution.workspace_manager import Workspace, WorkspaceError
from app.llm.base_provider import ProviderError
from app.models.base import utcnow
from app.models.execution import AgentExecution, GeneratedFile
from app.models.project import Project
from app.models.review import CodeReview, ReviewFinding, SecurityFinding
from app.models.task import Task
from app.services.audit_service import audit
from app.services.task_service import create_task, set_status
from app.services.user_action_service import create_action
from app.workflows.static_analysis import find_duplicates, scan_security

logger = logging.getLogger(__name__)

MAX_REVIEW_FILES = 40
MAX_REVIEW_BYTES = 300_000


def _severity(v: Any) -> str:
    try:
        return Severity(str(v).lower())
    except ValueError:
        return {"info": Severity.INFO, "minor": Severity.LOW, "major": Severity.HIGH}.get(str(v).lower(), Severity.MEDIUM)


def review_files_for(db: Session, task: Task) -> list[str]:
    ids = [task.id] + [t.id for t in db.scalars(select(Task).where(Task.parent_task_id == task.id, Task.task_type == TaskType.FIX))]
    paths = db.scalars(select(GeneratedFile.path).where(GeneratedFile.task_id.in_(ids)).distinct()).all()
    return sorted(set(paths))


class ReviewRun:
    def __init__(self, db: Session, project: Project, task: Task | None, review: CodeReview, files: list[str]) -> None:
        self.db = db
        self.project = project
        self.task = task
        self.review = review
        self.ws = Workspace(project.workspace_path)
        self.files = files
        self.contents: dict[str, str] = {}
        total = 0
        for p in files[:MAX_REVIEW_FILES]:
            try:
                text = self.ws.read_text(p, max_bytes=MAX_REVIEW_BYTES)
            except (WorkspaceError, OSError):
                continue
            if total + len(text) > MAX_REVIEW_BYTES:
                break
            self.contents[p] = text
            total += len(text)
        settings = project.settings or {}
        self.required = set(settings.get("required_gates") or [])
        self.block_rank = SEVERITY_RANK.get(_severity(settings.get("block_on_severity", "high")), 3)
        self.stages: list[dict[str, Any]] = []
        self.blocking: list[str] = []

    # -- helpers -------------------------------------------------------------
    def _stage(self, stage: ReviewStage, status: str, summary: str, started: float) -> None:
        entry = {"stage": stage.value, "status": status, "summary": summary[:2000],
                 "required": stage.value in self.required, "duration_s": round(time.monotonic() - started, 2)}
        self.stages.append(entry)
        self.review.stages = list(self.stages)
        self.db.commit()
        event_bus.publish("review.stage", {"review_id": self.review.id, "task_id": self.review.task_id, **entry}, self.project.id)

    def _finding(self, stage: ReviewStage, f: dict[str, Any], source: str) -> ReviewFinding:
        sev = _severity(f.get("severity"))
        row = ReviewFinding(
            review_id=self.review.id, project_id=self.project.id, stage=stage.value, severity=sev,
            title=str(f.get("title", "Issue"))[:500], explanation=str(f.get("explanation", "")),
            file_path=f.get("file_path"), line=f.get("line") if isinstance(f.get("line"), int) else None,
            suggested_fix=str(f.get("suggested_fix", "")), source=source,
        )
        self.db.add(row)
        return row

    def _security_finding(self, f: dict[str, Any], source: str) -> None:
        self.db.add(SecurityFinding(
            review_id=self.review.id, project_id=self.project.id, category=str(f.get("category", "general"))[:60],
            severity=_severity(f.get("severity")), title=str(f.get("title", "Security issue"))[:500],
            explanation=str(f.get("explanation", "")), file_path=f.get("file_path"),
            line=f.get("line") if isinstance(f.get("line"), int) else None, cwe=(str(f["cwe"])[:20] if f.get("cwe") else None),
            suggested_fix=str(f.get("suggested_fix", "")), source=source,
        ))

    def _blocks(self, severity: str) -> bool:
        return SEVERITY_RANK.get(_severity(severity), 2) >= self.block_rank

    def _agent_review(self, kind: str, agent_slug: str, extra: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str]:
        """Runs a read-only LLM review. Returns (status, data, message)."""
        agent = find_project_agent(self.db, self.project.id, agent_slug)
        if agent is None:
            return "skipped", None, f"{agent_slug} agent is not assigned to this project"
        try:
            cfg = resolve_config(self.db, agent, self.project.id)
        except ProviderError as exc:
            return "error", None, f"{agent.name}: {exc}"
        ex = AgentExecution(project_id=self.project.id, task_id=self.task.id if self.task else None, agent_id=agent.id,
                            agent_name=agent.name, provider_type=cfg.provider_row.provider_type, provider_name=cfg.provider_row.name,
                            model_name=cfg.model, status=ExecutionStatus.RUNNING, started_at=utcnow(),
                            triggered_by=f"review:{self.review.id}", input={"kind": kind})
        self.db.add(ex)
        self.db.commit()
        ctx = build_context(self.db, self.project, self.task, agent, kind) if self.task else {}
        ctx["review"] = {"files": self.contents, **extra}
        outcome = AgentRunner(self.db, project=self.project, task=self.task, cfg=cfg, execution=ex, kind=kind,
                              context=ctx, apply_actions=False).run()
        ex.ended_at = utcnow()
        if outcome.error or outcome.result is None:
            ex.status, ex.error = ExecutionStatus.FAILED, outcome.error
            return "error", None, f"{agent.name} review failed: {outcome.error}"
        ex.status = ExecutionStatus.COMPLETED
        if self.review.reviewer_agent_id is None:
            self.review.reviewer_agent_id = agent.id
        return "ok", outcome.result.data or {}, outcome.result.summary

    def _apply_agent_findings(self, stage: ReviewStage, data: dict[str, Any], security: bool = False) -> tuple[int, int]:
        n = blocking = 0
        for f in data.get("findings") or []:
            if not isinstance(f, dict):
                continue
            self._finding(stage, f, "agent")
            if security:
                self._security_finding(f, "agent")
            n += 1
            if self._blocks(f.get("severity", "medium")):
                blocking += 1
        return n, blocking

    # -- stages --------------------------------------------------------------
    def syntax(self) -> None:
        t = time.monotonic()
        rep = check_syntax(self.ws, list(self.contents))
        for issue in rep.issues:
            self._finding(ReviewStage.SYNTAX, {"severity": "high", "title": "Syntax error", "explanation": issue.message,
                                               "file_path": issue.path, "line": issue.line,
                                               "suggested_fix": "Correct the syntax error."}, "tool")
        status = "failed" if rep.issues else ("passed" if rep.checked else "skipped")
        summary = f"{len(rep.checked)} file(s) checked, {len(rep.issues)} error(s), {len(rep.skipped)} not applicable"
        if rep.issues:
            self.blocking.append("syntax errors")
        self._stage(ReviewStage.SYNTAX, status, summary, t)

    def _run_commands(self, stage: ReviewStage, planned: list) -> None:  # type: ignore[type-arg]
        t = time.monotonic()
        if not planned:
            self._stage(stage, "skipped", "No applicable build/test configuration detected in the workspace", t)
            return
        lines, failed, ran = [], False, 0
        for cmd in planned:
            if cmd.skip_reason:
                lines.append(f"SKIPPED {cmd.name}: {cmd.skip_reason}")
                continue
            res = execute_and_record(self.db, self.project, self.task, cmd.argv, initiated_by="quality_gate",
                                     review_id=self.review.id, workdir=cmd.workdir, name=cmd.name,
                                     run_key=f"review:{self.review.id}")
            ran += 1
            ok = res.ok
            lines.append(f"{'PASSED' if ok else 'FAILED'} {cmd.name} (exit {res.exit_code}{', timed out' if res.timed_out else ''})")
            if not ok:
                failed = True
                self._finding(stage, {"severity": "high", "title": f"{cmd.name} failed",
                                      "explanation": (res.error or res.output or "")[-3000:],
                                      "suggested_fix": "Fix the errors reported in the output."}, "tool")
        status = "failed" if failed else ("passed" if ran else "skipped")
        if failed:
            self.blocking.append(f"{stage.value} failed")
        self._stage(stage, status, "\n".join(lines), t)

    def build(self) -> None:
        self._run_commands(ReviewStage.BUILD, detect_build_commands(
            self.ws, allow_network_builds=bool((self.project.settings or {}).get("allow_network_builds"))))

    def unit_tests(self) -> None:
        self._run_commands(ReviewStage.UNIT_TEST, detect_test_commands(self.ws))

    def integration_tests(self) -> None:
        t = time.monotonic()
        has = any((d / "tests" / "integration").is_dir() for d in [self.ws.root, *[p for p in self.ws.root.iterdir() if p.is_dir()]])
        self._stage(ReviewStage.INTEGRATION_TEST, "skipped",
                    "Integration tests are included in the unit test run" if has else "No integration test suite (tests/integration) detected", t)

    def code_quality(self) -> None:
        t = time.monotonic()
        dups = find_duplicates(self.contents)
        for d in dups:
            self._finding(ReviewStage.CODE_QUALITY, d.__dict__, "static")
        status, data, msg = self._agent_review("review_code_quality", "code_reviewer", {})
        if status in ("skipped", "error"):
            self._stage(ReviewStage.CODE_QUALITY, status, f"{len(dups)} duplication finding(s). {msg}", t)
            return
        n, blocking = self._apply_agent_findings(ReviewStage.CODE_QUALITY, data or {})
        failed = blocking > 0 or (data or {}).get("verdict") == "fail"
        if failed:
            self.blocking.append("code quality issues")
        self._stage(ReviewStage.CODE_QUALITY, "failed" if failed else "passed",
                    f"{msg} ({n} finding(s), {blocking} blocking; {len(dups)} duplication finding(s))", t)

    def security(self) -> None:
        t = time.monotonic()
        static = scan_security(self.contents)
        blocking = 0
        for f in static:
            self._finding(ReviewStage.SECURITY, f.__dict__, "static")
            self._security_finding(f.__dict__, "static")
            blocking += self._blocks(f.severity)
        status, data, msg = self._agent_review("review_security", "security_engineer", {})
        summary = f"Static scan: {len(static)} finding(s). "
        if status == "ok":
            n, b = self._apply_agent_findings(ReviewStage.SECURITY, data or {}, security=True)
            blocking += b
            summary += f"Security agent: {msg} ({n} finding(s))."
        else:
            summary += msg
        summary += " Dependency vulnerability audit: not run (requires network access; use pip-audit / npm audit manually)."
        if blocking:
            self.blocking.append("security findings")
        self._stage(ReviewStage.SECURITY, "failed" if blocking else ("error" if status == "error" else "passed"), summary, t)

    def architecture(self) -> None:
        t = time.monotonic()
        try:
            arch = self.ws.read_text("docs/architecture.md", max_bytes=100_000)
        except (WorkspaceError, OSError):
            self._stage(ReviewStage.ARCHITECTURE, "skipped", "No docs/architecture.md to check against", t)
            return
        status, data, msg = self._agent_review("review_architecture", "solution_architect", {"architecture": arch})
        if status != "ok":
            self._stage(ReviewStage.ARCHITECTURE, status, msg, t)
            if status == "error" and ReviewStage.ARCHITECTURE.value in self.required:
                self.blocking.append("architecture review could not run")
            return
        n, blocking = self._apply_agent_findings(ReviewStage.ARCHITECTURE, data or {})
        if blocking:
            self.blocking.append("architecture violations")
        self._stage(ReviewStage.ARCHITECTURE, "failed" if blocking else "passed", f"{msg} ({n} finding(s))", t)

    def acceptance(self) -> None:
        t = time.monotonic()
        if not self.task or not self.task.acceptance_criteria:
            self._stage(ReviewStage.ACCEPTANCE, "skipped", "Task has no acceptance criteria", t)
            return
        status, data, msg = self._agent_review("review_acceptance", "code_reviewer", {})
        if status == "skipped":
            status, data, msg = self._agent_review("review_acceptance", "qa_engineer", {})
        if status != "ok":
            self._stage(ReviewStage.ACCEPTANCE, status, msg, t)
            if ReviewStage.ACCEPTANCE.value in self.required:
                self.blocking.append("acceptance criteria could not be verified")
            return
        criteria = (data or {}).get("criteria") or []
        unmet = [c for c in criteria if isinstance(c, dict) and not c.get("met")]
        for c in unmet:
            self._finding(ReviewStage.ACCEPTANCE, {"severity": "high", "title": f"Acceptance criterion not met: {str(c.get('criterion'))[:200]}",
                                                   "explanation": str(c.get("evidence", ""))}, "agent")
        failed = bool(unmet) or (data or {}).get("verdict") == "fail" or not criteria
        if failed:
            self.blocking.append("acceptance criteria not met" if criteria else "acceptance criteria not evaluated")
        lines = [f"{'✔' if c.get('met') else '✘'} {c.get('criterion')}" for c in criteria if isinstance(c, dict)]
        self._stage(ReviewStage.ACCEPTANCE, "failed" if failed else "passed", "\n".join(lines) or msg, t)


def run_review(task_id: str, triggered_by: str = "system") -> str | None:
    """Background job: runs all gates for a task and routes the task accordingly."""
    with session_scope() as db:
        task = db.get(Task, task_id)
        if task is None:
            return None
        project = db.get(Project, task.project_id)
        assert project is not None
        files = review_files_for(db, task)
        review = CodeReview(project_id=project.id, task_id=task.id, status=ReviewStatus.RUNNING, reviewed_files=files,
                            triggered_by=triggered_by)
        db.add(review)
        db.commit()
        event_bus.publish("review.started", {"review_id": review.id, "task_id": task.id}, project.id)
        run = ReviewRun(db, project, task, review, files)
        for stage in (run.syntax, run.build, run.unit_tests, run.integration_tests, run.code_quality, run.security,
                      run.architecture, run.acceptance):
            try:
                stage()
            except Exception as exc:  # noqa: BLE001 - a broken gate must be visible, not silently passed
                logger.exception("review stage failed")
                run.blocking.append(f"{stage.__name__} crashed")
                run._stage(ReviewStage(_STAGE_FOR[stage.__name__]), "error", f"{type(exc).__name__}: {exc}", time.monotonic())
        # A required stage that errored/failed blocks completion.
        for s in run.stages:
            if s["required"] and s["status"] in ("failed", "error") and not any(s["stage"] in b for b in run.blocking):
                run.blocking.append(f"{s['stage']} {s['status']}")
        review.completed_at = utcnow()
        review.result = "failed" if run.blocking else "passed"
        review.status = ReviewStatus.FAILED if run.blocking else ReviewStatus.PASSED
        review.summary = ("Blocking: " + "; ".join(sorted(set(run.blocking)))) if run.blocking else "All required quality gates passed."
        task.context = {**(task.context or {}), "review_pending": False, "last_review_id": review.id}
        audit(db, f"review.{review.result}", project_id=project.id, target_type="task", target_id=task.id,
              detail={"review_id": review.id, "blocking": run.blocking})
        db.flush()
        _route_task(db, project, task, review, run)
        event_bus.publish("review.completed", {"review_id": review.id, "task_id": task.id, "result": review.result}, project.id)
        return review.id


_STAGE_FOR = {"syntax": "syntax_validation", "build": "build_validation", "unit_tests": "unit_test_validation",
              "integration_tests": "integration_test_validation", "code_quality": "code_quality_review",
              "security": "security_review", "architecture": "architecture_compliance", "acceptance": "acceptance_criteria_validation"}


def _route_task(db: Session, project: Project, task: Task, review: CodeReview, run: ReviewRun) -> None:
    from app.agents.orchestrator import complete_task

    if task.status != TaskStatus.AWAITING_REVIEW:
        return
    if review.result == "passed":
        complete_task(db, project, task, actor="quality_gate", detail=f"review {review.id[:8]} passed")
        return
    only_errors = all(("could not" in b or "crashed" in b or b.endswith(" error")) for b in run.blocking)
    if only_errors:
        task.context = {**(task.context or {}), "blocked_reason": "review_error"}
        set_status(db, task, TaskStatus.BLOCKED, detail=review.summary)
        create_action(db, project.id, UserActionType.ESCALATION, f"Quality gates for {task.key} could not run",
                      f"{review.summary}\n\nFix the reviewer agents' provider configuration, then respond to re-run the review.",
                      task_id=task.id, priority="high", payload={"retry_review": True}, dedupe_key=f"reviewerr:{task.id}")
        return
    cycles = int((task.context or {}).get("fix_cycles", 0))
    max_cycles = int((project.settings or {}).get("max_retries", 2)) + 1
    findings = db.scalars(select(ReviewFinding).where(ReviewFinding.review_id == review.id)).all()
    blocking = [f for f in findings if SEVERITY_RANK.get(_severity(f.severity), 2) >= run.block_rank] or list(findings)
    if cycles >= max_cycles:
        task.context = {**(task.context or {}), "blocked_reason": "review_failed"}
        set_status(db, task, TaskStatus.BLOCKED, detail=f"review failed after {cycles} correction cycle(s)")
        create_action(db, project.id, UserActionType.ESCALATION, f"{task.key} keeps failing review",
                      f"{review.summary}\n\nThe task failed {cycles} correction cycles. Fix manually and respond to re-run the review, "
                      "or cancel the task.", task_id=task.id, priority="high", payload={"retry_review": True},
                      dedupe_key=f"reviewfail:{task.id}")
        return
    from app.models.agent import Agent

    developer = db.get(Agent, task.assigned_agent_id) if task.assigned_agent_id else None
    payload = [{"severity": f.severity, "title": f.title, "explanation": f.explanation[:1500], "file_path": f.file_path,
                "line": f.line, "suggested_fix": f.suggested_fix} for f in blocking[:30]]
    fix = create_task(
        db, project.id, actor="quality_gate", title=f"Fix review findings for {task.key}: {task.title}"[:300],
        description=review.summary, task_type=TaskType.FIX, phase=task.phase, priority="high", status=TaskStatus.READY,
        assigned_agent_id=developer.id if developer else None, assigned_to_user=developer is None,
        parent_task_id=task.id, review_required=False,
        acceptance_criteria=[f"Resolve: {f['title']}" for f in payload[:10]],
        context={"kind": "fix", "findings": payload, "files": sorted({f["file_path"] for f in payload if f.get("file_path")}),
                 "review_id": review.id},
        expected_output="Corrected files",
    )
    review.corrective_task_id = fix.id
    task.context = {**(task.context or {}), "fix_cycles": cycles + 1}
    set_status(db, task, TaskStatus.CHANGES_REQUESTED, actor="quality_gate", detail=f"corrective task {fix.key} created")
    reviewer = db.get(Agent, review.reviewer_agent_id) if review.reviewer_agent_id else None
    if developer is not None:
        send_message(db, project, sender=reviewer, sender_type="agent" if reviewer else "system", to=developer.slug,
                     message_type="review_feedback", task=task,
                     content=f"Review of {task.key} failed: {review.summary}. Corrective task {fix.key} assigned to you.")
