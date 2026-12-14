# Lightning for Linux · x86_64

Keep this entire folder together. Run the launcher here on a glibc-based Linux system. Python is bundled. You still need Bluetooth, BlueZ and systemd’s `busctl`. New bond imports also require `systemctl`.

Turn on Bluetooth and connect a powered Magic Keyboard A1644 or Magic Trackpad 2 using a Lightning data cable. Open a terminal in this directory and run

```sh
./lightning-linux doctor
sudo ./lightning-linux setup
```

Check the devices and warnings before confirming. Pairing can replace a previous bond, and a hidden key from another computer may be impossible to recover. Press Enter to cancel or type **yes** to continue. Unplug the cables when prompted and leave power on until wireless input is verified.

## AirPods

Use Linux Bluetooth settings to pair and connect. Run `./lightning-linux airpods status` as your desktop user. See [AirPods controls](../docs/airpods.md) for listening modes.

## Manual pairing

```sh
sudo ./lightning-linux pair all --check
sudo ./lightning-linux pair all
# Unplug the cables and leave power on.
sudo ./lightning-linux connect all
sudo ./lightning-linux pair-status all
```

Run `./lightning-linux --help` or read the [command guide](../docs/commands.md). See [portable deployment](../docs/portable.md) to install the complete folder. Copying the launcher alone will break it.
