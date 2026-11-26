# Lightning HID exploration, 2026-11-26

Test host: Dora, Fedora 45, kernel `7.3.4-1.cachyos1.fc45.x86_64`.
Devices: Magic Keyboard A1644 `05ac:0267`, USB release `0870`, and Magic
Trackpad 2 `05ac:0265`, USB release `0871`, both connected by Lightning.

This pass demonstrated manual trackpad haptics, reversible host-click mode,
a faster USB report-rate setting, and additional readable identity/telemetry
reports. It did not replace drivers, restart Bluetooth, rewrite pairing,
update firmware, or change the installed portable release. Experimental
operations are kept in `research/`.

## Verified trackpad controls

| Report | Interface / type | Observation |
| --- | --- | --- |
| `0x02` | 1 / feature GET | `02 01`: current extended-input mode. |
| `0x21` | 2 / feature GET/SET | `21 00` -> `21 01` -> `21 00`; each change verified by readback. |
| `0x53` | 2 / interrupt output | Three 14-byte low-feedback packets accepted; user felt all three. |
| `0x99` | 1 / feature GET/SET | `99 f2 2b` -> `99 f2 23` -> original; each SET read back exactly. |
| `0xd9` | 1 / feature GET | 17-byte sensor-geometry record returned. |
| `0x90` | 0 / input GET | `90 03 64`, also returned by the keyboard. This is an input report, not a feature report. |

The actuator packet tested was `53 01 15 78 02 04 24 30 06 01 04 18 48 12`.
It uses the known low-feedback bytes with the existing waveform structure.
Host-click mode was enabled briefly, and returned to firmware-click mode
after four seconds. The original `0x21`, `0x22`, and `0x23` reports matched
afterward. The user's feedback was **“Felt all three; clicking normal.”**

Host-click mode and manual actuation provide the ingredients for software
pressure thresholds and two-stage feedback. This pass did not implement a
replacement click state machine or macOS application actions. Leaving host
mode enabled without a controller would remove normal automatic feedback;
the trial always attempts restoration in `finally`, including SIGTERM.
Power loss/SIGKILL recovery is not guaranteed by these research scripts.

### Rate measurements

The first 30-second pressure/haptic capture, with original divisor `0x2b`
(43), recorded 2,043 touch reports and a median active arrival interval of
**11.0259 ms**, about **90.7 reports/s**. Pressure samples ranged from 0 to
119 in uncalibrated device units; 1–3 contact records were observed. This is
an observed range, not the device's maximum pressure capability.

The subsequent rate trial read back divisor `0x23` (35) and recorded 315
active reports at a median **9.00646 ms**, about **111.0 reports/s**. Its
baseline and restored phases had no touch traffic, so this was **not a
complete matched A/B/A measurement**. The normal-rate measurement comes
from the earlier capture. The original `99 f2 2b` was restored and verified.
The result establishes a working faster setting on this Lightning model;
it does not establish a universal maximum, long-term stability, persistence,
or a Bluetooth equivalent.

The touch endpoint advertises a 1 ms USB service interval. That interval is
not the rate at which the firmware produces fresh touch data.

### Geometry

`d9 f0 3c 00 00 20 2b 00 00 44 e3 52 ff bd 1e e4 26`

Applying Linux's existing `<IIhhhh` geometry layout to bytes 1–16 yields
`15600, 11040, -7356, -174, 7869, 9956`. Under the kernel's dimensional
convention the first pair would represent 156.00 × 110.40 mm. This is a
layout-based interpretation, not a physical measurement or a validated
replacement for the Lightning model's coordinate transforms. The existing
driver uses different hardcoded dimensions and coordinate bounds; calibration
and axis conversion remain unresolved. No geometry was written.

## Keyboard findings

A bounded GET-only pass tried 63 IDs on each of three interfaces: `0x01..0x2f`
and `0x90..0x9f`. Of **189 requests, 14 returned a report**. Other requests
stalled with `EPIPE`. The survey excluded the pairing/identity family
`0x30..0x3f`, and high vendor-command/update reports. It is not a complete
report-space enumeration.

| Interface | Report | Total bytes | Current interpretation |
| --- | --- | ---: | --- |
| 0 | `0x10` | 26 | Versioned identity structure; verified layout below. |
| 0 | `0x11` | 18 | 17-byte identifier, matching `0x10`'s identifier. |
| 0 | `0x12` | 18 | A different 17-byte identifier; exact physical meaning unresolved. |
| 0 | `0x13` | 2 | Boolean-like value `1`; meaning unresolved. |
| 0 | `0x1f` | 4 | SPI flash identification, `c2 20 13`; old firmware issues opcode `0x9f` and reads three bytes. |
| 0 | `0x91` | 2 | Value 100, consistent with battery percentage. |
| 0 | `0x92` | 3 | Scaled ADC-derived value, observed 4309. Firmware conversion supports a voltage interpretation; units are not independently calibrated. |
| 0 | `0x93` | 3 | Raw ADC-derived value, observed 3447. |
| 0 | `0x95` | 3 | 16-bit value 30; setter exists in older firmware, semantics unresolved. |
| 0 | `0x96` | 2 | Value 1; meaning unresolved. |
| 0 | `0x97` | 3 | 16-bit value 0; setter exists in older firmware, semantics unresolved. |
| 0 | `0x98` | 2 | Signed, table-converted sensor value, observed 22; physical interpretation unresolved. |
| 1 | `0x02` | 25 | Opaque structure, not decoded or written. |
| 1 | `0x09` | 4 | `09 01 00 00`; described vendor feature, meaning on A1644 still unverified. |

