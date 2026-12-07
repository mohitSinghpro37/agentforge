from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, bad_request, get_or_404, project_or_404
from app.core.enums import ExecutionStatus, Priority, ProjectStatus, TaskStatus, TaskType
from app.execution.engine import engine
from app.models.agent import Agent
from app.models.execution import AgentExecution, GeneratedFile
from app.models.review import CodeReview
from app.models.task import Task, TaskDependency, TaskEvent
from app.schemas import DependencyAdd, ExecutionOut, TaskAssign, TaskCreate, TaskOut, TaskStatusChange, TaskUpdate
from app.services.audit_service import audit
from app.services.task_service import TaskError, add_dependency, create_task, record_event, remove_dependency, set_status
from app.services.user_action_service import cancel_pending_for_task

router = APIRouter(tags=["tasks"])


def task_out(db: Session, t: Task) -> TaskOut:
    out = TaskOut.model_validate(t)
    out.depends_on = list(db.scalars(select(TaskDependency.depends_on_id).where(TaskDependency.task_id == t.id)))
    if t.assigned_agent_id:
        a = db.get(Agent, t.assigned_agent_id)
        out.assigned_agent_name = a.name if a else None
    return out


def _task(db: Session, task_id: str) -> Task:
    return get_or_404(db, Task, task_id, "Task")


def _validate_enums(task_type: str | None, priority: str | None, status: str | None = None) -> None:
    try:
        if task_type:
            TaskType(task_type)
        if priority:
            Priority(priority)
        if status:
            TaskStatus(status)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_tasks(project_id: str, db: DB, status: str | None = None, agent_id: str | None = None) -> list[TaskOut]:
    q = select(Task).where(Task.project_id == project_id).order_by(Task.created_at)
    if status:
        q = q.where(Task.status == status)
    if agent_id:
        q = q.where(Task.assigned_agent_id == agent_id)
    return [task_out(db, t) for t in db.scalars(q)]


@router.get("/api/tasks/mine", response_model=list[TaskOut])
def my_tasks(db: DB) -> list[TaskOut]:
    q = select(Task).where(Task.assigned_to_user.is_(True), Task.status.notin_([TaskStatus.COMPLETED, TaskStatus.CANCELLED]))
    return [task_out(db, t) for t in db.scalars(q)]


@router.post("/api/projects/{project_id}/tasks", response_model=TaskOut, status_code=201)
def create(project_id: str, body: TaskCreate, db: DB) -> TaskOut:
    project_or_404(db, project_id)
    _validate_enums(body.task_type, body.priority, body.status)
    if body.assigned_agent_id and db.get(Agent, body.assigned_agent_id) is None:
        raise HTTPException(400, "Unknown agent")
    data = body.model_dump(exclude={"depends_on", "status"})
    try:
        t = create_task(db, project_id, actor="user", depends_on=body.depends_on,
                        status=body.status or (TaskStatus.BACKLOG if body.depends_on else TaskStatus.READY), **data)
    except TaskError as exc:
        raise bad_request(exc) from exc
    audit(db, "task.created", actor_type="user", project_id=project_id, target_type="task", target_id=t.id, detail={"title": t.title})
    db.commit()
    return task_out(db, t)


@router.get("/api/tasks/{task_id}", response_model=TaskOut)
def get(task_id: str, db: DB) -> TaskOut:
    return task_out(db, _task(db, task_id))


@router.patch("/api/tasks/{task_id}", response_model=TaskOut)
def update(task_id: str, body: TaskUpdate, db: DB) -> TaskOut:
    t = _task(db, task_id)
    _validate_enums(body.task_type, body.priority)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(t, k, v)
    record_event(db, t, "updated", None, None, "user", ", ".join(changes))
    db.commit()
    return task_out(db, t)


