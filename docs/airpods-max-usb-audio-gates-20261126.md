# Lightning AirPods Max: USB audio enable-path research

The [USB vendor-request and console reachability follow-up](airpods-max-usb-vendor-console-reachability-20261126.md)
tests the current vendor callback offline and traces console input. It found
power bookkeeping and fixed descriptor replies, with no reviewed route from
the exposed USB interface into Belfield audio.

USB audio remains the main objective. **No direct USB audio or AirPods cable
pairing was enabled in this pass.** We established why two tempting settings
are insufficient, executed the relevant firmware functions offline, and
compared two earlier Apple releases. This covers A2096, not the USB-C model.

The [cable-identification follow-up](airpods-max-lightning-cable-identification-20261126.md)
now traces Tristar routing and the separate Belfield/AUX path, reproduces
device-info queries and setup packets offline, and identifies what a digital
bridge still needs from a capture of the working cable.

## The working 3.5 mm cable is a different, useful route

The owner reports that their Lightning-to-3.5-mm audio cable works. A compatible
USB audio adapter with an analog headphone output can feed that existing cable:

```mermaid
flowchart LR
    PC[Dora USB port] --> D[USB audio adapter / DAC]
    D -->|3.5 mm analog| C[Working Apple audio cable / ADC]
    C -->|Lightning audio accessory path| M[AirPods Max A2096]
```

This should provide wired playback from a USB source without enabling the
headset's dormant USB Audio Class device. That exact adapter chain has **not**
been tested on Dora. It requires an active USB audio adapter supported by Linux,
not just a passive connector converter. The computer enumerates the adapter.

