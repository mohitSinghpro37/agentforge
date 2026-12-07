from __future__ import annotations

import io
import zipfile

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import DB, project_or_404
from app.execution import git_manager
from app.execution.workspace_manager import PathViolation, Workspace, WorkspaceError
from app.models.execution import GeneratedFile
from app.models.task import Task

router = APIRouter(prefix="/api/projects/{project_id}/files", tags=["files"])
_TEXT_LIMIT = 1_000_000


@router.get("")
def list_files(project_id: str, db: DB) -> dict:
    p = project_or_404(db, project_id)
    ws = Workspace(p.workspace_path)
    latest: dict[str, GeneratedFile] = {}
    for g in db.scalars(select(GeneratedFile).where(GeneratedFile.project_id == p.id).order_by(GeneratedFile.created_at)):
        latest[g.path] = g
    tasks = {t.id: t.key for t in db.scalars(select(Task).where(Task.project_id == p.id))}
    files = []
    for f in ws.iter_files():
        g = latest.get(f.path)
        files.append({"path": f.path, "size": f.size, "tracked": g is not None, "version": g.version if g else None,
                      "last_task": tasks.get(g.task_id) if g and g.task_id else None,
                      "modified_outside": bool(g and g.sha256 and ws.file_sha(f.path) != g.sha256),
                      "updated_at": g.created_at if g else None})
    return {"root": p.workspace_path, "files": files, "git": git_manager.is_repo(ws.root)}


@router.get("/content")
def read_file(project_id: str, path: str, db: DB) -> dict:
    p = project_or_404(db, project_id)
    ws = Workspace(p.workspace_path)
    try:
        target = ws.resolve(path)
        if not target.is_file():
            raise HTTPException(404, "File not found")
        if target.stat().st_size > _TEXT_LIMIT:
            raise HTTPException(413, "File too large to display; download the archive instead")
        raw = target.read_bytes()
    except PathViolation as exc:
        raise HTTPException(400, str(exc)) from exc
    if b"\x00" in raw[:4096]:
        return {"path": path, "binary": True, "content": None}
    return {"path": path, "binary": False, "content": raw.decode("utf-8", errors="replace")}


@router.get("/history")
def file_history(project_id: str, path: str, db: DB) -> dict:
    p = project_or_404(db, project_id)
    tasks = {t.id: (t.key, t.title) for t in db.scalars(select(Task).where(Task.project_id == p.id))}
    rows = db.scalars(select(GeneratedFile).where(GeneratedFile.project_id == p.id, GeneratedFile.path == path).order_by(GeneratedFile.created_at.desc()))
    return {
        "path": path,
        "versions": [{"version": r.version, "operation": r.operation, "sha256": r.sha256, "size": r.size_bytes,
                      "task": tasks.get(r.task_id or ""), "execution_id": r.execution_id, "git_commit": r.git_commit,
                      "created_at": r.created_at} for r in rows],
        "git_log": git_manager.log(Workspace(p.workspace_path).root, 30, path),
    }


@router.get("/download")
def download(project_id: str, db: DB) -> StreamingResponse:
    p = project_or_404(db, project_id)
    ws = Workspace(p.workspace_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in ws.iter_files(max_files=10000):
            try:
                zf.write(ws.resolve(f.path), f.path)
            except (WorkspaceError, OSError):
                continue
    buf.seek(0)
    name = "".join(c if c.isalnum() or c in "-_" else "-" for c in p.name)[:50] or "project"
    return StreamingResponse(buf, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


@router.get("/git-log")
def git_log(project_id: str, db: DB) -> list[dict]:
    p = project_or_404(db, project_id)
    return git_manager.log(Workspace(p.workspace_path).root, 100)
