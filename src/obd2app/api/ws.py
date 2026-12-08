"""Live WebSocket. No message on this socket can write to the vehicle."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from obd2app.core.session import Session

router = APIRouter()


@router.websocket("/ws/live")
async def live(ws: WebSocket) -> None:
    session: Session = ws.app.state.session
    await ws.accept()
    queue: asyncio.Queue[dict[str, object]] = asyncio.Queue(maxsize=32)
    session.add_ws(queue)
    await ws.send_json(session.hello())
    await ws.send_json({"type": "connection", **session.connection_view()})
    await ws.send_json({"type": "pids", "supported": session.pids_view()})
    latest = session.latest_view()
    items = latest.get("items")
    if isinstance(items, list) and items:
        await ws.send_json(
            {
                "type": "samples",
                "t": int(session.clock.time() * 1000),
                "items": [
                    {
                        "k": item["key"],
                        "v": item["value"],
                        "ok": True,
                        "t": item.get("t"),
                    }
                    for item in items
                    if isinstance(item, dict) and "key" in item and item.get("value") is not None
                ],
            }
        )
    await ws.send_json(session.derived_view())
    sender = asyncio.create_task(_pump(ws, queue))
    try:
        while True:
            message = await ws.receive_json()
            if not isinstance(message, dict):
                await ws.send_json(
                    {"type": "error", "code": "bad_message", "message": "expected an object"}
                )
                continue
            kind = message.get("type")
            if kind == "ping":
                await ws.send_json({"type": "pong"})
            elif kind == "subscribe" and isinstance(message.get("keys"), list):
                session.subscribe_keys([str(key) for key in message["keys"]])
            elif kind == "hello":
                await ws.send_json(session.hello())
            else:
                await ws.send_json(
                    {"type": "error", "code": "ignored", "message": "unknown message"}
                )
    except WebSocketDisconnect:
        pass
    finally:
        sender.cancel()
        session.remove_ws(queue)


async def _pump(ws: WebSocket, queue: asyncio.Queue[dict[str, object]]) -> None:
    try:
        while True:
            message = await queue.get()
            await ws.send_json(message)
    except Exception:
        return
