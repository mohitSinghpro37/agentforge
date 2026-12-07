"""AgentForge FastAPI application."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import app.models  # noqa: F401 - register tables
from app.api.routes import (
    actions,
    agents,
    communication,
    dashboard,
    deployments,
    files,
    projects,
    providers,
    requirements,
    reviews,
    settings as settings_routes,
    tasks,
    websocket,
)
from app.core.config import REPO_ROOT, get_settings
from app.core.logging import configure_logging
from app.database.migrate import upgrade_database
from app.database.session import init_engine, session_scope
from app.execution.engine import engine
from app.services.bootstrap import seed

logger = logging.getLogger("agentforge")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    init_engine()
    upgrade_database()
    with session_scope() as db:
        seed(db)
    engine.start()
    logger.info("AgentForge ready on http://%s:%s", settings.host, settings.port)
    yield
    engine.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AgentForge API",
        version="0.1.0",
        description="Local-first multi-agent software development platform.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
        allow_methods=["*"], allow_headers=["*"],
    )
    for r in (projects, requirements, agents, tasks, providers, actions, files, reviews, deployments, communication,
              dashboard, settings_routes, websocket):
        app.include_router(r.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, object]:
        return {"status": "ok", "scheduler": engine.started}

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error")
        return JSONResponse(status_code=500, content={"detail": f"Internal error: {type(exc).__name__}"})

    # Serve the built frontend when present (production / Docker mode).
    dist = Path(REPO_ROOT / "frontend" / "dist")
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str) -> FileResponse:
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app


app = create_app()
