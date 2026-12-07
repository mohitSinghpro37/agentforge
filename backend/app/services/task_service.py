"""Task lifecycle: creation, status transitions, dependencies, readiness."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import TERMINAL_TASK_STATUSES, ProjectStatus, TaskStatus, TaskType
from app.core.events import event_bus
from app.models.base import utcnow
from app.models.task import Task, TaskDependency, TaskEvent


class TaskError(Exception):
    pass


def next_task_key(db: Session, project_id: str) -> str:
    keys = db.scalars(select(Task.key).where(Task.project_id == project_id)).all()
    nums = [int(k.split("-")[1]) for k in keys if k.startswith("T-") and k.split("-")[1].isdigit()]
    return f"T-{(max(nums) + 1) if nums else 1:03d}"


def task_to_event(task: Task) -> dict[str, Any]:
    return {"id": task.id, "key": task.key, "title": task.title, "status": task.status,
            "assigned_agent_id": task.assigned_agent_id, "assigned_to_user": task.assigned_to_user,
            "progress": task.progress, "task_type": task.task_type}


def create_task(db: Session, project_id: str, *, actor: str = "user", depends_on: list[str] | None = None, **fields: Any) -> Task:
    task = Task(project_id=project_id, key=fields.pop("key", None) or next_task_key(db, project_id), created_by=actor, **fields)
    db.add(task)
    db.flush()
    for dep in depends_on or []:
        add_dependency(db, task, dep)
    record_event(db, task, "created", None, task.status, actor, task.title)
    event_bus.publish("task.created", task_to_event(task), project_id)
    return task


def record_event(db: Session, task: Task, event: str, from_status: str | None, to_status: str | None, actor: str, detail: str = "") -> None:
    db.add(TaskEvent(task_id=task.id, event=event, from_status=from_status, to_status=to_status, actor=actor, detail=detail[:4000]))


def set_status(db: Session, task: Task, status: str, *, actor: str = "system", detail: str = "") -> Task:
    status = TaskStatus(status)
    old = task.status
    if old == status:
        return task
    task.status = status
    task.updated_at = utcnow()
    if status == TaskStatus.IN_PROGRESS and task.started_at is None:
        task.started_at = utcnow()
    if status == TaskStatus.COMPLETED:
        task.completed_at = utcnow()
        task.progress = 100
    elif old == TaskStatus.COMPLETED:
        task.completed_at = None
    record_event(db, task, "status_changed", old, status, actor, detail)
    event_bus.publish("task.updated", {**task_to_event(task), "from_status": old, "detail": detail[:300]}, task.project_id)
    return task


def dependencies_of(db: Session, task_id: str) -> list[Task]:
    return list(db.scalars(select(Task).join(TaskDependency, TaskDependency.depends_on_id == Task.id).where(TaskDependency.task_id == task_id)))


def _would_create_cycle(db: Session, task_id: str, depends_on_id: str) -> bool:
    # Is task_id reachable from depends_on_id via dependencies? (then adding edge creates a cycle)
    project_id = db.get(Task, task_id).project_id  # type: ignore[union-attr]
    edges: dict[str, list[str]] = defaultdict(list)
    rows = db.execute(
        select(TaskDependency.task_id, TaskDependency.depends_on_id)
        .join(Task, Task.id == TaskDependency.task_id)
        .where(Task.project_id == project_id)
    ).all()
    for t, d in rows:
        edges[t].append(d)
    stack, seen = [depends_on_id], set()
    while stack:
        cur = stack.pop()
        if cur == task_id:
            return True
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(edges[cur])
    return False


def add_dependency(db: Session, task: Task, depends_on_id: str) -> None:
    if depends_on_id == task.id:
        raise TaskError("A task cannot depend on itself")
    dep = db.get(Task, depends_on_id)
    if dep is None or dep.project_id != task.project_id:
        raise TaskError("Dependency must be a task in the same project")
    if db.get(TaskDependency, (task.id, depends_on_id)):
        return
    if _would_create_cycle(db, task.id, depends_on_id):
        raise TaskError(f"Adding dependency {dep.key} would create a cycle")
    db.add(TaskDependency(task_id=task.id, depends_on_id=depends_on_id))
    db.flush()
    record_event(db, task, "dependency_added", None, None, "user", f"depends on {dep.key}")


def remove_dependency(db: Session, task: Task, depends_on_id: str) -> None:
    row = db.get(TaskDependency, (task.id, depends_on_id))
    if row:
        db.delete(row)


def promote_ready_tasks(db: Session, project_id: str) -> list[Task]:
    """Backlog/Blocked tasks whose dependencies are all completed become Ready.
    Tasks whose dependencies failed/cancelled become Blocked."""
    changed: list[Task] = []
    candidates = db.scalars(
        select(Task).where(Task.project_id == project_id, Task.status.in_([TaskStatus.BACKLOG, TaskStatus.BLOCKED]))
    ).all()
    for t in candidates:
        if t.context.get("blocked_reason") == "manual":
            continue
        deps = dependencies_of(db, t.id)
        if all(d.status == TaskStatus.COMPLETED for d in deps):
            if t.status == TaskStatus.BLOCKED and t.context.get("blocked_reason") not in ("dependency", None):
                continue
            set_status(db, t, TaskStatus.READY, detail="all dependencies completed")
            t.context = {**t.context, "blocked_reason": None}
            changed.append(t)
        elif t.status == TaskStatus.BACKLOG and any(d.status in (TaskStatus.FAILED, TaskStatus.CANCELLED) for d in deps):
            bad = ", ".join(d.key for d in deps if d.status in (TaskStatus.FAILED, TaskStatus.CANCELLED))
            t.context = {**t.context, "blocked_reason": "dependency"}
            set_status(db, t, TaskStatus.BLOCKED, detail=f"dependency failed/cancelled: {bad}")
            changed.append(t)
    return changed


def task_stats(db: Session, project_id: str | None = None) -> dict[str, int]:
    q = select(Task.status, func.count()).group_by(Task.status)
    if project_id:
        q = q.where(Task.project_id == project_id)
    return {s: c for s, c in db.execute(q).all()}


def project_progress(db: Session, project_id: str) -> int:
    """Share of completed delivery tasks. Requirement analysis is a prerequisite, not delivery progress,
    so a project that has only been analyzed reports 0% rather than 100%."""
    from app.models.project import Project

    project = db.get(Project, project_id)
    if project is not None and project.status == ProjectStatus.COMPLETED:
        return 100
    rows = db.execute(
        select(Task.status, func.count()).where(Task.project_id == project_id, Task.task_type != TaskType.REQUIREMENT_ANALYSIS)
        .group_by(Task.status)
    ).all()
    stats = dict(rows)
    total = sum(c for s, c in stats.items() if s != TaskStatus.CANCELLED)
    return round(100 * stats.get(TaskStatus.COMPLETED, 0) / total) if total else 0


def is_terminal(task: Task) -> bool:
    return task.status in TERMINAL_TASK_STATUSES
