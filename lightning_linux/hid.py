"""HID transport and onboard Magic device preferences."""

import fcntl
import hashlib
import os
import time
from pathlib import Path

from .models import MODELS
from .storage import backup
from .usb import nodes

HAPTICS = {
    "low": ((0x15, 4, 4), (0x10, 0, 0)),
    "medium": ((0x17, 6, 6), (0x14, 0, 0)),
    "high": ((0x1E, 8, 8), (0x18, 2, 2)),
    "silent-low": ((0x15, 0, 0), (0x10, 0, 0)),
    "off": ((0, 0, 0), (0, 0, 0)),
}


def choose(kind, interface=0, serial=None):
    found = nodes(kind, interface, serial)
    if not found:
        raise RuntimeError(
            f"No matching {kind} on Lightning USB interface {interface}. "
            "Check power, the data cable and the selected serial."
        )
    if len(found) > 1:
        raise RuntimeError(
            f"Found {len(found)} matching {kind} devices. Run sudo lightning-linux info, "
            f"then select {kind} with --serial SERIAL."
        )
    return found[0]


class Feature:
    def __init__(self, kind, interface=0, serial=None):
        self.model = MODELS[kind]
        if not self.model.features:
            raise RuntimeError("USB inspection only. This device has no supported HID commands.")
        self.device = choose(kind, interface, serial)
        self.fd = None

    def __enter__(self):
        try:
            self.fd = os.open(self.device["path"], os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        except PermissionError:
            raise RuntimeError("Cannot access the USB device. Run this command with sudo.") from None
        # A hotplug can recycle a node between discovery and open.
        try:
            dev = os.fstat(self.fd).st_rdev
            path = Path(f"/sys/dev/char/{os.major(dev)}:{os.minor(dev)}") / "device"
            if str(path.resolve()) != self.device["sys_device"] or self.device not in nodes(
                self.model.kind, self.device["interface"], self.device["serial"]
            ):
                raise RuntimeError("USB device changed. Reconnect and try again.")
        except BaseException:
            os.close(self.fd)
            raise
        return self

    def __exit__(self, *_):
        os.close(self.fd)

    def get(self, rid, expected=None):
        layout = self.model.report(rid)
        if rid == 0x35 and self.model.pairing != "none":
            layout = (0, 25)
        if layout is None or layout != (self.device["interface"], expected):
            raise RuntimeError("Unsupported report, interface or length for this model")
        b = bytearray(256)
        b[0] = rid
        n = fcntl.ioctl(self.fd, (3 << 30) | (len(b) << 16) | (ord("H") << 8) | 7, b, True)
        if n < 1 or b[0] != rid or (expected is not None and n != expected):
            raise RuntimeError(f"Unexpected report 0x{rid:02x}: length {n}")
        return bytes(b[:n])

    def put(self, data):
        if not data or data[0] not in (0x37, 0x22, 0x23):
            raise RuntimeError("This tool only writes names and haptic profiles")
        allowed = self.model.rename if data[0] == 0x37 else self.model.haptics
        if not allowed or self.model.report(data[0]) != (self.device["interface"], len(data)):
            raise RuntimeError("Write unavailable for this model or interface")
        self._put(data)

    def put_pairing(self, data):
        if (
            self.device["interface"] != 0
            or len(data) != 25
            or data[0] != 0x35
            or self.model.pairing == "none"
        ):
            raise RuntimeError("Invalid pairing report or USB interface")
        self._put(data)

    def _put(self, data):
        b = bytearray(data)
        n = fcntl.ioctl(self.fd, (3 << 30) | (len(b) << 16) | (ord("H") << 8) | 6, b, True)
        if n != len(b):
            raise RuntimeError(f"Short write: {n}/{len(b)} bytes")


def name_field(name):
    raw = name.encode("utf-8")
    if not raw or len(raw) > 63 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError("Name must be 1..63 UTF-8 bytes without control characters")
    return raw.ljust(64, b"\0")


def name_text(field):
    return field.split(b"\0", 1)[0].decode("utf-8", "replace")


def wait_name(dev, field, address):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        r = dev.get(0x34, 77)
        if r[4:10] != address:
            raise RuntimeError("Bluetooth identity changed unexpectedly")
        if r[13:77] == field:
            return
        time.sleep(0.1)
    raise RuntimeError("Identity report did not publish the requested name")


def rename(kind, name, serial):
    if not MODELS[kind].rename:
        raise ValueError("Onboard rename unavailable for this model")
    target = name_field(name)
    with Feature(kind, serial=serial) as dev:
        old34, old37 = dev.get(0x34, 77), dev.get(0x37, 66)
        original = old34[13:77]
        if target == original:
            return {"name": name, "changed": False}
        # Pairing material is used only for equality verification in memory.
        # Never write it, print it, or include it in the backup.
        pairing = dev.get(0x35, 25)
        saved = backup(
            "name", dev.device, {0x34: old34, 0x37: old37}, pairing_sha256=hashlib.sha256(pairing).hexdigest()
        )
        try:
            dev.put(old37[:2] + target)
            if dev.get(0x37, 66) != old37[:2] + target:
                raise RuntimeError("Name staging readback mismatch")
            wait_name(dev, target, old34[4:10])
            if dev.get(0x35, 25) != pairing:
                raise RuntimeError("Pairing data changed unexpectedly")
        except BaseException as error:
            try:
                # Clearing a previously empty staging report does not restore
                # the old published name on these devices. Write it explicitly.
                dev.put(old37[:2] + original)
                wait_name(dev, original, old34[4:10])
            except BaseException as rollback:
                raise RuntimeError(f"{error}; restore failed: {rollback}; backup: {saved}") from error
            raise RuntimeError(f"{error}; original name restored; backup: {saved}") from error
        return {
            "old_name": name_text(original),
            "name": name,
            "device_readback_verified": True,
            "pairing_report_unchanged": True,
            "pairing_key_readable": any(pairing[9:]),
            "backup": saved,
            "power_cycle_persistence_tested": False,
            "note": "Bluetooth menus may cache an old name or local alias.",
        }


def haptic_values(reports):
    return tuple(tuple(reports[r][i] for i in (2, 5, 10)) for r in (0x22, 0x23))


def haptics(profile, serial):
    with Feature("trackpad", 2, serial) as dev:
        saved_reports = {r: dev.get(r, n) for r, n in ((0x21, 2), (0x22, 14), (0x23, 14))}
        values = haptic_values(saved_reports)
        current = next((k for k, v in HAPTICS.items() if v == values), "custom")
        if profile is None or profile == current:
            return {
                "profile": current,
                "host_click_mode": saved_reports[0x21][1],
                "reports": {hex(r): b.hex(" ") for r, b in saved_reports.items()},
                "changed": False,
            }
        if saved_reports[0x21] != b"\x21\x00":
            raise RuntimeError("Host-controlled click mode is active; refusing to change profiles")
        saved = backup("haptics", dev.device, saved_reports)
        try:
            for rid, vals in zip((0x22, 0x23), HAPTICS[profile]):
                payload = bytearray(saved_reports[rid])
                for offset, value in zip((2, 5, 10), vals):
                    payload[offset] = value
                dev.put(payload)
                if dev.get(rid, 14) != payload:
                    raise RuntimeError(f"Haptic report {rid:02x} readback mismatch")
            if dev.get(0x21, 2) != saved_reports[0x21]:
                raise RuntimeError("Click mode changed unexpectedly")
        except BaseException as error:
            failures = []
            for rid in (0x22, 0x23):
                try:
                    dev.put(saved_reports[rid])
                    if dev.get(rid, 14) != saved_reports[rid]:
                        raise RuntimeError("readback mismatch")
                except BaseException as rollback:
                    failures.append(f"{rid:02x}: {rollback}")
            raise RuntimeError(f"{error}; restore errors: {failures}; backup: {saved}") from error
        return {
            "old_profile": current,
            "profile": profile,
            "device_readback_verified": True,
            "backup": saved,
            "power_cycle_persistence_tested": False,
        }
