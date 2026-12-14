# AirPods on Linux

Use the desktop’s Bluetooth settings to pair and connect AirPods. Audio stays with the normal Linux audio stack. The commands below use BlueZ and the Apple Accessory Protocol (AACP) over Bluetooth. No root privileges or additional Python packages are normally needed.

## Check the connection

```sh
./lightning-linux airpods list
./lightning-linux airpods connect
./lightning-linux airpods status
```

`list` shows paired audio devices with AirPods in the Bluetooth name or alias. `connect` asks BlueZ to reconnect one existing pairing. `status` requires a connection and makes no settings changes. Running `airpods` alone also shows status.

If you have multiple pairs or renamed your headphones, select their Bluetooth address from Linux Bluetooth settings. Use `--adapter hci0` to choose the controller. Replace the example address with your own.

```sh
./lightning-linux airpods status --address AA:BB:CC:DD:EE:FF --adapter hci0 --json
```

With an explicit address, make sure the selected audio device is your AirPods. Automatic name filtering is disabled for that address.

The headset may report a single battery or separate left, right and case levels. A disconnected component has no percentage. Wear states follow the primary and secondary order reported by the device, which can change. If the protocol connection fails and BlueZ has a battery reading, status can show that single reading instead.

## Change listening mode

```sh
./lightning-linux airpods mode anc
./lightning-linux airpods mode transparency
./lightning-linux airpods mode off
./lightning-linux airpods mode adaptive
```

Use only modes available on your headphones. The tool requires a listening mode notification before sending a change, skips a redundant write and waits for confirmation. If the headset does not confirm, check `airpods status` again. An unconfirmed request may still have changed the mode.

If status is empty, wake the headphones, close competing AirPods control utilities and reconnect. Some devices expose only part of the information. The tool does not install a Bluetooth plugin, change the host identity, log raw packets or take over another device's connection.

## Lightning USB

`./lightning-linux info airpods-max` and `./lightning-linux info airpods-case` read Linux USB information. These are separate from the wireless commands. USB pairing and USB audio are unavailable. The Magic accessory pairing reports are never sent to AirPods.

## Protocol references and scope

This is an independent Python implementation. No code from the following projects is bundled.

- [LibrePods AAP definitions](https://github.com/librepods-org/librepods/blob/89356c08cea3db0b6b54792d9329d09a87cc85fa/docs/AAP%20Definitions.md), [device information](https://github.com/librepods-org/librepods/blob/89356c08cea3db0b6b54792d9329d09a87cc85fa/docs/device-info.md) and [control commands](https://github.com/librepods-org/librepods/blob/89356c08cea3db0b6b54792d9329d09a87cc85fa/docs/control_commands.md) describe notifications and listening modes.
- [MousePods protocol notes](https://github.com/starman-tech/Mousepods/blob/2c1ab418f515fefee82a66387b4f5703a4c0901f/docs/REMOTEHID-PROTOCOL.md) by Matteo Gaudioso (starman-tech), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), informed the Bluetooth connection settings. RemoteHID sensor streaming is outside this tool.
- [BlueZ L2CAP header](https://github.com/bluez/bluez/blob/master/lib/bluetooth/l2cap.h) describes the Linux address structure used when the Python runtime lacks native Bluetooth address handling.

Earlier tests with [AirPods Max A2096](https://github.com/auzair/lightning-for-linux/blob/dev/validation/airpods-anc-trial-20261126.json) confirmed battery readings and mode notifications. The v0.4.0 command path and earbuds are covered by simulated tests only.
