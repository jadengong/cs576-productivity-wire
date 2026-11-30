from app.main import app


TRIGGER = {"device_id": "tripwire-01", "event": "triggered", "timestamp": "2026-11-29T12:00:00Z"}


def test_protection_enabled_by_default(client):
    response = client.get("/api/protection")
    assert response.status_code == 200
    assert response.json() == {"enabled": True}


def test_disable_and_enable_protection(client):
    response = client.post("/api/protection/disable")
    assert response.status_code == 200
    assert response.json() == {"enabled": False}
    assert client.get("/api/protection").json() == {"enabled": False}

    response = client.post("/api/protection/enable")
    assert response.status_code == 200
    assert response.json() == {"enabled": True}
    assert client.get("/api/protection").json() == {"enabled": True}


def test_enable_and_disable_are_idempotent(client):
    client.post("/api/protection/disable")
    assert client.post("/api/protection/disable").json() == {"enabled": False}
    client.post("/api/protection/enable")
    assert client.post("/api/protection/enable").json() == {"enabled": True}


def test_disabled_trigger_is_recorded_as_ignored_and_not_routed(client):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    client.post("/api/protection/disable")
    with client.websocket_connect("/ws/hosts/host-01") as host:
        response = client.post("/api/triggers", json=TRIGGER)
        assert response.status_code == 202
        assert response.json()["status"] == "accepted"
        assert response.json()["delivery"] == "ignored"

        events = client.get("/api/events").json()
        assert len(events) == 1
        assert events[0]["event_id"] == response.json()["event_id"]
        assert events[0]["status"] == "ignored"

        # Re-enable and send a second trigger. The host must receive only that one,
        # which proves the ignored trigger never reached the socket.
        client.post("/api/protection/enable")
        delivered = client.post("/api/triggers", json=TRIGGER).json()
        assert delivered["delivery"] == "sent"
        assert host.receive_json()["event_id"] == delivered["event_id"]


def test_enabled_trigger_routes_normally(client):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    client.post("/api/protection/disable")
    client.post("/api/protection/enable")
    with client.websocket_connect("/ws/hosts/host-01") as host:
        response = client.post("/api/triggers", json=TRIGGER)
        assert response.status_code == 202
        assert response.json()["delivery"] == "sent"
        assert host.receive_json() == {
            "command": "switch_workspace", "target": "host-01",
            "event_id": response.json()["event_id"],
        }
    # Delivered and awaiting the host acknowledgement.
    assert client.get("/api/events").json()[0]["status"] == "sent"


def test_disabled_ignores_even_unmapped_sensors(client):
    app.state.device_hosts = {}
    client.post("/api/protection/disable")
    assert client.post("/api/triggers", json=TRIGGER).json()["delivery"] == "ignored"


def test_protection_resets_to_enabled_on_restart(client):
    client.post("/api/protection/disable")
    from fastapi.testclient import TestClient
    with TestClient(app) as fresh:
        assert fresh.get("/api/protection").json() == {"enabled": True}


def test_dashboard_is_served(client):
    response = client.get("/dashboard/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_ignored_trigger_never_awaits_acknowledgement(client):
    app.state.device_hosts = {"tripwire-01": "host-01"}
    client.post("/api/protection/disable")
    with client.websocket_connect("/ws/hosts/host-01"):
        event_id = client.post("/api/triggers", json=TRIGGER).json()["event_id"]
        assert app.state.pending == {}
    event = client.get("/api/events").json()[0]
    assert event["event_id"] == event_id
    assert event["status"] == "ignored"
    assert event["acknowledged_at"] is None
