"""Test fixtures: isolated data dir, inline (synchronous) execution engine, mock provider."""
from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="agentforge-test-"))
os.environ["AGENTFORGE_DATA_DIR"] = str(_TMP / "data")
os.environ["AGENTFORGE_ENABLE_SCHEDULER"] = "false"
os.environ["AGENTFORGE_LOG_JSON"] = "false"
os.environ["AGENTFORGE_LOG_LEVEL"] = "WARNING"
os.environ.pop("ANTHROPIC_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.execution.engine import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        engine.stop()
        engine.start(inline=True, scheduler=False)
        yield c
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture
def settings():  # type: ignore[no-untyped-def]
    return get_settings()


def run_until_idle(client: TestClient, project_id: str, *, max_ticks: int = 60, answer=None) -> None:  # type: ignore[no-untyped-def]
    """Drive the scheduler synchronously; optionally answer pending user actions with ``answer(action)``."""
    for _ in range(max_ticks):
        engine.tick()
        if answer is not None:
            pending = client.get("/api/actions", params={"project_id": project_id}).json()
            for a in pending:
                body = answer(a)
                if body is not None:
                    r = client.post(f"/api/actions/{a['id']}/respond", json=body)
                    assert r.status_code == 200, r.text
        p = client.get(f"/api/projects/{project_id}").json()
        if p["status"] in ("completed", "failed", "cancelled"):
            return
