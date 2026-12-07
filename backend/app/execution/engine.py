"""Background execution engine.

* A scheduler thread periodically scans active projects, promotes tasks whose
  dependencies are complete, launches agent executions for Ready tasks and
  quality-gate reviews for tasks awaiting review, and detects stalls.
* Jobs run on a bounded thread pool so FastAPI request threads never block.
* All workflow state lives in the database, so after a restart interrupted
  executions are marked failed and their tasks re-queued (recovery).
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import (
    DeploymentStatus,
    ExecutionStatus,
    ProjectStatus,
    ReviewStatus,
    TaskStatus,
    UserActionType,
)
from app.database.session import session_scope
from app.execution import process_manager
from app.models.agent import Agent
from app.models.base import utcnow
from app.models.execution import AgentExecution
from app.models.project import Project
from app.models.review import CodeReview, Deployment
from app.models.task import Task

logger = logging.getLogger(__name__)

_PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}
ACTIVE_PROJECT_STATUSES = [
    ProjectStatus.ANALYZING, ProjectStatus.PLANNING, ProjectStatus.IN_PROGRESS,
    ProjectStatus.AWAITING_APPROVAL, ProjectStatus.AWAITING_DEPLOYMENT_APPROVAL,
]


class ExecutionEngine:
    def __init__(self) -> None:
        self._pool: ThreadPoolExecutor | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._active_reviews: set[str] = set()
        self._tick_lock = threading.Lock()
        self.inline = False
        self.started = False

    # -- lifecycle ---------------------------------------------------------------
    def start(self, *, inline: bool = False, scheduler: bool | None = None) -> None:
        settings = get_settings()
        self.inline = inline
        self._stop.clear()
        if not inline:
            self._pool = ThreadPoolExecutor(max_workers=max(2, settings.max_concurrent_executions + 2), thread_name_prefix="agentforge")
        self.recover()
        run_scheduler = settings.enable_scheduler if scheduler is None else scheduler
        if run_scheduler and not inline:
            self._thread = threading.Thread(target=self._loop, name="agentforge-scheduler", daemon=True)
            self._thread.start()
        self.started = True
        logger.info("execution engine started (inline=%s, scheduler=%s)", inline, run_scheduler and not inline)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)
        self._pool, self._thread, self.started = None, None, False

    def _loop(self) -> None:
        interval = get_settings().scheduler_interval_seconds
        while not self._stop.wait(interval):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - keep the scheduler alive, but log loudly
                logger.exception("scheduler tick failed")

    # -- job submission -------------------------------------------------------------
    def submit(self, fn: Callable[..., Any], *args: Any) -> None:
        def _job() -> None:
            try:
                fn(*args)
            except Exception:  # noqa: BLE001
                logger.exception("background job %s failed", getattr(fn, "__name__", fn))

        if self.inline or self._pool is None:
            _job()
        else:
            self._pool.submit(_job)

    def submit_after_commit(self, db: Session, fn: Callable[..., Any], *args: Any) -> None:
        """Schedule a job once the caller's transaction is committed (so the job sees the data)."""
        event.listen(db, "after_commit", lambda _s: self.submit(fn, *args), once=True)

    # -- recovery --------------------------------------------------------------------
    def recover(self) -> None:
        from app.services.task_service import set_status

        with session_scope() as db:
            n = 0
            for ex in db.scalars(select(AgentExecution).where(AgentExecution.status.in_(
                    [ExecutionStatus.QUEUED, ExecutionStatus.RUNNING, ExecutionStatus.WAITING]))):
                ex.status, ex.error, ex.ended_at = ExecutionStatus.FAILED, "Interrupted by application restart", utcnow()
                n += 1
            for t in db.scalars(select(Task).where(Task.status == TaskStatus.IN_PROGRESS)):
                set_status(db, t, TaskStatus.READY, detail="recovered after restart")
            for r in db.scalars(select(CodeReview).where(CodeReview.status == ReviewStatus.RUNNING)):
                r.status, r.summary = ReviewStatus.ERROR, "Interrupted by application restart; review will re-run"
            for d in db.scalars(select(Deployment).where(Deployment.status == DeploymentStatus.RUNNING)):
                d.status, d.result = DeploymentStatus.FAILED, "Interrupted by application restart"
            if n:
                logger.warning("recovered %d interrupted execution(s)", n)

    # -- scheduling ------------------------------------------------------------------
    def tick(self) -> None:
        if not self._tick_lock.acquire(blocking=False):
            return
        try:
            self._tick()
        finally:
            self._tick_lock.release()

    def _tick(self) -> None:
        from app.agents.orchestrator import create_execution, run_task_execution
        from app.services.task_service import promote_ready_tasks, set_status
        from app.services.user_action_service import create_action
        from app.workflows.development_workflow import check_project_completion, detect_stall

        settings = get_settings()
        launches: list[str] = []
        reviews: list[str] = []
        with session_scope() as db:
            running_total = db.scalar(select(func.count()).select_from(AgentExecution).where(
                AgentExecution.status.in_([ExecutionStatus.QUEUED, ExecutionStatus.RUNNING]))) or 0
            capacity = settings.max_concurrent_executions - running_total
            projects = db.scalars(select(Project).where(Project.status.in_(ACTIVE_PROJECT_STATUSES))).all()
            for project in projects:
                promote_ready_tasks(db, project.id)
                psettings = project.settings or {}
                # Reviews (quality gates) for tasks awaiting review.
                for t in db.scalars(select(Task).where(Task.project_id == project.id, Task.status == TaskStatus.AWAITING_REVIEW)):
                    if (t.context or {}).get("review_pending") and t.id not in self._active_reviews:
                        with self._lock:
                            self._active_reviews.add(t.id)
                        reviews.append(t.id)
                if not psettings.get("auto_run", True):
                    continue
                running = db.scalar(select(func.count()).select_from(AgentExecution).where(
                    AgentExecution.project_id == project.id,
                    AgentExecution.status.in_([ExecutionStatus.QUEUED, ExecutionStatus.RUNNING]))) or 0
                slots = min(int(psettings.get("max_parallel_tasks", 2)) - running, capacity)
                ready = sorted(
                    db.scalars(select(Task).where(Task.project_id == project.id, Task.status == TaskStatus.READY)).all(),
                    key=lambda t: (_PRIORITY_RANK.get(t.priority, 2), t.created_at),
                )
                for t in ready:
                    agent = db.get(Agent, t.assigned_agent_id) if t.assigned_agent_id else None
                    if t.assigned_to_user or agent is None:
                        t.assigned_to_user = True
                        set_status(db, t, TaskStatus.AWAITING_HUMAN, detail="assigned to user")
                        create_action(db, project.id, UserActionType.TASK, f"Your task {t.key}: {t.title}",
                                      t.description + ("\n\nAcceptance criteria:\n" + "\n".join(f"- {c}" for c in t.acceptance_criteria)
                                                       if t.acceptance_criteria else ""),
                                      task_id=t.id, priority=t.priority, dedupe_key=f"usertask:{t.id}")
                        continue
                    if not agent.enabled:
                        t.context = {**(t.context or {}), "blocked_reason": "agent_disabled"}
                        set_status(db, t, TaskStatus.BLOCKED, detail=f"agent {agent.name} is disabled")
                        create_action(db, project.id, UserActionType.INPUT, f"{t.key} assigned to disabled agent",
                                      f"Enable {agent.name} or reassign the task, then respond to retry.",
                                      task_id=t.id, priority="medium", payload={"retry_task": True}, dedupe_key=f"disabled:{t.id}")
                        continue
                    if slots <= 0:
                        break
                    ex = create_execution(db, t, agent)
                    launches.append(ex.id)
                    slots -= 1
                    capacity -= 1
                detect_stall(db, project)
                check_project_completion(db, project)
        for ex_id in launches:
            self.submit(run_task_execution, ex_id)
        for task_id in reviews:
            self.submit(self._review_job, task_id)

    def _review_job(self, task_id: str) -> None:
        from app.workflows.review_workflow import run_review

        try:
            run_review(task_id)
        finally:
            with self._lock:
                self._active_reviews.discard(task_id)

    # -- control -----------------------------------------------------------------------
    def cancel_execution(self, db: Session, ex: AgentExecution) -> None:
        ex.cancel_requested = True
        process_manager.cancel_running(f"exec:{ex.id}")

    def run_task_now(self, db: Session, task: Task, agent: Agent, actor: str = "user") -> AgentExecution:
        from app.agents.orchestrator import create_execution, run_task_execution

        ex = create_execution(db, task, agent, triggered_by=actor)
        self.submit_after_commit(db, run_task_execution, ex.id)
        return ex


engine = ExecutionEngine()
