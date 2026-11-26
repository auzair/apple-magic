# Keyboard controls and AirPods Max exploration — 2026-11-26

Tested on Dora with Magic Keyboard A1644 (`05ac:0267`, USB release `0870`)
and original Lightning AirPods Max A2096 (`05ac:1109`, USB release `9b0f`).
This extends the [earlier HID work](hid-exploration-20261126.md).
The installed `apple-magic` v0.2.0 pairing tool is unchanged. AirPods support
here consists of experimental, on-demand research scripts; this does not add
Lightning pairing for AirPods.

## Main results

| Area | Verified result | Limit |
|---|---|---|
| Keyboard Feature `0x97` | Controls periodic Input `0x90` status notifications | Timer units are approximately 1.048 seconds on this device |
| Keyboard Feature `0x09`, interface 1 | Both `0` and `1` write and read back; original `1` restored | Caps Lock debounce meaning comes from older firmware; physical timing was not measured |
| Keyboard extended GETs | Eight more Feature reports and Input `0x9a` respond | Several payload meanings remain unresolved |
| AirPods sensor configuration | Features 1–4 readable on four advertised sensor services | Vendor feature 3 is not decoded |
| AirPods motion | Accel, gyro and fused motion stream at approximately 10 Hz | Physical axes and units are not calibrated |
| AirPods CMA | Interval write succeeds; two compact reports received | No activity-classification semantics established |
| AirPods listening mode | ANC and Transparency changes notified; original Off confirmed in a fresh session | User elected to skip listening evaluation |
| AirPods report latency | Value changes read back; arrival timing tested | See measured timing below; do not infer a precise latency from the requested number |

All settings changed during these experiments were restored and checked.
No firmware update, reset, Bluetooth identity spoofing, service restart,
pairing-key request, B2P relay command, or background daemon was used.
The headphones were connected using their existing Bluetooth bond.

## Keyboard: status reporting

Interface 0, Feature report `97 LL HH` stores a little-endian 16-bit interval.
The live sequence was original `97 00 00`, temporary `97 02 00`, temporary
`97 05 00`, then original `97 00 00`. Every write was read back.

| Phase | Observation window | Input `0x90` packets | Median interval |
|---|---:|---:|---:|
| Original, value 0 | 6 s | 0 | — |
| Value 2 | 11 s | 5 | 2.095987 s |
| Value 5 | 16 s | 3 | 5.239969 s |
| Restored, value 0 | 6 s | 0 | — |

Packets were three bytes: report ID, status bitfield, battery percentage.
Only management-interface status was captured, with no keystroke recording.
Zero disables this periodic notification mechanism; it does not prove that
all event-driven status notifications stop. This control can provide pushed
battery/status updates without repeatedly polling GET_REPORT.

Evidence: [timing trial](../validation/hid-keyboard-status-trial-20261126.json).
Reproduce with `sudo python3 research/keyboard_status_trial.py`.

## Keyboard: Caps Lock flag and firmware evidence

Interface 1, Feature `0x09` returns `09 VV 00 00`. Both `09 00 00 00` and
`09 01 00 00` passed write/readback; the original `09 01 00 00` was restored.
See the [live result](../validation/hid-keyboard-caps-trial-20261126.json) and
`research/keyboard_caps_trial.py`.

The static analysis used Apple's locally installed, signed A111 asset
`A111-STFW-0x0851-HW-0x0002-prod-signed.afu`, 83,576 bytes,
SHA-256 `d4ee516858473df8f3cf961c6a6307754e373f76531a85689f9ac52d1dd6ed42`.
This is **older firmware 0x0851**, not the attached keyboard's 0x0870.
The disassembly maps the body at file offset `0x80` to `0x08002000`.
No asset binary or full disassembly is included in the repository.

