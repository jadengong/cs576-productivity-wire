from time import monotonic, sleep
from uuid import uuid4

import pytest

from app.main import app
from test_delivery import TRIGGER


def event_status(client, expected):
    deadline = monotonic() + 2
    while True:
        event = client.get("/api/events").json()[0]
        if event["status"] == expected or monotonic() >= deadline:
            assert event["status"] == expected
            return event
        sleep(0.005)


@pytest.mark.parametrize("status", ["completed", "failed"])
def test_host_acknowledgement(client, status):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    with client.websocket_connect("/ws/hosts/host-01") as host:
        response = client.post("/api/triggers", json=TRIGGER).json()
        event_id = host.receive_json()["event_id"]
        assert event_id == response["event_id"]
        event_status(client, "sent")
        host.send_json({"event_id": event_id, "status": status})
        event = event_status(client, status)
        assert event["ack_latency_ms"] >= 0
        assert event["acknowledged_at"] is not None
        host.send_json({"event_id": event_id, "status": "failed"})
    assert client.get("/api/events").json()[0] == event


def test_wrong_host_and_unknown_event(client):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    with client.websocket_connect("/ws/hosts/host-01") as owner:
        with client.websocket_connect("/ws/hosts/other") as other:
            event_id = client.post("/api/triggers", json=TRIGGER).json()["event_id"]
            owner.receive_json()
            other.send_json({"event_id": event_id, "status": "failed"})
        owner.send_json({"event_id": str(uuid4()), "status": "failed"})
        owner.send_text("invalid JSON")
        owner.send_json({"event_id": event_id, "status": "completed"})
        event_status(client, "completed")


def test_disconnected_host_times_out_and_late_ack_is_ignored(client):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    app.state.ack_timeout = 0.05
    with client.websocket_connect("/ws/hosts/host-01") as host:
        event_id = client.post("/api/triggers", json=TRIGGER).json()["event_id"]
        host.receive_json()
    sleep(0.06)
    with client.websocket_connect("/ws/hosts/host-01") as host:
        host.send_json({"event_id": event_id, "status": "completed"})
    event = event_status(client, "timed_out")
    assert event["ack_latency_ms"] is None


def test_late_ack_from_original_socket(client):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    app.state.ack_timeout = 0.05
    with client.websocket_connect("/ws/hosts/host-01") as host:
        event_id = client.post("/api/triggers", json=TRIGGER).json()["event_id"]
        host.receive_json()
        sleep(0.06)
        host.send_json({"event_id": event_id, "status": "completed"})
        assert event_status(client, "timed_out")["acknowledged_at"] is None
