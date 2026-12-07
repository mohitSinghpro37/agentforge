from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.base import UTCDateTime, IdMixin, TimestampMixin


class LLMProvider(IdMixin, TimestampMixin, Base):
    __tablename__ = "llm_providers"

    name: Mapped[str] = mapped_column(String(120), unique=True)
    provider_type: Mapped[str] = mapped_column(String(40), index=True)
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Non-secret settings: api_version, deployment, effort, cli_path, ...
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Fernet-encrypted JSON blob ({"api_key": ...}). Never returned by the API.
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Name of an environment variable to read the key from instead of storing it.
    credential_env_var: Mapped[str | None] = mapped_column(String(120), nullable=True)
    default_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(30), default="unknown")  # unknown/available/unavailable/error
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_models: Mapped[list[str]] = mapped_column(JSON, default=list)


class ModelConfiguration(IdMixin, TimestampMixin, Base):
    """Per-model metadata, including user-editable pricing for cost estimates."""

    __tablename__ = "model_configurations"
    __table_args__ = (UniqueConstraint("provider_id", "model_name"),)

    provider_id: Mapped[str] = mapped_column(ForeignKey("llm_providers.id", ondelete="CASCADE"), index=True)
    model_name: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    input_price_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)
    output_price_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)
    context_window: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
