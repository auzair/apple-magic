#!/usr/bin/env python3
"""Prepare a quiet test signal; play only through verified A2096 USB audio."""
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import wave


USB_ID = ('05ac', '1109')
RATE = 48000
SECONDS = 2.0
PEAK_DBFS = -30.0
FREQUENCY = 1000.0
STREAM_VOLUME = 0.25


def usb_interfaces(root=Path('/sys/bus/usb/devices')):
    found = []
    for device in root.iterdir():
        try:
            ident = ((device / 'idVendor').read_text().strip().lower(),
                     (device / 'idProduct').read_text().strip().lower())
        except (FileNotFoundError, NotADirectoryError):
            continue
        if ident != USB_ID:
            continue
        interfaces = []
        for path in root.glob(device.name + ':*'):
            try:
                endpoints = []
                for endpoint in path.glob('ep_*'):
                    try:
                        endpoints.append(dict(address=f"0x{int(endpoint.name.split('_')[1], 16):02x}",
                                              type=(endpoint / 'type').read_text().strip()))
                    except (IndexError, FileNotFoundError, ValueError):
                        continue
                interfaces.append(dict(class_code=(path / 'bInterfaceClass').read_text().strip(),
                                       subclass=(path / 'bInterfaceSubClass').read_text().strip(),
                                       alternate=(path / 'bAlternateSetting').read_text().strip(),
                                       endpoints=endpoints))
            except (FileNotFoundError, ValueError):
                continue
        found.append(dict(usb_id='05ac:1109', interfaces=interfaces))
    return found


def matching_usb_sinks():
    result = subprocess.run(['pactl', '-f', 'json', 'list', 'sinks'],
                            text=True, capture_output=True, check=True)
    sinks = json.loads(result.stdout)
    matches = []
    for sink in sinks:
        props = sink.get('properties', {})
        vendor = str(props.get('device.vendor.id', '')).lower().removeprefix('usb:').removeprefix('0x').zfill(4)
        product = str(props.get('device.product.id', '')).lower().removeprefix('usb:').removeprefix('0x').zfill(4)
        if props.get('device.bus') == 'usb' and (vendor, product) == USB_ID:
            matches.append(dict(name=sink['name'],
                                volume_percent=max(v['value'] for v in sink['volume'].values())
                                               * 100 / 65536,
                                mute=sink['mute']))
    return matches


def status():
    devices = usb_interfaces()
    audio = [interface for device in devices for interface in device['interfaces']
             if interface['class_code'] == '01' and interface['subclass'] == '02'
             and any(endpoint['type'].lower() == 'isochronous'
                     and not int(endpoint['address'], 16) & 0x80
                     for endpoint in interface['endpoints'])]
    try:
        sinks = matching_usb_sinks()
        sink_error = None
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        sinks, sink_error = [], str(error)
    return dict(usb_id='05ac:1109', devices=devices,
                audio_streaming_interfaces=audio, usb_audio_sinks=sinks,
                ready=len(devices) == 1 and bool(audio) and len(sinks) == 1,
                sink_error=sink_error)


def generate_tone(path):
    """Create stereo PCM16 with a 50 ms fade; report source headroom only."""
    frames = round(RATE * SECONDS)
    fade = round(RATE * .05)
    amplitude = 10 ** (PEAK_DBFS / 20)
    values = []
    for index in range(frames):
        envelope = min(1.0, index / fade, (frames - 1 - index) / fade)
        value = round(32767 * amplitude * envelope
                      * math.sin(2 * math.pi * FREQUENCY * index / RATE))
        values.append(value)
    payload = b''.join(struct.pack('<hh', sample, sample) for sample in values)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'wb') as output:
        with wave.open(output, 'wb') as wav:
            wav.setnchannels(2)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            wav.writeframes(payload)
    peak = max(abs(sample) for sample in values) / 32767
    rms = math.sqrt(sum((sample / 32767) ** 2 for sample in values) / frames)
    return dict(path=str(path), sample_rate_hz=RATE, channels=2,
                duration_seconds=SECONDS, frequency_hz=FREQUENCY,
                requested_peak_dbfs=PEAK_DBFS,
                measured_peak_dbfs=round(20 * math.log10(peak), 3),
                measured_rms_dbfs=round(20 * math.log10(rms), 3),
                source_headroom_db=round(-20 * math.log10(peak), 3),
                clipped_samples=sum(abs(sample) >= 32767 for sample in values),
                pcm_sha256=hashlib.sha256(payload).hexdigest())


def play_verified(target):
    if os.geteuid() == 0:
        raise ValueError('Run audio playback as the desktop user, without sudo')
    gate = status()
    if not gate['ready']:
        raise RuntimeError('No matching A2096 USB AudioStreaming interface and USB audio sink; no playback')
    sink = gate['usb_audio_sinks'][0]
    if sink['name'] != target:
        raise ValueError('Target is not the verified A2096 USB audio sink')
    if sink['mute'] or sink['volume_percent'] > 40:
        raise RuntimeError('Unmute and set the verified USB sink to at most 40% before playback')
    with tempfile.TemporaryDirectory(prefix='airpods-usb-tone-') as directory:
        tone = Path(directory) / 'tone.wav'
        metrics = generate_tone(tone)
        subprocess.run(['pw-play', '--target', target, '--volume', str(STREAM_VOLUME),
                        '--properties', '{ node.dont-reconnect = true }', str(tone)],
                       timeout=SECONDS + 10, check=True)
    return dict(played=True, target=target, metrics={key: value for key, value in metrics.items()
                                                    if key != 'path'})
