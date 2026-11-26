#!/usr/bin/env python3
"""Local AirPods Max USB inspection with a private unsanitized journal.

Temporarily releases only the matching usbhid interface, then rebinds it in
finally. Known read profiles, explicit raw control transfers, and repeated
request monitoring are supported. Raw data remains in a private local file.
"""
import argparse
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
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
CATALOG = (
    ('vendor_os_4', 'vendor', 0xc0, 0x41, 0, 4, 40),
    ('vendor_os_5', 'vendor', 0xc0, 0x41, 0, 5, 90),
    ('vendor_os_6_stall', 'vendor', 0xc0, 0x41, 0, 6, 90),
    ('vendor_power_120_240_offline_case', 'vendor', 0x40, 0x40, 120, 240, 0),
    ('vendor_os_4_out', 'vendor', 0x40, 0x41, 0, 4, 0),
    ('vendor_os_5_out', 'vendor', 0x40, 0x41, 0, 5, 0),
    ('vendor_unknown_42_stall', 'vendor', 0x40, 0x42, 0, 0, 0),
    ('device_status', 'usb', 0x80, 0, 0, 0, 2),
    ('configuration', 'usb', 0x80, 8, 0, 0, 1),
    ('interface', 'usb', 0x81, 10, 0, 0, 1),
    ('hid_report_descriptor', 'hid', 0x81, 6, 0x2200, 0, 256),
    ('hid_protocol', 'hid', 0xa1, 3, 0, 0, 1),
    ('hid_idle_report_1', 'hid', 0xa1, 2, 1, 0, 1),
    ('hid_input_report_1', 'hid', 0xa1, 1, 0x0101, 0, 65),
)
FIRMWARE_AUDIT_RESULTS = {
    'vendor_os_4': '40-byte fixed descriptor response',
    'vendor_os_5': '90-byte fixed descriptor response',
    'vendor_os_6_stall': 'control-pipe stall',
    'vendor_power_120_240_offline_case': 'acknowledge; store [240, 120]; post event 0x05000007',
    'vendor_os_4_out': 'zero-length response selected from descriptor table',
    'vendor_os_5_out': 'zero-length response selected from descriptor table',
    'vendor_unknown_42_stall': 'control-pipe stall',
}
REQUEST_DETAILS = {
    'vendor_os_4': ('Static 40-byte Microsoft OS descriptor shaped response at 0x0806ff3c.',
                    '40 bytes and offline SHA-256 matched on Dora.'),
    'vendor_os_5': ('Static 90-byte Microsoft OS descriptor shaped response at 0x0806fee0.',
                    '90 bytes and offline SHA-256 matched on Dora.'),
    'vendor_os_6_stall': ('Negative 0x41 selector; the firmware callback has only indices 4 and 5.',
                          'Stalled with EPIPE on Dora.'),
    'vendor_power_120_240_offline_case':
        ('Synthetic audit inputs for rear USB power bookkeeping; both stored fields must change to post event.',
         'Not sent live.'),
    'vendor_os_4_out': ('Zero-length OUT selection of the 40-byte descriptor table in the offline callback.',
                        'Dora: returned 0 bytes; usbhid rebound; index-4 IN reply unchanged.'),
    'vendor_os_5_out': ('Zero-length OUT selection of the 90-byte descriptor table in the offline callback.',
                        'Dora: returned 0 bytes; usbhid rebound; both IN replies unchanged.'),
    'vendor_unknown_42_stall': ('Negative request-code case; the callback stalls.',
                                 'Not sent live.'),
    'device_status': ('USB standard GET_STATUS for the device.', 'Returned 2 bytes on Dora.'),
    'configuration': ('USB standard GET_CONFIGURATION.', 'Returned configuration 1 on Dora.'),
    'interface': ('USB standard GET_INTERFACE for interface 0.', 'Returned alternate setting 0 on Dora.'),
    'hid_report_descriptor':
        ('USB GET_DESCRIPTOR for the 24-byte vendor HID report descriptor at 0x08078544; '
         'one 64-byte Input report, no Feature or Output report.', 'Returned 24 bytes on Dora.'),
    'hid_protocol': ('HID GET_PROTOCOL for interface 0.', 'Returned 1 byte on Dora.'),
    'hid_idle_report_1': ('HID GET_IDLE for report ID 1.', 'Returned 1 byte on Dora.'),
    'hid_input_report_1':
        ('HID GET_REPORT Input ID 1; asks for the 64-byte payload plus report ID.',
         'Timed out at 350 ms on Dora; firmware helper requires interface 2 for its substantive path.'),
}
FIRMWARE_SITES = {
    'vendor_os_4': '0x08035a0e selector, 0x08035a18 length cap, 0x0806ff3c table',
    'vendor_os_5': '0x08035a0e selector, 0x08035a30 length cap, 0x0806fee0 table',
    'vendor_os_6_stall': '0x08035a16 default branch to 0x080359d0 stall',
    'vendor_power_120_240_offline_case': '0x08035a00 to 0x0801aa9c power helper',
    'vendor_os_4_out': '0x08035a0e selector, 0x08035a18 length cap',
    'vendor_os_5_out': '0x08035a0e selector, 0x08035a30 length cap',
    'vendor_unknown_42_stall': '0x080359f6 default branch to 0x080359d0 stall',
    'hid_report_descriptor': '0x08078544 static report descriptor; 0x080365d4 HID setup',
    'hid_protocol': '0x080365d4 HID setup',
    'hid_idle_report_1': '0x080365d4 HID setup',
    'hid_input_report_1': '0x080365d4 HID setup to 0x0801a9b4 helper (interface 2 gate)',
}
JOURNAL_DIR = Path('/var/lib/apple-magic/airpods-research')


