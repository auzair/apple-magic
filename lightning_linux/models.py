"""Explicit USB profiles. Discovery alone never authorizes a feature report."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

APPLE_VENDOR = 0x05AC


@dataclass(frozen=True)
class Model:
    kind: str
    product: int
    label: str
    pairing: str = "none"
    rename: bool = False
    # Each entry is (report ID, USB interface, total length including the ID).
    features: tuple = ()
    haptics: bool = False

    @property
    def usb_id(self):
        return f"{APPLE_VENDOR:04x}:{self.product:04x}"

    def report(self, rid: int) -> Optional[tuple]:
        return next(((interface, size) for code, interface, size in self.features if code == rid), None)

    def describe(self):
        commands = ["info"]
        if self.pairing != "none":
            commands.extend(("setup", "pair", "connect", "pair-status"))
        if self.rename:
            commands.append("name")
        if self.haptics:
            commands.append("haptics")
        if self.features:
            commands.append("feature")
        return {
            "kind": self.kind,
            "model": self.label,
            "usb_id": self.usb_id,
            "pairing": self.pairing,
            "commands": commands,
            "reports": [hex(code) for code, _, _ in self.features],
        }


IDENTITY = ((0x34, 0, 77),)
NAMED = IDENTITY + ((0x37, 0, 66),)
PROFILES = (
    Model(
        "keyboard", 0x0267, "Magic Keyboard A1644", "standard", rename=True, features=NAMED + ((0x09, 1, 4),)
    ),
    Model(
        "trackpad",
        0x0265,
        "Magic Trackpad 2",
        "standard",
        rename=True,
        features=NAMED + ((0x21, 2, 2), (0x22, 2, 14), (0x23, 2, 14)),
        haptics=True,
    ),
    Model("mouse", 0x0269, "Magic Mouse 2", "experimental", features=IDENTITY),
    Model(
        "keyboard-numpad",
        0x026C,
        "Magic Keyboard with Numeric Keypad A1843",
        "experimental",
        features=IDENTITY,
    ),
    Model("keyboard-2021", 0x029C, "Magic Keyboard (2021)", "experimental", features=IDENTITY),
    Model("keyboard-touch", 0x029A, "Magic Keyboard with Touch ID (2021)", "experimental", features=IDENTITY),
    Model(
        "keyboard-touch-numpad",
        0x029F,
        "Magic Keyboard with Touch ID and Numeric Keypad (2021)",
        "experimental",
        features=IDENTITY,
    ),
    Model("airpods-max", 0x1109, "AirPods Max A2096"),
    Model("airpods-case", 0x1393, "AirPods charging case"),
)
MODELS = {p.kind: p for p in PROFILES}
BY_PRODUCT = {p.product: p for p in PROFILES}
PAIRABLE = tuple(p.kind for p in PROFILES if p.pairing != "none")
DEFAULT_PAIRING = tuple(p.kind for p in PROFILES if p.pairing == "standard")


def catalog():
    return [p.describe() for p in PROFILES]
