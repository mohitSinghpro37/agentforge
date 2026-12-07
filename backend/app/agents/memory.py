"""Agent memory: durable notes an agent keeps between executions (per project)."""
from __future__ import annotations

from typing import Any

from app.models.agent import Agent
from app.models.base import utcnow

MAX_NOTES = 30


def remember(agent: Agent, note: str, project_id: str | None, source_task: str | None = None) -> None:
    notes = list(agent.memory or [])
    notes.append({"note": note[:1000], "project_id": project_id, "task": source_task, "ts": utcnow().isoformat()})
    agent.memory = notes[-MAX_NOTES:]


def recall(agent: Agent, project_id: str | None) -> list[str]:
    return [n["note"] for n in (agent.memory or []) if n.get("project_id") in (None, project_id)][-15:]


def compact_analysis(analysis: dict[str, Any] | None, limit_items: int = 60) -> dict[str, Any]:
    """Trim a requirements analysis to a prompt-friendly size, flagging truncation."""
    if not analysis:
        return {}
    out: dict[str, Any] = {}
    truncated = False
    for k, v in analysis.items():
        if isinstance(v, list) and len(v) > limit_items:
            out[k] = v[:limit_items]
            truncated = True
        else:
            out[k] = v
    if truncated:
        out["_note"] = f"Lists truncated to {limit_items} items; full analysis is stored in the platform."
    return out
