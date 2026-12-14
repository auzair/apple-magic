"""Pairing transaction tests. All USB, Bluetooth and service actions are fake."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lightning_linux import (
    bluez,
    cli,
    hid,
    invocation,
    output,
    pairing,
    settings,
    storage,
)
from lightning_linux.models import DEFAULT_PAIRING

ADAPTER = "10:20:30:40:50:01"
PEERS = {"keyboard": "10:20:30:40:50:61", "trackpad": "10:20:30:40:50:62"}
KEYS = {"keyboard": bytes(range(16)), "trackpad": bytes(range(16, 32))}


class Device:
    def __init__(self, kind):
        self.kind = kind
        self.device = {"kind": kind, "serial": "TEST-" + kind, "interface": 0}
        self.identity = (
            b"\x34\x03\x06\x02"
            + bytes.fromhex(PEERS[kind].replace(":", ""))
            + b"\x00\x25\x40"
            + hid.name_field("Test " + kind)
        )
        self.report = pairing.pairing_report(ADAPTER, KEYS[kind])
        self.hide_key = True
        self.writes = []
        self.bad_echo_once = False
        self.bad_reads = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def get(self, rid, length):
        if rid == 0x34:
            return self.identity
        if self.bad_reads:
            self.bad_reads -= 1
            return self.report[:9] + b"\xff" * 16
        return self.report[:9] + bytes(16) if self.hide_key else self.report

    def put_pairing(self, value):
        self.writes.append(value)
        self.report = value
        if self.bad_echo_once:
            self.bad_echo_once = False
            self.bad_reads = 1


class FakeBlueZ:
    def __init__(self):
        self.running = True
        self.service_calls = []
        self.connect_calls = []
        self.fail_start_once = False
        self.data = {
            p: {
                "Paired": True,
                "Bonded": True,
                "Trusted": True,
                "Blocked": False,
                "Connected": False,
                "CablePairing": False,
            }
            for p in PEERS.values()
        }

    def adapter(self, selector=None):
        if selector not in (None, "hci0", ADAPTER):
            raise RuntimeError("Wrong adapter")
        return {"address": ADAPTER, "path": "/org/bluez/hci0", "powered": True}

    def device(self, adapter, peer):
        if not self.running:
            raise AssertionError("D-Bus access while Bluetooth stopped")
        return dict(self.data[peer]) if peer in self.data else None

    def connected_devices(self):
        return [p for p, d in self.data.items() if d.get("Connected")]

    def set_device(self, adapter, peer, key, value):
        self.data[peer][key] = value

    def service(self, action):
        self.service_calls.append(action)
        self.running = action == "start"
        if action == "start":
            for peer in PEERS.values():
                raw = storage.read_bytes_optional(bluez.info_path(ADAPTER, peer))
                if bluez.info_link_key(raw) is None:
                    self.data.pop(peer, None)
                else:
                    cfg = bluez.info_config(raw)
                    self.data[peer] = {
                        "Paired": True,
                        "Bonded": True,
                        "Connected": False,
                        **{
                            k: cfg.getboolean("General", k, fallback=False)
                            for k in ("Trusted", "Blocked", "CablePairing")
                        },
                    }
            if self.fail_start_once:
                self.fail_start_once = False
                raise RuntimeError("Simulated service start failure")

    def wait_ready(self, adapter):
        if not self.running:
            raise RuntimeError("Service not running")

    def connect(self, adapter, peer, timeout):
        self.connect_calls.append(peer)
        self.data[peer]["Connected"] = True


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.devices = {k: Device(k) for k in DEFAULT_PAIRING}
        self.bluez = FakeBlueZ()
        self.usb_present = {k: True for k in DEFAULT_PAIRING}
        patches = {
            "STATE_ROOT": self.root / "state",
            "BLUEZ_ROOT": self.root / "bluez",
            "require_root": lambda: None,
            "BlueZ": lambda: self.bluez,
            "Feature": lambda kind, interface=0, serial=None: self.devices[kind],
            "nodes": lambda kind, interface, serial=None: (
                [self.devices[kind].device] if self.usb_present[kind] and interface == 0 else []
            ),
            "label_bluez_file": lambda path: None,
        }
        which = patch.object(cli.shutil, "which", side_effect=lambda name: "/usr/bin/" + name)
        which.start()
        self.addCleanup(which.stop)
        for name, value in patches.items():
            module = storage if name in ("STATE_ROOT", "BLUEZ_ROOT") else pairing
            p = patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name, value in {
            "BlueZ": lambda: self.bluez,
            "discover": lambda: [{"kind": k} for k, present in self.usb_present.items() if present],
        }.items():
            p = patch.object(cli, name, value)
            p.start()
            self.addCleanup(p.stop)
        for kind, peer in PEERS.items():
            raw = (
                "[General]\nName=Original name\nAlias=Keep alias\n"
                "Trusted=true\nBlocked=false\nCablePairing=false\n"
                "SupportedTechnologies=BR/EDR;\n\n[LinkKey]\nKey="
                + KEYS[kind].hex()
                + "\nType=4\nPINLength=0\n\n[Custom]\nKeep=yes\n"
            ).encode()
            storage.atomic_bytes(bluez.info_path(ADAPTER, peer), raw)

    def make_unpaired(self, kind):
        bluez.info_path(ADAPTER, PEERS[kind]).unlink()
        self.bluez.data.pop(PEERS[kind], None)
        self.devices[kind].report = b"\x35" + bytes(24)

    def cli(self, *args, reply="", terminal=False):
        stdin, stdout, stderr = io.StringIO(reply), io.StringIO(), io.StringIO()
        stdin.isatty = stdout.isatty = lambda: terminal
        with patch.multiple(cli.sys, stdin=stdin, stdout=stdout, stderr=stderr):
            status = cli.main(list(args))
        return status, stdout.getvalue(), stderr.getvalue()

    def test_guided_setup_confirmation_defaults_to_no(self):
        for reply in ("", "\n", "no\n", "anything else\n"):
            with self.subTest(reply=reply):
                code, output, preview = self.cli("setup", reply=reply, terminal=True)
                self.assertEqual(code, 0)
                self.assertIn("Cancelled", output)
                self.assertIn("[y/N]", preview)
                self.assertIn("Keyboard", preview)
                self.assertIn("Trackpad", preview)
                self.assertFalse(any(dev.writes for dev in self.devices.values()))
                self.assertEqual(storage.registry(), {})
                self.assertFalse((storage.STATE_ROOT / "pairing-backups").exists())
                self.assertFalse(self.bluez.service_calls or self.bluez.connect_calls)

    def test_setup_rejects_piped_yes(self):
        with self.assertRaisesRegex(RuntimeError, "interactive"):
            self.cli("setup", reply="yes\n")
        self.assertFalse(storage.STATE_ROOT.exists())

    def test_setup_checks_only_the_current_selection(self):
        pairing.pair_devices("trackpad")
        self.usb_present["trackpad"] = False

        def unplug(_seconds):
            self.usb_present["keyboard"] = False

        with (
            patch.object(pairing.time, "sleep", unplug),
            patch.object(pairing, "bluetooth_input_nodes", return_value=["/dev/input/test"]),
        ):
            code, output, prompt = self.cli("setup", "--json", reply="yes\n", terminal=True)
        self.assertEqual(code, 0)
        result = json.loads(output)
        self.assertTrue(result["all_wireless_verified"])
        self.assertIn("Unplug", prompt)
        self.assertEqual(self.bluez.connect_calls, [PEERS["keyboard"]])
        self.assertEqual(len(result["devices"]), 1)
        self.assertEqual(len(storage.registry()), 2)
        for key in KEYS.values():
            self.assertNotIn(key.hex(), output + prompt)
            self.assertNotIn(key[::-1].hex(), output + prompt)

    def test_setup_keeps_paired_state_when_still_on_usb(self):
        with patch.object(pairing.time, "monotonic", side_effect=[0, 0, 2]):
            code, output, prompt = self.cli("setup", "keyboard", "--timeout", "1", reply="y\n", terminal=True)
        self.assertEqual(code, 2)
        self.assertIn("Unplug", output)
        self.assertIn("connect keyboard --serial TEST-keyboard", output)
        self.assertIn("Private recovery file", prompt)
        self.assertEqual(self.bluez.connect_calls, [])
        self.assertIn("TEST-keyboard", storage.registry())

    def test_change_while_confirming_aborts_before_writing(self):
        def swap_device(_plan):
            self.devices["keyboard"].identity = self.devices["trackpad"].identity
            return True

        with self.assertRaisesRegex(RuntimeError, "changed during confirmation"):
            pairing.pair_devices("keyboard", confirm=swap_device)
        self.assertEqual(self.devices["keyboard"].writes, [])

    def test_new_connections_while_confirming_prevent_restart(self):
        self.make_unpaired("keyboard")

        def connect_other(_plan):
            self.bluez.data[PEERS["trackpad"]]["Connected"] = True
            return True

        with self.assertRaisesRegex(RuntimeError, "connected during confirmation"):
            pairing.pair_devices("keyboard", confirm=connect_other)
        self.assertFalse(self.bluez.service_calls or self.devices["keyboard"].writes)

    def test_restart_preview_and_block(self):
        self.make_unpaired("keyboard")
        self.bluez.data[PEERS["trackpad"]]["Connected"] = True
        _, output, _ = self.cli("pair", "keyboard", "--check", "--text")
        self.assertIn("interrupts 1 active", output)
        self.assertIn("--allow-bluetooth-restart", output)
        with self.assertRaisesRegex(RuntimeError, "restart"):
            self.cli("setup", "keyboard", reply="yes\n", terminal=True)
        self.assertFalse(self.bluez.service_calls or self.devices["keyboard"].writes)

    def test_missing_systemctl_only_blocks_imports(self):
        self.make_unpaired("keyboard")
        with patch.object(cli.shutil, "which", return_value=None):
            pairing.pair_devices("trackpad", check=True)
            with self.assertRaisesRegex(RuntimeError, "systemctl"):
                pairing.pair_devices("keyboard", check=True)
        self.assertFalse(storage.STATE_ROOT.exists())

    def test_serial_and_output_flags_work_on_either_side(self):
        for args in (
            ["--serial", "TEST-keyboard", "--text", "info"],
            ["info", "--serial", "TEST-keyboard", "--text"],
        ):
            with patch.object(cli, "information", return_value=[]) as info:
                _, output, _ = self.cli(*args)
            info.assert_called_once_with("TEST-keyboard", None)
            self.assertIn("No matching", output)
        with patch.object(cli, "information", return_value=[]):
            self.assertEqual(json.loads(self.cli("info")[1]), [])
            self.assertEqual(json.loads(self.cli("--json", "info", terminal=True)[1]), [])
            self.assertEqual(json.loads(self.cli("info", "--json", terminal=True)[1]), [])

    def test_doctor_actions_follow_host_and_devices(self):
        with patch.object(cli.sys, "platform", "darwin"):
            code, output, _ = self.cli("doctor")
            self.assertEqual(code, 1)
            self.assertNotIn("setup", json.loads(output)["next_step"])
        with patch.object(cli.sys, "platform", "linux"):
            code, output, _ = self.cli("doctor", "--adapter", "hci0")
            self.assertEqual(code, 0)
            self.assertIn("setup --adapter hci0", json.loads(output)["next_step"])
            self.usb_present = dict.fromkeys(DEFAULT_PAIRING, False)
            self.assertIn("data cable", cli.doctor()["next_step"])

    def test_bad_timeout_and_empty_serial_cannot_start_pairing(self):
        for args in (
            ["setup", "--timeout", "0"],
            ["setup", "--timeout", "121"],
            ["pair", "all", "--serial", ""],
        ):
            with self.assertRaises(SystemExit) as error:
                self.cli(*args)
            self.assertEqual(error.exception.code, 2)
        self.assertFalse(storage.STATE_ROOT.exists())

    def test_terminal_controls_are_escaped(self):
        stream = io.StringIO()
        output.display_lines(["USB\x1b[2J\nFake"], stream)
        self.assertNotIn("\x1b", stream.getvalue())
        self.assertEqual(len(stream.getvalue().splitlines()), 1)

    def test_portable_follow_up_commands(self):
        item = {"kind": "keyboard", "serial": "TEST keyboard"}
        for launcher, command in (
            ("./apple-magic", "sudo ./apple-magic"),
            ("/opt/Magic Tools/app/apple-magic.pyz", "sudo '/opt/Magic Tools/apple-magic'"),
            ("tools.pyz", "sudo python3 tools.pyz"),
        ):
            with patch.object(cli.sys, "argv", [launcher]):
                self.assertEqual(
                    invocation.connect_command(item), command + " connect keyboard --serial 'TEST keyboard'"
                )

    def test_incomplete_kde_settings_do_not_break_listing(self):
        data = {
            "vendor": 0x05AC,
            "product": 0x0265,
            "touchpad": True,
            "name": "Test trackpad",
            "tapToClick": True,
        }
        with (
            patch.object(settings.os, "geteuid", return_value=1000),
            patch.object(settings, "busctl", side_effect=[["event1"], data, ["event1"], data]),
        ):
            result = settings.settings("trackpad", None, None)
            self.assertEqual(result["settings"], {"tapToClick": True})
            with self.assertRaisesRegex(RuntimeError, "not supported"):
                settings.settings("trackpad", "scrollFactor", "1.0")

    def test_setup_warns_about_hidden_foreign_key_before_confirming(self):
        dev = self.devices["keyboard"]
        dev.report = pairing.pairing_report("10:20:30:40:50:02", KEYS["keyboard"])
        _, _, preview = self.cli("setup", "keyboard", terminal=True)
        self.assertIn("cannot be restored", preview)
        self.assertFalse(dev.writes)

    def test_duplicate_identifiers_cannot_overwrite_the_registry(self):
        self.devices["keyboard"].device["serial"] = self.devices["trackpad"].device["serial"]
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            pairing.pair_devices("all")
        self.assertFalse(any(dev.writes for dev in self.devices.values()))

    def test_feature_command_rejects_pairing_report(self):
        with self.assertRaisesRegex(ValueError, "allowlist"):
            self.cli("feature", "keyboard", "0x35")
        self.assertFalse(self.devices["keyboard"].writes)

    def test_experimental_profile_preview_and_verified_write(self):
        device = self.devices["keyboard"]
        device.device.update(kind="mouse", serial="TEST-mouse")
        self.devices["mouse"] = device
        preview = pairing.pair_devices("mouse", check=True)
        self.assertTrue(preview["devices"][0]["experimental"])
        self.assertFalse(device.writes)
        result = pairing.pair_devices("mouse", experimental=True)
        self.assertEqual(result["devices"][0]["usb_readback"], "host_match_key_hidden")
        self.assertEqual(storage.registry()["TEST-mouse"]["kind"], "mouse")

    def test_unrecognized_pairing_header_stops_experimental_profile(self):
        device = self.devices["keyboard"]
        device.device.update(kind="mouse")
        device.report = bytes((0x35, 0xFF, 0xFF)) + device.report[3:]
        self.devices["mouse"] = device
        with self.assertRaisesRegex(RuntimeError, "Unrecognized"):
            pairing.pair_devices("mouse", experimental=True)
        self.assertFalse(device.writes or self.bluez.service_calls)

    def test_existing_bonds_reuse_keys_without_restart(self):
        before = {p: bluez.info_path(ADAPTER, p).read_bytes() for p in PEERS.values()}
        with patch.object(pairing.secrets, "token_bytes", side_effect=AssertionError("unexpected new key")):
            result = pairing.pair_devices("all")
        self.assertFalse(result["bluetooth_restart_required"])
        self.assertEqual(self.bluez.service_calls, [])
        for kind, dev in self.devices.items():
            self.assertEqual(dev.report, pairing.pairing_report(ADAPTER, KEYS[kind]))
            self.assertEqual(len(dev.writes), 1)
            self.assertEqual(bluez.info_path(ADAPTER, PEERS[kind]).read_bytes(), before[PEERS[kind]])
        self.assertTrue(all(x["usb_readback"] == "host_match_key_hidden" for x in result["devices"]))
        self.assertTrue(all(not x["wireless_connection_verified"] for x in result["devices"]))
        self.assertEqual(len(storage.registry()), 2)

    def test_readable_matching_report_avoids_unnecessary_set(self):
        self.devices["keyboard"].hide_key = False
        result = pairing.pair_devices("keyboard")
        self.assertEqual(result["devices"][0]["usb_write"], "already_matches")
        self.assertEqual(result["devices"][0]["usb_readback"], "full_key_match")
        self.assertEqual(self.devices["keyboard"].writes, [])

    def test_new_bonds_are_distinct_and_imported_while_stopped(self):
        for kind in DEFAULT_PAIRING:
            self.make_unpaired(kind)
        original_atomic = storage.atomic_bytes

        def checked_write(path, data):
            if storage.BLUEZ_ROOT in path.parents:
                self.assertFalse(self.bluez.running, "BlueZ file was changed while daemon running")
            original_atomic(path, data)

        with patch.object(pairing, "atomic_bytes", checked_write):
            result = pairing.pair_devices("all")
        self.assertEqual(self.bluez.service_calls, ["stop", "start"])
        keys = [bluez.info_link_key(bluez.info_path(ADAPTER, p).read_bytes()) for p in PEERS.values()]
        self.assertNotEqual(keys[0], keys[1])
        self.assertTrue(all(len(k) == 16 and any(k) for k in keys))
        for kind, key in zip(DEFAULT_PAIRING, keys):
            self.assertEqual(self.devices[kind].report[9:], key[::-1])
            self.assertTrue(bluez.bond_ready(result["devices"][list(DEFAULT_PAIRING).index(kind)]["bluez"]))

    def test_check_does_not_write_even_for_new_bonds(self):
        self.make_unpaired("keyboard")
        result = pairing.pair_devices("all", check=True)
        self.assertTrue(result["check_only"])
        self.assertTrue(result["bluetooth_restart_required"])
        self.assertFalse(storage.STATE_ROOT.exists())
        self.assertFalse(any(d.writes for d in self.devices.values()))
        self.assertEqual(self.bluez.service_calls, [])

    def test_connected_devices_prevent_implicit_restart(self):
        self.make_unpaired("keyboard")
        self.bluez.data[PEERS["trackpad"]]["Connected"] = True
        with self.assertRaisesRegex(RuntimeError, "Bluetooth service restart"):
            pairing.pair_devices("keyboard")
        self.assertFalse(self.devices["keyboard"].writes)
        self.assertEqual(self.bluez.service_calls, [])

    def test_explicit_restart_override(self):
        self.make_unpaired("keyboard")
        self.bluez.data[PEERS["trackpad"]]["Connected"] = True
        pairing.pair_devices("keyboard", allow_bluetooth_restart=True)
        self.assertEqual(self.bluez.service_calls, ["stop", "start"])

    def test_failure_on_second_device_restores_both(self):
        self.devices["trackpad"].bad_echo_once = True
        before = {k: d.report for k, d in self.devices.items()}
        with self.assertRaisesRegex(RuntimeError, "previous state restored"):
            pairing.pair_devices("all")
        for kind, dev in self.devices.items():
            self.assertEqual(dev.report, before[kind])
            self.assertEqual(len(dev.writes), 2)
        self.assertFalse((storage.STATE_ROOT / "pairings.json").exists())
        journal = next((storage.STATE_ROOT / "pairing-backups").glob("*.json"))
        self.assertEqual(json.loads(journal.read_text())["phase"], "rolled_back")

    def test_service_start_failure_restores_files_devices_and_service(self):
        self.bluez.data[PEERS["keyboard"]]["Bonded"] = False
        self.bluez.fail_start_once = True
        before = bluez.info_path(ADAPTER, PEERS["keyboard"]).read_bytes()
        original_report = self.devices["keyboard"].report
        with self.assertRaisesRegex(RuntimeError, "previous state restored"):
            pairing.pair_devices("keyboard")
        self.assertEqual(self.bluez.service_calls, ["stop", "start", "stop", "start"])
        self.assertTrue(self.bluez.running)
        self.assertEqual(bluez.info_path(ADAPTER, PEERS["keyboard"]).read_bytes(), before)
        self.assertEqual(self.devices["keyboard"].report, original_report)

    def test_unknown_hidden_old_host_key_is_not_restored_as_zero(self):
        dev = self.devices["keyboard"]
        old_host = "10:20:30:40:50:02"
        dev.report = pairing.pairing_report(old_host, bytes(range(32, 48)))
        dev.bad_echo_once = True
        with self.assertRaisesRegex(RuntimeError, "previous device pairing could not be verified/restored"):
            pairing.pair_devices("keyboard")
        self.assertEqual(len(dev.writes), 1)
        self.assertTrue(any(dev.report[9:]))

    def test_backups_are_private_and_output_contains_no_key(self):
        result = pairing.pair_devices("all")
        journal = Path(result["backup"])
        self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
        self.assertEqual(journal.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(storage.STATE_ROOT.stat().st_mode & 0o777, 0o700)
        text = json.dumps(result)
        for key in KEYS.values():
            self.assertNotIn(key.hex(), text)
            self.assertNotIn(key[::-1].hex(), text)
        self.assertEqual(json.loads(journal.read_text())["phase"], "completed")

    def test_malformed_key_errors_do_not_echo_secrets(self):
        secret = "DO-NOT-PRINT-THIS-TEST-SECRET"
        raw = f"[LinkKey]\nKey={secret}\nKey={secret}\n".encode()
        with self.assertRaises(RuntimeError) as error:
            bluez.info_link_key(raw)
        self.assertNotIn(secret, str(error.exception))
        with self.assertRaises(RuntimeError):
            bluez.info_link_key(b"[LinkKey]\nKey=" + b"00" * 16 + b"\nType=4\n")

    def test_bluez_metadata_and_encryption_policy(self):
        path = bluez.info_path(ADAPTER, PEERS["keyboard"])
        cfg = bluez.info_config(
            bluez.make_bluez_info(path.read_bytes(), self.devices["keyboard"].identity, KEYS["keyboard"])
        )
        self.assertEqual(cfg["General"]["Alias"], "Keep alias")
        self.assertEqual(cfg["Custom"]["Keep"], "yes")
        self.assertEqual(cfg["General"]["CablePairing"], "false")
        self.assertEqual(cfg["LinkKey"]["Type"], "4")

    def test_connect_requires_unplug_and_bluetooth_input_node(self):
        pairing.pair_devices("all")
        status = pairing.connect_devices("all", timeout=0)
        self.assertFalse(status["all_wireless_verified"])
        self.assertEqual(self.bluez.connect_calls, [])
        for kind in self.usb_present:
            self.usb_present[kind] = False
        with patch.object(pairing, "bluetooth_input_nodes", return_value=["/dev/input/test-event"]):
            result = pairing.connect_devices("all", timeout=2)
        self.assertTrue(result["all_wireless_verified"])
        self.assertEqual(set(self.bluez.connect_calls), set(PEERS.values()))
        with patch.object(pairing, "bluetooth_input_nodes", return_value=[]):
            result = pairing.connect_devices("all", status_only=True)
        self.assertFalse(result["all_wireless_verified"])

    def test_key_byte_order_and_address_validation(self):
        report = pairing.pairing_report(ADAPTER, KEYS["keyboard"])
        self.assertEqual(len(report), 25)
        self.assertEqual(report[:3], b"\x35\x01\x01")
        self.assertEqual(report[3:9], bytes.fromhex("102030405001"))
        self.assertEqual(report[9:], bytes(range(15, -1, -1)))
        for value in ("../somewhere", "00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
            with self.assertRaises(ValueError):
                bluez.address(value)


class FeatureGuardTests(unittest.TestCase):
    def test_generic_write_does_not_allow_pairing(self):
        with self.assertRaises(RuntimeError):
            hid.Feature.__new__(hid.Feature).put(b"\x35" + bytes(24))

    def test_pairing_requires_management_interface_and_exact_length(self):
        dev = hid.Feature.__new__(hid.Feature)
        dev.device = {"interface": 1}
        with self.assertRaises(RuntimeError):
            dev.put_pairing(b"\x35" + bytes(24))
        dev.device = {"interface": 0}
        with self.assertRaises(RuntimeError):
            dev.put_pairing(b"\x35" + bytes(23))


if __name__ == "__main__":
    unittest.main()
