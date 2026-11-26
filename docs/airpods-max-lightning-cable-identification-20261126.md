# Lightning audio cable identification and digital-bridge research

The A2096 firmware has a concrete accessory-audio path: Lightning cable ID,
connector routing, a **Belfield device-info exchange**, recognition of product
ID **`0xBA01`**, and selection of **AUX** audio. Selected functions and setup
packets have now been reproduced offline from the matching 6F25 firmware.
**Direct digital audio from Dora through an ordinary USB-to-Lightning cable
has not been enabled.** This analysis identifies work needed for a custom
digital bridge; it does not establish a working bridge or its audio quality.

The owner's working Lightning-to-3.5-mm cable remains the hardware reference.
Its six-byte Lightning ID and actual audio-link traffic have **not** been
captured. Synthetic inputs below must not be mistaken for that capture.

## Evidence and reproducibility

This follows the [USB descriptor and enable-gate analysis](airpods-max-usb-audio-gates-20261126.md).
It uses the same Apple A2096 6F25 asset and hashes in the
[firmware manifest](../validation/airpods-firmware-6F25-analysis.json).
The original asset is available from [Apple's firmware CDN](https://updates.cdn-apple.com/2025/patches/072-38810/B3F9E44D-5D4F-4DC2-BB01-5F50AC89D5BD/com_apple_MobileAsset_MobileAccessoryUpdate_A2096_EA/3c73cf9dde60440233ed1b2cb2207c0912b13305.zip).
No firmware binary is included in this repository.

| Component | SHA-256 | Address convention |
| --- | --- | --- |
| `ioe1.bin` | `633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b` | Thumb image base `0x08002000` |
| `rkos.bin` | `09b9957a5b906d7dae62def086bd0422d926e655691096b118c0539e89ba3780` | Thumb image base zero; addresses below are file offsets too |

The [new analyzer](../research/airpods_firmware_cable.py) requires those exact
hashes. It executes original instructions with explicitly recorded hooks for
Tristar transfers, event posting, Belfield register access, logging, and
delays. These hooks supply synthetic peripheral responses. The RTKit image's
RAM is zeroed except for the reviewed enable bit; the tool does not boot a
complete headset. Code bytes are not patched. Calls have instruction and time
limits, and unmodeled register reads fail rather than invent responses.

```sh
python3 -m venv /tmp/airpods-cable-analysis
/tmp/airpods-cable-analysis/bin/pip install unicorn==2.1.4
/tmp/airpods-cable-analysis/bin/python research/airpods_firmware_cable.py \
  /path/to/6F25/components/ioe1.bin /path/to/6F25/components/rkos.bin
AIRPODS_FIRMWARE_DIR=/path/to/6F25/components \
  /tmp/airpods-cable-analysis/bin/python -m unittest discover -s tests -v
```

The [recorded results](../validation/airpods-cable-emulation-6F25-20261126.json)
contain 24 experiments: five cached-ID cases, four pin-routing cases, eight
audio-ID cases, six device-info cases, and one mode-4 setup case. All **54
repository tests passed**, including six tests that execute the original
firmware and six new packet/hash tests. Without `AIRPODS_FIRMWARE_DIR`, the six
firmware-dependent tests skip; packet and existing tests remain usable.

## Two distinct identification layers

```mermaid
flowchart TD
    A[Lightning plug identification] -->|IDBUS request 0x74 / response 0x75| B[Tristar: six-byte cable ID]
    B --> C[Rear-port classification and connector routing]
    C --> D[Mikey connection event]
    D --> E[Belfield device-info query]
    E -->|27-byte info buffer; product ID at offset 16| F[Product ID 0xBA01]
    F --> G[Belfield setup mode 4]
    F -->|Internal B2P command 0x0506| H[IO-extension audio manager]
    H --> I[Requested audio mode 3: AUX]
```

The diagram joins statically traced call sites with individually emulated
functions. It is not an end-to-end replay of a real cable attachment.

These numbers belong to different namespaces:

| Value | Meaning in this analysis |
| --- | --- |
| Six bytes following `0x75` | Lightning accessory identity used by rear-port logic |
| `0xBA01` | Separate 16-bit product ID extracted by the Belfield path |
| `0x0506` | Internal B2P command carrying that 16-bit ID |
| Audio mode `3` | AUX in the IO-extension audio-manager state table |
| Belfield mode `4` | A different enum; its CLI label is `source` |
| USB `05ac:1109` | Headset's host-visible USB vendor/product IDs |

Neither `0xBA01` nor `0x0506` is a newly discovered USB HID command.

## Layer 1: Tristar, IDBUS, and connector routing

Public [Lightning research by nyansatan](https://nyansatan.github.io/lightning/)
describes IDBUS negotiation on the connector's ID pins, before the controller
routes other interfaces. It reports request `0x74`, response `0x75`, and generic
six-byte examples `10 0c 00 00 00 00` for USB and `04 f1 00 00 00 00` for certain
headphone accessories. Those examples are context, **not this owner's cable ID**.
The matching A2096 firmware independently corroborates the request/response
and six-byte read structure.

The cached-ID reader at IO-extension `0x080183f6` performs these operations:

1. Read Tristar register `0x0c`; require connection bit 7.
2. Read register `0x20`; require response type `0x75`.
3. Read six bytes beginning at register `0x21`; return success only if the
   modeled register transfer succeeds.

Its helpers are `0x08018318` and `0x080183da`, calling transfer routine
`0x08003eb4` with bus argument `1` and address argument `0x34`. The latter is
recorded as the driver's argument, without assuming a 7-bit versus 8-bit
address convention. This is the headset's internal register interface, not a
host USB control request.

The rear-port fallback at `0x08016ede` passes the constant **`74 00 01`** at
`0x0806f2e8` to transaction routine `0x08018654`. The cached response lives in
rear-port state `0x20006008 + 0x30`, with the six ID bytes at `+0x31`. At
`0x08016efc`, the code tests bits in the first and third ID bytes. After earlier
tests, first-byte bit 2 leads through `0x0801718a` to `0x08017358`; USB-like
bits `0x18` take a different branch. The full six-byte ID classification is
not yet decoded.

The routing routine at `0x08017920` produces different Tristar writes for USB
mode 1 and Mikey mode 2. The latter is called by `0x08017228`, followed by the
firmware log string **`Mikey connect`**. The USB path at `0x08017090` chooses
mode 1 or 3 depending on rear-port state.

| Mode exercised | Orientation | Register `0x02` | Register `0x01` |
| --- | --- | --- | --- |
| 1, USB path | 1 | `b8` | `89` |
| 2, Mikey path | 1 | `38` | `0b` |
| 1, USB path | 2 | `8b` | `98` |
| 2, Mikey path | 2 | `83` | `b0` |

These values were obtained by executing the actual routine with orientation
status `0x80`/`0xc0`, rear state `+0x24 = 0`, and forced route application.
Helpers `0x08018474` and `0x080184b4` swap nibbles for orientation 2.
The table proves different controller configurations under those inputs; it
does not identify every physical pin or establish the audio signaling voltage.

## Layer 2: Belfield device-info exchange

RTKit `rkos` contains **`belfieldGetDeviceInfo`** at `0x000aa324` (name string
at `0x000d94a8`). The connection path calls it at `0x0009489e`. The function
uses a separate peripheral register interface:

| Address | Observed use |
| --- | --- |
| `0x000aa1bc` | Write one byte to a peripheral register |
| `0x000aa294` | Read a peripheral status/FIFO byte |
| Peripheral `0x400004` | TX FIFO writes |
| Peripheral `0x400006` | Receive-available check |
| Peripheral `0x400002`, bit 0 | Stop condition before RX read |
| Peripheral `0x400007` | RX FIFO byte |

The hardware-access routines use a local device object and transfer method;
these addresses are neither USB endpoints nor a host-accessible memory map.

With its enable bit set, the original function configures the peripheral,
writes the following nine bytes into the TX FIFO, and waits:

```text
00 02 00 c0 00 02 01 42 fd
```

It discards the first **15** bytes read from RX, copies the following **27**
into a device-info buffer, and can continue draining up to **117 total RX
bytes**. It then writes a separate seven-byte cleanup sequence:

```text
00 00 00 02 00 60 01
```

The 27-byte buffer is copied to `0x20049c0c`. Its caller at `0x000948aa`
extracts the little-endian 16-bit value at **offset `0x10`** and compares it
to `0xBA01` at `0x000948be`. The synthetic fixture places bytes `01 ba` there
and reproduces that buffer exactly. This proves the offset and copy logic,
not the actual cable's response contents.

An important negative result: **return value zero is insufficient evidence
of successful identification**. Empty RX, truncated RX, and the modeled stop
condition all return zero with missing portions of the buffer left zeroed.
The disabled case returns `0x80000008` before peripheral writes. A real probe
would need both the response bytes and the downstream product-ID check.

The two delay arguments in the query are `6000` and `12000`; the harness
records them without waiting. Their physical timing units have not been
established here. The nine-byte query and seven-byte cleanup are **FIFO
contents**, not verified complete waveforms on the Lightning connector.

## Product recognition, setup packets, and CRC

When the ID is `0xBA01`, RTKit calls `0x000aa4a4(4, 0, 0)` at `0x000948dc`.
The command parser at `0x00099b04` labels mode 4 `source` and mode 3 `sink`,
through helper `0x000cb086`. These names do not by themselves identify which
endpoint is the audio source on the external link.

Executing mode 4 with the modeled peripheral records **ten** packets written
to the TX FIFO, plus local register configuration. Their three-byte payloads
are, in order:

```text
03 00 02    03 01 15    13 03 34    13 04 34    53 03 0a
53 04 0b    03 03 04    03 04 04    03 12 01    03 00 00
```

The first nine are built from the table at `0x000d1a4e`; the last uses the
table at `0x000d1a72`. Original packet builder `0x000aa73c` turns each into:

```text
00 04 ff c0 00 04  [three payload bytes]  [CRC high] [CRC low]
```

For example, the first complete FIFO packet is:

```text
00 04 ff c0 00 04 03 00 02 0d 6f
```

The builder's checksum table at `0x000d363a` matches all **256** entries of
reflected CRC-16 polynomial **`0xA001`**, initial value zero, no final XOR.
CRC bytes are emitted **high byte first**. An independent implementation
checks all ten generated packets and the query (`42 fd`). The validator
also rejects every single-bit corruption of the query and first setup
packet, all their nonempty truncations, and the different cleanup structure.

The analyzer preserves the full register-write order and packets. It does
**not** assign undocumented meanings such as sample rate or bit depth to
these three-byte payloads, interpret `ff` as an address, or treat setup
packets as audio samples. Those require additional evidence.

After identification, RTKit sends the two-byte product ID using internal B2P
command `0x0506` (`0x000953ce`, send at `0x0009547c`). The IO-extension
dispatcher routes that command to `0x08008cec` via `0x0801daba`.
That routine caches the ID and requests audio mode **3 = AUX** for `0xBA01`.
Control IDs `0xBA00`, byte-swapped `0x01BA`, and zero do not select AUX;
wireless mode is preserved for those controls when already selected.

The USB-audio flag at `0x20004f26` stays **zero** in all eight audio-ID
experiments. AUX selection does not activate USB Audio Class. Event posting
is intercepted by the harness, so the experiment does not assert that real
sample streaming begins merely because the requested mode changed.

## What this means for emulating the cable over USB

A software-only solution using the current USB connection still lacks a
demonstrated transport. The cable-identification reader talks to Tristar;
the accessory-audio setup talks to Belfield; and connector routing differs
from USB. Sending `74`, `75`, `01 ba`, `0x0506`, or the FIFO packets as USB HID
reports would mix unrelated interfaces. The previously inspected HID paths
do not supply a demonstrated host bridge to them.

A **custom USB audio bridge** remains a plausible research design:

```mermaid
flowchart LR
    PC[Dora: USB audio / PCM] --> BR[Custom bridge: USB endpoint and Lightning accessory logic]
    BR --> ID[IDBUS identity and orientation handling]
    BR --> LINK[Accessory control and digital audio link]
    ID --> MAX[AirPods Max]
    LINK --> MAX
```

This would replace the analog conversion with a digital source only if it
implements the accessory's actual link. An ordinary charging cable has not
been shown to provide that programmable behavior. The current evidence
establishes neither impossibility of a future software route nor feasibility
of a particular MCU/FPGA bridge.

The next decisive measurement is a **passive capture of the working cable**:

1. Use a Lightning pass-through breakout with the working cable and headset.
   Record both plug orientations and the IDBUS request/reply, including the
   exact six-byte identity. Verify pin mapping and voltage before probing.
2. Capture link setup after identification. Compare the query and ten setup
   packets above against the observed traffic, accounting for the peripheral's
   wire framing. Determine whether any further authentication takes place.
3. Capture silence and a known, low-level audio signal. Establish the physical
   signaling, clock ownership, frame format, channel order, sample rate,
   sample width, and startup/flow-control behavior.
4. Only then implement a bridge and measure playback, dropouts, latency, and
   sample fidelity. The dormant USB descriptor's 24-bit/48-kHz format is **not
   evidence** that the accessory link uses that format.

The [iFixit teardown](https://www.ifixit.com/Teardown/AirPods%2BMax%2BTeardown/139369)
identifies an STM32L496QG and a Cirrus CS46L10A0 among the headset's chips.
It does not establish the Belfield driver-to-chip mapping or this cable's
wire protocol; those remain unverified here.

This pass performed offline analysis and read-only host inspection. It made
no headset configuration writes, firmware changes, option-byte changes,
Bluetooth restarts, or playback tests. Firmware binaries, device identifiers,
pairing material, and private captures are excluded from the committed data.
The portable Magic keyboard/trackpad pairing tool remains separate from this
AirPods research.
