Apple Lightning device control on Dora
Verified 2026-11-26

Installed command: /usr/local/bin/apple-magic
Source and documentation on Dora: /home/uzair/apple-magic-control-20261126/
Device-write backups on Dora: /var/lib/apple-magic/backups/ (root-only)

Connect from this Mac:
  ssh uzair@dora

RESULTS

Device                   USB ID       Onboard name       Battery   USB bcdDevice
Magic Keyboard A1644     05ac:0267     bored              100%      0870
Magic Trackpad 2          05ac:0265     Msgic Trackpad     100%      0871

The names above were read directly from HID report 0x34 over Lightning USB.
They match BlueZ's current cached names. They are independent of the constant
USB product labels "Magic Keyboard" and "Magic Trackpad".
The USB bcdDevice fields are raw USB release identifiers; report 0x34 carries
different Bluetooth version bytes (keyboard 06 02; trackpad 18 03).

Each device accepted a temporary name in report 0x37, returned it in report
0x37, and published it in report 0x34. The original names were restored and
the pairing report remained byte-for-byte unchanged. The installed tool's
actual rename routine was tested on both devices, beyond the initial probe.

Trackpad feedback reports 0x22/0x23 were read, changed from medium to low,
read back exactly, and restored byte-for-byte. Host-click mode 0x21 stayed 0.
The keyboard's Linux fnmode was changed from 3 to 2 and restored to 3.
KDE pointerAcceleration was changed from 0.0 to 0.125 and restored to 0.0;
all exposed desktop settings matched their pre-test values afterward.

These are command/readback tests. The user has not evaluated the haptic feel
or input behavior during the changes. No device power cycle, Dora reboot,
Bluetooth-only command test, driver replacement, or service installation was
performed. Persistence across device power cycles has not been verified.

COMMANDS ON DORA

Read names, addresses, USB releases, serial numbers and battery levels:
  sudo apple-magic info

Change a device's own name (maximum 63 UTF-8 bytes):
  sudo apple-magic name keyboard "Dora Keyboard"
  sudo apple-magic name trackpad "Dora Trackpad"

Those example names have NOT been applied. The existing names are retained.
The tool checks name readback and pairing equality, and backs up the prior
name reports. It does not reset the device. Bluetooth UI labels may remain
cached or be overridden by a host-local alias until they refresh/reconnect.
Do not remove a working pairing just to change a display label.

Read the current trackpad haptic profile:
  sudo apple-magic haptics

Set feedback to low or medium (both write/readback tested):
  sudo apple-magic haptics low
  sudo apple-magic haptics medium

Other implemented upstream profiles: high, silent-low, off. They have not
been live-tested on these devices. These change feedback waveforms; they do
not implement macOS Force Click application actions or change the firmware's
click-pressure threshold. The tool preserves the other waveform bytes and
does not enter host-controlled click mode.

Read Linux keyboard preferences (no sudo needed):
  apple-magic settings keyboard

Prefer ordinary F1-F12; hold Fn for media actions (runtime Linux setting):
  sudo apple-magic settings keyboard fnmode 2

Restore automatic Fn behavior:
  sudo apple-magic settings keyboard fnmode 3

Other keyboard settings: iso_layout, swap_opt_cmd, swap_ctrl_cmd,
swap_fn_leftctrl. These are hid_apple module settings, apply to all Apple
keyboards handled by that module, and are not written into the keyboard.
This tool does not create boot-persistent modprobe configuration.

Read the active KDE trackpad settings:
  apple-magic settings trackpad

Examples of desktop settings (run as uzair, without sudo):
  apple-magic settings trackpad tapToClick true
  apple-magic settings trackpad naturalScroll true
  apple-magic settings trackpad pointerAcceleration 0.25
  apple-magic settings trackpad scrollFactor 1.0

The tool queries KWin's real device properties, validates support, writes
through D-Bus, and checks readback. These are KDE preferences, separate from
hardware HID settings. KWin handles their configuration storage; persistence
across logout/reboot was not tested. libinput list-devices reports defaults
from its own context and is not authoritative for active KWin preferences.
Current KWin values include tapToClick=true, naturalScroll=true,
clickMethodClickfinger=true, pointerAcceleration=0.0 and scrollFactor=1.0.

Read individual, known non-secret HID reports:
  sudo apple-magic feature keyboard 0x34
  sudo apple-magic feature keyboard 0x37
  sudo apple-magic feature keyboard 0x09
  sudo apple-magic feature trackpad 0x34
  sudo apple-magic feature trackpad 0x22
  sudo apple-magic feature trackpad 0x23