| Finding | Older-firmware address chain | Interpretation |
|---|---|---|
| `0x97` GET/SET | GET `0x0800b6b4` → `0x0800f22c`; SET `0x0800bc42` → `0x0800f278` | RAM interval, confirmed by live behavior |
| Periodic status | `0x0800f238` starts timer 6 with argument 1000; `0x0800f284` counts ticks → `0x0800fc60` → `0x0800f914` | The last routine constructs Input `0x90`; avoid calling the units exact seconds |
| `0x95` | Getter `0x0800f220`, setter `0x0800f26c`, same counter callback → `0x0800fd2c` → housekeeping `0x0800fd9c` / `0x0800fcf0` | Battery/charging housekeeping period, distinct from notification period; left at 30 |
| `0x09` GET | `0x0800e7b8` / `0x0800e7d8` → `0x0800ea10`, then XOR 1 | Returns the inverse of RAM flag `0x20000042` |
| `0x09` SET | `0x0800e918` maps zero to 1, nonzero to 0 → `0x0800ee5c` | Stores the inverted flag |
| Caps Lock debounce | `0x0800ee98`, specifically `0x0800eeb6–0x0800eee4` | Threshold 4 normally; threshold 19 when flag is set and HID key usage is `0x39` (Caps Lock) |
| `0x98` | `0x080100a4`: ADC → scaled value → signed lookup/interpolation; consumer `0x0800f1e4` checks >55 | Strong temperature-related evidence; Celsius interpretation and calibration not independently measured |
| `0x96` | `0x0800fbb0` tests status bits `0xc0` | Returns 1 when those bits are clear; individual fault meanings not established |

Thus the older firmware's Feature `09` value **0 enables the extra Caps Lock
debounce**, while **1 disables that extra threshold**. The live device accepted
both values, but no automated physical press timing was available. Do not
generalize values from other Apple keyboard models. Fn behavior in Linux
also involves the host's `hid_apple` translation settings, a separate control.

Interface 1 Feature `0x02` is a 24-byte payload. The old getter at
`0x0800df3c` copies a variable-length section of a configuration block.
A digest comparison found no exact payload match in this older firmware
file. Its contents are still unclassified; no writes were attempted.

## Keyboard: extended source-backed reads

These requests were selected from the old firmware GET dispatcher, rather
than scanning update-command space. All nine responded on USB interface 0.
Lengths include the report ID.

| Type / ID | Length | Sanitized result | Current interpretation |
|---|---:|---|---|
| Feature `0x4b` | 2 | `4b 00` | One-byte state getter; exact meaning unresolved |
| Feature `0x4c` | 2 | `4c 10` | State-selected hardware read; unresolved |
| Feature `0x4e` | 17 | Payload retained only on Dora | Structured factory/calibration-related record in older firmware |
| Feature `0x4f` | 11 | Payload retained only on Dora | Structured record; layout not established |
| Feature `0x50` | 2 | `50 01` | State getter; unresolved |
| Feature `0x51` | 3 | `51 12 00` | Two-byte value; unresolved |
| Feature `0x5a` | 2 | `5a 02` | Hardware-related state getter; unresolved |
| Feature `0x5b` | 2 | `5b a3` | One-byte hardware-related value; unresolved |
| Input `0x9a` | 2 | `9a 01` | Input getter; unresolved |

No SET requests were sent to these reports. See
[extended reads](../validation/hid-keyboard-extended-reads-20261126.json).
Repeat with `sudo python3 research/survey_keyboard.py --extended`.

## AirPods: transport and baseline

The Lightning connection exposes one vendor HID interface, 12 Mb/s USB,
with the input-only descriptor below. It declares Input report 1 with a
64-byte payload; it declares no Feature or Output reports.

```text
06 00 ff 09 01 a1 01 85 01 09 01 15 00 26 ff 00 75 08 95 40 82 22 01 c0
```

The physical USB interface has interrupt IN endpoint `0x82`, maximum packet
64 bytes, and interrupt OUT endpoint `0x02`, maximum packet 16 bytes.
An OUT endpoint alone does not identify its command protocol. No USB Audio
Class interface is present. [Fresh USB inventory](../validation/hid-inventory-keyboard-airpods-20261126.json).
Earlier keyboard-style USB pairing reads timed out; that earlier result is
not a claim that every USB command is unsupported. No speculative USB writes
were added in this session.

Live controls instead used the bonded Bluetooth connection, AACP L2CAP PSM
`0x1001`, with receive MTU 2582. No keys or account identity were requested.
The device reported model A2096, hardware `1.0.0`, and identical active/pending
internal firmware strings `65.1868046005000000.109`. These are internal strings,
not a guessed marketing firmware version. Reported battery was 100%.

Initial control notifications were:

| ID | Value bytes | Source-defined meaning / limit |
|---|---|---|
| `0x0d` | `01 00 00 00` | Listening mode Off |
| `0x1b` | `02 00 00 00` | One-bud ANC setting in shared protocol; relevance to Max unproven |
| `0x24` | `00 03 00 00` | Call-management configuration; packed value not fully interpreted |
| `0x18` | `00 00 00 00` | Default hold interval |
| `0x17` | `00 00 00 00` | Default double-click interval |
| `0x1f` | `50 50 00 00` | Chime-volume-related bytes, 80/80; interpretation of both bytes unverified |

