# macOS host application — Enzo Weiss

First host prototype: receives the existing server's WebSocket commands, validates
its target, and sends the configured safe-desktop keyboard shortcut when armed.
Requires Python 3.11+ and macOS for actual switching. Dry-run works on other OSes.

## Setup

From `desktop-client/macos`:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python client.py --armed --dry-run
```

The default server is `ws://127.0.0.1:21110`, host ID `host-01`.
Use `--server ws://SERVER:PORT --host-id host-01` for another server.
Without `--armed`, commands are logged as disabled. Stop with Ctrl-C; restart
without `--armed` to disable protection.

## Safe desktop setup

1. Create a separate Desktop in Mission Control and keep it free of sensitive content.
2. In System Settings → Keyboard → Keyboard Shortcuts → Mission Control, enable
   Control+2 for “Switch to Desktop 2” (or configure another digit 1–9).
3. Allow the terminal running the client in Privacy & Security → Accessibility,
   and approve System Events automation if macOS prompts.
4. Manually verify Control+2 reaches the intended desktop. For stable numbering,
   disable automatic Space rearrangement in Desktop & Dock → Mission Control.
5. Run `python client.py --armed --desktop 2` and trigger a test event.

`shortcut_sent` only means macOS accepted the automation command; it does not
prove the desired desktop is visible. Full-screen apps, shortcut settings,
multiple displays, and permission changes need manual verification. This prototype
is not a guaranteed privacy barrier.

## Local end-to-end demo

From `server`, install its requirements, then run:

```sh
DEVICE_HOSTS='{"tripwire-01":"host-01"}' uvicorn app.main:app --host 127.0.0.1 --port 21110
```

Start the client with `--armed --dry-run` in another terminal. Send:

```sh
curl -X POST http://127.0.0.1:21110/api/triggers \
  -H 'Content-Type: application/json' \
  -d '{"device_id":"tripwire-01","event":"triggered","timestamp":"2026-11-04T21:30:00Z"}'
```

Expect `delivery: sent` from the server and `result=simulated` in client logs.
Stop/restart the server to exercise reconnection (1–30 second backoff).
The server drops events while the host is offline. This prototype does not yet
send acknowledgements. The current server supports them and will mark these
commands `timed_out` even if the client sends the desktop shortcut.
The last 1,024 event IDs are deduplicated in memory, including failed attempts;
restart clears this cache. The current server has no authentication, so use only
on a trusted demo network.

## Tests and next steps

```sh
python -m unittest discover -s tests -v
```

Tests cover disarmed and simulated behavior, target validation, duplicate events,
and switch failures without requiring OS permissions. Remaining work: verify real
switching on the demo Mac, implement the server acknowledgement contract, and
measure end-to-end latency with Daud.
Windows implementation remains separate.

## Control window

Run `python client.py --gui --dry-run` to show connection status and an immediate
“Protection armed” toggle. Remove `--dry-run` for live operation. Closing the
window disconnects and stops protection. A shortcut already in progress cannot
be recalled by disarming. Offline triggers are not replayed.

The window requires Python's optional Tk support. With Homebrew Python 3.14,
install it using `brew install python-tk@3.14`; other Python versions need their
matching Tk package. The command-line client does not require Tk.

The automated suite also starts a local simulated WebSocket server on
`NOMAD_PORT + 1` (21111 by default), verifies reconnects, changes protection while
connected, and checks duplicate suppression across reconnects. It mocks OS
switching and needs no sensor, production server, or Accessibility permission.

For the team ESP32 setup, point the client at the laptop server with
`--server ws://127.0.0.1:3000` when it runs on the same Mac. The firmware expects
port 3000; the local development example above uses port 21110.
