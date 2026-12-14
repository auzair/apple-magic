"""AirPods over an existing BlueZ audio bond. See docs/airpods.md for references."""

import re
import select
import time

from .bluez import BlueZ, address
from .l2cap import channel

HEADER = bytes.fromhex("04000400")
HANDSHAKE = bytes.fromhex("00000400010002000000000000000000")
SUBSCRIBE = HEADER + bytes.fromhex("0f00ffffffff")
MODES = {"off": 1, "anc": 2, "transparency": 3, "adaptive": 4}
COMPONENTS = {1: "headset", 2: "right", 4: "left", 8: "case"}
STATES = {1: "charging", 2: "discharging", 4: "disconnected"}
WEAR = {0: "in-ear", 1: "out-of-ear", 2: "in-case"}
AUDIO_SINK = "0000110b-0000-1000-8000-00805f9b34fb"


def candidates(bluez, adapter, peer=None):
    """Only paired audio devices on the selected adapter. Allow renamed buds by address."""
    target = address(peer) if peer else None
    results = []
    for path, interfaces in bluez.objects().items():
        props = interfaces.get("org.bluez.Device1", {})
        if not path.startswith(adapter["path"] + "/dev_") or not props.get("Paired"):
            continue
        if props.get("Blocked") or not props.get("Bonded", True):
            continue
        if AUDIO_SINK not in [uuid.lower() for uuid in props.get("UUIDs", [])]:
            continue
        mac = address(props["Address"])
        names = [props.get(k, "") for k in ("Name", "Alias")]
        if target:
            if mac != target:
                continue
        elif not any("airpods" in name.lower() for name in names):
            continue
        item = {"address": mac, "name": names[1] or names[0], "connected": bool(props.get("Connected"))}
        level = interfaces.get("org.bluez.Battery1", {}).get("Percentage")
        if isinstance(level, int) and 0 <= level <= 100:
            item["bluez_battery"] = level
        results.append(item)
    return sorted(results, key=lambda d: d["address"])


def parse_notification(packet, result):
    """Decode recognized fields only. Do not record raw frames, names or serial numbers."""
    if not packet.startswith(HEADER) or len(packet) < 6:
        return
    opcode = int.from_bytes(packet[4:6], "little")
    data = packet[6:]
    if opcode == 4 and data and 1 <= data[0] <= 3 and len(data) == 1 + data[0] * 5:
        readings = {}
        for start in range(1, len(data), 5):
            component, tag, percent, state, end = data[start : start + 5]
            name = COMPONENTS.get(component)
            if not name or name in readings or tag != 1 or end != 1 or state not in STATES:
                return
            if percent > 100 and state != 4:
                return
            readings[name] = {"percent": None if state == 4 else percent, "state": STATES[state]}
        result.setdefault("battery", {}).update(readings)
    elif opcode == 6 and len(data) == 2 and all(value in WEAR for value in data):
        result["wear"] = [WEAR[value] for value in data]
    elif opcode == 9 and len(data) == 5 and data[0] == 0x0D and data[2:] == bytes(3):
        for mode, value in MODES.items():
            if data[1] == value:
                result["mode"] = mode
    elif opcode == 0x1D and len(data) > 5:
        fields = data[5:].split(b"\0")
        if len(fields) >= 5 and fields[2] == b"Apple Inc." and re.fullmatch(rb"A[0-9]{4}", fields[1]):
            result["model"] = fields[1].decode("ascii")
            if re.fullmatch(rb"[A-Za-z0-9.\-]{1,48}", fields[4]):
                result["firmware"] = fields[4].decode("ascii")


def send(sock, packet):
    if sock.send(packet) != len(packet):
        raise RuntimeError("Short AirPods message. Reconnect the headphones and retry.")


def receive(sock, seconds, result, target=None):
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([sock], [], [], remaining)[0]:
            return
        data = sock.recv(4096)
        if not data:
            raise ConnectionError("AirPods closed the connection")
        parse_notification(data, result)
        if target and result.get("mode") == target:
            return


def session(sock, mode=None):
    result = {}
    send(sock, HANDSHAKE)
    receive(sock, 1, result)
    send(sock, SUBSCRIBE)
    receive(sock, 2, result)
    if mode is None:
        if not result:
            raise RuntimeError("No AirPods notifications. Close other AirPods utilities and reconnect.")
        return result
    if mode not in MODES or "mode" not in result:
        raise RuntimeError("No compatible listening mode reported. No change sent.")
    current = result["mode"]
    result["changed"] = False
    if current != mode:
        send(sock, HEADER + bytes((9, 0, 0x0D, MODES[mode], 0, 0, 0)))
        receive(sock, 3, result, target=mode)
        if result.get("mode") != mode:
            raise RuntimeError("Mode change unconfirmed. Run airpods status to check the current mode.")
        result.update(changed=True, previous_mode=current)
    return result


def inspect(adapter, peer, mode=None):
    with channel(adapter["address"], peer) as sock:
        return session(sock, mode)


def airpods(action, selector=None, peer=None, mode=None):
    if action not in ("list", "connect", "status", "mode") or (action == "mode") != (mode is not None):
        raise ValueError("Choose airpods mode to change the listening mode.")
    bluez = BlueZ()
    adapter = bluez.adapter(selector)
    devices = candidates(bluez, adapter, peer)
    if action == "list":
        return {"devices": devices}
    if action != "connect":
        devices = [d for d in devices if d["connected"]]
    if not devices:
        raise RuntimeError(
            "Pair and connect AirPods in Linux Bluetooth settings. For renamed AirPods use --address MAC."
        )
    if len(devices) != 1:
        raise RuntimeError("Multiple AirPods found. Run airpods list and select one with --address MAC.")
    device = devices[0]
    mac = device["address"]
    if action == "connect":
        if not device["connected"]:
            bluez.connect(adapter, mac, 10)
            if not (bluez.device(adapter, mac) or {}).get("Connected"):
                raise RuntimeError("BlueZ did not confirm the AirPods connection.")
        return {"connected": True}
    try:
        return inspect(adapter, mac, mode)
    except OSError as error:
        if mode is None and "bluez_battery" in device:
            return {"bluez_battery": device["bluez_battery"], "source": "BlueZ only"}
        raise RuntimeError(
            f"AirPods session failed ({error.strerror or type(error).__name__}). "
            "Check the connection and close other AirPods utilities."
        ) from None
