# Communication Protocol

This document is the shared contract between the firmware, central server, and desktop clients.

## Trigger event

Sent by the ESP32 to the central server.

```json
{
  "device_id": "tripwire-01",
  "event": "triggered",
  "timestamp": "2026-10-05T21:30:00Z"
}
```

## Host command

Sent by the central server to a connected desktop client.

```json
{
  "command": "switch_workspace",
  "target": "host-01",
  "event_id": "event-123"
}
```

## Host acknowledgement

Sent by the desktop client after attempting the command.

```json
{
  "event_id": "event-123",
  "status": "completed"
}
```

These formats are preliminary and should be updated whenever the integration contract changes.

## Implemented transport

Sensors POST trigger events to `/api/triggers`. Hosts connect to
`/ws/hosts/{host_id}`. The server reads a `DEVICE_HOSTS` JSON environment variable
to map each device ID to its destination host. Commands use UUID event IDs.

HTTP 202 confirms event acceptance. The response also contains `delivery`:
`sent`, `unmapped`, `host_offline`, or `send_failed`. A successful socket send
does not confirm command execution. Host acknowledgements use the JSON format above with a command UUID and
status `completed` or `failed`.
There is no offline replay. Duplicate host IDs are rejected. Use one worker.


The original recipient WebSocket must send the acknowledgement. Invalid,
unknown, duplicate, wrong-connection and late acknowledgements are ignored.
`ACK_TIMEOUT_SECONDS` defaults to five seconds and starts at dispatch. An
unacknowledged command expires even if its host disconnects. The server checks
deadlines on acknowledgement, event reads and new triggers.

`GET /api/events` includes the target and current status. Status begins as
`received` and becomes `sent`, a delivery failure (`unmapped`, `host_offline`
or `send_failed`), or the final acknowledgement outcome (`completed`, `failed`
or `timed_out`). Accepted acknowledgements record UTC `acknowledged_at` and
monotonic `ack_latency_ms` from server receipt. Both fields are null until
an acknowledgement is accepted.

## Protection control

A global, in-memory switch decides whether accepted triggers are routed. It starts
enabled on every server start.

| Method | Path | Response (200) |
|---|---|---|
| GET | `/api/protection` | `{"enabled": true}` |
| POST | `/api/protection/enable` | `{"enabled": true}` |
| POST | `/api/protection/disable` | `{"enabled": false}` |

Enable and disable are idempotent. While protection is disabled, `/api/triggers`
still returns HTTP 202 with `delivery: "ignored"`, no host command is sent, no
acknowledgement is expected, and the event's final status is `ignored`. Enabled
triggers follow the status lifecycle above. The switch lives only on the server;
the ESP32 keeps reporting either way.
