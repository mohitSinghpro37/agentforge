from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DB, get_or_404
from app.core.enums import ExecutionStatus, TaskStatus
from app.models.agent import Agent, default_permissions
from app.models.execution import AgentExecution
from app.models.provider import LLMProvider
from app.models.task import Task
from app.schemas import AgentCreate, AgentOut, AgentUpdate, ExecutionOut
from app.services.audit_service import audit

router = APIRouter(prefix="/api/agents", tags=["agents"])


def agent_out(db: Session, a: Agent) -> AgentOut:
    out = AgentOut.model_validate(a)
    if a.provider_id:
        prov = db.get(LLMProvider, a.provider_id)
        out.provider_name = prov.name if prov else None
    cur = db.scalars(select(Task).where(Task.assigned_agent_id == a.id, Task.status == TaskStatus.IN_PROGRESS)).first()
    if cur:
        out.current_task = {"id": cur.id, "key": cur.key, "title": cur.title, "project_id": cur.project_id}
    last = db.scalars(select(AgentExecution).where(AgentExecution.agent_id == a.id).order_by(AgentExecution.created_at.desc())).first()
    if last:
        out.last_execution = {"id": last.id, "status": last.status, "created_at": last.created_at.isoformat(), "error": last.error}
    rows = db.execute(select(AgentExecution.status, func.count()).where(AgentExecution.agent_id == a.id).group_by(AgentExecution.status)).all()
    out.stats = {s: c for s, c in rows}
    return out


@router.get("", response_model=list[AgentOut])
def list_agents(db: DB, project_id: str | None = None, include_project_scoped: bool = True) -> list[AgentOut]:
    q = select(Agent).order_by(Agent.is_builtin.desc(), Agent.name)
    if project_id:
        q = q.where((Agent.project_id.is_(None)) | (Agent.project_id == project_id))
    elif not include_project_scoped:
        q = q.where(Agent.project_id.is_(None))
    return [agent_out(db, a) for a in db.scalars(q)]


def _unique_slug(db: Session, base: str, project_id: str | None) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", base.lower()).strip("_")[:60] or "agent"
    slug, i = base, 2
    while db.scalars(select(Agent).where(Agent.slug == slug, Agent.project_id.is_(project_id) if project_id is None else Agent.project_id == project_id)).first():
        slug, i = f"{base}_{i}", i + 1
    return slug


@router.post("", response_model=AgentOut, status_code=201)
def create_agent(body: AgentCreate, db: DB) -> AgentOut:
    data = body.model_dump()
    data["slug"] = _unique_slug(db, data.get("slug") or data["name"], data.get("project_id"))
    data["permissions"] = {**{k: False for k in default_permissions()}, "read_files": True, **(data.get("permissions") or {})}
    if data.get("provider_id") and db.get(LLMProvider, data["provider_id"]) is None:
        raise HTTPException(400, "Unknown provider")
    a = Agent(**data, is_builtin=False)
    db.add(a)
    db.flush()
    audit(db, "agent.created", actor_type="user", project_id=a.project_id, target_type="agent", target_id=a.id, detail={"name": a.name})
    db.commit()
    return agent_out(db, a)


@router.get("/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, db: DB) -> AgentOut:
    return agent_out(db, get_or_404(db, Agent, agent_id, "Agent"))


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: str, body: AgentUpdate, db: DB) -> AgentOut:
    a = get_or_404(db, Agent, agent_id, "Agent")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("provider_id") and db.get(LLMProvider, changes["provider_id"]) is None:
        raise HTTPException(400, "Unknown provider")
    if changes.get("reports_to_id") == a.id:
        raise HTTPException(400, "An agent cannot report to itself")
    for k, v in changes.items():
        setattr(a, k, v)
    audit(db, "agent.updated", actor_type="user", project_id=a.project_id, target_type="agent", target_id=a.id,
          detail={k: v for k, v in changes.items() if k != "system_prompt"})
    db.commit()
    return agent_out(db, a)


@router.post("/{agent_id}/enable", response_model=AgentOut)
def enable(agent_id: str, db: DB) -> AgentOut:
    return update_agent(agent_id, AgentUpdate(enabled=True), db)


@router.post("/{agent_id}/disable", response_model=AgentOut)
def disable(agent_id: str, db: DB) -> AgentOut:
    return update_agent(agent_id, AgentUpdate(enabled=False), db)


@router.post("/{agent_id}/clone", response_model=AgentOut, status_code=201)
def clone(agent_id: str, db: DB, project_id: str | None = None) -> AgentOut:
    a = get_or_404(db, Agent, agent_id, "Agent")
    pid = project_id if project_id is not None else a.project_id
    c = Agent(
        slug=_unique_slug(db, f"{a.slug}_copy", pid), name=f"{a.name} (copy)", description=a.description, role=a.role,
        system_prompt=a.system_prompt, responsibilities=list(a.responsibilities), skills=list(a.skills), tools=list(a.tools),
        task_types=list(a.task_types), permissions=dict(a.permissions), provider_id=a.provider_id, model_name=a.model_name,
        temperature=a.temperature, max_tokens=a.max_tokens, enabled=True, is_builtin=False, project_id=pid,
        reports_to_id=a.reports_to_id,
    )
    db.add(c)
    db.flush()
    audit(db, "agent.cloned", actor_type="user", project_id=pid, target_type="agent", target_id=c.id, detail={"from": a.id})
    db.commit()
    return agent_out(db, c)


@router.delete("/{agent_id}", status_code=204)
def delete_agent(agent_id: str, db: DB) -> None:
    a = get_or_404(db, Agent, agent_id, "Agent")
    if a.is_builtin:
        raise HTTPException(409, "Built-in agents cannot be deleted; disable them instead")
    running = db.scalar(select(func.count()).select_from(AgentExecution).where(
        AgentExecution.agent_id == a.id, AgentExecution.status.in_([ExecutionStatus.QUEUED, ExecutionStatus.RUNNING])))
    if running:
        raise HTTPException(409, "Agent has running executions")
    audit(db, "agent.deleted", actor_type="user", project_id=a.project_id, target_type="agent", target_id=a.id, detail={"name": a.name})
    db.delete(a)
    db.commit()


@router.get("/{agent_id}/executions", response_model=list[ExecutionOut])
def executions(agent_id: str, db: DB, limit: int = 50) -> list[AgentExecution]:
    return list(db.scalars(select(AgentExecution).where(AgentExecution.agent_id == agent_id)
                           .order_by(AgentExecution.created_at.desc()).limit(min(limit, 500))))


@router.delete("/{agent_id}/memory", response_model=AgentOut)
def clear_memory(agent_id: str, db: DB) -> AgentOut:
    a = get_or_404(db, Agent, agent_id, "Agent")
    a.memory = []
    db.commit()
    return agent_out(db, a)
