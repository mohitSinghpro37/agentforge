from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile
from sqlalchemy import select

from app.api.deps import DB, bad_request, get_or_404, project_or_404
from app.core.enums import RequirementVersionStatus, UserActionStatus, UserActionType
from app.documents.parser import MAX_UPLOAD_BYTES, DocumentError
from app.models.requirement import Requirement, RequirementDocument, RequirementVersion
from app.models.user_action import UserAction
from app.schemas import AnalyzeRequest, ApprovalDecision, DocumentOut, RequirementOut, RequirementUpdate, RequirementVersionOut
from app.services import project_service
from app.services.audit_service import audit
from app.services.user_action_service import respond
from app.workflows.requirement_workflow import WorkflowError, approve_version, diff_analyses, start_analysis

router = APIRouter(prefix="/api/projects/{project_id}", tags=["requirements"])


def doc_out(d: RequirementDocument) -> DocumentOut:
    out = DocumentOut.model_validate(d)
    out.text_preview = (d.extracted_text or "")[:1500]
    return out


@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload_document(project_id: str, db: DB, file: UploadFile = File(...)) -> DocumentOut:
    p = project_or_404(db, project_id)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        doc = project_service.add_document(db, p, file.filename or "document.txt", file.content_type or "", data)
    except DocumentError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return doc_out(doc)


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(project_id: str, db: DB) -> list[DocumentOut]:
    return [doc_out(d) for d in db.scalars(select(RequirementDocument).where(RequirementDocument.project_id == project_id)
                                           .order_by(RequirementDocument.created_at))]


@router.get("/documents/{doc_id}/text")
def document_text(project_id: str, doc_id: str, db: DB) -> dict[str, str]:
    d = get_or_404(db, RequirementDocument, doc_id, "Document")
    if d.project_id != project_id:
        raise HTTPException(404, "Document not found")
    return {"filename": d.filename, "text": d.extracted_text}


@router.post("/requirements/analyze")
def analyze(project_id: str, body: AnalyzeRequest, db: DB) -> dict[str, str]:
    p = project_or_404(db, project_id)
    has_approved = db.scalars(select(RequirementVersion).where(
        RequirementVersion.project_id == project_id, RequirementVersion.status == RequirementVersionStatus.APPROVED)).first()
    change = body.change if body.change is not None else has_approved is not None
    try:
        task = start_analysis(db, p, document_ids=body.document_ids, change=change)
    except WorkflowError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return {"task_id": task.id, "mode": "change" if change else "initial"}


@router.get("/requirements/versions", response_model=list[RequirementVersionOut])
def versions(project_id: str, db: DB) -> list[RequirementVersion]:
    return list(db.scalars(select(RequirementVersion).where(RequirementVersion.project_id == project_id)
                           .order_by(RequirementVersion.version_number.desc())))


@router.get("/requirements/versions/{version_id}/items", response_model=list[RequirementOut])
def version_items(project_id: str, version_id: str, db: DB) -> list[Requirement]:
    return list(db.scalars(select(Requirement).where(Requirement.project_id == project_id, Requirement.version_id == version_id)
                           .order_by(Requirement.category, Requirement.code)))


@router.get("/requirements", response_model=list[RequirementOut])
def current_requirements(project_id: str, db: DB) -> list[Requirement]:
    """Items of the approved version (or the latest version if none approved yet)."""
    v = db.scalars(select(RequirementVersion).where(RequirementVersion.project_id == project_id)
                   .order_by((RequirementVersion.status == RequirementVersionStatus.APPROVED).desc(),
                             RequirementVersion.version_number.desc())).first()
    if v is None:
        return []
    return version_items(project_id, v.id, db)


@router.patch("/requirements/{requirement_id}", response_model=RequirementOut)
def update_requirement(project_id: str, requirement_id: str, body: RequirementUpdate, db: DB) -> Requirement:
    r = get_or_404(db, Requirement, requirement_id, "Requirement")
    v = db.get(RequirementVersion, r.version_id)
    if v is None or v.status != RequirementVersionStatus.PENDING_APPROVAL:
        raise HTTPException(409, "Only requirements of a version pending approval can be edited. Upload a change document to modify approved requirements.")
    for k, val in body.model_dump(exclude_unset=True).items():
        setattr(r, k, val)
    audit(db, "requirement.edited", actor_type="user", project_id=project_id, target_type="requirement", target_id=r.id,
          detail=body.model_dump(exclude_unset=True))
    db.commit()
    return r


@router.get("/requirements/compare")
def compare(project_id: str, from_version: int, to_version: int, db: DB) -> dict:
    def load(n: int) -> RequirementVersion:
        v = db.scalars(select(RequirementVersion).where(RequirementVersion.project_id == project_id,
                                                        RequirementVersion.version_number == n)).first()
        if v is None:
            raise HTTPException(404, f"Version {n} not found")
        return v

    return diff_analyses(load(from_version).analysis, load(to_version).analysis)


@router.post("/requirements/versions/{version_id}/approve")
def approve(project_id: str, version_id: str, body: ApprovalDecision, db: DB) -> dict[str, str]:
    p = project_or_404(db, project_id)
    v = get_or_404(db, RequirementVersion, version_id, "Requirement version")
    action = next((a for a in db.scalars(select(UserAction).where(
        UserAction.project_id == project_id, UserAction.status == UserActionStatus.PENDING,
        UserAction.action_type.in_([UserActionType.REQUIREMENTS_APPROVAL, UserActionType.REQUIREMENT_CHANGE_APPROVAL])))
        if (a.payload or {}).get("requirement_version_id") == v.id), None)
    try:
        if action is not None:
            respond(db, action, decision="approved" if body.approved else "rejected", response=body.comment)
        else:
            approve_version(db, p, v, approved=body.approved, comment=body.comment)
    except WorkflowError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return {"status": v.status}