def catalog_rows():
    rows = []
    for name, group, typ, request, value, index, length in CATALOG:
        description, live_result = REQUEST_DETAILS[name]
        rows.append(dict(name=name, group=group, profile=group,
                         direction='IN' if typ & 0x80 else 'OUT',
                         bmRequestType=f'0x{typ:02x}', bRequest=f'0x{request:02x}',
                         wValue=f'0x{value:04x}', wIndex=index, wLength=length,
                         description=description,
                         evidence='6F25 vendor callback audit' if group == 'vendor'
                                  else 'standard USB/HID probe',
                         firmware_site=FIRMWARE_SITES.get(name),
                         offline_result=FIRMWARE_AUDIT_RESULTS.get(name),
                         firmware_audit_result=FIRMWARE_AUDIT_RESULTS.get(name),
                         live_result=live_result))
    return rows


def parse_control(spec, out_hex=None, allow_out=False, authorized=False):
    """Five colon-separated fields; first four hex, length decimal."""
    parts = spec.split(':')
    if len(parts) != 5:
        raise ValueError('Use TYPE:REQUEST:VALUE:INDEX:LENGTH, e.g. c0:41:0:4:40')
    try:
        typ, request, value, index = (int(part, 16) for part in parts[:4])
        length = int(parts[4], 10)
    except ValueError as error:
        raise ValueError('Invalid control request') from error
    if not 0 <= typ <= 255 or not 0 <= request <= 255 or not 0 <= value <= 65535 or not 0 <= index <= 65535:
        raise ValueError('Request field out of range')
    maximum = 65535 if authorized else 256
    if not 0 <= length <= maximum:
        raise ValueError(f'Length must be 0..{maximum} bytes')
    if typ & 0x80:
        if out_hex is not None or (length == 0 and not authorized):
            raise ValueError('IN request needs positive length and no OUT data in standard mode')
    else:
        if not (allow_out or authorized):
            raise ValueError('OUT request requires --allow-out or --authorized')
        try:
            payload = bytes.fromhex(out_hex or '')
        except ValueError as error:
            raise ValueError('Invalid --out-hex payload') from error
        if len(payload) != length:
            raise ValueError('OUT payload length must match LENGTH')
    return ('raw_control', 'raw', typ, request, value, index, length)


def select_requests(profile, names, control, out_hex=None, allow_out=False,
                    authorized=False):
    by_name = {row[0]: row for row in CATALOG}
    if names:
        unknown = set(names) - by_name.keys()
        if unknown:
            raise ValueError('Unknown request: ' + ', '.join(sorted(unknown)))
        chosen = [by_name[name] for name in names]
    else:
        chosen = ([] if control else [row for row in CATALOG
                                      if row[2] & 0x80 and (profile == 'all' or row[1] == profile)
                                      and (profile != 'vendor' or row[0] != 'vendor_os_6_stall')])
    if control:
        chosen.append(parse_control(control, out_hex, allow_out, authorized))
    if any(not row[2] & 0x80 for row in chosen):
        if not (allow_out or authorized) or len(chosen) != 1:
            raise ValueError('Select one OUT request with --allow-out or --authorized')
        expected = chosen[0][6]
        try:
            payload = bytes.fromhex(out_hex or '')
        except ValueError as error:
            raise ValueError('Invalid --out-hex payload') from error
        if len(payload) != expected:
            raise ValueError('OUT payload length must match wLength')
    elif out_hex is not None or allow_out:
        raise ValueError('--out-hex and --allow-out require an OUT request')
    return chosen


