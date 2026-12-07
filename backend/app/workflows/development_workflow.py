"""Planning (Project Manager), plan application, phase tracking and completion."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.communication import find_project_agent, project_agents
from app.core.enums import (
    PHASE_ORDER,
    TERMINAL_TASK_STATUSES,
    DeploymentStatus,
    Priority,
    ProjectPhase,
    ProjectStatus,
    TaskStatus,
    TaskType,
    UserActionStatus,
    UserActionType,
)
from app.core.events import event_bus
from app.models.base import utcnow
from app.models.project import Project
from app.models.review import Deployment
from app.models.task import Epic, Task
from app.models.user_action import UserAction
from app.services.audit_service import audit
from app.services.task_service import TaskError, add_dependency, create_task, promote_ready_tasks, set_status
from app.services.user_action_service import create_action
from app.workflows.requirement_workflow import WorkflowError

logger = logging.getLogger(__name__)

# Fallback agent per task type when the plan names an agent that is not available.
TYPE_TO_ROLE = {
    "architecture": ["solution_architect"], "database": ["database_architect", "backend_developer"],
    "backend": ["backend_developer"], "frontend": ["frontend_developer"],
    "integration": ["integration_engineer", "backend_developer"], "testing": ["qa_engineer"],
    "deployment": ["devops_engineer"], "documentation": ["documentation_writer"],
    "business_analysis": ["business_analyst"], "code_review": ["code_reviewer"], "security_review": ["security_engineer"],
    "fix": ["backend_developer"],
}
TYPE_TO_PHASE = {
    "architecture": ProjectPhase.ARCHITECTURE, "database": ProjectPhase.DATABASE, "backend": ProjectPhase.BACKEND,
    "frontend": ProjectPhase.FRONTEND, "integration": ProjectPhase.INTEGRATION, "testing": ProjectPhase.TESTING,
    "deployment": ProjectPhase.DEPLOYMENT, "documentation": ProjectPhase.DOCUMENTATION,
    "code_review": ProjectPhase.CODE_REVIEW, "security_review": ProjectPhase.SECURITY_REVIEW,
    "business_analysis": ProjectPhase.REQUIREMENT_ANALYSIS,
}


def start_planning(db: Session, project: Project, *, change_summary: dict[str, Any] | None = None) -> Task:
    pm = next((a for a in project_agents(db, project.id) if a.slug == "project_manager" or a.role == "project_manager"), None)
    if pm is None:
        raise WorkflowError("Assign the Project Manager Agent to this project to generate a plan")
    replan = change_summary is not None
    task = create_task(
        db, project.id, actor="system",
        title="Update plan for requirement changes" if replan else "Create development plan",
        description="Convert the approved requirements into epics and tasks with dependencies.",
        task_type=TaskType.PLANNING, phase=ProjectPhase.REQUIREMENT_ANALYSIS, priority="high",
        status=TaskStatus.READY, assigned_agent_id=pm.id,
        context={"kind": "replanning" if replan else "planning", "change_summary": change_summary},
        expected_output="Epics and tasks", acceptance_criteria=["Every task has an owner, acceptance criteria and dependencies"],
    )
    if not replan:
        project.status = ProjectStatus.PLANNING
    return task


def _pick_agent(db: Session, project_id: str, slug: str | None, task_type: str):  # type: ignore[no-untyped-def]
    if slug and slug not in ("user", "human"):
        a = find_project_agent(db, project_id, slug)
        if a:
            return a
    if slug in ("user", "human"):
        return None
    for role in TYPE_TO_ROLE.get(task_type, []):
        a = find_project_agent(db, project_id, role)
        if a:
            return a
    return None


def apply_plan(db: Session, project: Project, planning_task: Task, data: dict[str, Any]) -> list[Task]:
    epics_in = data.get("epics") or []
    tasks_in = data.get("tasks") or []
    if not isinstance(tasks_in, list) or not tasks_in:
        raise WorkflowError("The plan contained no tasks")
    epic_map: dict[str, Epic] = {}
    for i, e in enumerate(epics_in):
        if not isinstance(e, dict):
            continue
        epic = Epic(project_id=project.id, title=str(e.get("title", f"Epic {i + 1}"))[:300],
                    description=str(e.get("description", "")), phase=e.get("phase"), order_index=i)
        db.add(epic)
        db.flush()
        epic_map[str(e.get("key") or e.get("title"))] = epic
    existing = {t.key: t for t in db.scalars(select(Task).where(Task.project_id == project.id))}
    created: dict[str, Task] = {}
    warnings: list[str] = []
    for spec in tasks_in:
        if not isinstance(spec, dict) or not spec.get("title"):
            continue
        try:
            ttype = TaskType(spec.get("task_type", "other"))
        except ValueError:
            ttype = TaskType.OTHER
        agent = _pick_agent(db, project.id, spec.get("assigned_agent"), ttype)
        if spec.get("assigned_agent") not in (None, "user", "human") and agent is None:
            warnings.append(f"No available agent for '{spec['title']}' ({spec.get('assigned_agent')}); assigned to user")
        priority = spec.get("priority", "medium")
        phase = spec.get("phase") if spec.get("phase") in PHASE_ORDER else TYPE_TO_PHASE.get(ttype)
        t = create_task(
            db, project.id, actor=f"agent:{planning_task.assigned_agent_id}",
            title=str(spec["title"])[:300], description=str(spec.get("description", "")),
            task_type=ttype, phase=phase, priority=priority if priority in list(Priority) else "medium",
            complexity=max(1, min(8, int(spec.get("complexity", 3) or 3))),
            status=TaskStatus.BACKLOG, assigned_agent_id=agent.id if agent else None, assigned_to_user=agent is None,
            acceptance_criteria=[str(c) for c in spec.get("acceptance_criteria") or []],
            expected_output=str(spec.get("expected_output", "")),
            review_required=bool(spec.get("review_required", ttype in (TaskType.BACKEND, TaskType.FRONTEND, TaskType.DATABASE, TaskType.INTEGRATION))),
            epic_id=epic_map[str(spec["epic"])].id if spec.get("epic") and str(spec.get("epic")) in epic_map else None,
            parent_task_id=None, context={"plan_key": spec.get("key")},
        )
        created[str(spec.get("key") or t.key)] = t
    for spec in tasks_in:
        if not isinstance(spec, dict):
            continue
        t = created.get(str(spec.get("key")))
        if t is None:
            continue
        for dep_key in spec.get("depends_on") or []:
            dep = created.get(str(dep_key)) or existing.get(str(dep_key))
            if dep is None:
                warnings.append(f"{t.key}: unknown dependency '{dep_key}' ignored")
                continue
            try:
                add_dependency(db, t, dep.id)
            except TaskError as exc:
                warnings.append(f"{t.key}: {exc}")
    for key in data.get("cancel_task_keys") or []:
        old = existing.get(str(key))
        if old and old.status not in TERMINAL_TASK_STATUSES and old.status != TaskStatus.IN_PROGRESS:
            create_action(db, project.id, UserActionType.APPROVAL, f"Cancel task {old.key}?",
                          f"The Project Manager proposes cancelling **{old.title}** because requirements changed.",
                          task_id=old.id, priority="medium", payload={"kind": "cancel_task"})
    if warnings:
        planning_task.actual_output = (planning_task.actual_output or "") + "\n\nPlanning warnings:\n" + "\n".join(f"- {w}" for w in warnings)
    project.status = ProjectStatus.IN_PROGRESS
    project.stall_notified = False
    promote_ready_tasks(db, project.id)
    update_phase(db, project)
    audit(db, "plan.applied", actor_type="agent", actor_id="project_manager", project_id=project.id,
          detail={"tasks": len(created), "epics": len(epic_map), "warnings": warnings[:20]})
    event_bus.publish("project.updated", {"id": project.id, "status": project.status, "phase": project.phase}, project.id)
    return list(created.values())


def update_phase(db: Session, project: Project) -> None:
    open_phases = [t.phase for t in db.scalars(select(Task).where(
        Task.project_id == project.id, Task.status.notin_(list(TERMINAL_TASK_STATUSES)))) if t.phase in PHASE_ORDER]
    if open_phases:
        project.phase = min(open_phases, key=PHASE_ORDER.index)


def check_project_completion(db: Session, project: Project) -> None:
    if project.status not in (ProjectStatus.IN_PROGRESS, ProjectStatus.AWAITING_DEPLOYMENT_APPROVAL):
        return
    tasks = db.scalars(select(Task).where(Task.project_id == project.id)).all()
    update_phase(db, project)
    if not tasks or any(t.status not in TERMINAL_TASK_STATUSES for t in tasks):
        return
    failed = [t for t in tasks if t.status == TaskStatus.FAILED]
    if failed:
        if not project.stall_notified:
            project.stall_notified = True
            create_action(db, project.id, UserActionType.ESCALATION, "Project cannot complete: failed tasks",
                          "These tasks failed: " + ", ".join(f"{t.key} {t.title}" for t in failed) +
                          ". Retry or cancel them from the task board.", priority="high", dedupe_key="failed_tasks")
        return
    settings = project.settings or {}
    if settings.get("require_deployment", True):
        deployments = db.scalars(select(Deployment).where(Deployment.project_id == project.id)).all()
        if any(d.status == DeploymentStatus.SUCCEEDED for d in deployments):
            pass
        elif any(d.status in (DeploymentStatus.AWAITING_APPROVAL, DeploymentStatus.APPROVED, DeploymentStatus.RUNNING) for d in deployments):
            return
        else:
            pending = db.scalars(select(UserAction).where(UserAction.project_id == project.id,
                                                          UserAction.status == UserActionStatus.PENDING,
                                                          UserAction.action_type == UserActionType.APPROVAL)).all()
            if not any((a.payload or {}).get("kind") == "complete_project" for a in pending):
                create_action(db, project.id, UserActionType.APPROVAL, "Confirm project completion",
                              "All tasks are complete but no successful deployment exists. Approve to mark the project "
                              "completed anyway, or reject and add a deployment task.", priority="medium",
                              payload={"kind": "complete_project"})
            return
    mark_completed(db, project, actor="system")


def mark_completed(db: Session, project: Project, *, actor: str) -> None:
    project.status = ProjectStatus.COMPLETED
    project.completed_at = utcnow()
    audit(db, "project.completed", actor_type="user" if actor == "user" else "system", project_id=project.id, target_type="project", target_id=project.id)
    event_bus.publish("project.updated", {"id": project.id, "status": project.status}, project.id)


def detect_stall(db: Session, project: Project) -> None:
    """Deadlock detection: nothing runnable, nothing awaiting the user, yet work remains."""
    if project.status != ProjectStatus.IN_PROGRESS or project.stall_notified:
        return
    tasks = db.scalars(select(Task).where(Task.project_id == project.id)).all()
    open_tasks = [t for t in tasks if t.status not in TERMINAL_TASK_STATUSES]
    if not open_tasks:
        return
    active = {TaskStatus.READY, TaskStatus.IN_PROGRESS, TaskStatus.AWAITING_REVIEW}
    if any(t.status in active for t in open_tasks):
        return
    pending = db.scalars(select(UserAction.id).where(UserAction.project_id == project.id,
                                                     UserAction.status == UserActionStatus.PENDING)).first()
    if pending:
        return
    project.stall_notified = True
    create_action(db, project.id, UserActionType.ESCALATION, "Project is stalled",
                  "No task can make progress: " + ", ".join(f"{t.key} ({t.status})" for t in open_tasks[:15]) +
                  ". Unblock, reassign or cancel tasks to continue.", priority="high", dedupe_key="stall")
    logger.warning("project %s stalled", project.id)
