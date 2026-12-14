# apple-magic

Pair an Apple Magic Keyboard or Magic Trackpad with **Linux** over **Lightning**, then unplug it and use **Bluetooth**.

![A Linux laptop with Tux, a USB-A to Lightning cable above a Bluetooth connection, and a Magic Keyboard and Magic Trackpad](docs/assets/lightning-pairing.webp)

## Pair your device

You'll need Linux with Bluetooth turned on, BlueZ, systemd and Python 3.9 or newer. No extra Python packages are required.

**1. Plug in** a powered-on **Magic Keyboard A1644** or **Magic Trackpad 2** using a Lightning data cable. You can pair both at once.

**2. Download** the [single-file tool](apple-magic) in a new folder. Skip this step if you already cloned the repository.

```sh
curl -fLO https://raw.githubusercontent.com/auzair/apple-magic/main/apple-magic
chmod +x apple-magic
```

**3. Check your system and start pairing.** The setup command runs only if the check passes.

```sh
./apple-magic doctor &&
  sudo ./apple-magic setup
```

Review the devices and adapter. This can replace the link to another computer. If the old key is hidden, you may need to pair again on that computer. Type **yes** to continue or press **Enter** to cancel.

**4. Unplug when prompted.** Leave the devices switched on. Look for **Wireless input verified** for each one. If verification times out, wake the device and run `sudo ./apple-magic connect all`.

## Everyday commands

| Task | Command |
| --- | --- |
| Read device info and battery | `sudo ./apple-magic info` |
| Check Bluetooth status | `sudo ./apple-magic pair-status` |
| Pair just the keyboard | `sudo ./apple-magic setup keyboard` |
| Rename the keyboard | `sudo ./apple-magic name keyboard "Desk"` |
| Soften the trackpad click | `sudo ./apple-magic haptics low` |
| Show all commands | `./apple-magic --help` |

Name and haptic changes need the cable. `connect all` checks every device saved by this tool. Use `connect keyboard` or `connect trackpad` to select one kind.

## Help and downloads

- [Command guide](docs/commands.md) · Manual pairing, multiple devices, backups, Linux and KDE settings
- [Portable downloads](docs/portable.md) · The published v0.2.0 bundle includes Python and uses manual pairing. Guided setup is available in the script above.
- [Hardware support](docs/verification.md) · USB IDs, tested features and limits
- [Research archive](https://github.com/auzair/apple-magic/tree/research) · HID experiments, AirPods investigations and original test records
