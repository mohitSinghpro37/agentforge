"""Workflow edge cases: requirement changes, budgets, cancellation, paused projects."""
from __future__ import annotations

from app.execution.engine import engine
from tests.conftest import run_until_idle

DOC = b"# Library\n- Members must be able to borrow a book.\n- Librarians must be able to add a book to the catalogue.\n"
CHANGE = b"# Library v2\n- Members must be able to reserve a book that is on loan.\n"


def _project(client, name: str, **settings) -> str:  # type: ignore[no-untyped-def]
    r = client.post("/api/projects", json={"name": name, "tech_stack": {"backend": "Python / FastAPI", "frontend": "React"},
                                           "settings": settings})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _analyze_and_approve(client, pid: str) -> None:  # type: ignore[no-untyped-def]
    assert client.post(f"/api/projects/{pid}/documents", files={"file": ("r.md", DOC, "text/markdown")}).status_code == 201
    assert client.post(f"/api/projects/{pid}/start").status_code == 200
    run_until_idle(client, pid, max_ticks=3)
    for t in client.get(f"/api/projects/{pid}/tasks").json():
        if t["status"] == "ready":  # auto_run disabled: run analysis explicitly
            assert client.post(f"/api/tasks/{t['id']}/run").status_code == 200
    v = client.get(f"/api/projects/{pid}/requirements/versions").json()[0]
    assert v["status"] == "pending_approval"
    assert client.post(f"/api/projects/{pid}/requirements/versions/{v['id']}/approve", json={"approved": True}).status_code == 200


def test_requirement_change_produces_diff_and_needs_approval(client) -> None:  # type: ignore[no-untyped-def]
    pid = _project(client, "Change mgmt", auto_run=False)
    _analyze_and_approve(client, pid)
    engine.tick()
    approved = client.get(f"/api/projects/{pid}/requirements/versions").json()
    assert any(v["status"] == "approved" for v in approved)

    assert client.post(f"/api/projects/{pid}/documents", files={"file": ("r2.md", CHANGE, "text/markdown")}).status_code == 201
    r = client.post(f"/api/projects/{pid}/requirements/analyze", json={})
    assert r.status_code == 200 and r.json()["mode"] == "change", r.text
    task_id = r.json()["task_id"]
    assert client.post(f"/api/tasks/{task_id}/run").status_code == 200

    versions = client.get(f"/api/projects/{pid}/requirements/versions").json()
    latest = versions[0]
    assert latest["status"] == "pending_approval"
    summary = latest["change_summary"]
    assert summary and any("reserve" in (i.get("title") or "").lower() for i in summary["added"])
    # The previously approved version is untouched until the change is approved.
    assert any(v["status"] == "approved" for v in versions[1:])
    actions = client.get("/api/actions", params={"project_id": pid}).json()
    assert any(a["action_type"] == "requirement_change_approval" for a in actions)
    cmp = client.get(f"/api/projects/{pid}/requirements/compare",
                     params={"from_version": versions[1]["version_number"], "to_version": latest["version_number"]})
    assert cmp.status_code == 200, cmp.text


def test_token_budget_blocks_and_escalates(client) -> None:  # type: ignore[no-untyped-def]
    pid = _project(client, "Budget", task_token_budget=0)
    assert client.post(f"/api/projects/{pid}/documents", files={"file": ("r.md", DOC, "text/markdown")}).status_code == 201
    assert client.post(f"/api/projects/{pid}/start").status_code == 200
    run_until_idle(client, pid, max_ticks=2)
    tasks = client.get(f"/api/projects/{pid}/tasks").json()
    assert tasks[0]["status"] == "blocked"
    actions = client.get("/api/actions", params={"project_id": pid}).json()
    assert any("budget" in a["title"].lower() for a in actions)
    assert not client.get(f"/api/projects/{pid}/requirements/versions").json()


def test_paused_project_does_not_run(client) -> None:  # type: ignore[no-untyped-def]
    pid = _project(client, "Paused")
    assert client.post(f"/api/projects/{pid}/documents", files={"file": ("r.md", DOC, "text/markdown")}).status_code == 201
    assert client.post(f"/api/projects/{pid}/start").status_code == 200
    assert client.post(f"/api/projects/{pid}/pause").status_code == 200
    for _ in range(3):
        engine.tick()
    tasks = client.get(f"/api/projects/{pid}/tasks").json()
    assert all(t["status"] in ("ready", "backlog") for t in tasks)
    assert client.post(f"/api/tasks/{tasks[0]['id']}/run").status_code == 409
    assert client.post(f"/api/projects/{pid}/resume").status_code == 200
    run_until_idle(client, pid, max_ticks=3)
    assert client.get(f"/api/projects/{pid}").json()["status"] == "awaiting_requirements_approval"


def test_cancel_task(client) -> None:  # type: ignore[no-untyped-def]
    pid = _project(client, "Cancel", auto_run=False)
    t = client.post(f"/api/projects/{pid}/tasks", json={"title": "Throwaway"}).json()
    r = client.post(f"/api/tasks/{t['id']}/status", json={"status": "cancelled", "comment": "not needed"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    history = client.get(f"/api/tasks/{t['id']}/history").json()
    assert any(h["to_status"] == "cancelled" for h in history)


def test_agent_messages_are_persisted(client) -> None:  # type: ignore[no-untyped-def]
    pid = _project(client, "Messages", auto_run=False)
    r = client.post(f"/api/projects/{pid}/messages", json={"to": "solution_architect", "message_type": "information",
                                                           "content": "Which database fits best?"})
    assert r.status_code in (200, 201), r.text
    msgs = client.get("/api/messages", params={"project_id": pid}).json()
    assert any(m["content"] == "Which database fits best?" for m in msgs)
