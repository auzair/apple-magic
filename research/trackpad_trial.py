#!/usr/bin/env python3
"""30-second trackpad-only observation; optional bounded three-pulse trial.

Does not grab input, install drivers, or record keyboard data or coordinates.
--pulses briefly uses host-click mode, restoring the original mode in finally.
"""
import argparse
import collections
import fcntl
import json
import os
import selectors
import signal
import statistics
import time
from hid_inventory import inventory


def feature(fd, rid):
    data = bytearray(256)
    data[0] = rid
    size = fcntl.ioctl(fd, (3 << 30) | (256 << 16) | (ord('H') << 8) | 7, data, True)
    if size < 1 or data[0] != rid:
        raise RuntimeError('Unexpected feature response')
    return bytes(data[:size])


def mode(fd, value):
    data = bytearray([0x21, value])
    size = fcntl.ioctl(fd, (3 << 30) | (2 << 16) | (ord('H') << 8) | 6, data, True)
    if size != 2 or feature(fd, 0x21) != bytes(data):
        raise RuntimeError('Host-click mode write/readback failed')


def run(pulses=False):
    devices = [d for d in inventory() if d['kind'] == 'trackpad']
    if len(devices) != 4:
        raise RuntimeError('Expected one Lightning Trackpad with four interfaces')
    selection = selectors.DefaultSelector()
    files = {}
    for d in devices:
        fd = os.open(d['hidraw'], os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        files[d['interface']] = fd
        selection.register(fd, selectors.EVENT_READ, d['interface'])
    actuator = files[2]
    before = {rid: feature(actuator, rid) for rid in (0x21, 0x22, 0x23)}
    if before[0x21] != b'\x21\x00':
        raise RuntimeError('Trial requires normal firmware click mode')
    pulse = bytearray(before[0x22])
    if len(pulse) != 14:
        raise RuntimeError('Unexpected click profile size')
    pulse[0], pulse[-1] = 0x53, 0x12
    # Use the documented low-feedback parameter bytes, preserve the waveform.
    pulse[2], pulse[5], pulse[10] = 0x15, 4, 4
    result = {'duration_seconds': 30, 'pulses_requested': 3 if pulses else 0,
              'pulse_write_lengths': [], 'host_click_enabled_verified': False}
    counts, lengths = collections.Counter(), collections.defaultdict(set)
    pressure, intervals, contacts, times = [], [], collections.Counter(), []
    touched = False
    def interrupted(*_):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, interrupted)
    start = time.monotonic()
    try:
        if pulses:
            touched = True
            mode(actuator, 1)
            result['host_click_enabled_verified'] = True
        deadline, next_pulse = start + 30, start + 1
        while time.monotonic() < deadline:
            now = time.monotonic()
            if pulses and len(result['pulse_write_lengths']) < 3 and now >= next_pulse:
                n = os.write(actuator, pulse)
                result['pulse_write_lengths'].append(n)
                if n != len(pulse):
                    raise RuntimeError('Short actuator write')
                next_pulse += 1
            if touched and now - start > 4:
                mode(actuator, before[0x21][1])
                touched = False
            for key, _ in selection.select(0.02):
                data = os.read(key.fd, 4096)
                if not data:
                    continue
                name = f'interface{key.data}/0x{data[0]:02x}'
                counts[name] += 1
                lengths[name].add(len(data))
                if key.data == 1 and data[0] == 2 and len(data) >= 12 and (len(data)-12) % 9 == 0:
                    ncontacts = (len(data)-12) // 9
                    contacts[ncontacts] += 1
                    stamp = time.monotonic()
                    if ncontacts:
                        times.append(stamp)
                        if len(times) > 1 and stamp-times[-2] < 0.1:
                            intervals.append((stamp-times[-2])*1000)
                    pressure.extend(data[i+7] for i in range(12, len(data), 9))
        result.update(reports=dict(counts), report_lengths={k: sorted(v) for k, v in lengths.items()},
                      contacts=dict(contacts), pressure_samples=len(pressure),
                      pressure_min=min(pressure, default=None), pressure_max=max(pressure, default=None),
                      interval_samples=len(intervals),
                      median_active_interval_ms=statistics.median(intervals) if intervals else None)
    finally:
        if touched:
            mode(actuator, before[0x21][1])
        result['settings_restored'] = all(feature(actuator, rid) == old for rid, old in before.items())
        for fd in files.values():
            os.close(fd)
        selection.close()
        print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pulses', action='store_true')
    run(parser.parse_args().pulses)
