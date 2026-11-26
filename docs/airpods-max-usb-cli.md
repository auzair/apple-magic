# AirPods Max Lightning USB CLI

The unified [CLI](../research/airpods_usb.py) runs against one connected
Lightning AirPods Max A2096 (`05ac:1109`). It groups the experimental USB
interface into discovery, documented requests, live reads, active monitoring,
explicit writes, local journals, and offline firmware analysis. It uses only
Python's standard library for live USB work on Linux. The older
[`airpods_usb_vendor_live.py`](../research/airpods_usb_vendor_live.py) flags
remain available for existing commands.

```sh
cd /home/uzair/apple-magic
python3 research/airpods_usb.py --help
python3 research/airpods_usb.py requests
python3 research/airpods_usb.py requests --name vendor_os_4
sudo python3 research/airpods_usb.py status
sudo python3 research/airpods_usb.py read
```

`requests` shows exact USB setup fields, plain-language purpose, firmware
code sites, audit outcome, and the previous live result. `requests --group vendor` shows
the seven exact vendor audit cases; `usb` and `hid` select the seven additional
standard read probes. Add `--json` for machine-readable output. `status`
reads the current USB identity and driver without transferring a request;
`--private` includes the local serial and USB location.

## Live reads and monitoring

`read` sends the two previously verified vendor IN requests by default.
Named requests override the default group. Profiles `verified`, `vendor`,
`usb`, `hid`, and `all` are available; `all` includes the index 6 stall case.
`read` and `monitor` reject OUT requests. Every capture gets a new root-only
JSON journal automatically, or you may choose a new absolute path with
`--journal`.

```sh
sudo python3 research/airpods_usb.py read hid_report_descriptor
sudo python3 research/airpods_usb.py read --group all --json
sudo python3 research/airpods_usb.py monitor vendor_os_4 vendor_os_5 \
  --samples 10 --interval-ms 1000
sudo python3 research/airpods_usb.py journals list
sudo python3 research/airpods_usb.py journals show /var/lib/apple-magic/airpods-research/usb-EXAMPLE.json
sudo python3 research/airpods_usb.py journals show /var/lib/apple-magic/airpods-research/usb-EXAMPLE.json --raw
```

Monitoring here means **sending repeated IN requests**, not sniffing other
host traffic, USB endpoints, Bluetooth, Lightning IDBUS, or audio. The
per-request timeout is 100–1000 ms, samples are 1–100, and the delay between
samples is 0–10000 ms. The printed capture summary contains setup fields,
lengths or USB errors, timing, and hashes. The raw journal includes response
bytes, the serial, and USB location. It stays on the capture host in
`/var/lib/apple-magic/airpods-research/` with a root-owned `0700` directory
and `0600` files. `private_raw_journal_host` names that host, which was Dora
in the live tests. `journals show` is sanitized by default; `--raw` prints
the full private record locally. Neither raw journals nor firmware images
are stored in Git.

## Explicit OUT and arbitrary control requests

