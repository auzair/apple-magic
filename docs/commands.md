# Command guide

The examples use `lightning-linux` on your PATH. Use `./lightning-linux` for the downloaded executable or extracted bundle.

[Downloads and installation](portable.md) · [Supported devices](verification.md) · [AirPods controls](airpods.md)

## Discover accessories

- `lightning-linux models` shows all profiles and supported operations.
- `lightning-linux list` reads Linux USB information without opening HID devices. Add `--all-apple` to include unrecognized Apple USB products.
- `lightning-linux info` adds USB interface and battery details. The two standard models also return onboard identity when permitted. Use a specific selector such as `sudo lightning-linux info mouse` to request identity on experimental models.

## Requirements

- Linux and Python 3.9+ or the bundled interpreter. USB commands need permission to open `/dev/hidraw*`. Use sudo for pairing, wireless verification and device writes.
- Cable pairing uses BlueZ with `Device1.Bonded`, standard `/var/lib/bluetooth` storage and systemd’s `busctl` with JSON support. Importing a new or unloaded bond also needs `systemctl` and `bluetooth.service`.
- Keyboard settings require the `hid_apple` driver. Desktop trackpad settings need `busctl` and a running KDE Plasma/KWin session.

## Pairing and recovery

`sudo lightning-linux setup [MODEL]` previews the selected devices and waits for confirmation in a terminal. The default selects only the A1644 and Trackpad 2. Only **y** or **yes** proceeds. For automation, use the [manual sequence](#manual-pairing). Only `pair` and confirmed `setup` write pairing reports.

Use `--adapter hci0` or a Bluetooth address with `doctor`, `setup` or `pair`. Use `--serial SERIAL` with a device command, before or after the command name. With `setup` and `pair`, specify the kind when selecting a serial. To see which devices are attached, run `sudo lightning-linux info`.

## Manual pairing

With the devices powered on and connected by USB, inspect the plan first. The second command writes immediately without confirmation.

```sh
sudo lightning-linux pair all --check
sudo lightning-linux pair all
# Unplug the cables and leave the devices on.
sudo lightning-linux connect all
sudo lightning-linux pair-status all
```

`pair all` targets currently attached standard models. `connect all` checks every device previously saved by this tool. Guided `setup` verifies only the devices paired in that run.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Nothing appears in `info` | Switch the device on, try a data cable and [check the USB ID](verification.md). |
| Several adapters are powered | Run `lightning-linux doctor --adapter hci0`, then pass the same adapter to `setup`. |
| Several keyboards or trackpads are attached | Read the serial with `sudo lightning-linux info`, then use `sudo lightning-linux setup keyboard --serial SERIAL` or substitute `trackpad`. |
| A restart would interrupt Bluetooth | Disconnect other devices first. Use `--allow-bluetooth-restart` only if a temporary interruption is acceptable. |
| Wireless verification times out | Unplug USB, wake the device and retry `sudo lightning-linux connect all --timeout 60`. A Bluetooth connection alone is insufficient until Linux exposes a matching input device. |

## Keys and backups

`pair all --check` reads the plan without changing device or host state. Existing BlueZ keys are reused. For a new bond the tool generates a random 16-byte key. It reads the accessory address from report `0x34` and writes the host address and key through report `0x35`. Importing bonds stops Bluetooth, updates the selected BlueZ records, then starts Bluetooth. Existing loaded bonds normally need no restart. The tool refuses to interrupt active connections without `--allow-bluetooth-restart`. BlueZ’s `CablePairing` flag stays false to preserve encryption enforcement.

Some devices return zeroes instead of the key. In JSON, `host_match_key_hidden` means only the host address was confirmed. A wireless connection verifies that the key works. `connect` and `setup` wait up to 30 seconds per device by default. Change this with `--timeout 1` through `--timeout 120`. `pair-status` only reads state.

**Keep recovery files private.** Files under `/var/lib/apple-magic/pairing-backups/` contain keys, previous USB reports and original BlueZ records. On failure the tool attempts to restore host and device state. A hidden key belonging to another host may be unavailable locally. In that case you may need to pair again on the previous host. A wireless timeout after successful cable pairing keeps the new bond so you can retry `connect`.

## Device settings

```sh
sudo lightning-linux name keyboard "My Keyboard"
sudo lightning-linux name trackpad "My Trackpad"
sudo lightning-linux haptics
sudo lightning-linux haptics medium
```

Names accept 1–63 UTF-8 bytes without control characters. Bluetooth menus may cache a previous name or use a local alias. Name changes compare the returned pairing report before and after the write. That comparison cannot verify hidden key bytes.

The `low` and `medium` feedback profiles passed hardware readback tests. The `high`, `silent-low` and `off` profiles are experimental. They change click feedback only. Device writes save backups under `/var/lib/apple-magic/backups/`, verify readback and attempt restoration on failure.

## Host settings

```sh
lightning-linux settings keyboard
sudo lightning-linux settings keyboard fnmode 2
sudo lightning-linux settings keyboard fnmode 3

# Run these as the desktop user, without sudo.
lightning-linux settings trackpad
lightning-linux settings trackpad tapToClick true
lightning-linux settings trackpad naturalScroll true
lightning-linux settings trackpad pointerAcceleration 0.25
lightning-linux settings trackpad scrollFactor 1.0
```

Keyboard settings affect all keyboards handled by the driver for this session. Fn mode 2 prefers ordinary F1–F12 keys. Mode 3 restores automatic behavior. KDE preferences apply through KWin. Neither command changes onboard settings.

## Diagnostics and scripts

```sh
sudo lightning-linux info --json
sudo lightning-linux feature keyboard 0x34
sudo lightning-linux feature keyboard 0x37
sudo lightning-linux feature trackpad 0x22
sudo lightning-linux feature trackpad 0x23
```

`feature` accepts only known non-secret reports. HID interfaces are discovered through sysfs. Review output for identifiers before sharing.

Use `--json` for full details or `--text` for a summary. Setup prompts go to stderr. Exit status 0 indicates success, including a declined setup (`"cancelled": true`), and 1 indicates a failed host check or operation. Invalid arguments and incomplete wireless verification from `setup` or `connect` return 2. For `pair-status`, inspect `all_wireless_verified` in the JSON.
