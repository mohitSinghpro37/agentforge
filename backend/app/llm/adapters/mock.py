"""Deterministic mock provider for demonstrations and automated tests.

It does NOT call any model. It reads the task kind and context embedded in the
prompt and produces protocol-compliant responses using simple heuristics and
templates. Everything it produces is labelled as mock output. Code templates are
provided for Python/FastAPI backends and React frontends; for other stacks it
writes a clearly marked placeholder README rather than pretending.
"""
from __future__ import annotations

import json
import re
import textwrap
from typing import Any

from app.agents.protocol import extract_context, extract_task_kind
from app.llm.base_provider import BaseProvider, LLMRequest, LLMResponse, ProviderCapabilities, TokenUsage

MOCK_NOTE = "[mock provider] Deterministic template output, not produced by an LLM."


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "item"


def _singular(word: str) -> str:
    w = word.strip()
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("sses"):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


_STOP = {"it", "them", "this", "that", "data", "information", "system", "user", "users", "account", "accounts",
         "the", "a", "an", "their", "and", "or", "to", "new", "all", "any", "own", "details", "list", "status"}


def extract_entities(text: str) -> list[str]:
    found: list[str] = []
    section = re.search(r"(?im)^#*\s*(?:data\s+)?entities\s*:?\s*$(.*?)(?:^\s*#|\Z)", text, re.DOTALL | re.MULTILINE)
    if section:
        for m in re.finditer(r"(?m)^\s*[-*]\s*([A-Za-z][A-Za-z ]{1,30}?)\s*(?::|-|$)", section.group(1)):
            found.append(m.group(1).strip())
    for m in re.finditer(
        r"(?i)\b(?:manage|create|edit|update|delete|view|track|list|browse|assign|book|order|submit)\s+"
        r"(?:their\s+|the\s+|a\s+|an\s+|new\s+|own\s+)*([a-z]{3,20})",
        text,
    ):
        found.append(m.group(1))
    out: list[str] = []
    for f in found:
        name = _singular(f.split()[0]).capitalize()
        if name.lower() in _STOP or name in out:
            continue
        out.append(name)
    return out[:5]


_NFR_KEYWORDS = ("performance", "response time", "latency", "availability", "uptime", "scalab", "concurrent",
                 "secure", "encrypt", "gdpr", "accessib", "wcag", "backup", "audit", "reliab", "within ")
_SECURITY_KEYWORDS = ("auth", "login", "log in", "sign in", "signin", "password", "permission", "role", "encrypt", "secure", "token", "gdpr")
_INTEGRATION_KEYWORDS = ("integrat", "third-party", "third party", "api ", "webhook", "stripe", "paypal",
                         "sms gateway", "oauth", "sso", "external system", "external service")
_ROLE_RE = re.compile(r"(?i)\b(admin(?:istrator)?s?|managers?|customers?|guests?|members?|staff|operators?|viewers?|editors?|end users?)\b")


