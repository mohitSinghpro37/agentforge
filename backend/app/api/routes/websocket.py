from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.events import event_bus

router = APIRouter()


@router.websocket("/ws")
async def events_ws(websocket: WebSocket, project_id: str | None = None) -> None:
    """Real-time stream: agent status, task updates, execution logs, messages, project progress."""
    origin = websocket.headers.get("origin")
    settings = get_settings()
    if origin and origin not in settings.cors_origins and not origin.startswith(("http://localhost", "http://127.0.0.1")):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    sid, queue = event_bus.subscribe(project_id)
    try:
        await websocket.send_json({"type": "connected", "project_id": project_id})
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=25)
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        event_bus.unsubscribe(sid)
        with contextlib.suppress(Exception):
            await websocket.close()
