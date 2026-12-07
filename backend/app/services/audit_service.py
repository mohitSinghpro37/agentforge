from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import event_bus
from app.core.security import redact_obj
from app.models.user_action import AuditLog

logger = logging.getLogger("agentforge.audit")


def audit(
    db: Session,
    action: str,
    *,
    actor_type: str = "system",
    actor_id: str | None = None,
    project_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        project_id=project_id, actor_type=actor_type, actor_id=actor_id, action=action,
        target_type=target_type, target_id=target_id, detail=redact_obj(detail or {}),
    )
    db.add(entry)
    logger.info("audit %s by %s:%s on %s:%s", action, actor_type, actor_id, target_type, target_id)
    event_bus.publish("audit", {"action": action, "actor_type": actor_type, "actor_id": actor_id,
                                "target_type": target_type, "target_id": target_id}, project_id)
    return entry
