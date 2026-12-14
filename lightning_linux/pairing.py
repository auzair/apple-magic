"""Transactional cable pairing and wireless verification for Magic devices."""

import contextlib
import fcntl
import os
import secrets
import shutil
import signal
import time
from pathlib import Path

from . import storage
from .bluez import (
    BlueZ,
    BusError,
    address,
    bond_ready,
    bond_state,
    info_link_key,
    info_path,
    label_bluez_file,
    make_bluez_info,
)
from .hid import Feature
from .invocation import connect_command
from .models import DEFAULT_PAIRING, MODELS, PAIRABLE
from .storage import (
    atomic_bytes,
    private_dir,
    private_json,
    read_bytes_optional,
    registry,
)
from .usb import nodes


def require_root():
    if os.geteuid() != 0:
        raise RuntimeError("Cable pairing and reconnect commands require sudo")


def pairing_report(adapter, key):
    if len(key) != 16 or not any(key):
        raise ValueError("Pairing requires a nonzero 16-byte link key")
    return b"\x35\x01\x01" + bytes.fromhex(address(adapter).replace(":", "")) + key[::-1]


def verify_pairing_report(dev, wanted, identity):
    actual = dev.get(0x35, 25)
    if dev.get(0x34, 77) != identity:
        raise RuntimeError("Device identity changed during cable pairing")
    if actual[:9] != wanted[:9]:
        raise RuntimeError("Pairing host/header readback mismatch")
    if actual[9:] == wanted[9:]:
        return "full_key_match"
    if not any(actual[9:]):
        return "host_match_key_hidden"
    raise RuntimeError("Pairing key readback mismatch")


def plan_pairing(dev, adapter, bluez):
    identity, old_report = dev.get(0x34, 77), dev.get(0x35, 25)
    known_header = old_report[1:] == bytes(24) or old_report[:3] == bytes((0x35, 1, 1))
    if MODELS[dev.device["kind"]].pairing == "experimental" and not known_header:
        raise RuntimeError("Unrecognized pairing report. No change sent.")
    peer = address(identity[4:10].hex(":"))
    path = info_path(adapter["address"], peer)
    raw = read_bytes_optional(path)
    existing_key = info_link_key(raw)
    key = existing_key if existing_key is not None else secrets.token_bytes(16)
    desired = pairing_report(adapter["address"], key)
    data = bluez.device(adapter, peer)
    reload_needed = (
        existing_key is None
        or not data
        or not data.get("Paired")
        or not data.get("Bonded")
        or data.get("CablePairing", False)
    )
    rollback = old_report if any(old_report[9:]) or not any(old_report[3:9]) else None
    if rollback is None:
        # A GET may redact a previously stored key. Recover it only from the
        # matching old host's local BlueZ record; never treat zeroes as its key.
        old_host = old_report[3:9].hex(":")
        old_key = info_link_key(read_bytes_optional(info_path(old_host, peer)))
        if old_key is not None:
            rollback = pairing_report(old_host, old_key)
    return {
        "dev": dev,
        "identity": identity,
        "old_report": old_report,
        "peer": peer,
        "path": path,
        "old_info": raw,
        "key": key,
        "desired": desired,
        "rollback": rollback,
        "old_data": data,
        "reload": bool(reload_needed),
        "existing_key": existing_key is not None,
    }


