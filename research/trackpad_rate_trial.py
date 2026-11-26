#!/usr/bin/env python3
"""A/B/A trial: original rate, divisor 35, original rate; ten seconds each.

Reads back every SET and restores the original report in finally. Captures
only arrival intervals/contact counts, never coordinates or keyboard input.
"""
import fcntl
import json
import os
import selectors
import signal
import statistics
import time
from hid_inventory import inventory
from trackpad_trial import feature


def run():
    nodes = [n for n in inventory() if n['kind'] == 'trackpad' and n['interface'] == 1]
    if len(nodes) != 1:
        raise RuntimeError('Expected one Lightning trackpad touch interface')
    fd = os.open(nodes[0]['hidraw'], os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    select = selectors.DefaultSelector()
    select.register(fd, selectors.EVENT_READ)
    original = feature(fd, 0x99)
    if len(original) != 3 or original[:2] != b'\x99\xf2' or not 35 <= original[2] <= 97:
        raise RuntimeError('Unexpected report-rate layout; refusing writes')
    def write(value):
        data = bytearray(value)
        n = fcntl.ioctl(fd, (3 << 30) | (len(data) << 16) | (ord('H') << 8) | 6, data, True)
        if n != 3 or feature(fd, 0x99) != value:
            raise RuntimeError('Rate SET/readback mismatch')
    def interrupted(*_):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, interrupted)
    result = {'original': original.hex(' '), 'phases': []}
    changed = False
    try:
        for label, value in [('baseline', original), ('divisor35', b'\x99\xf2\x23'), ('restored', original)]:
            if label != 'baseline':
                changed = True
                write(value)
            end, times, all_packets, intervals = time.monotonic() + 10, [], 0, []
            while time.monotonic() < end:
                for key, _ in select.select(0.05):
                    data = os.read(fd, 4096)
                    now = time.monotonic()
                    all_packets += 1
                    if data and data[0] == 2 and len(data) >= 21 and (len(data)-12) % 9 == 0:
                        if times and now-times[-1] < 0.1:
                            intervals.append(1000*(now-times[-1]))
                        times.append(now)
            median = statistics.median(intervals) if intervals else None
            result['phases'].append({'label': label, 'report': feature(fd, 0x99).hex(' '),
                                      'packets': all_packets, 'active_packets': len(times),
                                      'median_interval_ms': median,
                                      'median_hz': 1000/median if median else None})
    finally:
        if changed:
            write(original)
        result['restored_verified'] = feature(fd, 0x99) == original
        select.close()
        os.close(fd)
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    run()
