# AgentForge API

The backend is a FastAPI application. The full, interactive OpenAPI documentation is served at
`http://127.0.0.1:8000/docs` (Swagger UI) and `http://127.0.0.1:8000/redoc`. The raw schema is at `/openapi.json`.

- All endpoints are under `/api`. Request and response bodies are JSON, except document uploads (multipart `file`) and the ZIP download.
- Errors use FastAPI's format: `{"detail": "message"}` or a list of validation errors (HTTP 422).
  Conflicts with the current state (for example approving a task whose quality gates have not passed) return 409.
- There is no authentication. The API is meant to be reached from the same machine only.
- Provider API keys are write-only. Responses carry `has_credentials`, `credential_source` and a masked `credential_hint`, never the key.

## Endpoints

### Agents

| Method | Path | Description |
|---|---|---|
| GET | `/api/agents` | List Agents |
| POST | `/api/agents` | Create Agent |
| GET | `/api/agents/{agent_id}` | Get Agent |
| PATCH | `/api/agents/{agent_id}` | Update Agent |
| DELETE | `/api/agents/{agent_id}` | Delete Agent |
| POST | `/api/agents/{agent_id}/enable` | Enable |
| POST | `/api/agents/{agent_id}/disable` | Disable |
| POST | `/api/agents/{agent_id}/clone` | Clone |
| GET | `/api/agents/{agent_id}/executions` | Executions |
| DELETE | `/api/agents/{agent_id}/memory` | Clear Memory |

### Communication

| Method | Path | Description |
|---|---|---|
| GET | `/api/messages` | List Messages |
| POST | `/api/projects/{project_id}/messages` | The user can post into the agent conversation (e.g. guidance to an agent). |
| GET | `/api/executions` | List Executions |
| GET | `/api/executions/{execution_id}` | Get Execution |
| GET | `/api/logs` | Flattened, searchable execution log lines. |
| GET | `/api/projects/{project_id}/decisions` | Decisions |
| PATCH | `/api/decisions/{decision_id}` | Update Decision |

### Dashboard

| Method | Path | Description |
|---|---|---|
| GET | `/api/dashboard` | Dashboard |

### Deployments

| Method | Path | Description |
|---|---|---|
| GET | `/api/projects/{project_id}/deployments` | List Deployments |
| GET | `/api/deployments/{deployment_id}` | Get Deployment |
| POST | `/api/deployments/{deployment_id}/request-approval` | Re-request approval for a failed deployment (execution always goes through a user approval). |

### Files

| Method | Path | Description |
|---|---|---|
| GET | `/api/projects/{project_id}/files` | List Files |
| GET | `/api/projects/{project_id}/files/content` | Read File |
| GET | `/api/projects/{project_id}/files/history` | File History |
| GET | `/api/projects/{project_id}/files/download` | Download |
| GET | `/api/projects/{project_id}/files/git-log` | Git Log |

### Projects

| Method | Path | Description |
|---|---|---|
| GET | `/api/projects` | List Projects |
| POST | `/api/projects` | Create Project |
| GET | `/api/projects/{project_id}` | Get Project |
| PATCH | `/api/projects/{project_id}` | Update Project |
| DELETE | `/api/projects/{project_id}` | Delete Project |
| POST | `/api/projects/{project_id}/start` | Starts requirement analysis for the uploaded documents. |
| POST | `/api/projects/{project_id}/pause` | Pause |
| POST | `/api/projects/{project_id}/resume` | Resume |
| POST | `/api/projects/{project_id}/restart-failed` | Restart Failed |
| GET | `/api/projects/{project_id}/epics` | Epics |
| GET | `/api/projects/{project_id}/versions` | Versions |
| GET | `/api/projects/{project_id}/audit` | Audit Log |
| GET | `/api/projects/{project_id}/agents` | Project Agents |
| PUT | `/api/projects/{project_id}/agents/{agent_id}` | Assign Agent |
| DELETE | `/api/projects/{project_id}/agents/{agent_id}` | Unassign Agent |
| PUT | `/api/projects/{project_id}/agents/{agent_id}/config` | Configure Agent For Project |

### Providers

| Method | Path | Description |
|---|---|---|
| GET | `/api/providers/types` | Provider Types |
| GET | `/api/providers` | List Providers |
| POST | `/api/providers` | Create Provider |
| GET | `/api/providers/{provider_id}` | Get Provider |
| PATCH | `/api/providers/{provider_id}` | Update Provider |
| DELETE | `/api/providers/{provider_id}` | Delete Provider |
| POST | `/api/providers/{provider_id}/test` | Test Connection |
| GET | `/api/providers/{provider_id}/models` | List Models |
| PUT | `/api/providers/{provider_id}/models` | Upsert Model Config |
| POST | `/api/providers/{provider_id}/default` | Make Default |

### Requirements

| Method | Path | Description |
|---|---|---|
| POST | `/api/projects/{project_id}/documents` | Upload Document |
| GET | `/api/projects/{project_id}/documents` | List Documents |
| GET | `/api/projects/{project_id}/documents/{doc_id}/text` | Document Text |
| POST | `/api/projects/{project_id}/requirements/analyze` | Analyze |
| GET | `/api/projects/{project_id}/requirements/versions` | Versions |
| GET | `/api/projects/{project_id}/requirements/versions/{version_id}/items` | Version Items |
| GET | `/api/projects/{project_id}/requirements` | Items of the approved version (or the latest version if none approved yet). |
| PATCH | `/api/projects/{project_id}/requirements/{requirement_id}` | Update Requirement |
| GET | `/api/projects/{project_id}/requirements/compare` | Compare |
| POST | `/api/projects/{project_id}/requirements/versions/{version_id}/approve` | Approve |

