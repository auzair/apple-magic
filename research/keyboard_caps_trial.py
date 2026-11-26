#!/usr/bin/env python3
"""A1644 firmware 0x0870: reversible Feature 09 roundtrip on interface 1.

Older 0x0851 firmware ties this inverted flag to the extra Caps Lock debounce
threshold. This verifies readback, not the physical key timing on 0x0870.
"""
import fcntl
import json
import os
from pathlib import Path
import signal
import time
from hid_inventory import inventory


def report(fd, value=None):
    raw = bytearray(b'\x09\0\0\0' if value is None else value)
    if len(raw) != 4 or raw[0] != 9 or raw[1] not in (0, 1) or raw[2:] != b'\0\0':
        raise ValueError('Only the tested Feature 09 flag is allowed')
    n = fcntl.ioctl(fd, (3 << 30) | (4 << 16) | (ord('H') << 8) | (7 if value is None else 6), raw, True)
    if n != 4 or raw[0] != 9:
        raise RuntimeError('Unexpected feature reply')
    return bytes(raw)


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run with sudo')
    nodes = [n for n in inventory() if n['kind'] == 'keyboard' and n['interface'] == 1]
    if len(nodes) != 1 or nodes[0]['usb_release'] != '0870':
        raise RuntimeError('Requires one tested A1644 firmware 0x0870')
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    folder = Path('/var/lib/apple-magic/hid-research')
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    result = {'usb_id': '05ac:0267', 'usb_release': '0870', 'interface': 1, 'report': '0x09', 'writes': []}
    fd = os.open(nodes[0]['hidraw'], os.O_RDWR | os.O_CLOEXEC)
    try:
        old = report(fd)
        if old[1] not in (0, 1) or old[2:] != b'\0\0':
            raise RuntimeError('Unexpected original setting; refusing writes')
        result['original_hex'] = old.hex()
        with os.fdopen(os.open(folder / f'keyboard-09-original-{time.time_ns()}.json',
                               os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as f:
            json.dump(result, f)
        try:
            for value in (0, 1):
                target = bytes([9, value, 0, 0])
                report(fd, target)
                actual = report(fd)
                result['writes'].append({'requested': target.hex(), 'readback': actual.hex(), 'matches': target == actual})
                if actual != target:
                    raise RuntimeError('Readback mismatch')
        finally:
            report(fd, old)
            result['restored_hex'] = report(fd).hex()
            result['restored'] = result['restored_hex'] == old.hex()
            if not result['restored']:
                raise RuntimeError('RESTORE READBACK FAILED')
    finally:
        os.close(fd)
        print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    main()
