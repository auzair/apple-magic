"""Offline AirPods tests. No Bluetooth sockets or local accessories required."""

import json
import unittest
from unittest.mock import MagicMock, patch

from lightning_linux import airpods as ap

ADAPTER = {"path": "/org/bluez/hci0", "address": "10:20:30:40:50:01"}
PEER = "10:20:30:40:50:02"
PATH = ADAPTER["path"] + "/dev_" + PEER.replace(":", "_")
DEVICE = {
    "Name": "AirPods Pro",
    "Address": PEER,
    "Paired": True,
    "Bonded": True,
    "Connected": True,
    "UUIDs": [ap.AUDIO_SINK],
}


def mode(value):
    return ap.HEADER + bytes((9, 0, 13, value, 0, 0, 0))


class Notifications(unittest.TestCase):
    def test_buds_and_case(self):
        result = {}
        ap.parse_notification(bytes.fromhex("04000400 0400 03 0401640201 02012a0101 0801000401"), result)
        self.assertEqual(result["battery"]["left"], {"percent": 100, "state": "discharging"})
        self.assertEqual(result["battery"]["right"], {"percent": 42, "state": "charging"})
        self.assertIsNone(result["battery"]["case"]["percent"])
        ap.parse_notification(bytes.fromhex("04000400 0600 0002"), result)
        self.assertEqual(result["wear"], ["in-ear", "in-case"])
        ap.parse_notification(mode(4), result)
        self.assertEqual(result["mode"], "adaptive")

    def test_headset_and_private_fields(self):
        result = {}
        fields = b"PRIVATE NAME\x00A2096\x00Apple Inc.\x00PRIVATE SERIAL\x006F25\x00"
        ap.parse_notification(ap.HEADER + bytes((29, 0)) + bytes(5) + fields, result)
        ap.parse_notification(bytes.fromhex("04000400 0400 01 0101640201"), result)
        self.assertEqual(result["model"], "A2096")
        self.assertEqual(result["firmware"], "6F25")
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertEqual(result["battery"]["headset"]["percent"], 100)

    def test_malformed_data_is_not_partially_applied(self):
        for raw in (
            "",
            "04000400",
            "040004000400020401320201",
            "040004000400010401650101",
            "0400040004000204013202010401640201",
            "0400040009000d020000ff",
            "0400040006000009",
            "040004000400010401640301",
        ):
            result = {}
            ap.parse_notification(bytes.fromhex(raw), result)
            self.assertEqual(result, {})

    def test_mode_requires_reported_support_and_notification(self):
        sock = MagicMock()
        sock.send.side_effect = len
        sock.recv.side_effect = [mode(1), mode(2)]
        empty = ([], [], [])
        available = ([sock], [], [])
        with patch.object(ap.select, "select", side_effect=[empty, available, empty, available]):
            result = ap.session(sock, "anc")
        self.assertEqual(result, {"previous_mode": "off", "mode": "anc", "changed": True})
        self.assertEqual([c.args[0] for c in sock.send.call_args_list], [ap.HANDSHAKE, ap.SUBSCRIBE, mode(2)])

    def test_no_mode_no_write(self):
        sock = MagicMock()
        sock.send.side_effect = len
        with patch.object(ap, "receive"), self.assertRaisesRegex(RuntimeError, "No compatible"):
            ap.session(sock, "anc")
        self.assertEqual(sock.send.call_count, 2)

    def test_unconfirmed_write_is_an_error(self):
        sock = MagicMock()
        sock.send.side_effect = len
        sock.recv.return_value = mode(1)
        with patch.object(
            ap.select, "select", side_effect=[([], [], []), ([sock], [], []), ([], [], []), ([], [], [])]
        ):
            with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                ap.session(sock, "transparency")

    def test_no_duplicate_mode_write(self):
        sock = MagicMock()
        sock.send.side_effect = len
        sock.recv.return_value = mode(2)
        with patch.object(ap.select, "select", side_effect=[([], [], []), ([sock], [], []), ([], [], [])]):
            self.assertFalse(ap.session(sock, "anc")["changed"])
        self.assertEqual(sock.send.call_count, 2)


