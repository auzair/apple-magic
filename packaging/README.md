# apple-magic for Linux x86_64

Keep this entire folder together. Run the launcher here on a glibc-based Linux system. Python is bundled. You still need Bluetooth, BlueZ and systemd’s `busctl`. New bond imports also require `systemctl`.

Turn on Bluetooth and connect a powered Magic Keyboard A1644 or Magic Trackpad 2 using a Lightning data cable. Open a terminal in this directory and run

```sh
./apple-magic doctor
sudo ./apple-magic setup
```

Check the devices and warnings before confirming. Pairing can replace a previous bond, and a hidden key from another computer may be impossible to recover. Press Enter to cancel or type **yes** to continue. Unplug the cables when prompted and leave power on until wireless input is verified.

## Manual pairing

```sh
sudo ./apple-magic pair all --check
sudo ./apple-magic pair all
# Unplug the cables and leave power on.
sudo ./apple-magic connect all
sudo ./apple-magic pair-status all
```

Run `./apple-magic --help` or read the [command guide](../docs/commands.md). See [portable deployment](../docs/portable.md) to install the complete folder. Copying the launcher alone will break it.