def _sentences(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        line = line.strip().lstrip("-*•0123456789.) ").strip()
        if not line or line.startswith("#"):
            continue
        parts += [s.strip() for s in re.split(r"(?<=[.!?])\s+", line) if len(s.strip()) > 12]
    return parts


def analyze_requirements_text(text: str) -> dict[str, Any]:
    sents = _sentences(text)
    functional, nfr, security, integrations, business_rules = [], [], [], [], []
    for s in sents:
        low = s.lower()
        is_req = bool(re.search(r"\b(must|shall|should|will be able to|can|needs? to|allow)\b", low))
        if any(k in low for k in _SECURITY_KEYWORDS) and is_req:
            security.append(s)
        if any(k in low for k in _NFR_KEYWORDS) and is_req:
            nfr.append(s)
        elif any(k in low for k in _INTEGRATION_KEYWORDS) and is_req:
            integrations.append(s)
        elif re.search(r"\b(only|cannot|must not|at most|at least|maximum|minimum|unless)\b", low):
            business_rules.append(s)
        elif is_req:
            functional.append(s)
    roles = sorted({_singular(m.group(1).lower()).title() for m in _ROLE_RE.finditer(text)})
    entities = extract_entities(text)

    def items(prefix: str, lst: list[str]) -> list[dict[str, Any]]:
        return [
            {"code": f"{prefix}-{i:03d}", "title": s[:120], "description": s, "priority": "high" if "must" in s.lower() else "medium",
             "source": "requirements document"}
            for i, s in enumerate(lst, 1)
        ]

    open_questions = []
    if not nfr:
        open_questions.append({"question": "No non-functional requirements (performance, availability, scalability) were found. What targets apply?", "priority": "medium"})
    if not roles:
        open_questions.append({"question": "Which user roles exist and what may each role do?", "priority": "high"})
    if not security:
        open_questions.append({"question": "How should users authenticate (e.g. username/password, SSO), and are there data-protection requirements?", "priority": "high"})
    if not entities:
        open_questions.append({"question": "Which business entities (data records) does the system manage?", "priority": "high"})
    if not functional:
        open_questions.append({"question": "The document contains no explicit functional requirements. Please describe the core features.", "priority": "high"})

    return {
        "business_requirements": {"summary": (sents[0] if sents else "No content extracted."), "goals": [s for s in sents[:3]]},
        "functional_requirements": items("FR", functional),
        "non_functional_requirements": items("NFR", nfr),
        "business_rules": items("BR", business_rules),
        "integrations": items("INT", integrations),
        "user_roles": [{"name": r, "permissions": []} for r in roles],
        "data_entities": [{"name": e, "attributes": []} for e in entities],
        "frontend_requirements": [f"Screens to list, create, edit and delete {e} records" for e in entities],
        "backend_requirements": [f"REST endpoints for {e} CRUD" for e in entities],
        "security_requirements": items("SEC", security),
        "technical_requirements": [],
        "assumptions": [],
        "dependencies": [],
        "open_questions": open_questions,
        "acceptance_criteria": [f"{r['code']}: {r['title']} is demonstrably implemented" for r in items("FR", functional)][:15],
    }


# --------------------------------------------------------------------------- code templates

def fastapi_backend(project: str, entities: list[str]) -> dict[str, str]:
    models, routes, tests = [], [], []
    for e in entities:
        s = _slug(e)
        models.append(textwrap.dedent(f'''
            class {e}In(BaseModel):
                name: str = Field(min_length=1, max_length=200)
                description: str = Field(default="", max_length=2000)


            class {e}(BaseModel):
                id: int
                name: str
                description: str
                created_at: datetime
            '''))
        routes.append(textwrap.dedent(f'''
            _{s}_store: dict[int, {e}] = {{}}


            @app.get("/api/{s}s", response_model=list[{e}], tags=["{e}"])
            def list_{s}s() -> list[{e}]:
                return list(_{s}_store.values())


            @app.post("/api/{s}s", response_model={e}, status_code=201, tags=["{e}"])
            def create_{s}(payload: {e}In) -> {e}:
                item = {e}(id=_next_id(), created_at=datetime.now(timezone.utc), **payload.model_dump())
                _{s}_store[item.id] = item
                return item


            @app.get("/api/{s}s/{{item_id}}", response_model={e}, tags=["{e}"])
            def get_{s}(item_id: int) -> {e}:
                if item_id not in _{s}_store:
                    raise HTTPException(status_code=404, detail="{e} not found")
                return _{s}_store[item_id]


            @app.put("/api/{s}s/{{item_id}}", response_model={e}, tags=["{e}"])
            def update_{s}(item_id: int, payload: {e}In) -> {e}:
                current = get_{s}(item_id)
                updated = current.model_copy(update=payload.model_dump())
                _{s}_store[item_id] = updated
                return updated


            @app.delete("/api/{s}s/{{item_id}}", status_code=204, tags=["{e}"])
            def delete_{s}(item_id: int) -> None:
                get_{s}(item_id)
                del _{s}_store[item_id]
            '''))
        tests.append(textwrap.dedent(f'''
            def test_{s}_crud() -> None:
                created = client.post("/api/{s}s", json={{"name": "First {e}"}})
                assert created.status_code == 201
                item_id = created.json()["id"]
                assert client.get(f"/api/{s}s/{{item_id}}").json()["name"] == "First {e}"
                assert client.put(f"/api/{s}s/{{item_id}}", json={{"name": "Renamed"}}).json()["name"] == "Renamed"
                assert client.delete(f"/api/{s}s/{{item_id}}").status_code == 204
                assert client.get(f"/api/{s}s/{{item_id}}").status_code == 404


            def test_{s}_validation() -> None:
                assert client.post("/api/{s}s", json={{"name": ""}}).status_code == 422
            '''))
    main = (
        f'"""{project} API ({MOCK_NOTE})"""\n'
        "from __future__ import annotations\n\n"
        "import itertools\nimport os\nfrom datetime import datetime, timezone\n\n"
        "from fastapi import FastAPI, HTTPException\nfrom fastapi.middleware.cors import CORSMiddleware\n"
        "from pydantic import BaseModel, Field\n\n"
        f'app = FastAPI(title="{project} API")\n'
        "app.add_middleware(\n    CORSMiddleware,\n"
        '    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),\n'
        '    allow_methods=["*"],\n    allow_headers=["*"],\n)\n'
        "_ids = itertools.count(1)\n\n\ndef _next_id() -> int:\n    return next(_ids)\n\n\n"
        '@app.get("/api/health")\ndef health() -> dict[str, str]:\n    return {"status": "ok"}\n'
        + "".join(models) + "".join(routes)
    )
    test_file = (
        "from fastapi.testclient import TestClient\n\nfrom app.main import app\n\nclient = TestClient(app)\n\n\n"
        "def test_health() -> None:\n    assert client.get(\"/api/health\").json() == {\"status\": \"ok\"}\n"
        + "".join(tests)
    )
    return {
        "backend/app/__init__.py": "",
        "backend/app/main.py": main,
        "backend/tests/__init__.py": "",
        "backend/tests/test_api.py": test_file,
        "backend/requirements.txt": "fastapi>=0.110\nuvicorn>=0.29\npydantic>=2\nhttpx>=0.27\npytest>=8\n",
        "backend/pytest.ini": "[pytest]\npythonpath = .\ntestpaths = tests\n",
        "backend/.env.example": "CORS_ORIGINS=http://localhost:5173\n",
    }


def react_frontend(project: str, entities: list[str]) -> dict[str, str]:
    e0 = entities[0]
    s0 = _slug(e0)
    pages = "\n".join(f'        <EntityPanel key="{_slug(e)}" title="{e}" resource="{_slug(e)}s" />' for e in entities)
    app = textwrap.dedent(f'''\
        // {MOCK_NOTE}
        import {{ useEffect, useState, type FormEvent }} from "react";

        const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

        interface Item {{ id: number; name: string; description: string; created_at: string }}

        function EntityPanel({{ title, resource }}: {{ title: string; resource: string }}) {{
          const [items, setItems] = useState<Item[]>([]);
          const [name, setName] = useState("");
          const [error, setError] = useState<string | null>(null);

          const load = () =>
            fetch(`${{API}}/api/${{resource}}`)
              .then((r) => r.json())
              .then(setItems)
              .catch(() => setError("Could not reach the API"));

          useEffect(() => {{ load(); }}, []);

          const submit = async (e: FormEvent) => {{
            e.preventDefault();
            if (!name.trim()) {{ setError("Name is required"); return; }}
            const r = await fetch(`${{API}}/api/${{resource}}`, {{
              method: "POST",
              headers: {{ "Content-Type": "application/json" }},
              body: JSON.stringify({{ name }}),
            }});
            if (!r.ok) {{ setError("Save failed"); return; }}
            setName(""); setError(null); load();
          }};

          const remove = async (id: number) => {{
            await fetch(`${{API}}/api/${{resource}}/${{id}}`, {{ method: "DELETE" }});
            load();
          }};

          return (
            <section className="panel">
              <h2>{{title}}</h2>
              <form onSubmit={{submit}}>
                <input aria-label={{`${{title}} name`}} value={{name}} onChange={{(e) => setName(e.target.value)}} />
                <button type="submit">Add</button>
              </form>
              {{error && <p role="alert">{{error}}</p>}}
              <ul>
                {{items.map((i) => (
                  <li key={{i.id}}>{{i.name}} <button onClick={{() => remove(i.id)}}>Delete</button></li>
                ))}}
              </ul>
            </section>
          );
        }}

        export default function App() {{
          return (
            <main>
              <h1>{project}</h1>
        {pages}
            </main>
          );
        }}
        ''')
    pkg = {
        "name": _slug(project).replace("_", "-") + "-frontend", "private": True, "version": "0.1.0", "type": "module",
        "scripts": {"dev": "vite", "build": "tsc -b && vite build", "test": "vitest run"},
        "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"},
        "devDependencies": {"@types/react": "^18.3.3", "@types/react-dom": "^18.3.0", "@vitejs/plugin-react": "^4.3.1",
                            "typescript": "^5.5.0", "vite": "^5.4.0", "vitest": "^2.0.0"},
    }
    return {
        "frontend/package.json": json.dumps(pkg, indent=2) + "\n",
        "frontend/index.html": f'<!doctype html>\n<html lang="en">\n  <head><meta charset="UTF-8" /><title>{project}</title></head>\n  <body><div id="root"></div><script type="module" src="/src/main.tsx"></script></body>\n</html>\n',
        "frontend/tsconfig.json": json.dumps({"compilerOptions": {"target": "ES2020", "module": "ESNext", "moduleResolution": "bundler", "jsx": "react-jsx", "strict": True, "types": ["vite/client"], "skipLibCheck": True, "noEmit": True}, "include": ["src"]}, indent=2) + "\n",
        "frontend/vite.config.ts": 'import { defineConfig } from "vite";\nimport react from "@vitejs/plugin-react";\n\nexport default defineConfig({ plugins: [react()] });\n',
        "frontend/src/main.tsx": 'import { StrictMode } from "react";\nimport { createRoot } from "react-dom/client";\nimport App from "./App";\nimport "./styles.css";\n\ncreateRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);\n',
        "frontend/src/App.tsx": app,
        "frontend/src/styles.css": "body { font-family: system-ui, sans-serif; margin: 2rem; }\n.panel { border: 1px solid #ddd; border-radius: 8px; padding: 1rem; margin-bottom: 1rem; }\n",
        "frontend/.env.example": "VITE_API_URL=http://localhost:8000\n",
        "frontend/src/App.test.ts": f'import {{ describe, it, expect }} from "vitest";\n\ndescribe("{e0} resource", () => {{\n  it("uses plural endpoint", () => {{\n    expect("{s0}s").toMatch(/s$/);\n  }});\n}});\n',
    }


