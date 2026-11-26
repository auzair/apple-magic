#!/usr/bin/env python3
"""Bounded GET-only keyboard survey; raw replies remain root-only on host.

Excludes the identity/pairing family 0x30..0x3f and vendor command/update
reports >= 0xa0. Success means readable, not writable or semantically known.
"""
import errno
import fcntl
import json
import os
from pathlib import Path
import time
from hid_inventory import inventory


def run():
    if os.geteuid() != 0:
        raise RuntimeError('Run with sudo')
    folder = Path('/var/lib/apple-magic/hid-research')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    reports = list(range(1, 0x30)) + list(range(0x90, 0xa0))
    rows = []
    for node in inventory():
        if node['kind'] != 'keyboard':
            continue
        fd = os.open(node['hidraw'], os.O_RDWR | os.O_CLOEXEC)
        try:
            for rid in reports:
                start = time.monotonic()
                buffer = bytearray(256)
                buffer[0] = rid
                row = {'kind': 'keyboard', 'interface': node['interface'], 'id': hex(rid)}
                try:
                    n = fcntl.ioctl(fd, (3 << 30) | (256 << 16) | (ord('H') << 8) | 7, buffer, True)
                    row.update(length=n, hex=bytes(buffer[:n]).hex(' '), id_matches=n > 0 and buffer[0] == rid)
                except OSError as e:
                    row.update(errno=e.errno, error=errno.errorcode.get(e.errno, 'unknown'))
                rows.append(row)
                if time.monotonic() - start > 2:
                    break
                time.sleep(0.025)
        finally:
            os.close(fd)
    target = folder / f'keyboard-survey-{time.time_ns()}.json'
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as output:
        json.dump(rows, output, indent=2)
        output.write('\n')
    print(json.dumps({'private_record': str(target), 'requests': len(rows),
                      'reports': [{k: v for k, v in row.items() if k != 'hex'} for row in rows]}, indent=2))


if __name__ == '__main__':
    run()
