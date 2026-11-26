#!/usr/bin/env python3
"""Compare A2096 playback transports, restoring the initial profile and volume.

Run as the desktop user. Requires pactl, pw-play, ffmpeg, and passwordless
sudo for btmon. Captures stay root-only on the Linux host. This is a quiet
synthetic transport test, not a listening test or acoustic quality score.
"""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time


def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.PIPE).strip()


def listing(kind):
    return json.loads(run('pactl', '-f', 'json', 'list', kind))


def sink_for(address, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        matches = [s for s in listing('sinks')
                   if s['properties'].get('api.bluez5.address') == address]
        if len(matches) == 1:
            return matches[0]
        time.sleep(.2)
    raise RuntimeError('Expected exactly one target Bluetooth playback sink')


def state(sink):
    return {'volume': [v['value'] for v in sink['volume'].values()], 'mute': sink['mute']}


def restore_sink(sink, saved):
    run('pactl', 'set-sink-volume', sink['name'], *map(str, saved['volume']))
    run('pactl', 'set-sink-mute', sink['name'], str(int(saved['mute'])))
    return state(sink_for(sink['properties']['api.bluez5.address'])) == saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address')
    args = parser.parse_args()
    address = args.address.upper()
    if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', address) or os.geteuid() == 0:
        parser.error('Run as the desktop user with the target Bluetooth address')
    if listing('sink-inputs') or listing('source-outputs'):
        raise RuntimeError('Audio is in use; refusing to change profiles')
    cards = [c for c in listing('cards') if c['properties'].get('api.bluez5.address') == address]
    if len(cards) != 1:
        raise RuntimeError('Target card unavailable or ambiguous')
    card = cards[0]
    if (card['properties'].get('device.vendor.id'), card['properties'].get('device.product.id')) != ('bluetooth:004c', '0x200a'):
        raise RuntimeError('Original AirPods Max model guard failed')
    profiles = ('a2dp-sink', 'a2dp-sink-sbc', 'a2dp-sink-sbc_xq')
    if any(p not in card['profiles'] or not card['profiles'][p]['available'] for p in profiles):
        raise RuntimeError('All three playback profiles must be available')
    original_profile = card['active_profile']
    original_sink = state(sink_for(address))
    defaults = [run('pactl', 'get-default-'+kind) for kind in ('sink', 'source')]
    result = {'model': 'AirPods Max A2096', 'stimulus': '12 s independent seeded pink noise, stereo 48 kHz, amplitude 0.12 per channel',
              'playback_volume_percent': 20, 'initial_profile': original_profile,
              'trials': [], 'restoration': {}}
    capture = '/var/lib/apple-magic/airpods-research/audio-'+str(time.time_ns())+'.btsnoop'
    run('sudo', '-n', 'install', '-d', '-m', '0700', str(Path(capture).parent))
    monitor = None
    monitor_pid = None
    player = None
    def stop(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    with tempfile.TemporaryDirectory(prefix='apple-magic-audio-') as temp:
        wav = str(Path(temp) / 'stimulus.wav')
        run('ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
            'anoisesrc=color=pink:amplitude=0.12:duration=12:sample_rate=48000:seed=2096[a];'
            'anoisesrc=color=pink:amplitude=0.12:duration=12:sample_rate=48000:seed=2097[b];'
            '[a][b]amerge=inputs=2',
            '-ac', '2', '-c:a', 'pcm_s16le', wav)
        try:
            monitor = subprocess.Popen(['sudo', '-n', 'sh', '-c',
                'umask 077; echo $$; exec btmon -i 0 -w "$1" >/dev/null', '_', capture],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            monitor_pid = int(monitor.stdout.readline())
            time.sleep(.5)
            if monitor.poll() is not None:
                raise RuntimeError('Bluetooth monitor did not start')
            # Ensure the capture includes negotiation for the initially selected codec.
            run('pactl', 'set-card-profile', card['name'], 'off')
            time.sleep(.5)
            for profile in profiles:
                run('pactl', 'set-card-profile', card['name'], profile)
                sink = sink_for(address)
                saved = state(sink)
                trial = {'profile': profile, 'codec': sink['properties'].get('api.bluez5.codec'),
                         'sample_specification': sink['sample_specification']}
                result['trials'].append(trial)
                try:
                    run('pactl', 'set-sink-volume', sink['name'], '20%')
                    run('pactl', 'set-sink-mute', sink['name'], '0')
                    trial['start_epoch'] = time.time()
                    player = subprocess.Popen(['pw-play', '--target', sink['name'],
                        '--properties', '{ node.dont-reconnect = true }', wav],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    time.sleep(1)
                    if sink_for(address)['state'] != 'RUNNING':
                        raise RuntimeError('Target sink did not start')
                    trial['player_exit'] = player.wait(timeout=20)
                    trial['player_end_epoch'] = time.time()
                    if trial['player_exit']:
                        raise RuntimeError('Playback failed')
                    # Let the remaining codec/transport queue drain at the quiet
                    # volume before restoring gain or replacing the transport.
                    time.sleep(2)
                    trial['end_epoch'] = time.time()
                finally:
                    if player and player.poll() is None:
                        player.terminate()
                        player.wait(timeout=5)
                    trial['volume_restored'] = restore_sink(sink_for(address), saved)
                    if not trial['volume_restored']:
                        raise RuntimeError('Profile volume restoration not verified')
        finally:
            # Continue independent restoration attempts even if one fails.
            errors = []
            try:
                run('pactl', 'set-card-profile', card['name'], original_profile)
                result['restoration']['volume_and_mute'] = restore_sink(sink_for(address), original_sink)
                result['restoration']['profile'] = next(c['active_profile'] for c in listing('cards') if c['name'] == card['name']) == original_profile
            except Exception as error:
                errors.append(type(error).__name__)
            for kind, value in zip(('sink', 'source'), defaults):
                try:
                    if run('pactl', 'get-default-'+kind) != value:
                        run('pactl', 'set-default-'+kind, value)
                    result['restoration']['default_'+kind] = run('pactl', 'get-default-'+kind) == value
                except Exception as error:
                    errors.append(type(error).__name__)
            if monitor_pid and monitor and monitor.poll() is None:
                run('sudo', '-n', 'kill', '-INT', str(monitor_pid))
                monitor.wait(timeout=5)
            result['restoration']['errors'] = errors
            # Only an opaque capture basename is printed, never addresses/audio/keys.
            result['private_capture'] = Path(capture).name
            print(json.dumps(result, indent=2), flush=True)
            if errors or not all(v for k, v in result['restoration'].items() if k != 'errors'):
                raise RuntimeError('Restoration incomplete; see summary')


if __name__ == '__main__':
    main()
