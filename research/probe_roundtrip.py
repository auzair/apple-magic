#!/usr/bin/env python3
"""Bounded name and haptic round trips; restore before returning."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import time


def get(fd, rid, size=256):
    b = bytearray(size)
    b[0] = rid
    n = fcntl.ioctl(fd, (3 << 30) | (size << 16) | (ord('H') << 8) | 7, b, True)
    return bytes(b[:n])


def put(fd, data):
    b = bytearray(data)
    n = fcntl.ioctl(fd, (3 << 30) | (len(b) << 16) | (ord('H') << 8) | 6, b, True)
    if n != len(b):
        raise RuntimeError(f'short write {n}/{len(b)}')


def waitname(fd, field, address):
    for _ in range(30):
        r = get(fd, 0x34)
        if len(r) != 77 or r[4:10] != address:
            raise RuntimeError('identity changed')
        if r[13:77] == field:
            return True
        time.sleep(0.1)
    return False


def emit(**data):
    print(json.dumps(data), flush=True)


def find(product, interface):
    found = []
    for p in Path('/sys/class/hidraw').glob('hidraw*'):
        u = dict(line.split('=', 1) for line in (p/'device/uevent').read_text().splitlines())
        if u.get('HID_ID') == f'0003:000005AC:{product:08X}' and u.get('HID_PHYS', '').endswith(f'/input{interface}'):
            found.append('/dev/'+p.name)
    if len(found) != 1:
        raise RuntimeError(f'expected one {product:04x} interface {interface}: {found}')
    return found[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', required=True,
                        help='temporarily rename both devices and change trackpad feedback')
    parser.parse_args()
    backup = Path('/var/lib/apple-magic/backups')
    backup.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(backup, 0o700)
    for kind, product in [('keyboard', 0x0267), ('trackpad', 0x0265)]:
        fd = os.open(find(product, 0), os.O_RDWR)
        old34, old37, old35 = get(fd, 0x34), get(fd, 0x37), get(fd, 0x35)
        if len(old34) != 77 or len(old37) != 66 or old37[0] != 0x37:
            raise RuntimeError('unexpected layout')
        original = old34[13:77]
        target = f'Magic {kind} test'.encode().ljust(64, b'\x00')
        record = {'kind': kind, 'report34': old34.hex(), 'report37': old37.hex(), 'pairing_sha256': hashlib.sha256(old35).hexdigest()}
        bp = backup/f'probe-{kind}-{time.time_ns()}.json'
        bp.write_text(json.dumps(record, indent=2)+'\n')
        os.chmod(bp, 0o600)
        try:
            put(fd, old37[:2]+target)
            staged = get(fd, 0x37) == old37[:2]+target
            published = waitname(fd, target, old34[4:10])
            emit(kind=kind, test='name', staged=staged, published=published)
            if not staged or not published:
                raise RuntimeError('name write did not verify')
        finally:
            try:
                put(fd, old37)
                exact = get(fd, 0x37) == old37 and waitname(fd, original, old34[4:10])
                if not exact:
                    put(fd, old37[:2]+original)
                    if not waitname(fd, original, old34[4:10]):
                        raise RuntimeError('NAME RESTORE FAILED')
                emit(kind=kind, restored_name=original.split(b'\x00')[0].decode(), exact_staging_restored=exact, pairing_unchanged=get(fd, 0x35)==old35)
            finally:
                os.close(fd)

    fd = os.open(find(0x0265, 2), os.O_RDWR)
    saved = {rid: get(fd, rid) for rid in (0x21, 0x22, 0x23)}
    if len(saved[0x22]) != 14 or len(saved[0x23]) != 14:
        raise RuntimeError('unexpected haptic report length')
    bp = backup/f'probe-haptics-{time.time_ns()}.json'
    bp.write_text(json.dumps({hex(k): v.hex() for k, v in saved.items()}, indent=2)+'\n')
    os.chmod(bp, 0o600)
    try:
        for rid, vals in ((0x22, (0x15, 4, 4)), (0x23, (0x10, 0, 0))):
            target = bytearray(saved[rid])
            target[2], target[5], target[10] = vals
            put(fd, target)
            match = get(fd, rid) == target
            emit(kind='trackpad', test='haptics-low', report=hex(rid), verified=match)
            if not match:
                raise RuntimeError('haptic readback mismatch')
    finally:
        try:
            for rid in (0x22, 0x23):
                put(fd, saved[rid])
            ok = all(get(fd, rid) == val for rid, val in saved.items())
            emit(kind='trackpad', haptics_restored=ok)
            if not ok:
                raise RuntimeError('HAPTIC RESTORE FAILED')
        finally:
            os.close(fd)


if __name__ == '__main__':
    main()
