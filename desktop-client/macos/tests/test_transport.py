import asyncio
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from websockets.asyncio.server import serve
from client import Host, run


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_reconnect_toggle_and_deduplicate(self):
        switch = Mock()
        host = Host("host-01", armed=False, switch=switch)
        statuses = []
        finished = asyncio.Event()
        connections = 0
        async def server(socket):
            nonlocal connections
            connections += 1
            self.assertEqual(socket.request.path, "/ws/hosts/host-01")
            if connections == 1:
                await socket.send(json.dumps(dict(command="switch_workspace", target="host-01", event_id="disabled")))
                while "disabled" not in host.seen:
                    await asyncio.sleep(.01)
                switch.assert_not_called()
                host.armed = True
                await socket.close()
            else:
                for event_id in ("disabled", "active", "active"):
                    await socket.send(json.dumps(dict(command="switch_workspace", target="host-01", event_id=event_id)))
                while not switch.called:
                    await asyncio.sleep(.01)
                await asyncio.sleep(.05)
                finished.set()
                await socket.wait_closed()
        port = int(os.environ.get("NOMAD_PORT", "21110")) + 1
        async with serve(server, "127.0.0.1", port):
            args = SimpleNamespace(server=f"ws://127.0.0.1:{port}", host_id="host-01", desktop=2, armed=False, dry_run=False)
            task = asyncio.create_task(run(args, host, statuses.append, retry_delay=.02))
            try:
                await asyncio.wait_for(finished.wait(), 5)
                switch.assert_called_once_with(2)
                self.assertGreaterEqual(statuses.count("Connected"), 2)
                self.assertTrue(any(s.startswith("Disconnected") for s in statuses))
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
