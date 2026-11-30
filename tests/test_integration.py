"""End-to-end tests: real uvicorn process, real WebSocket host, simulated ESP32.

Run from the repo root:  server/.venv/bin/python -m pytest tests -v -s
"""
import json
import statistics
import time

import pytest

from sensor_sim import check_health, send_trigger

NO_MESSAGE_WAIT = 0.5  # seconds a host waits to prove nothing was sent


def recv_json(host, timeout=2.0) -> dict:
    return json.loads(host.recv(timeout=timeout))


# Hosts need no settling delay: the server registers a socket before accepting it,
# so it is routable as soon as connect() returns.


def acknowledge(host, event_id: str, status: str = "completed") -> None:
    """Reply the way a desktop client does after attempting the switch."""
    host.send(json.dumps({"event_id": event_id, "status": status}))


def wait_for_status(http, event_id: str, expected: str, timeout: float = 2.0) -> dict:
    """Acks are processed asynchronously, so poll the event history briefly."""
    deadline = time.monotonic() + timeout
    while True:
        event = next(e for e in http.get("/api/events").json() if e["event_id"] == event_id)
        if event["status"] == expected or time.monotonic() > deadline:
            assert event["status"] == expected
            return event
        time.sleep(0.05)


def assert_no_message(host) -> None:
    with pytest.raises(TimeoutError):
        host.recv(timeout=NO_MESSAGE_WAIT)


# --- Firmware compatibility -------------------------------------------------

def test_health_satisfies_firmware(http):
    """The ESP32 refuses to arm unless /health is 200 and includes a Date header."""
    assert check_health(http)


def test_trigger_payload_matches_firmware_format(http):
    """Whole-second UTC timestamps with a Z suffix, exactly as reporter.c sends them."""
    result = send_trigger(http)
    assert result["status"] == "accepted"
    assert result["delivery"] == "host_offline"  # mapped, but no host connected


# --- Delivery ----------------------------------------------------------------

def test_end_to_end_delivery(server, http):
    with server.host("host-01") as host:
        result = send_trigger(http)
        assert result["delivery"] == "sent"
        assert recv_json(host) == {
            "command": "switch_workspace", "target": "host-01", "event_id": result["event_id"],
        }


def test_each_sensor_reaches_only_its_host(server, http):
    with server.host("host-01") as first, server.host("host-02") as second:
        a = send_trigger(http, "tripwire-01")
        b = send_trigger(http, "tripwire-02")
        assert recv_json(first)["event_id"] == a["event_id"]
        assert recv_json(second)["event_id"] == b["event_id"]
        assert_no_message(first)
        assert_no_message(second)


# --- Acknowledgements -------------------------------------------------------

def test_acknowledged_command_completes(server, http):
    with server.host("host-01") as host:
        result = send_trigger(http)
        acknowledge(host, recv_json(host)["event_id"])
        event = wait_for_status(http, result["event_id"], "completed")
        assert event["target"] == "host-01"
        assert event["acknowledged_at"] is not None
        assert event["ack_latency_ms"] >= 0


def test_failed_acknowledgement_is_recorded(server, http):
    with server.host("host-01") as host:
        result = send_trigger(http)
        acknowledge(host, recv_json(host)["event_id"], "failed")
        wait_for_status(http, result["event_id"], "failed")


def test_unacknowledged_command_times_out(server, http):
    """The test server uses ACK_TIMEOUT_SECONDS=1."""
    with server.host("host-01") as host:
        result = send_trigger(http)
        recv_json(host)  # receive but never acknowledge
        time.sleep(1.2)
        wait_for_status(http, result["event_id"], "timed_out")


# --- Protection control ------------------------------------------------------

def test_disabled_protection_blocks_delivery_end_to_end(server, http):
    with server.host("host-01") as host:
        assert http.post("/api/protection/disable").json() == {"enabled": False}
        ignored = send_trigger(http)
        assert ignored["delivery"] == "ignored"
        assert_no_message(host)

        assert http.post("/api/protection/enable").json() == {"enabled": True}
        sent = send_trigger(http)
        assert sent["delivery"] == "sent"
        assert recv_json(host)["event_id"] == sent["event_id"]
        acknowledge(host, sent["event_id"])
        wait_for_status(http, sent["event_id"], "completed")

    statuses = {e["event_id"]: e["status"] for e in http.get("/api/events").json()}
    assert statuses == {ignored["event_id"]: "ignored", sent["event_id"]: "completed"}


def test_dashboard_served_by_running_server(http):
    response = http.get("/dashboard/")
    assert response.status_code == 200
    assert "Productivity Wire" in response.text


# --- Reconnection and restarts ----------------------------------------------

def test_host_reconnect_gets_only_new_triggers(server, http):
    with server.host("host-01"):
        pass
    time.sleep(0.1)  # closing IS asynchronous: give the server a moment to drop the socket
    offline = send_trigger(http)
    assert offline["delivery"] == "host_offline"

    with server.host("host-01") as host:
        sent = send_trigger(http)
        assert sent["delivery"] == "sent"
        # No replay: the first message is the new trigger, never the offline one.
        assert recv_json(host)["event_id"] == sent["event_id"]
        assert_no_message(host)


def test_server_restart_resets_protection_and_history(server, http):
    http.post("/api/protection/disable")
    send_trigger(http)
    server.restart()
    assert http.get("/api/protection").json() == {"enabled": True}
    assert http.get("/api/events").json() == []


def test_host_must_reconnect_after_server_restart(server, http):
    """Documents a requirement for the desktop clients: they must reconnect themselves."""
    host = server.host("host-01")
    server.restart()
    assert send_trigger(http)["delivery"] == "host_offline"
    host.close()
    with server.host("host-01") as fresh:
        assert send_trigger(http)["delivery"] == "sent"
        recv_json(fresh)


# --- Reliability and latency ------------------------------------------------

def test_burst_triggers_each_delivered_once_in_order(server, http):
    """The server does not deduplicate: 20 rapid triggers mean 20 commands.

    Filtering false or bouncing triggers is therefore the firmware's job.
    """
    with server.host("host-01") as host:
        sent = [send_trigger(http)["event_id"] for _ in range(20)]
        received = [recv_json(host)["event_id"] for _ in range(20)]
        assert received == sent
        assert_no_message(host)


def test_trigger_to_host_latency(server, http):
    """Time from the sensor's POST to the host receiving the command, on localhost."""
    samples = []
    with server.host("host-01") as host:
        for _ in range(50):
            start = time.perf_counter()
            send_trigger(http)
            recv_json(host)
            samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    p50 = statistics.median(samples)
    p95 = samples[int(len(samples) * 0.95) - 1]
    print(f"\nlatency over {len(samples)} triggers: p50={p50:.1f} ms  "
          f"p95={p95:.1f} ms  max={samples[-1]:.1f} ms")
    # Generous bound for a localhost run; the real budget includes Wi-Fi and the OS switch.
    assert p95 < 250
