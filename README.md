# Lightning for Linux

Pair Apple Magic accessories over **Lightning**, then unplug and use **Bluetooth**. Check AirPods batteries and change listening modes over an existing Bluetooth connection.

![A Linux laptop with Tux, USB to Lightning cable, Bluetooth logo, Magic Keyboard and Magic Trackpad](docs/assets/lightning-pairing.webp)

[Download v0.4.0](https://github.com/auzair/lightning-for-linux/releases/tag/v0.4.0) · [Supported devices](docs/verification.md) · [AirPods guide](docs/airpods.md) · [All commands](docs/commands.md)

## Get started

On Linux with Python 3.9 or newer, download the standalone tool into a new folder. No pip packages are required.

```sh
url=https://github.com/auzair/lightning-for-linux/releases/download/v0.4.0
curl -fLO "$url/lightning-linux-0.4.0.pyz"
curl -fLO "$url/SHA256SUMS"
sha256sum --check --ignore-missing SHA256SUMS &&
  install -m 755 lightning-linux-0.4.0.pyz ./lightning-linux
./lightning-linux list
```

Already cloned the repository? Run `./lightning-linux list` from its root. For a Linux x86_64 computer without Python, use the [portable bundle](docs/portable.md).

## Pair a Magic Keyboard or Trackpad

1. Turn on Bluetooth. Connect a powered **Magic Keyboard A1644** or **Magic Trackpad 2** with a Lightning data cable. You can connect both.
2. Run the host check and guided setup.

```sh
./lightning-linux doctor &&
  sudo ./lightning-linux setup
```

3. Review the selected devices and adapter. Pairing can replace the link to another computer. Type **yes** to proceed or press **Enter** to cancel.
4. Unplug when prompted and leave power on. Look for **Wireless input verified**. If a device times out, wake it and run `sudo ./lightning-linux connect all`.

**Magic Mouse 2 and four other Magic Keyboard models** have experimental pairing. They are excluded from automatic selection. Check `./lightning-linux models` for model names, then [preview the specific device](docs/verification.md#experimental-pairing).

## Use AirPods

Pair and connect in Linux Bluetooth settings first. Run these commands as your desktop user. No Lightning cable is needed.

```sh
./lightning-linux airpods list
./lightning-linux airpods status
./lightning-linux airpods mode transparency
```

Status can show left, right, case or headset battery, wear state, firmware and listening mode. Available readings and modes depend on the model. AirPods USB support is inspection only.

## Everyday commands

| Task | Command |
| --- | --- |
| See USB devices without sudo | `./lightning-linux list` |
| Check capabilities by model | `./lightning-linux models` |
| Read USB identity and battery | `sudo ./lightning-linux info` |
| Check saved Magic pairings | `sudo ./lightning-linux pair-status` |
| Rename a keyboard | `sudo ./lightning-linux name keyboard "Desk"` |
| Soften the trackpad click | `sudo ./lightning-linux haptics low` |
| Reconnect paired AirPods | `./lightning-linux airpods connect` |

Use `--json` for scripts. Name and haptic changes need the cable. See [settings and recovery](docs/commands.md) for Linux and KDE preferences, adapter selection and backups.

Formerly **apple-magic**. Saved pairings still work. [Development and research](https://github.com/auzair/lightning-for-linux/tree/dev) holds the original experiments and hardware records.
