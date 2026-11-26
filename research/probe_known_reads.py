#!/usr/bin/env python3
"""Bounded GET_REPORT probes. No SET, reset, detach, or pairing-key reads."""
import errno
import fcntl
import json
import os
import subprocess
import sys
import time
from hid_inventory import inventory


# Known reports or source-backed candidates; type 1 = input, 3 = feature.
CANDIDATES = {
    ('keyboard', 0): [(1, 0x90)],
    ('keyboard', 1): [(3, 0x09)],
    ('trackpad', 0): [(1, 0x90), (3, 0x99), (3, 0xd9)],
    ('trackpad', 1): [(3, 0x02), (3, 0x99), (3, 0xd9)],
    ('trackpad', 2): [(3, 0x21), (3, 0x22), (3, 0x23), (3, 0x99)],
}


def get_report(node, report_type, report_id, size=256):
    if (report_type, report_id) not in CANDIDATES.get((node['kind'], node['interface']), []):
        raise ValueError('Not in the non-secret read candidate list')
    buffer = bytearray(size)
    buffer[0] = report_id
    number = 7 if report_type == 3 else 0x0a
    fd = os.open(node['hidraw'], os.O_RDWR | os.O_CLOEXEC)
    try:
        n = fcntl.ioctl(fd, (3 << 30) | (size << 16) | (ord('H') << 8) | number, buffer, True)
        return bytes(buffer[:n])
    finally:
        os.close(fd)


if __name__ == '__main__':
    if len(sys.argv) == 5 and sys.argv[1] == '--one':
        node = json.loads(sys.argv[2])
        try:
            print(json.dumps({'raw': get_report(node, int(sys.argv[3]), int(sys.argv[4])).hex()}))
        except OSError as e:
            print(json.dumps({'errno': e.errno}))
        sys.exit(0)
    for node in inventory():
        for report_type, rid in CANDIDATES.get((node['kind'], node['interface']), []):
            row = {'kind': node['kind'], 'interface': node['interface'], 'report_type': report_type, 'report_id': hex(rid)}
            start = time.monotonic()
            try:
                child = subprocess.run([sys.executable, __file__, '--one', json.dumps(node), str(report_type), str(rid)],
                                       capture_output=True, text=True, check=True, timeout=6)
                response = json.loads(child.stdout)
                if 'errno' in response:
                    raise OSError(response['errno'], os.strerror(response['errno']))
                raw = bytes.fromhex(response['raw'])
                row.update(status='ok', length=len(raw), id_matches=bool(raw) and raw[0] == rid, hex=raw.hex(' '))
            except OSError as e:
                row.update(status='error', errno=e.errno, error=errno.errorcode.get(e.errno, 'unknown'))
            except subprocess.TimeoutExpired:
                row.update(status='timeout', error='probe exceeded six seconds')
            row['duration_ms'] = round((time.monotonic() - start) * 1000, 3)
            print(json.dumps(row), flush=True)
            time.sleep(0.1)
