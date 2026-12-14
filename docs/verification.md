# Hardware verification and research

Further [HID exploration on November 26](hid-exploration-20261126.md)
demonstrated manual trackpad pulses, reversible host-click mode, a faster
Lightning USB report rate, sensor-geometry reads, and additional keyboard
identity/telemetry reports. Reproducible experiments live in `research/`;
the v0.2.0 portable release does not include these experimental controls.

The v0.2.0 release was verified on Fedora 45 with kernel `7.3.4-1.cachyos1.fc45.x86_64` on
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
hardware, root or Bluetooth access.

```bash
python3 -m unittest discover -s tests -v
```

Six optional offline research tests require original 6F25 `ioe1.bin` and
`rkos.bin` files. Set `AIRPODS_FIRMWARE_DIR` to their directory to include them.
They are skipped by default.

The [test results](../validation/live-readback-tests.jsonl) contain sanitized
results from the installed tool. [Cable pairing validation](../validation/cable-pairing.json)
separates live checks from simulated failure tests. The [full findings](findings.txt) record
report layouts, rollback behavior, command examples, and research sources.

The later three-pulse trackpad experiment was felt by the user, who confirmed
normal clicking afterward; profile feel was not comparatively evaluated.
Device power-cycle and host reboot persistence remain untested. The live pairing test reused existing
bonds; importing a previously unknown device's new key is covered by offline
tests, not a fresh-device hardware trial. Name and haptic control over
Bluetooth, and other product IDs, are not covered. No reset command, firmware
update, driver replacement, background service, or udev rule is installed.

## Further HID research

The [AirPods Max USB CLI](airpods-max-usb-cli.md),
[digital audio test](airpods-max-lightning-digital-audio-test.md),
[USB, AUX and UART flow](airpods-max-usb-aux-uart-flow-20261126.md)
and [Arduino Due host plan](airpods-max-arduino-due-host-plan.md)
cover separate research tools. They are excluded from the pairing CLI and portable downloads.

[AirPods Max USB vendor and console reachability](airpods-max-usb-vendor-console-reachability-20261126.md)
audits the live USB interface and executes seven vendor-request cases offline.
Two fixed descriptor responses were also verified live on Dora, with an
unsanitized, root-only local journal and a sanitized repository result.
The report traces the console input route and explains how to connect the
working audio cable for a functional check or Lightning-side capture. No
direct USB audio route was established.

[Lightning audio-cable identification and bridge research](airpods-max-lightning-cable-identification-20261126.md)
traces Tristar cable ID, connector routing, Belfield device-info queries,
`0xBA01` recognition, and ten checksum-verified setup packets. A new offline
analyzer reproduces selected firmware functions with modeled peripherals.
The working cable's wire protocol still needs capture; direct USB audio is
not enabled.

[Lightning USB-audio enable-path research](airpods-max-usb-audio-gates-20261126.md)
adds a hash-pinned offline firmware analyzer, 6F25/5E135 execution comparisons,
the flash-protection and descriptor-selection gates, dormant 24-bit/48-kHz audio
formats, and the practical USB-DAC-to-Lightning-audio-cable alternative. Direct
USB audio and AirPods cable pairing remain unproven.

[AirPods Max Lightning, Crown, settings, pairing, and audio](airpods-max-lightning-crown-audio-20261126.md)
adds matching-firmware USB traces, live Crown/AVRCP observations, reversible
press-speed configuration, and measured AAC/SBC/SBC-XQ transports. It includes
bounded probes and sanitized results. AirPods cable pairing and USB audio are
not implemented or demonstrated.

[Keyboard controls and AirPods Max exploration](keyboard-airpods-exploration-20261126.md)
documents the keyboard's status-report interval, Caps Lock flag, additional
readable reports, and AirPods Max A2096 sensor streams, latency and ANC controls.
The bounded experiments restore original settings and retain raw data only in
root-only host journals. AirPods research uses an existing Bluetooth bond;
the portable pairing release still supports the Magic keyboard and trackpad.

See also the [trackpad pressure, haptics and report-rate experiments](hid-exploration-20261126.md).
