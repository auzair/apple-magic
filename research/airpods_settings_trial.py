#!/usr/bin/env python3
"""A2096 press-speed setting roundtrips with independent status readback.

Only AACP controls 0x17/0x18 are writable here. Unknown-original settings,
including Crown direction, are never guessed. Journals stay root-only.
"""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import time
from airpods_probe import Probe


class SettingsProbe(Probe):
    def setting(self, control, value):
        if control not in (0x17, 0x18) or len(value) != 4 or value[0] not in (0, 1, 2) or value[1:] != b'\0'*3:
            raise ValueError('Only the two press-speed controls with values 0..2 are permitted')
        if self.controls.get(control) == value:
            return 'already_current'
        self.controls.pop(control, None)
        self.send(bytes.fromhex('040004000900')+bytes([control])+value, 'press_speed_setting')
        self.receive(.8)
        if self.controls.get(control) == value:
            return 'notification'
        self.sock.close()
        self.controls.clear()
        self.connect()
        return 'fresh_session' if self.controls.get(control) == value else None

    def restore_setting(self, control, value):
        for attempt in range(2):
            self.controls.pop(control, None)
            try:
                verified = self.setting(control, value)
                if verified:
                    return verified
            except (OSError, RuntimeError):
                if attempt:
                    raise
            if not attempt:
                if self.sock:
                    self.sock.close()
                self.controls.clear()
                self.connect()
        return None

    def trial(self):
        for control in (0x17, 0x18):
            old = self.controls.get(control)
            if old not in (b'\0'*4, b'\1\0\0\0', b'\2\0\0\0'):
                raise RuntimeError('Original press-speed setting unavailable; no write')
            row = {'control': hex(control), 'original_hex': old.hex(), 'writes': []}
            self.result['trials'].append(row)
            self.record(event='restore_backup', control=hex(control), old_hex=old.hex())
            try:
                for speed in (1, 2):
                    value = bytes([speed, 0, 0, 0])
                    verified = self.setting(control, value)
                    row['writes'].append({'value': speed, 'verification': verified})
                    if not verified:
                        raise RuntimeError('Setting readback failed')
            finally:
                # A failed/unacknowledged write must not be mistaken for a no-op.
                row['restored'] = self.restore_setting(control, old)
                if not row['restored']:
                    raise RuntimeError('Original press-speed restoration not verified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address')
    args = parser.parse_args()
    if os.geteuid() != 0 or not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', args.address):
        parser.error('Run as root with a Bluetooth address')
    os.umask(0o077)
    folder = Path('/var/lib/apple-magic/airpods-research')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    def stop(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    with (folder / ('settings-'+str(time.time_ns())+'.jsonl')).open('x') as journal:
        probe = SettingsProbe(args.address, journal)
        try:
            probe.connect()
            probe.trial()
        finally:
            if probe.sock:
                probe.sock.close()
            print(json.dumps(probe.result, indent=2), flush=True)


if __name__ == '__main__':
    main()
