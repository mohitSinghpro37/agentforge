"""Runs one task execution end-to-end and moves the task through its lifecycle."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent_factory import resolve_config
from app.agents.base_agent import AgentRunner, RunOutcome, log_execution
from app.agents.context import build_context, mark_inbox_read
from app.agents.prompts import kind_for_task_type
from app.core.enums import CODE_TASK_TYPES, ExecutionStatus, ProjectStatus, TaskStatus, UserActionStatus, UserActionType
from app.core.events import event_bus
from app.database.session import session_scope
from app.execution import git_manager
from app.execution.workspace_manager import Workspace, project_lock
from app.llm.base_provider import ProviderError
from app.models.agent import Agent
from app.models.base import utcnow
from app.models.execution import AgentExecution, GeneratedFile
from app.models.project import Project
from app.models.review import BuildExecution, TestExecution
from app.models.task import Task
from app.models.user_action import UserAction
from app.services.audit_service import audit
from app.services.task_service import set_status
from app.services.user_action_service import create_action

logger = logging.getLogger(__name__)


def execution_event(ex: AgentExecution) -> dict:
    return {"id": ex.id, "task_id": ex.task_id, "agent_id": ex.agent_id, "agent_name": ex.agent_name,
            "status": ex.status, "model": ex.model_name, "provider": ex.provider_name, "error": ex.error}


def create_execution(db: Session, task: Task, agent: Agent, triggered_by: str = "scheduler") -> AgentExecution:
    prev = db.scalars(select(AgentExecution).where(AgentExecution.task_id == task.id)).all()
    ex = AgentExecution(project_id=task.project_id, task_id=task.id, agent_id=agent.id, agent_name=agent.name,
                        status=ExecutionStatus.QUEUED, attempt=len(prev) + 1, triggered_by=triggered_by,
                        input={"task_key": task.key, "task_type": task.task_type})
    db.add(ex)
    set_status(db, task, TaskStatus.IN_PROGRESS, actor=triggered_by, detail=f"execution queued for {agent.name}")
    db.flush()
    event_bus.publish("execution.created", execution_event(ex), task.project_id)
    return ex


def run_task_execution(execution_id: str) -> None:
    """Background job entry point."""
    with session_scope() as db:
        ex = db.get(AgentExecution, execution_id)
        if ex is None or ex.status != ExecutionStatus.QUEUED:
            return
        task = db.get(Task, ex.task_id) if ex.task_id else None
        agent = db.get(Agent, ex.agent_id) if ex.agent_id else None
        project = db.get(Project, ex.project_id)
        if task is None or agent is None or project is None:
            ex.status, ex.error, ex.ended_at = ExecutionStatus.FAILED, "Task, agent or project no longer exists", utcnow()
            return
        if ex.cancel_requested:
            _finish_cancelled(db, ex, task, project)
            return
        ex.status = ExecutionStatus.RUNNING
        ex.started_at = utcnow()
        db.commit()
        event_bus.publish("execution.updated", execution_event(ex), project.id)
        kind = (task.context or {}).get("kind") or kind_for_task_type(task.task_type)
        try:
            cfg = resolve_config(db, agent, project.id)
        except ProviderError as exc:
            handle_failure(db, ex, task, project, RunOutcome(None, error=str(exc), error_kind="provider_unavailable"))
            return
        ex.provider_type, ex.provider_name, ex.model_name = cfg.provider_row.provider_type, cfg.provider_row.name, cfg.model
        context = build_context(db, project, task, agent, kind)
        ex.input = {**(ex.input or {}), "kind": kind, "context_keys": sorted(context.keys()),
                    "message_count": len(context.get("messages", []))}
        log_execution(db, ex, f"{agent.name} started {task.key} ({kind}) using {cfg.provider_row.name}/{cfg.model}")
        outcome = AgentRunner(db, project=project, task=task, cfg=cfg, execution=ex, kind=kind, context=context).run()
        mark_inbox_read(db, project.id, agent, [m["id"] for m in context.get("messages", [])])
        if outcome.error or outcome.result is None:
            handle_failure(db, ex, task, project, outcome)
        else:
            handle_success(db, ex, task, project, kind, outcome)


def _finish_cancelled(db: Session, ex: AgentExecution, task: Task, project: Project) -> None:
    ex.status, ex.ended_at, ex.error = ExecutionStatus.CANCELLED, utcnow(), ex.error or "Cancelled"
    if project.status == ProjectStatus.PAUSED:
        set_status(db, task, TaskStatus.READY, detail="project paused; will resume")
    else:
        task.context = {**(task.context or {}), "blocked_reason": "cancelled"}
        set_status(db, task, TaskStatus.BLOCKED, actor="user", detail="execution cancelled")
    event_bus.publish("execution.updated", execution_event(ex), project.id)


def handle_failure(db: Session, ex: AgentExecution, task: Task, project: Project, outcome: RunOutcome) -> None:
    ex.ended_at = utcnow()
    ex.error = outcome.error
    kind = outcome.error_kind
    if kind == "cancelled":
        _finish_cancelled(db, ex, task, project)
        return
    ex.status = ExecutionStatus.TIMED_OUT if kind == "timeout" else ExecutionStatus.FAILED
    log_execution(db, ex, f"Execution failed ({kind}): {outcome.error}", "error")
    settings = project.settings or {}
    max_retries = int(settings.get("max_retries", 2))
    if kind == "provider_unavailable":
        task.context = {**(task.context or {}), "blocked_reason": "provider"}
        set_status(db, task, TaskStatus.BLOCKED, detail=f"LLM provider unavailable: {outcome.error}")
        create_action(
            db, project.id, UserActionType.INPUT, f"LLM provider problem blocks {task.key}",
            f"The agent could not run because the provider is unavailable or misconfigured:\n\n{outcome.error}\n\n"
            "Fix the provider configuration (Provider Settings) or change the agent's provider, then respond here to retry.",
            task_id=task.id, execution_id=ex.id, priority="high", payload={"retry_task": True},
            dedupe_key=f"provider:{task.id}",
        )
    elif kind == "budget":
        task.context = {**(task.context or {}), "blocked_reason": "budget"}
        set_status(db, task, TaskStatus.BLOCKED, detail=outcome.error or "budget exceeded")
        create_action(db, project.id, UserActionType.ESCALATION, f"Budget limit reached for {task.key}",
                      f"{outcome.error}\n\nIncrease the limit in project settings and respond to retry, or cancel the task.",
                      task_id=task.id, priority="high", payload={"retry_task": True}, dedupe_key=f"budget:{task.id}")
    elif task.retry_count < max_retries:
        task.retry_count += 1
        set_status(db, task, TaskStatus.READY, detail=f"retry {task.retry_count}/{max_retries} after: {outcome.error}")
    else:
        set_status(db, task, TaskStatus.FAILED, detail=f"failed after {task.retry_count} retries: {outcome.error}")
        create_action(db, project.id, UserActionType.ESCALATION, f"Task {task.key} failed",
                      f"Task **{task.title}** failed after {task.retry_count} retries.\n\nLast error: {outcome.error}\n\n"
                      "Respond to retry it, or reassign/cancel it from the task board.",
                      task_id=task.id, priority="high", payload={"retry_task": True}, dedupe_key=f"failed:{task.id}")
    audit(db, "execution.failed", actor_type="agent", actor_id=ex.agent_id, project_id=project.id,
          target_type="task", target_id=task.id, detail={"error": outcome.error, "kind": kind})
    event_bus.publish("execution.updated", execution_event(ex), project.id)


def handle_success(db: Session, ex: AgentExecution, task: Task, project: Project, kind: str, outcome: RunOutcome) -> None:
    result, report = outcome.result, outcome.report
    assert result is not None
    ex.status = ExecutionStatus.COMPLETED
    ex.ended_at = utcnow()
    parts = [result.summary.strip(), result.output.strip()]
    if report.files_written:
        parts.append("Files written:\n" + "\n".join(f"- {p}" for p in report.files_written))
    if report.problems:
        parts.append("Problems:\n" + "\n".join(f"- {p}" for p in report.problems))
    task.actual_output = "\n\n".join(p for p in parts if p)[:20000]
    task.progress = max(task.progress, 80)
    log_execution(db, ex, f"Finished with status '{result.status}': {result.summary[:300]}")
    event_bus.publish("execution.updated", execution_event(ex), project.id)

    if result.status == "failed":
        handle_failure(db, ex, task, project, RunOutcome(None, report, f"Agent reported failure: {result.summary}", "agent_failed"))
        ex.status = ExecutionStatus.FAILED
        return
    if report.needs_input or result.status == "needs_input":
        task.context = {**(task.context or {}), "awaiting": "input"}
        set_status(db, task, TaskStatus.AWAITING_HUMAN, detail="agent requested user input")
        return
    if result.status == "blocked":
        task.context = {**(task.context or {}), "blocked_reason": "agent"}
        set_status(db, task, TaskStatus.BLOCKED, detail=result.summary[:500])
        create_action(db, project.id, UserActionType.ESCALATION, f"{task.key} is blocked", result.summary or result.output,
                      task_id=task.id, agent_id=ex.agent_id, requested_by=ex.agent_name, priority="high",
                      payload={"retry_task": True})
        return

    from app.workflows import dispatch

    if dispatch.on_task_result(db, project, task, kind, result, report, ex):
        return
    if report.pending_approvals:
        task.context = {**(task.context or {}), "awaiting": "approvals"}
        set_status(db, task, TaskStatus.AWAITING_HUMAN, detail=f"{report.pending_approvals} approval(s) pending")
        return
    finalize_completion(db, project, task)


def task_has_output(db: Session, task: Task) -> bool:
    files = db.scalars(select(GeneratedFile.id).where(GeneratedFile.task_id == task.id)).first()
    runs = db.scalars(select(TestExecution.id).where(TestExecution.task_id == task.id)).first() or \
        db.scalars(select(BuildExecution.id).where(BuildExecution.task_id == task.id)).first()
    return bool(files or runs)


def finalize_completion(db: Session, project: Project, task: Task) -> None:
    """Agent work is done: route through quality gates or verify output, then complete."""
    settings = project.settings or {}
    if task.task_type in CODE_TASK_TYPES and not task_has_output(db, task) and not task.assigned_to_user:
        if task.retry_count < int(settings.get("max_retries", 2)):
            task.retry_count += 1
            task.context = {**(task.context or {}), "previous_attempt_note": "Previous attempt produced no files. Write the deliverables as files."}
            set_status(db, task, TaskStatus.READY, detail="no verifiable output produced; retrying")
        else:
            set_status(db, task, TaskStatus.FAILED, detail="no verifiable output produced")
            create_action(db, project.id, UserActionType.ESCALATION, f"{task.key} produced no output",
                          "The agent finished without producing files or running commands.", task_id=task.id,
                          priority="high", payload={"retry_task": True}, dedupe_key=f"noout:{task.id}")
        return
    if task.review_required and settings.get("require_review", True):
        task.context = {**(task.context or {}), "review_pending": True}
        set_status(db, task, TaskStatus.AWAITING_REVIEW, detail="queued for quality gates")
        return
    complete_task(db, project, task, actor="system", detail="output verified")


def complete_task(db: Session, project: Project, task: Task, *, actor: str, detail: str) -> None:
    set_status(db, task, TaskStatus.COMPLETED, actor=actor, detail=detail)
    commit_task_files(db, project, task)
    from app.workflows import dispatch

    dispatch.on_task_completed(db, project, task)


def commit_task_files(db: Session, project: Project, task: Task) -> None:
    if not (project.settings or {}).get("git_enabled", True):
        return
    rows = db.scalars(select(GeneratedFile).where(GeneratedFile.task_id == task.id, GeneratedFile.git_commit.is_(None))).all()
    ws = Workspace(project.workspace_path)
    paths = sorted({r.path for r in rows if (ws.root / r.path).exists()})
    if not paths:
        return
    with project_lock(project.id):
        sha = git_manager.commit_paths(ws.root, paths, f"{task.key}: {task.title}\n\nGenerated by AgentForge")
    if sha:
        for r in rows:
            r.git_commit = sha


def pending_actions_for_task(db: Session, task_id: str) -> list[UserAction]:
    return list(db.scalars(select(UserAction).where(UserAction.task_id == task_id, UserAction.status == UserActionStatus.PENDING)))
