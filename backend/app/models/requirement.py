from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import RequirementVersionStatus
from app.database.session import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin


class RequirementDocument(IdMixin, TimestampMixin, Base):
    __tablename__ = "requirement_documents"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100), default="")
    stored_path: Mapped[str] = mapped_column(String(1000))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzed_in_version_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class RequirementVersion(IdMixin, TimestampMixin, Base):
    __tablename__ = "requirement_versions"
    __table_args__ = (UniqueConstraint("project_id", "version_number"),)

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default=RequirementVersionStatus.DRAFT, index=True)
    # Structured analysis: business/functional/nfr/technical/assumptions/... documents
    analysis: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # For change analyses: {added:[], modified:[], removed:[], impacted_tasks:[], ...}
    change_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    source_document_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(100), default="system")
    execution_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class Requirement(IdMixin, TimestampMixin, Base):
    """Individual requirement item belonging to a version."""

    __tablename__ = "requirements"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("requirement_versions.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    source: Mapped[str] = mapped_column(String(500), default="")
    change_type: Mapped[str | None] = mapped_column(String(20), nullable=True)  # added/modified/removed/unchanged
