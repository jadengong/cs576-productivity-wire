"""Productivity Wire macOS host prototype (Python 3.11+)."""
import argparse
import asyncio
from collections import OrderedDict
import json
import logging
import platform
import subprocess
from urllib.parse import quote

LOG = logging.getLogger("productivity-wire")
# Physical macOS key codes for digits 1 through 9.
KEY_CODES = (18, 19, 20, 21, 23, 22, 26, 28, 25)


def switch_desktop(desktop):
    if platform.system() != "Darwin":
        raise RuntimeError("Workspace switching requires macOS")
    subprocess.run(
        ["osascript", "-e", f'tell application "System Events" to key code {KEY_CODES[desktop - 1]} using control down'],
        check=True, capture_output=True, text=True, timeout=5,
    )


class Host:
    def __init__(self, host_id, desktop=2, armed=False, dry_run=False, switch=switch_desktop):
        self.host_id = host_id
        self.desktop = desktop
        self.armed = armed
        self.dry_run = dry_run
        self.switch = switch
        self.seen = OrderedDict()

    async def handle(self, raw):
        try:
            command = json.loads(raw)
        except (ValueError, TypeError):
            return "invalid"
        if not isinstance(command, dict) or command.get("command") != "switch_workspace" or command.get("target") != self.host_id:
            return "invalid"
        event_id = command.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip() or len(event_id) > 200:
            return "invalid"
        if event_id in self.seen:
            return "duplicate"
        self.seen[event_id] = None
        if len(self.seen) > 1024:
            self.seen.popitem(last=False)
        result = "disabled"
        if self.armed:
            if self.dry_run:
                result = "simulated"
            else:
                try:
                    await asyncio.to_thread(self.switch, self.desktop)
                    result = "shortcut_sent"
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    LOG.exception("Workspace shortcut failed")
                    result = "failed"
        LOG.info("event_id=%s result=%s", event_id, result)
        return result


async def run(args, host=None, on_status=lambda status: None, retry_delay=1):
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidHandshake

    host = host or Host(args.host_id, args.desktop, args.armed, args.dry_run)
    url = args.server.rstrip("/") + "/ws/hosts/" + quote(args.host_id, safe="")
    delay = retry_delay
    while True:
        on_status("Connecting")
        try:
            async with connect(url, open_timeout=10, max_size=65536) as socket:
                on_status("Connected")
                LOG.info("Connected: host=%s armed=%s dry_run=%s", args.host_id, args.armed, args.dry_run)
                async for message in socket:
                    result = await host.handle(message)
                    LOG.info("Command result: %s", result)
                    delay = retry_delay
                LOG.warning("Server closed connection")
        except (OSError, TimeoutError, ConnectionClosed, InvalidHandshake) as exc:
            LOG.warning("Connection unavailable: %s", exc)
        on_status(f"Disconnected — retrying in {delay:g}s")
        LOG.info("Reconnecting in %ss", delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="ws://127.0.0.1:21110")
    parser.add_argument("--host-id", default="host-01")
    parser.add_argument("--desktop", type=int, choices=range(1, 10), default=2)
    parser.add_argument("--armed", action="store_true", help="Enable protection for this run")
    parser.add_argument("--dry-run", action="store_true", help="Log simulated actions without switching")
    parser.add_argument("--gui", action="store_true", help="Show protection controls")
    args = parser.parse_args()
    if not args.server.startswith(("ws://", "wss://")):
        parser.error("--server must start with ws:// or wss://")
    if not args.host_id.strip() or len(args.host_id) > 100 or "/" in args.host_id:
        parser.error("--host-id must be 1-100 characters without slashes")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.gui:
            from control_window import show
            show(args)
        else:
            asyncio.run(run(args))
    except KeyboardInterrupt:
        LOG.info("Protection stopped")


if __name__ == "__main__":
    main()
