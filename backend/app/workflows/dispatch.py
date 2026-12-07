"""Routes agent results and human responses to the right workflow step."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.agents.actions import ApplyReport, write_tracked_file
from app.agents.protocol import AgentResult
from app.core.config import get_settings
from app.core.enums import DeploymentStatus, TaskStatus, TaskType, UserActionStatus, UserActionType
from app.core.events import event_bus
from app.execution.workspace_manager import Workspace
from app.models.base import utcnow
from app.models.execution import AgentExecution, ArchitectureDecision, GeneratedFile
from app.models.project import Project
from app.models.requirement import RequirementVersion
from app.models.review import Deployment
from app.models.task import Task
from app.models.user_action import UserAction
from app.services.task_service import promote_ready_tasks, set_status
from app.workflows import development_workflow, requirement_workflow
from app.workflows.requirement_workflow import WorkflowError

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- agent results

def on_task_result(db: Session, project: Project, task: Task, kind: str, result: AgentResult, report: ApplyReport,
                   ex: AgentExecution) -> bool:
    """Kind-specific handling. Returns True if the task's next state was decided here."""
    from app.agents.orchestrator import complete_task, handle_failure
    from app.agents.base_agent import RunOutcome

    try:
        if kind in ("requirement_analysis", "requirement_change"):
            requirement_workflow.on_analysis_result(db, project, task, result.data, ex)
            complete_task(db, project, task, actor=f"agent:{ex.agent_name}", detail="analysis stored; awaiting user approval")
            return True
        if kind in ("planning", "replanning"):
            created = development_workflow.apply_plan(db, project, task, result.data)
            task.actual_output = (task.actual_output or "") + f"\n\nCreated {len(created)} task(s)."
            complete_task(db, project, task, actor=f"agent:{ex.agent_name}", detail=f"plan applied ({len(created)} tasks)")
            return True
    except WorkflowError as exc:
        handle_failure(db, ex, task, project, RunOutcome(None, report, f"Invalid {kind} result: {exc}", "parse", True))
        return True
    if kind == "deployment":
        task.context = {**(task.context or {}), "result_data": result.data}
    if kind == "consultation":
        complete_task(db, project, task, actor=f"agent:{ex.agent_name}", detail="question answered")
        return True
    return False


def on_task_completed(db: Session, project: Project, task: Task) -> None:
    if task.task_type == TaskType.DEPLOYMENT:
        from app.workflows.deployment_workflow import prepare_deployment

        prepare_deployment(db, project, task)
    if task.task_type == TaskType.FIX and task.parent_task_id:
        parent = db.get(Task, task.parent_task_id)
        if parent and parent.status == TaskStatus.CHANGES_REQUESTED:
            parent.context = {**(parent.context or {}), "review_pending": True}
            set_status(db, parent, TaskStatus.AWAITING_REVIEW, detail=f"corrections in {task.key} done; re-running gates")
    promote_ready_tasks(db, project.id)
    development_workflow.check_project_completion(db, project)
    event_bus.publish("project.progress", {"id": project.id}, project.id)


def resume_task_if_unblocked(db: Session, task: Task) -> None:
    """After the user resolved actions linked to a task, continue the task."""
    from app.agents.orchestrator import finalize_completion, pending_actions_for_task

    if task.status != TaskStatus.AWAITING_HUMAN:
        return
    if any((a.payload or {}).get("blocking", True) for a in pending_actions_for_task(db, task.id)
           if a.action_type != UserActionType.ARCHITECTURE_APPROVAL):
        return
    awaiting = (task.context or {}).get("awaiting")
    project = db.get(Project, task.project_id)
    assert project is not None
    task.context = {**(task.context or {}), "awaiting": None}
    if awaiting == "approvals":
        finalize_completion(db, project, task)
    else:
        set_status(db, task, TaskStatus.READY, actor="user", detail="user input received")


# --------------------------------------------------------------------------- user responses

