"""Project creation, configuration, lifecycle control and documents."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import ExecutionStatus, ProjectStatus, TaskStatus
from app.core.events import event_bus
from app.documents.parser import DocumentError, extract_text
from app.execution import git_manager
from app.execution.engine import engine
from app.execution.workspace_manager import Workspace, validate_workspace_root
from app.models.agent import Agent, AgentAssignment, AgentConfiguration
from app.models.execution import AgentExecution
from app.models.project import AppSetting, Project, ProjectVersion, default_project_settings
from app.models.requirement import RequirementDocument
from app.models.task import Task
from app.services.audit_service import audit
from app.services.task_service import set_status


class ProjectError(Exception):
    pass


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "project"


def snapshot(db: Session, project: Project, note: str) -> None:
    last = db.scalar(select(func.max(ProjectVersion.version)).where(ProjectVersion.project_id == project.id)) or 0
    db.add(ProjectVersion(project_id=project.id, version=last + 1, note=note, snapshot={
        "name": project.name, "description": project.description, "tech_stack": project.tech_stack,
        "settings": project.settings, "workspace_path": project.workspace_path, "status": project.status,
    }))


def _stored_default_settings(db: Session) -> dict[str, Any]:
    """User-defined defaults for new projects (Settings screen), restricted to known keys."""
    row = db.get(AppSetting, "default_project_settings")
    known = default_project_settings()
    if row is None or not isinstance(row.value, dict):
        return {}
    return {k: v for k, v in row.value.items() if k in known and isinstance(v, type(known[k]))}


def create_project(
    db: Session,
    *,
    name: str,
    description: str,
    tech_stack: dict[str, Any],
    workspace_path: str | None,
    existing_repository: bool,
    agent_ids: list[str] | None,
    settings: dict[str, Any] | None,
    agent_overrides: list[dict[str, Any]] | None = None,
    is_sample: bool = False,
) -> Project:
    app_settings = get_settings()
    if workspace_path:
        root = validate_workspace_root(workspace_path, must_exist=existing_repository)
        if not existing_repository and root.exists() and any(root.iterdir()):
            raise ProjectError(f"Directory {root} is not empty; tick 'existing repository' to work on existing code")
    else:
        root = app_settings.resolved_workspaces_root / f"{_slugify(name)}-{uuid.uuid4().hex[:6]}"
    root.mkdir(parents=True, exist_ok=True)
    project = Project(
        name=name, description=description, tech_stack=tech_stack, workspace_path=str(root),
        existing_repository=existing_repository,
        settings={**default_project_settings(), **_stored_default_settings(db), **(settings or {})},
        status=ProjectStatus.DRAFT, is_sample=is_sample,
    )
    db.add(project)
    db.flush()
    if project.settings.get("git_enabled", True):
        git_manager.init_repo(root)
    if agent_ids is None:
        agent_ids = [a.id for a in db.scalars(select(Agent).where(Agent.project_id.is_(None), Agent.enabled.is_(True)))]
    for aid in agent_ids:
        if db.get(Agent, aid) is None:
            raise ProjectError(f"Unknown agent {aid}")
        db.add(AgentAssignment(project_id=project.id, agent_id=aid))
    for o in agent_overrides or []:
        db.add(AgentConfiguration(project_id=project.id, agent_id=o["agent_id"], provider_id=o.get("provider_id"),
                                  model_name=o.get("model_name"), temperature=o.get("temperature"),
                                  max_tokens=o.get("max_tokens"), system_prompt_append=o.get("system_prompt_append") or ""))
    snapshot(db, project, "created")
    audit(db, "project.created", actor_type="user", project_id=project.id, target_type="project", target_id=project.id,
          detail={"name": name, "tech_stack": tech_stack})
    return project


def update_project(db: Session, project: Project, changes: dict[str, Any]) -> Project:
    for key in ("name", "description", "tech_stack"):
        if changes.get(key) is not None:
            setattr(project, key, changes[key])
    if changes.get("settings") is not None:
        project.settings = {**(project.settings or {}), **changes["settings"]}
    snapshot(db, project, "updated")
    audit(db, "project.updated", actor_type="user", project_id=project.id, target_type="project", target_id=project.id,
          detail={k: v for k, v in changes.items() if v is not None})
    event_bus.publish("project.updated", {"id": project.id, "status": project.status}, project.id)
    return project


def pause_project(db: Session, project: Project) -> None:
    if project.status in (ProjectStatus.COMPLETED, ProjectStatus.CANCELLED):
        raise ProjectError(f"Cannot pause a {project.status} project")
    project.settings = {**(project.settings or {}), "status_before_pause": project.status}
    project.status = ProjectStatus.PAUSED
    for ex in db.scalars(select(AgentExecution).where(AgentExecution.project_id == project.id,
                                                      AgentExecution.status.in_([ExecutionStatus.QUEUED, ExecutionStatus.RUNNING]))):
        engine.cancel_execution(db, ex)
    audit(db, "project.paused", actor_type="user", project_id=project.id, target_type="project", target_id=project.id)
    event_bus.publish("project.updated", {"id": project.id, "status": project.status}, project.id)


def resume_project(db: Session, project: Project) -> None:
    if project.status != ProjectStatus.PAUSED:
        raise ProjectError("Project is not paused")
    project.status = (project.settings or {}).get("status_before_pause") or ProjectStatus.IN_PROGRESS
    project.stall_notified = False
    audit(db, "project.resumed", actor_type="user", project_id=project.id, target_type="project", target_id=project.id)
    event_bus.publish("project.updated", {"id": project.id, "status": project.status}, project.id)


def restart_failed(db: Session, project: Project) -> int:
    n = 0
    for t in db.scalars(select(Task).where(Task.project_id == project.id, Task.status.in_([TaskStatus.FAILED, TaskStatus.BLOCKED]))):
        t.retry_count = 0
        t.context = {**(t.context or {}), "blocked_reason": None}
        set_status(db, t, TaskStatus.READY, actor="user", detail="restarted by user")
        n += 1
    if project.status in (ProjectStatus.FAILED,):
        project.status = ProjectStatus.IN_PROGRESS
    project.stall_notified = False
    return n


def add_document(db: Session, project: Project, filename: str, content_type: str, data: bytes) -> RequirementDocument:
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)[:150] or "document.txt"
    error = None
    try:
        text = extract_text(safe_name, data)
    except DocumentError as exc:
        text, error = "", str(exc)
        if "Unsupported" in error:
            raise
    store_dir = get_settings().uploads_dir / project.id
    store_dir.mkdir(parents=True, exist_ok=True)
    stored = store_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    stored.write_bytes(data)
    doc = RequirementDocument(project_id=project.id, filename=safe_name, content_type=content_type or "",
                              stored_path=str(stored), size_bytes=len(data), extracted_text=text, extraction_error=error)
    db.add(doc)
    audit(db, "document.uploaded", actor_type="user", project_id=project.id, target_type="document", detail={"filename": safe_name})
    return doc


def workspace(project: Project) -> Workspace:
    return Workspace(project.workspace_path)
