"""Deployment preparation (agent) and execution (only after human approval)."""
from __future__ import annotations

import shutil
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import DeploymentStatus, ProjectStatus, ReviewStatus, UserActionType
from app.core.events import event_bus
from app.database.session import session_scope
from app.execution.process_manager import run_command
from app.execution.test_runner import detect_build_commands, detect_test_commands
from app.execution.workspace_manager import Workspace
from app.models.base import utcnow
from app.models.execution import GeneratedFile
from app.models.project import Project
from app.models.review import CodeReview, Deployment
from app.models.task import Task
from app.services.audit_service import audit
from app.services.user_action_service import create_action


def prepare_deployment(db: Session, project: Project, task: Task) -> Deployment:
    ws = Workspace(project.workspace_path)
    paths = sorted({p for p in db.scalars(select(GeneratedFile.path).where(GeneratedFile.task_id == task.id))})
    data = (task.context or {}).get("result_data") or {}
    target = "docker_compose" if (ws.root / "docker-compose.yml").exists() or (ws.root / "compose.yaml").exists() else "local"
    reviews = db.scalars(select(CodeReview).where(CodeReview.project_id == project.id)).all()
    readiness = {
        "reviews_total": len(reviews),
        "reviews_failed_latest": sum(1 for r in _latest_per_task(reviews) if r.status == ReviewStatus.FAILED),
        "docker_available": shutil.which("docker") is not None,
        "compose_file": target == "docker_compose",
    }
    dep = Deployment(
        project_id=project.id, task_id=task.id, target=target, status=DeploymentStatus.AWAITING_APPROVAL,
        config_files=paths, environment_requirements=[str(x) for x in data.get("environment_requirements") or []],
        readiness=readiness,
    )
    db.add(dep)
    db.flush()
    create_action(
        db, project.id, UserActionType.DEPLOYMENT_APPROVAL, f"Approve deployment of {project.name}",
        f"The DevOps agent prepared a **{target}** deployment ({len(paths)} configuration file(s)).\n\n"
        f"Readiness: {readiness}\n\nApproving runs the deployment on this machine. Choose the target in your response "
        "(docker_compose or local).",
        task_id=task.id, priority="high", payload={"deployment_id": dep.id}, options=["docker_compose", "local"],
    )
    project.status = ProjectStatus.AWAITING_DEPLOYMENT_APPROVAL
    event_bus.publish("deployment.updated", {"id": dep.id, "status": dep.status}, project.id)
    return dep


def _latest_per_task(reviews: list[CodeReview]) -> list[CodeReview]:
    latest: dict[str | None, CodeReview] = {}
    for r in sorted(reviews, key=lambda r: r.created_at):
        latest[r.task_id] = r
    return list(latest.values())


def execute_deployment(deployment_id: str) -> None:
    """Background job; only scheduled from an approved DEPLOYMENT_APPROVAL user action."""
    with session_scope() as db:
        dep = db.get(Deployment, deployment_id)
        if dep is None or dep.status != DeploymentStatus.APPROVED:
            return
        project = db.get(Project, dep.project_id)
        assert project is not None
        ws = Workspace(project.workspace_path)
        dep.status = DeploymentStatus.RUNNING
        db.commit()
        event_bus.publish("deployment.updated", {"id": dep.id, "status": dep.status}, project.id)
        start = time.monotonic()
        logs: list[str] = []
        ok = True
        if dep.target == "docker_compose":
            if not shutil.which("docker"):
                ok = False
                logs.append("Docker is not installed or not on PATH; cannot run docker compose.")
            else:
                for argv, net in ((["docker", "compose", "config", "-q"], False), (["docker", "compose", "up", "-d", "--build"], True)):
                    r = run_command(argv, ws.root, timeout=1800, allow_network=net, run_key=f"deploy:{dep.id}")
                    logs.append(f"$ {' '.join(argv)}\n{r.output or r.error or ''}\n(exit {r.exit_code})")
                    if not r.ok:
                        ok = False
                        break
        else:
            cmds = detect_build_commands(ws) + detect_test_commands(ws)
            ran = 0
            for c in cmds:
                if c.skip_reason:
                    logs.append(f"SKIPPED {c.name}: {c.skip_reason}")
                    continue
                cwd = ws.resolve(c.workdir) if c.workdir != "." else ws.root
                r = run_command(c.argv, cwd, run_key=f"deploy:{dep.id}")
                ran += 1
                logs.append(f"$ {' '.join(c.argv)}  [{c.workdir}]\n{r.output[-5000:] or r.error or ''}\n(exit {r.exit_code})")
                ok = ok and r.ok
            if ran == 0:
                logs.append("No runnable build or test commands were found; local deployment verified configuration only.")
            logs.append("Local deployment: components validated in place. Start them with the commands in deployment/README.md.")
        dep.logs = "\n\n".join(logs)[-100_000:]
        dep.duration_seconds = round(time.monotonic() - start, 1)
        dep.status = DeploymentStatus.SUCCEEDED if ok else DeploymentStatus.FAILED
        dep.result = "Deployment succeeded" if ok else "Deployment failed – see logs"
        audit(db, f"deployment.{dep.status}", project_id=project.id, target_type="deployment", target_id=dep.id,
              detail={"target": dep.target})
        if ok:
            project.status = ProjectStatus.IN_PROGRESS
            from app.workflows.development_workflow import check_project_completion

            check_project_completion(db, project)
        else:
            project.status = ProjectStatus.IN_PROGRESS
            create_action(db, project.id, UserActionType.ESCALATION, "Deployment failed",
                          f"{dep.result}. Review the deployment logs, fix the issue and approve a new deployment from the Deployment screen.",
                          priority="high", payload={"deployment_id": dep.id})
        event_bus.publish("deployment.updated", {"id": dep.id, "status": dep.status}, project.id)
        dep.updated_at = utcnow()