def validate_device_safety(requests):
    """Keep host enumeration intact; raw vendor/class transfers remain explicit."""
    disruptive = {5: 'SET_ADDRESS', 7: 'SET_DESCRIPTOR',
                  9: 'SET_CONFIGURATION', 11: 'SET_INTERFACE'}
    for name, group, typ, request, value, index, length in requests:
        standard_out = not typ & 0x80 and not typ & 0x60
        if standard_out and request in disruptive:
            raise ValueError(disruptive[request] + ' is withheld to preserve USB enumeration')
        if standard_out and request == 3 and value == 2 and typ & 0x1f == 0:
            raise ValueError('USB test mode is withheld to preserve device access')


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


def device_record(device, private=False):
    record = {'usb_id': '05ac:1109', 'usb_release': (device / 'bcdDevice').read_text().strip(),
              'interfaces': int((device / 'bNumInterfaces').read_text().strip()),
              'class': '03', 'driver': 'usbhid'}
    if private:
        record.update(usb_path=device.name,
                      busnum=int((device / 'busnum').read_text()),
                      devnum=int((device / 'devnum').read_text()),
                      serial=(device / 'serial').read_text().strip() if (device / 'serial').exists() else None)
    return record


def check_output(raw_output):
    if os.geteuid() != 0 or ctypes.sizeof(Control) != 24:
        raise RuntimeError('Capture requires root on 64-bit Linux')
    if not raw_output.is_absolute() or raw_output.exists() or raw_output.is_symlink():
        raise ValueError('Raw output must be a new absolute filename')
    raw_output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    stat = raw_output.parent.stat()
    if raw_output.parent.is_symlink() or stat.st_uid != 0 or stat.st_mode & 0o077:
        raise ValueError('Raw output directory must be root-owned and private (0700)')


