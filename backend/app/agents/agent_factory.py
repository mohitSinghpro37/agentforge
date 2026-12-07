"""Resolves an agent's effective configuration for a project and builds its provider."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm.base_provider import BaseProvider, ProviderUnavailableError
from app.llm.provider_registry import build_provider
from app.models.agent import Agent, AgentConfiguration
from app.models.project import AppSetting
from app.models.provider import LLMProvider


@dataclass
class EffectiveAgentConfig:
    agent: Agent
    provider_row: LLMProvider
    model: str
    temperature: float
    max_tokens: int
    system_prompt: str


def default_provider(db: Session) -> LLMProvider | None:
    setting = db.get(AppSetting, "default_provider_id")
    if setting and setting.value:
        row = db.get(LLMProvider, setting.value)
        if row and row.enabled:
            return row
    return db.scalars(select(LLMProvider).where(LLMProvider.enabled.is_(True)).order_by(LLMProvider.created_at)).first()


def resolve_config(db: Session, agent: Agent, project_id: str | None) -> EffectiveAgentConfig:
    override = None
    if project_id:
        override = db.scalars(
            select(AgentConfiguration).where(AgentConfiguration.project_id == project_id, AgentConfiguration.agent_id == agent.id)
        ).first()
    provider_id = (override.provider_id if override and override.provider_id else None) or agent.provider_id
    row = db.get(LLMProvider, provider_id) if provider_id else default_provider(db)
    if row is None:
        raise ProviderUnavailableError(f"Agent '{agent.name}' has no LLM provider configured and no default provider exists")
    if not row.enabled:
        raise ProviderUnavailableError(f"Provider '{row.name}' used by agent '{agent.name}' is disabled")
    model = (override.model_name if override and override.model_name else None) or agent.model_name or row.default_model
    if not model:
        raise ProviderUnavailableError(f"No model configured for agent '{agent.name}' on provider '{row.name}'")
    system_prompt = agent.system_prompt
    if override and override.system_prompt_append:
        system_prompt += "\n\n## Project-specific instructions\n" + override.system_prompt_append
    return EffectiveAgentConfig(
        agent=agent,
        provider_row=row,
        model=model,
        temperature=override.temperature if override and override.temperature is not None else agent.temperature,
        max_tokens=override.max_tokens if override and override.max_tokens else agent.max_tokens,
        system_prompt=system_prompt,
    )


def build_agent_provider(cfg: EffectiveAgentConfig) -> BaseProvider:
    return build_provider(cfg.provider_row)
