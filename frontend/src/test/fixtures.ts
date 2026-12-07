import type { Agent, Dashboard, Provider, Task, UserAction } from "@/lib/types";

export const dashboard: Dashboard = {
  projects: { total: 3, active: 1, completed: 2, failed: 0, by_status: { completed: 2, in_progress: 1 } },
  agents: { total: 13, enabled: 12, active: 2 },
  tasks: { by_status: { completed: 7, in_progress: 2, blocked: 1 }, in_progress: 2, awaiting_review: 1, assigned_to_user: 0 },
  actions: { pending: 4, approvals: 2 },
  usage: {
    input_tokens: 1000, output_tokens: 234, calls: 5, calls_without_reported_usage: 0, estimated_cost: 0.0123, cost_note: "",
    priced_calls: 5, daily: [{ date: "2026-12-01", tokens: 1234, cost: 0.0123 }], by_model: [],
  },
  active_projects: [{ id: "p1", name: "Billing Portal", status: "in_progress", phase: "backend_development", progress: 42 }],
  recent_executions: [{ id: "e1", agent_name: "Backend Developer Agent", status: "completed", project_id: "p1", project_name: "Billing Portal", task_id: "t1", created_at: new Date().toISOString(), error: null }],
  recent_updates: [],
};

export const agent = (over: Partial<Agent> = {}): Agent => ({
  id: "a1", slug: "backend_developer", name: "Backend Developer Agent", description: "Builds APIs", role: "backend_developer",
  system_prompt: "You are…", responsibilities: [], skills: [], tools: [], task_types: ["backend"],
  permissions: { read_files: true, write_files: true, run_commands: true, create_tasks: false, message_agents: true, request_human_input: true, record_decisions: false },
  provider_id: null, provider_name: "Mock (demo)", model_name: null, temperature: 0.2, max_tokens: 8000, enabled: true, is_builtin: true,
  project_id: null, reports_to_id: null, memory: [], created_at: "", updated_at: "", current_task: null, last_execution: null, stats: {},
  ...over,
});

export const provider = (over: Partial<Provider> = {}): Provider => ({
  id: "pr1", name: "Mock (demo)", provider_type: "mock", base_url: null, config: {}, default_model: "mock-deterministic", enabled: true,
  status: "unknown", last_checked_at: null, last_error: null, available_models: [], credential_env_var: null, has_credentials: false,
  credential_source: "none", credential_hint: null,
  capabilities: { streaming: false, tool_calling: false, json_mode: true, list_models: true, usage_reporting: true, system_prompt: true, temperature: true, local: true },
  requires_api_key: false, display_name: "Mock", created_at: "", updated_at: "", ...over,
});

export const task = (over: Partial<Task> = {}): Task => ({
  id: "t1", project_id: "p1", epic_id: null, parent_task_id: null, key: "T-001", title: "Build login API", description: "Implement login",
  task_type: "backend", phase: "backend_development", priority: "high", status: "ready", complexity: 3, assigned_agent_id: "a1",
  assigned_agent_name: "Backend Developer Agent", assigned_to_user: false, acceptance_criteria: ["Returns a token"], expected_output: "",
  actual_output: null, review_required: true, retry_count: 0, tokens_used: 0, progress: 0, created_by: "agent", due_date: null,
  started_at: null, completed_at: null, created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", context: {}, depends_on: [], ...over,
});

export const action = (over: Partial<UserAction> = {}): UserAction => ({
  id: "ua1", project_id: "p1", task_id: null, execution_id: null, requested_by_agent_id: null, requested_by: "Requirement Analysis Agent",
  action_type: "requirements_approval", title: "Review and approve requirements v1", description: "Please review.", priority: "high",
  status: "pending", payload: {}, options: [], response: null, due_date: null, responded_at: null, created_at: "2026-12-01T00:00:00Z",
  project_name: "Billing Portal", task_key: "T-001", ...over,
});
