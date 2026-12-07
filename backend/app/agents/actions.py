"""Validates and applies the actions an agent proposed.

Every action is checked against the agent's permissions and the platform's
safety policies. Risky actions are converted into human approval requests
instead of being executed.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import memory
from app.agents.communication import MessagingError, find_project_agent, send_message
from app.agents.protocol import AgentAction
from app.core.config import get_settings
from app.core.enums import TaskStatus, TaskType, UserActionType
from app.core.events import event_bus
from app.execution import process_manager
from app.execution.sandbox import Verdict, evaluate_command
from app.execution.workspace_manager import PathViolation, Workspace, WorkspaceError, project_lock
from app.models.agent import Agent
from app.models.execution import AgentExecution, ArchitectureDecision, GeneratedFile
from app.models.project import Project
from app.models.review import BuildExecution, TestExecution
from app.models.task import Task
from app.services.audit_service import audit
from app.services.user_action_service import create_action

logger = logging.getLogger(__name__)

MAX_CREATED_TASKS = 10
_PERMISSION_FOR = {
    "write_file": "write_files", "delete_file": "write_files", "read_file": "read_files",
    "run_command": "run_commands", "send_message": "message_agents", "create_task": "create_tasks",
    "request_human_input": "request_human_input", "record_decision": "record_decisions", "remember": None,
}


@dataclass
class ApplyReport:
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    files_written: list[str] = field(default_factory=list)
    needs_input: bool = False
    pending_approvals: int = 0
    created_tasks: int = 0


def last_generated_record(db: Session, project_id: str, path: str) -> GeneratedFile | None:
    return db.scalars(
        select(GeneratedFile).where(GeneratedFile.project_id == project_id, GeneratedFile.path == path)
        .order_by(GeneratedFile.created_at.desc())
    ).first()


def write_tracked_file(
    db: Session, project: Project, ws: Workspace, path: str, content: str, *,
    task_id: str | None, agent_id: str | None, execution_id: str | None,
) -> tuple[str, str]:
    """Write a file and record it. Returns (normalized path, operation)."""
    with project_lock(project.id):
        target = ws.check_writable(path)
        rel = ws.relative(target)
        existed = target.is_file()
        _, sha = ws.write_text(rel, content)
        prev = last_generated_record(db, project.id, rel)
        db.add(GeneratedFile(
            project_id=project.id, path=rel, task_id=task_id, agent_id=agent_id, execution_id=execution_id,
            operation="modify" if existed else "create", sha256=sha, size_bytes=len(content.encode()),
            version=(prev.version + 1) if prev else 1,
        ))
    return rel, "modify" if existed else "create"


class ActionApplier:
    def __init__(self, db: Session, project: Project, task: Task | None, agent: Agent, execution: AgentExecution) -> None:
        self.db = db
        self.project = project
        self.task = task
        self.agent = agent
        self.execution = execution
        self.ws = Workspace(project.workspace_path)
        self.report = ApplyReport()

    def _allowed(self, action: AgentAction) -> bool:
        perm = _PERMISSION_FOR.get(action.type)
        if perm and not (self.agent.permissions or {}).get(perm, False):
            self.report.problems.append(f"{action.type} rejected: agent lacks permission '{perm}'")
            return False
        return True

    def apply_all(self, actions: list[AgentAction]) -> ApplyReport:
        for action in actions:
            if not self._allowed(action):
                continue
            try:
                getattr(self, f"_do_{action.type}")(action)
            except (PathViolation, WorkspaceError, MessagingError, ValueError) as exc:
                self.report.problems.append(f"{action.type} failed: {exc}")
            except Exception as exc:  # noqa: BLE001 - never let one action kill the execution silently
                logger.exception("action %s failed", action.type)
                self.report.problems.append(f"{action.type} failed unexpectedly: {type(exc).__name__}: {exc}")
        return self.report

    # -- file actions ----------------------------------------------------------
    def _do_write_file(self, a: AgentAction) -> None:
        if not a.path or a.content is None:
            raise ValueError("write_file requires path and content")
        target = self.ws.check_writable(a.path)
        rel = self.ws.relative(target)
        if target.is_file():
            prev = last_generated_record(self.db, self.project.id, rel)
            current_sha = self.ws.file_sha(rel)
            if prev is None or prev.sha256 != current_sha:
                self._propose_overwrite(rel, a.content, user_file=prev is None)
                return
        rel, op = write_tracked_file(
            self.db, self.project, self.ws, rel, a.content,
            task_id=self.task.id if self.task else None, agent_id=self.agent.id, execution_id=self.execution.id,
        )
        self.report.files_written.append(rel)
        self.report.tool_results.append({"action": "write_file", "path": rel, "result": op})
        event_bus.publish("file.written", {"path": rel, "operation": op, "agent": self.agent.name,
                                           "task_id": self.task.id if self.task else None}, self.project.id)

    def _propose_overwrite(self, rel: str, content: str, *, user_file: bool) -> None:
        pending_dir = get_settings().pending_dir / self.project.id
        pending_dir.mkdir(parents=True, exist_ok=True)
        pending_file = pending_dir / f"{uuid.uuid4().hex}.txt"
        pending_file.write_text(content, encoding="utf-8")
        why = "was not created by AgentForge" if user_file else "was modified outside AgentForge since the last generated version"
        create_action(
            self.db, self.project.id, UserActionType.FILE_OVERWRITE,
            f"Approve overwrite of {rel}",
            f"Agent {self.agent.name} wants to overwrite `{rel}`, which {why}. Approve to apply the agent's version.",
            task_id=self.task.id if self.task else None, execution_id=self.execution.id, agent_id=self.agent.id,
            requested_by=self.agent.name, priority="high",
            payload={"path": rel, "pending_file": pending_file.name},
        )
        self.report.pending_approvals += 1
        self.report.tool_results.append({"action": "write_file", "path": rel, "result": "awaiting user approval to overwrite"})

    def _do_delete_file(self, a: AgentAction) -> None:
        target = self.ws.check_writable(a.path or "")
        rel = self.ws.relative(target)
        if not target.is_file():
            raise ValueError(f"{rel} does not exist")
        create_action(
            self.db, self.project.id, UserActionType.APPROVAL, f"Approve deletion of {rel}",
            f"Agent {self.agent.name} requests deleting `{rel}`. Reason: {a.purpose or a.description or 'not given'}",
            task_id=self.task.id if self.task else None, agent_id=self.agent.id, requested_by=self.agent.name,
            priority="high", payload={"kind": "delete_file", "path": rel},
        )
        self.report.pending_approvals += 1
        self.report.tool_results.append({"action": "delete_file", "path": rel, "result": "awaiting user approval"})

    def _do_read_file(self, a: AgentAction) -> None:
        content = self.ws.read_text(a.path or "", max_bytes=200_000)
        if len(content) > 20000:
            content = content[:20000] + "\n... [truncated at 20000 chars]"
        self.report.tool_results.append({"action": "read_file", "path": a.path, "content": content})

    # -- commands --------------------------------------------------------------
    def _do_run_command(self, a: AgentAction) -> None:
        decision = evaluate_command(a.command)
        audit(self.db, "command.requested", actor_type="agent", actor_id=self.agent.slug, project_id=self.project.id,
              target_type="task", target_id=self.task.id if self.task else None,
              detail={"command": a.command, "verdict": decision.verdict, "reason": decision.reason})
        if decision.verdict == Verdict.DENY:
            raise ValueError(f"command denied by policy: {decision.reason}")
        if decision.verdict == Verdict.REQUIRE_APPROVAL:
            create_action(
                self.db, self.project.id, UserActionType.COMMAND_APPROVAL, f"Approve command: {' '.join(a.command or [])[:200]}",
                f"Agent {self.agent.name} wants to run `{' '.join(a.command or [])}` in the project workspace.\n\n"
                f"Purpose: {a.purpose or 'not given'}\n\nPolicy: {decision.reason}",
                task_id=self.task.id if self.task else None, agent_id=self.agent.id, requested_by=self.agent.name,
                priority="medium", payload={"command": a.command, "purpose": a.purpose},
            )
            self.report.pending_approvals += 1
            self.report.tool_results.append({"action": "run_command", "command": a.command, "result": "awaiting user approval"})
            return
        result = execute_and_record(self.db, self.project, self.task, a.command or [], initiated_by=f"agent:{self.agent.slug}",
                                    run_key=f"exec:{self.execution.id}")
        self.report.tool_results.append({"action": "run_command", "command": a.command, "exit_code": result.exit_code,
                                         "output": result.output[-6000:], "error": result.error})

    # -- collaboration ---------------------------------------------------------
    def _do_send_message(self, a: AgentAction) -> None:
        if not a.content:
            raise ValueError("send_message requires content")
        depth = int((self.task.context or {}).get("consultation_depth", 0)) if self.task else 0
        if a.to in ("user", "human"):
            create_action(
                self.db, self.project.id, UserActionType.ESCALATION if a.message_type in ("escalation", "blocker") else UserActionType.CLARIFICATION,
                f"Message from {self.agent.name}"[:300], a.content, task_id=self.task.id if self.task else None,
                agent_id=self.agent.id, requested_by=self.agent.name, priority="medium",
            )
        send_message(self.db, self.project, sender=self.agent, to=a.to or "all", message_type=a.message_type or "information",
                     content=a.content, task=self.task, execution_id=self.execution.id, depth=depth)
        self.report.tool_results.append({"action": "send_message", "to": a.to, "result": "sent"})

    def _do_create_task(self, a: AgentAction) -> None:
        from app.services.task_service import create_task

        if self.report.created_tasks >= MAX_CREATED_TASKS:
            raise ValueError(f"at most {MAX_CREATED_TASKS} tasks may be created per execution")
        if not a.title:
            raise ValueError("create_task requires a title")
        assignee = find_project_agent(self.db, self.project.id, a.assigned_agent) if a.assigned_agent else None
        try:
            ttype = TaskType(a.task_type or "other")
        except ValueError:
            ttype = TaskType.OTHER
        t = create_task(
            self.db, self.project.id, actor=f"agent:{self.agent.slug}", title=a.title, description=a.description or "",
            task_type=ttype, priority=a.priority or "medium", status=TaskStatus.BACKLOG,
            assigned_agent_id=assignee.id if assignee else None, assigned_to_user=assignee is None and a.assigned_agent in ("user", None),
            acceptance_criteria=a.acceptance_criteria, parent_task_id=self.task.id if self.task else None,
            review_required=ttype in (TaskType.BACKEND, TaskType.FRONTEND, TaskType.FIX, TaskType.INTEGRATION),
        )
        self.report.created_tasks += 1
        self.report.tool_results.append({"action": "create_task", "key": t.key, "result": "created"})

    def _do_request_human_input(self, a: AgentAction) -> None:
        create_action(
            self.db, self.project.id, UserActionType.CLARIFICATION, a.title or f"Question from {self.agent.name}",
            a.question or a.description or a.content or "", task_id=self.task.id if self.task else None,
            execution_id=self.execution.id, agent_id=self.agent.id, requested_by=self.agent.name,
            priority=a.priority or "medium", options=a.options, payload={"blocking": True},
        )
        self.report.needs_input = True
        self.report.tool_results.append({"action": "request_human_input", "result": "question sent to user"})

    def _do_record_decision(self, a: AgentAction) -> None:
        existing = self.db.scalars(select(ArchitectureDecision.key).where(ArchitectureDecision.project_id == self.project.id)).all()
        d = ArchitectureDecision(
            project_id=self.project.id, task_id=self.task.id if self.task else None, agent_id=self.agent.id,
            key=f"ADR-{len(existing) + 1:03d}", title=(a.title or "Decision")[:300], context=a.context or "",
            decision=a.decision or "", consequences=a.consequences or "", status="proposed",
        )
        self.db.add(d)
        self.db.flush()
        create_action(
            self.db, self.project.id, UserActionType.ARCHITECTURE_APPROVAL, f"Review architecture decision {d.key}: {d.title}"[:300],
            f"**Context:** {d.context}\n\n**Decision:** {d.decision}\n\n**Consequences:** {d.consequences}",
            task_id=d.task_id, agent_id=self.agent.id, requested_by=self.agent.name, priority="low",
            payload={"decision_id": d.id},
        )
        self.report.tool_results.append({"action": "record_decision", "key": d.key, "result": "recorded (proposed)"})

    def _do_remember(self, a: AgentAction) -> None:
        if a.note:
            memory.remember(self.agent, a.note, self.project.id, self.task.key if self.task else None)
            self.report.tool_results.append({"action": "remember", "result": "stored"})


def execute_and_record(db: Session, project: Project, task: Task | None, argv: list[str], *, initiated_by: str,
                       run_key: str | None = None, review_id: str | None = None, workdir: str = ".",
                       name: str | None = None) -> process_manager.CommandResult:
    """Runs a policy-approved command and stores it as a test or build execution."""
    ws = Workspace(project.workspace_path)
    cwd = ws.resolve(workdir) if workdir not in (".", "") else ws.root
    result = process_manager.run_command(argv, cwd, run_key=run_key)
    is_test = any(x in argv for x in ("pytest", "test", "vitest")) or argv[:2] == ["npm", "test"]
    model = TestExecution if is_test else BuildExecution
    status = "timed_out" if result.timed_out else ("error" if result.error else ("passed" if result.exit_code == 0 else "failed"))
    db.add(model(
        project_id=project.id, task_id=task.id if task else None, review_id=review_id, name=name or " ".join(argv)[:200],
        command=" ".join(argv), working_dir=workdir, status=status, exit_code=result.exit_code,
        output=result.output or (result.error or ""), duration_seconds=result.duration, initiated_by=initiated_by,
    ))
    audit(db, "command.executed", actor_type="agent" if initiated_by.startswith("agent") else "system", actor_id=initiated_by,
          project_id=project.id, detail={"command": argv, "exit_code": result.exit_code, "status": status})
    event_bus.publish("command.finished", {"command": " ".join(argv), "status": status, "exit_code": result.exit_code,
                                           "task_id": task.id if task else None}, project.id)
    return result
