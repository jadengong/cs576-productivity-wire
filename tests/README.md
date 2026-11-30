# Integration Tests

End-to-end tests that run the real server as a separate process, connect a real
WebSocket host, and simulate the ESP32. Unit tests for the server itself live in
`server/tests/`.

## Run

From the repository root, using the server's virtualenv (see `server/README.md`):

```bash
server/.venv/bin/python -m pytest tests -v -s
```

`-s` prints the latency summary. Each test starts its own server on a free port,
so nothing needs to be running first and port 8000 is left alone.

| Area | Test |
|---|---|
| Firmware compatibility | `/health` returns 200 with a `Date` header; firmware-format trigger accepted |
| Delivery | trigger reaches the mapped host; each sensor reaches only its own host |
| Protection | disabled → `ignored` and host receives nothing; enabled → delivered |
| Reconnection | reconnected host gets only new triggers (no replay) |
| Restart | server restart resets protection to enabled and clears history; hosts must reconnect |
| Reliability | 20 rapid triggers → 20 commands, in order, none duplicated |
| Latency | POST-to-host time over 50 triggers (p50/p95/max) |

## Sensor simulator

`sensor_sim.py` behaves like the ESP32 reporter. Use it for demos without hardware
(it replaces the curl commands):

```bash
server/.venv/bin/python tests/sensor_sim.py                        # one trigger
server/.venv/bin/python tests/sensor_sim.py --count 5 --interval 1
```

## Hardware checklist (manual)

1. Flash the ESP32 (`firmware/README.md`) and join the laptop to its Wi-Fi
   (`ProductivityWire`). The laptop must be the **first** client to join.
2. Start the server on the port and interface the firmware expects:
   ```bash
   cd server && source .venv/bin/activate
   DEVICE_HOSTS='{"tripwire-01":"host-01"}' uvicorn app.main:app --host 0.0.0.0 --port 3000
   ```
   Allow incoming connections if macOS asks.
3. In another terminal: `python mock_host.py --url ws://127.0.0.1:3000/ws/hosts/host-01`
4. Open `http://127.0.0.1:3000/dashboard/`.
5. Watch the serial monitor (`idf.py -p PORT monitor`) for
   `Reporting armed for tripwire-01`.
6. Trip the sensor. Expect `Trigger accepted` on serial, a command in the mock
   host, and a `received` row on the dashboard.
7. Disable protection and trip again. Expect an `ignored` row and no command.

## Known integration gaps (as of 2026-11-29)

- **No sensor input in the firmware.** `reporter_trigger()` exists but nothing
  calls it; `main.c` starts only networking. Step 6 above is blocked until a GPIO
  sensor task is added.
- **Port.** The firmware targets port 3000 on `0.0.0.0`; the server docs use 8000
  on localhost. Use step 2's command for hardware runs.
- **No deduplication anywhere.** The server sends one command per trigger and the
  firmware does not retry, so debouncing a bouncing beam must happen in the sensor task.
- **Desktop clients must reconnect on their own** after a server restart, and host
  acknowledgements (`docs/protocol.md`) are not implemented yet.
