"""System and user D-Bus calls and BlueZ bond storage."""

import configparser
import io
import json
import re
import shutil
import subprocess
import time

from . import storage
from .hid import name_text


class BusError(RuntimeError):
    pass


def decode_bus_json(value):
    """Decode busctl's typed JSON, including dictionary and variant wrappers."""
    if isinstance(value, dict):
        if set(value) == {"type", "data"}:
            data = value["data"]
            if value["type"].startswith("a{") and isinstance(data, list):
                merged = {}
                for item in data:
                    merged.update(item)
                return {k: decode_bus_json(v) for k, v in merged.items()}
            if value["type"] == "v" and isinstance(data, list) and len(data) == 1:
                return decode_bus_json(data[0])
            return decode_bus_json(data)
        return {k: decode_bus_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode_bus_json(v) for v in value]
    return value


def busctl(*args, user=False, timeout=10):
    executable = shutil.which("busctl")
    if not executable:
        raise BusError("busctl is required; it is supplied by systemd")
    try:
        result = subprocess.run(
            [
                executable,
                "--user" if user else "--system",
                "--json=short",
                "--no-pager",
                f"--timeout={timeout}s",
                *args,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout + 2,
        )
    except subprocess.TimeoutExpired:
        raise BusError("D-Bus request timed out") from None
    if result.returncode:
        raise BusError("D-Bus request failed: " + result.stderr.strip())
    if not result.stdout.strip():
        return None
    try:
        return decode_bus_json(json.loads(result.stdout))
    except (ValueError, TypeError):
        raise BusError("Unexpected busctl JSON response") from None


def address(value):
    value = str(value).upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", value):
        raise ValueError("Invalid Bluetooth address")
    if value in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
        raise ValueError("Invalid Bluetooth address")
    return value


def info_config(raw):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    try:
        if raw:
            cfg.read_string(raw.decode("utf-8"))
    except (configparser.Error, UnicodeError):
        # ConfigParser errors may contain the offending line, including a key.
        raise RuntimeError("Malformed BlueZ info file; refusing to modify it") from None
    return cfg


def info_link_key(raw):
    cfg = info_config(raw)
    if not cfg.has_option("LinkKey", "Key"):
        return None
    value = cfg.get("LinkKey", "Key").removeprefix("0x")
    try:
        if not re.fullmatch(r"[0-9a-fA-F]{32}", value):
            raise ValueError()
        key = bytes.fromhex(value)
        key_type = cfg.getint("LinkKey", "Type")
        pin_length = cfg.getint("LinkKey", "PINLength", fallback=0)
        if not any(key) or key_type not in (0, 1, 2, 4, 5, 7, 8) or not 0 <= pin_length <= 16:
            raise ValueError()
    except (ValueError, configparser.Error):
        raise RuntimeError("Invalid or unsupported BlueZ link-key record") from None
    return key


def info_path(adapter, peer):
    return storage.BLUEZ_ROOT / address(adapter) / address(peer) / "info"


def make_bluez_info(raw, identity, key):
    cfg = info_config(raw)
    if not cfg.has_section("General"):
        cfg.add_section("General")
    general = cfg["General"]
    # BlueZ CablePairing=true disables encryption enforcement. USB key import
    # is a normal encrypted Bluetooth bond and must keep this flag false.
    general["CablePairing"] = "false"
    general["Trusted"] = "true"
    general["Blocked"] = "false"
    technologies = set(general.get("SupportedTechnologies", "").split(";")) - {""}
    general["SupportedTechnologies"] = ";".join(sorted(technologies | {"BR/EDR"})) + ";"
    services = set(general.get("Services", "").split(";")) - {""}
    services |= {"00001124-0000-1000-8000-00805f9b34fb", "00001200-0000-1000-8000-00805f9b34fb"}
    general["Services"] = ";".join(sorted(services)) + ";"
    if "Class" not in general:
        general["Class"] = f"0x{int.from_bytes(identity[10:13], 'big'):06x}"
    if "Name" not in general:
        name = re.sub(r"[\x00-\x1f\x7f]", " ", name_text(identity[13:77]))
        general["Name"] = name.replace("\\", "\\\\")
    if not cfg.has_section("LinkKey"):
        cfg.add_section("LinkKey")
    if info_link_key(raw) is None:
        cfg["LinkKey"]["Type"] = "4"
        cfg["LinkKey"]["PINLength"] = "0"
    cfg["LinkKey"]["Key"] = key.hex().upper()
    stream = io.StringIO()
    cfg.write(stream, space_around_delimiters=False)
    return stream.getvalue().encode()


def label_bluez_file(path):
    restorecon = shutil.which("restorecon")
    if restorecon:
        subprocess.run(
            [restorecon, "-F", str(path.parent), str(path)], check=True, capture_output=True, timeout=10
        )


class BlueZ:
    def __init__(self):
        if not shutil.which("busctl"):
            raise RuntimeError("Bluetooth commands require systemd busctl with JSON support")

    def objects(self):
        return busctl("call", "org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")

    def adapter(self, selector=None):
        found = []
        for path, interfaces in self.objects().items():
            if "org.bluez.Adapter1" not in interfaces:
                continue
            p = interfaces["org.bluez.Adapter1"]
            item = {"path": str(path), "address": address(p["Address"]), "powered": bool(p["Powered"])}
            if (
                selector is None
                or selector.upper() == item["address"]
                or selector == str(path).rsplit("/", 1)[-1]
            ):
                found.append(item)
        if selector is None and len(found) > 1:
            found = [x for x in found if x["powered"]]
        if not found or not any(x["powered"] for x in found):
            raise RuntimeError(
                "No matching powered Bluetooth adapter. Turn on Bluetooth and check the adapter."
            )
        if len(found) != 1:
            options = ", ".join(x["path"].rsplit("/", 1)[-1] for x in found)
            raise RuntimeError(f"Multiple powered adapters ({options}). Select one with --adapter hciN.")
        return found[0]

    def device(self, adapter, peer):
        path = adapter["path"] + "/dev_" + address(peer).replace(":", "_")
        data = self.objects().get(path, {}).get("org.bluez.Device1")
        return dict(data) if data is not None else None

    def connected_devices(self):
        return [
            str(p) for p, obj in self.objects().items() if obj.get("org.bluez.Device1", {}).get("Connected")
        ]

    def set_device(self, adapter, peer, key, value):
        path = adapter["path"] + "/dev_" + address(peer).replace(":", "_")
        busctl("set-property", "org.bluez", path, "org.bluez.Device1", key, "b", "true" if value else "false")

    def service(self, action):
        subprocess.run(
            ["systemctl", action, "bluetooth.service"], check=True, capture_output=True, timeout=30
        )

    def wait_ready(self, adapter):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                for path, obj in self.objects().items():
                    p = obj.get("org.bluez.Adapter1")
                    if p and str(p["Address"]).upper() == adapter["address"]:
                        adapter["path"] = str(path)
                        if not p["Powered"]:
                            busctl(
                                "set-property",
                                "org.bluez",
                                str(path),
                                "org.bluez.Adapter1",
                                "Powered",
                                "b",
                                "true",
                            )
                        return
            except BusError:
                pass
            time.sleep(0.25)
        raise RuntimeError("Bluetooth adapter did not return after service start")

    def connect(self, adapter, peer, timeout):
        path = adapter["path"] + "/dev_" + address(peer).replace(":", "_")
        busctl("call", "org.bluez", path, "org.bluez.Device1", "Connect", timeout=timeout)


def bond_state(data):
    data = data or {}
    return {
        key.lower(): bool(data.get(key))
        for key in ("Paired", "Bonded", "Trusted", "Blocked", "Connected", "CablePairing")
    }


def bond_ready(state):
    return (
        state["paired"]
        and state["bonded"]
        and state["trusted"]
        and not state["blocked"]
        and not state["cablepairing"]
    )
