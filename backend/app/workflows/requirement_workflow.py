"""Requirement analysis, versioning, change impact and approval."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.communication import project_agents
from app.agents.context import approved_requirements
from app.core.enums import (
    ProjectPhase,
    ProjectStatus,
    RequirementVersionStatus,
    TaskStatus,
    TaskType,
    UserActionType,
)
from app.core.events import event_bus
from app.models.base import utcnow
from app.models.execution import AgentExecution
from app.models.project import Project
from app.models.requirement import Requirement, RequirementDocument, RequirementVersion
from app.models.task import Task
from app.services.audit_service import audit
from app.services.task_service import create_task
from app.services.user_action_service import create_action


class WorkflowError(Exception):
    pass


CATEGORY_KEYS = {
    "functional_requirements": ("functional", "FR"),
    "non_functional_requirements": ("non_functional", "NFR"),
    "business_rules": ("business_rule", "BR"),
    "integrations": ("integration", "INT"),
    "security_requirements": ("security", "SEC"),
    "user_roles": ("user_role", "ROLE"),
    "data_entities": ("data_entity", "ENT"),
    "frontend_requirements": ("frontend", "FE"),
    "backend_requirements": ("backend", "BE"),
    "technical_requirements": ("technical", "TECH"),
    "assumptions": ("assumption", "ASM"),
    "dependencies": ("dependency", "DEP"),
    "acceptance_criteria": ("acceptance_criterion", "AC"),
}
LIST_KEYS = list(CATEGORY_KEYS) + ["open_questions"]


def _agent_for(db: Session, project_id: str, *roles: str):  # type: ignore[no-untyped-def]
    agents = project_agents(db, project_id)
    for role in roles:
        for a in agents:
            if a.slug == role or a.role == role:
                return a
    return None


def start_analysis(db: Session, project: Project, *, document_ids: list[str] | None = None, change: bool = False,
                   feedback: str | None = None, actor: str = "user") -> Task:
    docs = db.scalars(select(RequirementDocument).where(RequirementDocument.project_id == project.id)).all()
    if not docs:
        raise WorkflowError("Upload at least one requirement document first")
    usable = [d for d in docs if d.extracted_text.strip()]
    if not usable:
        raise WorkflowError("None of the uploaded documents contain extractable text")
    agent = _agent_for(db, project.id, "requirement_analyst", "business_analyst")
    if agent is None:
        raise WorkflowError("Assign the Requirement Analysis Agent (or Business Analyst) to this project first")
    if change and approved_requirements(db, project.id) is None:
        change = False
    kind = "requirement_change" if change else "requirement_analysis"
    task = create_task(
        db, project.id, actor=actor,
        title="Analyze requirement changes" if change else "Analyze requirements",
        description="Extract structured requirements from the uploaded documents." + (f"\n\nUser feedback on previous analysis: {feedback}" if feedback else ""),
        task_type=TaskType.REQUIREMENT_ANALYSIS, phase=ProjectPhase.REQUIREMENT_ANALYSIS, priority="high",
        status=TaskStatus.READY, assigned_agent_id=agent.id,
        context={"kind": kind, "document_ids": document_ids or [d.id for d in usable], "feedback": feedback},
        expected_output="Structured requirements analysis",
        acceptance_criteria=["All requirements trace to a document source", "Ambiguities are listed as open questions"],
    )
    if not change:
        project.status = ProjectStatus.ANALYZING
        project.phase = ProjectPhase.REQUIREMENT_ANALYSIS
    audit(db, "requirements.analysis_started", actor_type="user", project_id=project.id, target_type="task",
          target_id=task.id, detail={"change": change})
    return task


def _norm_items(value: Any, prefix: str) -> list[dict[str, Any]]:
    items = []
    for i, v in enumerate(value or [], 1):
        if isinstance(v, str):
            items.append({"code": f"{prefix}-{i:03d}", "title": v[:200], "description": v})
        elif isinstance(v, dict):
            title = v.get("title") or v.get("name") or v.get("question") or v.get("description") or ""
            desc = v.get("description") or v.get("detail") or ""
            if not desc and v.get("permissions"):
                desc = "Permissions: " + ", ".join(map(str, v["permissions"]))
            if not desc and v.get("attributes"):
                desc = "Attributes: " + ", ".join(map(str, v["attributes"]))
            items.append({**v, "code": str(v.get("code") or f"{prefix}-{i:03d}"), "title": str(title)[:200],
                          "description": str(desc or title)})
    return items


def normalize_analysis(analysis: dict[str, Any]) -> dict[str, Any]:
    out = dict(analysis)
    for key, (_, prefix) in CATEGORY_KEYS.items():
        out[key] = _norm_items(analysis.get(key), prefix)
    out["open_questions"] = _norm_items(analysis.get("open_questions"), "Q")
    out.setdefault("business_requirements", {})
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{5,}", text.lower())}


def diff_analyses(old: dict[str, Any], new: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    added, modified, removed = [], [], []
    for key in CATEGORY_KEYS:
        old_items = {i["code"]: i for i in old.get(key, [])}
        new_items = {i["code"]: i for i in new.get(key, [])}
        old_by_title = {i["title"].lower(): i for i in old_items.values()}
        for code, item in new_items.items():
            prev = old_items.get(code) or old_by_title.get(item["title"].lower())
            if prev is None:
                added.append({"category": key, **item})
            elif (prev.get("description") or "").strip() != (item.get("description") or "").strip() or prev["title"] != item["title"]:
                modified.append({"category": key, **item, "previous": prev.get("description")})
        new_titles = {i["title"].lower() for i in new_items.values()}
        for code, item in old_items.items():
            if code not in new_items and item["title"].lower() not in new_titles:
                removed.append({"category": key, **item})
    return {"added": added, "modified": modified, "removed": removed}


def impacted_tasks(db: Session, project_id: str, changes: dict[str, list[dict[str, Any]]]) -> list[dict[str, str]]:
    change_words = [(c, _words(f"{c.get('title', '')} {c.get('description', '')}")) for grp in changes.values() for c in grp]
    out = []
    for t in db.scalars(select(Task).where(Task.project_id == project_id, Task.task_type.notin_(
            [TaskType.REQUIREMENT_ANALYSIS, TaskType.PLANNING]))):
        tw = _words(f"{t.title} {t.description} {' '.join(t.acceptance_criteria or [])}")
        hits = [c["code"] for c, w in change_words if len(w & tw) >= 2]
        if hits:
            out.append({"task_id": t.id, "key": t.key, "title": t.title, "status": t.status, "because_of": ", ".join(hits[:5])})
    return out


def on_analysis_result(db: Session, project: Project, task: Task, data: dict[str, Any], execution: AgentExecution) -> RequirementVersion:
    raw = data.get("analysis") if isinstance(data.get("analysis"), dict) else data
    if not isinstance(raw, dict) or not any(raw.get(k) for k in LIST_KEYS):
        raise WorkflowError("The analysis result contained no requirements")
    analysis = normalize_analysis(raw)
    if task.context.get("documents_truncated"):
        analysis["warnings"] = ["Input documents were truncated before analysis."]
    change = task.context.get("kind") == "requirement_change"
    last = db.scalar(select(func.max(RequirementVersion.version_number)).where(RequirementVersion.project_id == project.id)) or 0
    change_summary = None
    if change:
        prev = approved_requirements(db, project.id)
        diff = diff_analyses(prev.analysis if prev else {}, analysis)
        change_summary = {
            **diff,
            "impacted_tasks": impacted_tasks(db, project.id, diff),
            "impacted_components": data.get("impacted_components") or [],
            "notes": data.get("notes") or "",
            "base_version": prev.version_number if prev else None,
        }
    version = RequirementVersion(
        project_id=project.id, version_number=last + 1, status=RequirementVersionStatus.PENDING_APPROVAL,
        analysis=analysis, change_summary=change_summary, source_document_ids=task.context.get("document_ids") or [],
        created_by=f"agent:{execution.agent_name}", execution_id=execution.id,
    )
    db.add(version)
    db.flush()
    changed_codes: dict[str, str] = {}
    if change_summary:
        for ct in ("added", "modified"):
            for c in change_summary[ct]:
                changed_codes[c["code"]] = ct
    for key, (category, _) in CATEGORY_KEYS.items():
        for item in analysis.get(key, []):
            db.add(Requirement(
                project_id=project.id, version_id=version.id, code=item["code"], category=category,
                title=item["title"], description=item.get("description", ""), priority=str(item.get("priority", "medium"))[:20],
                source=str(item.get("source", ""))[:500], change_type=changed_codes.get(item["code"], "unchanged" if change else None),
            ))
    for d in db.scalars(select(RequirementDocument).where(RequirementDocument.id.in_(version.source_document_ids or []))):
        d.analyzed_in_version_id = version.id

    n = sum(len(analysis.get(k, [])) for k in CATEGORY_KEYS)
    if change_summary:
        desc = (f"Requirement change analysis v{version.version_number}: {len(change_summary['added'])} added, "
                f"{len(change_summary['modified'])} modified, {len(change_summary['removed'])} removed; "
                f"{len(change_summary['impacted_tasks'])} existing task(s) possibly impacted. Approve to update the plan.")
        create_action(db, project.id, UserActionType.REQUIREMENT_CHANGE_APPROVAL, f"Approve requirement changes (v{version.version_number})",
                      desc, task_id=task.id, priority="high", requested_by=execution.agent_name,
                      payload={"requirement_version_id": version.id})
    else:
        create_action(db, project.id, UserActionType.REQUIREMENTS_APPROVAL, f"Review and approve requirements v{version.version_number}",
                      f"The Requirement Analysis Agent extracted {n} requirement items and "
                      f"{len(analysis['open_questions'])} open question(s). Review them on the Requirements screen, then approve or reject.",
                      task_id=task.id, priority="high", requested_by=execution.agent_name,
                      payload={"requirement_version_id": version.id})
        project.status = ProjectStatus.AWAITING_APPROVAL
    for q in analysis["open_questions"]:
        create_action(db, project.id, UserActionType.CLARIFICATION, f"Clarify: {q['title'][:250]}",
                      q.get("description") or q["title"], task_id=task.id, requested_by=execution.agent_name,
                      priority=str(q.get("priority", "medium")), payload={"requirement_version_id": version.id, "question_code": q["code"]})
    event_bus.publish("requirements.analyzed", {"version_id": version.id, "version": version.version_number}, project.id)
    return version


def approve_version(db: Session, project: Project, version: RequirementVersion, *, approved: bool, comment: str | None) -> None:
    if version.status != RequirementVersionStatus.PENDING_APPROVAL:
        raise WorkflowError(f"Version is {version.status}, not pending approval")
    version.review_comment = comment
    if not approved:
        version.status = RequirementVersionStatus.REJECTED
        audit(db, "requirements.rejected", actor_type="user", project_id=project.id, target_type="requirement_version", target_id=version.id)
        if comment:
            start_analysis(db, project, document_ids=version.source_document_ids, change=bool(version.change_summary),
                           feedback=comment, actor="user")
        return
    for prev in db.scalars(select(RequirementVersion).where(RequirementVersion.project_id == project.id,
                                                            RequirementVersion.status == RequirementVersionStatus.APPROVED)):
        prev.status = RequirementVersionStatus.SUPERSEDED
    version.status = RequirementVersionStatus.APPROVED
    version.approved_at = utcnow()
    version.approved_by = "user"
    audit(db, "requirements.approved", actor_type="user", project_id=project.id, target_type="requirement_version",
          target_id=version.id, detail={"version": version.version_number})

    from app.workflows.development_workflow import start_planning

    start_planning(db, project, change_summary=version.change_summary)


def record_clarification(db: Session, version_id: str, question_code: str | None, question: str, answer: str) -> None:
    version = db.get(RequirementVersion, version_id)
    if version is None:
        return
    analysis = dict(version.analysis or {})
    analysis["clarifications"] = [*analysis.get("clarifications", []), {"code": question_code, "question": question, "answer": answer}]
    version.analysis = analysis
