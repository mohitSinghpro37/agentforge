"""API request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- projects
class TechStack(BaseModel):
    frontend: str = "React"
    backend: str = "Python / FastAPI"
    database: str = "PostgreSQL"
    architecture: str = "Layered (monolith)"
    other: str | None = None


class AgentOverride(BaseModel):
    agent_id: str
    provider_id: str | None = None
    model_name: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=256, le=128000)
    system_prompt_append: str | None = None


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20000)
    tech_stack: TechStack = Field(default_factory=TechStack)
    workspace_path: str | None = None
    existing_repository: bool = False
    agent_ids: list[str] | None = None
    agent_overrides: list[AgentOverride] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    tech_stack: TechStack | None = None
    settings: dict[str, Any] | None = None


class ProjectOut(ORM):
    id: str
    name: str
    description: str
    status: str
    phase: str | None
    tech_stack: dict[str, Any]
    settings: dict[str, Any]
    workspace_path: str
    existing_repository: bool
    is_sample: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    progress: int = 0
    task_stats: dict[str, int] = Field(default_factory=dict)
    pending_actions: int = 0


class DocumentOut(ORM):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    extraction_error: str | None
    analyzed_in_version_id: str | None
    created_at: datetime
    text_preview: str = ""


# ---------------------------------------------------------------- requirements
class RequirementOut(ORM):
    id: str
    code: str
    category: str
    title: str
    description: str
    priority: str
    source: str
    change_type: str | None


class RequirementVersionOut(ORM):
    id: str
    version_number: int
    status: str
    analysis: dict[str, Any]
    change_summary: dict[str, Any] | None
    source_document_ids: list[str]
    created_by: str
    created_at: datetime
    approved_at: datetime | None
    approved_by: str | None
    review_comment: str | None


class RequirementUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: str | None = None


class AnalyzeRequest(BaseModel):
    document_ids: list[str] | None = None
    change: bool | None = None  # None: auto (change analysis if an approved version exists)


class ApprovalDecision(BaseModel):
    approved: bool
    comment: str | None = None


# ---------------------------------------------------------------- agents
class AgentBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    role: str = Field(min_length=1, max_length=80)
    system_prompt: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    task_types: list[str] = Field(default_factory=list)
    permissions: dict[str, bool] = Field(default_factory=dict)
    provider_id: str | None = None
    model_name: str | None = None
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=8000, ge=256, le=128000)
    enabled: bool = True
    reports_to_id: str | None = None


class AgentCreate(AgentBase):
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9_]{2,80}$")
    project_id: str | None = None


class AgentUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    role: str | None = None
    system_prompt: str | None = None
    responsibilities: list[str] | None = None
    skills: list[str] | None = None
    tools: list[str] | None = None
    task_types: list[str] | None = None
    permissions: dict[str, bool] | None = None
    provider_id: str | None = None
    model_name: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=256, le=128000)
    enabled: bool | None = None
    reports_to_id: str | None = None


class AgentOut(ORM):
    id: str
    slug: str
    name: str
    description: str
    role: str
    system_prompt: str
    responsibilities: list[str]
    skills: list[str]
    tools: list[str]
    task_types: list[str]
    permissions: dict[str, bool]
    provider_id: str | None
    model_name: str | None
    temperature: float
    max_tokens: int
    enabled: bool
    is_builtin: bool
    project_id: str | None
    reports_to_id: str | None
    memory: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime
    provider_name: str | None = None
    current_task: dict[str, Any] | None = None
    last_execution: dict[str, Any] | None = None
    stats: dict[str, int] = Field(default_factory=dict)


class AgentProjectConfig(BaseModel):
    provider_id: str | None = None
    model_name: str | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=256, le=128000)
    system_prompt_append: str = ""
    enabled: bool = True


# ---------------------------------------------------------------- tasks
class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    task_type: str = "other"
    priority: str = "medium"
    phase: str | None = None
    epic_id: str | None = None
    assigned_agent_id: str | None = None
    assigned_to_user: bool = False
    acceptance_criteria: list[str] = Field(default_factory=list)
    expected_output: str = ""
    depends_on: list[str] = Field(default_factory=list)
    review_required: bool = False
    complexity: int = Field(default=3, ge=1, le=8)
    due_date: datetime | None = None
    status: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    task_type: str | None = None
    priority: str | None = None
    phase: str | None = None
    acceptance_criteria: list[str] | None = None
    expected_output: str | None = None
    review_required: bool | None = None
    complexity: int | None = Field(default=None, ge=1, le=8)
    due_date: datetime | None = None


class TaskAssign(BaseModel):
    agent_id: str | None = None
    to_user: bool = False


class TaskStatusChange(BaseModel):
    status: str
    comment: str | None = None


class DependencyAdd(BaseModel):
    depends_on_id: str


class TaskOut(ORM):
    id: str
    project_id: str
    epic_id: str | None
    parent_task_id: str | None
    key: str
    title: str
    description: str
    task_type: str
    phase: str | None
    priority: str
    status: str
    complexity: int
    assigned_agent_id: str | None
    assigned_to_user: bool
    acceptance_criteria: list[str]
    expected_output: str
    actual_output: str | None
    review_required: bool
    retry_count: int
    tokens_used: int
    progress: int
    created_by: str
    due_date: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    context: dict[str, Any]
    depends_on: list[str] = Field(default_factory=list)
    assigned_agent_name: str | None = None


class EpicOut(ORM):
    id: str
    title: str
    description: str
    phase: str | None
    order_index: int


# ---------------------------------------------------------------- providers
class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider_type: str
    base_url: str | None = None
    api_key: str | None = Field(default=None, description="Write-only; stored encrypted and never returned")
    credential_env_var: str | None = Field(default=None, pattern=r"^[A-Z_][A-Z0-9_]{0,119}$")
    default_model: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class ProviderUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    credential_env_var: str | None = Field(default=None, pattern=r"^([A-Z_][A-Z0-9_]{0,119})?$")
    default_model: str | None = None
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class ModelConfigIn(BaseModel):
    model_name: str
    display_name: str | None = None
    input_price_per_mtok: float | None = Field(default=None, ge=0)
    output_price_per_mtok: float | None = Field(default=None, ge=0)
    context_window: int | None = None
    max_output_tokens: int | None = None
    enabled: bool = True


class ModelConfigOut(ORM, ModelConfigIn):
    id: str
    provider_id: str


# ---------------------------------------------------------------- actions / messages
class ActionResponse(BaseModel):
    decision: str | None = Field(default=None, description="approved | rejected | done (approval types require approved/rejected)")
    response: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class UserActionOut(ORM):
    id: str
    project_id: str
    task_id: str | None
    execution_id: str | None
    requested_by_agent_id: str | None
    requested_by: str
    action_type: str
    title: str
    description: str
    priority: str
    status: str
    payload: dict[str, Any]
    options: list[str]
    response: str | None
    due_date: datetime | None
    responded_at: datetime | None
    created_at: datetime
    project_name: str | None = None
    task_key: str | None = None


class MessageCreate(BaseModel):
    to: str = "all"
    message_type: str = "information"
    content: str = Field(min_length=1, max_length=20000)
    task_id: str | None = None


class ExecutionOut(ORM):
    id: str
    project_id: str
    task_id: str | None
    agent_id: str | None
    agent_name: str
    provider_type: str | None
    provider_name: str | None
    model_name: str | None
    status: str
    attempt: int
    iterations: int
    input: dict[str, Any]
    output: str | None
    parsed_output: dict[str, Any] | None
    logs: list[dict[str, Any]]
    input_tokens: int
    output_tokens: int
    estimated_cost: float | None
    cost_is_estimate: bool
    error: str | None
    triggered_by: str
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime


class ReviewStart(BaseModel):
    task_id: str
