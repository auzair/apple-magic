# AirPods Max: Lightning, Crown, settings, pairing, and audio

Measured on Dora on 2026-11-26 with the **original Lightning AirPods Max
A2096**, USB `05ac:1109`, USB release `9b0f`, firmware
`65.1868046005000000.109` (**6F25**). These results do not describe the USB-C
Max or newer H2 models. This extends the [earlier exploration](keyboard-airpods-exploration-20261126.md).

## Results

- The three audible codec trials used **Bluetooth**, with Lightning still
  connected. AAC, SBC, and SBC-XQ all played successfully. USB exposed no
  Audio Class interface.
- Ordinary USB status, configuration, interface, HID descriptor, HID protocol,
  and HID idle reads worked. HID Input report 1 timed out. The exact matching
  firmware explains the distinction: the exposed descriptor selects a USB
  branch with empty command callbacks.
- Crown rotation generated AVRCP volume notifications; single/double/triple
  presses generated PLAY/FORWARD/BACKWARD commands over Bluetooth. No USB
  input reports arrived during the physical checks.
- AACP press-speed controls `0x17` and `0x18` accepted values 1 and 2. New
  AACP sessions independently reported the changes and both original values
  were restored. This tests configuration storage/readback, not timing thresholds.
- No new AirPods cable-pairing method was established. The existing Bluetooth
  bond remained usable. `apple-magic pair` still supports only the Magic
  keyboard and trackpad.

```mermaid
flowchart LR
    H[AirPods Max A2096] -->|Lightning USB| U[Vendor HID: status and descriptors]
    H -->|Bluetooth A2DP| A[AAC or SBC audio]
    H -->|Bluetooth AVRCP| C[Crown volume and media buttons]
    H -->|Bluetooth AACP| S[Settings and RemoteHID sensors]
```

## Lightning reads and the matching firmware

The single USB interface runs at 12 Mb/s, with interrupt IN endpoint `0x82`
(64 bytes) and OUT endpoint `0x02` (16 bytes). Its 24-byte descriptor is:

```text
06 00 ff 09 01 a1 01 85 01 09 01 15 00 26 ff 00
75 08 95 40 82 22 01 c0
```

It declares vendor-page Input report 1 with 64 payload bytes, hence 65 bytes
including the report ID. It declares no Feature or Output report. The physical
OUT endpoint alone does not establish an implemented configuration protocol.

The new [USB read results](../validation/airpods-usb-reads-20261126.json):

| Device-to-host request | Result |
|---|---|
| Device GET_STATUS | `01 00` |
| GET_CONFIGURATION | `01` |
| GET_INTERFACE, interface 0 | `00` |
| GET_DESCRIPTOR, HID report | Exact 24-byte descriptor above |
| HID GET_PROTOCOL | `00` |
| HID GET_IDLE, report 1 | `00` |
| HID GET_REPORT, Input 1, 65-byte buffer | Timeout, errno 110, about 359 ms |

Successful reads took under 0.3 ms in this pass. GET_PROTOCOL returning zero
is a readable state byte; it does not make this vendor HID a boot keyboard.
Only the selected AirPods `usbhid` interface was temporarily released, then
rebound and verified. No USB SET_REPORT, vendor OUT, reset, or firmware command
was sent. The earlier unsuccessful Feature `0x34`/`0x35` reads were not repeated.

### Offline firmware trace

