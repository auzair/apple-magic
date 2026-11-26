# apple-magic

For AirPods Max Lightning USB research, see the
[USB CLI and firmware audit](docs/airpods-max-usb-cli.md) and the
[controlled digital audio test](docs/airpods-max-lightning-digital-audio-test.md).
The [USB, AUX, and UART flow](docs/airpods-max-usb-aux-uart-flow-20261126.md)
maps the separate Lightning routes.
The [Arduino Due host plan](docs/airpods-max-arduino-due-host-plan.md)
prepares the MAX3421E investigation.

Read and configure Lightning-connected Apple Magic devices from Linux using
HID feature reports. Supports the Magic Keyboard A1644 (`05ac:0267`) and
Magic Trackpad 2 (`05ac:0265`).

The tool pairs both devices with a Linux Bluetooth host over the Lightning
cable, reads device identity and battery status, changes onboard device names
and trackpad haptic feedback, and manages Linux keyboard and KDE preferences.

## Portable download

Download the ready-to-run Linux x86_64 bundle from the private
[v0.2.0 release](https://github.com/auzair/apple-magic/releases/tag/v0.2.0).
It includes Python; no Python packages need to be installed.

```bash
sha256sum --check --ignore-missing SHA256SUMS
tar -xzf apple-magic-0.2.0-linux-x86_64.tar.gz
cd apple-magic-0.2.0-linux-x86_64
./apple-magic doctor
sudo ./apple-magic pair all
# Unplug the Lightning cables, leaving both devices switched on.
sudo ./apple-magic connect all
```

The release also includes a small `apple-magic-0.2.0.pyz` for Linux hosts
with Python 3.9+. See [portable deployment](docs/portable.md) for requirements,
installation, checksums, and rebuilding. Both downloads contain the same CLI.

## Install from source

Requires Linux, Python 3.9+, and the device connected by Lightning USB.
Cable pairing requires BlueZ with `Device1.Bonded` support, systemd's `busctl`
with JSON support, and the standard `/var/lib/bluetooth` storage location.
Importing new bonds also requires `systemctl` and `bluetooth.service`.
Desktop trackpad settings use `busctl` and a running KDE Plasma/KWin session.
The program uses only Python's standard library.

```bash
sudo install -m 0755 apple-magic /usr/local/bin/apple-magic
```

It uses the existing kernel drivers. Device commands need access to
`/dev/hidraw*`; the examples use `sudo`. KDE settings run as the desktop user.

## Pair over Lightning

Connect the keyboard and trackpad to the Linux computer by Lightning USB,
with both switched on. Then run:

```bash
# Optional read-only preflight.
sudo apple-magic pair all --check

# Write this computer's Bluetooth pairing credentials to both devices.
sudo apple-magic pair all

# Unplug both Lightning cables, leaving the devices switched on.
sudo apple-magic connect all
sudo apple-magic pair-status all
```

Use `keyboard` or `trackpad` instead of `all` to select one kind. `all` pairs
the supported devices currently attached by USB. To select an adapter, use
`sudo apple-magic pair all --adapter hci0` or its Bluetooth address. Multiple
matching devices require an individual kind and `--serial SERIAL`.

Pairing reads the accessory's Bluetooth address from report `0x34`, then
writes report `0x35` with the selected host adapter's address and a link key.
Existing valid BlueZ keys are reused. A device without a host key gets a new
random 16-byte key, recorded in BlueZ as well as written through USB.

Existing loaded bonds normally need no Bluetooth service restart. When a new
or unloaded bond must be imported, the command stops Bluetooth, updates only
the selected devices' info files, and starts Bluetooth to load them. It refuses
this restart while Bluetooth devices are connected unless you explicitly use
`--allow-bluetooth-restart`. The command preserves unrelated device records.
BlueZ's `CablePairing` flag stays false: that flag would bypass encryption
enforcement and does not mean "credentials were provisioned over USB."

`connect` waits up to 30 seconds per device by default (`--timeout 1..120`).
It verifies that USB is disconnected, the BlueZ device is paired, bonded,
trusted and connected, and a matching Bluetooth input node exists. An
incomplete connection returns exit status 2. `pair-status` reads the same
state without initiating a connection.

Some firmware returns zeroes instead of the key in USB GET reports, including
the devices tested here. `host_match_key_hidden` therefore means the host
address was confirmed; successful Bluetooth reconnection is the end-to-end
key check. Zeroes are never treated as proof that a device is unpaired.

Pairing makes a root-only recovery file under
`/var/lib/apple-magic/pairing-backups/`. These files **contain pairing keys**
and stay on the Linux host. They include the previous USB report, a recoverable
previous key when available, the target report, and original BlueZ info files.
Failures attempt to restore the device and host state. If an accessory was
paired to another computer and its old key is hidden and unavailable locally,
the old bond cannot be completely backed up or restored; the command reports
that limitation. No key is printed by the CLI.

The command runs on demand; installation does not add automatic plug-in rules.

## Read device information

```bash
sudo apple-magic info
sudo apple-magic haptics
apple-magic settings keyboard
apple-magic settings trackpad
```

`info` displays onboard names, Bluetooth addresses, serial numbers, USB
release identifiers, and battery readings. Treat its output as device-specific
data when sharing it.

## Write names and haptic feedback

```bash
sudo apple-magic name keyboard "My Keyboard"
sudo apple-magic name trackpad "My Trackpad"
sudo apple-magic haptics low
sudo apple-magic haptics medium
```

Names are written to the device's own HID reports. They may contain up to
63 UTF-8 bytes. Bluetooth menus can retain a cached name or host-local alias.

Low and medium haptic profiles passed write/readback tests. `high`,
`silent-low`, and `off` are also implemented from upstream protocol work,
but have not been live-tested on these devices. These profiles change click
feedback, not the firmware's pressure threshold or macOS Force Click actions.

Device writes save private backups under `/var/lib/apple-magic/backups/`,
check readback, and attempt restoration on failure. The general feature-read
command does not expose pairing credentials. Only the explicit `pair` command
writes pairing reports. Name changes compare the returned pairing report in
memory before and after the operation; hidden key bytes cannot establish that
the actual stored key is unchanged.

## Linux and KDE preferences

```bash
# Prefer ordinary F1–F12; hold Fn for media functions.
sudo apple-magic settings keyboard fnmode 2

# Restore automatic Fn behavior.
sudo apple-magic settings keyboard fnmode 3

# Run these as the desktop user, without sudo.
apple-magic settings trackpad tapToClick true
apple-magic settings trackpad naturalScroll true
apple-magic settings trackpad pointerAcceleration 0.25
apple-magic settings trackpad scrollFactor 1.0
```

Keyboard preferences are runtime `hid_apple` module settings and affect all
Apple keyboards handled by that module. Trackpad desktop preferences are
read and written through KWin's D-Bus interface. Both are distinct from
settings written into the device.

## Read individual feature reports

```bash
sudo apple-magic feature keyboard 0x34
sudo apple-magic feature keyboard 0x37
sudo apple-magic feature trackpad 0x22
sudo apple-magic feature trackpad 0x23
```

The command permits only known non-secret report IDs. Use `--serial SERIAL`
before the subcommand to select among multiple matching USB devices.
HID node numbers are discovered from sysfs rather than hardcoded.

## Verification and limits

Further [HID exploration on November 26](docs/hid-exploration-20261126.md)
demonstrated manual trackpad pulses, reversible host-click mode, a faster
Lightning USB report rate, sensor-geometry reads, and additional keyboard
identity/telemetry reports. Reproducible experiments live in `research/`;
the v0.2.0 portable release does not include these experimental controls.

Verified on Fedora 45 with kernel `7.3.4-1.cachyos1.fc45.x86_64` on
November 26, 2026:

- Both devices accepted temporary names and returned them in identity reports.
- Original names were restored, with the returned pairing reports unchanged.
- Trackpad haptic feedback changed from medium to low and back, with exact
  report readback and restoration.
- Keyboard Fn mode and KDE pointer acceleration changed and were restored.
- Offline checks covered name validation, failed-readback rollback, and
  exclusion of pairing keys from name backups and general feature commands.
- Cable pairing wrote the existing BlueZ credentials to both devices. The
  Bluetooth daemon stayed running throughout the live operation.
- After both cables were unplugged, both devices connected over Bluetooth,
  exposed matching input nodes, and the user confirmed that both worked.
- The portable bundle passed host checks and wireless verification using its
  bundled Python 3.13.18, from a renamed folder containing spaces, through a
  symlink, with system Python absent from PATH and Python environment overrides
  ignored. KDE settings read and same-value write/readback also passed.
- The small zipapp passed host and wireless checks using Dora's Python 3.15.2.
  All 19 automated tests passed on Python 3.9.6 and the bundled Python 3.13.18.

The pairing transaction tests exercise new key generation, offline BlueZ
imports, existing-key reuse, redacted USB key responses, per-device failure
rollback, daemon-start failure recovery, metadata preservation, private backup
permissions, and rejection of key-bearing diagnostic output. Run them without
hardware, root, or Bluetooth access:

```bash
python3 -m unittest discover -s tests -v
```

The [test results](validation/live-readback-tests.jsonl) contain sanitized
results from the installed tool. [Cable pairing validation](validation/cable-pairing.json)
separates live checks from simulated failure tests. The [full findings](docs/findings.txt) record
report layouts, rollback behavior, command examples, and research sources.

The later three-pulse trackpad experiment was felt by the user, who confirmed
normal clicking afterward; profile feel was not comparatively evaluated.
Full device power-cycle and host
reboot persistence remains untested. The live pairing test reused existing
bonds; importing a previously unknown device's new key is covered by offline
tests, not a fresh-device hardware trial. Name and haptic control over
Bluetooth, and other product IDs, are not covered. No reset command, firmware
update, driver replacement, background service, or udev rule is installed.

## Further HID research

[AirPods Max USB vendor and console reachability](docs/airpods-max-usb-vendor-console-reachability-20261126.md)
audits the live USB interface and executes seven vendor-request cases offline.
Two fixed descriptor responses were also verified live on Dora, with an
unsanitized, root-only local journal and a sanitized repository result.
The report traces the console input route and explains how to connect the
working audio cable for a functional check or Lightning-side capture. No
direct USB audio route was established.

[Lightning audio-cable identification and bridge research](docs/airpods-max-lightning-cable-identification-20261126.md)
traces Tristar cable ID, connector routing, Belfield device-info queries,
`0xBA01` recognition, and ten checksum-verified setup packets. A new offline
analyzer reproduces selected firmware functions with modeled peripherals.
The working cable's wire protocol still needs capture; direct USB audio is
not enabled.

[Lightning USB-audio enable-path research](docs/airpods-max-usb-audio-gates-20261126.md)
adds a hash-pinned offline firmware analyzer, 6F25/5E135 execution comparisons,
the flash-protection and descriptor-selection gates, dormant 24-bit/48-kHz audio
formats, and the practical USB-DAC-to-Lightning-audio-cable alternative. Direct
USB audio and AirPods cable pairing remain unproven.

[AirPods Max Lightning, Crown, settings, pairing, and audio](docs/airpods-max-lightning-crown-audio-20261126.md)
adds matching-firmware USB traces, live Crown/AVRCP observations, reversible
press-speed configuration, and measured AAC/SBC/SBC-XQ transports. It includes
bounded probes and sanitized results. AirPods cable pairing and USB audio are
not implemented or demonstrated.

[Keyboard controls and AirPods Max exploration](docs/keyboard-airpods-exploration-20261126.md)
documents the keyboard's status-report interval, Caps Lock flag, additional
readable reports, and AirPods Max A2096 sensor streams, latency and ANC controls.
The bounded experiments restore original settings and retain raw data only in
root-only host journals. AirPods research uses an existing Bluetooth bond;
the portable pairing release still supports the Magic keyboard and trackpad.

See also the [trackpad pressure, haptics and report-rate experiments](docs/hid-exploration-20261126.md).

## Remove

```bash
sudo rm /usr/local/bin/apple-magic
```

Removing the helper leaves existing device preferences and private backups
in place.
