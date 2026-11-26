#!/usr/bin/env python3
"""AirPods Max A2096 Lightning USB control research CLI.

Live requests use the matching 05ac:1109 USB device and restore its usbhid
driver. Captures have private local journals. Firmware audit is offline and
requires the user's unmodified 6F25 ioe1.bin and the optional Unicorn package.
"""
import argparse
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import secrets
import socket

import airpods_usb_vendor_live as usb


EXAMPLES = '''Examples on Dora:
  python3 research/airpods_usb.py requests
  python3 research/airpods_usb.py requests --name vendor_os_4
  sudo python3 research/airpods_usb.py status
  sudo python3 research/airpods_usb.py read
  sudo python3 research/airpods_usb.py monitor --samples 10 --interval-ms 1000
  sudo python3 research/airpods_usb.py control c0:41:0:4:40
  sudo python3 research/airpods_usb.py journals list
  sudo python3 research/airpods_usb.py journals show FILE --raw

Offline on a host with Unicorn and an unmodified 6F25 ioe1.bin:
  python3 research/airpods_usb.py firmware audit /path/to/ioe1.bin --sweep
'''


def journal_path(value):
    if value is not None:
        return Path(value)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return usb.JOURNAL_DIR / f'usb-{stamp}-{secrets.token_hex(4)}.json'


def output(result, as_json, rows=None):
    if as_json or rows is None:
        print(json.dumps(result, indent=2))
        return
    print(rows)


def request_lines(rows):
    lines = ['NAME                                 DIR  SETUP                         DESCRIPTION']
    for row in rows:
        setup = (f"{row['bmRequestType']}/{row['bRequest']} "
                 f"v={row['wValue']} i=0x{row['wIndex']:04x} n={row['wLength']}")
        lines.append(f"{row['name']:<36} {row['direction']:<4} {setup:<29} {row['description']}")
    return '\n'.join(lines)


def capture_lines(result):
    lines = [f"USB {result['usb_id']}  driver rebound: {result['rebound']}",
             f"Private journal: {result['private_raw_journal_host']}:"
             f"{result['private_raw_journal_path']}",
             'N  REQUEST                              DIR  RESULT']
    for row in result['requests']:
        if 'errno' in row:
            status = f"{errno.errorcode.get(row['errno'], 'ERR')} (errno {row['errno']})"
        else:
            status = f"{row['returned_bytes']} bytes, SHA-256 {row['sha256'][:16]}..."
            if 'matches_offline' in row:
                status += f", offline match {row['matches_offline']}"
        lines.append(f"{row['iteration']:<2} {row['name']:<36} {row['direction']:<4} {status}")
    return '\n'.join(lines)


def selected_reads(group, names):
    profile = 'vendor' if group == 'verified' else group
    rows = usb.select_requests(profile, names, None)
    if any(not row[2] & 0x80 for row in rows):
        raise ValueError('read and monitor accept IN requests only; use send for a named OUT case')
    return rows


def payload_hex(args):
    if getattr(args, 'data_file', None):
        path = args.data_file
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 256:
            raise ValueError('Data file must be a regular file of at most 256 bytes')
        return path.read_bytes().hex()
    return getattr(args, 'data_hex', None)


def private_journal(path):
    if os.geteuid() != 0:
        raise RuntimeError('Reading a private journal requires sudo')
    if path.is_symlink() or path.resolve().parent != usb.JOURNAL_DIR.resolve():
        raise ValueError('Journal must be a file in the private AirPods journal directory')
    stat = path.stat()
    if stat.st_uid != 0 or stat.st_mode & 0o077:
        raise ValueError('Journal must be root-owned without group or other access')
    return json.loads(path.read_text())


def journal_summary(raw, path):
    keys = ('iteration', 'name', 'direction', 'bmRequestType', 'bRequest',
            'wValue', 'wIndex', 'wLength', 'returned_bytes', 'sha256',
            'matches_offline', 'errno', 'elapsed_ms')
    rows = raw.get('rows', [])
    if raw.get('schema') == 1:
        rows = [dict(row, iteration=1,
                     name=f"vendor_os_{row['wIndex']}" if row.get('wIndex') in (4, 5)
                          else 'legacy_vendor_read',
                     direction='IN', bmRequestType='0xc0', bRequest='0x41',
                     wValue=0) for row in rows]
    return dict(schema=raw.get('schema'), usb_id='05ac:1109',
                rebound=raw.get('rebound'),
                private_raw_journal_host=raw.get('host') or socket.gethostname(),
                private_raw_journal_path=str(path),
                requests=[{key: row[key] for key in keys if key in row}
                          for row in rows])


