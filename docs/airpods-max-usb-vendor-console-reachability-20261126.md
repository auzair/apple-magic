# Can the current USB cable reach AirPods Max accessory audio?

For the matching Lightning AirPods Max A2096 firmware 6F25, I traced the
host-facing USB vendor callback, HID callbacks, console input, and the
separate Belfield path. **No reviewed, host-reachable command activates
Belfield audio through the current USB configuration.** This is a bounded
reachability finding, not proof that every undocumented firmware route is
absent. No direct USB playback has been demonstrated.

The current live USB device on Dora still enumerated as `05ac:1109` with
**one interface, class `03` (HID)**. There was no USB audio interface. This
read-only check did not detach the driver or send control requests.

## Live vendor reads on Dora

A subsequent bounded [live probe](../research/airpods_usb_vendor_live.py)
sent exactly two **vendor IN** control requests, `0xc0/0x41` with `wIndex`
4 and 5. Both completed: **40 and 90 bytes**, respectively, with SHA-256
hashes identical to the offline callback's fixed response tables. This
confirms that these descriptor branches are reachable through the current
USB cable. It does not expose Belfield registers or a USB audio stream.
The [public result](../validation/airpods-usb-vendor-live-20261126.json)
contains lengths and hashes, with no device serial or raw response bytes.

The **unsanitized** JSON is available locally on Dora at
`/var/lib/apple-magic/airpods-research/usb-vendor-live-20261126-raw.json`.
It includes the exact response bytes in `raw_hex`, USB path, bus/device
numbers, and serial. The file is owned by root, mode `0600`, inside a
root-owned `0700` directory. To inspect it on Dora:

```sh
ssh -t uzair@dora 'sudo less /var/lib/apple-magic/airpods-research/usb-vendor-live-20261126-raw.json'
```

To repeat the probe while the USB cable is attached, choose a **new** private
output filename; the script refuses to overwrite an earlier journal:

```sh
sudo python3 research/airpods_usb_vendor_live.py \
  --raw-output /var/lib/apple-magic/airpods-research/usb-vendor-live-new-raw.json
```

The probe briefly releases only this headset's `usbhid` interface to use
usbfs, then rebinds it in `finally`. Rebinding and the unchanged single HID
interface were verified after the run. No vendor OUT request or reset was
sent. If the device is no longer on USB, the probe stops before touching a
driver.

