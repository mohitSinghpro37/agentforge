"""API-level tests for providers, agents, tasks, dependencies, approvals and failure reporting."""
from __future__ import annotations

from app.agents.actions import ActionApplier
from app.agents.protocol import AgentAction
from app.database.session import SessionLocal
from app.execution.workspace_manager import Workspace
from app.models.agent import Agent
from app.models.execution import AgentExecution
from app.models.project import Project
from tests.conftest import run_until_idle


def _project(client, name: str) -> dict:  # type: ignore[no-untyped-def]
    r = client.post("/api/projects", json={"name": name, "tech_stack": {"backend": "Python / FastAPI"}})
    assert r.status_code == 201, r.text
    return r.json()


def _agent(client, slug: str) -> dict:  # type: ignore[no-untyped-def]
    return next(a for a in client.get("/api/agents").json() if a["slug"] == slug and a["project_id"] is None)


def test_health_and_seed(client) -> None:  # type: ignore[no-untyped-def]
    assert client.get("/api/health").json()["status"] == "ok"
    slugs = {a["slug"] for a in client.get("/api/agents").json()}
    assert {"requirement_analyst", "project_manager", "backend_developer", "security_engineer", "devops_engineer"} <= slugs
    types = {t["type"] for t in client.get("/api/providers/types").json()}
    assert {"anthropic", "claude_code_cli", "openai", "azure_openai", "groq", "gemini", "ollama", "openai_compatible", "mock"} <= types