def firmware_lines(report, sweep):
    if not sweep:
        lines = [f"Offline {report['build']} vendor callback audit: "
                 f"{len(report['requests'])} selected cases; no device I/O"]
        for row in report['requests']:
            actions = ', '.join(call['action'] for call in row['calls'])
            lines.append(f"{row['bmRequestType']}/{row['bRequest']} "
                         f"v={row['wValue']} i={row['wIndex']} n={row['wLength']}: {actions}")
        return '\n'.join(lines)
    lines = ['Offline 6F25 sweep; no device I/O',
             f"HID report descriptor at {report['hid_report_descriptor']['flash_address']}: "
             'report ID 1, 64-byte Input payload, no Feature or Output reports']
    for row in report['code_scan']:
        lines.append(f"Vendor {row['bmRequestType']}: non-stall codes "
                     + ', '.join(row['nonstall_request_codes']))
    for row in report['index_scan']:
        accepted = ', '.join(f"{entry['index']} ({entry['bytes']} bytes)"
                             for entry in row['descriptor_indices'])
        lines.append(f"0x41 {row['bmRequestType']}: indices {accepted}; "
                     f"{row['stalled_indices']} other indices stalled")
    changed = [r for r in report['power_transitions'] if r['posted_event']]
    lines.append(f"Power transition examples posting an event: {len(changed)}/"
                 f"{len(report['power_transitions'])}; both stored fields had to change")
    return '\n'.join(lines)


