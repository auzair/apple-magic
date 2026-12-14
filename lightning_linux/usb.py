"""Linux USB discovery via sysfs. No HID reports, USB writes or BlueZ calls."""

from pathlib import Path

from .models import APPLE_VENDOR, BY_PRODUCT, MODELS

USB_ROOT = Path("/sys/bus/usb/devices")
HID_ROOT = Path("/sys/class/hidraw")
POWER_ROOT = Path("/sys/class/power_supply")


def attr(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def nodes(kind, interface, serial=None):
    """Match both the USB parent and HID identity. Never guess a hidraw index."""
    model = MODELS[kind]
    if not model.features:
        return []
    result = []
    for raw in sorted(HID_ROOT.glob("hidraw*")):
        hid = (raw / "device").resolve()
        fields = dict(line.split("=", 1) for line in attr(hid / "uevent").splitlines() if "=" in line)
        if fields.get("HID_ID", "").upper() != f"0003:{APPLE_VENDOR:08X}:{model.product:08X}":
            continue
        uid = fields.get("HID_UNIQ")
        if not uid or (serial is not None and uid != serial):
            continue
        iface = next((p for p in hid.parents if (p / "bInterfaceNumber").is_file()), None)
        if not iface or attr(iface / "bInterfaceNumber").lower() != f"{interface:02x}":
            continue
        usb = iface.parent
        if (attr(usb / "idVendor") + ":" + attr(usb / "idProduct")).lower() != model.usb_id:
            continue
        result.append(
            {
                "kind": kind,
                "path": "/dev/" + raw.name,
                "serial": uid,
                "interface": interface,
                "usb_id": model.usb_id,
                "usb_release": attr(usb / "bcdDevice"),
                "sys_device": str(hid),
            }
        )
    return result


def battery(usb):
    # A substring of a serial can refer to an entirely different device.
    for supply in sorted(POWER_ROOT.glob("*")):
        if usb in supply.resolve().parents or usb in (supply / "device").resolve().parents:
            values = {k: attr(supply / k) for k in ("capacity", "status")}
            return {key: value for key, value in values.items() if value}
    return {}


def interfaces(usb):
    result = []
    for iface in sorted(usb.glob(usb.name + ":*")):
        number = attr(iface / "bInterfaceNumber")
        if not number:
            continue
        driver = iface / "driver"
        result.append(
            {
                "number": number,
                "class": attr(iface / "bInterfaceClass"),
                "driver": driver.resolve().name if driver.is_symlink() else None,
            }
        )
    return result


def discover(serial=None, include_unknown=False, kind=None):
    """One row per physical USB device, including devices with no hidraw driver."""
    result = []
    for entry in sorted(USB_ROOT.glob("*")):
        if ":" in entry.name or attr(entry / "idVendor").lower() != f"{APPLE_VENDOR:04x}":
            continue
        try:
            pid = int(attr(entry / "idProduct"), 16)
        except ValueError:
            continue
        profile = BY_PRODUCT.get(pid)
        if not profile and not include_unknown:
            continue
        if kind and (not profile or kind != profile.kind):
            continue
        usb = entry.resolve()
        uid = attr(usb / "serial")
        if serial is not None and serial != uid:
            continue
        row = (
            profile.describe()
            if profile
            else {
                "kind": "unknown",
                "model": "Unrecognized Apple USB device",
                "usb_id": f"{APPLE_VENDOR:04x}:{pid:04x}",
                "pairing": "none",
                "commands": [],
                "reports": [],
            }
        )
        row.update(
            usb_release=attr(usb / "bcdDevice"),
            serial=uid or None,
            port=entry.name,
            interfaces=interfaces(usb),
            usb_speed_mbps=attr(usb / "speed"),
        )
        power = battery(usb)
        if power:
            row["battery"] = power
        result.append(row)
    return result
