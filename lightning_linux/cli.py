"""Command line and interactive setup."""

import argparse
import json
import os
import platform
import shutil
import sys

from . import VERSION, pairing, storage
from .accessories import information
from .airpods import MODES, airpods
from .bluez import BlueZ
from .hid import HAPTICS, Feature, haptics, rename
from .invocation import sudo_command
from .models import DEFAULT_PAIRING, MODELS, PAIRABLE, catalog
from .output import display_lines, pairing_lines, text_lines
from .settings import settings
from .usb import discover


def doctor(selector=None):
    devices = discover()
    counts = {kind: sum(d["kind"] == kind for d in devices) for kind in MODELS}
    result = {
        "version": VERSION,
        "platform": sys.platform,
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "running_as_root": os.geteuid() == 0,
        "busctl_available": bool(shutil.which("busctl")),
        "systemctl_available": bool(shutil.which("systemctl")),
        "bluez_storage_exists": storage.BLUEZ_ROOT.is_dir(),
        "usb_devices": counts,
        "bluetooth_adapter_available": False,
    }
    issues = []
    if sys.platform != "linux":
        issues.append("Run lightning-linux on Linux. This host runs " + platform.system() + ".")
    elif not result["busctl_available"]:
        issues.append("Install systemd’s busctl with JSON support.")
    else:
        try:
            adapter = BlueZ().adapter(selector)
            result["bluetooth_adapter_available"] = True
            result["adapter"] = adapter["address"]
        except RuntimeError as error:
            result["bluetooth_error"] = str(error)
            issues.append(str(error))
        if not result["bluez_storage_exists"]:
            issues.append("Check that BlueZ is running and /var/lib/bluetooth is accessible.")
        if not result["systemctl_available"]:
            issues.append("Install systemctl for Bluetooth bond imports.")
    result["host_ready"] = not issues
    result["issues"] = issues
    if issues:
        result["next_step"] = "Resolve the host checks above and run doctor again."
    elif not any(counts.values()):
        result["next_step"] = "Switch on a supported device and connect a Lightning data cable."
    elif not any(counts[k] for k in PAIRABLE):
        result["next_step"] = "USB inspection only. Run info or use airpods status over Bluetooth."
    elif max(counts[k] for k in PAIRABLE) > 1:
        result["next_step"] = f"Run {sudo_command('info')}, then use setup with a device and --serial SERIAL."
    else:
        command = ["setup"]
        if not any(counts[k] for k in DEFAULT_PAIRING):
            command.append(next(k for k in PAIRABLE if counts[k]))
        if selector:
            command.extend(["--adapter", selector])
        result["next_step"] = "Run " + sudo_command(*command) + " to preview pairing."
    return result


