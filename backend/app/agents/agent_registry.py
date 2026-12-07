"""Loads built-in agent definitions (markdown with front-matter) and seeds them."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent import Agent, default_permissions

DEFINITIONS_DIR = Path(__file__).parent / "definitions"


@dataclass
class AgentDefinition:
    slug: str
    name: str
    role: str
    description: str
    system_prompt: str
    responsibilities: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    task_types: list[str] = field(default_factory=list)
    permissions: dict[str, bool] = field(default_factory=dict)
    reports_to: str | None = None


def _split_list(value: str) -> list[str]:
    return [v.strip() for v in value.strip("[]").split(",") if v.strip()]


def parse_definition(text: str, slug: str) -> AgentDefinition:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.DOTALL)
    if not m:
        raise ValueError(f"Agent definition '{slug}' is missing front-matter")
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    body = m.group(2).strip()
    resp_section = re.search(r"## Responsibilities\s*\n(.*?)(?:\n## |\Z)", body, re.DOTALL)
    responsibilities = (
        [ln.strip()[2:].strip() for ln in resp_section.group(1).splitlines() if ln.strip().startswith("- ")]
        if resp_section else []
    )
    perms = default_permissions()
    perms = {k: False for k in perms}
    for p in _split_list(meta.get("permissions", "")):
        perms[p] = True
    return AgentDefinition(
        slug=slug,
        name=meta.get("name", slug),
        role=meta.get("role", slug),
        description=meta.get("description", ""),
        system_prompt=body,
        responsibilities=responsibilities,
        skills=_split_list(meta.get("skills", "")),
        tools=_split_list(meta.get("tools", "")),
        task_types=_split_list(meta.get("task_types", "")),
        permissions=perms,
        reports_to=meta.get("reports_to") or None,
    )


def load_builtin_definitions() -> list[AgentDefinition]:
    return [parse_definition(p.read_text(encoding="utf-8"), p.stem) for p in sorted(DEFINITIONS_DIR.glob("*.md"))]


def seed_builtin_agents(db: Session, default_provider_id: str | None, default_model: str | None) -> int:
    """Create missing built-in agents. Existing (possibly user-edited) agents are left untouched."""
    defs = load_builtin_definitions()
    existing = {a.slug: a for a in db.scalars(select(Agent).where(Agent.project_id.is_(None)))}
    created = 0
    for d in defs:
        if d.slug in existing:
            continue
        agent = Agent(
            slug=d.slug, name=d.name, role=d.role, description=d.description, system_prompt=d.system_prompt,
            responsibilities=d.responsibilities, skills=d.skills, tools=d.tools, task_types=d.task_types,
            permissions=d.permissions, provider_id=default_provider_id, model_name=default_model,
            is_builtin=True, enabled=True,
        )
        db.add(agent)
        existing[d.slug] = agent
        created += 1
    db.flush()
    for d in defs:
        if d.reports_to and d.reports_to in existing and existing[d.slug].reports_to_id is None:
            existing[d.slug].reports_to_id = existing[d.reports_to].id
    return created
