from __future__ import annotations

import platform
import shutil
import sys

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB
from app.api.routes.projects import project_out
from app.core.config import get_settings
from app.execution.engine import engine
from app.models.project import AppSetting
from app.schemas import ProjectOut
from app.services.bootstrap import create_sample_project

router = APIRouter(prefix="/api/settings", tags=["settings"])

EDITABLE = {"ui_theme", "default_project_settings", "notifications"}


@router.get("")
def get_app_settings(db: DB) -> dict:
    s = get_settings()
    stored = {r.key: r.value for r in db.scalars(select(AppSetting))}
    return {
        "app": {"name": s.app_name, "environment": s.environment, "host": s.host, "port": s.port,
                "database": "postgresql" if s.resolved_database_url.startswith("postgres") else "sqlite",
                "data_dir": str(s.data_dir), "workspaces_root": str(s.resolved_workspaces_root),
                "allowed_workspace_roots": [str(p) for p in s.allowed_workspace_roots],
                "sandbox_mode": s.sandbox_mode, "max_concurrent_executions": s.max_concurrent_executions,
                "scheduler_running": engine.started},
        "stored": {k: v for k, v in stored.items() if k in EDITABLE or k == "default_provider_id"},
        "environment": {
            "python": sys.version.split()[0], "platform": platform.platform(),
            "tools": {t: shutil.which(t) is not None for t in ("git", "node", "npm", "docker", "claude", "mvn", "gradle", "dotnet", "go")},
        },
    }


@router.put("/{key}")
def put_setting(key: str, value: dict, db: DB) -> dict:
    if key not in EDITABLE:
        from fastapi import HTTPException

        raise HTTPException(400, f"Setting '{key}' is not editable through the API")
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()
    return {"key": key, "value": value}


@router.post("/sample-project", response_model=ProjectOut, status_code=201)
def sample_project(db: DB) -> ProjectOut:
    p = create_sample_project(db)
    db.commit()
    return project_out(db, p)
