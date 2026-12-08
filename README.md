# AgentForge

AgentForge is a locally hosted, multi-agent AI software development platform. You upload
requirement documents; a team of LLM agents analyzes them, plans the work, designs, implements,
tests, reviews and prepares deployment of the project in a local workspace. You approve every
step that matters.

- **Requirement analysis** of PDF, DOCX, TXT and Markdown files into structured, versioned
  requirements. Open questions are sent to you; nothing is invented.
- **Planning** by a Project Manager Agent into phases, epics and tasks with dependencies, shown
  on a Kanban board.
- **13 built-in agents** (analyst, PM, architects, developers, reviewers, security, QA, DevOps,
  docs) plus custom agents. Each agent can use its own LLM provider and model.
- **Nine provider types**:
  - Anthropic Claude API
  - Claude Code CLI
  - OpenAI
  - Azure OpenAI
  - Groq
  - Google Gemini
  - Ollama
  - any OpenAI-compatible endpoint
  - a deterministic mock for demos and tests
- **Bounded agent orchestration** with LangGraph: iteration, token and time budgets; retries;
  cancellation; deadlock detection; escalation to you.
- **Quality gates** on every code task: syntax, build, unit tests, integration tests, code
  quality, security, architecture compliance and acceptance criteria. Failures create fix tasks
  automatically.
- **Human in the loop**: requirements, requirement changes, file overwrites, commands and
  deployment all wait for your explicit approval in **My actions**.
- **Safe execution**:
  - file access is confined to the project workspace
  - commands are checked against an execution policy
  - commands run in a restricted subprocess or a network-less Docker container
  - every file change is tracked and committed to a local git repository
- **Real-time UI**: 20 screens, live updates over WebSocket.

See [docs/architecture.md](docs/architecture.md) for the design and
[docs/api.md](docs/api.md) for the API.

> **Security note.** AgentForge has no login. It binds to `127.0.0.1` by default and runs
> commands in project workspaces. Do not expose it on a network you do not trust.

## Requirements

- Python 3.12 or newer
- Node.js 18 or newer (for building the UI, and for JS/TS quality gates)
- Git (optional; used to version generated code)
- Docker (optional; for the `docker` sandbox mode and Docker Compose deployments)
- An LLM provider, for example an Anthropic API key, a running Ollama, or the Claude Code CLI.
  Without one, the built-in **mock provider** runs the full workflow with template output, for
  evaluation only.

## Quick start

### Linux / macOS

```bash
./scripts/setup.sh
```

```bash
./scripts/start.sh
```

Open http://127.0.0.1:8000. Interactive API docs are at http://127.0.0.1:8000/docs.

