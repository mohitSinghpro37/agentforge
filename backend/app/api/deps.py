from __future__ import annotations

from typing import Annotated, TypeVar

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.project import Project

DB = Annotated[Session, Depends(get_db)]
T = TypeVar("T")


def get_or_404(db: Session, model: type[T], id_: str, what: str | None = None) -> T:
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(404, f"{what or model.__name__} not found")
    return obj


def project_or_404(db: Session, project_id: str) -> Project:
    return get_or_404(db, Project, project_id, "Project")


def bad_request(exc: Exception) -> HTTPException:
    return HTTPException(400, str(exc))
