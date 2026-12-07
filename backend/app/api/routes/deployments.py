from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DB, get_or_404, project_or_404
from app.core.enums import DeploymentStatus, UserActionStatus, UserActionType
from app.models.review import Deployment
from app.models.user_action import UserAction
from app.services.user_action_service import create_action

router = APIRouter(tags=["deployments"])


def dep_dict(d: Deployment) -> dict:
    return {"id": d.id, "project_id": d.project_id, "task_id": d.task_id, "target": d.target, "status": d.status,
            "config_files": d.config_files, "environment_requirements": d.environment_requirements, "readiness": d.readiness,
            "logs": d.logs, "result": d.result, "approved_by": d.approved_by, "approved_at": d.approved_at,
            "duration_seconds": d.duration_seconds, "created_at": d.created_at, "updated_at": d.updated_at}


@router.get("/api/projects/{project_id}/deployments")
def list_deployments(project_id: str, db: DB) -> list[dict]:
    project_or_404(db, project_id)
    return [dep_dict(d) for d in db.scalars(select(Deployment).where(Deployment.project_id == project_id).order_by(Deployment.created_at.desc()))]


@router.get("/api/deployments/{deployment_id}")
def get_deployment(deployment_id: str, db: DB) -> dict:
    return dep_dict(get_or_404(db, Deployment, deployment_id, "Deployment"))


@router.post("/api/deployments/{deployment_id}/request-approval")
def request_again(deployment_id: str, db: DB) -> dict:
    """Re-request approval for a failed deployment (execution always goes through a user approval)."""
    d = get_or_404(db, Deployment, deployment_id, "Deployment")
    if d.status not in (DeploymentStatus.FAILED, DeploymentStatus.REJECTED):
        raise HTTPException(409, f"Deployment is {d.status}")
    pending = db.scalars(select(UserAction).where(UserAction.project_id == d.project_id, UserAction.status == UserActionStatus.PENDING,
                                                  UserAction.action_type == UserActionType.DEPLOYMENT_APPROVAL)).all()
    if any((a.payload or {}).get("deployment_id") == d.id for a in pending):
        raise HTTPException(409, "Approval already pending")
    d.status = DeploymentStatus.AWAITING_APPROVAL
    a = create_action(db, d.project_id, UserActionType.DEPLOYMENT_APPROVAL, "Approve deployment retry",
                      f"Re-run the {d.target} deployment.", task_id=d.task_id, priority="high",
                      payload={"deployment_id": d.id}, options=["docker_compose", "local"])
    db.commit()
    return {"action_id": a.id}
