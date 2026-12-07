"""Import all models so SQLAlchemy metadata (and Alembic) sees every table."""
from app.models.agent import Agent, AgentAssignment, AgentConfiguration
from app.models.execution import (
    AgentExecution,
    AgentMessage,
    ArchitectureDecision,
    GeneratedFile,
    UsageRecord,
)
from app.models.project import AppSetting, Project, ProjectVersion
from app.models.provider import LLMProvider, ModelConfiguration
from app.models.requirement import Requirement, RequirementDocument, RequirementVersion
from app.models.review import (
    BuildExecution,
    CodeReview,
    Deployment,
    ReviewFinding,
    SecurityFinding,
    TestExecution,
)
from app.models.task import Epic, Task, TaskDependency, TaskEvent
from app.models.user_action import Approval, AuditLog, UserAction

__all__ = [
    "Agent", "AgentAssignment", "AgentConfiguration", "AgentExecution", "AgentMessage",
    "AppSetting", "Approval", "ArchitectureDecision", "AuditLog", "BuildExecution", "CodeReview",
    "Deployment", "Epic", "GeneratedFile", "LLMProvider", "ModelConfiguration", "Project",
    "ProjectVersion", "Requirement", "RequirementDocument", "RequirementVersion", "ReviewFinding",
    "SecurityFinding", "Task", "TaskDependency", "TaskEvent", "TestExecution", "UsageRecord",
    "UserAction",
]