def pair_devices(
    kind,
    serial=None,
    adapter_selector=None,
    check=False,
    allow_bluetooth_restart=False,
    confirm=None,
    experimental=False,
):
    if kind != "all" and kind not in PAIRABLE:
        raise ValueError("This model does not support cable pairing.")
    if kind in PAIRABLE and kind not in DEFAULT_PAIRING and not (check or confirm or experimental):
        raise ValueError("Experimental model. Use guided setup or pair --check before pair --experimental.")
    require_root()
    if kind == "all" and serial:
        raise ValueError("--serial requires an explicit model")
    bluez = BlueZ()
    adapter = bluez.adapter(adapter_selector)
    kinds = [k for k in DEFAULT_PAIRING if nodes(k, 0)] if kind == "all" else [kind]
    if not kinds:
        raise RuntimeError(
            "No standard pairing devices found. Run list and select an experimental model explicitly."
        )
    with contextlib.ExitStack() as stack:
        if not check:
            private_dir(storage.STATE_ROOT)
            lock = stack.enter_context(open(storage.STATE_ROOT / "pair.lock", "a"))
            os.chmod(storage.STATE_ROOT / "pair.lock", 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("Another Lightning pairing operation is running") from None
        plans = [plan_pairing(stack.enter_context(Feature(k, 0, serial)), adapter, bluez) for k in kinds]
        peers = {p["peer"] for p in plans}
        serials = {p["dev"].device["serial"] for p in plans}
        if len(peers) != len(plans) or len(serials) != len(plans):
            raise RuntimeError("Duplicate device identity. Connect one accessory at a time.")
        reload_needed = any(p["reload"] for p in plans)
        if reload_needed and not shutil.which("systemctl"):
            raise RuntimeError("Importing this bond requires systemctl and bluetooth.service.")
        connected = len(bluez.connected_devices()) if reload_needed else 0
        summary = {
            "adapter": adapter["address"],
            "bluetooth_restart_required": reload_needed,
            "bluetooth_connections_at_risk": connected,
            "devices": [
                {
                    "kind": p["dev"].device["kind"],
                    "serial": p["dev"].device["serial"],
                    "bluetooth_address": p["peer"],
                    "experimental": p["dev"].device["kind"] not in DEFAULT_PAIRING,
                    "key_source": "existing_bluez_key" if p["existing_key"] else "new_random_key",
                    "previous_pairing_restorable": p["rollback"] is not None,
                    "usb_key_readable_before": any(p["old_report"][9:]),
                }
                for p in plans
            ],
        }
        if check:
            return dict(summary, check_only=True)
        if connected and not allow_bluetooth_restart:
            raise RuntimeError(
                "Importing this bond requires a Bluetooth service restart while devices are connected. "
                "Disconnect them first, or use --allow-bluetooth-restart to accept their interruption."
            )
        old_registry = read_bytes_optional(storage.STATE_ROOT / "pairings.json")
        records = registry()
        for plan in plans:
            previous = records.get(plan["dev"].device["serial"])
            if previous is not None and (
                previous.get("address") != plan["peer"] or previous.get("kind") != plan["dev"].device["kind"]
            ):
                raise RuntimeError("Serial already belongs to another saved device.")
        if confirm is not None:
            if not confirm(summary):
                return {"cancelled": True}
            # The user may have changed cables or adapters while reading the preview.
            if bluez.adapter(adapter["address"]) != adapter or any(
                p["dev"].get(0x34, 77) != p["identity"] or p["dev"].get(0x35, 25) != p["old_report"]
                for p in plans
            ):
                raise RuntimeError("Device or adapter changed during confirmation. Run setup again.")
            if reload_needed and len(bluez.connected_devices()) > connected:
                raise RuntimeError("More Bluetooth devices connected during confirmation. Run setup again.")
        journal = storage.STATE_ROOT / "pairing-backups" / f"{time.time_ns()}.json"
        # Unlike name/haptic backups, this recovery file intentionally contains
        # credentials. It stays root-only on the pairing host and is never output.
        recovery = {
            "schema": 1,
            "phase": "prepared",
            "adapter": adapter["address"],
            "registry_before": old_registry.hex() if old_registry is not None else None,
            "devices": [
                {
                    "kind": p["dev"].device["kind"],
                    "serial": p["dev"].device["serial"],
                    "address": p["peer"],
                    "identity": p["identity"].hex(),
                    "report35_before": p["old_report"].hex(),
                    "report35_restore": p["rollback"].hex() if p["rollback"] is not None else None,
                    "report35_target": p["desired"].hex(),
                    "bluez_info_before": p["old_info"].hex() if p["old_info"] is not None else None,
                }
                for p in plans
            ],
        }
        private_json(journal, recovery)

        def terminate_pairing(_number, _frame):
            raise KeyboardInterrupt("Pairing interrupted")

        old_term = signal.signal(signal.SIGTERM, terminate_pairing)
        stack.callback(signal.signal, signal.SIGTERM, old_term)
        touched, changed_files, changed_flags = [], [], []
        restart_started = False
        registry_touched = False
        try:
            if reload_needed:
                restart_started = True
                bluez.service("stop")
            # Reject races with another pairing manager before sending any SET.
            for p in plans:
                if read_bytes_optional(p["path"]) != p["old_info"]:
                    raise RuntimeError("BlueZ state changed during preparation; rerun pairing")
            for p, result in zip(plans, summary["devices"]):
                if p["old_report"] != p["desired"]:
                    touched.append(p)
                    p["dev"].put_pairing(p["desired"])
                    result["usb_write"] = "written"
                else:
                    result["usb_write"] = "already_matches"
                result["usb_readback"] = verify_pairing_report(p["dev"], p["desired"], p["identity"])
                if reload_needed:
                    changed_files.append(p)
                    atomic_bytes(p["path"], make_bluez_info(p["old_info"], p["identity"], p["key"]))
                    label_bluez_file(p["path"])
            if reload_needed:
                bluez.service("start")
                bluez.wait_ready(adapter)
            for p, result in zip(plans, summary["devices"]):
                data = bluez.device(adapter, p["peer"])
                ready_deadline = time.monotonic() + 8
                while (
                    reload_needed
                    and (not data or not data.get("Paired") or not data.get("Bonded"))
                    and time.monotonic() < ready_deadline
                ):
                    time.sleep(0.25)
                    data = bluez.device(adapter, p["peer"])
                if data is None:
                    raise RuntimeError("BlueZ did not load the device pairing record")
                changed_flags.append(p)
                if not data.get("Trusted"):
                    bluez.set_device(adapter, p["peer"], "Trusted", True)
                if data.get("Blocked"):
                    bluez.set_device(adapter, p["peer"], "Blocked", False)
                state = bond_state(bluez.device(adapter, p["peer"]))
                if not bond_ready(state) or info_link_key(read_bytes_optional(p["path"])) != p["key"]:
                    raise RuntimeError("BlueZ bond verification failed")
                result["bluez"] = state
                result["wireless_connection_verified"] = False
                device = p["dev"].device
                records[device["serial"]] = {
                    "kind": device["kind"],
                    "serial": device["serial"],
                    "address": p["peer"],
                    "adapter": adapter["address"],
                }
            registry_touched = True
            private_json(storage.STATE_ROOT / "pairings.json", records)
            recovery["phase"] = "completed"
            private_json(journal, recovery)
        except BaseException as error:
            failures = []
            can_restore_files = True
            if restart_started:
                try:
                    bluez.service("stop")
                except Exception:
                    can_restore_files = False
                    failures.append("could not stop Bluetooth to restore its files")
            for p in reversed(touched):
                try:
                    if p["rollback"] is None:
                        raise RuntimeError("previous key was hidden and unavailable locally")
                    p["dev"].put_pairing(p["rollback"])
                    verify_pairing_report(p["dev"], p["rollback"], p["identity"])
                except Exception:
                    failures.append(
                        p["dev"].device["kind"] + " previous device pairing could not be verified/restored"
                    )
            if can_restore_files:
                for p in changed_files:
                    try:
                        if p["old_info"] is None:
                            p["path"].unlink(missing_ok=True)
                        else:
                            atomic_bytes(p["path"], p["old_info"])
                            label_bluez_file(p["path"])
                    except Exception:
                        failures.append(p["dev"].device["kind"] + " BlueZ file restore failed")
            if registry_touched:
                try:
                    if old_registry is None:
                        (storage.STATE_ROOT / "pairings.json").unlink(missing_ok=True)
                    else:
                        atomic_bytes(storage.STATE_ROOT / "pairings.json", old_registry)
                except Exception:
                    failures.append("local pairing registry restore failed")
            try:
                if restart_started:
                    bluez.service("start")
                    bluez.wait_ready(adapter)
                else:
                    for p in changed_flags:
                        for flag in ("Trusted", "Blocked"):
                            bluez.set_device(adapter, p["peer"], flag, bool(p["old_data"].get(flag)))
            except Exception:
                failures.append("Bluetooth service/device flags recovery failed")
            recovery["phase"] = "rollback_incomplete" if failures else "rolled_back"
            recovery["rollback_errors"] = failures
            try:
                private_json(journal, recovery)
            except Exception:
                failures.append("could not update recovery journal")
            # Only fixed strings and exception class names: no key-bearing
            # parser exception, report buffer or config content reaches stderr.
            status = "; ".join(failures) if failures else "previous state restored"
            raise RuntimeError(
                f"Cable pairing failed ({type(error).__name__}); {status}. Private recovery file: {journal}"
            ) from None
        commands = [connect_command(item) for item in summary["devices"]]
        return dict(
            summary,
            backup=str(journal),
            next_step="Unplug Lightning cables, leave power on and run " + " && ".join(commands),
        )


def paired_records(kind, serial):
    found = [r for r in registry().values() if kind == "all" or r.get("kind") == kind]
    if serial:
        found = [r for r in found if r.get("serial") == serial]
    if not found or (kind != "all" and len(found) != 1):
        raise RuntimeError("Pair the USB device first, or select one saved device with --serial")
    for r in found:
        if r.get("kind") not in PAIRABLE or not isinstance(r.get("serial"), str):
            raise RuntimeError("Invalid pairing registry entry")
        address(r["adapter"])
        address(r["address"])
    return found


def bluetooth_input_nodes(kind, peer):
    found = []
    for event in Path("/sys/class/input").glob("event*"):
        d = event / "device"
        try:
            if (
                int((d / "id/bustype").read_text(), 16) == 5
                and int((d / "id/vendor").read_text(), 16) in (0x004C, 0x05AC)
                and int((d / "id/product").read_text(), 16) == MODELS[kind].product
                and (d / "uniq").read_text().strip().upper() == address(peer)
            ):
                found.append("/dev/input/" + event.name)
        except FileNotFoundError:
            continue
    return sorted(found)


def paired_device_status(bluez, adapter, record):
    state = bond_state(bluez.device(adapter, record["address"]))
    inputs = bluetooth_input_nodes(record["kind"], record["address"])
    usb = bool(nodes(record["kind"], 0, record["serial"]))
    return {
        "kind": record["kind"],
        "serial": record["serial"],
        "bluetooth_address": record["address"],
        "usb_connected": usb,
        "bluez": state,
        "bluetooth_input_nodes": inputs,
        "wireless_connection_verified": not usb and state["connected"] and bond_ready(state) and bool(inputs),
    }


def connect_devices(kind, serial=None, timeout=30, status_only=False):
    require_root()
    return connect_records(paired_records(kind, serial), timeout, status_only)


def connect_records(records, timeout, status_only=False):
    bluez = BlueZ()
    results = []
    for record in records:
        adapter = bluez.adapter(record["adapter"])
        deadline = time.monotonic() + timeout
        attempted = 0
        while True:
            result = paired_device_status(bluez, adapter, record)
            if status_only or result["wireless_connection_verified"] or time.monotonic() >= deadline:
                break
            if not result["usb_connected"] and not result["bluez"]["connected"]:
                attempted += 1
                try:
                    bluez.connect(adapter, record["address"], max(0.1, min(8, deadline - time.monotonic())))
                except BusError:
                    pass  # Device may still be switching transports. Retry until the deadline.
            time.sleep(min(0.5, max(0, deadline - time.monotonic())))
        result["connect_attempts"] = attempted
        results.append(result)
    return {
        "devices": results,
        "all_wireless_verified": all(r["wireless_connection_verified"] for r in results),
    }
