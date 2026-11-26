# AirPods Max USB control: private local tool

For the newer command-oriented interface and expanded firmware sweep, see
the [AirPods Max USB CLI](airpods-max-usb-cli.md). The commands below remain
available for existing workflows.

`research/airpods_usb_vendor_live.py` runs on Linux against one attached
Lightning AirPods Max A2096 (`05ac:1109`). It sends USB endpoint-zero control
requests through usbfs, records complete response bytes and errors in a
root-only JSON journal, and restores the headset's `usbhid` driver afterward.
It is an experimental research interface, not a USB audio driver.

## What `private_raw_journal_host` means

The summary's `private_raw_journal_host` is the machine that holds the
**unsanitized** journal. For the measured capture, it is `dora`. The matching
`private_raw_journal_path` is a path **on that host**, not a download link.
The journal contains raw USB bytes and local identifiers including the device
serial and USB location. The tool creates the output with mode `0600` inside
a root-owned directory without group or other access; it refuses to overwrite
an earlier journal. No raw journal is committed to this repository. Use
`sudo ... --view` locally to see it.

## On Dora

The checkout is `/home/uzair/apple-magic`; `/home/uzair/research` and
`/home/uzair/tests` point into it. With the headset connected by Lightning:

```sh
cd /home/uzair/apple-magic
python3 research/airpods_usb_vendor_live.py --catalog
sudo python3 research/airpods_usb_vendor_live.py --status --private
sudo python3 research/airpods_usb_vendor_live.py --list-journals
sudo python3 research/airpods_usb_vendor_live.py \
  --view /var/lib/apple-magic/airpods-research/usb-vendor-live-20261126-raw.json
```

For a new capture, use a **new absolute output filename** each time:

```sh
sudo python3 research/airpods_usb_vendor_live.py \
  --raw-output /var/lib/apple-magic/airpods-research/vendor-read-001.json
```

The default sends only the two live-verified descriptor reads,
`0xc0/0x41` at `wIndex=4` and `5`. The printed summary contains lengths,
SHA-256 hashes, timing, errors, and the journal location; raw bytes remain
in the private journal. For a bounded **active** monitor, repeat selected
requests with a delay:

```sh
sudo python3 research/airpods_usb_vendor_live.py \
  --select vendor_os_4 --select vendor_os_5 \
  --repeat 10 --interval-ms 1000 \
  --raw-output /var/lib/apple-magic/airpods-research/vendor-monitor-001.json
```

This samples responses by sending new requests. It does **not** passively
sniff other host traffic, Lightning accessory signaling, Bluetooth, or audio.
`--timeout-ms` is 100–1000; `--repeat` is 1–100; `--interval-ms` is 0–10000.
The journal records every iteration, including USB errors or stalls.

## Request coverage and exact setup fields

`--catalog` lists the seven cases in the
[6F25 vendor callback audit](airpods-max-usb-vendor-console-reachability-20261126.md)
and common standard USB/HID reads. The seven include the two successful
descriptor IN cases, an index 6 IN case that stalled offline, the power
bookkeeping OUT case using **offline test values** `wValue=120` and
`wIndex=240`, two zero-length descriptor OUT cases, and request `0x42` that
stalled offline. “Offline” means the original callback was run in an emulator;
these cases were not all tested on the headset. The power values are test
inputs, not a recommended setting.
The linked audit has the **complete seven-row request list** with exact
`bmRequestType`, `bRequest`, `wValue`, `wIndex`, `wLength`, and each offline
result. The CLI returns those same setup fields and outcomes as JSON.

The other seven catalog entries are **standard USB/HID probes**, included
for live interface characterization rather than the vendor callback audit:

