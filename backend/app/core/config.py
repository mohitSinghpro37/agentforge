"""Application configuration loaded from environment variables / .env file."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENTFORGE_",
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        extra="ignore",
    )

    app_name: str = "AgentForge"
    environment: str = "development"

    # Network binding. Loopback only by default: the platform executes code and
    # must not be exposed to the network unless the operator opts in.
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Storage
    data_dir: Path = REPO_ROOT / "data"
    database_url: str | None = None  # default: sqlite file inside data_dir
    workspaces_root: Path | None = None  # default: data_dir / "workspaces"
    # Extra absolute directories users may point projects at (existing repos).
    # Projects may only live under workspaces_root or one of these roots.
    allowed_workspace_roots: list[Path] = Field(default_factory=list)

    # Credential encryption key (Fernet, urlsafe base64). If unset a key file is
    # generated in data_dir with 0600 permissions.
    secret_key: str | None = None

    # Execution engine
    max_concurrent_executions: int = 3
    scheduler_interval_seconds: float = 2.0
    enable_scheduler: bool = True
    default_llm_timeout_seconds: int = 300
    command_timeout_seconds: int = 300
    max_command_output_bytes: int = 200_000

    # Sandbox: "local" runs commands as restricted subprocesses; "docker" runs
    # them in a throwaway container with --network none.
    sandbox_mode: str = "local"
    sandbox_docker_image_python: str = "python:3.12-slim"
    sandbox_docker_image_node: str = "node:20-slim"

    log_level: str = "INFO"
    log_json: bool = True

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'agentforge.db').as_posix()}"

    @property
    def resolved_workspaces_root(self) -> Path:
        return (self.workspaces_root or (self.data_dir / "workspaces")).resolve()

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def pending_dir(self) -> Path:
        """Holds proposed file contents awaiting overwrite approval."""
        return self.data_dir / "pending"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.resolved_workspaces_root, self.uploads_dir, self.pending_dir):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir = s.data_dir.resolve()
    return s