def handle_user_action(db: Session, action: UserAction, *, decision: str | None, response: str | None, data: dict[str, Any]) -> None:
    approved = action.status == UserActionStatus.APPROVED
    task = db.get(Task, action.task_id) if action.task_id else None
    project = db.get(Project, action.project_id)
    assert project is not None
    t = action.action_type
    payload = action.payload or {}

    if t in (UserActionType.REQUIREMENTS_APPROVAL, UserActionType.REQUIREMENT_CHANGE_APPROVAL):
        version = db.get(RequirementVersion, payload.get("requirement_version_id"))
        if version is None:
            raise WorkflowError("Requirement version not found")
        requirement_workflow.approve_version(db, project, version, approved=approved, comment=response)
        return

    if t == UserActionType.CLARIFICATION:
        if payload.get("requirement_version_id"):
            requirement_workflow.record_clarification(db, payload["requirement_version_id"], payload.get("question_code"),
                                                      action.description or action.title, response or "")
        if task is not None:
            responses = [*(task.context or {}).get("human_responses", []), {"question": action.description or action.title, "answer": response}]
            task.context = {**(task.context or {}), "human_responses": responses}
            resume_task_if_unblocked(db, task)
        return

    if t == UserActionType.ARCHITECTURE_APPROVAL:
        d = db.get(ArchitectureDecision, payload.get("decision_id"))
        if d is not None:
            d.status = "accepted" if approved else "rejected"
            if not approved:
                from app.agents.communication import find_project_agent
                from app.services.task_service import create_task

                architect = find_project_agent(db, project.id, "solution_architect")
                create_task(db, project.id, actor="user", title=f"Revise architecture decision {d.key}: {d.title}"[:300],
                            description=f"The user rejected this decision. Feedback: {response or 'none given'}",
                            task_type=TaskType.ARCHITECTURE, status=TaskStatus.READY,
                            assigned_agent_id=architect.id if architect else d.agent_id, priority="high",
                            acceptance_criteria=["Decision revised to address user feedback", "docs/architecture.md updated"])
        return

    if t == UserActionType.FILE_OVERWRITE:
        if approved:
            pending = get_settings().pending_dir / project.id / str(payload.get("pending_file", ""))
            if not pending.is_file() or pending.parent != get_settings().pending_dir / project.id:
                raise WorkflowError("Proposed file content is no longer available")
            write_tracked_file(db, project, Workspace(project.workspace_path), payload["path"], pending.read_text(encoding="utf-8"),
                               task_id=action.task_id, agent_id=action.requested_by_agent_id, execution_id=action.execution_id)
            pending.unlink(missing_ok=True)
        if task is not None:
            resume_task_if_unblocked(db, task)
        return

    if t == UserActionType.COMMAND_APPROVAL:
        if approved:
            from app.execution.engine import engine

            engine.submit_after_commit(db, run_approved_command, action.id)
        elif task is not None:
            resume_task_if_unblocked(db, task)
        return

    if t == UserActionType.DEPLOYMENT_APPROVAL:
        dep = db.get(Deployment, payload.get("deployment_id"))
        if dep is None:
            raise WorkflowError("Deployment not found")
        if approved:
            target = (data.get("target") or response or dep.target or "").strip().lower()
            if target in ("docker_compose", "local"):
                dep.target = target
            dep.status = DeploymentStatus.APPROVED
            dep.approved_by, dep.approved_at = "user", utcnow()
            from app.execution.engine import engine
            from app.workflows.deployment_workflow import execute_deployment

            db.flush()
            engine.submit_after_commit(db, execute_deployment, dep.id)
        else:
            dep.status = DeploymentStatus.REJECTED
            project.status = "in_progress"
            if dep.task_id:
                from app.agents.communication import find_project_agent
                from app.services.task_service import create_task

                devops = find_project_agent(db, project.id, "devops_engineer")
                create_task(db, project.id, actor="user", title="Revise deployment configuration",
                            description=f"The user rejected the deployment. Feedback: {response or 'none'}",
                            task_type=TaskType.DEPLOYMENT, status=TaskStatus.READY, review_required=True,
                            assigned_agent_id=devops.id if devops else None, assigned_to_user=devops is None,
                            acceptance_criteria=["User feedback addressed"])
        return

    if t == UserActionType.APPROVAL:
        kind = payload.get("kind")
        if kind == "delete_file" and approved:
            ws = Workspace(project.workspace_path)
            ws.delete(payload["path"])
            db.add(GeneratedFile(project_id=project.id, path=payload["path"], task_id=action.task_id,
                                 agent_id=action.requested_by_agent_id, operation="delete"))
        elif kind == "cancel_task" and approved and task is not None:
            set_status(db, task, TaskStatus.CANCELLED, actor="user", detail="cancelled after requirement change")
            promote_ready_tasks(db, project.id)
        elif kind == "complete_project":
            if approved:
                development_workflow.mark_completed(db, project, actor="user")
            return
        if task is not None and kind != "cancel_task":
            resume_task_if_unblocked(db, task)
        return

    if t == UserActionType.TASK and task is not None:
        from app.agents.orchestrator import complete_task

        task.actual_output = f"Completed by user: {response or ''}"
        complete_task(db, project, task, actor="user", detail="completed by user")
        return

    # INPUT / ESCALATION / CONFLICT
    if task is not None:
        if payload.get("retry_review"):
            task.context = {**(task.context or {}), "review_pending": True, "blocked_reason": None, "fix_cycles": 0}
            set_status(db, task, TaskStatus.AWAITING_REVIEW, actor="user", detail="user requested re-review")
        elif payload.get("retry_task") and task.status in (TaskStatus.BLOCKED, TaskStatus.FAILED):
            task.retry_count = 0
            responses = [*(task.context or {}).get("human_responses", []), {"question": action.title, "answer": response}]
            task.context = {**(task.context or {}), "blocked_reason": None, "human_responses": responses}
            set_status(db, task, TaskStatus.READY, actor="user", detail="user requested retry")
        else:
            responses = [*(task.context or {}).get("human_responses", []), {"question": action.title, "answer": response}]
            task.context = {**(task.context or {}), "human_responses": responses}
            resume_task_if_unblocked(db, task)
    if (action.payload or {}).get("dedupe_key") in ("stall", "failed_tasks"):
        project.stall_notified = False


