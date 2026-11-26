#!/usr/bin/env python3
"""Bounded device-to-host USB reads for the original Lightning AirPods Max.

Releases only this device's usbhid interface and rebinds it in finally.
No SET_REPORT, vendor OUT, reset, pairing-key, or firmware commands.
"""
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
                ('length', ctypes.c_ushort), ('timeout', ctypes.c_uint), ('data', ctypes.c_void_p)]


READS = (
    ('device_status', 0x80, 0, 0, 2),
    ('configuration', 0x80, 8, 0, 1),
    ('interface', 0x81, 10, 0, 1),
    ('hid_report_descriptor', 0x81, 6, 0x2200, 256),
    ('hid_protocol', 0xa1, 3, 0, 1),
    ('hid_idle_report_1', 0xa1, 2, 1, 1),
    ('hid_input_report_1', 0xa1, 1, 0x0101, 65),
)


def main():
    if os.geteuid() != 0 or ctypes.sizeof(Control) != 24:
        raise SystemExit('Requires root on 64-bit Linux')
    devices = []
    for path in Path('/sys/bus/usb/devices').iterdir():
        try:
            if (path.joinpath('idVendor').read_text().strip(), path.joinpath('idProduct').read_text().strip()) == ('05ac', '1109'):
                devices.append(path)
        except FileNotFoundError:
            pass
    if len(devices) != 1:
        raise SystemExit('Expected exactly one 05ac:1109 device')
    device = devices[0]
    if device.joinpath('bNumInterfaces').read_text().strip() != '1':
        raise SystemExit('Expected the measured single-interface USB layout')
    interface = device.parent / (device.name+':1.0')
    driver = interface.joinpath('driver').resolve(strict=True)
    if driver.name != 'usbhid':
        raise SystemExit('Unexpected driver')
    node = '/dev/bus/usb/{:03d}/{:03d}'.format(int(device.joinpath('busnum').read_text()), int(device.joinpath('devnum').read_text()))
    result = {'usb_id': '05ac:1109', 'usb_release': device.joinpath('bcdDevice').read_text().strip(),
              'timeout_ms': 350, 'requests': [], 'rebound': False}
    fd, detached = None, False
    def stop(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        driver.joinpath('unbind').write_text(interface.name)
        detached = True
        fd = os.open(node, os.O_RDWR)
        for name, typ, request, value, length in READS:
            assert typ & 0x80
            buf = ctypes.create_string_buffer(length)
            control = Control(typ, request, value, 0, length, 350, ctypes.addressof(buf))
            row = {'name': name}
            result['requests'].append(row)
            start = time.monotonic()
            try:
                size = fcntl.ioctl(fd, 0xc0185500, control)
                data = buf.raw[:size]
                row['returned_bytes'] = size
                if name != 'hid_input_report_1':
                    row['hex'] = data.hex()
                else:
                    row['sha256'] = hashlib.sha256(data).hexdigest()
            except OSError as error:
                row['errno'] = error.errno
            row['elapsed_ms'] = round(1000*(time.monotonic()-start), 3)
    finally:
        if fd is not None:
            os.close(fd)
        if detached:
            driver.joinpath('bind').write_text(interface.name)
            result['rebound'] = interface.joinpath('driver').resolve().name == 'usbhid'
        print(json.dumps(result, indent=2))
        if detached and not result['rebound']:
            raise RuntimeError('USB driver rebind not verified')


if __name__ == '__main__':
    main()