Use --serial before the subcommand if multiple matching USB devices exist.
Device selection follows sysfs identity and interface number, rather than
assuming fixed /dev/hidraw numbers. Only USB 05ac:0267 and 05ac:0265 are
accepted. Different Magic models and Bluetooth transports are not covered.

REPORT MAP VERIFIED ON THESE DEVICES

Report  Interface      Direction/tool use       Layout / meaning
0x34    USB 0          GET                      77 bytes: identity
0x37    USB 0          GET/SET                  66 bytes: name staging
0x35    USB 0          internal GET comparison  25 bytes: sensitive pairing
0x09    Keyboard USB 1 GET                      4 bytes, observed 09 01 00 00
0x21    Trackpad USB 2 GET                      2 bytes, host-click mode
0x22    Trackpad USB 2 GET/SET                  14 bytes, click feedback
0x23    Trackpad USB 2 GET/SET                  14 bytes, release feedback
0x53    Trackpad USB 2 descriptor only          actuator output, not exercised

Report 0x34: Bluetooth address at bytes [4:10], 64-byte name at [13:77].
Report 0x37: preserve the first two bytes, replace [2:66] with a NUL-padded
UTF-8 name. HIDIOCGFEATURE and HIDIOCSFEATURE provide transport. The name
field was independently confirmed by write/readback on both attached models.

Initially report 0x37 was empty although report 0x34 had a personalized name.
Clearing 0x37 after a test did not revert the published name. Restoration
therefore explicitly writes the old name into 0x37. The original names and
pairing are restored; the staging bytes are now the explicit old names.
This is why rollback must use the saved report 0x34 name, not merely clear
report 0x37. The tool never sends the speculative 0xB3 device-reset command.

Haptic reports: change bytes 2, 5 and 10 while preserving all other bytes.
Medium click:   22 01 17 78 02 06 24 30 06 01 06 18 48 13
Medium release: 23 01 14 78 02 00 24 30 06 01 00 18 48 13
Low click substitutes (15,04,04); low release substitutes (10,00,00).
These exact report layouts and low/medium readbacks were verified on Dora.

No raw pairing key is printed or saved in this directory. Report 0x35 is
excluded from the public feature-read command and every write path. Name
backups include only a digest of the pairing report for integrity comparison.

RESTORE THE ORIGINAL USER-VISIBLE VALUES IF NEEDED

  sudo apple-magic name keyboard "bored"
  sudo apple-magic name trackpad "Msgic Trackpad"
  sudo apple-magic haptics medium
  sudo apple-magic settings keyboard fnmode 3
  apple-magic settings trackpad pointerAcceleration 0.0

Uninstalling the helper itself requires only removing /usr/local/bin/apple-magic.
It installs no service, udev rule, replacement kernel module or sudo policy.

PRIMARY SOURCES USED

Linux hidraw interface and ioctl conventions:
https://docs.kernel.org/hid/hidraw.html

Marc Newlin's Apple keyboard USB report research:
https://github.com/marcnewlin/hi_my_name_is_keyboard

Name report precedent (tested upstream on A1843, not these models):
https://gist.github.com/crodar/147962e829b777b1c09f027a3f4a64b3
The upstream model guard was not removed and its script was not run.
This helper was implemented separately after read-only layout checks and
reversible live name-write tests on A1644 and the Lightning Trackpad.

Trackpad 2 host-click and haptic protocol source:
https://github.com/nexustar/linux-hid-magicmouse

Persistent click/release report layout and waveform profiles:
https://github.com/benjaminwestern/linux-apple-trackpad/blob/main/patches/hid-magicmouse-haptics-report-rate.patch
That project tested USB-C hardware. The report layouts and low/medium
behavior used here were independently checked on the attached Lightning
trackpad; no USB-C polling-rate assumption or patch installation was used.

Linux keyboard settings:
https://github.com/torvalds/linux/blob/master/drivers/hid/hid-apple.c
The installed driver's own modinfo and live sysfs parameters were also read.

EVIDENCE FILES

roundtrip-results.jsonl       Initial name and haptic round trips.
installed-tool-tests.jsonl    Installed tool + Linux/KDE write/readback tests.
final-state.json              Final identity, battery, haptic and preference data.
probe_roundtrip.py            Initial reversible hardware experiment.
apple-magic                  Installed CLI source.

Offline checks also covered UTF-8 byte limits, empty/oversize/control-character
name rejection, forced name-readback failure and rollback, and exclusion of
pairing-key reports from backups and writes.