For development with hot reload (UI at http://127.0.0.1:5173):

```bash
./scripts/start.sh --dev
```

### Windows

```powershell
.\scripts\setup.ps1
```

```powershell
.\scripts\start.ps1
```

The `.bat` wrappers (`scripts\setup.bat`, `scripts\start.bat`) do the same from `cmd`. Use
`.\scripts\start.ps1 -Dev` for development mode.

### Docker

```bash
docker compose up --build
```

The UI is published on `127.0.0.1:8000` only. Data is kept in the `agentforge-data` volume. In
the container, quality gates can run Python and Node tooling, but Docker Compose deployments of
generated projects are not available (there is no Docker inside the container).

### Manual setup

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
```

```bash
cd frontend && npm ci && npm run build && cd ..
```

```bash
cd backend && python run.py
```

## First steps

1. **Configure a provider** under *LLM providers*.
   - **Anthropic**: paste an API key (stored encrypted), or set `ANTHROPIC_API_KEY` before the
     first start and a provider that reads it is created automatically.
   - **Claude Code CLI**: install Claude Code and sign in to `claude` with your Claude
     subscription (or an API key); no key is stored in AgentForge. Usage counts against your
     plan's limits.
   - **Ollama**: no key needed; set the base URL if it is not `http://localhost:11434`.

   Click **Test** to verify the connection, then **Make default**. Agents without their own
   provider use the default.
2. **Try the sample**: *Settings → Create sample project* creates a project with a small
   requirements document. It works with the mock provider, or with your default provider after
   you change the agents' provider.
3. **Create a project**: name, technology stack, agents (with optional per-agent provider/model),
   execution limits and requirement documents.
4. **Approve requirements**: review the structured requirements on the *Requirements* screen,
   edit items if needed, then approve, or reject with a comment to re-run the analysis.
5. **Watch the work**: the Project Manager Agent plans tasks, and agents pick them up. Follow
   progress on *Tasks*, *Agent communication* and *Execution logs*. Answer questions in
   *My actions*.
6. **Review results**: *Code review*, *Security review*, *Build & test* and *Generated files*
   show real output. Files live in the project workspace (shown on the project overview) and can
   be downloaded as a ZIP.
7. **Deploy**: when the DevOps agent has prepared the deployment, approve it in *My actions* (or
   on *Deployment*) and choose Docker Compose or a local build.

To change requirements later, upload a change document and click **Analyze**. AgentForge diffs it
against the approved version, lists impacted tasks, and re-plans after you approve.

## Configuration

All settings are environment variables with the `AGENTFORGE_` prefix, or entries in a `.env`
file at the repository root. See [.env.example](.env.example). The most important ones:

| Variable | Default | Purpose |
|---|---|---|
| `AGENTFORGE_HOST` / `AGENTFORGE_PORT` | `127.0.0.1` / `8000` | Bind address |
| `AGENTFORGE_DATA_DIR` | `./data` | Database, uploads, encryption key, workspaces |
| `AGENTFORGE_DATABASE_URL` | SQLite in the data dir | e.g. `postgresql+psycopg://…` (install `psycopg[binary]`) |
| `AGENTFORGE_WORKSPACES_ROOT` | `<data dir>/workspaces` | Where new project workspaces are created |
| `AGENTFORGE_ALLOWED_WORKSPACE_ROOTS` | `[]` | Extra roots projects may use (existing repositories) |
| `AGENTFORGE_SECRET_KEY` | generated file | Fernet key for encrypting stored API keys |
| `AGENTFORGE_SANDBOX_MODE` | `local` | `docker` runs every command in a container with no network |
| `AGENTFORGE_MAX_CONCURRENT_EXECUTIONS` | `3` | Global limit on parallel agent executions |

Per-project limits (LLM turns, retries, token budgets, timeouts, parallelism, required gates,
blocking severity) are set when you create a project. Their defaults can be changed under
*Settings*.

## Tests

```bash
./scripts/test.sh
```

This runs:

- **Backend** (`cd backend && python -m pytest`): a full project lifecycle with the mock
  provider, security boundaries (path traversal, command policy, overwrite protection, secret
  handling), the API, workflows (requirement changes, budgets, pause and cancel) and protocol
  parsing.
- **Frontend** (`cd frontend && npm test`): page behaviour against a mocked API and live
  WebSocket updates.

## Project layout

```
backend/
  app/
    agents/          agent runner (LangGraph), prompts, protocol, actions, messaging
      definitions/   built-in agent definitions (markdown)
    api/routes/      REST + WebSocket endpoints
    core/            config, logging, security, events, enums
    database/        session, Alembic migrations
    execution/       engine, workspace, command policy, process runner, git, test detection
    llm/             provider interface, adapters, registry
    models/          SQLAlchemy models
    services/        domain services
    workflows/       requirements, planning, quality gates, deployment
  tests/
frontend/
  src/
    components/      ui primitives, layout, shared components
    hooks/           API hooks, live events
    pages/           screens
    store/           Zustand store
docs/                architecture and API documentation
scripts/             setup / start / test scripts (bash, PowerShell, cmd)
```

## Limitations

- No authentication or multi-user support. Intended for a single developer on their own
  machine.
- Generated code is only as good as the configured model. The mock provider produces templates,
  not real implementations.
- In `local` sandbox mode, generated tests run as your user with resource limits. Use
  `AGENTFORGE_SANDBOX_MODE=docker` for untrusted code.
- Dependency vulnerability audits, Kubernetes deployments, per-task git worktrees and token
  streaming to the UI are not implemented yet (see the roadmap in the architecture document).

## Acknowledgements

The agent-definition format was inspired by [ECC](https://github.com/affaan-m/ecc) (MIT). The
budget and approval concepts were informed by [Paperclip](https://github.com/paperclipai/paperclip)
(MIT). No code from either project is included.
