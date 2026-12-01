# Dashboard

A single static page (`index.html`, plain HTML and JavaScript with no build step)
that shows whether protection is enabled, lets you enable or disable it, and lists
the 20 most recent trigger events. It refreshes every 3 seconds.

## Run it

The FastAPI server serves this folder, so there is nothing separate to start:

```bash
cd server
source .venv/bin/activate
DEVICE_HOSTS='{"tripwire-01":"host-01"}' uvicorn app.main:app --port 8000
```

Then open <http://127.0.0.1:8000/dashboard/>.

Opening `index.html` directly from disk (`file://`) will not work. The page calls
the API with relative paths and the server has no CORS configuration.

## What it shows

- **Status:** Enabled, Disabled, or Unknown when the server cannot be reached.
- **Messages:** green after a successful enable or disable, red when a request
  fails or the server is down. The page recovers on its own when the server returns.
- **Recent events:** received time, device, target host, status, and event ID.
  Status follows the lifecycle in `docs/protocol.md`: `sent` while awaiting the
  host's acknowledgement, then `completed` (green), `failed` or `timed_out` (red);
  `host_offline`, `unmapped` and `ignored` (protection off) show in amber. Event history is in memory and clears when the server restarts.
