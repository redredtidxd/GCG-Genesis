"""Owner-scoped WebSocket event stream with persistent cursor and replay."""

from __future__ import annotations

import asyncio
import time
from urllib.parse import urlparse

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.utils import utcnow
from app.services import event_service
from app.services.auth_service import resolve_session

router = APIRouter(tags=["Live Events"])


def _serialize(items):
    return [item.model_dump(mode="json") for item in items]


@router.websocket("/ws/events")
async def event_stream(
    websocket: WebSocket,
    db: DbSession,
    job_id: str | None = Query(default=None, max_length=64),
    worker_id: str | None = Query(default=None, max_length=64),
    evaluation_run_id: str | None = Query(default=None, max_length=64),
    after_id: int = Query(default=0, ge=0),
) -> None:
    settings = get_settings()
    # Reject cross-site WebSocket handshakes (cross-site WebSocket hijacking).
    origin = websocket.headers.get("origin")
    if origin:
        normalized_origin = origin.rstrip("/").lower()
        allowed = {item.rstrip("/").lower() for item in settings.allowed_origins_list}
        host = (websocket.headers.get("host") or "").strip().lower()
        parsed_origin = urlparse(origin)
        same_host = bool(
            host
            and parsed_origin.netloc.lower() == host
            and parsed_origin.scheme in {"http", "https"}
        )
        if normalized_origin not in allowed and not same_host:
            await websocket.close(code=4403)
            return
    token = websocket.cookies.get(settings.session_cookie_name)
    resolved = resolve_session(db, token)
    if resolved is None:
        await websocket.close(code=4401)
        return
    user, _session = resolved
    db.rollback()
    await websocket.accept()

    filters = {
        "training_job_id": job_id,
        "worker_id": worker_id,
        "evaluation_run_id": evaluation_run_id,
    }
    cursor = int(after_id)
    poll_seconds = settings.event_ws_poll_seconds
    heartbeat_seconds = settings.event_ws_heartbeat_seconds
    rate_limit = settings.event_ws_rate_limit_per_minute
    max_replay = settings.event_ws_max_replay
    message_times: list[float] = []
    last_heartbeat = time.monotonic()

    async def send_replay() -> None:
        nonlocal cursor
        while True:
            db.rollback()
            page = event_service.list_events(
                db,
                user.id,
                training_job_id=filters["training_job_id"],
                worker_id=filters["worker_id"],
                evaluation_run_id=filters["evaluation_run_id"],
                after_id=cursor,
                limit=min(100, max_replay),
            )
            if not page.items:
                return
            for event in page.items:
                await websocket.send_json(
                    {"type": "event", "event": event.model_dump(mode="json")}
                )
                cursor = max(cursor, event.id)
            if not page.has_more:
                return

    try:
        await websocket.send_json(
            {
                "type": "connected",
                "cursor": cursor,
                "filters": filters,
                "heartbeat_seconds": heartbeat_seconds,
            }
        )
        await send_replay()
        await websocket.send_json({"type": "ready", "cursor": cursor})

        while True:
            # Receive protocol messages without blocking event polling.
            try:
                message = await asyncio.wait_for(
                    websocket.receive_json(), timeout=poll_seconds
                )
            except asyncio.TimeoutError:
                message = None
            except ValueError:
                await websocket.send_json(
                    {"type": "error", "code": "invalid_message", "message": "Messages must be JSON objects."}
                )
                message = None
            if message is not None:
                now_mono = time.monotonic()
                message_times = [ts for ts in message_times if now_mono - ts < 60.0]
                if len(message_times) >= rate_limit:
                    await websocket.send_json(
                        {"type": "error", "code": "rate_limited", "message": "Too many messages."}
                    )
                    await websocket.close(code=4429)
                    return
                message_times.append(now_mono)
                if not isinstance(message, dict):
                    await websocket.send_json(
                        {"type": "error", "code": "invalid_message", "message": "Messages must be JSON objects."}
                    )
                else:
                    kind = str(message.get("type") or "")
                    if kind == "ping":
                        await websocket.send_json(
                            {"type": "pong", "cursor": cursor, "server_time": utcnow().isoformat()}
                        )
                    elif kind == "subscribe":
                        new_filters = {
                            "training_job_id": message.get("job_id") or message.get("training_job_id"),
                            "worker_id": message.get("worker_id"),
                            "evaluation_run_id": message.get("evaluation_run_id"),
                        }
                        for value in new_filters.values():
                            if value is not None and (
                                not isinstance(value, str) or len(value) > 64
                            ):
                                await websocket.send_json(
                                    {"type": "error", "code": "invalid_filter", "message": "Filter values must be strings up to 64 characters."}
                                )
                                break
                        else:
                            filters = {
                                key: (value if isinstance(value, str) and value else None)
                                for key, value in new_filters.items()
                            }
                            requested_after = message.get("after_id")
                            if isinstance(requested_after, int) and requested_after >= 0:
                                cursor = requested_after
                            await websocket.send_json(
                                {
                                    "type": "subscribed",
                                    "filters": filters,
                                    "cursor": cursor,
                                }
                            )
                            await send_replay()
                            await websocket.send_json({"type": "ready", "cursor": cursor})
                    elif kind == "unsubscribe":
                        filters = {
                            "training_job_id": None,
                            "worker_id": None,
                            "evaluation_run_id": None,
                        }
                        await websocket.send_json({"type": "subscribed", "filters": filters})
                    elif kind == "resume":
                        requested_after = message.get("after_id")
                        if isinstance(requested_after, int) and requested_after >= 0:
                            cursor = requested_after
                            await send_replay()
                            await websocket.send_json({"type": "ready", "cursor": cursor})
                        else:
                            await websocket.send_json(
                                {"type": "error", "code": "invalid_cursor", "message": "after_id must be a non-negative integer."}
                            )
                    else:
                        await websocket.send_json(
                            {"type": "error", "code": "unknown_message", "message": "Unknown message type."}
                        )

            # Poll persistent events after the current cursor.
            db.rollback()
            page = event_service.list_events(
                db,
                user.id,
                training_job_id=filters["training_job_id"],
                worker_id=filters["worker_id"],
                evaluation_run_id=filters["evaluation_run_id"],
                after_id=cursor,
                limit=100,
            )
            for event in page.items:
                await websocket.send_json(
                    {"type": "event", "event": event.model_dump(mode="json")}
                )
                cursor = max(cursor, event.id)
            now_mono = time.monotonic()
            if now_mono - last_heartbeat >= heartbeat_seconds:
                await websocket.send_json(
                    {"type": "heartbeat", "cursor": cursor, "server_time": utcnow().isoformat()}
                )
                last_heartbeat = now_mono
    except WebSocketDisconnect:
        return
    except Exception:
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
        return
