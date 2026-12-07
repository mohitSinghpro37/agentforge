from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DB, bad_request, project_or_404
from app.core.enums import ProjectStatus, UserActionStatus
from app.execution.workspace_manager import PathViolation, WorkspaceError
from app.models.agent import Agent, AgentAssignment, AgentConfiguration
from app.models.project import Project, ProjectVersion
from app.models.task import Epic
from app.models.user_action import AuditLog, UserAction
from app.schemas import AgentProjectConfig, EpicOut, ProjectCreate, ProjectOut, ProjectUpdate
from app.services import project_service
from app.services.audit_service import audit
from app.services.task_service import project_progress, task_stats
from app.workflows.requirement_workflow import WorkflowError, start_analysis

router = APIRouter(prefix="/api/projects", tags=["projects"])


def project_out(db: Session, p: Project) -> ProjectOut:
    out = ProjectOut.model_validate(p)
    out.progress = project_progress(db, p.id)
    out.task_stats = task_stats(db, p.id)
    out.pending_actions = db.scalar(select(func.count()).select_from(UserAction).where(
        UserAction.project_id == p.id, UserAction.status == UserActionStatus.PENDING)) or 0
    return out


@router.get("", response_model=list[ProjectOut])
def list_projects(db: DB, status: str | None = None) -> list[ProjectOut]:
    q = select(Project).order_by(Project.created_at.desc())
    if status:
        q = q.where(Project.status == status)
    return [project_out(db, p) for p in db.scalars(q)]


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, db: DB) -> ProjectOut:
    try:
        p = project_service.create_project(
            db, name=body.name, description=body.description, tech_stack=body.tech_stack.model_dump(),
            workspace_path=body.workspace_path, existing_repository=body.existing_repository,
            agent_ids=body.agent_ids, settings=body.settings, agent_overrides=[o.model_dump() for o in body.agent_overrides],
        )
    except (project_service.ProjectError, PathViolation, WorkspaceError) as exc:
        raise bad_request(exc) from exc
    db.commit()
    return project_out(db, p)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, db: DB) -> ProjectOut:
    return project_out(db, project_or_404(db, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectUpdate, db: DB) -> ProjectOut:
    p = project_or_404(db, project_id)
    changes = body.model_dump(exclude_unset=True)
    if body.tech_stack is not None:
        changes["tech_stack"] = body.tech_stack.model_dump()
    project_service.update_project(db, p, changes)
    db.commit()
    return project_out(db, p)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, db: DB) -> None:
    p = project_or_404(db, project_id)
    if p.status == ProjectStatus.IN_PROGRESS:
        raise HTTPException(409, "Pause the project before deleting it")
    audit(db, "project.deleted", actor_type="user", target_type="project", target_id=p.id, detail={"name": p.name})
    db.delete(p)
    db.commit()  # workspace files on disk are intentionally kept


@router.post("/{project_id}/start", response_model=ProjectOut)
def start_project(project_id: str, db: DB) -> ProjectOut:
    """Starts requirement analysis for the uploaded documents."""
    p = project_or_404(db, project_id)
    if p.status not in (ProjectStatus.DRAFT, ProjectStatus.FAILED):
        raise HTTPException(409, f"Project is already {p.status}")
    try:
        start_analysis(db, p)
    except WorkflowError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return project_out(db, p)


@router.post("/{project_id}/pause", response_model=ProjectOut)
def pause(project_id: str, db: DB) -> ProjectOut:
    p = project_or_404(db, project_id)
    try:
        project_service.pause_project(db, p)
    except project_service.ProjectError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return project_out(db, p)


@router.post("/{project_id}/resume", response_model=ProjectOut)
def resume(project_id: str, db: DB) -> ProjectOut:
    p = project_or_404(db, project_id)
    try:
        project_service.resume_project(db, p)
    except project_service.ProjectError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return project_out(db, p)


@router.post("/{project_id}/restart-failed")
def restart_failed(project_id: str, db: DB) -> dict[str, int]:
    p = project_or_404(db, project_id)
    n = project_service.restart_failed(db, p)
    audit(db, "project.restart_failed", actor_type="user", project_id=p.id, detail={"tasks": n})
    db.commit()
    return {"restarted": n}


