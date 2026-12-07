from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DB, get_or_404, project_or_404
from app.core.enums import TaskStatus
from app.models.review import BuildExecution, CodeReview, ReviewFinding, SecurityFinding, TestExecution
from app.models.task import Task
from app.schemas import ReviewStart
from app.services.audit_service import audit
from app.services.task_service import set_status

router = APIRouter(tags=["reviews"])


def review_dict(r: CodeReview, task: Task | None = None) -> dict:
    return {"id": r.id, "project_id": r.project_id, "task_id": r.task_id, "task_key": task.key if task else None,
            "task_title": task.title if task else None, "status": r.status, "result": r.result, "summary": r.summary,
            "reviewed_files": r.reviewed_files, "stages": r.stages, "triggered_by": r.triggered_by,
            "corrective_task_id": r.corrective_task_id, "created_at": r.created_at, "completed_at": r.completed_at,
            "reviewer_agent_id": r.reviewer_agent_id}


def finding_dict(f: ReviewFinding | SecurityFinding) -> dict:
    d = {"id": f.id, "review_id": f.review_id, "severity": f.severity, "title": f.title, "explanation": f.explanation,
         "file_path": f.file_path, "line": f.line, "suggested_fix": f.suggested_fix, "status": f.status, "source": f.source,
         "created_at": f.created_at}
    if isinstance(f, ReviewFinding):
        d["stage"] = f.stage
    else:
        d["category"], d["cwe"] = f.category, f.cwe
    return d


@router.post("/api/reviews")
def start_review(body: ReviewStart, db: DB) -> dict:
    """Queues the quality gates for a task (picked up by the scheduler)."""
    t = get_or_404(db, Task, body.task_id, "Task")
    if t.status == TaskStatus.IN_PROGRESS:
        raise HTTPException(409, "Task is executing")
    t.context = {**(t.context or {}), "review_pending": True}
    if t.status != TaskStatus.AWAITING_REVIEW:
        set_status(db, t, TaskStatus.AWAITING_REVIEW, actor="user", detail="review requested by user")
    audit(db, "review.requested", actor_type="user", project_id=t.project_id, target_type="task", target_id=t.id)
    db.commit()
    return {"status": "queued", "task_id": t.id}


@router.get("/api/projects/{project_id}/reviews")
def list_reviews(project_id: str, db: DB) -> list[dict]:
    project_or_404(db, project_id)
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.project_id == project_id))}
    return [review_dict(r, tasks.get(r.task_id or "")) for r in
            db.scalars(select(CodeReview).where(CodeReview.project_id == project_id).order_by(CodeReview.created_at.desc()))]


@router.get("/api/reviews/{review_id}")
def get_review(review_id: str, db: DB) -> dict:
    r = get_or_404(db, CodeReview, review_id, "Review")
    out = review_dict(r, db.get(Task, r.task_id) if r.task_id else None)
    out["findings"] = [finding_dict(f) for f in db.scalars(select(ReviewFinding).where(ReviewFinding.review_id == r.id))]
    out["tests"] = [_run(x) for x in db.scalars(select(TestExecution).where(TestExecution.review_id == r.id))]
    out["builds"] = [_run(x) for x in db.scalars(select(BuildExecution).where(BuildExecution.review_id == r.id))]
    return out


@router.get("/api/reviews/{review_id}/findings")
def review_findings(review_id: str, db: DB) -> list[dict]:
    return [finding_dict(f) for f in db.scalars(select(ReviewFinding).where(ReviewFinding.review_id == review_id))]


@router.get("/api/tasks/{task_id}/reviews")
def task_reviews(task_id: str, db: DB) -> list[dict]:
    t = get_or_404(db, Task, task_id, "Task")
    return [review_dict(r, t) for r in db.scalars(select(CodeReview).where(CodeReview.task_id == task_id).order_by(CodeReview.created_at.desc()))]


@router.post("/api/reviews/{review_id}/request-corrections")
def request_corrections(review_id: str, db: DB, comment: str = "") -> dict:
    """User asks for corrections even if gates passed: the task goes back to its agent with feedback."""
    r = get_or_404(db, CodeReview, review_id, "Review")
    t = get_or_404(db, Task, r.task_id or "", "Task")
    if t.status == TaskStatus.IN_PROGRESS:
        raise HTTPException(409, "Task is executing")
    feedback = [*(t.context or {}).get("human_responses", []), {"question": "User requested corrections after review", "answer": comment}]
    t.context = {**(t.context or {}), "human_responses": feedback}
    set_status(db, t, TaskStatus.READY, actor="user", detail=f"corrections requested: {comment}")
    audit(db, "review.corrections_requested", actor_type="user", project_id=t.project_id, target_type="review", target_id=r.id,
          detail={"comment": comment})
    db.commit()
    return {"status": "requested"}


@router.patch("/api/findings/{finding_id}")
def update_finding(finding_id: str, status: str, db: DB) -> dict:
    if status not in ("open", "fixed", "accepted", "wont_fix"):
        raise HTTPException(422, "Invalid status")
    f = db.get(ReviewFinding, finding_id) or db.get(SecurityFinding, finding_id)
    if f is None:
        raise HTTPException(404, "Finding not found")
    f.status = status
    audit(db, "finding.status_changed", actor_type="user", project_id=f.project_id, target_type="finding", target_id=f.id, detail={"status": status})
    db.commit()
    return finding_dict(f)


@router.get("/api/projects/{project_id}/security-findings")
def security_findings(project_id: str, db: DB) -> list[dict]:
    return [finding_dict(f) for f in db.scalars(select(SecurityFinding).where(SecurityFinding.project_id == project_id)
                                                .order_by(SecurityFinding.created_at.desc()))]


def _run(x: TestExecution | BuildExecution) -> dict:
    return {"id": x.id, "name": x.name, "command": x.command, "working_dir": x.working_dir, "status": x.status,
            "exit_code": x.exit_code, "output": x.output, "skip_reason": x.skip_reason, "duration_seconds": x.duration_seconds,
            "initiated_by": x.initiated_by, "task_id": x.task_id, "review_id": x.review_id, "created_at": x.created_at}


@router.get("/api/projects/{project_id}/test-runs")
def test_runs(project_id: str, db: DB) -> dict:
    return {
        "tests": [_run(x) for x in db.scalars(select(TestExecution).where(TestExecution.project_id == project_id).order_by(TestExecution.created_at.desc()).limit(200))],
        "builds": [_run(x) for x in db.scalars(select(BuildExecution).where(BuildExecution.project_id == project_id).order_by(BuildExecution.created_at.desc()).limit(200))],
    }
