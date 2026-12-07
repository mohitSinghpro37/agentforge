"""Agent messages, executions, logs and architecture decisions."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select

from app.agents.communication import MessagingError, message_to_dict, send_message
from app.api.deps import DB, bad_request, get_or_404, project_or_404
from app.models.execution import AgentExecution, AgentMessage, ArchitectureDecision
from app.models.task import Task
from app.schemas import ExecutionOut, MessageCreate

router = APIRouter(tags=["communication"])


@router.get("/api/messages")
def list_messages(db: DB, project_id: str | None = None, agent_id: str | None = None, task_id: str | None = None,
                  message_type: str | None = None, since: datetime | None = None, until: datetime | None = None,
                  limit: int = 300) -> list[dict]:
    q = select(AgentMessage).order_by(AgentMessage.created_at.desc()).limit(min(limit, 2000))
    if project_id:
        q = q.where(AgentMessage.project_id == project_id)
    if agent_id:
        q = q.where(or_(AgentMessage.sender_agent_id == agent_id, AgentMessage.recipient_agent_id == agent_id))
    if task_id:
        q = q.where(AgentMessage.task_id == task_id)
    if message_type:
        q = q.where(AgentMessage.message_type == message_type)
    if since:
        q = q.where(AgentMessage.created_at >= since)
    if until:
        q = q.where(AgentMessage.created_at <= until)
    tasks: dict[str, str] = {}
    out = []
    for m in db.scalars(q):
        d = message_to_dict(m)
        if m.task_id:
            if m.task_id not in tasks:
                t = db.get(Task, m.task_id)
                tasks[m.task_id] = t.key if t else ""
            d["task_key"] = tasks[m.task_id]
        out.append(d)
    return list(reversed(out))


@router.post("/api/projects/{project_id}/messages", status_code=201)
def post_message(project_id: str, body: MessageCreate, db: DB) -> dict:
    """The user can post into the agent conversation (e.g. guidance to an agent)."""
    p = project_or_404(db, project_id)
    task = db.get(Task, body.task_id) if body.task_id else None
    try:
        m = send_message(db, p, sender=None, sender_type="user", to=body.to, message_type=body.message_type,
                         content=body.content, task=task)
    except MessagingError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return message_to_dict(m)


@router.get("/api/executions", response_model=list[ExecutionOut])
def list_executions(db: DB, project_id: str | None = None, agent_id: str | None = None, status: str | None = None,
                    q: str | None = None, limit: int = 100) -> list[AgentExecution]:
    query = select(AgentExecution).order_by(AgentExecution.created_at.desc()).limit(min(limit, 1000))
    if project_id:
        query = query.where(AgentExecution.project_id == project_id)
    if agent_id:
        query = query.where(AgentExecution.agent_id == agent_id)
    if status:
        query = query.where(AgentExecution.status == status)
    rows = list(db.scalars(query))
    if q:
        needle = q.lower()
        rows = [r for r in rows if needle in (r.error or "").lower() or needle in (r.agent_name or "").lower()
                or any(needle in str(log.get("message", "")).lower() for log in r.logs or [])]
    return rows


@router.get("/api/executions/{execution_id}", response_model=ExecutionOut)
def get_execution(execution_id: str, db: DB) -> AgentExecution:
    return get_or_404(db, AgentExecution, execution_id, "Execution")


@router.get("/api/logs")
def search_logs(db: DB, project_id: str | None = None, q: str | None = None, level: str | None = None, limit: int = 500) -> list[dict]:
    """Flattened, searchable execution log lines."""
    query = select(AgentExecution).order_by(AgentExecution.created_at.desc()).limit(300)
    if project_id:
        query = query.where(AgentExecution.project_id == project_id)
    out = []
    for ex in db.scalars(query):
        for line in ex.logs or []:
            if level and line.get("level") != level:
                continue
            if q and q.lower() not in str(line.get("message", "")).lower() and q.lower() not in ex.agent_name.lower():
                continue
            out.append({**line, "execution_id": ex.id, "agent_name": ex.agent_name, "task_id": ex.task_id, "project_id": ex.project_id})
    out.sort(key=lambda x: x.get("ts", ""), reverse=True)
    return out[: min(limit, 5000)]


@router.get("/api/projects/{project_id}/decisions")
def decisions(project_id: str, db: DB) -> list[dict]:
    return [{"id": d.id, "key": d.key, "title": d.title, "context": d.context, "decision": d.decision, "consequences": d.consequences,
             "status": d.status, "agent_id": d.agent_id, "task_id": d.task_id, "created_at": d.created_at}
            for d in db.scalars(select(ArchitectureDecision).where(ArchitectureDecision.project_id == project_id).order_by(ArchitectureDecision.key))]


@router.patch("/api/decisions/{decision_id}")
def update_decision(decision_id: str, status: str, db: DB) -> dict:
    if status not in ("proposed", "accepted", "rejected", "superseded"):
        raise HTTPException(422, "Invalid status")
    d = get_or_404(db, ArchitectureDecision, decision_id, "Decision")
    d.status = status
    db.commit()
    return {"id": d.id, "status": d.status}