The shared protocol's Crown direction (`0x1c`) and head/ear-detection
configuration (`0x0a`) were not present in this snapshot. No original value
was available to restore, so those settings were not changed. Their names in
a generic protocol catalog do not establish support on this specific Max.

## AirPods: RemoteHID catalog and read results

| Service | ID this session | Advertised Input bytes including ID | Features 1 / 2 / 3 / 4 |
|---|---:|---|---|
| `accel` | 1 | 28 | 0 / 0 / 1 / 50 |
| `gyro` | 2 | 28 | 0 / 0 / 1 / 50 |
| `cma` | 3 | 183 | 0 / 0 / 1 / 5 |
| `devmotion6` | 4 | 191 (report 1), 183 (report 2) | 0 / 0 / 1 / 0 |
| `B2PRelayHIDDevice` | 5 | Reports 2–14, 33–225 bytes in 16-byte steps | None advertised |

Feature 1 uses standard Sensor usage `0x030e` (Report Interval), Feature 2
`0x031b` (Report Latency), Feature 4 `0x031a` (Maximum FIFO Events).
Feature 3 uses vendor page `0xff15`, usage 1; its value 1 is not assigned a
meaning. All four values are 32-bit little-endian.

All 16 ordinary Feature GETs returned the expected report ID and four-byte
value. All five Input GETs received no report during their bounded 0.6-second
windows; streaming works separately. `devmotion6` Feature `0xff` returned a
one-byte status-only response, not its advertised 225-byte report. Do not
interpret that response as successfully retrieving the feature contents.

The four sensor plists say `ProtectedAccess=true`; nevertheless the tested
reads and interval writes worked over this existing bond without an additional
authentication exchange. The B2P relay was enumerated but not commanded.
See [inspection](../validation/airpods-inspect-20261126.json).

## AirPods: streamed sensor data and latency

Each tested service's original interval was 0. Temporarily writing Feature 1
to 100000 produced the following, then GET confirmed restoration to 0:

| Service | Input subpackets | Observed payload bytes | Median host interval |
|---|---:|---|---:|
| `devmotion6` | 69 | 59 | 0.100021 s |
| `gyro` | 69 | 29 | 0.100007 s |
| `accel` | 69 | 29 | 0.100017 s |
| `cma` | 2 | 130 and 26, in one AACP frame | No meaningful rate estimate |

Counts include the write/readback settling period plus six seconds of
collection. Payload lengths above include the RemoteHID report-type byte.
The accel/gyro HID report itself is 28 bytes, matching its descriptor.
The fused-motion report itself is 58 bytes, **not** the advertised 191 bytes.
CMA similarly sends compact records. These require format-specific decoders;
padding them to descriptor size would conceal the discrepancy.

For accel/gyro, three signed 32-bit vector fields start immediately after
the report ID. The observed acceleration-vector norm was about 100,440 raw
units. This suggests a gravity scale near 100,000 units, but the test did not
calibrate axes or physical units. Timestamp and vendor fields are not fully
decoded. Neither a spatial-audio renderer nor a motion-controlled mouse was
installed.

Latency was tested with interval 100000 and Feature 2 set to 0 and 500000.
Both values read back. The initial run showed more closely spaced arrivals
at 500000, with mostly individual AACP frames rather than multiple input
subpackets in one frame. A follow-up 0 → 500000 → 0 trial separates settling
from six-second measurement windows; its complete results are saved in
[the latency trial](../validation/airpods-batching-aba-20261126.json).

| Latency value | Reports in 6 s | Median host gap | Gaps below 10 ms | Largest gap |
|---|---:|---:|---:|---:|
| 0, before | 60 | 100.016 ms | 0 | 125.002 ms |
| 500000 | 59 | 150.801 ms | 22 | 177.842 ms |
| 0, after | 60 | 100.026 ms | 0 | 109.029 ms |

The reversible timing change supports a real scheduling effect. The longer
median gap coexists with short bursts; it is not a reduction to 6.6 samples/s.
Exact 500 ms buffering is not established, and no power-saving measurement
was made. Both original latency 0 and interval 0 were restored and read back.

Evidence: [motion trial](../validation/airpods-trials-20261126.json),
[CMA and first latency trial](../validation/airpods-batching-trial-20261126.json),
[sanitized frame analysis](../validation/airpods-sensor-framing-20261126.json).

## AirPods: listening-mode trial

