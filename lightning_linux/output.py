"""Terminal presentation. Keep structured command results independent of formatting."""

import json

from . import VERSION
from .bluez import bond_ready
from .invocation import connect_command


def pairing_lines(result):
    yield "Bluetooth adapter  " + result["adapter"]
    for device in result["devices"]:
        if device.get("experimental"):
            yield "  Experimental pairing. This model has not been tested on hardware."
        source = "reuse existing key" if device["key_source"] == "existing_bluez_key" else "create new key"
        yield f"  {device['kind'].capitalize()}  {device['serial']}  ({source})"
        if not device["previous_pairing_restorable"]:
            yield "  Warning! The previous pairing key is hidden and cannot be restored."
        if device.get("usb_readback") == "host_match_key_hidden":
            yield "  USB host verified. The device hides its key, so verify over Bluetooth."
        elif device.get("usb_readback") == "full_key_match":
            yield "  USB host and key verified."
    if result["bluetooth_restart_required"]:
        yield "Bluetooth service restart required."
        if result["bluetooth_connections_at_risk"]:
            count = result["bluetooth_connections_at_risk"]
            yield f"  This interrupts {count} active connection{'s' if count != 1 else ''}."
            if result.get("check_only"):
                yield "  Disconnect them first or explicitly allow interruption with --allow-bluetooth-restart."
    else:
        yield "No Bluetooth service restart required."


def connection_message(device):
    if device["wireless_connection_verified"]:
        return "Wireless input verified"
    if device["usb_connected"]:
        return "Unplug the Lightning cable and leave the device switched on."
    if not bond_ready(device["bluez"]):
        return "Bluetooth bond unavailable or untrusted. Check the adapter and run setup over USB."
    if not device["bluez"]["connected"]:
        return "Disconnected. Wake the device and retry connect."
    return "Connected, waiting for a Bluetooth input device. Retry connect."


def text_lines(command, result):
    if command == "doctor":
        yield f"lightning-linux {VERSION}   {result['platform']} {result['architecture']}   Python {result['python']}"
        if result["host_ready"]:
            yield "Host ready. Bluetooth adapter " + result["adapter"]
        for issue in result["issues"]:
            yield "Check  " + issue
        yield "USB  " + (
            ", ".join(f"{k} {v}" for k, v in result["usb_devices"].items() if v) or "none detected"
        )
        yield result["next_step"]
    elif command == "airpods":
        yield from airpods_lines(result)
    elif command in ("models", "list", "info"):
        if not result:
            yield "No matching accessories. Check power, the USB data cable and any serial filter."
        for item in result:
            yield f"{item['kind']:<23} {item['model']}  {item['usb_id']}"
            if command == "models":
                yield f"  Pairing: {item['pairing']}  Commands: " + ", ".join(item["commands"])
                continue
            if item["pairing"] == "none":
                yield "  USB inspection only"
            elif item["pairing"] == "experimental":
                yield f"  Experimental. Preview with sudo lightning-linux pair {item['kind']} --check"
            else:
                yield f"  Pair with sudo lightning-linux setup {item['kind']}"
            yield f"  USB port {item['port']}  Serial {item['serial'] or 'unavailable'}"
            if "name" in item:
                yield f"  {item['name']}  Bluetooth {item['bluetooth_address']}"
            if "identity_error" in item:
                yield "  " + item["identity_error"]
            if "battery" in item:
                power = item["battery"]
                charge = power.get("capacity")
                yield "  Battery " + (charge + "% " if charge else "") + power.get("status", "")
            if command == "info":
                yield f"  USB release {item['usb_release']}  Speed {item['usb_speed_mbps'] or '?'} Mbps"
                for iface in item["interfaces"]:
                    yield f"  Interface {iface['number']}  Class {iface['class']}  {iface['driver'] or 'unbound'}"
    elif command == "pair":
        if result.get("check_only"):
            yield "Pairing preview. No changes made."
        else:
            yield "Cable pairing complete."
        yield from pairing_lines(result)
        if "backup" in result:
            yield "Private recovery file  " + result["backup"]
            yield result["next_step"]
    elif command in ("setup", "connect", "pair-status"):
        if result.get("cancelled"):
            yield "Cancelled. No pairing changes made."
            return
        for item in result["devices"]:
            yield f"{item['kind'].capitalize()}  {item['serial']}  {connection_message(item)}"
            if not item["wireless_connection_verified"] and bond_ready(item["bluez"]):
                yield "  " + connect_command(item)
    elif command == "settings":
        yield result["scope"]
        if "settings" in result:
            for key, value in result["settings"].items():
                yield f"  {key:<25} {json.dumps(value)}"
        else:
            yield f"{result['setting']}  {result['before']} -> {result['after']} (verified)"
    elif command == "feature":
        yield f"{result['report']}  {result['length']} bytes  {result['hex']}"
    elif command in ("name", "haptics"):
        key = "name" if command == "name" else "profile"
        if result.get("device_readback_verified"):
            yield f"{key.capitalize()}  {result['old_' + key]} -> {result[key]} (verified)"
            yield "Backup  " + result["backup"]
        else:
            yield f"{key.capitalize()}  {result[key]} (unchanged)"
        if "host_click_mode" in result:
            yield f"Host click mode  {result['host_click_mode']}"
        if "note" in result:
            yield result["note"]


def display_lines(lines, stream):
    # Device names and serials come from USB. Keep terminal control codes inert.
    for line in lines:
        print("".join(c if c.isprintable() else ascii(c)[1:-1] for c in line), file=stream)


def airpods_lines(result):
    if "devices" in result:
        if not result["devices"]:
            yield "No paired AirPods found. Use Linux Bluetooth settings or --address MAC for renamed devices."
        for item in result["devices"]:
            state = "connected" if item["connected"] else "disconnected"
            yield f"{item['name']}  {item['address']}  {state}"
        return
    if result.get("connected"):
        yield "AirPods connected."
        return
    if "model" in result:
        yield f"AirPods  {result['model']}  {result.get('firmware', '')}".rstrip()
    if "bluez_battery" in result:
        yield f"Battery  {result['bluez_battery']}% (BlueZ only)"
    for part, battery in result.get("battery", {}).items():
        percent = battery["percent"]
        level = "" if percent is None else f"{percent}% "
        yield f"{part.capitalize()}  {level}{battery['state']}"
    if "mode" in result:
        yield "Listening mode  " + result["mode"]
    if "wear" in result:
        yield "Wear state  " + ", ".join(result["wear"])