def confirm_pairing(summary):
    display_lines(pairing_lines(summary), sys.stderr)
    print(
        "Pair with this computer? This can replace an existing pairing. [y/N] ",
        file=sys.stderr,
        end="",
        flush=True,
    )
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def setup(args):
    if not sys.stdin.isatty():
        raise RuntimeError(
            "Setup needs an interactive terminal. Use pair all --check, pair all and connect all for scripts."
        )
    paired = pairing.pair_devices(
        args.device,
        args.serial,
        args.adapter,
        allow_bluetooth_restart=args.allow_bluetooth_restart,
        confirm=confirm_pairing,
    )
    if paired.get("cancelled"):
        return paired
    print(f"Cable pairing complete. Private recovery file  {paired['backup']}", file=sys.stderr)
    print(
        f"Unplug the Lightning cables now. Leave power on. Checking wireless input "
        f"for up to {args.timeout} seconds per device…",
        file=sys.stderr,
        flush=True,
    )
    # A saved registry can include older, unrelated devices, even of the same kind.
    records = [
        {
            "kind": d["kind"],
            "serial": d["serial"],
            "adapter": paired["adapter"],
            "address": d["bluetooth_address"],
        }
        for d in paired["devices"]
    ]
    result = pairing.connect_records(records, args.timeout)
    result["pairing"] = paired
    return result


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    fmt = common.add_mutually_exclusive_group()
    for option, help_text in (
        ("json", "print JSON (default when piped)"),
        ("text", "print a readable summary (default in a terminal)"),
    ):
        fmt.add_argument(
            "--" + option,
            dest="format",
            action="store_const",
            const=option,
            default=argparse.SUPPRESS,
            help=help_text,
        )
    selection = argparse.ArgumentParser(add_help=False, parents=[common])
    selection.add_argument("--serial", default=argparse.SUPPRESS, help="select one device by serial number")
    parser = argparse.ArgumentParser(
        prog="lightning-linux",
        description="Lightning for Linux • USB accessories and AirPods over Bluetooth",
        parents=[selection],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Getting started\n  lightning-linux list\n  lightning-linux doctor\n  sudo lightning-linux info\n  sudo lightning-linux setup\n"
        "\nUse lightning-linux COMMAND --help for options.",
    )
    parser.add_argument("--version", action="version", version="lightning-linux " + VERSION)
    sub = parser.add_subparsers(dest="command", title="commands", metavar="COMMAND")

    def command(name, description, **kwargs):
        options = common if name in ("doctor", "settings", "models", "airpods") else selection
        return sub.add_parser(name, help=description, description=description, parents=[options], **kwargs)

    def adapter(p):
        p.add_argument("--adapter", help="select a powered Bluetooth adapter by hciN or address")

    def device(p, optional=False):
        options = {"nargs": "?", "default": "all", "help": "default: all"} if optional else {}
        p.add_argument("device", choices=[*PAIRABLE, "all"], **options)

    def timeout(p):
        p.add_argument(
            "--timeout",
            type=int,
            default=30,
            help="seconds per device for wireless verification (1–120, default 30)",
        )

    adapter(command("doctor", "Check Linux, Bluetooth and Lightning USB availability"))
    command("models", "Show known USB models and supported commands")
    p = command("list", "List attached accessories without opening HID devices")
    p.add_argument("--all-apple", action="store_true", help="also show unknown Apple USB devices")
    p = command("info", "Inspect USB accessories and available battery readings")
    p.add_argument("device", choices=MODELS, nargs="?")
    p = command(
        "airpods",
        "Inspect or control paired AirPods over Bluetooth",
        epilog="Examples: airpods status, airpods mode anc, airpods connect --address MAC",
    )
    p.add_argument("action", choices=("list", "connect", "status", "mode"), nargs="?", default="status")
    p.add_argument("mode", choices=MODES, nargs="?")
    p.add_argument("--address", help="select a paired AirPods Bluetooth address, including renamed devices")
    adapter(p)
    for name, description in [
        ("setup", "Preview, confirm, pair and verify wireless input (sudo)"),
        ("pair", "Write pairing credentials over Lightning USB (sudo)"),
    ]:
        p = command(
            name,
            description,
            epilog="All selects keyboard and trackpad only. Select experimental models by name.",
        )
        device(p, optional=name == "setup")
        adapter(p)
        if name == "setup":
            timeout(p)
        else:
            p.add_argument(
                "--experimental", action="store_true", help="allow writes to a named experimental model"
            )
            p.add_argument("--check", action="store_true", help="preview pairing without writing anything")
        p.add_argument(
            "--allow-bluetooth-restart",
            action="store_true",
            help="allow a necessary service restart to interrupt connected Bluetooth devices",
        )
    p = command("connect", "Connect saved devices after unplugging USB and verify wireless input (sudo)")
    device(p)
    timeout(p)
    device(command("pair-status", "Check saved devices without connecting (sudo)"), optional=True)
    p = command("name", "Set and verify the onboard device name (sudo)")
    p.add_argument("device", choices=[k for k, m in MODELS.items() if m.rename])
    p.add_argument("new_name", help="1–63 UTF-8 bytes")
    p = command("haptics", "Read trackpad feedback or set a profile (sudo)")
    p.add_argument("profile", nargs="?", choices=HAPTICS)
    p = command(
        "settings",
        "Read or set Linux/KDE preferences (sudo only for keyboard writes)",
        epilog="Omit key and value to list current settings. Examples: keyboard fnmode 2, trackpad tapToClick true",
    )
    p.add_argument("device", choices=("keyboard", "trackpad"))
    p.add_argument("key", nargs="?")
    p.add_argument("value", nargs="?")
    p = command("feature", "Read a known non-secret HID feature report (sudo)")
    p.add_argument("device", choices=[k for k, m in MODELS.items() if m.features])
    p.add_argument("report", type=lambda s: int(s, 0), help="report ID, e.g. 0x34")
    return parser


def run(args):
    if args.command == "doctor":
        return doctor(args.adapter)
    if args.command == "models":
        return catalog()
    if args.command == "list":
        return discover(args.serial, args.all_apple)
    if args.command == "airpods":
        return airpods(args.action, args.adapter, args.address, args.mode)
    if args.command == "info":
        return information(args.serial, args.device)
    if args.command == "name":
        return rename(args.device, args.new_name, args.serial)
    if args.command == "haptics":
        return haptics(args.profile, args.serial)
    if args.command == "feature":
        layout = MODELS[args.device].report(args.report)
        if layout is None:
            raise ValueError("Report is not in the non-secret read allowlist")
        interface, length = layout
        with Feature(args.device, interface, args.serial) as dev:
            value = dev.get(args.report, length)
        return {"report": hex(args.report), "length": len(value), "hex": value.hex(" ")}
    if args.command == "settings":
        if (args.key is None) != (args.value is None):
            raise ValueError("Supply both setting name and value, or neither")
        return settings(args.device, args.key, args.value)
    if args.command == "setup":
        return setup(args)
    if args.command == "pair":
        return pairing.pair_devices(
            args.device,
            args.serial,
            args.adapter,
            args.check,
            args.allow_bluetooth_restart,
            experimental=args.experimental,
        )
    return pairing.connect_devices(
        args.device, args.serial, getattr(args, "timeout", 30), args.command == "pair-status"
    )


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    args.serial = getattr(args, "serial", None)
    if args.serial is not None and (
        not args.serial.strip() or args.command in ("doctor", "settings", "models", "airpods")
    ):
        parser.error("--serial requires a nonempty serial and a device command")
    if hasattr(args, "timeout") and not 1 <= args.timeout <= 120:
        parser.error("--timeout must be between 1 and 120 seconds")
    if args.command == "airpods" and (args.action == "mode") != bool(args.mode):
        parser.error("Use airpods mode with off, anc, transparency or adaptive.")
    result = run(args)
    if getattr(args, "format", "text" if sys.stdout.isatty() else "json") == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        display_lines(text_lines(args.command, result), sys.stdout)
    if args.command == "doctor" and not result["host_ready"]:
        return 1
    if args.command in ("connect", "setup") and result.get("all_wireless_verified") is False:
        return 2
    return 0


def entrypoint():
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as error:
        display_lines([f"lightning-linux: {error}"], sys.stderr)
        sys.exit(1)
