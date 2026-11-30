from datetime import datetime, timezone
from uuid import uuid4

from dataclasses import dataclass
from math import isfinite
from time import perf_counter
from uuid import UUID

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, status, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from pydantic import ValidationError

from app.models import (
    HostAcknowledgement,
    HealthResponse,
    ProtectionState,
    TriggerAccepted,
    TriggerEvent,
    TriggerRequest,
)
from app.store import event_store


@dataclass
class PendingAcknowledgement:
    socket: WebSocket
    received: float
    deadline: float


def expire_acknowledgements(now: float) -> None:
    pending = app.state.pending
    for event_id in [key for key, entry in pending.items() if now >= entry.deadline]:
        del pending[event_id]
        event_store.update(event_id, status="timed_out")


def handle_acknowledgement(socket: WebSocket, raw: str) -> None:
    try:
        ack = HostAcknowledgement.model_validate_json(raw)
    except ValidationError:
        return
    now = perf_counter()
    pending = app.state.pending.get(ack.event_id)
    if pending is None or pending.socket is not socket:
        return
    del app.state.pending[ack.event_id]
    if now >= pending.deadline:
        event_store.update(ack.event_id, status="timed_out")
        return
    event_store.update(
        ack.event_id,
        status=ack.status,
        acknowledged_at=datetime.now(timezone.utc),
        ack_latency_ms=(now - pending.received) * 1000,
    )


@asynccontextmanager
async def lifespan(app):
    routes = json.loads(os.environ.get("DEVICE_HOSTS", "{}"))
    if not isinstance(routes, dict) or any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
        for k, v in routes.items()
    ):
        raise ValueError("DEVICE_HOSTS must be a JSON object mapping device IDs to host IDs")
    app.state.device_hosts = routes
    timeout = float(os.environ.get("ACK_TIMEOUT_SECONDS", "5"))
    if not isfinite(timeout) or timeout <= 0:
        raise ValueError("ACK_TIMEOUT_SECONDS must be a positive finite number")
    app.state.ack_timeout = timeout
    app.state.hosts = {}
    app.state.pending: dict[UUID, PendingAcknowledgement] = {}
    # Protection starts enabled so sensors behave as before until someone disables it.
    app.state.protection_enabled = True
    yield
    app.state.hosts.clear()
    app.state.pending.clear()


app = FastAPI(
    lifespan=lifespan,
    title="Productivity Wire Central Server",
    description="Receives tripwire events and coordinates workspace switching.",
    version="0.1.0",
)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse()


@app.post(
    "/api/triggers",
    response_model=TriggerAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["events"],
)
async def create_trigger(trigger: TriggerRequest) -> TriggerAccepted:
    received = perf_counter()
    expire_acknowledgements(received)
    target = app.state.device_hosts.get(trigger.device_id)
    enabled = app.state.protection_enabled
    event = TriggerEvent(
        target=target,
        **trigger.model_dump(),
        event_id=uuid4(),
        received_at=datetime.now(timezone.utc),
        status="received" if enabled else "ignored",
    )
    event_store.add(event)
    if not enabled:
        # Still 202 so the sensor treats the report as delivered and does not retry.
        # No command is sent, so nothing is added to pending acknowledgements.
        return TriggerAccepted(event_id=event.event_id, delivery="ignored")
    delivery = "unmapped"
    if target:
        socket = app.state.hosts.get(target)
        delivery = "host_offline"
        if socket:
            app.state.pending[event.event_id] = PendingAcknowledgement(
                socket, received, perf_counter() + app.state.ack_timeout
            )
            try:
                await socket.send_json({
                    "command": "switch_workspace", "target": target,
                    "event_id": str(event.event_id),
                })
                delivery = "sent"
            except (WebSocketDisconnect, OSError, RuntimeError):
                if app.state.hosts.get(target) is socket:
                    del app.state.hosts[target]
                delivery = "send_failed"
    if delivery != "sent":
        if delivery != "send_failed" or app.state.pending.pop(event.event_id, None):
            event_store.update(event.event_id, status=delivery)
    elif event.event_id in app.state.pending:
        event_store.update(event.event_id, status="sent")
    return TriggerAccepted(event_id=event.event_id, delivery=delivery)


@app.websocket("/ws/hosts/{host_id}")
async def connect_host(socket: WebSocket, host_id: str):
    if not host_id.strip() or len(host_id) > 100:
        await socket.close(code=1008)
        return
    # Keep one connection per host. Reject duplicates rather than replacing a live client.
    if host_id in app.state.hosts:
        await socket.close(code=1008)
        return
    app.state.hosts[host_id] = socket
    try:
        await socket.accept()
        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("text") is not None:
                handle_acknowledgement(socket, message["text"])
    except WebSocketDisconnect:
        pass
    finally:
        if app.state.hosts.get(host_id) is socket:
            del app.state.hosts[host_id]


@app.get("/api/events", response_model=list[TriggerEvent], tags=["events"])
async def list_events() -> list[TriggerEvent]:
    expire_acknowledgements(perf_counter())
    return event_store.list()



@app.get("/api/protection", response_model=ProtectionState, tags=["protection"])
def get_protection() -> ProtectionState:
    return ProtectionState(enabled=app.state.protection_enabled)


@app.post("/api/protection/enable", response_model=ProtectionState, tags=["protection"])
def enable_protection() -> ProtectionState:
    app.state.protection_enabled = True
    return ProtectionState(enabled=True)


@app.post("/api/protection/disable", response_model=ProtectionState, tags=["protection"])
def disable_protection() -> ProtectionState:
    app.state.protection_enabled = False
    return ProtectionState(enabled=False)


# Same-origin dashboard: no CORS and nothing extra to start. Mounted last so API routes win.
app.mount(
    "/dashboard",
    StaticFiles(directory=Path(__file__).resolve().parents[2] / "dashboard", html=True),
    name="dashboard",
)
