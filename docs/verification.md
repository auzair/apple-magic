# Hardware support

| Device | USB ID | Tested over Lightning |
| --- | --- | --- |
| Magic Keyboard A1644 | `05ac:0267` | Identity, battery, rename and Bluetooth pairing |
| Magic Trackpad 2 | `05ac:0265` | Identity, battery, rename, click feedback and Bluetooth pairing |

The tool checks the USB product ID and interface. USB-C models, Magic Mouse and other product IDs are outside the supported set. Run `lsusb` to check a device’s ID.

## What was tested on hardware

During the November 2026 Fedora 45 x86_64 test, v0.2.0 reused existing BlueZ keys for both devices. After the cables were unplugged, Linux exposed matching Bluetooth input devices and the user confirmed typing and pointer input worked. Bluetooth stayed running through the test.

Both devices accepted temporary names and returned their original names after restoration. The trackpad accepted low and medium click feedback. The keyboard Fn mode and KDE pointer acceleration were changed and restored. The bundled interpreter and the single-file Python download both passed wireless status checks.

[Pairing test record](https://github.com/auzair/apple-magic/blob/research/validation/cable-pairing.json) · [Device readback results](https://github.com/auzair/apple-magic/blob/research/validation/live-readback-tests.jsonl) · [Protocol notes](https://github.com/auzair/apple-magic/blob/research/docs/findings.txt)

## What remains unverified

The guided setup flow, importing a fresh key and failure recovery have automated coverage with simulated hardware. They still need a live device trial. Persistence across host reboots and device power cycles is unverified. The high, silent-low and off feedback profiles are experimental.

## Run the tests

From the repository root, run the following command without sudo or attached hardware.

```sh
python3 -m unittest discover -s tests -v
```

The suite covers confirmation and cancellation, key handling, interrupted pairing, rollback, BlueZ service restarts, D-Bus responses and wireless verification.
