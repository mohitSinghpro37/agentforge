from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import ProjectStatus
from app.database.session import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin


def default_project_settings() -> dict[str, Any]:
    return {
        "max_iterations": 4,            # LLM turns per execution
        "max_retries": 2,               # retries per task
        "task_token_budget": 200_000,   # tokens per task (all executions)
        "project_token_budget": 3_000_000,
        "execution_timeout_seconds": 900,
        "max_parallel_tasks": 2,
        "auto_run": True,               # scheduler picks up ready tasks automatically
        "require_review": True,         # code tasks go through quality gates
        "required_gates": [
            "syntax_validation", "build_validation", "unit_test_validation",
            "code_quality_review", "security_review", "acceptance_criteria_validation",
        ],
        "block_on_severity": "high",    # findings at/above this severity fail review
        "require_deployment": True,
        "git_enabled": True,
        "max_consultation_depth": 2,    # agent-to-agent question chains
        "max_messages_per_task": 10,
    }


class Project(IdMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(200), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default=ProjectStatus.DRAFT, index=True)
    phase: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tech_stack: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=default_project_settings)
    workspace_path: Mapped[str] = mapped_column(String(1000))
    existing_repository: Mapped[bool] = mapped_column(Boolean, default=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    stall_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    tasks = relationship("Task", back_populates="project", cascade="all, delete-orphan", passive_deletes=True)


class ProjectVersion(IdMixin, TimestampMixin, Base):
    """Snapshot of project configuration each time it changes."""

    __tablename__ = "project_versions"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(String(500), default="")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