@router.post("/api/tasks/{task_id}/assign", response_model=TaskOut)
def assign(task_id: str, body: TaskAssign, db: DB) -> TaskOut:
    t = _task(db, task_id)
    if t.status == TaskStatus.IN_PROGRESS:
        raise HTTPException(409, "Cancel the running execution before reassigning")
    if body.to_user:
        t.assigned_agent_id, t.assigned_to_user = None, True
        who = "user"
    else:
        a = get_or_404(db, Agent, body.agent_id or "", "Agent")
        t.assigned_agent_id, t.assigned_to_user = a.id, False
        who = a.name
        if t.status == TaskStatus.AWAITING_HUMAN and not (t.context or {}).get("awaiting"):
            cancel_pending_for_task(db, t.id)
            set_status(db, t, TaskStatus.READY, actor="user", detail=f"reassigned to {who}")
    record_event(db, t, "assigned", None, None, "user", who)
    audit(db, "task.assigned", actor_type="user", project_id=t.project_id, target_type="task", target_id=t.id, detail={"to": who})
    db.commit()
    return task_out(db, t)


@router.post("/api/tasks/{task_id}/status", response_model=TaskOut)
def change_status(task_id: str, body: TaskStatusChange, db: DB) -> TaskOut:
    t = _task(db, task_id)
    _validate_enums(None, None, body.status)
    new = TaskStatus(body.status)
    if t.status == TaskStatus.IN_PROGRESS:
        raise HTTPException(409, "Task is executing; cancel the execution first")
    if new == TaskStatus.COMPLETED:
        if t.review_required and not t.assigned_to_user:
            raise HTTPException(409, "This task requires passing quality gates; use approve after review or run a review")
    if new == TaskStatus.IN_PROGRESS:
        raise HTTPException(409, "Use the run endpoint to start execution")
    if new == TaskStatus.BLOCKED:
        t.context = {**(t.context or {}), "blocked_reason": "manual"}
    elif new == TaskStatus.READY:
        t.context = {**(t.context or {}), "blocked_reason": None}
        t.retry_count = 0
    if new in (TaskStatus.CANCELLED, TaskStatus.READY):
        cancel_pending_for_task(db, t.id)
    if new == TaskStatus.COMPLETED:
        from app.agents.orchestrator import complete_task

        complete_task(db, t.project, t, actor="user", detail=body.comment or "marked complete by user")
    else:
        set_status(db, t, new, actor="user", detail=body.comment or "")
    audit(db, "task.status_changed", actor_type="user", project_id=t.project_id, target_type="task", target_id=t.id,
          detail={"status": new, "comment": body.comment})
    db.commit()
    return task_out(db, t)


@router.post("/api/tasks/{task_id}/approve", response_model=TaskOut)
def approve(task_id: str, db: DB, comment: str | None = None) -> TaskOut:
    """Human approval of a task's output. Only allowed when its latest review passed or no review is required."""
    t = _task(db, task_id)
    if t.status not in (TaskStatus.AWAITING_REVIEW, TaskStatus.AWAITING_HUMAN, TaskStatus.CHANGES_REQUESTED):
        raise HTTPException(409, f"Task in status {t.status} cannot be approved")
    if t.review_required:
        last = db.scalars(select(CodeReview).where(CodeReview.task_id == t.id).order_by(CodeReview.created_at.desc())).first()
        if last is None or last.result != "passed":
            raise HTTPException(409, "Quality gates have not passed for this task")
    from app.agents.orchestrator import complete_task

    cancel_pending_for_task(db, t.id)
    complete_task(db, t.project, t, actor="user", detail=comment or "approved by user")
    audit(db, "task.approved", actor_type="user", project_id=t.project_id, target_type="task", target_id=t.id)
    db.commit()
    return task_out(db, t)


@router.post("/api/tasks/{task_id}/reject", response_model=TaskOut)
def reject(task_id: str, db: DB, comment: str = "") -> TaskOut:
    t = _task(db, task_id)
    if t.status == TaskStatus.IN_PROGRESS:
        raise HTTPException(409, "Task is executing")
    feedback = [*(t.context or {}).get("human_responses", []), {"question": "User rejected the output", "answer": comment}]
    t.context = {**(t.context or {}), "human_responses": feedback}
    cancel_pending_for_task(db, t.id)
    set_status(db, t, TaskStatus.READY if t.assigned_agent_id else TaskStatus.CHANGES_REQUESTED, actor="user",
               detail=f"rejected by user: {comment}")
    audit(db, "task.rejected", actor_type="user", project_id=t.project_id, target_type="task", target_id=t.id, detail={"comment": comment})
    db.commit()
    return task_out(db, t)


