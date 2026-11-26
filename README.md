# apple-magic

Read and configure Lightning-connected Apple Magic devices from Linux using
HID feature reports. Supports the Magic Keyboard A1644 (`05ac:0267`) and
Magic Trackpad 2 (`05ac:0265`).

The tool reads device identity and battery status, changes onboard device
names and trackpad haptic feedback, and manages selected Linux keyboard and
KDE trackpad preferences.

## Install

Requires Linux, Python 3, and the device connected by Lightning USB.
Desktop trackpad settings additionally require a running KDE Plasma/KWin
session and Python's `dbus` module.

```bash
sudo install -m 0755 apple-magic /usr/local/bin/apple-magic
```

It uses the existing kernel drivers. Device commands need access to
`/dev/hidraw*`; the examples use `sudo`. KDE settings run as the desktop user.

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
check readback, and attempt restoration on failure. Pairing reports are never
written or exposed by the feature-read command. Name changes compare pairing
data in memory before and after the operation.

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

Verified on Fedora 45 with kernel `7.3.4-1.cachyos1.fc45.x86_64` on
November 26, 2026:

- Both devices accepted temporary names and returned them in identity reports.
- Original names were restored, with pairing data unchanged.
- Trackpad haptic feedback changed from medium to low and back, with exact
  report readback and restoration.
- Keyboard Fn mode and KDE pointer acceleration changed and were restored.
- Offline checks covered name validation, failed-readback rollback, and
  exclusion of pairing-key reports from backups and writes.

The [test results](validation/live-readback-tests.jsonl) contain sanitized
results from the installed tool. The [full findings](docs/findings.txt) record
report layouts, rollback behavior, command examples, and research sources.

These are command/readback results; perceived haptic feel was not evaluated.
Persistence across device power cycles, KDE logout, or host reboot remains
untested. Bluetooth-only control and other product IDs are not covered.
No reset command, firmware update, driver replacement, service, or udev rule
is installed.

## Remove

```bash
sudo rm /usr/local/bin/apple-magic
```

Removing the helper leaves existing device preferences and private backups
in place.
