// Types mirror the backend's API responses (see /docs for the OpenAPI schema).

export type ID = string;

export interface TechStack {
  frontend?: string | null;
  backend?: string | null;
  database?: string | null;
  architecture?: string | null;
  [key: string]: string | null | undefined;
}

export interface Project {
  id: ID;
  name: string;
  description: string;
  status: string;
  phase: string | null;
  tech_stack: TechStack;
  settings: Record<string, unknown>;
  workspace_path: string;
  existing_repository: boolean;
  is_sample: boolean;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  progress: number;
  task_stats: Record<string, number>;
  pending_actions: number;
}

export interface Epic {
  id: ID;
  title: string;
  description: string;
  phase: string | null;
  order_index: number;
}

export interface Task {
  id: ID;
  project_id: ID;
  epic_id: ID | null;
  parent_task_id: ID | null;
  key: string;
  title: string;
  description: string;
  task_type: string;
  phase: string | null;
  priority: string;
  status: string;
  complexity: number;
  assigned_agent_id: ID | null;
  assigned_agent_name?: string | null;
  assigned_to_user: boolean;
  acceptance_criteria: string[];
  expected_output: string;
  actual_output: string | null;
  review_required: boolean;
  retry_count: number;
  tokens_used: number;
  progress: number;
  created_by: string;
  due_date: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  context: Record<string, unknown>;
  depends_on: ID[];
}

export interface TaskEvent {
  id: ID;
  event: string;
  from_status: string | null;
  to_status: string | null;
  actor: string;
  detail: string;
  created_at: string;
}

export interface AgentPermissions {
  read_files: boolean;
  write_files: boolean;
  run_commands: boolean;
  create_tasks: boolean;
  message_agents: boolean;
  request_human_input: boolean;
  record_decisions: boolean;
  [key: string]: boolean;
}

export interface Agent {
  id: ID;
  slug: string;
  name: string;
  description: string;
  role: string;
  system_prompt: string;
  responsibilities: string[];
  skills: string[];
  tools: string[];
  task_types: string[];
  permissions: AgentPermissions;
  provider_id: ID | null;
  provider_name?: string | null;
  model_name: string | null;
  temperature: number;
  max_tokens: number;
  enabled: boolean;
  is_builtin: boolean;
  project_id: ID | null;
  reports_to_id: ID | null;
  memory: { note: string; ts?: string; project_id?: string }[];
  created_at: string;
  updated_at: string;
  current_task: { id: ID; key: string; title: string } | null;
  last_execution: { id: ID; status: string; created_at: string; error: string | null } | null;
  stats: Record<string, number>;
}

export interface ProjectAgent {
  agent_id: ID;
  slug: string;
  name: string;
  role: string;
  enabled: boolean;
  assigned: boolean;
  project_scoped: boolean;
  override: {
    provider_id: ID | null;
    model_name: string | null;
    temperature: number | null;
    max_tokens: number | null;
    system_prompt_append: string;
    enabled: boolean;
  } | null;
}

export interface ProviderCapabilities {
  streaming: boolean;
  tool_calling: boolean;
  json_mode: boolean;
  list_models: boolean;
  usage_reporting: boolean;
  system_prompt: boolean;
  temperature: boolean;
  local: boolean;
}

export interface Provider {
  id: ID;
  name: string;
  provider_type: string;
  base_url: string | null;
  config: Record<string, unknown>;
  default_model: string | null;
  enabled: boolean;
  status: string;
  last_checked_at: string | null;
  last_error: string | null;
  available_models: string[];
  credential_env_var: string | null;
  has_credentials: boolean;
  credential_source: string;
  credential_hint: string | null;
  capabilities: ProviderCapabilities;
  requires_api_key: boolean;
  display_name: string;
  created_at: string;
  updated_at: string;
}

export interface ProviderType {
  type: string;
  display_name: string;
  requires_api_key: boolean;
  default_base_url: string | null;
  capabilities: ProviderCapabilities;
  suggested_models: string[];
  default_env_var: string | null;
}

export interface ProviderTestResult {
  ok: boolean;
  message: string;
  latency_ms: number | null;
  models: string[];
}

export interface UserAction {
  id: ID;
  project_id: ID;
  task_id: ID | null;
  execution_id: ID | null;
  requested_by_agent_id: ID | null;
  requested_by: string;
  action_type: string;
  title: string;
  description: string;
  priority: string;
  status: string;
  payload: Record<string, unknown>;
  options: string[];
  response: string | null;
  due_date: string | null;
  responded_at: string | null;
  created_at: string;
  project_name?: string;
  task_key?: string | null;
}

export interface RequirementItem {
  id: ID;
  code: string;
  category: string;
  title: string;
  description: string;
  priority: string;
  source: string;
  change_type: string | null;
}

export interface RequirementVersion {
  id: ID;
  version_number: number;
  status: string;
  analysis: Record<string, unknown>;
  change_summary: {
    added?: { code?: string; title?: string }[];
    modified?: { code?: string; title?: string }[];
    removed?: { code?: string; title?: string }[];
    impacted_tasks?: { id: ID; key: string; title: string; status: string; reason?: string }[];
    [key: string]: unknown;
  } | null;
  source_document_ids: ID[];
  created_by: string;
  approved_at: string | null;
  approved_by: string | null;
  review_comment: string | null;
  created_at: string;
  item_count?: number;
}