@router.get("/{project_id}/epics", response_model=list[EpicOut])
def epics(project_id: str, db: DB) -> list[Epic]:
    return list(db.scalars(select(Epic).where(Epic.project_id == project_id).order_by(Epic.order_index)))


@router.get("/{project_id}/versions")
def versions(project_id: str, db: DB) -> list[dict]:
    return [{"version": v.version, "note": v.note, "snapshot": v.snapshot, "created_at": v.created_at}
            for v in db.scalars(select(ProjectVersion).where(ProjectVersion.project_id == project_id).order_by(ProjectVersion.version.desc()))]


@router.get("/{project_id}/audit")
def audit_log(project_id: str, db: DB, limit: int = 200) -> list[dict]:
    rows = db.scalars(select(AuditLog).where(AuditLog.project_id == project_id).order_by(AuditLog.created_at.desc()).limit(min(limit, 1000)))
    return [{"id": r.id, "actor_type": r.actor_type, "actor_id": r.actor_id, "action": r.action, "target_type": r.target_type,
             "target_id": r.target_id, "detail": r.detail, "created_at": r.created_at} for r in rows]


# ---- project agents ------------------------------------------------------------------
@router.get("/{project_id}/agents")
def project_agents(project_id: str, db: DB) -> list[dict]:
    project_or_404(db, project_id)
    assigned = {a.agent_id for a in db.scalars(select(AgentAssignment).where(AgentAssignment.project_id == project_id))}
    overrides = {c.agent_id: c for c in db.scalars(select(AgentConfiguration).where(AgentConfiguration.project_id == project_id))}
    out = []
    for a in db.scalars(select(Agent).where((Agent.project_id.is_(None)) | (Agent.project_id == project_id)).order_by(Agent.name)):
        o = overrides.get(a.id)
        out.append({"agent_id": a.id, "slug": a.slug, "name": a.name, "role": a.role, "enabled": a.enabled,
                    "assigned": a.id in assigned or a.project_id == project_id, "project_scoped": a.project_id is not None,
                    "override": None if o is None else {"provider_id": o.provider_id, "model_name": o.model_name,
                                                         "temperature": o.temperature, "max_tokens": o.max_tokens,
                                                         "system_prompt_append": o.system_prompt_append}})
    return out


@router.put("/{project_id}/agents/{agent_id}")
def assign_agent(project_id: str, agent_id: str, db: DB) -> dict[str, str]:
    project_or_404(db, project_id)
    if db.get(Agent, agent_id) is None:
        raise HTTPException(404, "Agent not found")
    if not db.scalars(select(AgentAssignment).where(AgentAssignment.project_id == project_id, AgentAssignment.agent_id == agent_id)).first():
        db.add(AgentAssignment(project_id=project_id, agent_id=agent_id))
        audit(db, "agent.assigned", actor_type="user", project_id=project_id, target_type="agent", target_id=agent_id)
    db.commit()
    return {"status": "assigned"}


@router.delete("/{project_id}/agents/{agent_id}")
def unassign_agent(project_id: str, agent_id: str, db: DB) -> dict[str, str]:
    row = db.scalars(select(AgentAssignment).where(AgentAssignment.project_id == project_id, AgentAssignment.agent_id == agent_id)).first()
    if row:
        db.delete(row)
        audit(db, "agent.unassigned", actor_type="user", project_id=project_id, target_type="agent", target_id=agent_id)
    db.commit()
    return {"status": "unassigned"}


@router.put("/{project_id}/agents/{agent_id}/config")
def configure_agent_for_project(project_id: str, agent_id: str, body: AgentProjectConfig, db: DB) -> dict[str, str]:
    project_or_404(db, project_id)
    if db.get(Agent, agent_id) is None:
        raise HTTPException(404, "Agent not found")
    row = db.scalars(select(AgentConfiguration).where(AgentConfiguration.project_id == project_id,
                                                      AgentConfiguration.agent_id == agent_id)).first()
    if row is None:
        row = AgentConfiguration(project_id=project_id, agent_id=agent_id)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    audit(db, "agent.project_config_updated", actor_type="user", project_id=project_id, target_type="agent", target_id=agent_id,
          detail=body.model_dump())
    db.commit()
    return {"status": "saved"}
