"""Exercise the actual busctl JSON schema and typed D-Bus command arguments."""

import json
import subprocess
import unittest
from unittest.mock import patch

from lightning_linux import bluez as magic


class BusctlTests(unittest.TestCase):
    def test_nested_bluez_objects_and_variants(self):
        response = {
            "type": "a{oa{sa{sv}}}",
            "data": [
                {
                    "/org/bluez/hci0": {
                        "org.bluez.Adapter1": {
                            "Address": {"type": "s", "data": "10:20:30:40:50:01"},
                            "Powered": {"type": "b", "data": True},
                            "UUIDs": {"type": "as", "data": ["a", "b"]},
                        }
                    }
                }
            ],
        }
        decoded = magic.decode_bus_json(response)
        self.assertEqual(
            decoded["/org/bluez/hci0"]["org.bluez.Adapter1"],
            {"Address": "10:20:30:40:50:01", "Powered": True, "UUIDs": ["a", "b"]},
        )
        self.assertIs(magic.decode_bus_json({"type": "v", "data": [{"type": "b", "data": False}]}), False)
        self.assertEqual(magic.decode_bus_json({"type": "a{sv}", "data": [{}]}), {})

    def test_typed_property_writes_and_timeouts(self):
        result = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.object(magic.shutil, "which", return_value="/usr/bin/busctl"),
            patch.object(magic.subprocess, "run", return_value=result) as run,
        ):
            bluez = magic.BlueZ()
            bluez.set_device({"path": "/org/bluez/hci0"}, "10:20:30:40:50:61", "Trusted", True)
            self.assertEqual(
                run.call_args.args[0],
                [
                    "/usr/bin/busctl",
                    "--system",
                    "--json=short",
                    "--no-pager",
                    "--timeout=10s",
                    "set-property",
                    "org.bluez",
                    "/org/bluez/hci0/dev_10_20_30_40_50_61",
                    "org.bluez.Device1",
                    "Trusted",
                    "b",
                    "true",
                ],
            )
            bluez.connect({"path": "/org/bluez/hci0"}, "10:20:30:40:50:61", 2)
            self.assertIn("--timeout=2s", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["timeout"], 4)
            self.assertEqual(run.call_args.args[0][-1], "Connect")

    def test_user_bus_json_and_errors(self):
        good = subprocess.CompletedProcess([], 0, json.dumps({"type": "d", "data": 0.25}), "")
        with (
            patch.object(magic.shutil, "which", return_value="/usr/bin/busctl"),
            patch.object(magic.subprocess, "run", return_value=good) as run,
        ):
            self.assertEqual(magic.busctl("get-property", user=True), 0.25)
            self.assertIn("--user", run.call_args.args[0])
            run.return_value = subprocess.CompletedProcess([], 1, "", "Unavailable")
            with self.assertRaisesRegex(magic.BusError, "Unavailable"):
                magic.busctl("call")
            run.return_value = subprocess.CompletedProcess([], 0, "not JSON", "")
            with self.assertRaisesRegex(magic.BusError, "Unexpected busctl JSON"):
                magic.busctl("call")
            run.side_effect = subprocess.TimeoutExpired(["busctl"], 10)
            with self.assertRaisesRegex(magic.BusError, "timed out"):
                magic.busctl("call")


if __name__ == "__main__":
    unittest.main()
