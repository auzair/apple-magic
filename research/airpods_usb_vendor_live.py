#!/usr/bin/env python3
"""Read-only 6F25 AirPods Max USB vendor probe with a private raw local journal.

Temporarily releases only the matching usbhid interface, then rebinds it in
finally. Sends only two fixed vendor IN requests. Requires root on Linux.
"""
import argparse
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import time


class Control(ctypes.Structure):
    _fields_ = [('request_type', ctypes.c_ubyte), ('request', ctypes.c_ubyte),
                ('value', ctypes.c_ushort), ('index', ctypes.c_ushort),
                ('length', ctypes.c_ushort), ('timeout', ctypes.c_uint),
                ('data', ctypes.c_void_p)]


EXPECTED = {
    4: (40, 'd0c6e8140b20354828eee3016fc20c6721e09209a6446eca974cdbed612dfabe'),
    5: (90, '85bbe68782a28c15e8a3e17a36619cc0e6a8bc19a948daab1f768ed64ec8772b'),
}


def find_device():
    devices = []
    for path in Path('/sys/bus/usb/devices').iterdir():
        try:
            if ((path / 'idVendor').read_text().strip(),
                    (path / 'idProduct').read_text().strip()) == ('05ac', '1109'):
                devices.append(path)
        except (FileNotFoundError, NotADirectoryError):
            pass
    if len(devices) != 1:
        raise RuntimeError('Expected exactly one 05ac:1109 headset')
    device = devices[0]
    if (device / 'bNumInterfaces').read_text().strip() != '1':
        raise RuntimeError('Expected one USB interface')
    interface = device.parent / (device.name + ':1.0')
    driver = interface.joinpath('driver').resolve(strict=True)
    if driver.name != 'usbhid' or (interface / 'bInterfaceClass').read_text().strip() != '03':
        raise RuntimeError('Expected the current HID interface bound to usbhid')
    return device, interface, driver


def probe(raw_output):
    if os.geteuid() != 0 or ctypes.sizeof(Control) != 24:
        raise RuntimeError('Requires root on 64-bit Linux')
    device, interface, driver = find_device()
    node = '/dev/bus/usb/{:03d}/{:03d}'.format(
        int((device / 'busnum').read_text()), int((device / 'devnum').read_text()))
    raw = {'schema': 1, 'usb_id': '05ac:1109', 'usb_path': device.name,
           'serial': (device / 'serial').read_text().strip() if (device / 'serial').exists() else None,
           'busnum': int((device / 'busnum').read_text()),
           'devnum': int((device / 'devnum').read_text()),
           'release': (device / 'bcdDevice').read_text().strip(),
           'request_type': '0xc0', 'request': '0x41', 'timeout_ms': 350,
           'rows': [], 'rebound': False}
    fd, detached = None, False

    def stop(*_):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        driver.joinpath('unbind').write_text(interface.name)
        detached = True
        fd = os.open(node, os.O_RDWR)
        for index, (expected_length, expected_hash) in EXPECTED.items():
            buf = ctypes.create_string_buffer(expected_length)
            control = Control(0xc0, 0x41, 0, index, expected_length,
                              350, ctypes.addressof(buf))
            row = {'wIndex': index, 'wLength': expected_length}
            start = time.monotonic()
            try:
                size = fcntl.ioctl(fd, 0xc0185500, control)
                data = buf.raw[:size]
                row.update(returned_bytes=size, raw_hex=data.hex(),
                           sha256=hashlib.sha256(data).hexdigest(),
                           matches_offline=(size == expected_length and
                                            hashlib.sha256(data).hexdigest() == expected_hash))
            except OSError as error:
                row.update(errno=error.errno, error=error.strerror)
            row['elapsed_ms'] = round((time.monotonic() - start) * 1000, 3)
            raw['rows'].append(row)
    finally:
        if fd is not None:
            os.close(fd)
        if detached:
            driver.joinpath('bind').write_text(interface.name)
            raw['rebound'] = interface.joinpath('driver').resolve().name == 'usbhid'
        raw_output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if raw_output.parent.stat().st_mode & 0o077:
            raise RuntimeError('Raw output directory must be private (mode 0700)')
        handle = os.open(raw_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, 'w') as stream:
            json.dump(raw, stream, indent=2)
            stream.write('\n')
        if detached and not raw['rebound']:
            raise RuntimeError('USB driver rebind not verified; raw journal saved')
    return {'schema': 1, 'usb_id': '05ac:1109', 'rebound': raw['rebound'],
            'requests': [{key: row[key] for key in
                          ('wIndex', 'wLength', 'returned_bytes', 'sha256',
                           'matches_offline', 'errno', 'elapsed_ms') if key in row}
                         for row in raw['rows']],
            'raw_journal_host': 'dora', 'raw_journal_private': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-output', type=Path, required=True,
                        help='New root-only JSON file under a private directory')
    args = parser.parse_args()
    print(json.dumps(probe(args.raw_output), indent=2))


if __name__ == '__main__':
    main()
