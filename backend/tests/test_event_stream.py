"""M6 tests for persistent job event pagination and the WebSocket event stream."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.services import event_service
from tests.helpers import API
from tests.test_checkpoint_api import _login_second_user, _make_second_user
from tests.test_training_api import _payload, _setup_training_ready

WS_PATH = f"{API}/ws/events"


def _completed_job(client, owner):
    env = _setup_training_ready(client, owner)
    created = client.post(
        f"{API}/training/jobs",
        json=_payload(env, max_steps=2, checkpoint_interval_steps=1),
        headers=owner,
    )
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    started = client.post(f"{API}/training/jobs/{job_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["status"] == "completed", detail
    return env, job_id


def test_rest_job_events_persistence_cursor_pagination_and_owner_isolation(
    client, owner, session_factory
):
    env, job_id = _completed_job(client, owner)

    first = client.get(
        f"{API}/training/jobs/{job_id}/events",
        params={"after_id": 0, "limit": 2},
        headers=owner,
    )
    assert first.status_code == 200, first.text
    page = first.json()
    assert len(page["items"]) == 2
    assert page["has_more"] is True
    assert page["next_cursor"] == page["items"][-1]["id"]
    first_ids = [item["id"] for item in page["items"]]
    assert first_ids == sorted(first_ids)

    collected = list(page["items"])
    cursor = page["next_cursor"]
    while True:
        follow = client.get(
            f"{API}/training/jobs/{job_id}/events",
            params={"after_id": cursor, "limit": 3},
            headers=owner,
        )
        assert follow.status_code == 200, follow.text
        body = follow.json()
        assert all(item["id"] > cursor for item in body["items"])
        collected.extend(body["items"])
        if not body["has_more"]:
            break
        cursor = body["next_cursor"]
    ids = [item["id"] for item in collected]
    assert ids == sorted(ids) and len(ids) == len(set(ids))
    types = {item["event_type"] for item in collected}
    assert {
        "job.queued",
        "job.dispatched",
        "worker.accepted",
        "worker.started",
        "training.progress",
        "checkpoint.saved",
        "job.completed",
    } <= types
    for event in collected:
        assert event["training_job_id"] == job_id
        assert event["summary"]
        assert event["created_at"]

    # Global owner-scoped events endpoint with filters.
    filtered = client.get(
        f"{API}/events",
        params={"training_job_id": job_id, "after_id": ids[-1], "limit": 10},
        headers=owner,
    )
    assert filtered.status_code == 200
    assert filtered.json()["items"] == []
    assert client.get(
        f"{API}/training/jobs/{job_id}/events", params={"limit": 500}, headers=owner
    ).status_code == 422
    assert client.get(
        f"{API}/training/jobs/{job_id}/events", params={"after_id": -1}, headers=owner
    ).status_code == 422
    assert client.get(f"{API}/training/jobs/missing/events", headers=owner).status_code == 404

    # Owner isolation.
    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    assert other_client.get(
        f"{API}/training/jobs/{job_id}/events", headers=other_headers
    ).status_code == 404
    other_events = other_client.get(
        f"{API}/events", params={"training_job_id": job_id}, headers=other_headers
    )
    assert other_events.status_code == 200 and other_events.json()["items"] == []


def test_websocket_authentication_subscriptions_replay_reconnect_and_rate_limit(
    client, owner, session_factory, monkeypatch
):
    env, job_id = _completed_job(client, owner)
    from app.models.training import TrainingJob

    with session_factory() as db:
        job_row = db.get(TrainingJob, job_id)
        event_owner_id = job_row.owner_id
        event_project_id = job_row.project_id
        event_job_mirror = job_row.job_id
    settings = get_settings()
    monkeypatch.setattr(settings, "event_ws_poll_seconds", 0.05)
    monkeypatch.setattr(settings, "event_ws_heartbeat_seconds", 1)

    events = client.get(
        f"{API}/training/jobs/{job_id}/events",
        params={"after_id": 0, "limit": 200},
        headers=owner,
    ).json()["items"]
    assert len(events) >= 3
    split_after = events[1]["id"]
    expected_replay_ids = [item["id"] for item in events if item["id"] > split_after]

    # Unauthenticated connections are closed with 4401 before any data leaks.
    anon = TestClient(client.app)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with anon.websocket_connect(f"{WS_PATH}?job_id={job_id}") as ws:
            ws.receive_json()
    assert exc_info.value.code == 4401

    # Authenticated connection replays events after the persistent cursor.
    with client.websocket_connect(
        f"{WS_PATH}?job_id={job_id}&after_id={split_after}"
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        assert hello["cursor"] == split_after
        assert hello["filters"]["training_job_id"] == job_id
        replayed = []
        while True:
            message = ws.receive_json()
            if message["type"] == "ready":
                break
            assert message["type"] == "event"
            replayed.append(message["event"]["id"])
        assert replayed == expected_replay_ids
        cursor = message["cursor"]
        assert cursor == expected_replay_ids[-1]

        # Heartbeat arrives during idle periods.
        heartbeat_message = None
        for _ in range(10):
            message = ws.receive_json()
            if message["type"] == "heartbeat":
                heartbeat_message = message
                break
        assert heartbeat_message is not None
        assert heartbeat_message["cursor"] == cursor
        assert heartbeat_message["server_time"]

        # Ping/pong keeps the cursor.
        ws.send_json({"type": "ping"})
        pong = None
        for _ in range(10):
            message = ws.receive_json()
            if message["type"] == "pong":
                pong = message
                break
        assert pong is not None and pong["cursor"] == cursor

        # Live event is pushed after the cursor without reconnecting.
        with session_factory() as db:
            new_event = event_service.record(
                db,
                owner_id=event_owner_id,
                project_id=event_project_id,
                training_job_id=job_id,
                job_id=event_job_mirror,
                worker_id="live-test-worker",
                event_type="job.progress_test",
                summary="Live event created while the socket is open.",
                details={"step": 99},
            )
            db.commit()
            live_id = new_event.id
        live = None
        for _ in range(20):
            message = ws.receive_json()
            if message["type"] == "event":
                live = message["event"]
                break
        assert live is not None and live["id"] == live_id
        assert live["event_type"] == "job.progress_test"
        assert live["details"] == {"step": 99}
        cursor = live_id

        # Worker subscription and filter validation.
        ws.send_json({"type": "subscribe", "worker_id": "live-test-worker"})
        subscribed = ws.receive_json()
        assert subscribed["type"] == "subscribed"
        assert subscribed["filters"]["worker_id"] == "live-test-worker"
        assert subscribed["filters"]["training_job_id"] is None
        ready = ws.receive_json()
        assert ready["type"] == "ready" and ready["cursor"] == cursor
        ws.send_json({"type": "subscribe", "job_id": 12345})
        invalid_filter = ws.receive_json()
        assert invalid_filter["type"] == "error"
        assert invalid_filter["code"] == "invalid_filter"
        ws.send_text("this is not json")
        invalid_json = ws.receive_json()
        assert invalid_json["type"] == "error"
        ws.send_json({"type": "unknown"})
        unknown = ws.receive_json()
        assert unknown["type"] == "error"
        ws.send_json({"type": "resume", "after_id": -5})
        bad_cursor = ws.receive_json()
        assert bad_cursor["type"] == "error" and bad_cursor["code"] == "invalid_cursor"

        # Re-subscribe to the job and replay from the original cursor.
        ws.send_json(
            {"type": "subscribe", "job_id": job_id, "after_id": split_after}
        )
        sub = ws.receive_json()
        assert sub["type"] == "subscribed"
        count = 0
        while True:
            message = ws.receive_json()
            if message["type"] == "ready":
                break
            if message["type"] == "event":
                assert message["event"]["id"] > split_after
                count += 1
        assert count >= len(expected_replay_ids)
        cursor = message["cursor"]
        assert cursor >= live_id

    # Missed events while disconnected are replayed on reconnect with the cursor.
    with session_factory() as db:
        missed = event_service.record(
            db,
            owner_id=event_owner_id,
            project_id=event_project_id,
            training_job_id=job_id,
            job_id=event_job_mirror,
            event_type="job.missed_test",
            summary="Event recorded while no client was connected.",
        )
        db.commit()
        missed_id = missed.id
    with client.websocket_connect(
        f"{WS_PATH}?job_id={job_id}&after_id={cursor}"
    ) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected" and hello["cursor"] == cursor
        replayed_ids = []
        while True:
            message = ws.receive_json()
            if message["type"] == "ready":
                break
            if message["type"] == "event":
                replayed_ids.append(message["event"]["id"])
        assert replayed_ids == [missed_id]
        assert message["cursor"] == missed_id

    # Owner-scoped subscription: another owner receives no events for this job.
    _make_second_user(session_factory)
    other_client, _other_headers = _login_second_user(client)
    with other_client.websocket_connect(f"{WS_PATH}?job_id={job_id}&after_id=0") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        ready_message = ws.receive_json()
        assert ready_message["type"] == "ready"
        assert ready_message["cursor"] == 0

    # Message rate limit closes the socket with 4429.
    monkeypatch.setattr(settings, "event_ws_rate_limit_per_minute", 3)
    with client.websocket_connect(WS_PATH) as ws:
        ws.receive_json()  # connected
        ws.receive_json()  # ready
        for _ in range(3):
            ws.send_json({"type": "ping"})
            # Drain until pong/event/heartbeat for each ping.
            for _ in range(20):
                message = ws.receive_json()
                if message["type"] in ("pong", "error"):
                    break
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as closed:
            for _ in range(30):
                ws.receive_json()
        assert closed.value.code == 4429