export interface RequirementDocument {
  id: ID;
  filename: string;
  content_type: string;
  size_bytes: number;
  extraction_error: string | null;
  analyzed_in_version_id: ID | null;
  created_at: string;
  text_preview: string;
}

export interface Execution {
  id: ID;
  project_id: ID;
  task_id: ID | null;
  agent_id: ID | null;
  agent_name: string;
  provider_type: string | null;
  provider_name: string | null;
  model_name: string | null;
  status: string;
  attempt: number;
  iterations: number;
  input: Record<string, unknown>;
  output: string | null;
  parsed_output: Record<string, unknown> | null;
  logs: LogLine[];
  input_tokens: number;
  output_tokens: number;
  estimated_cost: number | null;
  cost_is_estimate: boolean;
  error: string | null;
  triggered_by: string;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
}

export interface LogLine {
  ts: string;
  level: string;
  message: string;
  execution_id?: ID;
  agent_name?: string;
  task_id?: ID | null;
  project_id?: ID;
}

export interface AgentMessage {
  id: ID;
  project_id: ID;
  task_id: ID | null;
  task_key?: string | null;
  sender_type: string;
  sender_agent_id: ID | null;
  sender_name: string;
  recipient_type: string;
  recipient_agent_id: ID | null;
  recipient_name: string;
  message_type: string;
  content: string;
  created_at: string;
  in_reply_to_id: ID | null;
}

export interface Decision {
  id: ID;
  key: string;
  title: string;
  context: string;
  decision: string;
  consequences: string;
  status: string;
  agent_id: ID | null;
  task_id: ID | null;
  created_at: string;
}

export interface FileEntry {
  path: string;
  size: number;
  tracked: boolean;
  version: number | null;
  last_task: string | null;
  modified_outside: boolean;
  updated_at: string | null;
}

export interface FileList {
  root: string;
  files: FileEntry[];
  git: boolean;
}

export interface FileContent {
  path: string;
  binary: boolean;
  content: string | null;
  truncated?: boolean;
}

export interface FileHistory {
  path: string;
  versions: {
    version: number;
    operation: string;
    sha256: string;
    size: number;
    task: string[] | null;
    execution_id: ID | null;
    git_commit: string | null;
    created_at: string;
  }[];
  git_log: GitCommit[];
}

export interface GitCommit {
  hash: string;
  author: string;
  date: string;
  message: string;
}

export interface ReviewStageResult {
  stage: string;
  status: string;
  summary: string;
  required: boolean;
  duration_s: number;
}

export interface Review {
  id: ID;
  project_id: ID;
  task_id: ID | null;
  task_key: string | null;
  task_title: string | null;
  status: string;
  result: string | null;
  summary: string;
  reviewed_files: string[];
  stages: ReviewStageResult[];
  triggered_by: string;
  corrective_task_id: ID | null;
  created_at: string;
  completed_at: string | null;
  reviewer_agent_id: ID | null;
}

export interface Finding {
  id: ID;
  review_id: ID;
  stage: string;
  severity: string;
  title: string;
  explanation: string;
  file_path: string | null;
  line: number | null;
  suggested_fix: string;
  source: string;
  status: string;
  created_at: string;
}

export interface SecurityFinding extends Omit<Finding, "stage"> {
  category: string;
  cwe: string | null;
}

export interface CommandRun {
  id: ID;
  name: string;
  command: string;
  working_dir: string;
  status: string;
  exit_code: number | null;
  output: string;
  skip_reason: string | null;
  duration_seconds: number | null;
  initiated_by: string;
  task_id: ID | null;
  review_id: ID | null;
  created_at: string;
}

export interface Deployment {
  id: ID;
  project_id: ID;
  task_id: ID | null;
  target: string;
  status: string;
  config_files: string[];
  environment_requirements: string[];
  readiness: Record<string, unknown>;
  logs: string;
  result: string | null;
  approved_by: string | null;
  approved_at: string | null;
  duration_seconds: number | null;
  created_at: string;
  updated_at: string;
}

export interface Dashboard {
  projects: { total: number; active: number; completed: number; failed: number; by_status: Record<string, number> };
  agents: { total: number; enabled: number; active: number };
  tasks: { by_status: Record<string, number>; in_progress: number; awaiting_review: number; assigned_to_user: number };
  actions: { pending: number; approvals: number };
  usage: {
    input_tokens: number;
    output_tokens: number;
    calls: number;
    calls_without_reported_usage: number;
    estimated_cost: number | null;
    cost_note: string;
    priced_calls: number;
    daily: { date: string; tokens: number; cost: number }[];
    by_model: { provider: string; model: string; tokens: number; cost: number | null }[];
  };
  active_projects: { id: ID; name: string; status: string; phase: string | null; progress: number }[];
  recent_executions: {
    id: ID;
    agent_name: string;
    status: string;
    project_id: ID;
    project_name: string;
    task_id: ID | null;
    created_at: string;
    error: string | null;
  }[];
  recent_updates: {
    id: ID;
    action: string;
    actor_type: string;
    actor_id: string | null;
    project_id: ID | null;
    project_name: string | null;
    created_at: string;
  }[];
}

export interface AuditEntry {
  id: ID;
  actor_type: string;
  actor_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface AppSettings {
  app: Record<string, unknown> & { scheduler_running?: boolean };
  stored: Record<string, unknown>;
  environment: { python: string; platform: string; tools: Record<string, boolean> };
  editable?: string[];
}

export interface LiveEvent {
  type: string;
  project_id: ID | null;
  data: Record<string, unknown>;
  ts: string;
}
