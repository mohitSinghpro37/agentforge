"""Status and type enumerations shared by models, schemas and services."""
from __future__ import annotations

from enum import StrEnum


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    ANALYZING = "analyzing"
    AWAITING_APPROVAL = "awaiting_requirements_approval"
    PLANNING = "planning"
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    AWAITING_DEPLOYMENT_APPROVAL = "awaiting_deployment_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProjectPhase(StrEnum):
    REQUIREMENT_ANALYSIS = "requirement_analysis"
    ARCHITECTURE = "architecture_design"
    DATABASE = "database_design"
    BACKEND = "backend_development"
    FRONTEND = "frontend_development"
    INTEGRATION = "integration"
    TESTING = "testing"
    CODE_REVIEW = "code_review"
    SECURITY_REVIEW = "security_review"
    DEPLOYMENT = "deployment_preparation"
    DOCUMENTATION = "documentation"


PHASE_ORDER = [p.value for p in ProjectPhase]


class TaskStatus(StrEnum):
    BACKLOG = "backlog"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    AWAITING_HUMAN = "awaiting_human_input"
    AWAITING_REVIEW = "awaiting_review"
    CHANGES_REQUESTED = "changes_requested"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_TASK_STATUSES = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}


class TaskType(StrEnum):
    REQUIREMENT_ANALYSIS = "requirement_analysis"
    PLANNING = "planning"
    ARCHITECTURE = "architecture"
    DATABASE = "database"
    BACKEND = "backend"
    FRONTEND = "frontend"
    INTEGRATION = "integration"
    TESTING = "testing"
    CODE_REVIEW = "code_review"
    SECURITY_REVIEW = "security_review"
    DEPLOYMENT = "deployment"
    DOCUMENTATION = "documentation"
    BUSINESS_ANALYSIS = "business_analysis"
    CONSULTATION = "consultation"
    FIX = "fix"
    HUMAN = "human"
    OTHER = "other"


CODE_TASK_TYPES = {
    TaskType.BACKEND, TaskType.FRONTEND, TaskType.DATABASE, TaskType.INTEGRATION,
    TaskType.TESTING, TaskType.FIX, TaskType.DEPLOYMENT,
}


class Priority(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class MessageType(StrEnum):
    INFORMATION = "information"
    QUESTION = "question"
    DECISION = "decision"
    TASK_ASSIGNMENT = "task_assignment"
    REVIEW_FEEDBACK = "review_feedback"
    BLOCKER = "blocker"
    ESCALATION = "escalation"
    APPROVAL_REQUEST = "approval_request"


class UserActionType(StrEnum):
    CLARIFICATION = "clarification"
    APPROVAL = "approval"
    INPUT = "input"
    REQUIREMENTS_APPROVAL = "requirements_approval"
    REQUIREMENT_CHANGE_APPROVAL = "requirement_change_approval"
    ARCHITECTURE_APPROVAL = "architecture_approval"
    CONFLICT = "conflict"
    FILE_OVERWRITE = "file_overwrite"
    COMMAND_APPROVAL = "command_approval"
    DEPLOYMENT_APPROVAL = "deployment_approval"
    ESCALATION = "escalation"
    TASK = "task"  # a task assigned to the human


class UserActionStatus(StrEnum):
    PENDING = "pending"
    RESPONDED = "responded"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class RequirementVersionStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


class ReviewStage(StrEnum):
    SYNTAX = "syntax_validation"
    BUILD = "build_validation"
    UNIT_TEST = "unit_test_validation"
    INTEGRATION_TEST = "integration_test_validation"
    CODE_QUALITY = "code_quality_review"
    SECURITY = "security_review"
    ARCHITECTURE = "architecture_compliance"
    ACCEPTANCE = "acceptance_criteria_validation"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "informational"


SEVERITY_RANK = {Severity.CRITICAL: 4, Severity.HIGH: 3, Severity.MEDIUM: 2, Severity.LOW: 1, Severity.INFO: 0}


class DeploymentStatus(StrEnum):
    PREPARED = "prepared"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ActorType(StrEnum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"
