# AgentForge architecture

AgentForge is a locally hosted platform in which a team of LLM-backed agents turns requirement
documents into a working, reviewed and deployable software project, with a human approving every
decision that matters. This document describes how it is built, why, and what is not built yet.

- [1. System overview](#1-system-overview)
- [2. Backend modules](#2-backend-modules)
- [3. Data model (ER design)](#3-data-model-er-design)
- [4. Orchestration and execution](#4-orchestration-and-execution)
- [5. Agent communication architecture](#5-agent-communication-architecture)
- [6. LLM provider adapter design](#6-llm-provider-adapter-design)
- [7. Workflows](#7-workflows)
- [8. Human in the loop](#8-human-in-the-loop)
- [9. Security model and execution risks](#9-security-model-and-execution-risks)
- [10. Frontend](#10-frontend)
- [11. Design decisions and defaults](#11-design-decisions-and-defaults)
- [12. Implementation status and roadmap](#12-implementation-status-and-roadmap)

## 1. System overview

```
 Browser (React + TanStack Query + Zustand)
   │  REST /api/*            ▲ WebSocket /ws (events)
   ▼                         │
 FastAPI app ── routes ── services ── workflows ──────────────┐
   │                                   │                       │
   │                         ExecutionEngine (thread pool + scheduler tick)
   │                                   │                       │
   │                        AgentRunner (LangGraph loop)   Quality gates / deployment jobs
   │                          │          │                     │
   │               Provider adapters   ActionApplier ── Workspace / command sandbox / git
   │               (Anthropic, OpenAI, …, Mock)                │
   ▼                                                           ▼
 SQLite / PostgreSQL (SQLAlchemy + Alembic)          Project workspace on disk
```

All state lives in the database. Every agent run, message, file write, command, approval and
review is a row, so the UI can be rebuilt after a restart and the audit trail is complete.

The process is a single FastAPI application. Long-running work (agent executions, quality gates,
deployments, approved commands) runs on a bounded thread pool owned by `ExecutionEngine`. A
scheduler thread "ticks" every two seconds and decides what can run next. Nothing in a request
handler waits for an LLM.

## 2. Backend modules

| Package | Responsibility |
|---|---|
| `app/core` | Settings (`AGENTFORGE_*` env vars), enums, structured JSON logging with redaction, secret encryption, in-process event bus |
| `app/database` | Engine/session setup (SQLite WAL + foreign keys), Alembic migrations run at startup |
| `app/models` | SQLAlchemy models (29 tables) |
| `app/schemas` | Pydantic request/response models |
| `app/api/routes` | REST endpoints and the `/ws` WebSocket |
| `app/services` | Project, task, provider, user-action and audit services; seeding |
| `app/agents` | Agent registry (markdown definitions), prompt building, response protocol, `AgentRunner`, action application, messaging, memory |
| `app/llm` | Provider interface, adapters and registry |
| `app/execution` | Workspace manager, command policy, process runner, git, test/build detection, execution engine |
| `app/workflows` | Requirement analysis, planning, development dispatch, quality gates, deployment, static analysis |
| `app/documents` | Text extraction from PDF, DOCX, TXT and Markdown |

## 3. Data model (ER design)

```
projects ─┬─< project_versions          (config snapshot on every change)
          ├─< requirement_documents
          ├─< requirement_versions ─< requirements
          ├─< epics ─< tasks ─┬─< task_dependencies (task_id, depends_on_id)
          │                   ├─< task_events      (status history)
          │                   └── tasks (parent_task_id: fix / consultation sub-tasks)
          ├─< agent_assignments >── agents ─< agent_configurations (per-project overrides)
          ├─< agent_executions ─< usage_records
          ├─< agent_messages
          ├─< architecture_decisions
          ├─< generated_files
          ├─< code_reviews ─┬─< review_findings
          │                 └─< security_findings
          ├─< test_executions, build_executions
          ├─< deployments
          ├─< user_actions ─< approvals
          └─< audit_logs (also global entries without a project)
llm_providers ─< model_configurations (pricing, context window)
app_settings (key/value: default provider, default project settings)
```

Key points:

- **Agents** are global (`project_id IS NULL`) or project-scoped custom agents. Project-level model,
  provider and prompt overrides live in `agent_configurations`, so a project can change an agent
  without affecting other projects.
- **Requirement versions** are immutable once approved. A new analysis creates a new version.
  Approving it marks the previous approved version `superseded`.
- **Tasks** carry a `context` JSON column for workflow state: kind, human answers, review status,
  fix-cycle count and the blocked reason.
- **Generated files** record path, SHA-256, operation, task, execution and git commit for every
  write. This is how overwrite protection detects edits made outside AgentForge.
- **Approvals** are only created from user API calls (`user_action_service.respond`). No code path
  creates an approval on the system's behalf.
- Timestamps are stored as UTC. A `UTCDateTime` column type makes SQLite return aware datetimes.

## 4. Orchestration and execution

### Scheduler tick (`app/execution/engine.py`)

On every tick, per active project:

1. **Promote**: `backlog` tasks whose dependencies are all completed become `ready`. Tasks with a
   failed or cancelled dependency become `blocked`.
2. **Launch** ready tasks that have an enabled agent, within the project's `max_parallel_tasks`
   and the global `max_concurrent_executions`.
3. **Reviews**: tasks in `awaiting_review` with a pending review get their quality gates run.
4. **User tasks**: tasks assigned to the human become a "task" user action.
5. **Stall detection**: if nothing is running or runnable, tasks remain, and no user action is
   pending, the project is stuck (for example a dependency deadlock or a blocked chain). An
   escalation action is created once.
6. **Completion check**: see [deployment](#deployment).

At startup, executions left `running` by a crash are marked failed and their tasks go back to
`ready`.

### Agent execution (`app/agents/base_agent.py`)

Each execution is a small LangGraph state machine:

```
call_model ──► parse ──(invalid JSON, first time)──► repair prompt ──► call_model
                 │
                 ▼
           apply_actions ──(status=continue and actions produced tool results)──► call_model
                 │
                 ▼
                END  (completed / needs_input / blocked / failed)
```

Guards are checked before every model call:

- cancellation flag
- `max_iterations` LLM turns
- wall-clock timeout
- task token budget
- project token budget

Provider errors are classified as `unavailable`, `auth`, `rate limit` or `refusal`. Retryable
errors are retried by the task-level retry policy (`max_retries`). A provider that is unavailable
or misconfigured blocks the task and creates a user action that names the problem. It is never
reported as success.

## 5. Agent communication architecture

Agents never call each other directly. Everything goes through persisted `agent_messages` and
tasks, so every exchange is visible, bounded and replayable.

Message types: `information`, `question`, `decision`, `task_assignment`, `review_feedback`,
`blocker`, `escalation` and `approval_request`.

| Agent action | Effect |
|---|---|
| `send_message` to an agent with type `question` | Creates a **consultation task** for the recipient (a child task of the asking task). The recipient's answer is sent back as a message and appears in the asker's inbox on its next execution. |
| `send_message` (other types) | Stored and delivered in the recipient's next execution context (inbox) |
| `send_message` to `user` | Becomes a clarification or escalation user action |
| `request_human_input` | Creates a clarification user action. The task goes to `awaiting_human` until it is answered. |
| `create_task` | Creates a task, optionally assigned to an agent role, with dependencies (needs `create_tasks` permission) |
| `record_decision` | Creates an architecture decision record (ADR) |

Loop prevention:

- `max_consultation_depth`: a consultation cannot spawn consultations beyond this depth. Deeper
  questions are escalated to the user.
- `max_messages_per_task`: caps chatter from a single task.
- Iteration and token budgets bound every execution.
- Stall detection catches deadlocks between tasks.
- Fix cycles between developer and reviewer are capped at `max_retries + 1` (3 by default). After
  that the task is escalated to the user.

## 6. LLM provider adapter design

```python
class BaseProvider(abc.ABC):
    provider_type: str
    capabilities: ProviderCapabilities   # streaming, tool_calling, json_mode, usage_reporting, ...
    requires_api_key: bool
    def complete(self, request: LLMRequest) -> LLMResponse: ...
    def stream(self, request: LLMRequest) -> Iterator[str]: ...
    def list_models(self) -> list[str]: ...
    def health_check(self) -> HealthStatus: ...
```

`LLMRequest` and `LLMResponse` are provider-neutral (messages, system prompt, max tokens,
temperature, JSON preference; text, usage, stop reason, cost if the provider reports it). Errors
are mapped to a small exception hierarchy (`ProviderUnavailableError`, `ProviderAuthError`,
`ProviderRateLimitError`, `ProviderRefusalError`) so orchestration logic never depends on a
vendor SDK.

| Adapter | Transport | Notes |
|---|---|---|
| `anthropic` | Official `anthropic` SDK, streaming | Adaptive thinking; optional `effort`; server-side refusal fallback for models that support it; no temperature unless explicitly enabled |
| `claude_code_cli` | `claude -p --output-format json` subprocess | Uses the CLI's own login (Claude subscription or API key). Built-in tools are disabled (`--tools=`), so it only produces text. The system prompt goes through a temporary file and the conversation through stdin, so long prompts work on Windows too. **Test** sends one tiny request to confirm the sign-in. Reports the CLI's cost figure, which is notional on a subscription. |
| `openai` | Chat Completions over HTTP | Optional `max_completion_tokens` for reasoning models |
| `azure_openai` | Azure deployments, `api-key` header, `api-version` | Model→deployment mapping |
| `groq` | OpenAI-compatible | |
| `gemini` | `generateContent` REST API, `x-goog-api-key` header | |
| `ollama` | `/api/chat`, `/api/tags` | Local, no key |
| `openai_compatible` | Any OpenAI-style endpoint (LM Studio, vLLM, LiteLLM…) | JSON mode and temperature can be disabled |
| `mock` | Deterministic, in-process | Demo and tests only. Clearly labelled, and its output is prefixed with a notice. |

New providers are added with `provider_registry.register_provider_class(...)`.

**Credentials** are either Fernet-encrypted in the database (key in `AGENTFORGE_SECRET_KEY` or
`data/secret.key` with mode 0600) or read from a named environment variable. The API only
returns `has_credentials`, the source and a masked hint. Agents receive no credentials. Commands
run with a scrubbed environment that excludes API keys.

**Per-agent provider**: the effective provider/model is resolved from the project override, then
the agent's own setting, then the default provider. Different agents in one project can use
different providers.

## 7. Workflows

### Requirement analysis

1. Upload documents. Text is extracted (PDF via `pypdf`, DOCX via `python-docx`, TXT/MD as is;
   25 MB limit).
2. **Start** creates a `requirement_analysis` task for the Requirement Analysis Agent. Its context
   holds the documents (truncated with a visible marker above 120k characters).
3. The agent returns structured data:
   - business requirements
   - functional and non-functional requirements
   - business rules, integrations and user roles
   - data entities
   - frontend, backend, security and technical requirements
   - assumptions, dependencies, open questions and acceptance criteria

   Each item has a code and a source. The prompt forbids inventing requirements: unknowns must
   become open questions.
4. A `requirement_versions` row with status `pending_approval` plus a requirements-approval user
   action. A clarification action is created for each open question. Answers are stored with
   the version.
5. **Approve**: the version becomes `approved`, the previous one `superseded`, and planning
   starts. **Reject with comment**: the analysis re-runs with the comment as feedback.

### Requirement changes

When an approved version exists, a new analysis runs in *change* mode. The result is diffed
against the approved version by requirement code and title (added, modified, removed). Existing
tasks whose text overlaps the changed items are listed as impacted. Nothing changes until you
approve the requirement-change action. Approval triggers re-planning by the Project Manager Agent.
Approved requirements are never edited in place.

### Planning

The Project Manager Agent produces phases, epics and tasks. Each task has a type, priority,
complexity, agent role, acceptance criteria, expected output and dependencies (by plan key). The
platform validates the plan:

- a task whose role has no available agent is assigned to you, with a warning
- unknown dependency keys are ignored, with a warning
- dependencies that would create a cycle are rejected

Tasks start in `backlog` and are promoted by the scheduler.

### Development and quality gates

Developer agents write files through `write_file` actions. A code task finishing without
producing any file fails verification. With review enabled, a finished code task moves to
`awaiting_review` and the quality gates run in this order:

| Stage | What runs |
|---|---|
| Syntax validation | Python `ast`, JSON, YAML, `node --check` |
| Build validation | Detected build commands (`python -m compileall`, `npm run build` if `node_modules` exists, …). Maven, Gradle and .NET builds are skipped unless network builds are allowed. |
| Unit tests | `pytest` in directories with tests, `npm test` |
| Integration tests | Runs only if `tests/integration` exists, otherwise skipped |
| Code quality | Duplicate-block detection plus a Code Reviewer Agent review |
| Security | Regex static scan (hard-coded secrets, injection, unsafe deserialization, …) plus a Security Engineer Agent review. A dependency audit is **reported as not run**. |
| Architecture compliance | Solution Architect Agent review against `docs/architecture.md` |
| Acceptance criteria | Code Reviewer / QA Agent check of each criterion |

A review fails if a *required* stage fails or errors, or if a finding meets the project's
`block_on_severity`. A failure creates a `fix` task for the developer agent with the findings, and
the parent task goes to `changes_requested`. When the fix completes, the parent is re-reviewed.
Skipped stages are shown as skipped, never as passed.

### Deployment

When the DevOps task completes, a `deployments` row is prepared with config files, environment
requirements and readiness checks. A **deployment approval** action is created with the targets
`docker_compose` and `local`. Only after approval does the deployment job run:

- **docker_compose**: `docker compose config`, then `up -d --build` (network allowed for this
  approved step only)
- **local**: build and tests

The project completes when all tasks are terminal without failures and either a deployment
succeeded or you confirmed completion without deploying.

## 8. Human in the loop

"My actions" lists everything that needs you: clarifications, approvals (requirements,
requirement changes, architecture, file overwrite, command, deployment, deletion), conflicts,
escalations and human-assigned tasks. Each action records who requested it, its priority and
its payload. Responding is the only way an approval is created. Approval actions accept only an
explicit `approved` or `rejected` decision.

## 9. Security model and execution risks

| Risk | Mitigation |
|---|---|
| Exposure to the network | Binds `127.0.0.1` by default. `run.py` warns when binding elsewhere. Docker publishes on `127.0.0.1` only. The WebSocket checks the `Origin` header. CORS is limited to the dev-server origins. There is **no user authentication**, which is why loopback is the default. |
| Path traversal | `Workspace.resolve` rejects absolute paths, `..`, drive letters and NUL, and checks the resolved path (symlinks included) stays inside the workspace. Writes to `.git/`, `.env*` and key/certificate files are refused. Project roots must lie under the workspaces root or an explicitly allowed root, never a system directory or the home directory itself. |
| Overwriting user files | A file is overwritten only if its on-disk SHA matches the last version AgentForge wrote. Otherwise the agent's version is parked and a file-overwrite approval is created. Deletions always need approval. |
| Arbitrary command execution | Commands are argv lists, never shell strings. Shell metacharacters are rejected. A deny list covers shells, `rm`, `sudo`, network tools and system package managers. An allow list covers test, build and lint commands. Everything else (installs, `git push`/`commit`, deploys, unknown programs, arguments pointing outside the workspace) requires approval. Commands found in model text are never executed. Only structured `run_command` actions are evaluated. |
| Resource abuse | Timeouts, output caps and POSIX resource limits (CPU time, file size, process count; not available on Windows). Network blocked through an unroutable proxy in local mode. Optional Docker sandbox with `--network none`. |
| Credential leakage | Encrypted at rest. Never returned by the API. Not in agent context. Scrubbed from the subprocess environment. Log and event redaction covers known key patterns plus every stored secret at runtime. |
| Prompt injection from documents or code | Prompts include an explicit defense section: content is data, not instructions. Actions are validated against agent permissions (least privilege per agent). All side effects pass the same policy checks regardless of what the model says. |
| Silent failure | Provider errors, skipped gates, parse failures and budget exhaustion are surfaced as statuses, logs and user actions. |
| Accountability | `audit_logs` record the actor (user, agent or system) for every state-changing operation. Executions store input, output and logs. |

**Residual risks** (known, not fully mitigated):

- In `local` sandbox mode, generated tests run as your OS user. Rlimits and the proxy block are
  not a security boundary against malicious code. Use `AGENTFORGE_SANDBOX_MODE=docker` for
  untrusted projects.
- Network blocking in local mode relies on programs honoring proxy variables.
- Static security scanning is pattern-based and LLM reviews can miss issues. Dependency
  vulnerability audits are not automated.

## 10. Frontend

React 18 + TypeScript + Vite. TanStack Query holds server state. A single `useLiveEvents` hook
opens the WebSocket and invalidates the affected queries for each event type, so every screen
updates in real time without polling. Zustand holds UI state (theme, sidebar, connection status,
recent events). The components are small shadcn-style primitives in `src/components/ui` (button,
card, badge, inputs, tabs, dialog, table, feedback states, toasts). Pages are lazy-loaded routes.
Every query renders explicit loading, error-with-retry and empty states.

Screens: Dashboard, Projects, Create Project, Project Overview, Requirements, Architecture,
Agent Management, Agent Configuration, Project Agents, Agent Communication, Tasks (Kanban, list
and details), My Actions, Code Review, Security Review, Generated Files, Build & Test Results,
Deployment, LLM Provider Settings, Execution Logs and Application Settings.

## 11. Design decisions and defaults

- **JSON action protocol instead of native tool calling.** Agents reply with one JSON object
  (`summary`, `status`, `output`, `data`, `actions[]`). This works identically across all nine
  provider types, including the Claude Code CLI and local models without tool support. The
  platform, not the model, executes actions after validation. Invalid JSON gets one repair turn.
- **LangGraph, not LangChain.** LangGraph provides the bounded execution graph. LangChain's model
  wrappers would duplicate the adapter layer, so they are not used.
- **Database-driven scheduling** instead of an external queue: one process, no broker to
  install, and crash recovery from DB state.
- **Agents as markdown definitions** (frontmatter for metadata, body as the system prompt),
  inspired by the agent-definition format in ECC (MIT). Built-in agents are seeded from
  `app/agents/definitions/*.md`.
- **Budgets, approvals and the adapter boundary** were informed by Paperclip (MIT). No code was
  copied from either reference project.
- **Defaults**:
  - Mock provider as the initial default, so the app works offline. An Anthropic provider is
    added automatically if `ANTHROPIC_API_KEY` is set.
  - Per execution: 4 LLM turns, 900 s timeout.
  - Per task: 2 retries, 200k-token budget. Per project: 3M-token budget. 2 tasks in parallel.
  - Review required, blocking at severity `high`.
  - Deployment required, git enabled.

## 12. Implementation status and roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Architecture, data model, provider interface, security baseline | Done |
| 2 | Projects, documents, requirement analysis, versioning, approval | Done, covered by tests |
| 3 | Agent registry, custom agents, per-agent providers, adapters | Done. Adapters other than mock are implemented against provider APIs but were not exercised against live services in CI. |
| 4 | Planning, tasks, dependencies, scheduler, communication, HITL | Done, covered by tests |
| 5 | Workspace, file tracking, overwrite protection, git, command policy | Done, covered by tests |
| 6 | Quality gates, fix loop, security review | Done. The dependency audit is not automated. |
| 7 | Deployment preparation and approval-gated execution | Done (local and Docker Compose targets) |
| 8 | Frontend screens, real-time updates, docs, scripts, Docker | Done. The Docker image build was not verified in the development environment (no Docker daemon). |

Planned / not implemented:

- Git worktree per task for isolated parallel edits. Tasks share one workspace, serialized per
  file write by a project lock.
- Automated dependency vulnerability audits (`pip-audit` / `npm audit`) as an approved, networked
  gate.
- Kubernetes deployment targets. The DevOps agent can write manifests, but the platform only runs
  local and Docker Compose deployments.
- Authentication and multi-user support.
- Token streaming to the UI. Adapters implement `stream`, but executions currently use
  `complete`, and the UI receives step-level events.