def placeholder_code(area: str, tech: str, project: str) -> dict[str, str]:
    return {
        f"{area}/README.md": (
            f"# {project} – {area}\n\n> {MOCK_NOTE}\n\n"
            f"The mock provider has no code templates for **{tech}**. Configure a real LLM provider for the "
            f"{area} developer agent to generate this part of the project.\n"
        )
    }


# --------------------------------------------------------------------------- the provider

class MockProvider(BaseProvider):
    provider_type = "mock"
    display_name = "Mock (demo / tests)"
    requires_api_key = False
    capabilities = ProviderCapabilities(streaming=False, tool_calling=False, json_mode=True, list_models=True, local=True,
                                        usage_reporting=False)  # token counts are estimates
    suggested_models = ["mock-deterministic"]

    def complete(self, request: LLMRequest) -> LLMResponse:
        prompt = "\n".join(m.content for m in request.messages)
        kind = extract_task_kind(prompt) or "other"
        ctx = extract_context(prompt)
        handler = getattr(self, f"_kind_{kind}", self._kind_other)
        result = handler(ctx)
        result.setdefault("output", "")
        result["output"] = f"{MOCK_NOTE}\n\n{result['output']}".strip()
        text = json.dumps(result)
        # Token counts are character-based approximations; mark as not provider-reported.
        return LLMResponse(
            text=text, model=request.model or "mock-deterministic",
            usage=TokenUsage(len(prompt) // 4, len(text) // 4, reported=False), finish_reason="end_turn",
        )

    # -- helpers --------------------------------------------------------------
    @staticmethod
    def _stack(ctx: dict[str, Any]) -> dict[str, str]:
        return {k: str(v or "") for k, v in ((ctx.get("project") or {}).get("tech_stack") or {}).items()}

    @staticmethod
    def _entities(ctx: dict[str, Any]) -> list[str]:
        reqs = ctx.get("requirements") or {}
        ents = [e.get("name") for e in reqs.get("data_entities", []) if isinstance(e, dict) and e.get("name")]
        return [re.sub(r"[^A-Za-z]", "", e) or "Item" for e in ents][:5] or ["Item"]

    @staticmethod
    def _project_name(ctx: dict[str, Any]) -> str:
        return (ctx.get("project") or {}).get("name") or "Project"

    # -- task kinds -----------------------------------------------------------
    def _kind_requirement_analysis(self, ctx: dict[str, Any]) -> dict[str, Any]:
        text = "\n\n".join(d.get("text", "") for d in ctx.get("documents", []))
        analysis = analyze_requirements_text(text)
        n = len(analysis["functional_requirements"])
        return {
            "summary": f"Extracted {n} functional requirements and {len(analysis['open_questions'])} open questions.",
            "status": "completed",
            "output": "Requirement analysis produced by keyword heuristics.",
            "data": {"analysis": analysis},
        }

    def _kind_requirement_change(self, ctx: dict[str, Any]) -> dict[str, Any]:
        new = self._kind_requirement_analysis(ctx)["data"]["analysis"]
        return {"summary": "Analyzed updated requirements.", "status": "completed", "data": {"analysis": new}}

    def _kind_planning(self, ctx: dict[str, Any]) -> dict[str, Any]:
        stack = self._stack(ctx)
        slugs = {a["slug"] for a in ctx.get("agents", [])}
        entities = self._entities(ctx)

        def pick(*cands: str) -> str | None:
            return next((c for c in cands if c in slugs), None)

        epics = [
            {"key": "E1", "title": "Architecture & Design", "phase": "architecture_design"},
            {"key": "E2", "title": "Implementation", "phase": "backend_development"},
            {"key": "E3", "title": "Quality & Delivery", "phase": "testing"},
        ]
        tasks: list[dict[str, Any]] = []

        def add(key: str, title: str, ttype: str, agent: str | None, epic: str, deps: list[str], crit: list[str], expected: str, review: bool, phase: str, cx: int = 3) -> None:
            if agent is None:
                return
            deps = [d for d in deps if any(t["key"] == d for t in tasks)]
            tasks.append({"key": key, "title": title, "task_type": ttype, "assigned_agent": agent, "epic": epic,
                          "depends_on": deps, "acceptance_criteria": crit, "expected_output": expected,
                          "review_required": review, "priority": "high" if cx >= 5 else "medium", "complexity": cx,
                          "phase": phase, "description": f"{title} for {self._project_name(ctx)}."})

        add("P1", "Design solution architecture", "architecture", pick("solution_architect"), "E1", [],
            ["docs/architecture.md describes components, boundaries and API standards", "Key decisions are recorded"],
            "docs/architecture.md", False, "architecture_design")
        add("P2", "Design database schema", "database", pick("database_architect"), "E1", ["P1"],
            [f"Schema covers entities: {', '.join(entities)}", "SQL DDL script is provided"],
            "database/schema.sql, docs/database.md", True, "database_design")
        if stack.get("backend", "").lower() not in ("", "none"):
            add("P3", f"Implement backend API ({stack.get('backend')})", "backend", pick("backend_developer"), "E2", ["P1", "P2"],
                [f"CRUD REST endpoints exist for {', '.join(entities)}", "Input is validated", "Unit tests cover each endpoint"],
                "backend/ source code and tests", True, "backend_development", 5)
        if stack.get("frontend", "").lower() not in ("", "none"):
            add("P4", f"Implement frontend ({stack.get('frontend')})", "frontend", pick("frontend_developer"), "E2", ["P1"],
                [f"Screens exist to manage {', '.join(entities)}", "Forms validate required fields"],
                "frontend/ source code", True, "frontend_development", 5)
        add("P5", "Integrate frontend with backend API", "integration", pick("integration_engineer"), "E2", ["P3", "P4"],
            ["docs/api-contract.md lists every endpoint used by the frontend", "Frontend base URL is configurable"],
            "docs/api-contract.md", True, "integration")
        add("P6", "Write and run automated tests", "testing", pick("qa_engineer"), "E3", ["P3", "P5"],
            ["Automated tests run successfully"], "test results", True, "testing")
        add("P7", "Prepare deployment configuration", "deployment", pick("devops_engineer"), "E3", ["P3", "P4"],
            ["Dockerfiles and docker-compose.yml exist", "Environment variables documented in .env.example"],
            "deployment files", True, "deployment_preparation")
        add("P8", "Write project documentation", "documentation", pick("documentation_writer"), "E3", ["P5", "P7"],
            ["README explains setup, run and test steps"], "README.md", False, "documentation")
        return {"summary": f"Planned {len(tasks)} tasks across {len(epics)} epics.", "status": "completed",
                "data": {"epics": epics, "tasks": tasks}}

    def _kind_replanning(self, ctx: dict[str, Any]) -> dict[str, Any]:
        change = ctx.get("change_summary") or {}
        tasks = []
        for i, item in enumerate((change.get("added") or [])[:5], 1):
            title = item.get("title") if isinstance(item, dict) else str(item)
            tasks.append({"key": f"C{i}", "title": f"Implement new requirement: {title[:80]}", "task_type": "backend",
                          "assigned_agent": "backend_developer", "depends_on": [], "review_required": True,
                          "acceptance_criteria": [f"{title[:100]} is implemented"], "expected_output": "code changes",
                          "priority": "medium", "complexity": 3, "description": title})
        return {"summary": f"Created {len(tasks)} tasks for requirement changes.", "status": "completed",
                "data": {"epics": [], "tasks": tasks, "cancel_task_keys": []}}

    def _kind_architecture(self, ctx: dict[str, Any]) -> dict[str, Any]:
        stack = self._stack(ctx)
        name = self._project_name(ctx)
        ents = self._entities(ctx)
        doc = textwrap.dedent(f"""\
            # {name} – Architecture

            > {MOCK_NOTE}

            ## Style
            {stack.get('architecture', 'layered')}

            ## Components
            ```mermaid
            flowchart LR
              UI[Frontend: {stack.get('frontend', 'n/a')}] -->|REST/JSON| API[Backend: {stack.get('backend', 'n/a')}]
              API --> DB[(Database: {stack.get('database', 'n/a')})]
            ```

            ## API standards
            - JSON over HTTP, resources under `/api/<plural-resource>`
            - 201 on create, 204 on delete, 404 for unknown ids, 422 for validation errors

            ## Domain entities
            {chr(10).join('- ' + e for e in ents)}

            ## Scalability considerations
            - Stateless API processes behind a load balancer
            - Database indexes on foreign keys and frequently filtered columns
            """)
        return {
            "summary": "Wrote architecture document and recorded the architecture style decision.",
            "status": "completed",
            "actions": [
                {"type": "write_file", "path": "docs/architecture.md", "content": doc},
                {"type": "record_decision", "title": f"Use {stack.get('architecture', 'layered')} architecture",
                 "context": "Selected during project creation", "decision": f"Frontend {stack.get('frontend')} with backend {stack.get('backend')} over REST",
                 "consequences": "Clear separation between UI and API; API contract must be kept in sync."},
                {"type": "send_message", "to": "all", "message_type": "decision",
                 "content": "Architecture published in docs/architecture.md: REST resources under /api/<plural>."},
            ],
        }

    def _kind_database(self, ctx: dict[str, Any]) -> dict[str, Any]:
        ents = self._entities(ctx)
        db = self._stack(ctx).get("database", "PostgreSQL")
        ddl = "\n\n".join(
            f"CREATE TABLE {_slug(e)}s (\n    id SERIAL PRIMARY KEY,\n    name VARCHAR(200) NOT NULL,\n"
            f"    description TEXT NOT NULL DEFAULT '',\n    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP\n);\n"
            f"CREATE INDEX ix_{_slug(e)}s_name ON {_slug(e)}s (name);"
            for e in ents
        )
        return {
            "summary": f"Designed schema for {len(ents)} entities.",
            "status": "completed",
            "actions": [
                {"type": "write_file", "path": "database/schema.sql", "content": f"-- {MOCK_NOTE}\n-- Target: {db}\n\n{ddl}\n"},
                {"type": "write_file", "path": "docs/database.md",
                 "content": f"# Database design\n\n> {MOCK_NOTE}\n\nTarget database: {db}\n\n" + "\n".join(f"- **{e}**: id, name, description, created_at" for e in ents) + "\n"},
            ],
        }

    def _code_files(self, ctx: dict[str, Any], area: str) -> dict[str, str]:
        stack = self._stack(ctx)
        name = self._project_name(ctx)
        ents = self._entities(ctx)
        tech = stack.get(area, "")
        if area == "backend":
            if "fastapi" in tech.lower() or tech.lower() in ("python", "python/fastapi"):
                return fastapi_backend(name, ents)
        elif area == "frontend":
            if "react" in tech.lower() and "next" not in tech.lower():
                return react_frontend(name, ents)
        return placeholder_code(area, tech or "unspecified", name)

    def _write_all(self, files: dict[str, str]) -> list[dict[str, Any]]:
        return [{"type": "write_file", "path": p, "content": c} for p, c in files.items()]

    def _kind_backend(self, ctx: dict[str, Any]) -> dict[str, Any]:
        files = self._code_files(ctx, "backend")
        actions = self._write_all(files)
        if "backend/tests/test_api.py" in files:
            actions.append({"type": "send_message", "to": "frontend_developer", "message_type": "information",
                            "content": "Backend endpoints are available under /api/<resource>s (see backend/app/main.py)."})
        return {"summary": f"Generated {len(files)} backend files.", "status": "completed", "actions": actions}

    def _kind_frontend(self, ctx: dict[str, Any]) -> dict[str, Any]:
        files = self._code_files(ctx, "frontend")
        return {"summary": f"Generated {len(files)} frontend files.", "status": "completed", "actions": self._write_all(files)}

    def _kind_integration(self, ctx: dict[str, Any]) -> dict[str, Any]:
        ents = self._entities(ctx)
        rows = "\n".join(f"| {e} | `/api/{_slug(e)}s` | GET, POST | `/api/{_slug(e)}s/{{id}}` GET, PUT, DELETE |" for e in ents)
        doc = f"# API contract\n\n> {MOCK_NOTE}\n\n| Resource | Collection | Methods | Item |\n|---|---|---|---|\n{rows}\n\nFrontend base URL: `VITE_API_URL`.\n"
        return {"summary": "Documented the API contract between frontend and backend.", "status": "completed",
                "actions": [{"type": "write_file", "path": "docs/api-contract.md", "content": doc}]}

    def _kind_testing(self, ctx: dict[str, Any]) -> dict[str, Any]:
        files = ctx.get("files") or []
        actions: list[dict[str, Any]] = []
        if any(f.startswith("backend/tests/") for f in files):
            actions.append({"type": "run_command", "command": ["python", "-m", "pytest", "-q", "backend"], "purpose": "run backend unit tests"})
        plan = "# Test plan\n\n> " + MOCK_NOTE + "\n\n- Backend: pytest unit tests per endpoint\n- Frontend: vitest unit tests\n"
        actions.append({"type": "write_file", "path": "docs/test-plan.md", "content": plan})
        return {"summary": "Wrote test plan and requested a test run.", "status": "completed", "actions": actions}

    def _kind_deployment(self, ctx: dict[str, Any]) -> dict[str, Any]:
        stack = self._stack(ctx)
        files: dict[str, str] = {}
        services = []
        if any(f.startswith("backend/") for f in ctx.get("files") or []):
            files["backend/Dockerfile"] = (
                "FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\n"
                "COPY . .\nRUN useradd -m appuser\nUSER appuser\nEXPOSE 8000\n"
                'CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]\n'
            )
            services.append("  backend:\n    build: ./backend\n    ports:\n      - \"127.0.0.1:8000:8000\"\n    env_file:\n      - path: ./backend/.env\n        required: false\n")
        if any(f.startswith("frontend/") for f in ctx.get("files") or []):
            files["frontend/Dockerfile"] = (
                "FROM node:20-slim AS build\nWORKDIR /app\nCOPY package*.json ./\nRUN npm install\nCOPY . .\nRUN npm run build\n\n"
                "FROM nginx:1.27-alpine\nCOPY --from=build /app/dist /usr/share/nginx/html\nEXPOSE 80\n"
            )
            services.append("  frontend:\n    build: ./frontend\n    ports:\n      - \"127.0.0.1:8080:80\"\n")
        files["docker-compose.yml"] = "# " + MOCK_NOTE + "\nservices:\n" + ("".join(services) or "  {}\n")
        files["deployment/README.md"] = (
            f"# Deployment\n\n> {MOCK_NOTE}\n\nStack: {json.dumps(stack)}\n\n## Requirements\n- Docker 24+ with Compose v2\n\n"
            "## Run locally\n```bash\ndocker compose up --build\n```\n"
        )
        return {"summary": "Prepared Dockerfiles and docker-compose.yml.", "status": "completed",
                "data": {"targets": ["docker_compose", "local"], "environment_requirements": ["Docker 24+", "Docker Compose v2"]},
                "actions": self._write_all(files)}

    def _kind_documentation(self, ctx: dict[str, Any]) -> dict[str, Any]:
        name = self._project_name(ctx)
        readme = (f"# {name}\n\n> {MOCK_NOTE}\n\n{(ctx.get('project') or {}).get('description', '')}\n\n"
                  "## Structure\n" + "\n".join(f"- `{f}`" for f in sorted(ctx.get("files") or [])[:40]) +
                  "\n\n## Run\nSee `deployment/README.md`.\n")
        return {"summary": "Wrote README.md", "status": "completed", "actions": [{"type": "write_file", "path": "README.md", "content": readme}]}

    def _kind_consultation(self, ctx: dict[str, Any]) -> dict[str, Any]:
        q = (ctx.get("task") or {}).get("description", "")
        asker = (ctx.get("task") or {}).get("context", {}).get("asked_by", "all")
        return {"summary": "Answered question.", "status": "completed",
                "actions": [{"type": "send_message", "to": asker, "message_type": "information",
                             "content": f"Mock answer: please follow docs/architecture.md. (Question: {q[:200]})"}]}

    def _kind_fix(self, ctx: dict[str, Any]) -> dict[str, Any]:
        return {"summary": "Mock provider cannot repair code; escalating.", "status": "needs_input",
                "actions": [{"type": "request_human_input", "title": "Manual fix needed",
                             "question": "The mock provider cannot fix review findings. Fix them manually or configure a real LLM provider, then respond to continue.",
                             "priority": "high"}]}

    def _review(self, ctx: dict[str, Any]) -> dict[str, Any]:
        return {"summary": "No issues identified by mock reviewer.", "status": "completed",
                "data": {"verdict": "pass", "findings": []}}

    _kind_review_code_quality = _review
    _kind_review_security = _review
    _kind_review_architecture = _review
    _kind_code_review = _review
    _kind_security_review = _review

    def _kind_review_acceptance(self, ctx: dict[str, Any]) -> dict[str, Any]:
        crit = (ctx.get("task") or {}).get("acceptance_criteria") or []
        changed = (ctx.get("review") or {}).get("files") or {}
        met = bool(changed)
        return {"summary": "Checked acceptance criteria against changed files.", "status": "completed",
                "data": {"verdict": "pass" if met else "fail",
                         "criteria": [{"criterion": c, "met": met, "evidence": f"{len(changed)} changed file(s) reviewed"} for c in crit],
                         "findings": [] if met else [{"severity": "high", "title": "No output files to verify", "explanation": "Task produced no files."}]}}

    def _kind_business_analysis(self, ctx: dict[str, Any]) -> dict[str, Any]:
        ents = self._entities(ctx)
        stories = "\n".join(f"- As a user, I want to manage {e} records so that I can keep them up to date." for e in ents)
        return {"summary": "Wrote user stories.", "status": "completed",
                "actions": [{"type": "write_file", "path": "docs/user-stories.md", "content": f"# User stories\n\n> {MOCK_NOTE}\n\n{stories}\n"}]}

    def _kind_other(self, ctx: dict[str, Any]) -> dict[str, Any]:
        t = ctx.get("task") or {}
        return {"summary": f"Mock provider has no template for task '{t.get('title', '')}'.", "status": "needs_input",
                "actions": [{"type": "request_human_input", "title": f"Input needed for {t.get('key', 'task')}",
                             "question": "The mock provider cannot perform this custom task. Complete it manually or assign an agent using a real LLM provider.",
                             "priority": "medium"}]}
