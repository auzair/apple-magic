#!/usr/bin/env python3
"""Bounded AirPods Max A2096 AACP/RemoteHID research, Linux stdlib only.

Default: read advertised status and sensor Feature/Input reports. No B2P
relay commands. --motion tests only descriptor-declared interval feature 1
on accel/gyro/devmotion6 (or selected --motion-service), restoring each.
--batch compares accel latency 0/500000/0 and restores interval and latency.
--anc cycles Off/ANC/Transparency
and restores the original notified mode. Raw frames stay in a root-only
host journal; stdout contains an allowlisted, identifier-free summary.

Protocol references: LibrePods control_commands.md; MousePods RemoteHID by
Matteo Gaudioso (starman-tech), https://github.com/starman-tech/mousepods
(documentation CC BY 4.0). Independent probe implementation.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import plistlib
import re
import select
import signal
import socket
import statistics
import struct
import time
from hid_inventory import reports

PREFIX = bytes.fromhex('04000400170000080000')
SENSORS = {'accel', 'gyro', 'cma', 'devmotion6'}


def unpack_rhid(data):
    if data[:10] != PREFIX:
        return []
    if len(data) < 16 or int.from_bytes(data[10:12], 'little') != len(data)-12:
        raise ValueError('Bad RemoteHID envelope length')
    body, pos, result = data[12:], 4, []
    while pos < len(body):
        if pos+4 > len(body):
            raise ValueError('Truncated RemoteHID header')
        h, = struct.unpack_from('<I', body, pos)
        n = (h >> 7) & 1023
        if n < 4 or pos+n > len(body):
            raise ValueError('Bad RemoteHID subpacket length')
        result.append((h & 127, (h >> 17) & 7, h, body[pos+4:pos+n]))
        pos += n
    return result


def make_rhid(gen, dev, kind, payload=b''):
    if not (0 <= dev <= 127 and 0 <= kind <= 7 and len(payload) <= 1019):
        raise ValueError('RemoteHID field out of range')
    sub = struct.pack('<I', dev | ((4+len(payload)) << 7) | (kind << 17)) + payload
    body = bytes([0, gen & 255, 0, 0]) + sub
    return PREFIX + struct.pack('<H', len(body)) + body


class Probe:
    def __init__(self, address, journal):
        self.address, self.journal = address, journal
        self.sock = None
        self.gen = 0
        self.devices, self.gets, self.sets, self.controls, self.samples = {}, {}, {}, {}, {}
        self.phase = 'discovery'
        self.result = {'transport': 'AACP L2CAP PSM 0x1001', 'receive_mtu': 2582,
                       'information': {}, 'controls': {}, 'battery': [], 'wear': [],
                       'opcodes': {}, 'services': {}, 'reads': [], 'trials': [], 'errors': []}

    def record(self, **row):
        self.journal.write(json.dumps({'time': time.time(), 'phase': self.phase, **row})+'\n')
        self.journal.flush()

    def send(self, data, label):
        if self.sock.send(data) != len(data):
            raise RuntimeError('Short socket send')
        self.record(direction='out', label=label, hex=data.hex())

    def remote(self, dev, kind, payload=b''):
        self.gen = (self.gen+1) & 255
        self.send(make_rhid(self.gen, dev, kind, payload), f'remotehid_{kind}')

    def parse(self, data):
        if data[:4] != bytes.fromhex('04000400') or len(data) < 6:
            return
        op, = struct.unpack_from('<H', data, 4)
        p = data[6:]
        key = hex(op)
        self.result['opcodes'][key] = self.result['opcodes'].get(key, 0)+1
        if op == 9 and len(p) == 5:
            self.controls[p[0]] = p[1:]
            self.result['controls'][hex(p[0])] = p[1:].hex()
        elif op == 4 and p and len(p) == 1+5*p[0]:
            self.result['battery'] = [dict(zip(('component', 'type', 'percent', 'state', 'status'),
                                                   p[1+i*5:6+i*5])) for i in range(p[0])]
        elif op == 6 and len(p) == 2:
            self.result['wear'].append({'phase': self.phase, 'raw': list(p)})
        elif op == 29 and len(p) >= 5:
            fields = p[5:].split(b'\0')
            for name, index in [('model', 1), ('manufacturer', 2), ('firmware_active', 4),
                                ('firmware_pending', 5), ('hardware_version', 6)]:
                if index < len(fields):
                    value = fields[index].decode('utf-8', 'replace')
                    if len(value) <= 100:
                        self.result['information'][name] = value
        for dev, kind, h, payload in unpack_rhid(data):
            if kind == 0 and payload.startswith(b'<?xml'):
                props = plistlib.loads(payload)
                service = props.get('AccessoryService', 'unknown')
                desc = props.get('ReportDescriptor', b'')
                self.devices[dev] = {'service': service, 'descriptor': desc, 'reports': reports(desc)}
                self.result['services'][service] = {'device_id': dev, 'descriptor_hex': desc.hex(),
                    'reports': reports(desc), 'protected_access': props.get('ProtectedAccess')}
            elif kind == 4:
                self.gets[dev] = (h, payload)
            elif kind == 3:
                self.sets[dev] = (h, payload)
            elif kind == 2:
                self.samples.setdefault((self.phase, dev), []).append((time.monotonic(), h, payload))

    def receive(self, seconds):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            if select.select([self.sock], [], [], min(.2, max(0, end-time.monotonic())))[0]:
                data = self.sock.recv(65535)
                if not data:
                    raise ConnectionError('AirPods closed the session')
                self.record(direction='in', hex=data.hex())
                self.parse(data)

    def connect(self):
        self.sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.sock.settimeout(8)
        self.sock.setsockopt(274, 4, struct.pack('BB', 2, 0))
        opts = bytearray(self.sock.getsockopt(6, 1, 12))
        struct.pack_into('<H', opts, 2, 2582)
        self.sock.setsockopt(6, 1, opts)
        self.sock.connect((self.address, 0x1001))
        self.sock.setblocking(False)
        for label, data in [('handshake', '00000400010002000000000000000000'),
                            ('subscribe_status', '040004000f00ffffffff')]:
            self.send(bytes.fromhex(data), label)
            self.receive(1.5)
        if self.result['information'].get('model') != 'A2096':
            raise RuntimeError('Model A2096 not confirmed; stopping before RemoteHID requests')
        self.remote(0, 0)
        self.receive(3)

    def get(self, dev, typ, rid):
        self.gets.pop(dev, None)
        self.remote(dev, 4, bytes([typ, rid]))
        self.receive(.6)
        reply = self.gets.get(dev)
        self.record(event='get_result', dev=dev, typ=typ, rid=rid,
                    reply_hex=reply[1].hex() if reply else None)
        return reply

    def set_feature(self, dev, rid, value):
        if rid not in (1, 2) or len(value) != 4:
            raise ValueError('Only four-byte sensor interval/latency features are allowed')
        self.sets.pop(dev, None)
        self.remote(dev, 3, bytes([2, rid])+value)
        self.receive(.3)
        reply = self.sets.get(dev)
        # The tested Max responds with payload 00; GET below independently verifies.
        self.record(event='set_result', dev=dev, reply_hex=reply[1].hex() if reply else None)
        checked = self.get(dev, 2, rid)
        return bool(checked and checked[1] == bytes([0, rid])+value)

    def read_sensors(self):
        for dev, node in list(self.devices.items()):
            if node['service'] not in SENSORS:
                continue
            for report in node['reports']:
                if report['type'] not in ('feature', 'input'):
                    continue
                rid = int(report['id'], 16)
                reply = self.get(dev, 2 if report['type'] == 'feature' else 0, rid)
                row = {'service': node['service'], 'type': report['type'], 'report_id': rid,
                       'descriptor_bytes_with_id': report['bytes_with_id'], 'received': reply is not None}
                if reply:
                    h, payload = reply
                    row.update(header=hex(h), response_bytes=len(payload), prefix_hex=payload[:2].hex(),
                               matching_report_id=len(payload) > 1 and payload[1] == rid)
                    # Only interval/config features with exactly four bytes are exposed.
                    if report['type'] == 'feature' and len(payload) == 6 and payload[:2] == bytes([0, rid]):
                        row['value_u32'] = int.from_bytes(payload[2:], 'little')
                self.result['reads'].append(row)

    def motion_trial(self, services=('accel', 'gyro', 'devmotion6')):
        for dev, node in list(self.devices.items()):
            if node['service'] not in services:
                continue
            expected = next((r for r in node['reports'] if r['type'] == 'feature' and r['id'] == '0x01'), None)
            if expected is None or expected['bytes_with_id'] != 5:
                continue
            reply = self.get(dev, 2, 1)
            if not reply or len(reply[1]) != 6 or reply[1][:2] != b'\0\x01':
                continue
            old = reply[1][2:]
            trial = {'kind': 'motion', 'service': node['service'], 'original_interval': int.from_bytes(old, 'little')}
            self.result['trials'].append(trial)
            self.record(event='restore_backup', service=node['service'], old_hex=old.hex())
            try:
                self.phase = 'motion_'+node['service']
                trial['temporary_interval_us'] = 100000
                trial['write_readback_ok'] = self.set_feature(dev, 1, struct.pack('<I', 100000))
                if not trial['write_readback_ok']:
                    raise RuntimeError('Interval readback mismatch')
                self.receive(6)
            finally:
                self.phase = 'restore_'+node['service']
                trial['restore_readback_ok'] = self.set_feature(dev, 1, old)
                if not trial['restore_readback_ok']:
                    raise RuntimeError('Motion interval restore not verified')
            samples = self.samples.get(('motion_'+node['service'], dev), [])
            gaps = [b[0]-a[0] for a, b in zip(samples, samples[1:])]
            trial.update(samples=len(samples), payload_lengths=dict(collections.Counter(len(x[2]) for x in samples)),
                         median_interval_seconds=statistics.median(gaps) if gaps else None,
                         distinct_payloads=len({x[2] for x in samples}))

    def batch_trial(self):
        dev = next((d for d, n in self.devices.items() if n['service'] == 'accel'), None)
        if dev is None:
            raise RuntimeError('Accelerometer service not advertised')
        old = {}
        for rid in (1, 2):
            reply = self.get(dev, 2, rid)
            if not reply or len(reply[1]) != 6 or reply[1][:2] != bytes([0, rid]):
                raise RuntimeError('Original interval/latency unavailable; no batch writes')
            old[rid] = reply[1][2:]
        trial = {'kind': 'batching', 'service': 'accel', 'phases': [],
                 'original': {str(k): int.from_bytes(v, 'little') for k, v in old.items()}}
        self.result['trials'].append(trial)
        self.record(event='restore_backup', values={str(k): v.hex() for k, v in old.items()})
        try:
            if not self.set_feature(dev, 1, struct.pack('<I', 100000)):
                raise RuntimeError('Interval readback mismatch')
            for index, latency in enumerate((0, 500000, 0)):
                self.phase = f'configure_batch_{index}'
                if not self.set_feature(dev, 2, struct.pack('<I', latency)):
                    raise RuntimeError('Latency readback mismatch')
                self.receive(1)
                self.phase = f'accel_latency_{index}_{latency}'
                self.receive(6)
                samples = self.samples.get((self.phase, dev), [])
                gaps = [b[0]-a[0] for a, b in zip(samples, samples[1:])]
                trial['phases'].append({'latency_raw': latency, 'write_readback_ok': True,
                    'samples': len(samples), 'payload_lengths': dict(collections.Counter(len(x[2]) for x in samples)),
                    'gaps_under_10ms': sum(t < .01 for t in gaps), 'gaps_over_300ms': sum(t > .3 for t in gaps),
                    'min_interval_seconds': min(gaps) if gaps else None,
                    'max_interval_seconds': max(gaps) if gaps else None,
                    'median_interval_seconds': statistics.median(gaps) if gaps else None})
        finally:
            self.phase = 'restore_batching'
            trial['restored'] = {}
            # Attempt both restorations even if the first fails.
            failures = []
            for rid in (2, 1):
                try:
                    trial['restored'][str(rid)] = self.set_feature(dev, rid, old[rid])
                    if not trial['restored'][str(rid)]:
                        failures.append(str(rid))
                except (OSError, RuntimeError, ValueError):
                    failures.append(str(rid))
            if failures:
                raise RuntimeError('Batch restore not verified for reports '+','.join(failures))

    def control(self, value):
        if self.controls.get(0x0d) == value:
            return 'already_current'
        self.controls.pop(0x0d, None)
        self.send(bytes.fromhex('0400040009000d')+value, 'listening_mode')
        self.receive(1)
        if self.controls.get(0x0d) == value:
            return 'notification'
        # This Max need not echo writes to the sending session. A new session
        # supplies an independent status snapshot, including the current mode.
        self.sock.close()
        self.controls.clear()
        self.connect()
        return 'fresh_session' if self.controls.get(0x0d) == value else None

    def anc_trial(self):
        old = self.controls.get(0x0d)
        if old not in (b'\1\0\0\0', b'\2\0\0\0', b'\3\0\0\0'):
            raise RuntimeError('No valid original listening mode; no writes')
        trial = {'kind': 'listening_mode', 'original': old[0], 'phases': []}
        self.result['trials'].append(trial)
        self.record(event='restore_backup', control='0x0d', old_hex=old.hex())
        try:
            for mode, name in [(1, 'off'), (2, 'noise_cancellation'), (3, 'transparency')]:
                self.phase = name
                confirmation = self.control(bytes([mode, 0, 0, 0]))
                trial['phases'].append({'mode': mode, 'name': name, 'confirmation': confirmation})
                if not confirmation:
                    raise RuntimeError('Listening-mode readback mismatch')
                self.receive(5)
        finally:
            self.phase = 'restore_anc'
            trial['restore_confirmation'] = self.control(old)
            if not trial['restore_confirmation']:
                raise RuntimeError('Listening-mode restore not verified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address', help='Already bonded AirPods Max Bluetooth address')
    parser.add_argument('--motion', action='store_true')
    parser.add_argument('--motion-service', action='append', choices=sorted(SENSORS),
                        help='With --motion, limit the trial to selected advertised services')
    parser.add_argument('--batch', action='store_true', help='Compare accel latency 0/500000/0, then restore')
    parser.add_argument('--anc', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0 or not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', args.address):
        parser.error('Run with sudo and a Bluetooth address')
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    os.umask(0o077)
    folder = Path('/var/lib/apple-magic/airpods-research')
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    with (folder / f'session-{time.time_ns()}.jsonl').open('x') as journal:
        probe = Probe(args.address, journal)
        try:
            probe.connect()
            probe.read_sensors()
            if args.motion:
                probe.motion_trial(args.motion_service or ('accel', 'gyro', 'devmotion6'))
            if args.batch:
                probe.batch_trial()
            if args.anc:
                probe.anc_trial()
        except (OSError, ValueError, RuntimeError) as error:
            probe.result['errors'].append(type(error).__name__+': '+str(error))
            raise
        finally:
            if probe.sock:
                probe.sock.close()
            print(json.dumps(probe.result, indent=2), flush=True)


if __name__ == '__main__':
    main()