AACP control bytes are `04 00 04 00 09 00 0d VV 00 00 00`, with
`VV=1` Off, `2` ANC, `3` Transparency for this test. The first attempt required
an echo even for the already-current Off mode, producing a false verification
failure. An independent new session confirmed that the original Off mode
was intact and all sensor intervals were 0. That failed attempt is retained
in the evidence rather than silently removed.

The corrected probe skips a known no-op and uses a fresh connection's status
snapshot when a write is not echoed. ANC and Transparency each produced
matching notifications. Restoring Off was confirmed by a fresh session.
See [successful mode trial](../validation/airpods-anc-trial-20261126.json) and
[independent check after the first attempt](../validation/airpods-after-first-trial-20261126.json).
Audible behavior was not evaluated; the user chose to continue without a
listening test. Adaptive mode, hearing assistance and other model-specific
features were not assumed to exist on this Max.

## Final state and checks

An independent final connection reported Off and interval/latency 0 on all
four sensor services, with no probe errors. The keyboard returned original
`95 1e 00`, `97 00 00`, and `09 01 00 00`. Bluetooth remained active with the
same daemon PID 1090. See [AirPods final state](../validation/airpods-final-state-20261126.json)
and [keyboard final check](../validation/keyboard-final-check-20261126.json).

PipeWire reported AAC as the active AirPods A2DP profile, a suspended 48 kHz
stereo sink, and no active audio streams. Available alternatives were SBC,
SBC-XQ, HFP mSBC and HFP CVSD. These are availability/state checks, not new
codec-quality or bitrate measurements. No audio profile was changed by the
probes. [Audio profile snapshot](../validation/airpods-audio-profiles-20261126.json).

All 29 offline unit tests passed on the local Python 3.9.6 runtime, including
the seven new protocol/guard/restore tests. Live scripts ran on Dora's Python
3.15.2. The repository whitespace check also passed.

## Repeating the research

Use the existing bond and keep the Python files together in `research/`:

```bash
sudo python3 research/airpods_probe.py AA:BB:CC:DD:EE:FF
sudo python3 research/airpods_probe.py AA:BB:CC:DD:EE:FF --motion
sudo python3 research/airpods_probe.py AA:BB:CC:DD:EE:FF --motion --motion-service cma
sudo python3 research/airpods_probe.py AA:BB:CC:DD:EE:FF --batch
sudo python3 research/airpods_probe.py AA:BB:CC:DD:EE:FF --anc
```

The probe confirms model A2096 before requesting RemoteHID reports. It sends
a handshake and status subscription by default, then queries only advertised
sensor Input/Feature reports. Optional trials save original values before
writes and restore in `finally`. SIGTERM is handled so normal termination can
run restoration. Power loss, SIGKILL, or a lost device connection can still
prevent restoration; the root-only journal records original values.

Raw frames may contain personal device/account/peer identifiers, so they
remain in mode-0600 files under `/var/lib/apple-magic/airpods-research/` on
Dora. The journal analyzer exports only sensor statistics. Keyboard backups
and opaque records remain root-only under `/var/lib/apple-magic/hid-research/`.
No raw Bluetooth frames, identifiers, or firmware binaries were added to this
commit. Offline tests cover malformed framing, omission of identifiers,
write guards, failure restoration and fresh-session confirmation.

## Sources and remaining questions

- [LibrePods control command definitions](https://github.com/librepods-org/librepods/blob/89356c08cea3db0b6b54792d9329d09a87cc85fa/docs/control_commands.md): packet syntax and named control IDs. Model support requires live verification.
- [MousePods RemoteHID protocol](https://github.com/starman-tech/mousepods/blob/714b165541b9f20d5e6612d3d1ad3ff1a7e7e9af/docs/REMOTEHID-PROTOCOL.md), by Matteo Gaudioso (starman-tech), CC BY 4.0: framing, MTU and compact motion format; originally verified on AirPods 3.
- [USB HID Sensor batching usages](https://www.usb.org/sites/default/files/hutrr55_sensor_batching_controls_0.pdf): Report Latency and Maximum FIFO Events definitions.
- [Linux hid-apple](https://kernel.googlesource.com/pub/scm/linux/kernel/git/torvalds/linux/+/refs/heads/master/drivers/hid/hid-apple.c): host key translation, distinct from keyboard firmware settings.

Still unresolved: Max Lightning OUT protocol and cable pairing; B2P command
semantics; compact CMA and fused-motion fields; exact latency scheduling and
power effects; Crown/head-detection controls on this model; physical Caps Lock
timing; and the new keyboard structured records. This is a measured protocol
map with repeatable tools, not a claim that every undocumented control has
been decoded.
