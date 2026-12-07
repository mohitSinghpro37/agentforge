"""Builds the context JSON given to an agent for a task."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import memory
from app.agents.communication import inbox, project_agents
from app.core.enums import RequirementVersionStatus
from app.execution.workspace_manager import Workspace, WorkspaceError
from app.models.agent import Agent
from app.models.execution import ArchitectureDecision, GeneratedFile
from app.models.project import Project
from app.models.requirement import RequirementDocument, RequirementVersion
from app.models.task import Task
from app.services.task_service import dependencies_of

MAX_DOC_CHARS = 120_000


def approved_requirements(db: Session, project_id: str) -> RequirementVersion | None:
    return db.scalars(
        select(RequirementVersion).where(RequirementVersion.project_id == project_id,
                                         RequirementVersion.status == RequirementVersionStatus.APPROVED)
        .order_by(RequirementVersion.version_number.desc())
    ).first()


def project_summary(project: Project) -> dict[str, Any]:
    return {"id": project.id, "name": project.name, "description": project.description,
            "tech_stack": project.tech_stack, "existing_repository": project.existing_repository}


def task_summary(task: Task) -> dict[str, Any]:
    return {"key": task.key, "title": task.title, "description": task.description, "task_type": task.task_type,
            "priority": task.priority, "acceptance_criteria": task.acceptance_criteria,
            "expected_output": task.expected_output, "context": task.context or {}}


def documents_context(db: Session, project_id: str, doc_ids: list[str] | None = None) -> tuple[list[dict[str, Any]], bool]:
    q = select(RequirementDocument).where(RequirementDocument.project_id == project_id)
    if doc_ids:
        q = q.where(RequirementDocument.id.in_(doc_ids))
    docs, total, truncated = [], 0, False
    for d in db.scalars(q.order_by(RequirementDocument.created_at)):
        text = d.extracted_text or ""
        room = MAX_DOC_CHARS - total
        if room <= 0:
            truncated = True
            break
        if len(text) > room:
            text, truncated = text[:room], True
        total += len(text)
        docs.append({"id": d.id, "filename": d.filename, "text": text})
    return docs, truncated


def build_context(db: Session, project: Project, task: Task | None, agent: Agent, kind: str) -> dict[str, Any]:
    ws = Workspace(project.workspace_path)
    ctx: dict[str, Any] = {
        "project": project_summary(project),
        "agent": {"slug": agent.slug, "name": agent.name, "role": agent.role},
        "agents": [{"slug": a.slug, "name": a.name, "role": a.role, "task_types": a.task_types}
                   for a in project_agents(db, project.id)],
        "memory": memory.recall(agent, project.id),
    }
    try:
        ctx["files"] = ws.list_paths()[:400]
    except (OSError, WorkspaceError):
        ctx["files"] = []
    if task is not None:
        ctx["task"] = task_summary(task)
        deps = dependencies_of(db, task.id)
        ctx["dependency_outputs"] = [
            {"key": d.key, "title": d.title, "status": d.status, "output": (d.actual_output or "")[:2000],
             "files": sorted({f.path for f in db.scalars(select(GeneratedFile).where(GeneratedFile.task_id == d.id))})[:50]}
            for d in deps
        ]
    if kind in ("requirement_analysis", "requirement_change"):
        doc_ids = (task.context or {}).get("document_ids") if task else None
        ctx["documents"], truncated = documents_context(db, project.id, doc_ids)
        if truncated:
            ctx["documents_truncated"] = f"Documents were truncated to {MAX_DOC_CHARS} characters in total."
        if kind == "requirement_change":
            prev = approved_requirements(db, project.id)
            ctx["previous_requirements"] = memory.compact_analysis(prev.analysis if prev else None)
    else:
        req = approved_requirements(db, project.id)
        ctx["requirements"] = memory.compact_analysis(req.analysis if req else None)
    if kind in ("replanning",):
        ctx["change_summary"] = (task.context or {}).get("change_summary") if task else None
        ctx["existing_tasks"] = [
            {"key": t.key, "title": t.title, "task_type": t.task_type, "status": t.status}
            for t in db.scalars(select(Task).where(Task.project_id == project.id).order_by(Task.key))
        ]
    decisions = db.scalars(select(ArchitectureDecision).where(ArchitectureDecision.project_id == project.id,
                                                              ArchitectureDecision.status.in_(["proposed", "accepted"])))
    ctx["architecture_decisions"] = [{"key": d.key, "title": d.title, "decision": d.decision, "status": d.status} for d in decisions]
    msgs = inbox(db, project.id, agent)
    ctx["messages"] = [{"id": m.id, "from": m.sender_name, "type": m.message_type, "content": m.content[:3000]} for m in msgs]
    if kind == "fix" and task is not None:
        files_content = {}
        for f in (task.context or {}).get("files", [])[:15]:
            try:
                files_content[f] = ws.read_text(f, max_bytes=100_000)
            except (WorkspaceError, OSError):
                continue
        ctx["files_content"] = files_content
    return ctx


def mark_inbox_read(db: Session, project_id: str, agent: Agent, message_ids: list[str]) -> None:
    for m in inbox(db, project_id, agent, limit=100):
        if m.id in message_ids and m.recipient_agent_id == agent.id:
            m.read = True