The expanded [local USB control guide](airpods-max-usb-control-local.md)
explains `private_raw_journal_host`, arbitrary control transfers, bounded
active monitoring, and the later live read sweep.
The [new USB CLI](airpods-max-usb-cli.md) adds request descriptions and an
offline sweep of all vendor request codes and descriptor indices.
Its later [zero-length OUT verification](airpods-max-usb-cli.md#live-zero-length-vendor-out-tests)
completed for indices 4 and 5 with unchanged descriptor reads and HID
enumeration. The audited callback contains no AUX transition for those
requests, and USB audio did not appear.

## Firmware audit provenance and current reproduction

The original [seven-case result](../validation/airpods-usb-vendor-audit-6F25-20261126.json)
was obtained in an offline emulator with intercepted USB and event calls.
That historical result remains labeled as such; it was never sent live.
The current [analyzer](../research/airpods_usb_access.py) no longer executes
firmware or installs hooks. It reads the pinned 6F25 image, extracts the
static descriptor tables and relevant code bytes, and reconstructs the
reviewed branches. The known-build analysis requires `ioe1.bin` SHA-256
`633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b`.

```sh
python3 research/airpods_usb.py firmware inspect /path/to/6F25/ioe1.bin
python3 research/airpods_usb.py firmware audit /path/to/6F25/ioe1.bin --sweep
```

The [new static result](../validation/airpods-usb-static-sweep-6F25-20261126.json)
is a reconstruction, not a second execution of the original callback.
Firmware binaries and owner identifiers are excluded. The original public
asset and component hash are in the
[firmware manifest](../validation/airpods-firmware-6F25-analysis.json).

## Complete seven-case vendor callback audit

These are **all seven setup packets exercised by the 6F25 offline audit**
at callback `0x080359e8`. They are a complete list of that audit's cases,
not an exhaustive list of every possible setup packet or firmware command.
The callback recognizes request codes `0x40` and `0x41` in this branch;
`0x42` was a tested unknown request. `wLength` is decimal bytes.

| `bmRequestType` | `bRequest` | `wValue` | `wIndex` | `wLength` | Offline callback result | Live on Dora |
| --- | --- | --- | --- | --- | --- | --- |
| `0x40` OUT | `0x40` | `0x0078` (120) | `0x00f0` (240) | 0 | Stores `[240,120]`, posts event `0x05000007`, acknowledges | Not sent |
| `0x40` OUT | `0x41` | `0x0000` | 4 | 0 | Selects 40-byte table, returns zero bytes | Not sent |
| `0x40` OUT | `0x41` | `0x0000` | 5 | 0 | Selects 90-byte table, returns zero bytes | Not sent |
| `0xc0` IN | `0x41` | `0x0000` | 4 | 40 | Returns 40-byte table at `0x0806ff3c` | 40 bytes; hash matches |
| `0xc0` IN | `0x41` | `0x0000` | 5 | 90 | Returns 90-byte table at `0x0806fee0` | 90 bytes; hash matches |
| `0xc0` IN | `0x41` | `0x0000` | 6 | 90 | Stalls | Stalled (`EPIPE`, errno 32) |
| `0x40` OUT | `0x42` | `0x0000` | 0 | 0 | Stalls | Not sent |

The `0x40` power values are **synthetic audit inputs**, not prescribed
settings. The CLI's `--catalog` exposes all seven with exact setup fields
and offline outcomes. Its default sends only the two verified IN cases;
an OUT case requires an explicit selection and either `--allow-out` or
`--authorized`. Common USB
and HID reads in that catalog are additional live probes, not part of this
seven-case callback audit.

The `0x41` selector is **`wIndex`**, not `wValue`; it is checked at
`0x08035a0e`. The two static tables are Microsoft OS descriptor shaped:
their first four bytes are length `40` or `90`, with descriptor fields in
the next bytes. The callback caps the transfer to those table sizes
(`0x08035a18` and `0x08035a30`). It does not parse a write payload or
transfer bulk audio data in this path. For OUT requests asking for those
descriptors with `wLength=0`, the offline callback records zero-length
responses; IN cases return the fixed bytes. Actual host enumeration may
apply additional direction and state checks before calling this callback.

For `0x40`, `0x08035a00` calls `0x0801aa9c`, which caches the two values in
`0x2000c0c0 + 4/+6` and can post `0x05000007` through the rear-port manager.
The synthetic test with `wIndex=240`, `wValue=120` records `[240,120]`.
The later [field sweep](airpods-max-usb-cli.md#additional-6f25-firmware-analysis)
found that the helper returns early if **either** new field equals its
stored value; it updates and posts the event only when **both** differ.
The rear-port handler `0x08016bee` forwards these values to
`0x0801aa88` and logs **`USB extra power, normal: %d, suspend %d`** at
`0x08016c22`. That trace supports the power interpretation; it does not
establish an audio effect.

The callback is selected by the generic USB setup dispatcher
`0x0803551e` → `0x08035740` for vendor type, separate from HID class
setup handling at `0x080365d4`. The current vendor callback does not
contain a register read/write primitive for the internal Tristar or
Belfield peripheral. These are **USB vendor requests**, distinct from the
Lightning accessory IDBUS request `0x74` and the internal B2P message
`0x0506`.

## HID and console routes

The retail HID configuration's feature and output paths remain narrow:

| Code site | Finding |
| --- | --- |
| HID setup `0x080365d4` | Handles standard HID requests; no arbitrary vendor-command buffer found in the reviewed setup branch |
| HID GET report `0x0801a9b4` | Needs interface 2 for its substantive path; live interface is 0 |
| HID SET report `0x0801af18` | Two-byte `bx lr` stub in the selected branch |
| Interrupt OUT callback `0x0801c2aa` | Returns zero without processing payload |

The line-oriented console input handler `0x0802f800` reads characters via
`0x0802f4d8` → routing type 1 `0x08006b04`. The unlock command parser
`0x08037444` is downstream of that input. The routing layer can select
among internal buffers; it is not a USB HID parser. The firmware also
contains CDC serial paths, but the current retail descriptor does not
expose CDC. I did not find a path that attaches console input to the live
HID interface. The exact physical source behind routing type 1 in every
operating mode remains unverified, so this does not rule out an alternate
console transport in a different mode.

Even if the console could be reached, the USB variant selector at
`0x0801bd78` uses flash readout-protection state. In the previously
[emulated 36 cases per firmware build](airpods-max-usb-audio-gates-20261126.md),
unlocking the retail console selects variant **4 = HID + CDC**, while
USB audio variants **1 and 2** remain unselected. The `usb audio` shell
command at `0x0803dad4` writes internal configuration offset `0x35` only
through a gate that rejects it in the retail case; its success message
precedes the write result. That internal field is not the Magic keyboard
pairing HID report `0x35`.

## Where the physical paths split

The [cable-identification study](airpods-max-lightning-cable-identification-20261126.md)
reproduced different Tristar routing values for USB and Mikey/audio modes.
On the accessory branch, RTKit queries Belfield, checks the separate
16-bit product ID `0xBA01`, sends an internal B2P ID notification, and the
IO-extension requests AUX audio. No reviewed call from the live USB vendor
or HID callbacks invokes that path or sends PCM to Belfield. Merely
requesting AUX in memory would not create a digital source on the routed
connector pins.

The remaining software lead would require evidence of a host-accessible
transport omitted from this review, or a way to expose and drive the
dormant USB audio interfaces **and** satisfy their independent streaming
and audio-manager gates. The latter is not solved by the console unlock
or the power vendor request. The previous dormant descriptors specify
24-bit valid samples at 48 kHz, but only for an unselected USB variant;
they do not describe the working analog cable's digital link.

## How to connect the working cable for analysis

For a basic functional check, remove the USB charging cable, plug the
Lightning end of the **working Lightning-to-3.5-mm audio cable** into the
headset, and plug its 3.5-mm end into Dora's **headphone output** (or an
external USB DAC's headphone output). Select that output in PipeWire and
play a low-level test tone. The 3.5-mm side carries analog audio; an audio
recording or USB capture on Dora will not reveal the Lightning handshake.
[Apple documents this wired mode](https://support.apple.com/en-us/108364).

To capture identification and digital setup, place a **Lightning male-to-female
pass-through breakout** between the cable's Lightning plug and the headset.
Connect a high-impedance logic analyzer to **both ID lines** and a reference
ground, verify voltage and pin labels on the particular breakout, then capture
from before insertion. The [original IDBUS research](https://nyansatan.github.io/lightning/)
shows this topology and suggests at least 2 MHz sampling for IDBUS.
Use both plug orientations. For audio framing, additional access to the routed
data pins and their clock is needed; a basic IDBUS capture alone will not
show sample transport. Avoid loading or shorting the connector contacts.

This pass made no live vendor writes, reset, flash change, bond change, or
audio profile change. The headset remained on its existing HID interface.
