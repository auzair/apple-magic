"""Enrich USB inventory with model-specific information where available."""

from .hid import Feature, name_text
from .models import MODELS
from .usb import discover


def information(serial=None, kind=None):
    rows = discover(serial=serial, kind=kind)
    for row in rows:
        model = MODELS[row["kind"]]
        # Only read experimental reports when explicitly requested by model.
        if not model.report(0x34) or (model.pairing == "experimental" and not kind):
            continue
        if not row["serial"]:
            row["identity_error"] = "No USB serial. Cannot select the HID interface safely."
            continue
        try:
            with Feature(model.kind, 0, row["serial"]) as dev:
                identity = dev.get(0x34, 77)
                row.update(
                    path=dev.device["path"],
                    interface=0,
                    name=name_text(identity[13:77]),
                    bluetooth_address=identity[4:10].hex(":").upper(),
                    bluetooth_version_raw=identity[2:4].hex(),
                )
        except (OSError, RuntimeError) as error:
            # Keep the rest of the inventory useful when one device is inaccessible.
            row["identity_error"] = str(error)
    return rows