def probe(raw_output, requests=None, out_hex=None, timeout_ms=350, repeat=1,
          interval_ms=0, authorized=False):
    check_output(raw_output)
    if requests is None:
        requests = select_requests('vendor', [], None)
    timeout_limit = (1, 30000) if authorized else (100, 1000)
    repeat_limit = 1000 if authorized else 100
    interval_limit = 60000 if authorized else 10000
    if not timeout_limit[0] <= timeout_ms <= timeout_limit[1] or not 1 <= repeat <= repeat_limit or not 0 <= interval_ms <= interval_limit:
        raise ValueError(f'Use timeout {timeout_limit[0]}..{timeout_limit[1]} ms, '
                         f'repeat 1..{repeat_limit}, interval 0..{interval_limit} ms')
    if not requests or len(requests) > 16:
        raise ValueError('Select 1..16 requests')
    if any(row[6] > (65535 if authorized else 256) for row in requests):
        raise ValueError('Request length exceeds mode limit')
    validate_device_safety(requests)
    payload = bytes.fromhex(out_hex or '')
    device, interface, driver = find_device()
    record = device_record(device, private=True)
    node = '/dev/bus/usb/{:03d}/{:03d}'.format(record['busnum'], record['devnum'])
    raw = {'schema': 2, 'host': socket.gethostname(), 'device': record,
           'timeout_ms': timeout_ms, 'repeat': repeat, 'interval_ms': interval_ms,
           'authorized': authorized,
           'rows': [], 'rebound': False}
    fd, detached = None, False

    def stop(*_):
        raise KeyboardInterrupt

    old_handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP)}
    for sig in old_handlers:
        signal.signal(sig, stop)
    try:
        driver.joinpath('unbind').write_text(interface.name)
        detached = True
        fd = os.open(node, os.O_RDWR)
        for iteration in range(repeat):
            for name, group, typ, request, value, index, length in requests:
                row = {'iteration': iteration + 1, 'name': name, 'group': group,
                       'direction': 'IN' if typ & 0x80 else 'OUT',
                       'bmRequestType': f'0x{typ:02x}', 'bRequest': f'0x{request:02x}',
                       'wValue': value, 'wIndex': index, 'wLength': length}
                raw['rows'].append(row)
                outgoing = payload if not typ & 0x80 else b''
                if not typ & 0x80 and len(outgoing) != length:
                    raise RuntimeError('OUT payload length mismatch')
                buf = ctypes.create_string_buffer(outgoing or bytes(max(length, 1)))
                control = Control(typ, request, value, index, length,
                                  timeout_ms, ctypes.addressof(buf))
                start = time.monotonic()
                try:
                    size = fcntl.ioctl(fd, 0xc0185500, control)
                    data = buf.raw[:size] if typ & 0x80 else outgoing
                    row.update(returned_bytes=size, raw_hex=data.hex(),
                               sha256=hashlib.sha256(data).hexdigest())
                    if name in ('vendor_os_4', 'vendor_os_5'):
                        expected_length, expected_hash = EXPECTED[index]
                        row['matches_offline'] = size == expected_length and row['sha256'] == expected_hash
                except OSError as error:
                    row.update(errno=error.errno, error=error.strerror)
                row['elapsed_ms'] = round(1000 * (time.monotonic() - start), 3)
            if iteration + 1 < repeat and interval_ms:
                time.sleep(interval_ms / 1000)
    finally:
        if fd is not None:
            os.close(fd)
        if detached:
            try:
                driver.joinpath('bind').write_text(interface.name)
                raw['rebound'] = interface.joinpath('driver').resolve().name == 'usbhid'
            except OSError as error:
                raw['rebind_error'] = str(error)
            handle = os.open(raw_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(handle, 'w') as stream:
                json.dump(raw, stream, indent=2)
                stream.write('\n')
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
        if detached and not raw['rebound']:
            raise RuntimeError('USB driver rebind not verified; raw journal saved')
    keys = ('iteration', 'name', 'direction', 'bmRequestType', 'bRequest',
            'wValue', 'wIndex', 'wLength',
            'returned_bytes', 'sha256', 'matches_offline', 'errno', 'elapsed_ms')
    return {'schema': 2, 'usb_id': '05ac:1109', 'rebound': raw['rebound'],
            'authorized': authorized,
            'requests': [{key: row[key] for key in keys if key in row} for row in raw['rows']],
            'private_raw_journal_host': raw['host'],
            'private_raw_journal_path': str(raw_output),
            'private_raw_journal_mode': '0600 root:root'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--status', action='store_true', help='Live USB identity and driver, no transfer')
    actions.add_argument('--catalog', action='store_true', help='Known request definitions')
    actions.add_argument('--view', type=Path, help='Print an unsanitized local journal, no USB I/O')
    actions.add_argument('--list-journals', action='store_true', help='List local raw journal filenames')
    parser.add_argument('--private', action='store_true', help='Include identifiers in --status')
    parser.add_argument('--raw-output', type=Path, help='New root-only JSON file for a capture')
    parser.add_argument('--profile', choices=('vendor', 'usb', 'hid', 'all'), default='vendor')
    parser.add_argument('--select', action='append', default=[], metavar='NAME',
                        help='Use only a named catalog request; repeatable')
    parser.add_argument('--control', metavar='TYPE:REQ:VALUE:INDEX:LENGTH',
                        help='Append one raw control request; first four fields hex, length decimal')
    parser.add_argument('--out-hex', help='Payload bytes for an OUT control request')
    parser.add_argument('--allow-out', action='store_true', help='Explicitly enable one OUT request')
    parser.add_argument('--authorized', action='store_true',
                        help='Direct raw mode: OUT without --allow-out and full USB wLength range')
    parser.add_argument('--timeout-ms', type=int, default=350)
    parser.add_argument('--repeat', type=int, default=1, help='Repeat selected requests up to 100 times')
    parser.add_argument('--interval-ms', type=int, default=0, help='Delay between repeats, up to 10000 ms')
    args = parser.parse_args()
    try:
        if args.status:
            device, _, _ = find_device()
            result = device_record(device, private=args.private)
        elif args.catalog:
            result = catalog_rows()
        elif args.view:
            if os.geteuid() != 0:
                raise RuntimeError('Viewing a private journal requires sudo')
            result = json.loads(args.view.read_text())
        elif args.list_journals:
            if os.geteuid() != 0:
                raise RuntimeError('Listing private journals requires sudo')
            result = sorted(p.name for p in JOURNAL_DIR.glob('*.json') if p.is_file())
        else:
            if not args.raw_output:
                parser.error('Use --raw-output for a capture, or --status/--catalog/--view/--list-journals')
            requests = select_requests(args.profile, args.select, args.control,
                                       args.out_hex, args.allow_out, args.authorized)
            result = probe(args.raw_output, requests, args.out_hex,
                           args.timeout_ms, args.repeat, args.interval_ms,
                           args.authorized)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