Apple documents [wired analog playback with the Lightning audio cable](https://support.apple.com/en-gb/108364)
and explains that the [cable performs analog-to-digital conversion](https://support.apple.com/en-nz/118295).
Consequently the chain includes DAC then ADC conversion and is not an end-to-end
bit-perfect digital path. An ordinary USB-C-to-Lightning charging/data cable
does not substitute for the audio cable's conversion and accessory behavior.

A purpose-built digital bridge that emulates the working Lightning audio
accessory is a separate research possibility. We have not decoded its
identification, link setup, clocking, or sample transport. The working cable
proves that wired audio can enter the headset; it does not establish that
ordinary USB Audio Class packets are accepted through a charging cable.
The cable's ADC is evidence of a digital audio path into Lightning. The open
problem is reproducing that accessory mode, not proving the connector can carry
audio at all.

The matching `ioe1` image has separate system-manager events for wired-device
connect (`0x080099cc`), disconnect (`0x08009a0a`), and identification
(`0x08009a5c`), plus the separately gated USB audio branch at `0x0800929e`.
These are code/log references, not a decoded Lightning wire protocol. Capturing
the working cable's accessory negotiation is a useful next step for a digital
bridge; host-side USB captures of a DAC would not expose that Lightning link.

## Firmware evidence and reproducibility

The image is executable ARM Thumb firmware, not empty. The previous
[6F25 manifest](../validation/airpods-firmware-6F25-analysis.json) identifies
the matching current asset. New [comparison metadata](../validation/airpods-usb-firmware-comparison-20261126.json)
records official Apple download URLs, hashes, and historical coverage.

| Build | IO-extension SHA-256 | Coverage |
|---|---|---|
| 6F25 | `633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b` | Disassembly and 36 offline input combinations; all five descriptor variants built |
| 5E135 | `e42ceba4d1fefd07adb630851303e89189258e4b7f0e2c464715b3f379501cd8` | Same execution checks at independently located addresses |
| 3C16 | `1735aded250b3c3b08b5d9ce9498ee67f08990e38cb87848b3042830c3b4f4ba` | Limited static comparison; audio-manager branch references “USB audio not implemented” at `0x080097f4` |

Historical assets were downloaded from Apple using the records in
[AppleDB at 90110cef](https://github.com/littlebyteorg/appledb/tree/90110cef36e2825d4a9c4b0bf18bdd42ae051018/osFiles/Bluetooth%20Headset%20Firmware).
Both ZIP lengths and published MD5 values matched; 5E135 also matches its
published SHA-256. Local SHA-256 values are retained for all images. This was
an offline comparison, not a downgrade test or an exhaustive release survey.

The [analyzer](../research/airpods_firmware_usb.py) executes original instructions
under Unicorn 2.1.4, with flash at `0x08002000`, the `0x2538` initialized-data
bytes at file `0x75244` copied to `0x20000000`, and zero-filled remaining RAM.
It supplies a modeled `FLASH_OPTR` value and selected RAM state. It disables
the log mask so logging does not enter scheduler/time machinery. There are no
instruction patches, stubbed callees, USB calls, Bluetooth calls, or network
access. Each call has a 100,000-instruction and one-second limit. Unknown
firmware hashes are rejected.

```bash
python3 -m venv /tmp/airpods-fw-analysis
/tmp/airpods-fw-analysis/bin/pip install unicorn==2.1.4
# ioe1.bin is the extracted ioe1 entry from the matching Apple FTAB.
/tmp/airpods-fw-analysis/bin/python research/airpods_firmware_usb.py /path/to/ioe1.bin
python3 -m unittest discover -s tests
```

Results: [6F25](../validation/airpods-usb-emulation-6F25-20261126.json),
[5E135](../validation/airpods-usb-emulation-5E135-20261126.json).
All 42 repository tests passed, including six new firmware-hash/descriptor
validation tests. All 72 execution cases matched the reviewed branch logic;
the live configuration exactly matched the constructed variant-0 descriptor.
This is selected-function execution, not a complete boot, USB bus, SAI/DMA,
DSP, or acoustic simulation. Constructing an audio descriptor offline does not
demonstrate live enumeration or playback.

## The first gate is flash readout protection

The previous report described `0x080031c4` as consulting a board/type helper.
Further tracing identifies that helper, `0x080316e4`, as the STM32-style
`FLASH_OB_GetRDP`: it reads `FLASH_OPTR` at `0x40022020`, returns `0xaa` or
`0xcc` directly, and normalizes other values to `0xbb`. This matches
[ST's HAL implementation](https://github.com/STMicroelectronics/stm32l4xx-hal-driver/blob/master/Src/stm32l4xx_hal_flash_ex.c).

The predicate returns true for readout-protection Level 2 (`0xcc`). Otherwise
it attempts to read internal NV offset `0x33` and compare it with `0x81`.
However, the reviewed configuration reader explicitly refuses offset `0x33`,
so that fallback does not make the predicate true in these images.

At `0x08027aa0`, reads reject that predicate and enforce a 256-byte configuration
range. The writer at `0x08027adc` also rejects the predicate. At `0x08008c74`,
audio initialization reads **internal NV offset `0x35`** and sets RAM byte
`0x20004f26` only if the read succeeds and the value is 1. This field is not
Magic Keyboard/Trackpad HID pairing report `0x35`.

The observed short HID descriptor is consistent with the Level-2 branch.
The headset's physical option register was **not directly read**; its RDP
state is an inference from the reviewed code and observed descriptor.

Changing RDP is not a reversible audio preference. ST documents Level 2 as
irreversible on this MCU family, with debug and option-byte modification
disabled. It still permits main-flash operations by code executing from flash;
it does not mean all firmware updates are impossible.
See [ST's reference manual, flash readout protection](https://www.st.com/resource/en/reference_manual/dm00083560-stm32l4x5-and-stm32l4x6-advanced-arm-based-32-bit-mcus-stmicroelectronics.pdf).
No option-byte operation was attempted.

## The second gate: no startup selection of an audio variant

The real selector at `0x0801bd78` produces:

| Modeled RDP | Console lock | Selected variant | USB functions |
|---|---|---|---|
| `0xaa` or `0xbb` | Either | 3 | HID + two CDC serial functions |
| `0xcc` | Locked | 0 | HID only; matches the live device |
| `0xcc` | Unlocked | 4 | HID + one CDC serial function |

For each RDP/lock pair, we tested NV `0x35` values 0, 1, and 255, both with
normal audio initialization and with the runtime audio flag forcibly set to 1
**inside the emulator only**. All 36 cases per build still select 0, 3, or 4.
On RDP `0xaa`/`0xbb`, NV=1 really does set the runtime flag; that still does not
select an audio descriptor. The audio initializer returns zero in every case.

The selector's log also passes a literal zero for “Audio %d.” Its reviewed
assignment branches never assign 1 or 2. Four literal references to the variant
global were found: descriptor construction, endpoint setup, a variant test,
and initialization. That search is supporting evidence, not proof against every
computed pointer, indirect write, exploit, or unreviewed boot mode.

The 5E135 selector at `0x0801bd54` has the same behavior. Thus an older 5E135
image does not offer an obvious flag-only enable path. The limited 3C16 review
also supplies no working alternative; absence of the newer descriptor template
and a not-implemented log are not a complete analysis of that older image.

## What the dormant audio implementation describes

Executing the actual descriptor builder at `0x0801bb84` with hypothetical
variant values gives:

| Variant | Configuration bytes | Interface count | Functions |
|---|---:|---:|---|
| 0 | 41 | 1 | Vendor HID |
| 1 | 225 | 4 | HID + UAC1 playback/capture |
| 2 | 278 | 6 | HID + UAC1 playback/capture + CDC |
| 3 | 147 | 5 | HID + two CDC functions |
| 4 | 94 | 3 | HID + CDC |

The audio template is at `0x0806f458` in 6F25 and `0x0806f228` in 5E135.
Both describe PCM at one discrete rate, **48,000 Hz**:

| Direction | Interface / alternate | Channels | Sample container | Valid bits | Endpoint / max packet |
|---|---|---:|---:|---:|---|
| Computer to headset | 2 / 1 | 2 | 4 bytes | 24 | OUT `0x01`, 416 bytes |
| Headset to computer | 3 / 1 | 1 | 4 bytes | 24 | IN `0x81`, 208 bytes |

These fields follow the [USB Audio Type I format specification](https://www.usb.org/sites/default/files/frmts10.pdf).
They describe intended digital transport, not verified ADC/DAC precision,
microphone routing, sound quality, losslessness through the DSP, or a working
Linux interface. The 24 valid bits in a 32-bit container must not be reported
as 32-bit audio precision.

## Console unlock is not a USB audio unlock

The runtime console-lock getter is `0x080374a8`. Its string-comparison handler
at `0x08037444` can clear the runtime lock and schedule USB reinitialization.
The reviewed direct caller is the line-oriented input handler at `0x0802f800`,
called by the locked CLI path at `0x0802f9dc`. Its input ultimately comes from
the routing buffers via `0x0802f4d8` / `0x08006b04`.

This identifies a console input path, **not an exposed HID unlock report**.
No host-reachable console transport was established in this pass. Even a
successful console unlock would select variant 4 in the modeled retail branch,
which adds serial interfaces but not USB audio.

The `usb audio` shell handler at `0x0803dad4` prints its enable/disable message
**before** calling the configuration writer. It does not branch on the write's
return value before acknowledging completion. Consequently that message alone
would not establish that the setting was stored. The configuration gate and
independent USB selector would still need to be overcome.

## Pairing and live state

The [live verification](../validation/airpods-usb-followup-live-20261126.json)
still shows one configuration, one HID interface, and no USB Audio interface
at 12 Mb/s. Its entire 41-byte configuration equals the emulated variant-0
configuration. `usbhid` remains bound. Bluetooth remains paired, bonded,
trusted, and connected; `CablePairing` remains false and bluetoothd PID 1090
did not change. No active playback stream was present during this check.

The previously traced HID OUT callback is an empty success stub; the
selected-mode SET_REPORT helper is empty, and the reviewed GET_REPORT path
requires interface 2 while the exposed interface is 0. These do not provide a
Magic-style host-address/link-key exchange. No new cable pairing transport was
found. Existing Bluetooth pairing was not changed.

No firmware, option bytes, persistent preferences, bond keys, audio profiles,
or volumes were changed in this pass. No reset or reboot was performed. Only
the offline emulator contains hypothetical flag changes. Firmware binaries,
device identifiers, keys, and raw private captures are not committed.

The remaining direct-digital leads are a documented route to a different
descriptor/streaming startup path, or a bridge implementing the working audio
cable's Lightning accessory behavior. A host audio driver alone cannot activate
endpoints that this device configuration does not expose. The USB-DAC-to-audio-
cable chain provides a practical wired alternative while those leads remain open.
