# Command guide

The examples use `apple-magic` on your PATH. Use `./apple-magic` for the downloaded executable or extracted bundle.

## Install the script on Linux

These commands apply to the standalone script only. If you already have a copy in `/usr/local/bin`, check it before replacing it. For the portable bundle, [install the whole folder](portable.md#optional-persistent-installation).

```sh
sudo install -Dm 0755 apple-magic /usr/local/bin/apple-magic
apple-magic doctor
```

To remove this installed script, run `sudo rm /usr/local/bin/apple-magic`. Device settings, Bluetooth bonds and recovery files remain in place.

## Requirements

- Linux and Python 3.9+ or the bundled interpreter. USB commands need permission to open `/dev/hidraw*`. Use sudo for pairing, wireless verification and device writes.
- Cable pairing uses BlueZ with `Device1.Bonded`, standard `/var/lib/bluetooth` storage and systemd’s `busctl` with JSON support. Importing a new or unloaded bond also needs `systemctl` and `bluetooth.service`.
- Keyboard settings require the `hid_apple` driver. Desktop trackpad settings need `busctl` and a running KDE Plasma/KWin session.

## Pairing and recovery

`sudo apple-magic setup [keyboard|trackpad|all]` previews the selected devices and waits for confirmation in a terminal. The default is all supported USB devices. Only **y** or **yes** proceeds. For automation, use the [manual sequence](#manual-pairing). Only `pair` and confirmed `setup` write pairing reports.

Use `--adapter hci0` or a Bluetooth address with `doctor`, `setup` or `pair`. Use `--serial SERIAL` with a device command, before or after the command name. With `setup` and `pair`, specify the kind when selecting a serial. To see which devices are attached, run `sudo apple-magic info`.

## Manual pairing

With the devices powered on and connected by USB, inspect the plan first. The second command writes immediately without confirmation.

```sh
sudo apple-magic pair all --check
sudo apple-magic pair all
# Unplug the cables and leave the devices on.
sudo apple-magic connect all
sudo apple-magic pair-status all
```

`pair all` targets currently attached devices. `connect all` checks every device previously saved by this tool. Guided `setup` verifies only the devices paired in that run.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Nothing appears in `info` | Switch the device on, try a data cable and [check the USB ID](verification.md). |
| Several adapters are powered | Run `apple-magic doctor --adapter hci0`, then pass the same adapter to `setup`. |
| Several keyboards or trackpads are attached | Read the serial with `sudo apple-magic info`, then use `sudo apple-magic setup keyboard --serial SERIAL` or substitute `trackpad`. |
| A restart would interrupt Bluetooth | Disconnect other devices first. Use `--allow-bluetooth-restart` only if a temporary interruption is acceptable. |
| Wireless verification times out | Unplug USB, wake the device and retry `sudo apple-magic connect all --timeout 60`. A Bluetooth connection alone is insufficient until Linux exposes a matching input device. |

## Keys and backups

`pair all --check` reads the plan without changing device or host state. Existing BlueZ keys are reused. For a new bond the tool generates a random 16-byte key. It reads the accessory address from report `0x34` and writes the host address and key through report `0x35`. Importing bonds stops Bluetooth, updates the selected BlueZ records, then starts Bluetooth. Existing loaded bonds normally need no restart. The tool refuses to interrupt active connections without `--allow-bluetooth-restart`. BlueZ’s `CablePairing` flag stays false to preserve encryption enforcement.

Some devices return zeroes instead of the key. In JSON, `host_match_key_hidden` means only the host address was confirmed. A wireless connection verifies that the key works. `connect` and `setup` wait up to 30 seconds per device by default. Change this with `--timeout 1` through `--timeout 120`. `pair-status` only reads state.

**Keep recovery files private.** Files under `/var/lib/apple-magic/pairing-backups/` contain keys, previous USB reports and original BlueZ records. On failure the tool attempts to restore host and device state. A hidden key belonging to another host may be unavailable locally. In that case you may need to pair again on the previous host. A wireless timeout after successful cable pairing keeps the new bond so you can retry `connect`.

## Device settings

```sh
sudo apple-magic name keyboard "My Keyboard"
sudo apple-magic name trackpad "My Trackpad"
sudo apple-magic haptics
sudo apple-magic haptics medium
```

Names accept 1–63 UTF-8 bytes without control characters. Bluetooth menus may cache a previous name or use a local alias. Name changes compare the returned pairing report before and after the write. That comparison cannot verify hidden key bytes.

The `low` and `medium` feedback profiles passed hardware readback tests. The `high`, `silent-low` and `off` profiles are experimental. They change click feedback only. Device writes save backups under `/var/lib/apple-magic/backups/`, verify readback and attempt restoration on failure.

## Host settings

```sh
apple-magic settings keyboard
sudo apple-magic settings keyboard fnmode 2
sudo apple-magic settings keyboard fnmode 3

# Run these as the desktop user, without sudo.
apple-magic settings trackpad
apple-magic settings trackpad tapToClick true
apple-magic settings trackpad naturalScroll true
apple-magic settings trackpad pointerAcceleration 0.25
apple-magic settings trackpad scrollFactor 1.0
```

Keyboard settings affect all keyboards handled by the driver for this session. Fn mode 2 prefers ordinary F1–F12 keys. Mode 3 restores automatic behavior. KDE preferences apply through KWin. Neither command changes onboard settings.

## Diagnostics and scripts

```sh
sudo apple-magic info --json
sudo apple-magic feature keyboard 0x34
sudo apple-magic feature keyboard 0x37
sudo apple-magic feature trackpad 0x22
sudo apple-magic feature trackpad 0x23
```

`feature` accepts only known non-secret reports. HID interfaces are discovered through sysfs. Review output for identifiers before sharing.

Use `--json` for full details or `--text` for a summary. Setup prompts go to stderr. Exit status 0 indicates success, including a declined setup (`"cancelled": true`), and 1 indicates a failed host check or operation. Invalid arguments and incomplete wireless verification from `setup` or `connect` return 2. For `pair-status`, inspect `all_wireless_verified` in the JSON.
