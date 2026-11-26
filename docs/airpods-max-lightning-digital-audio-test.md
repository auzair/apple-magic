# Controlled digital audio test on AirPods Max A2096

The requested path is Dora's **current USB-to-Lightning cable**, with no extra
adapter. As connected on 2026-11-26, the A2096 (`05ac:1109`) exposes one HID
interface with interrupt IN and OUT endpoints. It exposes no USB
AudioStreaming interface or isochronous audio OUT endpoint. PipeWire has an
AirPods Max Bluetooth AAC sink, but no matching USB audio sink. Therefore
there is currently **no verified way to deliver PCM over this cable**. The
USB HID OUT endpoint is not an audio stream, and this tool will not feed
audio samples into it.

Apple describes wired playback on the [Lightning model through its
Lightning-to-3.5 mm audio cable](https://support.apple.com/en-gb/108364).
That cable [converts analog input to digital](https://support.apple.com/en-euro/118295)
for the headset's Lightning accessory path. The newer USB-C AirPods Max
model's direct USB audio support does not establish that feature on A2096.
The separate [firmware cable analysis](airpods-max-lightning-cable-identification-20261126.md)
identifies Tristar, Mikey, and Belfield setup sites, but does not have the
working cable's actual ID or audio frame transport. In the USB Audio Class
model, an [AudioStreaming interface and isochronous data endpoint](https://www.usb.org/sites/default/files/Audio2_with_Errata_and_ECN_through_Apr_2_2025.pdf)
are the relevant host-visible signs of a PCM playback path.

## Check the transport without changing it

Run these as Dora's desktop user from the repository:

```sh
python3 research/airpods_usb.py audio check --json
```

`ready` must be true before a USB test can play. The gate requires exactly
one `05ac:1109` device, a class `01`/subclass `02` interface with an
isochronous OUT endpoint, and exactly one PipeWire sink whose bus and USB
vendor/product IDs match that device. A Bluetooth sink cannot satisfy the
gate. This is a read-only check; it sends no USB control request. Inspect
the headset's current configuration with `sudo lsusb -v -d 05ac:1109` if a
more detailed descriptor view is needed.

## Prepare and measure a controlled signal

```sh
python3 research/airpods_usb.py audio prepare ~/airpods-usb-test-tone.wav --json
```

This creates a new, private stereo PCM16 WAV file: 48 kHz, 1 kHz sine,
two seconds, nominal peak −30 dBFS, with 50 ms fades. It refuses to
overwrite an existing file. The JSON output reports measured sample peak,
RMS, **source signal headroom**, clipped sample count, and a PCM SHA-256.
Source headroom is the distance from this file's largest sample to digital
full scale; it is **not** measured acoustic loudness, headset amplifier
headroom, Lightning link headroom, or a proof of distortion-free playback.

If the A2096 ever exposes a matching USB audio path, first lower the sink
volume to at most 40%, then play a newly generated copy through the exact
USB sink name reported by `audio check`:

```sh
python3 research/airpods_usb.py audio play --target EXACT_USB_SINK_NAME --json
```

`audio play` runs without `sudo`, checks the USB endpoint and sink again,
rejects muted or higher-volume sinks, sets the stream volume to 25%, and
disables automatic retargeting. It never selects the default sink. At the
current HID-only connection it exits before generating or playing any sound.
No direct USB tone was played on Dora in this test. Successful enumeration,
playback, and listening feedback would all be needed before claiming this
path works or assessing its audio quality.

The current [USB CLI and firmware audit](airpods-max-usb-cli.md) keeps raw
control-response journals on Dora with root-only permissions. The audio
test does not use endpoint-zero vendor writes, reset, firmware changes, or
speculative Lightning commands.

The sanitized [Dora check and test-tone measurements](../validation/airpods-usb-audio-gate-live-20261126.json)
record the HID endpoints, failed USB audio gate, measured WAV level and
headroom, and refusal of a playback attempt. The WAV itself stays on Dora
at `/home/uzair/airpods-usb-test-tone-20261126.wav`; no audio file, serial,
or Bluetooth address is committed.