Identity report `0x10` includes its report ID at byte 0, schema byte 1,
little-endian USB vendor at `[2:4]`, product at `[4:6]`, USB firmware release
at `[6:8]`, identifier length at byte 8, then identifier bytes. Live values
were schema 1, vendor `05ac`, product `0267`, release `0870`, length 17.
No report in this table was written during this pass.

Raw unknown/identifier-bearing responses remain root-only on Dora under
`/var/lib/apple-magic/hid-research/`. The repository stores lengths/statuses,
not those payloads. Reports being readable does not make them safe to write.

## Firmware cross-check

An Apple-supplied firmware asset already present on the Mac provided a
reference for the keyboard's handlers:

- File: `A111-STFW-0x0851-HW-0x0002-prod-signed.afu`.
- Source: macOS `com_apple_MobileAsset_MobileAccessoryUpdate_KeyboardFirmware_5`
  preinstalled asset, `AssetData/`.
- SHA-256: `d4ee516858473df8f3cf961c6a6307754e373f76531a85689f9ac52d1dd6ed42`.
- Header contains product `0267`, hardware revision 2, firmware `0851`.
- ARM Thumb payload starts at file offset `0x80`, mapped at `0x08002000`.
  The reset vector is `0x080027e5`; the identity getter embeds release `0851`.

This asset is **older than the attached keyboard's `0870`**. The following
addresses refer only to that reference image, not a dump of the live device:

| Reference address | Evidence |
| --- | --- |
| `0x0800b480` | Feature GET dispatch, including `10/11/12/13/1f/91..98`. |
| `0x08005c78` | Constructs identity fields, including USB vendor, product, release, identifier length and bytes. |
| `0x08005cd0`, `0x08005d20` | Copy the two identifier fields used by `0x11` and `0x12`. |
| `0x080107e4` | Sends SPI opcode `9f`, reads three bytes, used by `0x1f`. |
| `0x0800fb04` | `0x92`: scales the ADC reading by calibration/4095 and 278/178. |
| `0x080100d8` | Underlying ADC acquisition used by `0x93` and the scaled path. |
| `0x080100a4` | `0x98`: ADC scaling followed by table conversion and signed-byte return. |
| `0x0800bc2e`, `0x0800bc42` | Two-byte setter paths associated with `0x95` and `0x97`; not exercised. |

No Apple firmware binary or full disassembly is included in this repository.
No flashing or firmware-update command was issued.

## Interface map and repeatable experiments

Both devices run at USB full speed (12 Mbit/s). Descriptor data comes from
Linux sysfs and can include kernel descriptor fixups; declared input lengths
do not necessarily describe the extended reports enabled by the driver.

| Device/interface | Descriptor reports | Role/evidence |
| --- | --- | --- |
| Keyboard 0 | input `e0/9a/90` | Management/battery; hidden features found by GET. |
| Keyboard 1 | input `01/52/3f`, output `01`, feature `09` | Keyboard/consumer keys and LED output. |
| Keyboard 2 | input `c0` | Vendor stream, semantics not established. |
| Trackpad 0 | input `e0/9a/90` | Management/battery. |
| Trackpad 1 | input `02/3f/44` | Touch; hidden mode/rate/geometry features accepted here. |
| Trackpad 2 | input `3f`, output `53` | Actuator and haptic configuration. |
| Trackpad 3 | input `c0` | Vendor stream, semantics not established. |

Run from a source checkout on the Linux host:

```sh
python3 research/hid_inventory.py
sudo python3 research/probe_known_reads.py
sudo python3 research/survey_keyboard.py
# These two deliberately make temporary, restored changes:
sudo python3 research/trackpad_trial.py --pulses
sudo python3 research/trackpad_rate_trial.py
```

During the 30-second trackpad trials, move a finger to obtain active samples.
The pulse trial sends three low pulses during its first four seconds; its
default without `--pulses` is observation only. These scripts do not grab
the input devices. Normal desktop input continues during capture.

Direct USB control requests were rejected with `EBUSY` while the kernel owned
the interfaces. Switching to hidraw GET ioctls succeeded without detaching a
driver. Incorrect-interface `0x99` and `0xd9` requests returned `EPIPE`, while
correct-interface requests succeeded. That is an interface routing result,
not evidence that the feature is absent.

Raw measurements: [descriptors](../validation/hid-inventory-20261126.json),
[known reads](../validation/hid-known-reads-20261126.jsonl),
[keyboard survey](../validation/hid-keyboard-survey-20261126.json),
[pressure/haptics](../validation/hid-trackpad-trial-20261126.json),
[rate trial](../validation/hid-rate-trial-20261126.json).

## Primary sources and next work

- [nexustar's Lightning Trackpad host-click implementation](https://github.com/nexustar/linux-hid-magicmouse/blob/b6ffc61e615b42a2fb6a9cf3dfd0acdc89b92b58/linux/drivers/hid/hid-magicmouse.c): `magicmouse_enable_hostclick` and output report `0x53`.
- [USB-C report-rate measurements](https://github.com/mr-cal/Linux-Magic-Trackpad-2-USB-C-Driver/issues/26): the candidate `99 f2 XX` format. This pass independently tested it on Lightning hardware.
- [Kernel-derived geometry and haptic implementation](https://github.com/benjaminwestern/linux-apple-trackpad/blob/c8011424919e5f387eb056f7214350847038e0a3/src/hid-magicmouse.c): geometry structure, pressure field and report-rate candidate.
- [Upstream Linux keyboard driver](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-apple.c): distinguishes host Fn/layout preferences from firmware settings.

Next useful experiments are a continuous-motion matched rate comparison,
software pressure thresholds with hysteresis and duplicate-click suppression,
and further static tracing of the keyboard's telemetry/configuration handlers.
Unknown setters, raw sensor-stream activation, persistence, Bluetooth framing,
and a complete firmware report map remain unverified.
