from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import ReviewStatus
from app.database.session import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin, utcnow


class CodeReview(IdMixin, TimestampMixin, Base):
    """A quality-gate run for a task (or a whole project). Holds one result per stage."""

    __tablename__ = "code_reviews"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    reviewer_agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=ReviewStatus.PENDING, index=True)
    result: Mapped[str | None] = mapped_column(String(20), nullable=True)  # passed / failed
    summary: Mapped[str] = mapped_column(Text, default="")
    reviewed_files: Mapped[list[str]] = mapped_column(JSON, default=list)
    # [{stage, status, summary, duration_s}]
    stages: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    triggered_by: Mapped[str] = mapped_column(String(100), default="system")
    corrective_task_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ReviewFinding(IdMixin, Base):
    __tablename__ = "review_findings"

    review_id: Mapped[str] = mapped_column(ForeignKey("code_reviews.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(500))
    explanation: Mapped[str] = mapped_column(Text, default="")
    file_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    suggested_fix: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")  # open/fixed/accepted/wont_fix
    source: Mapped[str] = mapped_column(String(40), default="static")  # static/agent/tool
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class SecurityFinding(IdMixin, Base):
    __tablename__ = "security_findings"

    review_id: Mapped[str | None] = mapped_column(ForeignKey("code_reviews.id", ondelete="CASCADE"), nullable=True, index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(60))  # secret/injection/authz/validation/dependency/...
    severity: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(500))
    explanation: Mapped[str] = mapped_column(Text, default="")
    file_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cwe: Mapped[str | None] = mapped_column(String(20), nullable=True)
    suggested_fix: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    source: Mapped[str] = mapped_column(String(40), default="static")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class _CommandRunMixin:
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    review_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    command: Mapped[str] = mapped_column(Text, default="")
    working_dir: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(20))  # passed/failed/skipped/error/timed_out
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output: Mapped[str] = mapped_column(Text, default="")
    skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    initiated_by: Mapped[str] = mapped_column(String(100), default="system")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class TestExecution(IdMixin, _CommandRunMixin, Base):
    __tablename__ = "test_executions"
    __test__ = False  # not a pytest class


class BuildExecution(IdMixin, _CommandRunMixin, Base):
    __tablename__ = "build_executions"


class Deployment(IdMixin, TimestampMixin, Base):
    __tablename__ = "deployments"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True)
    target: Mapped[str] = mapped_column(String(40))  # local / docker_compose / kubernetes
    status: Mapped[str] = mapped_column(String(30), index=True)
    config_files: Mapped[list[str]] = mapped_column(JSON, default=list)
    environment_requirements: Mapped[list[str]] = mapped_column(JSON, default=list)
    readiness: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    logs: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
