# AirPods Max A2096: USB, AUX cable, and Lightning UART flow

This trace distinguishes the current USB-to-Lightning cable, the owner's
working Lightning-to-3.5 mm audio cable, and the diagnostic UART method
known from iPhones. It uses the hash-pinned 6F25 `ioe1.bin` and `rkos.bin`,
the earlier selected-function emulator result, and Dora's live USB
descriptors. The current cable has **not** delivered USB audio or a UART
console to Dora.

## Where the three paths separate

```mermaid
flowchart LR
    PC[Dora PCM] --> USB[Current USB cable]
    USB --> HID[A2096 HID interface]
    HID --> CTRL[EP0 vendor 0x40/0x41 and HID input]
    PC --> DAC[Optional USB DAC]
    DAC -->|3.5 mm analog| ADC[Apple Lightning audio cable ADC]
    ADC --> ID[Lightning accessory ID and pin routing]
    ID --> BEL[Belfield setup and digital audio link]
    BEL --> AUX[Headset AUX audio mode]
    UART[Diagnostic Lightning accessory] -->|special IDBUS response| PINS[Possible serial pin route]
    PINS --> SERIAL[External UART bridge and host serial port]
```

The optional USB DAC is a **separate hardware device**. It would convert
USB PCM to analog for the working Apple cable; it would not turn the
headset's present HID endpoint into a USB audio endpoint. Apple states that
the [Lightning-to-3.5 mm cable converts analog audio to digital](https://support.apple.com/en-euro/118295).
Its 3.5 mm side is an **analog input** to that cable. The cable's Lightning
side is an accessory path whose sample framing remains uncaptured.

## Current USB cable: observed host path

Dora enumerates one `05ac:1109` HID interface, class `03`, with interrupt
OUT `0x02` and IN `0x82`. No USB AudioStreaming interface, isochronous OUT
endpoint, USB audio sink, or USB serial interface appears in this
configuration. The [live transport result](../validation/airpods-usb-audio-gate-live-20261126.json)
and [controlled signal procedure](airpods-max-lightning-digital-audio-test.md)
record the check. The vendor callback at IO-extension `0x080359e8` handles
request codes `0x40` and `0x41`: a power bookkeeping call or fixed table
reply. Its reviewed branches have no call to the AUX selection routine at
`0x08008cec`. This is a bounded callback trace, not proof that no other
undocumented path exists anywhere in the image.

## Working AUX cable: control path traced in firmware

| Stage | Firmware evidence | What it establishes |
| --- | --- | --- |
| Lightning ID | IO-extension call `0x08016eec → 0x08018654`; cached-ID reader `0x080183f6` checks Tristar status, response `0x75`, then six ID bytes | The headset classifies an accessory through Tristar before changing pin routing. The owner's six ID bytes have not been captured. |
| Connector routing | `0x0801722a → 0x08017ade → 0x08017920` requests Mikey route mode 2; earlier modeled tests record different Tristar register writes for USB route mode 1 | The audio accessory route differs from the current USB route. Register values do not identify exact external pin voltages. |
| Accessory device info | RTKit `0x0009489e → 0x000aa324` sends the nine-byte Belfield FIFO query `00 02 00 c0 00 02 01 42 fd` and copies 27 response bytes | A separate internal peripheral exchange, not USB endpoint-zero traffic. The actual cable reply was not captured. |
| Product recognition | RTKit `0x000948aa–0x000948c4` reads a 16-bit ID at response offset `0x10` and compares it to `0xBA01` | `0xBA01` is a Belfield product ID in the modeled successful branch, not a USB PID or the six-byte Lightning cable ID. |
| Link setup | RTKit `0x000948dc → 0x000aa4a4` selects mode 4; packet builder `0x000aa73c` emits ten CRC-protected setup packets in the earlier emulator | Control setup is concrete, but packet meanings and the actual cable's behavior remain unverified. |
| Internal notification | RTKit `0x000953ce` sets B2P command `0x0506`; `0x0009547c → 0x000ad40c` sends the two-byte ID | This is an internal message between headset processors. |
| AUX request | IO-extension B2P dispatch `0x0801dabe → 0x08008cec`; `0x08008d2e–0x08008d3a` compares `0xBA01` then calls `0x08008cc0` with mode 3 | The audio manager requests AUX for that ID. It does not set the separate USB audio flag. |

The current [static call record](../validation/airpods-cable-static-6F25-20261126.json)
verifies the listed Thumb `BL` targets directly from both pinned binaries.
The [historical selected-function result](../validation/airpods-cable-emulation-6F25-20261126.json)
used synthetic peripheral replies for register writes, query buffering, and
setup packets. Neither result captures samples on the Lightning pins. The
actual cable's clock, frame layout, sample format, and control of volume
are still unknown, so audio quality over that digital link cannot be
measured from these records.

## The iPhone Lightning UART lead

The iPhone diagnostic method is real. Firsthand [Lightning IDBUS research](https://nyansatan.github.io/lightning/)
describes special accessory replies that route USB on one pair and debug
UART on another. A published [Pico DCSD implementation](https://github.com/amr-lounis/Pico-DCSD)
bridges that routed UART to a host USB CDC serial port. This requires an
accessory that can answer IDBUS and electrically handle the serial pins;
ordinary USB control transfers through a charging cable cannot change the
cable's identity or expose those pins to Dora.

The A2096 firmware contains `transport:enum<uart|usb>(uart)`, `usb serial`,
`debug uart`, and RTKit `UART0`/`UART1` strings. One rear-port handler at
`0x080172e2` requests route mode 4, and `0x0801730e` calls `0x0803751c`,
which stores a flag and reconfigures a local block. The state dispatch table
at `0x080170e2` reaches that handler for state 5. These bytes establish a
**candidate serial/debug branch**, but do not identify the required cable
ID, prove that the route is wired to Lightning UART on A2096, or establish
whether a console would accept input. The current USB descriptor has no
CDC serial function. The separate [console and USB audio gate trace](airpods-max-usb-vendor-console-reachability-20261126.md)
also found no host-reachable console through the current HID configuration.

A diagnostic serial route would be useful for observing startup and
accessory events if independently confirmed. UART is a console transport,
not a demonstrated PCM transport. It cannot be used as evidence that USB
audio or the Belfield sample link is enabled.

## Safe next measurement

The decisive test uses a **passive Lightning pass-through breakout** and
the working Apple audio cable. Capture both plug orientations, the actual
`0x74`/`0x75` IDBUS exchange, Belfield setup, then silence and a low-level
known signal on the routed data pins. A separately acquired, electrically
specified diagnostic cable could then test for UART output without making
firmware or option-byte changes. Pin mapping and logic voltage must be
measured before connecting a USB UART adapter. This trace did not drive
Lightning pins, send unknown USB OUT commands, or change the headset.
