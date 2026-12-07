from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin, utcnow


def default_permissions() -> dict[str, bool]:
    return {
        "read_files": True,
        "write_files": False,
        "run_commands": False,
        "create_tasks": False,
        "message_agents": True,
        "request_human_input": True,
        "record_decisions": False,
    }


class Agent(IdMixin, TimestampMixin, Base):
    """Global agent definition (project_id is NULL) or a project-scoped custom agent."""

    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("slug", "project_id"),)

    slug: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    role: Mapped[str] = mapped_column(String(80), index=True)
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    responsibilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    tools: Mapped[list[str]] = mapped_column(JSON, default=list)
    task_types: Mapped[list[str]] = mapped_column(JSON, default=list)  # task types this agent can take
    permissions: Mapped[dict[str, bool]] = mapped_column(JSON, default=default_permissions)
    provider_id: Mapped[str | None] = mapped_column(ForeignKey("llm_providers.id", ondelete="SET NULL"), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    temperature: Mapped[float] = mapped_column(Float, default=0.2)
    max_tokens: Mapped[int] = mapped_column(Integer, default=8000)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    reports_to_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    # Agent memory: durable notes the agent carries between executions.
    memory: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)


class AgentAssignment(IdMixin, Base):
    """Which agents participate in which project."""

    __tablename__ = "agent_assignments"
    __table_args__ = (UniqueConstraint("project_id", "agent_id"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    assigned_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AgentConfiguration(IdMixin, TimestampMixin, Base):
    """Project-level overrides of a global agent's configuration."""

    __tablename__ = "agent_configurations"
    __table_args__ = (UniqueConstraint("project_id", "agent_id"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    provider_id: Mapped[str | None] = mapped_column(ForeignKey("llm_providers.id", ondelete="SET NULL"), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    system_prompt_append: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
