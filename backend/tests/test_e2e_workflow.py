"""Complete lifecycle with the mock provider: create -> upload -> analyze -> approve -> plan ->
develop -> quality gates -> deploy approval -> completion."""
from __future__ import annotations

from pathlib import Path

from tests.conftest import run_until_idle

SAMPLE = Path(__file__).resolve().parents[1] / "app" / "samples" / "task_tracker_requirements.md"


def _auto_answer(action: dict) -> dict | None:
    t = action["action_type"]
    if t in ("requirements_approval", "requirement_change_approval", "architecture_approval", "file_overwrite", "command_approval"):
        return {"decision": "approved", "response": "ok"}
    if t == "deployment_approval":
        return {"decision": "approved", "response": "local", "data": {"target": "local"}}
    if t == "clarification":
        return {"response": "Not required for the first release."}
    if t == "approval":
        return {"decision": "approved"}
    return None


def test_full_project_lifecycle(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post("/api/projects", json={
        "name": "E2E Tracker", "description": "test",
        "tech_stack": {"frontend": "React", "backend": "Python / FastAPI", "database": "SQLite", "architecture": "Layered"},
    })
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    r = client.post(f"/api/projects/{pid}/documents", files={"file": ("reqs.md", SAMPLE.read_bytes(), "text/markdown")})
    assert r.status_code == 201, r.text
    assert "Team Task Tracker" in r.json()["text_preview"]

    assert client.post(f"/api/projects/{pid}/start").status_code == 200
    run_until_idle(client, pid, max_ticks=3)

    project = client.get(f"/api/projects/{pid}").json()
    assert project["status"] == "awaiting_requirements_approval"
    versions = client.get(f"/api/projects/{pid}/requirements/versions").json()
    assert versions and versions[0]["status"] == "pending_approval"
    items = client.get(f"/api/projects/{pid}/requirements").json()
    assert any(i["category"] == "functional" for i in items)
    actions = client.get("/api/actions", params={"project_id": pid}).json()
    assert any(a["action_type"] == "requirements_approval" for a in actions)

    # Nothing proceeds without approval (no invented approvals).
    run_until_idle(client, pid, max_ticks=3)
    assert client.get(f"/api/projects/{pid}").json()["status"] == "awaiting_requirements_approval"

    r = client.post(f"/api/projects/{pid}/requirements/versions/{versions[0]['id']}/approve", json={"approved": True})
    assert r.status_code == 200, r.text

    run_until_idle(client, pid, max_ticks=80, answer=_auto_answer)

    project = client.get(f"/api/projects/{pid}").json()
    tasks = client.get(f"/api/projects/{pid}/tasks").json()
    summary = {t["key"]: (t["title"], t["status"]) for t in tasks}
    assert project["status"] == "completed", (project["status"], summary)
    assert all(t["status"] in ("completed", "cancelled") for t in tasks), summary

    files = {f["path"] for f in client.get(f"/api/projects/{pid}/files").json()["files"]}
    for expected in ("backend/app/main.py", "frontend/src/App.tsx", "docs/architecture.md", "database/schema.sql", "docker-compose.yml"):
        assert expected in files, files

    reviews = client.get(f"/api/projects/{pid}/reviews").json()
    assert reviews and all(r["status"] in ("passed", "failed") for r in reviews)
    backend_review = next(r for r in reviews if (r["task_title"] or "").startswith("Implement backend"))
    stages = {s["stage"]: s["status"] for s in backend_review["stages"]}
    assert stages["syntax_validation"] == "passed", backend_review
    assert stages["unit_test_validation"] == "passed", backend_review

    runs = client.get(f"/api/projects/{pid}/test-runs").json()
    assert any(t["status"] == "passed" and "pytest" in t["command"] for t in runs["tests"])

    deps = client.get(f"/api/projects/{pid}/deployments").json()
    assert deps[0]["status"] == "succeeded", deps[0]

    msgs = client.get("/api/messages", params={"project_id": pid}).json()
    assert any(m["message_type"] == "decision" for m in msgs)
    execs = client.get("/api/executions", params={"project_id": pid}).json()
    assert all(e["provider_type"] == "mock" for e in execs if e["provider_type"])

    dash = client.get("/api/dashboard").json()
    assert dash["projects"]["completed"] >= 1
