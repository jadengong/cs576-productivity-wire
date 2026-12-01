"""Simulate the ESP32 reporter against a running central server.

Mirrors firmware/netserver/main/reporter.c: check /health (HTTP 200 plus a Date
header, which the firmware uses to set its clock), then POST one trigger per beam
break and expect HTTP 202. Like the firmware, it never retries a failed POST.

    python tests/sensor_sim.py                         # one trigger to :8000
    python tests/sensor_sim.py --count 5 --interval 1  # five, one second apart
    python tests/sensor_sim.py --server http://127.0.0.1:3000 --device tripwire-02
"""
import argparse
import time
from datetime import datetime, timezone

import httpx


def check_health(client: httpx.Client) -> str:
    """Return the server's Date header, raising if the firmware would refuse the server."""
    response = client.get("/health")
    if response.status_code != 200:
        raise RuntimeError(f"/health returned HTTP {response.status_code}")
    if "date" not in response.headers:
        raise RuntimeError("Server must return an HTTP Date header (the ESP32 syncs its clock from it)")
    return response.headers["date"]


def send_trigger(client: httpx.Client, device_id: str = "tripwire-01") -> dict:
    response = client.post("/api/triggers", json={
        "device_id": device_id,
        "event": "triggered",
        # The firmware sends whole seconds in UTC with a Z suffix.
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    if response.status_code != 202:
        raise RuntimeError(f"/api/triggers returned HTTP {response.status_code}: {response.text}")
    return response.json()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--server", default="http://127.0.0.1:8000")
    parser.add_argument("--device", default="tripwire-01")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--interval", type=float, default=0.0, help="seconds between triggers")
    args = parser.parse_args()

    with httpx.Client(base_url=args.server, timeout=3.0) as client:
        print(f"Server reachable; Date: {check_health(client)}")
        for i in range(args.count):
            if i:
                time.sleep(args.interval)
            result = send_trigger(client, args.device)
            print(f"trigger {i + 1}: delivery={result['delivery']} event_id={result['event_id']}")


if __name__ == "__main__":
    main()