def build_parser():
    parser = argparse.ArgumentParser(
        description=__doc__, epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    status = commands.add_parser('status', help='Read USB identity and driver; no transfer')
    status.add_argument('--private', action='store_true', help='Include local serial and USB location')
    status.add_argument('--json', action='store_true')

    requests = commands.add_parser('requests', help='List exact setup packets and evidence')
    requests.add_argument('--group', choices=('all', 'vendor', 'usb', 'hid'), default='all')
    requests.add_argument('--name', help='Show one request with full description and live status')
    requests.add_argument('--json', action='store_true')

    for name, description in (
        ('read', 'Capture named IN requests once; defaults to the two verified vendor reads'),
        ('monitor', 'Actively repeat IN requests and journal each response or error')):
        cmd = commands.add_parser(name, help=description)
        cmd.add_argument('names', nargs='*', metavar='REQUEST', help='Named IN requests; overrides --group')
        cmd.add_argument('--group', choices=('verified', 'vendor', 'usb', 'hid', 'all'),
                         default='verified', help='Read group when no names are provided')
        cmd.add_argument('--journal', type=Path, help='New private absolute JSON path; generated if omitted')
        cmd.add_argument('--timeout-ms', type=int, default=350, help='Per request, 100..1000')
        cmd.add_argument('--json', action='store_true', help='Print sanitized machine-readable summary')
        if name == 'monitor':
            cmd.add_argument('--samples', type=int, default=10, help='Number of sweeps, 1..100')
            cmd.add_argument('--interval-ms', type=int, default=1000,
                             help='Delay between sweeps, 0..10000')

    send = commands.add_parser('send', help='Send one named OUT audit case, explicitly enabled')
    send.add_argument('name', help='Named OUT request from the catalog')
    send.add_argument('--allow-out', action='store_true', help='Required to send the OUT request')
    send.add_argument('--journal', type=Path)
    send.add_argument('--timeout-ms', type=int, default=350)
    send.add_argument('--json', action='store_true')
    send_data = send.add_mutually_exclusive_group()
    send_data.add_argument('--data-hex', help='OUT payload; avoid shell history for secrets')
    send_data.add_argument('--data-file', type=Path, help='Read binary OUT payload from a local file')

    control = commands.add_parser('control', help='Send one arbitrary endpoint-zero setup packet')
    control.add_argument('setup', help='TYPE:REQ:VALUE:INDEX:LENGTH (hex:hex:hex:hex:decimal)')
    control.add_argument('--allow-out', action='store_true', help='Required if TYPE indicates OUT')
    control.add_argument('--journal', type=Path)
    control.add_argument('--timeout-ms', type=int, default=350)
    control.add_argument('--json', action='store_true')
    control_data = control.add_mutually_exclusive_group()
    control_data.add_argument('--data-hex', help='OUT payload; avoid shell history for secrets')
    control_data.add_argument('--data-file', type=Path, help='Read binary OUT payload from a local file')

    journals = commands.add_parser('journals', help='List or inspect root-only local captures')
    journal_commands = journals.add_subparsers(dest='journal_command', required=True)
    listing = journal_commands.add_parser('list', help='List filenames in the private journal directory')
    listing.add_argument('--json', action='store_true')
    show = journal_commands.add_parser('show', help='Show a sanitized summary or full raw JSON')
    show.add_argument('path', type=Path)
    show.add_argument('--raw', action='store_true', help='Print the full unsanitized local journal')
    show.add_argument('--json', action='store_true')

    firmware = commands.add_parser('firmware', help='Offline, hash-pinned 6F25 firmware analysis')
    firmware_commands = firmware.add_subparsers(dest='firmware_command', required=True)
    audit = firmware_commands.add_parser('audit', help='Run selected callback cases or exhaustive field sweeps')
    audit.add_argument('image', type=Path, help='Unmodified 6F25 ioe1.bin')
    audit.add_argument('--sweep', action='store_true', help='All 256 vendor codes and 0x41 indices')
    audit.add_argument('--json', action='store_true')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == 'status':
            device, _, _ = usb.find_device()
            row = usb.device_record(device, private=args.private)
            output(row, args.json,
                   f"USB {row['usb_id']} release {row['usb_release']}; "
                   f"{row['interfaces']} HID interface; driver {row['driver']}"
                   + (f"; USB path {row['usb_path']}; serial {row['serial']}"
                      if args.private else ''))
        elif args.command == 'requests':
            rows = [row for row in usb.catalog_rows()
                    if args.group == 'all' or row['group'] == args.group]
            if args.name:
                rows = [row for row in rows if row['name'] == args.name]
                if not rows:
                    raise ValueError('Unknown request in selected group: ' + args.name)
                row = rows[0]
                detail = (f"{row['name']} [{row['direction']}]\n"
                          f"Setup: {row['bmRequestType']}:{row['bRequest']}:"
                          f"{row['wValue']}:0x{row['wIndex']:04x}:{row['wLength']}\n"
                          f"Source: {row['evidence']}\n"
                          f"Firmware site: {row['firmware_site'] or 'not mapped in vendor audit'}\n"
                          f"Meaning: {row['description']}\n"
                          f"Offline: {row['offline_result'] or 'not in vendor audit'}\n"
                          f"Live: {row['live_result']}")
                output(row, args.json, detail)
            else:
                output(rows, args.json, request_lines(rows))
        elif args.command in ('read', 'monitor'):
            rows = selected_reads(args.group, args.names)
            repeat = args.samples if args.command == 'monitor' else 1
            interval = args.interval_ms if args.command == 'monitor' else 0
            result = usb.probe(journal_path(args.journal), rows, timeout_ms=args.timeout_ms,
                               repeat=repeat, interval_ms=interval)
            output(result, args.json, capture_lines(result))
        elif args.command in ('send', 'control'):
            data = payload_hex(args)
            if args.command == 'send':
                by_name = {row[0]: row for row in usb.CATALOG}
                if args.name not in by_name:
                    raise ValueError('Unknown named request: ' + args.name)
                if by_name[args.name][2] & 0x80:
                    raise ValueError('Named request is IN; use read instead')
                rows = usb.select_requests('vendor', [args.name], None, data, args.allow_out)
            else:
                rows = usb.select_requests('vendor', [], args.setup, data, args.allow_out)
            result = usb.probe(journal_path(args.journal), rows, data, args.timeout_ms)
            output(result, args.json, capture_lines(result))
        elif args.command == 'journals':
            if os.geteuid() != 0:
                raise RuntimeError('Private journals require sudo')
            if args.journal_command == 'list':
                rows = sorted(p.name for p in usb.JOURNAL_DIR.glob('*.json') if p.is_file())
                output(rows, args.json, '\n'.join(rows) or '(no journals)')
            else:
                raw = private_journal(args.path)
                if args.raw:
                    print(json.dumps(raw, indent=2))
                else:
                    result = journal_summary(raw, args.path)
                    output(result, args.json, capture_lines(result))
        elif args.command == 'firmware':
            import airpods_usb_access as audit
            image = args.image.read_bytes()
            report = audit.analyze_sweep(image) if args.sweep else audit.analyze(image)
            output(report, args.json, firmware_lines(report, args.sweep))
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
