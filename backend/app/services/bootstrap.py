"""First-run seeding: mock provider, optional real providers from env, built-in agents, sample project."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent_registry import seed_builtin_agents
from app.models.agent import Agent
from app.models.project import Project
from app.models.provider import LLMProvider
from app.services import project_service
from app.services.provider_service import get_default_provider_id, save_provider, set_default_provider

logger = logging.getLogger(__name__)
SAMPLE_DOC = Path(__file__).resolve().parents[1] / "samples" / "task_tracker_requirements.md"


def seed(db: Session) -> None:
    mock = db.scalars(select(LLMProvider).where(LLMProvider.provider_type == "mock")).first()
    if mock is None:
        mock = save_provider(db, None, {"name": "Mock (demo)", "provider_type": "mock", "default_model": "mock-deterministic"},
                             actor_type="system")
    anthropic = None
    if os.environ.get("ANTHROPIC_API_KEY") and not db.scalars(select(LLMProvider).where(LLMProvider.provider_type == "anthropic")).first():
        # The key stays in the environment; only the variable name is stored.
        anthropic = save_provider(db, None, {"name": "Anthropic", "provider_type": "anthropic", "default_model": "claude-opus-5-5",
                                             "credential_env_var": "ANTHROPIC_API_KEY"}, actor_type="system")
    if get_default_provider_id(db) is None:
        set_default_provider(db, (anthropic or mock).id)
    db.flush()
    # Built-in agents are not pinned to a provider: they follow the default provider and its default model.
    n = seed_builtin_agents(db, None, None)
    if n:
        logger.info("seeded %d built-in agents", n)


def _mock_overrides(db: Session) -> list[dict]:
    """The sample project runs every agent on the mock provider so it works offline and costs nothing."""
    mock = db.scalars(select(LLMProvider).where(LLMProvider.provider_type == "mock")).first()
    if mock is None:
        return []
    agents = db.scalars(select(Agent).where(Agent.project_id.is_(None), Agent.enabled.is_(True))).all()
    return [{"agent_id": a.id, "provider_id": mock.id, "model_name": mock.default_model} for a in agents]


def create_sample_project(db: Session) -> Project:
    p = project_service.create_project(
        db, name="Sample: Team Task Tracker",
        description="Demonstration project using the mock provider: a small task-tracking web app.",
        tech_stack={"frontend": "React", "backend": "Python / FastAPI", "database": "PostgreSQL",
                    "architecture": "Layered (monolith)"},
        workspace_path=None, existing_repository=False, agent_ids=None, settings={}, is_sample=True,
        agent_overrides=_mock_overrides(db),
    )
    db.flush()
    project_service.add_document(db, p, SAMPLE_DOC.name, "text/markdown", SAMPLE_DOC.read_bytes())
    return p
