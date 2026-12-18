"""WebSocket relay: /api/streams/{scenario_id}, live simulation ticks.

Read-only telemetry, so a simple poll-and-push loop against the session's
thread-safe latest snapshot is sufficient; no bidirectional control flows
over this channel (controls.py owns run/pause/step/reset).
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from core.deps import SessionRegistry, get_registry

router = APIRouter(prefix="/streams", tags=["streams"])


@router.websocket("/{scenario_id}")
async def stream_scenario(
    websocket: WebSocket,
    scenario_id: str,
    registry: SessionRegistry = Depends(get_registry),
) -> None:
    await websocket.accept()
    session = registry.get_or_create(scenario_id)
    last_tick: tuple[str | None, int] | None = None
    with contextlib.suppress(WebSocketDisconnect):
        while True:
            record = session.latest_record()
            if record is None and last_tick is not None:
                last_tick = None
                await websocket.send_json(None)
            elif record is not None and (record.state.run_id, record.state.tick) != last_tick:
                last_tick = (record.state.run_id, record.state.tick)
                await websocket.send_text(record.model_dump_json(by_alias=True))
            await asyncio.sleep(session.refresh_interval_sec)