`send` selects exactly one **named OUT** case. `control` accepts an
endpoint-zero setup packet. Standard mode caps `wLength` at 256 bytes.
`--authorized` accepts the USB setup field's full 0–65535 byte range and
allows an explicitly specified OUT request without a second `--allow-out`
flag. The five fields
are `bmRequestType:bRequest:wValue:wIndex:wLength`; the first four are hex,
and the byte count is decimal. The high bit of `bmRequestType` marks IN.
That range is accepted by the parser; [Linux usbfs may impose a smaller
transfer limit](https://www.kernel.org/doc/html/latest/driver-api/usb/usb.html).
Only a 512-byte requested IN length and zero-length OUT were tried here.

```sh
# A custom IN request, live-tested with a 40-byte reply.
sudo python3 research/airpods_usb.py control c0:41:0:4:40

# These zero-length descriptor selections were later run live.
sudo python3 research/airpods_usb.py send vendor_os_4_out --authorized
sudo python3 research/airpods_usb.py send vendor_os_5_out --authorized

# An equivalent raw setup form; this command was not run live.
sudo python3 research/airpods_usb.py control 40:41:0:4:0 --allow-out

# Binary OUT payloads can be read from a local file to avoid shell history.
sudo python3 research/airpods_usb.py control 21:09:0201:0:2 \
  --data-file /path/to/two-byte-payload.bin --allow-out

# Direct authorized mode; this example is a read and was not sent live.
sudo python3 research/airpods_usb.py control c0:41:0:4:4096 --authorized
```

The CLI checks that the payload length equals `wLength`, never batches an
OUT request with another request, and never repeats OUT via `monitor`.
Authorized mode permits per-request timeouts from 1 to 30000 ms and up to
1000 active IN monitor samples. It still targets exactly one `05ac:1109`
headset, logs privately, and rebinds `usbhid` after each capture. It does
not issue USB reset or firmware flashing ioctls. To preserve enumeration,
it also withholds standard `SET_ADDRESS`, `SET_CONFIGURATION`,
`SET_INTERFACE`, `SET_DESCRIPTOR`, and USB electrical test mode even in
authorized mode. **An arbitrary vendor or class OUT request
can still change headset state; no software mode can guarantee that an
unknown vendor command is harmless.** We validated authorized mode's parser
and request selection offline, without sending an OUT request to the unit.
An OUT request can change device state, including when its data length is
zero. The named power case uses **synthetic offline values** and is not a
recommended setting. The arbitrary control interface exposes USB setup
packets; it does not make internal Belfield, console, pairing, or firmware
messages accessible over the current HID configuration.

## Additional 6F25 firmware analysis

The current [static sweep](../validation/airpods-usb-static-sweep-6F25-20261126.json)
is reproducible with the unmodified `ioe1.bin` SHA-256
`633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b`.
The CLI reads firmware bytes and reconstructs the already traced branches
at `0x080359e8` and `0x0801aa9c`. It does not execute firmware or install
emulator hooks. A raw byte inspection also works on an unknown image when
an offset is supplied; it makes no 6F25 semantic claim for that image.

```sh
python3 research/airpods_usb.py firmware inspect /path/to/6F25/ioe1.bin
python3 research/airpods_usb.py firmware audit \
  /path/to/6F25/ioe1.bin --sweep
python3 research/airpods_usb.py firmware inspect /path/to/other/ioe1.bin \
  --offset 0x339e8 --length 128
```

`--disassemble` optionally decodes the byte window with Capstone; otherwise
firmware inspection needs no extra Python package. The earlier
[intercepted emulation result](../validation/airpods-usb-vendor-sweep-6F25-20261126.json)
is retained as historical evidence, not run by the current CLI.

The static reconstruction enumerates all 256 `bRequest` values for `bmRequestType=0x40` and
`0xc0` at `wIndex=4`, plus all 256 `wIndex` values for `bRequest=0x41` in
both directions. It also tested 18 response lengths and seven cached power
transitions. Within this callback, only codes `0x40` and `0x41` reached
non-stall branches at the selected fields. Request `0x41` selected tables
only for indices 4 and 5; the other 254 indices stalled in each direction.
The response length is capped at 40 or 90 bytes. The callback checks
`bRequest` at `0x080359ee–0x080359f6` and the `0x41` index at
`0x08035a0e–0x08035a16`. The callback itself does not inspect direction;
the USB stack may enforce it before or after this function.

The power helper `0x0801aa9c` compares **each new field against its stored
field** and returns early if either is unchanged (`0x0801aaa4–0x0801aaae`).
Only when both fields differ does it store both and post event `0x05000007`
(`0x0801aab0–0x0801aabc`). This refines the earlier seven-case audit, which
only showed the event for one nonzero test pair. It does not show an audio
control route.

The current 24-byte USB HID report descriptor appears once in 6F25
`ioe1.bin` at offset `0x76544` (flash address `0x08078544`) and exactly
matches the previous live Dora read. It advertises report ID 1 with a
64-byte Input payload and no Feature or Output reports. It does not prove
that Input report 1 can be retrieved through GET_REPORT; the live request
timed out. This static match and the single live HID interface do not expose
USB Audio Class or a direct USB PCM path.

This is pinned branch reconstruction, not an exhaustive image-wide
command inventory or a complete USB stack. The static sweep sent no device
request. The later live OUT tests below did not reset, flash, or enable USB
audio.

## Live Dora verification

The [sanitized live result](../validation/airpods-usb-cli-live-20261126.json)
records lengths, hashes, setup fields, and driver rebinding without raw
bytes, the serial, or USB location.

The new `read` command returned the same 40- and 90-byte vendor replies and
SHA-256 hashes as the offline descriptor tables. Three monitor samples of
both replies were identical; each run verified that `usbhid` rebound. The
default automatically generated a new private journal with mode `0600`.
`journals show` successfully summarized both a new capture and the older
schema-1 capture without printing raw bytes or the serial.

Two additional **IN-only** controls tested setup fields directly:

| Setup | Live result | Interpretation |
| --- | --- | --- |
| `c0:41:ffff:4:40` | 40 bytes, SHA-256 `d0c6e8140b20354828eee3016fc20c6721e09209a6446eca974cdbed612dfabe` | `wValue=0xffff` returned the same index-4 table as `wValue=0` |
| `c0:41:0:4:8` | 8 bytes, SHA-256 `03b1224550b842a8a5fd7ded4e3922f71c95ff0cb8b75338c5b7a493ddf8e8d1` | Matched the first eight bytes of the offline table |

Both transfers completed with the HID driver rebound. This validates these
two specific read requests on the current headset; it does not establish
general behavior for other values, directions, or firmware builds.

After authorized mode was added, the [sanitized authorized read](../validation/airpods-usb-authorized-live-20261126.json)
requested 512 bytes from `c0:41:0:4`; the headset returned the known 40-byte
table with the same SHA-256 hash. `usbhid` rebound and the device still
enumerated as `05ac:1109` with one HID interface. No authorized OUT request
was sent during that read validation.

## Live zero-length vendor OUT tests

With the user's authorization, Dora sent the two reviewed `0x40/0x41`
**OUT** requests once each, using `--authorized`, `wValue=0`, and no data
payload. They selected descriptor indices 4 and 5. The 6F25 callback's
reviewed branches use these indices to select fixed reply tables and do not
call the power helper or AUX audio manager. This is a bounded source finding;
unknown behavior elsewhere in the USB stack cannot be ruled out.

```sh
sudo python3 research/airpods_usb.py send vendor_os_4_out --authorized --json
sudo python3 research/airpods_usb.py send vendor_os_5_out --authorized --json
```

| Setup | Observed result | Post-check |
| --- | --- | --- |
| `40:41:0:4:0` | Success, 0 bytes, 0.295 ms | `usbhid` rebound; index-4 IN reply unchanged |
| `40:41:0:5:0` | Success, 0 bytes, 0.301 ms | `usbhid` rebound; both IN replies unchanged |

After both, `05ac:1109` still enumerated with release `9b0f`, one HID
interface and `usbhid`. The 40- and 90-byte IN replies retained their
original SHA-256 hashes. The Bluetooth audio sink remained present; the USB
audio gate remained false. The owner subsequently unplugged the Lightning
cable and reported normal headset operation. No audible or acoustic check
was made during the transfers. The
[sanitized run record](../validation/airpods-usb-safe-out-live-20261126.json)
omits the serial, USB path, Bluetooth address, raw responses, and root-only
journal paths. These results establish only the behavior of these two
zero-length transfers on this connected unit. They do not make arbitrary
vendor OUT requests safe or expose a PCM path.

## Controlled USB audio test

The [`audio` commands](airpods-max-lightning-digital-audio-test.md) inspect the
current USB interface and PipeWire sinks, create a quiet PCM test file, and
permit playback only when a matching A2096 USB AudioStreaming OUT endpoint
and USB sink exist. The current HID-only Lightning connection fails that
gate, so it does not send PCM or play through another audio path.
The [USB, AUX, and UART trace](airpods-max-usb-aux-uart-flow-20261126.md)
maps the current cable, working analog-input cable, and diagnostic serial
lead to their separate firmware branches.
