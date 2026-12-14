# apple-magic

Pair a **Magic Keyboard A1644** or **Magic Trackpad 2** with Linux using a Lightning cable. Check battery levels, change the onboard name or adjust trackpad click feedback.

Supports USB IDs `05ac:0267` and `05ac:0265`. Uses the existing Linux drivers and Python 3.9+ with no extra Python packages. No background service or udev rules are installed.

## Get connected

Switch on one or both devices and plug them into the Linux computer with a Lightning **data** cable. Turn on Bluetooth. From this checkout, run

```sh
./apple-magic doctor
sudo ./apple-magic setup
```

1. Check the listed devices, Bluetooth adapter and any restart or recovery warnings. Press **Enter** to cancel or type **yes** to pair.
2. When prompted, unplug the Lightning cables and leave the devices on.
3. Wait for **Wireless input verified** for each device. If a device times out, wake it and retry `sudo ./apple-magic connect keyboard` or `sudo ./apple-magic connect trackpad`.

Pairing can replace an accessory’s previous pairing. A hidden key from another computer may be impossible to recover. To inspect the plan without writing anything, run `sudo ./apple-magic pair all --check`.

**Portable download** · The [v0.2.0 release](https://github.com/auzair/apple-magic/releases/tag/v0.2.0) uses the manual pairing commands below. Guided setup is available in this checkout and in bundles built from it. See [portable deployment](docs/portable.md) for checksums, installation and rebuilding.

## Everyday commands

| Task | Command |
| --- | --- |
| See attached devices, names, serials and batteries | `sudo ./apple-magic info` |
| Check saved wireless connections | `sudo ./apple-magic pair-status` |
| Pair just the keyboard | `sudo ./apple-magic setup keyboard` |
| Rename the trackpad | `sudo ./apple-magic name trackpad "My Trackpad"` |
| Read or change click feedback | `sudo ./apple-magic haptics` or `sudo ./apple-magic haptics low` |
| Prefer F1–F12 or restore automatic Fn behavior | `sudo ./apple-magic settings keyboard fnmode 2` or `sudo ./apple-magic settings keyboard fnmode 3` |
| Show KDE trackpad settings | `./apple-magic settings trackpad` |
| Enable tap to click in KDE | `./apple-magic settings trackpad tapToClick true` |

Run `./apple-magic` for the command list or add `--help` to any command. Terminal output is readable text. Piping or redirecting stdout preserves JSON for scripts. Use `--json` or `--text` to choose explicitly. Output can include device identifiers.

## Manual pairing

```sh
sudo ./apple-magic pair all --check
sudo ./apple-magic pair all
# Unplug the cables and leave the devices switched on.
sudo ./apple-magic connect all
sudo ./apple-magic pair-status all
```

`pair all` writes immediately to the supported USB devices attached now. `connect all` checks **every saved device**. Use `keyboard` or `trackpad` to narrow either command. Guided setup checks only this run’s devices.

## Troubleshooting

- **More than one Bluetooth adapter** — Run `./apple-magic doctor --adapter hci0` and use the same `--adapter hci0` with `setup` or `pair`.
- **Two devices of the same kind** — Find the serial with `sudo ./apple-magic info`, then run `sudo ./apple-magic setup keyboard --serial SERIAL`.
- **Bluetooth restart required** — Importing a new bond can interrupt all Bluetooth devices. Disconnect them first. Use `--allow-bluetooth-restart` only if you can tolerate the interruption.
- **Connected but unverified** — Remove USB, wake the device and try `sudo ./apple-magic connect all --timeout 60`. Verification requires a trusted Bluetooth bond and a matching Linux input device.

## Install or remove the single command

To use `apple-magic` from any directory, install the script on Linux. Check for an existing installation first, especially a symlink to a portable bundle.

```sh
sudo install -m 0755 apple-magic /usr/local/bin/apple-magic
```

Remove that copy with `sudo rm /usr/local/bin/apple-magic`. Settings, bonds and private recovery files stay on the computer.

See the [command guide](docs/commands.md) for requirements, settings, backups and exit codes. [Hardware verification and research](docs/verification.md) covers the tested models, limitations and separate AirPods experiments.