def test_provider_api_never_returns_key(client) -> None:  # type: ignore[no-untyped-def]
    secret = "sk-unit-test-secret-0123456789"
    r = client.post("/api/providers", json={"name": "OpenAI test", "provider_type": "openai", "api_key": secret,
                                            "default_model": "some-model"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["has_credentials"] and body["credential_source"] == "stored"
    pid = body["id"]
    for resp in (client.get(f"/api/providers/{pid}"), client.get("/api/providers"), client.get(f"/api/projects")):
        assert secret not in resp.text
    audit_text = client.get("/api/settings").text
    assert secret not in audit_text
    r = client.patch(f"/api/providers/{pid}", json={"clear_api_key": True})
    assert r.json()["has_credentials"] is False
    assert client.delete(f"/api/providers/{pid}").status_code == 204


def test_provider_unknown_type_rejected(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post("/api/providers", json={"name": "Bogus", "provider_type": "not-a-provider"})
    assert r.status_code in (400, 422)


def test_mock_provider_connection_test(client) -> None:  # type: ignore[no-untyped-def]
    mock = next(p for p in client.get("/api/providers").json()["providers"] if p["provider_type"] == "mock")
    r = client.post(f"/api/providers/{mock['id']}/test")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_unreachable_provider_is_reported_not_faked(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post("/api/providers", json={"name": "Dead Ollama", "provider_type": "ollama",
                                            "base_url": "http://127.0.0.1:9", "default_model": "llama3"})
    assert r.status_code == 201, r.text
    prov = r.json()
    test = client.post(f"/api/providers/{prov['id']}/test").json()
    assert test["ok"] is False and "cannot connect" in test["message"]

    proj = _project(client, "Provider failure")
    dev = _agent(client, "backend_developer")
    r = client.put(f"/api/projects/{proj['id']}/agents/{dev['id']}/config", json={"provider_id": prov["id"]})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/projects/{proj['id']}/tasks", json={
        "title": "Build endpoint", "task_type": "backend", "assigned_agent_id": dev["id"], "status": "ready"})
    assert r.status_code == 201, r.text
    task = r.json()
    r = client.post(f"/api/tasks/{task['id']}/run")
    assert r.status_code == 200, r.text
    task = client.get(f"/api/tasks/{task['id']}").json()
    assert task["status"] == "blocked"
    execs = client.get(f"/api/tasks/{task['id']}/executions").json()
    assert execs[0]["status"] == "failed" and execs[0]["error"]
    actions = client.get("/api/actions", params={"project_id": proj["id"]}).json()
    assert any("provider" in a["title"].lower() for a in actions)
    assert not client.get(f"/api/tasks/{task['id']}/files").json()


def test_custom_agent_lifecycle(client) -> None:  # type: ignore[no-untyped-def]
    r = client.post("/api/agents", json={"name": "Performance Engineer", "role": "performance_engineer",
                                         "description": "Load testing", "task_types": ["testing"]})
    assert r.status_code == 201, r.text
    agent = r.json()
    assert not agent["is_builtin"]
    assert client.post(f"/api/agents/{agent['id']}/disable").json()["enabled"] is False
    assert client.post(f"/api/agents/{agent['id']}/enable").json()["enabled"] is True
    r = client.patch(f"/api/agents/{agent['id']}", json={"temperature": 0.5, "skills": ["k6"]})
    assert r.json()["skills"] == ["k6"]
    clone = client.post(f"/api/agents/{agent['id']}/clone").json()
    assert clone["id"] != agent["id"] and clone["slug"] != agent["slug"]
    assert client.delete(f"/api/agents/{clone['id']}").status_code == 204
    assert client.delete(f"/api/agents/{agent['id']}").status_code == 204
    builtin = _agent(client, "code_reviewer")
    assert client.delete(f"/api/agents/{builtin['id']}").status_code in (400, 409)


def test_task_dependencies_and_cycles(client) -> None:  # type: ignore[no-untyped-def]
    proj = _project(client, "Deps")
    a = client.post(f"/api/projects/{proj['id']}/tasks", json={"title": "A", "task_type": "backend", "review_required": True}).json()
    b = client.post(f"/api/projects/{proj['id']}/tasks", json={"title": "B", "depends_on": [a["id"]]}).json()
    assert a["id"] in b["depends_on"]
    r = client.post(f"/api/tasks/{a['id']}/dependencies", json={"depends_on_id": b["id"]})
    assert r.status_code in (400, 409), r.text
    r = client.post(f"/api/tasks/{a['id']}/dependencies", json={"depends_on_id": a["id"]})
    assert r.status_code in (400, 409)
    r = client.post(f"/api/tasks/{a['id']}/status", json={"status": "completed"})
    assert r.status_code == 409, "a task that requires review cannot be completed without passing quality gates"
    assert client.post(f"/api/tasks/{a['id']}/approve").status_code == 409
    r = client.post(f"/api/tasks/{b['id']}/status", json={"status": "not-a-status"})
    assert r.status_code in (400, 422)


def test_overwrite_of_user_file_requires_approval(client) -> None:  # type: ignore[no-untyped-def]
    proj = _project(client, "Overwrite")
    ws = Workspace(proj["workspace_path"])
    ws.write_text("README.md", "user content\n")
    with SessionLocal() as db:
        project = db.get(Project, proj["id"])
        agent = db.get(Agent, _agent(client, "backend_developer")["id"])
        ex = AgentExecution(project_id=project.id, agent_id=agent.id, agent_name=agent.name, status="running")
        db.add(ex)
        db.flush()
        report = ActionApplier(db, project, None, agent, ex).apply_all([
            AgentAction(type="write_file", path="README.md", content="agent content"),
            AgentAction(type="write_file", path="src/new.py", content="x = 1\n"),
            AgentAction(type="write_file", path="../escape.py", content="bad"),
            AgentAction(type="run_command", command=["rm", "-rf", "."]),
            AgentAction(type="run_command", command=["npm", "install"]),
        ])
        db.commit()
    assert ws.read_text("README.md") == "user content\n"
    assert ws.read_text("src/new.py") == "x = 1\n"
    assert report.files_written == ["src/new.py"]
    assert report.pending_approvals == 2  # overwrite + npm install
    assert any("escape" in p or "outside" in p.lower() for p in report.problems)
    assert any("denied" in p for p in report.problems)
    actions = client.get("/api/actions", params={"project_id": proj["id"]}).json()
    overwrite = next(a for a in actions if a["action_type"] == "file_overwrite")
    r = client.post(f"/api/actions/{overwrite['id']}/respond", json={"decision": "approved"})
    assert r.status_code == 200, r.text
    assert ws.read_text("README.md") == "agent content"


def test_permissions_restrict_actions(client) -> None:  # type: ignore[no-untyped-def]
    proj = _project(client, "Perms")
    with SessionLocal() as db:
        project = db.get(Project, proj["id"])
        reviewer = db.get(Agent, _agent(client, "code_reviewer")["id"])
        ex = AgentExecution(project_id=project.id, agent_id=reviewer.id, agent_name=reviewer.name, status="running")
        db.add(ex)
        db.flush()
        report = ActionApplier(db, project, None, reviewer, ex).apply_all(
            [AgentAction(type="write_file", path="x.py", content="x")])
        db.rollback()
    assert not report.files_written and any("permission" in p for p in report.problems)


def test_requirements_need_explicit_approval_and_reject_reanalyzes(client) -> None:  # type: ignore[no-untyped-def]
    proj = _project(client, "Approval flow")
    pid = proj["id"]
    doc = b"# Notes\n- Members must be able to create a booking.\n- Admins can cancel any booking.\n"
    assert client.post(f"/api/projects/{pid}/documents", files={"file": ("n.md", doc, "text/markdown")}).status_code == 201
    assert client.post(f"/api/projects/{pid}/start").status_code == 200
    run_until_idle(client, pid, max_ticks=3)
    versions = client.get(f"/api/projects/{pid}/requirements/versions").json()
    assert versions[0]["status"] == "pending_approval"
    r = client.post(f"/api/projects/{pid}/requirements/versions/{versions[0]['id']}/approve",
                    json={"approved": False, "comment": "Also cover booking reminders."})
    assert r.status_code == 200, r.text
    run_until_idle(client, pid, max_ticks=3)
    versions = client.get(f"/api/projects/{pid}/requirements/versions").json()
    assert len(versions) >= 2
    assert {v["status"] for v in versions} >= {"rejected", "pending_approval"}
    # No tasks beyond analysis exist before approval.
    tasks = client.get(f"/api/projects/{pid}/tasks").json()
    assert all(t["task_type"] in ("requirement_analysis",) for t in tasks)


def test_dashboard_reflects_database(client) -> None:  # type: ignore[no-untyped-def]
    before = client.get("/api/dashboard").json()
    _project(client, "Dash count")
    after = client.get("/api/dashboard").json()
    assert after["projects"]["total"] == before["projects"]["total"] + 1


def test_path_traversal_in_file_api(client) -> None:  # type: ignore[no-untyped-def]
    proj = _project(client, "Files")
    r = client.get(f"/api/projects/{proj['id']}/files/content", params={"path": "../../etc/passwd"})
    assert r.status_code in (400, 403, 404)


def test_builtin_agents_follow_default_provider(client) -> None:  # type: ignore[no-untyped-def]
    agents = [a for a in client.get("/api/agents").json() if a["is_builtin"]]
    assert agents and all(a["provider_id"] is None and a["model_name"] is None for a in agents)


def test_sample_project_is_pinned_to_mock(client) -> None:  # type: ignore[no-untyped-def]
    p = client.post("/api/settings/sample-project").json()
    rows = client.get(f"/api/projects/{p['id']}/agents").json()
    mock = next(x for x in client.get("/api/providers").json()["providers"] if x["provider_type"] == "mock")
    assigned = [r for r in rows if r["assigned"]]
    assert assigned and all(r["override"] and r["override"]["provider_id"] == mock["id"] for r in assigned)