| CLI name | `bmRequestType` | `bRequest` | `wValue` | `wIndex` | `wLength` |
| --- | --- | --- | --- | --- | --- |
| `device_status` | `0x80` | `0x00` | `0x0000` | 0 | 2 |
| `configuration` | `0x80` | `0x08` | `0x0000` | 0 | 1 |
| `interface` | `0x81` | `0x0a` | `0x0000` | 0 | 1 |
| `hid_report_descriptor` | `0x81` | `0x06` | `0x2200` | 0 | 256 |
| `hid_protocol` | `0xa1` | `0x03` | `0x0000` | 0 | 1 |
| `hid_idle_report_1` | `0xa1` | `0x02` | `0x0001` | 0 | 1 |
| `hid_input_report_1` | `0xa1` | `0x01` | `0x0101` | 0 | 65 |

Read profiles select only IN requests. `--profile vendor` defaults to the
two live-verified reads. `--profile usb`, `--profile hid`, and `--profile all`
select read requests in those groups; `all` also includes the index 6 case,
which may stall. Use `--select NAME` one or more times to choose exact catalog
requests. USB and HID requests can have device-specific behavior.

For any endpoint-zero setup packet, use:

```sh
sudo python3 research/airpods_usb_vendor_live.py \
  --control c0:41:0:4:40 \
  --raw-output /var/lib/apple-magic/airpods-research/raw-in-001.json
```

The fields are `bmRequestType:bRequest:wValue:wIndex:wLength`; the first
four are hexadecimal, and the final byte count is decimal. Length is limited
to 256 bytes. A raw request runs alone unless `--select` is also given.
The high bit of `bmRequestType` sets IN versus OUT. The interface supports
standard, class, and vendor control requests that fit these bounds; it cannot
make an inaccessible firmware path reachable.

OUT requests require **one exact request** plus `--allow-out`. When the
length is nonzero, provide exactly that many bytes with `--out-hex`. For
example, this sends the zero-length `0x41` OUT case from the offline audit:

```sh
sudo python3 research/airpods_usb_vendor_live.py \
  --select vendor_os_4_out --allow-out \
  --raw-output /var/lib/apple-magic/airpods-research/vendor-out-001.json
```

The tool never includes OUT requests in a profile or active monitor by
default. Sending an OUT request can change headset state. Even a zero-length
request can do so; choose it only when you intend that exact experiment.

## Verification and limits

The offline CLI tests run with:

```sh
python3 -m unittest discover -s tests -p test_airpods_usb_vendor_live.py -v
```

On Dora with the headset attached, a two-iteration default capture returned
40 and 90 bytes on both iterations, with both hashes matching the offline
firmware tables. A separate `--profile all` **IN-only** sweep returned:

| Request | Live result |
| --- | --- |
| Vendor `0x41`, index 4 / 5 | 40 / 90 bytes; offline hashes match |
| Vendor `0x41`, index 6 | USB pipe stall (`EPIPE`, errno 32) |
| USB device status / configuration / interface | 2 / 1 / 1 bytes |
| HID report descriptor | 24 bytes |
| HID protocol / idle | 1 / 1 bytes |
| HID input report 1 | Timed out (`ETIMEDOUT`, errno 110) at 350 ms |

Both runs verified `rebound: true`. Their private journals are on Dora at
`/var/lib/apple-magic/airpods-research/vendor-tool-smoke-20261126-1.json`
and `/var/lib/apple-magic/airpods-research/control-all-in-20261126-1.json`.
An explicit raw `c0:41:0:4:40` transfer independently returned 40 bytes and
verified driver rebinding; its private journal is
`/var/lib/apple-magic/airpods-research/control-raw-in-20261126-1.json`.
No OUT request was sent in these
live runs. The read responses do not establish the meaning of the HID input
report; this one did not return within the timeout.

Each live capture verifies that the one matching HID interface was rebound
to `usbhid`. If rebind verification fails, the tool exits with an error and
preserves the journal for diagnosis. The existing cable still exposes one HID
interface and no USB Audio Class interface. The reviewed firmware path does
not provide a demonstrated route to Belfield PCM or direct USB playback;
successful USB control requests alone do not establish audio support.
