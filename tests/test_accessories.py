"""Synthetic USB trees and capability guards, without opening hardware."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lightning_linux import accessories, hid, models, pairing, usb


class USBInventory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name in ("USB_ROOT", "POWER_ROOT", "HID_ROOT"):
            path = self.root / name
            path.mkdir()
            p = patch.object(usb, name, path)
            p.start()
            self.addCleanup(p.stop)

    def device(self, port, product, serial="", vendor="05ac"):
        path = usb.USB_ROOT / port
        path.mkdir()
        for name, value in [
            ("idVendor", vendor),
            ("idProduct", product),
            ("serial", serial),
            ("bcdDevice", "0123"),
        ]:
            (path / name).write_text(value + "\n")
        interface = path / (port + ":1.0")
        interface.mkdir()
        (interface / "bInterfaceNumber").write_text("00")
        (interface / "bInterfaceClass").write_text("03")
        return interface

    def test_usb_only_devices_need_no_serial_or_hid(self):
        self.device("1-1", "1109")
        self.device("1-2", "1393")
        with patch.object(accessories, "Feature", side_effect=AssertionError("Unexpected HID")):
            result = accessories.information()
        self.assertEqual([r["kind"] for r in result], ["airpods-max", "airpods-case"])
        self.assertIsNone(result[0]["serial"])
        self.assertEqual(result[0]["interfaces"][0]["class"], "03")

    def test_unknown_and_other_vendors(self):
        self.device("1-3", "ffff")
        self.device("1-4", "0267", vendor="0001")
        self.assertEqual(usb.discover(), [])
        result = usb.discover(include_unknown=True)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["commands"], [])

    def test_inventory_deduplicates_interfaces_and_associates_power_by_parent(self):
        iface = self.device("1-3", "0269", "ABC")
        self.device("1-4", "0269", "AB")
        second = iface.parent / "1-3:1.1"
        second.mkdir()
        (second / "bInterfaceNumber").write_text("01")
        power = iface / "power_supply" / "power"
        power.mkdir(parents=True)
        (power / "capacity").write_text("82")
        (usb.POWER_ROOT / "hid-ABC").symlink_to(power)
        devices = usb.discover()
        self.assertEqual(len(devices), 2)
        self.assertEqual(len(devices[0]["interfaces"]), 2)
        self.assertEqual(devices[0]["battery"]["capacity"], "82")
        self.assertNotIn("battery", devices[1])
        self.assertEqual(usb.discover("AB"), devices[1:])

    def test_nodes_check_parent_and_interface(self):
        iface = self.device("1-3", "0269", "ABC")
        dev = iface / "0003:05AC:0269.0001"
        dev.mkdir()
        (dev / "uevent").write_text("HID_ID=0003:000005AC:00000269\nHID_UNIQ=ABC\n")
        node = usb.HID_ROOT / "hidraw123"
        node.mkdir()
        (node / "device").symlink_to(dev)
        self.assertEqual(usb.nodes("mouse", 0, "ABC")[0]["path"], "/dev/hidraw123")
        self.assertEqual(usb.nodes("mouse", 1), [])
        self.assertEqual(usb.nodes("mouse", 0, "other"), [])
        (iface.parent / "idProduct").write_text("0267")
        self.assertEqual(usb.nodes("mouse", 0), [])

    def test_experimental_identity_requires_explicit_kind(self):
        self.device("1-3", "0269", "ABC")
        with patch.object(accessories, "Feature", side_effect=PermissionError("Denied")) as feature:
            self.assertEqual(accessories.information()[0]["kind"], "mouse")
            feature.assert_not_called()
            self.assertIn("identity_error", accessories.information(kind="mouse")[0])


class FeaturePolicy(unittest.TestCase):
    def test_closed_capabilities(self):
        self.assertEqual(len(models.BY_PRODUCT), len(models.PROFILES))
        self.assertEqual(len(models.MODELS), len(models.PROFILES))
        self.assertEqual(models.DEFAULT_PAIRING, ("keyboard", "trackpad"))
        for profile in models.PROFILES:
            self.assertIsNone(profile.report(0x35))
        for kind in ("airpods-case", "airpods-max"):
            with self.assertRaises(ValueError):
                pairing.pair_devices(kind, experimental=True)
            with self.assertRaises(RuntimeError):
                hid.Feature(kind)

    def test_unsupported_reports_rejected_before_ioctl(self):
        device = hid.Feature.__new__(hid.Feature)
        device.device = {"interface": 0}
        device.model = models.MODELS["mouse"]
        with self.assertRaises(RuntimeError):
            device.put(bytes([0x37]) + bytes(65))
        with self.assertRaises(RuntimeError):
            device.get(0x34, 78)
        device.model = models.MODELS["airpods-max"]
        with self.assertRaises(RuntimeError):
            device.put_pairing(bytes([0x35]) + bytes(24))

    def test_explicit_opt_in_for_experimental_writes(self):
        with patch.object(pairing, "BlueZ", side_effect=AssertionError("unexpected access")):
            for kind in set(models.PAIRABLE) - set(models.DEFAULT_PAIRING):
                with self.assertRaisesRegex(ValueError, "Experimental"):
                    pairing.pair_devices(kind)