@router.post("/api/tasks/{task_id}/run", response_model=ExecutionOut)
def run_now(task_id: str, db: DB) -> AgentExecution:
    t = _task(db, task_id)
    if t.project.status == ProjectStatus.PAUSED:
        raise HTTPException(409, "Project is paused")
    if t.status not in (TaskStatus.READY, TaskStatus.BACKLOG, TaskStatus.BLOCKED, TaskStatus.FAILED, TaskStatus.CHANGES_REQUESTED):
        raise HTTPException(409, f"Task in status {t.status} cannot be started")
    agent = db.get(Agent, t.assigned_agent_id) if t.assigned_agent_id else None
    if agent is None:
        raise HTTPException(400, "Task has no agent assigned")
    if not agent.enabled:
        raise HTTPException(400, f"Agent {agent.name} is disabled")
    ex = engine.run_task_now(db, t, agent)
    db.commit()
    return ex


@router.post("/api/tasks/{task_id}/dependencies", response_model=TaskOut)
def add_dep(task_id: str, body: DependencyAdd, db: DB) -> TaskOut:
    t = _task(db, task_id)
    try:
        add_dependency(db, t, body.depends_on_id)
    except TaskError as exc:
        raise bad_request(exc) from exc
    dep = db.get(Task, body.depends_on_id)
    if t.status == TaskStatus.READY and dep and dep.status != TaskStatus.COMPLETED:
        set_status(db, t, TaskStatus.BACKLOG, actor="user", detail=f"waiting for {dep.key}")
    db.commit()
    return task_out(db, t)


@router.delete("/api/tasks/{task_id}/dependencies/{dep_id}", response_model=TaskOut)
def remove_dep(task_id: str, dep_id: str, db: DB) -> TaskOut:
    t = _task(db, task_id)
    remove_dependency(db, t, dep_id)
    db.commit()
    return task_out(db, t)


@router.get("/api/tasks/{task_id}/history")
def history(task_id: str, db: DB) -> list[dict]:
    _task(db, task_id)
    return [{"id": e.id, "event": e.event, "from_status": e.from_status, "to_status": e.to_status, "actor": e.actor,
             "detail": e.detail, "created_at": e.created_at}
            for e in db.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.created_at))]


@router.get("/api/tasks/{task_id}/executions", response_model=list[ExecutionOut])
def task_executions(task_id: str, db: DB) -> list[AgentExecution]:
    return list(db.scalars(select(AgentExecution).where(AgentExecution.task_id == task_id).order_by(AgentExecution.created_at.desc())))


@router.get("/api/tasks/{task_id}/files")
def task_files(task_id: str, db: DB) -> list[dict]:
    return [{"path": f.path, "operation": f.operation, "version": f.version, "sha256": f.sha256, "created_at": f.created_at,
             "git_commit": f.git_commit}
            for f in db.scalars(select(GeneratedFile).where(GeneratedFile.task_id == task_id).order_by(GeneratedFile.created_at))]


@router.post("/api/executions/{execution_id}/cancel", response_model=ExecutionOut)
def cancel_execution(execution_id: str, db: DB) -> AgentExecution:
    ex = get_or_404(db, AgentExecution, execution_id, "Execution")
    if ex.status not in (ExecutionStatus.QUEUED, ExecutionStatus.RUNNING):
        raise HTTPException(409, f"Execution is {ex.status}")
    engine.cancel_execution(db, ex)
    audit(db, "execution.cancel_requested", actor_type="user", project_id=ex.project_id, target_type="execution", target_id=ex.id)
    db.commit()
    return ex