def run_approved_command(action_id: str) -> None:
    """Background job for a user-approved agent command."""
    from app.agents.actions import execute_and_record
    from app.database.session import session_scope

    with session_scope() as db:
        action = db.get(UserAction, action_id)
        if action is None or action.status != UserActionStatus.APPROVED:
            return
        project = db.get(Project, action.project_id)
        task = db.get(Task, action.task_id) if action.task_id else None
        argv = list((action.payload or {}).get("command") or [])
        install = argv[:2] in (["npm", "install"], ["npm", "ci"], ["pip", "install"]) or argv[:4] == ["python", "-m", "pip", "install"]
        if install:
            # Dependency installation was explicitly approved: allow network for this one command.
            from app.execution import process_manager

            ws = Workspace(project.workspace_path)  # type: ignore[union-attr]
            res = process_manager.run_command(argv, ws.root, allow_network=True, timeout=1800)
            from app.models.review import BuildExecution

            db.add(BuildExecution(project_id=project.id, task_id=task.id if task else None, name=" ".join(argv)[:200],  # type: ignore[union-attr]
                                  command=" ".join(argv), status="passed" if res.ok else "failed", exit_code=res.exit_code,
                                  output=res.output or res.error or "", duration_seconds=res.duration, initiated_by="user-approved"))
        else:
            res = execute_and_record(db, project, task, argv, initiated_by="user-approved")  # type: ignore[arg-type]
        if task is not None:
            results = [*(task.context or {}).get("command_results", []),
                       {"command": argv, "exit_code": res.exit_code, "output": (res.output or res.error or "")[-3000:]}]
            task.context = {**(task.context or {}), "command_results": results}
            resume_task_if_unblocked(db, task)