class AirPodsSelection(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(ap, "BlueZ")
        self.bluez = patcher.start().return_value
        self.addCleanup(patcher.stop)
        self.bluez.adapter.return_value = ADAPTER
        self.bluez.objects.return_value = {
            PATH: {"org.bluez.Device1": dict(DEVICE), "org.bluez.Battery1": {"Percentage": 53}}
        }

    def test_list_only_bonded_audio_on_chosen_adapter(self):
        for change in ({"Paired": False}, {"Bonded": False}, {"Blocked": True}, {"UUIDs": []}):
            self.bluez.objects.return_value[PATH]["org.bluez.Device1"] = dict(DEVICE, **change)
            self.assertEqual(ap.airpods("list")["devices"], [])
        self.bluez.objects.return_value = {"/org/bluez/hci1/dev_x": {"org.bluez.Device1": DEVICE}}
        self.assertEqual(ap.airpods("list")["devices"], [])

    def test_explicit_renamed_device(self):
        self.bluez.objects.return_value[PATH]["org.bluez.Device1"]["Name"] = "My headphones"
        self.assertEqual(ap.airpods("list")["devices"], [])
        self.assertEqual(ap.airpods("list", peer=PEER)["devices"][0]["address"], PEER)

    def test_multiple_connected_devices_require_selection(self):
        self.bluez.objects.return_value[PATH + "A"] = {
            "org.bluez.Device1": dict(DEVICE, Address="10:20:30:40:50:03")
        }
        with patch.object(ap, "inspect") as inspect:
            with self.assertRaisesRegex(RuntimeError, "Multiple"):
                ap.airpods("status")
            inspect.assert_not_called()
            ap.airpods("status", peer=PEER)
            inspect.assert_called_once_with(ADAPTER, PEER, None)

    def test_status_does_not_connect(self):
        self.bluez.objects.return_value[PATH]["org.bluez.Device1"]["Connected"] = False
        with self.assertRaisesRegex(RuntimeError, "connect"):
            ap.airpods("status")
        self.bluez.connect.assert_not_called()
        self.bluez.device.return_value = DEVICE
        self.assertTrue(ap.airpods("connect")["connected"])
        self.bluez.connect.assert_called_once_with(ADAPTER, PEER, 10)

    def test_bluez_fallback_is_status_only(self):
        with patch.object(ap, "inspect", side_effect=OSError()):
            self.assertEqual(ap.airpods("status")["bluez_battery"], 53)
            with self.assertRaisesRegex(RuntimeError, "session failed"):
                ap.airpods("mode", mode="anc")


class LinuxTransport(unittest.TestCase):
    def test_native_sockaddr_layout(self):
        import sys

        from lightning_linux import l2cap

        raw = l2cap.sockaddr("01:23:45:67:89:AB", 0x1001)
        self.assertEqual(raw[:2], (31).to_bytes(2, sys.byteorder))
        self.assertEqual(raw[2:], bytes.fromhex("0110 ab8967452301 00000000"))

    def test_channel_setup_and_release(self):
        from lightning_linux import l2cap

        with (
            patch.object(l2cap.sys, "platform", "linux"),
            patch.object(l2cap.socket, "BTPROTO_L2CAP", 0, create=True),
            patch.object(l2cap.socket, "socket") as factory,
        ):
            sock = factory.return_value.__enter__.return_value
            sock.getsockopt.return_value = bytes(12)
            with l2cap.channel(ADAPTER["address"], PEER) as actual:
                self.assertIs(actual, sock)
            sock.bind.assert_called_once_with((ADAPTER["address"], 0))
            sock.connect.assert_called_once_with((PEER, 0x1001))
            factory.return_value.__exit__.assert_called_once()

    def test_read_only_action_never_accepts_mode(self):
        with self.assertRaises(ValueError):
            ap.airpods("status", mode="anc")
