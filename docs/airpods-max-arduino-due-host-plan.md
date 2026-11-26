# Arduino Due and MAX3421E host plan for AirPods Max A2096

This is the next USB investigation setup. The Arduino Due controls a
MAX3421E USB Host Shield over SPI; the shield becomes the USB host for the
USB-to-Lightning cable and AirPods Max. The computer connects to the Due's
programming port to collect serial logs. The exact shield revision and
power jumper layout are still unknown, so inspect them before stacking or
powering the board.

The [Arduino Due](https://docs.arduino.cc/hardware/due/) has its own USB OTG
connection and [3.3 V I/O](https://docs-content.arduino.cc/resources/datasheets/A000062-datasheet.pdf).
The [USB Host Shield 2.0 library](https://github.com/felis/USB_Host_Shield_2.0/blob/master/README.md)
lists the Due as supported for MAX3421E shields; that library controls the
**shield**, not the Due's native USB host. The [shield hardware manual](https://chome.nerpa.tech/usb-host-shield-hardware-manual/)
distinguishes the MAX3421E's 3.3 V supply from the USB port's 5 V VBUS.
Board revisions and clones differ in power selection and level shifting.

## Before attaching the headset

1. Record clear photos of both shield faces, the MAX3421E marking, any
   revision label, power jumpers, and the SPI/ICSP header. Identify the
   shield's actual SS and INT connections rather than assuming a clone
   matches the library defaults. The library's [generic official-board
   default](https://github.com/felis/USB_Host_Shield_2.0/blob/master/UsbCore.h)
   is SS pin 10 and INT pin 9.
2. Check the shield schematic or markings for 3.3 V Due I/O compatibility.
   Measure the shield's 3.3 V rail and USB connector VBUS with the headset
   disconnected. VBUS should be a stable USB 5 V supply; shield signals
   into Due I/O must stay within the Due's 3.3 V limit. Resolve any unknown
   jumper or backfeed path before connecting the headset.
3. Run the library's [`board_qc` example](https://github.com/felis/USB_Host_Shield_2.0/blob/master/examples/board_qc/board_qc.ino)
   with **nothing in the shield's USB
   port**. Confirm SPI communication and the MAX3421E revision, then attach
   an ordinary low-value USB test device and verify enumeration. This
   separates shield and power faults from AirPods behavior.
4. Disconnect the AirPods Max USB cable from Dora before attaching it to
   the shield. Use one USB host at a time. Keep the working Lightning-to-
   3.5 mm audio cable out of this first session.

## First AirPods session: bounded host probes

Normal USB enumeration necessarily sends standard `SET_ADDRESS` and
`SET_CONFIGURATION`; those are ordinary host setup steps. After enumeration,
the first research pass uses **IN requests only** and sends no vendor or
HID OUT command.

| Step | Capture | Expected Dora comparison |
| --- | --- | --- |
| Attach and enumerate | Bus speed, device/configuration/interface/endpoint descriptors, USB errors, reset and disconnect events | `05ac:1109`, release `9b0f`; one HID interface. Recheck rather than assuming firmware and descriptors stayed fixed. |
| Read fixed vendor tables once | EP0 `c0:41:0:4:40`, then `c0:41:0:5:90`; log return code, byte count and SHA-256 or exact bytes in a private local capture | 40-byte SHA-256 `d0c6e8140b20354828eee3016fc20c6721e09209a6446eca974cdbed612dfabe`; 90-byte SHA-256 `85bbe68782a28c15e8a3e17a36619cc0e6a8bc19a948daab1f768ed64ec8772b`. |
| Read standard HID descriptor | `GET_DESCRIPTOR` report descriptor and normal device status | Prior 24-byte vendor report descriptor; verify the actual result. |
| Monitor interrupt IN | Endpoint `0x82`, up to its advertised 64-byte packet size, for a short bounded interval | Record data and NAK/timeouts separately; do not infer audio from interrupt traffic. |
| Finish | Repeat descriptors and two vendor reads, then disconnect | Compare hashes, identity and error count with the starting capture. |

The [prior Dora USB results](../validation/airpods-usb-cli-live-20261126.json)
and [two later zero-length OUT results](../validation/airpods-usb-safe-out-live-20261126.json)
provide the comparison. The known OUT tests can be considered only after
the shield passes the read baseline; they are not part of the first host
sketch. Avoid the firmware's `0x40/0x40` power case and speculative register,
firmware, reset or USB test-mode requests.

Log timestamps, setup bytes, USB status, returned length, and a bounded
response buffer. Keep raw descriptor strings, serials, and full payloads
locally; commit only sanitized hashes and observations. Stop the session if
VBUS sags, the Due resets, the shield becomes hot, the headset repeatedly
disconnects, or the USB identity changes unexpectedly.

## What this setup can establish

The shield gives us a **second USB host** with exact control over the
requests it originates. It can compare enumeration and vendor/HID replies
against Dora and test whether behavior depends on the host. It is not a
passive USB sniffer between Dora and the headset. It cannot observe the
Lightning connector's IDBUS exchange or the working audio cable's Belfield
sample link, because those are on the headset side of the Lightning plug.
Those measurements need a properly specified inline USB analyzer or a
Lightning pass-through breakout, respectively. The [USB/AUX/UART flow](airpods-max-usb-aux-uart-flow-20261126.md)
keeps these transports separate.

## Next implementation input

The shield's manufacturer/revision, both-face photos, jumper positions,
and measured idle VBUS and 3.3 V rail will let us select the correct power
and pin configuration. Then we can build and compile a Due sketch against
the specific MAX3421E library version, with only the bounded IN probe list
above enabled for the first headset connection.
