from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TriggerRequest(BaseModel):
    """A tripwire event reported by a sensor device."""

    model_config = ConfigDict(str_strip_whitespace=True)

    device_id: str = Field(min_length=1, max_length=100)
    event: Literal["triggered"]
    timestamp: datetime


Delivery = Literal["sent", "host_offline", "unmapped", "send_failed"]


class HostAcknowledgement(BaseModel):
    event_id: UUID
    status: Literal["completed", "failed"]


class TriggerEvent(TriggerRequest):
    """A trigger event accepted and identified by the server."""

    event_id: UUID
    received_at: datetime
    status: Literal[
        "received", "sent", "completed", "failed", "timed_out",
        "host_offline", "unmapped", "send_failed",
    ] = "received"
    target: str | None = None
    acknowledged_at: datetime | None = None
    ack_latency_ms: float | None = None


class TriggerAccepted(BaseModel):
    """Response returned after the server accepts a trigger."""

    status: Literal["accepted"] = "accepted"
    event_id: UUID
    delivery: Delivery


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"

