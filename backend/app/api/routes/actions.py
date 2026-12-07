from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DB, get_or_404
from app.core.enums import UserActionStatus
from app.models.project import Project
from app.models.task import Task
from app.models.user_action import UserAction
from app.schemas import ActionResponse, UserActionOut
from app.services.user_action_service import UserActionError, respond
from app.workflows.requirement_workflow import WorkflowError

router = APIRouter(prefix="/api/actions", tags=["user actions"])
_PRIO = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def action_out(db, a: UserAction) -> UserActionOut:  # type: ignore[no-untyped-def]
    out = UserActionOut.model_validate(a)
    p = db.get(Project, a.project_id)
    out.project_name = p.name if p else None
    if a.task_id:
        t = db.get(Task, a.task_id)
        out.task_key = t.key if t else None
    return out


@router.get("", response_model=list[UserActionOut])
def list_actions(db: DB, status: str | None = "pending", project_id: str | None = None, action_type: str | None = None) -> list[UserActionOut]:
    q = select(UserAction)
    if status and status != "all":
        q = q.where(UserAction.status == status)
    if project_id:
        q = q.where(UserAction.project_id == project_id)
    if action_type:
        q = q.where(UserAction.action_type == action_type)
    rows = sorted(db.scalars(q).all(), key=lambda a: (a.status != UserActionStatus.PENDING, _PRIO.get(a.priority, 2), a.created_at))
    return [action_out(db, a) for a in rows[:500]]


@router.get("/{action_id}", response_model=UserActionOut)
def get_action(action_id: str, db: DB) -> UserActionOut:
    return action_out(db, get_or_404(db, UserAction, action_id, "Action"))


def _respond(action_id: str, body: ActionResponse, db) -> UserActionOut:  # type: ignore[no-untyped-def]
    a = get_or_404(db, UserAction, action_id, "Action")
    try:
        respond(db, a, decision=body.decision, response=body.response, data=body.data)
    except (UserActionError, WorkflowError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return action_out(db, a)


@router.post("/{action_id}/respond", response_model=UserActionOut)
def submit_response(action_id: str, body: ActionResponse, db: DB) -> UserActionOut:
    return _respond(action_id, body, db)


@router.post("/{action_id}/approve", response_model=UserActionOut)
def approve(action_id: str, db: DB, body: ActionResponse | None = None) -> UserActionOut:
    body = body or ActionResponse()
    body.decision = "approved"
    return _respond(action_id, body, db)


@router.post("/{action_id}/reject", response_model=UserActionOut)
def reject(action_id: str, db: DB, body: ActionResponse | None = None) -> UserActionOut:
    body = body or ActionResponse()
    body.decision = "rejected"
    return _respond(action_id, body, db)
