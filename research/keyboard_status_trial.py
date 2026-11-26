#!/usr/bin/env python3
"""A1644-only, bounded 0x97 status interval experiment; always restore.

Firmware 0x0851 trace: 0x97 -> f278 -> f284 -> fc60 -> f914 -> Input 0x90.
Only management interface input is read; no keyboard keycodes are captured.
"""
import fcntl
import json
import os
from pathlib import Path
import select
import signal
import statistics
import time
from hid_inventory import inventory


def feature(fd, value=None):
    raw = bytearray(b'\x97\0\0' if value is None else value)
    if len(raw) != 3 or raw[0] != 0x97:
        raise ValueError('Only three-byte report 0x97 is allowed')
    n = fcntl.ioctl(fd, (3 << 30) | (len(raw) << 16) | (ord('H') << 8) |
                    (7 if value is None else 6), raw, True)
    if n != 3 or raw[0] != 0x97:
        raise RuntimeError('Unexpected report length or ID')
    return bytes(raw)


def capture(fd, seconds):
    end, samples, other = time.monotonic() + seconds, [], 0
    while time.monotonic() < end:
        if select.select([fd], [], [], min(.25, max(0, end-time.monotonic())))[0]:
            raw = os.read(fd, 512)
            if len(raw) == 3 and raw[0] == 0x90:
                samples.append({'monotonic': time.monotonic(), 'status': raw[1], 'percent': raw[2]})
            else:
                other += 1
    gaps = [b['monotonic']-a['monotonic'] for a, b in zip(samples, samples[1:])]
    return {'seconds': seconds, 'status_samples': samples, 'other_count': other,
            'median_interval_seconds': statistics.median(gaps) if gaps else None}


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run with sudo')
    nodes = [n for n in inventory() if n['kind'] == 'keyboard' and n['interface'] == 0]
    if len(nodes) != 1 or nodes[0]['usb_release'] != '0870':
        raise RuntimeError('Requires one tested A1644 firmware 0x0870')
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    folder = Path('/var/lib/apple-magic/hid-research')
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    fd = os.open(nodes[0]['hidraw'], os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    result = {'usb_id': '05ac:0267', 'usb_release': '0870', 'report': '0x97', 'phases': []}
    try:
        old = feature(fd)
        result['original_hex'] = old.hex()
        backup = folder / f'keyboard-97-original-{time.time_ns()}.json'
        with os.fdopen(os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as f:
            json.dump(result, f)
        try:
            result['phases'].append({'name': 'baseline', **capture(fd, 6)})
            for period, duration in [(2, 11), (5, 16)]:
                target = b'\x97' + period.to_bytes(2, 'little')
                feature(fd, target)
                if feature(fd) != target:
                    raise RuntimeError('Readback mismatch')
                result['phases'].append({'name': f'period_{period}', 'readback_hex': target.hex(),
                                         **capture(fd, duration)})
        finally:
            feature(fd, old)
            result['restored_hex'] = feature(fd).hex()
            result['restored'] = result['restored_hex'] == old.hex()
            if not result['restored']:
                raise RuntimeError('RESTORE READBACK FAILED')
        result['phases'].append({'name': 'restored', **capture(fd, 6)})
    finally:
        os.close(fd)
        print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    main()
