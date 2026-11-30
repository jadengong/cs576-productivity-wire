"""Fixtures that run the real server as a separate process, as in a demo."""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from websockets.sync.client import connect

SERVER_DIR = Path(__file__).resolve().parents[1] / "server"
DEVICE_HOSTS = {"tripwire-01": "host-01", "tripwire-02": "host-02"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ServerProcess:
    """A uvicorn subprocess that can be stopped and started again on the same port."""

    def __init__(self) -> None:
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.ws_url = f"ws://127.0.0.1:{self.port}"
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        # Short ack timeout keeps the timeout test fast; real hosts get the 5 s default.
        env = {**os.environ, "DEVICE_HOSTS": json.dumps(DEVICE_HOSTS), "ACK_TIMEOUT_SECONDS": "1"}
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
             "--port", str(self.port), "--log-level", "warning"],
            cwd=SERVER_DIR, env=env,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("uvicorn exited during startup")
            try:
                if httpx.get(f"{self.url}/health", timeout=0.5).status_code == 200:
                    return
            except httpx.TransportError:
                time.sleep(0.1)
        raise RuntimeError("uvicorn did not become healthy within 10 seconds")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)

    def restart(self) -> None:
        self.stop()
        self.start()

    def host(self, host_id: str = "host-01"):
        """Connect a mock desktop client, like server/mock_host.py does."""
        return connect(f"{self.ws_url}/ws/hosts/{host_id}")


@pytest.fixture
def server():
    proc = ServerProcess()
    proc.start()
    yield proc
    proc.stop()


@pytest.fixture
def http(server):
    with httpx.Client(base_url=server.url, timeout=3.0) as client:
        yield client
