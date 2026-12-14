"""Host preferences, independent of cable pairing."""

import math
import os
from pathlib import Path

from .bluez import busctl

KEYBOARD_SETTINGS = {
    "fnmode": {0, 1, 2, 3, 4},
    "iso_layout": {-1, 0, 1},
    "swap_opt_cmd": {0, 1, 2},
    "swap_ctrl_cmd": {0, 1},
    "swap_fn_leftctrl": {0, 1},
}
TRACKPAD_SETTINGS = {
    "tapToClick": ("bool", None),
    "tapAndDrag": ("bool", None),
    "tapDragLock": ("bool", None),
    "naturalScroll": ("bool", "supportsNaturalScroll"),
    "leftHanded": ("bool", "supportsLeftHanded"),
    "pointerAcceleration": ("float", "supportsPointerAcceleration"),
    "scrollFactor": ("float", None),
    "clickMethodClickfinger": ("bool", "supportsClickMethodClickfinger"),
    "clickMethodAreas": ("bool", "supportsClickMethodAreas"),
    "scrollTwoFinger": ("bool", "supportsScrollTwoFinger"),
    "scrollEdge": ("bool", "supportsScrollEdge"),
}


def trackpad_settings(key, value):
    if os.geteuid() == 0:
        raise RuntimeError("Run trackpad desktop settings as your desktop user, without sudo")
    iface = "org.kde.KWin.InputDevice"
    root = "/org/kde/KWin/InputDevice"
    found = []
    events = busctl("get-property", "org.kde.KWin", root, iface + "Manager", "devicesSysNames", user=True)
    for event in events:
        path = root + "/" + str(event)
        data = busctl(
            "call", "org.kde.KWin", path, "org.freedesktop.DBus.Properties", "GetAll", "s", iface, user=True
        )
        if (
            int(data.get("vendor", 0)) in (0x05AC, 0x004C)
            and int(data.get("product", 0)) == 0x0265
            and data.get("touchpad")
        ):
            found.append((path, data))
    if len(found) != 1:
        raise RuntimeError(f"Expected one active Magic Trackpad in KDE; found {len(found)}")
    path, data = found[0]
    if key is None:
        return {
            "scope": "KDE desktop preferences",
            "device": str(data["name"]),
            "settings": {
                k: bool(data[k]) if t[0] == "bool" else float(data[k])
                for k, t in TRACKPAD_SETTINGS.items()
                if k in data
            },
        }
    if key not in TRACKPAD_SETTINGS:
        raise ValueError(f"Unknown setting; choose from {list(TRACKPAD_SETTINGS)}")
    typ, support = TRACKPAD_SETTINGS[key]
    if key not in data or (support and not data.get(support)):
        raise RuntimeError(f"{key} is not supported on this input device")
    if typ == "bool":
        if value not in ("true", "false", "1", "0"):
            raise ValueError("Boolean settings accept true or false")
        target = value in ("true", "1")
    else:
        target = float(value)
        low, high = (-1, 1) if key == "pointerAcceleration" else (0.1, 10)
        if not math.isfinite(target) or not low <= target <= high:
            raise ValueError(f"{key} must be between {low} and {high}")
    old = data[key]

    def write_setting(v):
        signature = "b" if typ == "bool" else "d"
        text = ("true" if v else "false") if typ == "bool" else str(float(v))
        busctl("set-property", "org.kde.KWin", path, iface, key, signature, text, user=True)

    try:
        write_setting(target)
        actual = busctl("get-property", "org.kde.KWin", path, iface, key, user=True)
        if actual != target:
            raise RuntimeError("Desktop setting readback mismatch")
    except BaseException:
        write_setting(old)
        raise
    convert = bool if typ == "bool" else float
    return {
        "scope": "KDE desktop preferences",
        "setting": key,
        "before": convert(old),
        "after": convert(actual),
        "readback_verified": True,
    }


def settings(kind, key, value):
    if kind == "trackpad":
        return trackpad_settings(key, value)
    root = Path("/sys/module/hid_apple/parameters")
    if not root.is_dir():
        raise RuntimeError(
            "Linux hid_apple driver settings are unavailable. Connect the keyboard and check the driver."
        )
    if key is None:
        return {
            "scope": "Linux hid_apple driver; applies to all Apple keyboards",
            "settings": {k: int((root / k).read_text()) for k in KEYBOARD_SETTINGS if (root / k).exists()},
        }
    if key not in KEYBOARD_SETTINGS or int(value) not in KEYBOARD_SETTINGS[key]:
        raise ValueError(f"Allowed settings and values: {KEYBOARD_SETTINGS}")
    if not (root / key).exists():
        raise RuntimeError(f"{key} is unavailable on this hid_apple driver")
    old = (root / key).read_text().strip()
    try:
        (root / key).write_text(str(int(value)))
        if int((root / key).read_text()) != int(value):
            raise RuntimeError("Driver setting readback mismatch")
    except BaseException:
        (root / key).write_text(old)
        raise
    return {
        "scope": "Linux driver, runtime only; all Apple keyboards",
        "setting": key,
        "before": int(old),
        "after": int(value),
        "readback_verified": True,
    }
