import json
import unittest
from unittest.mock import Mock
from client import Host


def command(**changes):
    return json.dumps(dict(command="switch_workspace", target="host-01", event_id="event-1", **changes))


class HostTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_and_simulated_never_switch(self):
        switch = Mock()
        self.assertEqual(await Host("host-01", switch=switch).handle(command()), "disabled")
        self.assertEqual(await Host("host-01", armed=True, dry_run=True, switch=switch).handle(command()), "simulated")
        switch.assert_not_called()

    async def test_switch_and_duplicate(self):
        switch = Mock()
        host = Host("host-01", desktop=3, armed=True, switch=switch)
        self.assertEqual(await host.handle(command()), "shortcut_sent")
        self.assertEqual(await host.handle(command()), "duplicate")
        switch.assert_called_once_with(3)

    async def test_invalid_messages(self):
        switch = Mock()
        host = Host("host-01", armed=True, switch=switch)
        for raw in ("oops", "[]", "null", '{}', '{"command":"switch_workspace","target":"another","event_id":"e"}'):
            self.assertEqual(await host.handle(raw), "invalid")
        switch.assert_not_called()

    async def test_failure_does_not_crash_receiver(self):
        host = Host("host-01", armed=True, switch=Mock(side_effect=RuntimeError("permission denied")))
        with self.assertLogs("productivity-wire", level="ERROR"):
            self.assertEqual(await host.handle(command()), "failed")
