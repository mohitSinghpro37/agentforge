"""Human-in-the-loop actions. Approvals are ONLY recorded from user API calls."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import UserActionStatus, UserActionType
from app.core.events import event_bus
from app.models.base import utcnow
from app.models.user_action import Approval, UserAction
from app.services.audit_service import audit


class UserActionError(Exception):
    pass


def action_to_event(a: UserAction) -> dict[str, Any]:
    return {"id": a.id, "title": a.title, "action_type": a.action_type, "status": a.status,
            "priority": a.priority, "task_id": a.task_id}


def create_action(
    db: Session,
    project_id: str,
    action_type: str,
    title: str,
    description: str = "",
    *,
    task_id: str | None = None,
    execution_id: str | None = None,
    agent_id: str | None = None,
    requested_by: str = "system",
    priority: str = "medium",
    payload: dict[str, Any] | None = None,
    options: list[str] | None = None,
    dedupe_key: str | None = None,
) -> UserAction:
    if dedupe_key:
        existing = db.scalars(select(UserAction).where(
            UserAction.project_id == project_id, UserAction.status == UserActionStatus.PENDING,
            UserAction.action_type == action_type)).all()
        for e in existing:
            if (e.payload or {}).get("dedupe_key") == dedupe_key:
                return e
    action = UserAction(
        project_id=project_id, action_type=UserActionType(action_type), title=title[:300], description=description,
        task_id=task_id, execution_id=execution_id, requested_by_agent_id=agent_id, requested_by=requested_by,
        priority=priority if priority in ("critical", "high", "medium", "low") else "medium",
        payload={**(payload or {}), **({"dedupe_key": dedupe_key} if dedupe_key else {})},
        options=options or [],
    )
    db.add(action)
    db.flush()
    event_bus.publish("action.created", action_to_event(action), project_id)
    return action


APPROVAL_TYPES = {
    UserActionType.APPROVAL, UserActionType.REQUIREMENTS_APPROVAL, UserActionType.REQUIREMENT_CHANGE_APPROVAL,
    UserActionType.ARCHITECTURE_APPROVAL, UserActionType.FILE_OVERWRITE, UserActionType.COMMAND_APPROVAL,
    UserActionType.DEPLOYMENT_APPROVAL,
}


def respond(db: Session, action: UserAction, *, decision: str | None, response: str | None, data: dict[str, Any] | None = None) -> UserAction:
    """Record the user's response and hand control back to the workflow."""
    if action.status != UserActionStatus.PENDING:
        raise UserActionError(f"Action is already {action.status}")
    data = data or {}
    if action.action_type in APPROVAL_TYPES:
        if decision not in ("approved", "rejected"):
            raise UserActionError("This action requires decision 'approved' or 'rejected'")
        action.status = UserActionStatus.APPROVED if decision == "approved" else UserActionStatus.REJECTED
        db.add(Approval(project_id=action.project_id, subject_type=action.action_type, subject_id=action.id,
                        decision=decision, decided_by="user", comment=response or ""))
    else:
        if not (response and response.strip()) and decision not in ("approved", "rejected", "done"):
            raise UserActionError("A response is required")
        action.status = UserActionStatus.RESPONDED
    action.response = response
    action.responded_at = utcnow()
    audit(db, f"user_action.{action.status}", actor_type="user", actor_id="user", project_id=action.project_id,
          target_type="user_action", target_id=action.id, detail={"type": action.action_type, "decision": decision})
    db.flush()
    event_bus.publish("action.updated", action_to_event(action), action.project_id)

    from app.workflows import dispatch

    dispatch.handle_user_action(db, action, decision=decision, response=response, data=data)
    return action


def cancel_pending_for_task(db: Session, task_id: str) -> None:
    for a in db.scalars(select(UserAction).where(UserAction.task_id == task_id, UserAction.status == UserActionStatus.PENDING)):
        a.status = UserActionStatus.CANCELLED
