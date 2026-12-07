"""In-process event bus bridging worker threads to WebSocket subscribers."""
from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.security import redact_obj

logger = logging.getLogger(__name__)


class EventBus:
    """Thread-safe publish/subscribe. Publishing never blocks the worker thread."""

    def __init__(self) -> None:
        self._subscribers: dict[int, tuple[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop, str | None]] = {}
        self._lock = threading.Lock()
        self._next = 0

    def subscribe(self, project_id: str | None = None) -> tuple[int, asyncio.Queue[dict[str, Any]]]:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._next += 1
            sid = self._next
            self._subscribers[sid] = (q, loop, project_id)
        return sid, q

    def unsubscribe(self, sid: int) -> None:
        with self._lock:
            self._subscribers.pop(sid, None)

    def publish(self, event_type: str, data: dict[str, Any], project_id: str | None = None) -> None:
        event = {
            "type": event_type,
            "project_id": project_id,
            "data": redact_obj(data),
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        with self._lock:
            subs = list(self._subscribers.values())
        for q, loop, filt in subs:
            if filt and project_id and filt != project_id:
                continue
            try:
                loop.call_soon_threadsafe(self._put, q, event)
            except RuntimeError:  # loop closed
                continue

    @staticmethod
    def _put(q: asyncio.Queue[dict[str, Any]], event: dict[str, Any]) -> None:
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:  # pragma: no cover
                pass
        q.put_nowait(event)


event_bus = EventBus()
