# Supported accessories

Run `./lightning-linux models` for the built-in profiles and `./lightning-linux list` to see attached devices. Both work without sudo. `list --all-apple` also shows other Apple USB products without enabling any commands for them. USB IDs identify products, not the cable attached.

| Accessory | Model selector | USB ID | Support |
| --- | --- | --- | --- |
| Magic Keyboard A1644 | `keyboard` | `05ac:0267` | Standard pairing, identity, rename |
| Magic Trackpad 2 | `trackpad` | `05ac:0265` | Standard pairing, identity, rename, click feedback |
| Magic Mouse 2 | `mouse` | `05ac:0269` | Experimental pairing and identity |
| Magic Keyboard with Numeric Keypad A1843 | `keyboard-numpad` | `05ac:026c` | Experimental pairing and identity |
| Magic Keyboard (2021) | `keyboard-2021` | `05ac:029c` | Experimental pairing and identity |
| Magic Keyboard with Touch ID (2021) | `keyboard-touch` | `05ac:029a` | Experimental pairing and identity |
| Magic Keyboard with Touch ID and Numeric Keypad (2021) | `keyboard-touch-numpad` | `05ac:029f` | Experimental pairing and identity |
| AirPods Max A2096 | `airpods-max` | `05ac:1109` | USB inspection |
| AirPods charging case | `airpods-case` | `05ac:1393` | USB inspection |

Battery readings appear when Linux provides them. Touch ID authentication is outside the keyboard support. See [AirPods over Bluetooth](airpods.md) for battery and listening modes independent of USB.

## Experimental pairing

These profiles use the Magic report layout and have no live pairing verification in this project. Connect one accessory, run the read-only preview and check the recovery warning. If you need to keep your old pairing and its key cannot be recovered, stop here.

```sh
sudo ./lightning-linux pair mouse --check
```

To continue, run `sudo ./lightning-linux setup mouse` and confirm the preview. Replace `mouse` with the model selector from the table. The tool checks report lengths, IDs and the pairing header before writing. An unsupported firmware can reject these requests. The noninteractive write requires both an explicit model and `--experimental`.

`setup` without a selector and `pair all` target the two standard profiles only. `connect all` checks all saved Magic devices including previously paired experimental models.

## Evidence

Product identifiers follow the [Linux HID device table](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-ids.h), [USB ID database](https://github.com/usbids/usbids/blob/master/usb.ids) and [AirPods Max USB record](https://github.com/auzair/lightning-for-linux/blob/dev/validation/airpods-usb-reads-20261126.json).

The November 2026 Fedora 45 test used v0.2.0 with an A1644 and a Magic Trackpad 2. Both reused existing BlueZ keys, reconnected after unplugging and produced working input. Temporary names, low and medium feedback, keyboard Fn mode and KDE pointer acceleration were restored after testing.

[Pairing test record](https://github.com/auzair/lightning-for-linux/blob/dev/validation/cable-pairing.json) · [Readback results](https://github.com/auzair/lightning-for-linux/blob/dev/validation/live-readback-tests.jsonl) · [Protocol notes](https://github.com/auzair/lightning-for-linux/blob/dev/docs/findings.txt)

Guided setup, fresh key imports and failure recovery have automated coverage with simulated hardware. Persistence across reboots and power cycles is unverified. The high, silent-low and off feedback profiles are experimental.
