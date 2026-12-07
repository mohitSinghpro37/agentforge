"""Agent-to-agent (and agent-to-user) messaging with bounded consultations."""
from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.enums import MessageType, TaskStatus, TaskType
from app.core.events import event_bus
from app.models.agent import Agent, AgentAssignment
from app.models.execution import AgentMessage
from app.models.project import Project
from app.models.task import Task


class MessagingError(Exception):
    pass


def project_agents(db: Session, project_id: str) -> list[Agent]:
    """Agents participating in a project: assigned global agents + project-scoped agents (enabled only)."""
    assigned = select(AgentAssignment.agent_id).where(AgentAssignment.project_id == project_id)
    return list(db.scalars(
        select(Agent).where(Agent.enabled.is_(True), or_(Agent.id.in_(assigned), Agent.project_id == project_id))
        .order_by(Agent.name)
    ))


def find_project_agent(db: Session, project_id: str, slug_or_id: str) -> Agent | None:
    for a in project_agents(db, project_id):
        if a.slug == slug_or_id or a.id == slug_or_id or a.role == slug_or_id:
            return a
    return None


def message_to_dict(m: AgentMessage) -> dict:
    return {
        "id": m.id, "project_id": m.project_id, "task_id": m.task_id, "sender_type": m.sender_type,
        "sender_agent_id": m.sender_agent_id, "sender_name": m.sender_name, "recipient_type": m.recipient_type,
        "recipient_agent_id": m.recipient_agent_id, "recipient_name": m.recipient_name,
        "message_type": m.message_type, "content": m.content, "created_at": m.created_at.isoformat() if m.created_at else None,
        "in_reply_to_id": m.in_reply_to_id,
    }


def send_message(
    db: Session,
    project: Project,
    *,
    sender: Agent | None,
    to: str,
    message_type: str,
    content: str,
    task: Task | None = None,
    execution_id: str | None = None,
    sender_type: str = "agent",
    depth: int = 0,
) -> AgentMessage:
    try:
        mtype = MessageType(message_type or "information")
    except ValueError as exc:
        raise MessagingError(f"Unknown message type '{message_type}'") from exc
    settings = project.settings or {}
    if task is not None and sender is not None:
        sent = db.scalar(select(func.count()).select_from(AgentMessage).where(
            AgentMessage.task_id == task.id, AgentMessage.sender_agent_id == sender.id))
        if sent >= int(settings.get("max_messages_per_task", 10)):
            raise MessagingError("Message limit for this task reached; escalate to the user instead")

    recipient_type, recipient, recipient_name = "group", None, "all"
    if to in ("user", "human"):
        recipient_type, recipient_name = "user", "user"
    elif to not in ("all", "team", "*"):
        recipient = find_project_agent(db, project.id, to)
        if recipient is None:
            raise MessagingError(f"No agent '{to}' participates in this project")
        recipient_type, recipient_name = "agent", recipient.name

    msg = AgentMessage(
        project_id=project.id, task_id=task.id if task else None, execution_id=execution_id,
        sender_type=sender_type, sender_agent_id=sender.id if sender else None,
        sender_name=sender.name if sender else ("User" if sender_type == "user" else "System"),
        recipient_type=recipient_type, recipient_agent_id=recipient.id if recipient else None,
        recipient_name=recipient_name, message_type=mtype, content=content[:20000], consultation_depth=depth,
    )
    db.add(msg)
    db.flush()
    event_bus.publish("message.created", message_to_dict(msg), project.id)

    # A question to a specific agent becomes a bounded consultation task for that agent.
    if (
        mtype == MessageType.QUESTION and recipient is not None and sender is not None
        and depth < int(settings.get("max_consultation_depth", 2))
    ):
        from app.services.task_service import create_task

        create_task(
            db, project.id, actor=f"agent:{sender.slug}",
            title=f"Answer question from {sender.name}"[:300],
            description=content[:4000], task_type=TaskType.CONSULTATION, priority="high",
            status=TaskStatus.READY, assigned_agent_id=recipient.id,
            context={"asked_by": sender.slug, "question_message_id": msg.id, "consultation_depth": depth + 1},
            parent_task_id=task.id if task else None,
            expected_output="An answer message to the asking agent",
        )
    return msg


def inbox(db: Session, project_id: str, agent: Agent, limit: int = 20) -> list[AgentMessage]:
    return list(db.scalars(
        select(AgentMessage).where(
            AgentMessage.project_id == project_id,
            AgentMessage.read.is_(False),
            or_(AgentMessage.recipient_agent_id == agent.id, AgentMessage.recipient_type == "group"),
            or_(AgentMessage.sender_agent_id.is_(None), AgentMessage.sender_agent_id != agent.id),
        ).order_by(AgentMessage.created_at.desc()).limit(limit)
    ))