The official [Apple 6F25 accessory-update asset](https://updates.cdn-apple.com/2025/patches/072-38810/B3F9E44D-5D4F-4DC2-BB01-5F50AC89D5BD/com_apple_MobileAsset_MobileAccessoryUpdate_A2096_EA/3c73cf9dde60440233ed1b2cb2207c0912b13305.zip)
contains the exact internal version reported by these headphones. Its package
uses `Firmware.acsw/ftab.bin`, rather than the newer `firmware.uarp` layout.
The ZIP SHA-256 is
`afd1b0905969bb7ade07e4718c9986b6d55a9a5d52ce2a86ed726a57a3676d4f`.
Version/download metadata was cross-checked against
[AppleDB's 6F25 record](https://github.com/littlebyteorg/appledb/blob/main/osFiles/Bluetooth%20Headset%20Firmware/6x/6F25.json).

FTAB contains 63 entries, including the RTKit OS, AOP, Bluetooth components,
DSP images, an IO-extension MCU image (`ioe1`), and sound assets. **The firmware
is not empty.** The USB and Crown routines below are in the 489,472-byte `ioe1`
image, SHA-256
`633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b`.
The [firmware manifest](../validation/airpods-firmware-6F25-analysis.json)
records sizes, hashes, and the short instruction sequences used for verification.

Analyze `ioe1` as little-endian ARM Thumb at base **`0x08002000`**. Initialized
data at file offset **`0x75244`** is copied to **`0x20000000`**. This relocation
matters: the live HID descriptor is at file **`0x76544`**, runtime
**`0x20001300`**, and is referenced through the runtime address.

| Address in `ioe1` | Traced behavior |
|---|---|
| `0x080031c4` | Shared mode predicate; further analysis identifies its helper as STM32 flash RDP readback, not a board/type lookup. See the [USB-audio gate follow-up](airpods-max-usb-audio-gates-20261126.md). |
| `0x0803651c` | Initializes HID endpoints `0x82`/`0x02`. |
| `0x080365d4` | HID setup dispatcher, including GET_REPORT, GET_IDLE, GET_PROTOCOL, SET_REPORT, and descriptor handling. |
| `0x0803665e` | Descriptor branch uses the shared predicate. The observed short descriptor identifies the branch through `0x0801aefc`, not the alternate 317-byte descriptor at `0x08045590`. |
| `0x0801aefc` | Returns the runtime descriptor pointer; length is 24 or 53 depending on USB variant. The live device returns 24. |
| `0x0801a9b4` | GET_REPORT helper first requires `wIndex == 2`; the live interface is 0, so this path returns without scheduling data. Its selected-mode downstream helper `0x0801af1a` is also just `bx lr`. |
| `0x0801a9ec` | SET_REPORT completion uses the same predicate; the selected branch reaches `0x0801af18`, just `bx lr`. This was inspected offline, not exercised by sending a write. |
| `0x08036770` | Interrupt OUT dispatch calls the registered callback at table offset `+0x0c`, then rearms reception. |
| `0x0801c2aa` | That callback is `movs r0, #0; bx lr`: a success return with no command processing. |

The registered table is at runtime `0x2000144c`; its OUT callback pointer is
`0x0801c2ab` (Thumb bit set). These linked branches explain how status reads
can work while advertised report reads time out and why a writable-looking
OUT endpoint is not enough. They establish behavior of this reviewed firmware
branch, not the impossibility of every alternate Lightning mode.

### The internal USB-audio setting is not a demonstrated unlock

The [follow-up analysis](airpods-max-usb-audio-gates-20261126.md) executes these
functions offline in 6F25 and 5E135. It identifies the RDP gate and shows that
neither the NV audio flag nor console unlock selects either dormant audio variant.

The image includes audio-interface code, multiple USB variants, and a shell
handler at **`0x0803dad4`** that reads/writes **internal configuration offset
`0x35`**, using `0x08027aa0`/`0x08027adc`. Its messages describe enabling or
disabling USB audio and resetting to apply the change.

There are important execution gates behind those strings: both configuration
accessors reject access when the shared predicate is true, and the live short
HID descriptor selects that same mode. The USB-variant initialization log at
`0x0801bd78` also passes a literal zero for its audio-status argument. No live
shell path, successful flag write, USB Audio enumeration, or audio over
Lightning was demonstrated. A string saying “enable” is not sufficient evidence
that a retail device can enable the feature.

This internal offset **`0x35` is not Magic Keyboard/Trackpad HID report `0x35`**.
They are different protocol namespaces. The keyboard report carries sensitive
Bluetooth pairing material; its format must not be transplanted into this
AirPods configuration field.

## Crown and settings

### Physical Crown behavior

Three bounded observations kept Lightning attached:

1. Idle playback: no observed volume changes and no USB reports in about 52 s.
2. A silent Bluetooth stream: volume notifications arrived, but the user then
   reported wearing the headphones backwards. **Exclude that direction result.**
3. Corrected R-earcup-on-right test: rolling the top of the Crown toward the
   face increased volume. The capture contains 69 AVRCP changed notifications,
   from 96 to 127 on the 0..127 scale. Zero USB input reports arrived in about
   51 s. The original desktop volume was restored afterward.

The [Crown capture summary](../validation/airpods-crown-20261126.json) contains
only decoded events. The third test also captured press/release pairs for:

| Operation | AVRCP code | Physical action requested |
|---|---|---|
| PLAY | `0x44` | Single press |
| FORWARD | `0x4b` | Double press |
| BACKWARD | `0x4c` | Triple press |

Each operation appeared twice during the user's test sequence. We observed
commands arriving, not successful playlist navigation or application pause:
`pw-play` was supplying silence and is not a normal media-library player.
Volume notifications use vendor PDU `0x31`, event `0x0d`, changed response
`0x0d`; interim responses `0x0f` are excluded from the changed-event count.

Apple documents the normal Crown behavior in its
[AirPods Max controls guide](https://support.apple.com/en-ie/108364).

### Configuration writes and readback

The [settings trial](../validation/airpods-press-settings-20261126.json) used
the existing encrypted Bluetooth bond and AACP L2CAP PSM `0x1001`.
The command shape was:

```text
04 00 04 00 09 00 <control> <value> 00 00 00
```

| Control | Original | Temporary values | Verification / restoration |
|---|---|---|---|
| `0x17`, double-click interval | `00 00 00 00` | 1, then 2 | Each independently reported by a new AACP session; restored to 0 |
| `0x18`, hold interval | `00 00 00 00` | 1, then 2 | Each independently reported by a new AACP session; restored to 0 |

The sending session did not provide the required echo. Opening another AACP
session supplied an independent settings snapshot; it did not restart Bluetooth
or replace the bond. Value labels are from
[LibrePods' protocol documentation](https://github.com/librepods-org/librepods/blob/89356c08cea3db0b6b54792d9329d09a87cc85fa/docs/control_commands.md).
The exact millisecond thresholds and perceived effect were not measured.

Crown **rotation direction** is a separate AACP control, **`0x1c`**, with
upstream values 1=reversed and 2=default. It was absent from this device's
automatic snapshots. We did **not** write it without a known original value.
Physical direction verification above does not decode the stored `0x1c` byte.

Offline analysis of the local macOS `bluetoothd` adds an important distinction:
the routine used by its “Get CrownRotationDirection” handler calls
`0x1005351c4`, which locks the device object and reads a cached byte at `+0x3cd`.
It does not send an on-air GET. The corresponding cached setter is
`0x10053349c`; the setter dispatch is near `0x1002d127c`, and ID `0x1c` send
paths occur near `0x1002d92dc` and `0x1002e0878`. Thus a macOS getter name alone
does not supply a missing Linux device-read command. These are addresses in
the analyzed arm64e image, SHA-256
`4b60c50066dcb923c0b0debca7ebf04027dd605883fd4380e79fb62eddfd82a4`;
the analysis host reports macOS 27.2.1 / 26B131. Do not assume these addresses
apply to other daemon builds.

Other observed controls included listening mode `0x0d`, compatibility field
`0x1b`, call-related field `0x24=00030000`, and chime-related field
`0x1f=50500000`. The latter two were retained verbatim, not rewritten from a
generic one-byte interpretation. No ear-detection, noise-button-cycle, hidden
EQ, ownership, reset, or B2P relay write was made in this pass.

## Audio transport and quality limits

Dora ran PipeWire 1.6.11, WirePlumber 0.5.19, BlueZ 5.88 and fdk-aac-free
2.0.3. The controlled test generated 12 seconds of independent seeded pink
noise per channel at 48 kHz, with low playback gain. All three `pw-play` runs
completed successfully. A second pass allowed two seconds for the output queue
to drain before restoring gain or switching profiles. The first pass is kept
as a pilot, not used for the final comparison.

[Final transport measurements](../validation/airpods-codec-metrics-20261126.json):

| Dora profile | Actual stream | Observed bitrate | Host RTP gaps |
|---|---|---|---|
| `a2dp-sink` | MPEG-2 AAC-LC, stereo, 48 kHz; VBR allowed; bitrate field 256,000 | AAC + LATM: 229.9 kb/s over the full 13.632 s window; 266.9 kb/s over the central 10.005 s | 0 / 639 packets |
| `a2dp-sink-sbc` | SBC joint stereo, 48 kHz, bitpool 53, 16 blocks, 8 subbands | Codec frames: 357.0 kb/s | 0 / 629 packets |
| `a2dp-sink-sbc_xq` | SBC dual channel, 48 kHz, bitpool 39, 16 blocks, 8 subbands | Codec frames: 504.0 kb/s | 0 / 864 packets |

SBC-XQ is a higher-rate **configuration of SBC**, not a separate codec sent to
the headset. Ordinary SBC frames were 119 bytes, eight per packet; XQ frames
were 168 bytes, six per packet. AAC RTP timestamps advanced by 1024 samples;
SBC packets advanced by 1024 or 768 samples according to their frame count.

The AAC bitrate field is **not an observed hard payload ceiling**. This test's
central window exceeds 256 kb/s including LATM framing, while startup/drain
silence lowers the whole-window average. PipeWire's matching
[AAC encoder implementation](https://gitlab.freedesktop.org/pipewire/pipewire/-/blob/1.6.11/spa/plugins/bluez5/a2dp-codec-aac.c)
defaults `bluez5.a2dp.aac.bitratemode` to 5, sets the nominal bitrate separately,
and computes a peak limit from the transport MTU. Runtime encoder internals
were not instrumented; the packet rates above are measured. Prefer “negotiated
bitrate field” to the earlier shorthand “256 kb/s ceiling.”

Payload rates exclude RTP/L2CAP/HCI headers; AAC includes LATM, while SBC
excludes its one-byte packet frame-count field. The full windows include
transport padding/silence, so they are longer than the 12-second stimulus.
Higher SBC-XQ bitrate does not prove better perceived sound than AAC. This was
not a blind listening comparison, acoustic response measurement, RF retry
capture, end-to-end latency test, battery test, or speech-microphone test.
The user confirmed hearing the test noises, not a comparative quality ranking.

AAC remains selected after the trials. SBC/XQ remain available as alternatives.
The previously enumerated HFP mSBC/CVSD profiles provide microphone plus voice
audio; they were not exercised here. The A2DP playback profiles expose no
microphone. Changing codecs does not add lossless Bluetooth or create a USB
audio endpoint. Apple's supported Lightning wired-audio path uses its
Lightning-to-3.5-mm audio cable; USB-C Max capabilities should not be attributed
to this Lightning unit ([Apple connection guide](https://support.apple.com/en-ie/108364)).

## Pairing and reproducible probes

The current AirPods connection remained paired, bonded, trusted, and connected.
The Bluetooth daemon retained PID 1090 throughout this pass. No pairing key,
BlueZ bond file, adapter identity, or firmware was changed by these probes.
The earlier ordinary SSP pairing while Lightning was attached remains evidence
of Bluetooth pairing, not a proven cable/OOB credential exchange.

Run research scripts from this directory's parent on a Linux host. They are
separate from the portable v0.2.0 keyboard/trackpad CLI:

```bash
# Existing model/status/RemoteHID read-only probe.
sudo python3 research/airpods_probe.py DEVICE_BT_ADDRESS

# Read-only USB requests; briefly release and rebind only AirPods usbhid.
sudo python3 research/airpods_usb_reads.py

# Temporary press-speed changes with original-value backups and readback.
sudo python3 research/airpods_settings_trial.py DEVICE_BT_ADDRESS

# Observe Crown for 60 seconds with a silent targeted Bluetooth stream.
# Wear R on right. The script restores the original desktop volume/mute.
sudo python3 research/airpods_crown_observe.py DEVICE_BT_ADDRESS --silent

# Run as desktop user; requires pactl, pw-play, ffmpeg and sudo for btmon.
# Refuses to change profiles while audio streams are already active.
python3 research/airpods_audio_trial.py DEVICE_BT_ADDRESS

# Analyze private captures on their host; select that session's ACL handle.
sudo python3 research/analyze_airpods_audio.py /PRIVATE/audio.btsnoop --handle HANDLE
sudo python3 research/analyze_airpods_crown.py /PRIVATE/crown.btsnoop --handle HANDLE
```

Capture tools currently monitor adapter `hci0`; select the correct handle from
the target's connection rather than copying a handle from a different session.
The observer prints a stop-file path for early completion and otherwise stops
after its bounded interval. No probe runs as a persistent service.

Raw HCI/AACP journals remain mode 0600 in a root-only directory on Dora. Only
allowlisted, identifier-free summaries are committed. Apple firmware binaries,
device addresses/serials, pairing keys, raw microphone/audio captures, and
private journals are not included in this change.

All 36 offline tests passed. They cover capture fragmentation/truncation, codec configuration and
frame-length accounting, AVRCP event filtering, restricted settings writes,
and failed-trial restoration. One final status session returned no RemoteHID
catalog; a second bounded session returned all five services and 22 report
responses. All four sensors' interval and latency features read back as zero.
No sensor feature was written in this pass. The first incomplete discovery is
retained in the validation files rather than treated as a successful sensor
check. See [final verification](../validation/airpods-followup-final-20261126.json)
and the [observer smoke test](../validation/airpods-crown-observer-smoke-20261126.jsonl).
Unresolved work includes reading and reversibly testing stored Crown direction,
proving access to another USB variant, and measuring actual listening quality
or acoustic latency. The firmware strings alone do not close those gaps.
