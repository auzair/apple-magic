#!/usr/bin/env python3
"""Observe A2096 Crown/USB events for 1..180 seconds; restore desktop volume.

--silent supplies a zero-PCM Bluetooth stream for an on-head control test.
Raw Bluetooth capture stays root-only. No AACP setting or USB write is sent.
"""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import select
import signal
import subprocess
import tempfile
import time
import wave
from hid_inventory import inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address')
    parser.add_argument('--seconds', type=int, default=60)
    parser.add_argument('--desktop-user', default=os.environ.get('SUDO_USER'))
    parser.add_argument('--silent', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0 or not args.desktop_user or not 1 <= args.seconds <= 180:
        parser.error('Run using sudo from the desktop user; seconds must be 1..180')
    if not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}', args.address):
        parser.error('Expected a Bluetooth address')
    user = pwd.getpwnam(args.desktop_user)
    prefix = ['runuser', '-u', user.pw_name, '--', 'env', 'LC_ALL=C.UTF-8',
              'XDG_RUNTIME_DIR=/run/user/'+str(user.pw_uid)]
    def desktop(*command):
        return subprocess.check_output(prefix+list(command), text=True, stderr=subprocess.DEVNULL).strip()
    def sink():
        matches = [s for s in json.loads(desktop('pactl', '-f', 'json', 'list', 'sinks'))
                   if s['properties'].get('api.bluez5.address') == args.address.upper()]
        if len(matches) != 1:
            raise RuntimeError('Target Bluetooth sink unavailable or ambiguous')
        return matches[0]
    nodes = [n for n in inventory() if n['kind'] == 'airpods_max']
    before = sink()
    if len(nodes) != 1 or before['properties'].get('device.product.id') != '0x200a':
        raise RuntimeError('Expected original Lightning AirPods Max on USB and Bluetooth')
    if args.silent and (json.loads(desktop('pactl', '-f', 'json', 'list', 'sink-inputs')) or
                        json.loads(desktop('pactl', '-f', 'json', 'list', 'source-outputs'))):
        raise RuntimeError('Audio in use; refusing to start a test stream')
    saved = [v['value'] for v in before['volume'].values()]
    os.umask(0o077)
    folder = Path('/var/lib/apple-magic/airpods-research')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    stem = 'crown-'+str(time.time_ns())
    capture, stop_file = folder/(stem+'.btsnoop'), folder/(stem+'.stop')
    monitor = player = None
    fd = None
    start = time.monotonic()
    result = {'silent_stream': args.silent, 'private_capture': capture.name,
              'usb_reports': [], 'volume_changes': [], 'restored': False}
    def stop(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    with tempfile.TemporaryDirectory(prefix='apple-magic-silence-') as temp:
        try:
            fd = os.open(nodes[0]['hidraw'], os.O_RDONLY | os.O_NONBLOCK)
            monitor = subprocess.Popen(['btmon', '-i', '0', '-w', str(capture)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(.2)
            if monitor.poll() is not None:
                raise RuntimeError('Bluetooth monitor did not start')
            if args.silent:
                # This temporary file contains only zero PCM, never captured audio.
                os.chmod(temp, 0o755)
                wav = Path(temp)/'silence.wav'
                with wave.open(str(wav), 'wb') as out:
                    out.setparams((2, 2, 48000, 0, 'NONE', 'not compressed'))
                    for _ in range(args.seconds+4):
                        out.writeframesraw(b'\0'*(48000*4))
                os.chmod(wav, 0o644)
                player = subprocess.Popen(prefix+['pw-play', '--target', before['name'],
                    '--properties', '{ node.dont-reconnect = true }', str(wav)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(.5)
                if sink()['state'] != 'RUNNING':
                    raise RuntimeError('Target silent stream did not start')
            print(json.dumps({'ready': True, 'stop_file': str(stop_file)}), flush=True)
            last = None
            start = time.monotonic()
            while time.monotonic()-start < args.seconds and not stop_file.exists():
                volume = [v['value'] for v in sink()['volume'].values()]
                if volume != last:
                    result['volume_changes'].append({'seconds': round(time.monotonic()-start, 3), 'raw': volume})
                    last = volume
                if select.select([fd], [], [], .2)[0]:
                    data = os.read(fd, 4096)
                    result['usb_reports'].append({'length': len(data), 'report_id': data[0] if data else None})
        finally:
            errors = []
            for process, sig in ((player, signal.SIGTERM), (monitor, signal.SIGINT)):
                if process and process.poll() is None:
                    try:
                        process.send_signal(sig)
                        process.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired) as error:
                        errors.append(type(error).__name__)
            if fd is not None:
                os.close(fd)
            try:
                desktop('pactl', 'set-sink-volume', sink()['name'], *map(str, saved))
                desktop('pactl', 'set-sink-mute', sink()['name'], str(int(before['mute'])))
                after = sink()
                result['restored'] = ([v['value'] for v in after['volume'].values()] == saved and after['mute'] == before['mute'])
            except Exception as error:
                errors.append(type(error).__name__)
            result.update(elapsed_seconds=round(time.monotonic()-start, 3), errors=errors)
            print(json.dumps(result, indent=2), flush=True)
            if errors or not result['restored']:
                raise RuntimeError('Cleanup/restoration was not fully verified')


if __name__ == '__main__':
    main()