### Reviews

| Method | Path | Description |
|---|---|---|
| POST | `/api/reviews` | Queues the quality gates for a task (picked up by the scheduler). |
| GET | `/api/projects/{project_id}/reviews` | List Reviews |
| GET | `/api/reviews/{review_id}` | Get Review |
| GET | `/api/reviews/{review_id}/findings` | Review Findings |
| GET | `/api/tasks/{task_id}/reviews` | Task Reviews |
| POST | `/api/reviews/{review_id}/request-corrections` | User asks for corrections even if gates passed: the task goes back to its agent with feedback. |
| PATCH | `/api/findings/{finding_id}` | Update Finding |
| GET | `/api/projects/{project_id}/security-findings` | Security Findings |
| GET | `/api/projects/{project_id}/test-runs` | Test Runs |

### Settings

| Method | Path | Description |
|---|---|---|
| GET | `/api/settings` | Get App Settings |
| PUT | `/api/settings/{key}` | Put Setting |
| POST | `/api/settings/sample-project` | Sample Project |

### System

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Health |

### Tasks

| Method | Path | Description |
|---|---|---|
| GET | `/api/projects/{project_id}/tasks` | List Tasks |
| POST | `/api/projects/{project_id}/tasks` | Create |
| GET | `/api/tasks/mine` | My Tasks |
| GET | `/api/tasks/{task_id}` | Get |
| PATCH | `/api/tasks/{task_id}` | Update |
| POST | `/api/tasks/{task_id}/assign` | Assign |
| POST | `/api/tasks/{task_id}/status` | Change Status |
| POST | `/api/tasks/{task_id}/approve` | Human approval of a task's output. Only allowed when its latest review passed or no review is required. |
| POST | `/api/tasks/{task_id}/reject` | Reject |
| POST | `/api/tasks/{task_id}/run` | Run Now |
| POST | `/api/tasks/{task_id}/dependencies` | Add Dep |
| DELETE | `/api/tasks/{task_id}/dependencies/{dep_id}` | Remove Dep |
| GET | `/api/tasks/{task_id}/history` | History |
| GET | `/api/tasks/{task_id}/executions` | Task Executions |
| GET | `/api/tasks/{task_id}/files` | Task Files |
| POST | `/api/executions/{execution_id}/cancel` | Cancel Execution |

### User actions

| Method | Path | Description |
|---|---|---|
| GET | `/api/actions` | List Actions |
| GET | `/api/actions/{action_id}` | Get Action |
| POST | `/api/actions/{action_id}/respond` | Submit Response |
| POST | `/api/actions/{action_id}/approve` | Approve |
| POST | `/api/actions/{action_id}/reject` | Reject |

## WebSocket

`ws://127.0.0.1:8000/ws` (optionally `?project_id=<id>` to receive only one project's events).
Connections from browser origins other than localhost and the configured CORS origins are refused.

Every message has this shape (secrets are redacted before publishing):

```json
{"type": "task.updated", "project_id": "…", "data": {"…": "…"}, "ts": "2026-01-01T00:00:00+00:00"}
```

A `{"type": "ping"}` keep-alive is sent every 25 seconds without other traffic.

| Event | Emitted when |
|---|---|
| `project.updated` | Project status or phase changed |
| `project.progress` | Task completion changed project progress |
| `task.created` | A task was created (by the user, the Project Manager or another agent) |
| `task.updated` | A task changed status, assignee or content |
| `execution.created` | An agent execution started |
| `execution.updated` | An execution finished, failed, timed out or was cancelled |
| `execution.log` | A log line was added to a running execution |
| `message.created` | An agent (or the user) posted a message |
| `action.created` | A user action (approval, clarification, …) was created |
| `action.updated` | A user action was answered or cancelled |
| `requirements.analyzed` | A new requirement version is ready for review |
| `file.written` | An agent wrote a file to the workspace |
| `review.started` | Quality gates started for a task |
| `review.stage` | A quality-gate stage finished |
| `review.completed` | All quality gates finished |
| `command.finished` | A build, test or approved command finished |
| `deployment.updated` | A deployment changed status |
| `audit` | An audited operation happened |

## Typical flow

Create a project:

```bash
curl -s -X POST http://127.0.0.1:8000/api/projects -H 'Content-Type: application/json' -d '{"name": "Shop", "tech_stack": {"backend": "Python / FastAPI", "frontend": "React", "database": "PostgreSQL", "architecture": "Layered (monolith)"}}'
```

Upload a requirement document:

```bash
curl -s -F file=@requirements.pdf http://127.0.0.1:8000/api/projects/<id>/documents
```

Start the requirement analysis:

```bash
curl -s -X POST http://127.0.0.1:8000/api/projects/<id>/start
```

List the actions waiting for you:

```bash
curl -s 'http://127.0.0.1:8000/api/actions?project_id=<id>'
```

Approve one:

```bash
curl -s -X POST http://127.0.0.1:8000/api/actions/<action_id>/respond -H 'Content-Type: application/json' -d '{"decision": "approved"}'
```

Follow progress through the WebSocket, `GET /api/projects/<id>/tasks` and `GET /api/executions?project_id=<id>`.
