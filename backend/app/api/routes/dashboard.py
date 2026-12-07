from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import case, func, select

from app.api.deps import DB
from app.core.enums import ExecutionStatus, ProjectStatus, TaskStatus, UserActionStatus
from app.models.agent import Agent
from app.models.base import utcnow
from app.models.execution import AgentExecution, UsageRecord
from app.models.project import Project
from app.models.task import Task
from app.models.user_action import AuditLog, UserAction
from app.services.task_service import project_progress, task_stats

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

_ACTIVE = [ProjectStatus.ANALYZING, ProjectStatus.AWAITING_APPROVAL, ProjectStatus.PLANNING, ProjectStatus.IN_PROGRESS,
           ProjectStatus.AWAITING_DEPLOYMENT_APPROVAL, ProjectStatus.PAUSED]


@router.get("")
def dashboard(db: DB) -> dict:
    projects = db.scalars(select(Project)).all()
    by_status: dict[str, int] = {}
    for p in projects:
        by_status[p.status] = by_status.get(p.status, 0) + 1
    agents = db.scalars(select(Agent)).all()
    active_agent_ids = set(db.scalars(select(AgentExecution.agent_id).where(
        AgentExecution.status.in_([ExecutionStatus.QUEUED, ExecutionStatus.RUNNING]))))
    pending = db.scalars(select(UserAction).where(UserAction.status == UserActionStatus.PENDING)).all()
    stats = task_stats(db)
    usage = db.execute(select(
        func.coalesce(func.sum(UsageRecord.input_tokens), 0), func.coalesce(func.sum(UsageRecord.output_tokens), 0),
        func.sum(UsageRecord.cost), func.count(), func.sum(case((UsageRecord.usage_reported.is_(True), 1), else_=0)),
    )).one()
    cost_rows = db.execute(select(UsageRecord.cost_is_estimate, func.count()).where(UsageRecord.cost.is_not(None)).group_by(UsageRecord.cost_is_estimate)).all()
    unpriced = db.scalar(select(func.count()).select_from(UsageRecord).where(UsageRecord.cost.is_(None))) or 0
    since = utcnow() - timedelta(days=14)
    daily: dict[str, dict[str, float]] = {}
    for r in db.scalars(select(UsageRecord).where(UsageRecord.created_at >= since)):
        day = r.created_at.date().isoformat()
        d = daily.setdefault(day, {"tokens": 0, "cost": 0.0})
        d["tokens"] += r.input_tokens + r.output_tokens
        d["cost"] += r.cost or 0
    by_model = db.execute(select(UsageRecord.provider_type, UsageRecord.model_name,
                                 func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens), func.sum(UsageRecord.cost))
                          .group_by(UsageRecord.provider_type, UsageRecord.model_name)).all()
    recent_exec = db.scalars(select(AgentExecution).order_by(AgentExecution.created_at.desc()).limit(15)).all()
    recent_audit = db.scalars(select(AuditLog).where(AuditLog.project_id.is_not(None)).order_by(AuditLog.created_at.desc()).limit(15)).all()
    names = {p.id: p.name for p in projects}
    return {
        "projects": {
            "total": len(projects),
            "active": sum(by_status.get(s, 0) for s in _ACTIVE),
            "completed": by_status.get(ProjectStatus.COMPLETED, 0),
            "failed": by_status.get(ProjectStatus.FAILED, 0),
            "by_status": by_status,
        },
        "agents": {"total": len(agents), "enabled": sum(a.enabled for a in agents), "active": len(active_agent_ids)},
        "tasks": {
            "by_status": stats,
            "in_progress": stats.get(TaskStatus.IN_PROGRESS, 0),
            "awaiting_review": stats.get(TaskStatus.AWAITING_REVIEW, 0),
            "assigned_to_user": db.scalar(select(func.count()).select_from(Task).where(
                Task.assigned_to_user.is_(True), Task.status.notin_([TaskStatus.COMPLETED, TaskStatus.CANCELLED]))) or 0,
        },
        "actions": {"pending": len(pending), "approvals": sum(1 for a in pending if "approval" in a.action_type or a.action_type == "file_overwrite")},
        "usage": {
            "input_tokens": usage[0], "output_tokens": usage[1], "calls": usage[3],
            "calls_without_reported_usage": (usage[3] or 0) - (usage[4] or 0),
            "estimated_cost": round(usage[2], 4) if usage[2] is not None else None,
            "cost_note": ("Costs are estimates from configured per-model prices; "
                          f"{unpriced} call(s) had no price configured or no usage data and are excluded.") if usage[3] else None,
            "priced_calls": sum(c for _, c in cost_rows),
            "daily": [{"date": k, **v} for k, v in sorted(daily.items())],
            "by_model": [{"provider": p, "model": m, "tokens": t or 0, "cost": c} for p, m, t, c in by_model],
        },
        "active_projects": [
            {"id": p.id, "name": p.name, "status": p.status, "phase": p.phase, "progress": project_progress(db, p.id),
             "task_stats": task_stats(db, p.id)}
            for p in projects if p.status in _ACTIVE
        ],
        "recent_executions": [
            {"id": e.id, "agent_name": e.agent_name, "status": e.status, "project_id": e.project_id,
             "project_name": names.get(e.project_id), "task_id": e.task_id, "created_at": e.created_at, "error": e.error}
            for e in recent_exec
        ],
        "recent_updates": [
            {"id": a.id, "action": a.action, "actor_type": a.actor_type, "actor_id": a.actor_id, "project_id": a.project_id,
             "project_name": names.get(a.project_id or ""), "created_at": a.created_at}
            for a in recent_audit
        ],
    }
