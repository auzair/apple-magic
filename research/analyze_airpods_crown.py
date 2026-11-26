#!/usr/bin/env python3
"""Summarize AVRCP Crown events in a private btmon capture, without identifiers."""
import argparse
import json
from pathlib import Path
from analyze_airpods_audio import acl_packets


def event(packet):
    if len(packet) < 8 or packet[0] & 12 or packet[1:3] != b'\x11\x0e':
        return None
    ctype = packet[3] & 15
    if (len(packet) == 15 and packet[5:9] == b'\0\0\x19\x58'
            and packet[9:14] == b'\x31\0\0\2\x0d' and ctype == 13):
        return {'type': 'volume_changed', 'value': packet[14] & 127}
    if packet[5] == 0x7c and ctype == 0 and len(packet) == 8 and packet[7] == 0:
        return {'type': 'passthrough', 'operation': hex(packet[6] & 127),
                'released': bool(packet[6] & 128)}
    return None


def analyze(data, handle):
    volumes, presses, start = [], [], None
    for timestamp, direction, _, packet in acl_packets(data, handle):
        if start is None:
            start = timestamp
        if direction != 5:
            continue
        parsed = event(packet)
        if parsed and parsed['type'] == 'volume_changed':
            volumes.append(parsed['value'])
        elif parsed:
            presses.append({'seconds': round(timestamp-start, 3), **parsed})
    return {'volume_changed_notifications': len(volumes),
            'first_volume': volumes[0] if volumes else None,
            'last_volume': volumes[-1] if volumes else None,
            'minimum': min(volumes) if volumes else None,
            'maximum': max(volumes) if volumes else None,
            'passthrough': presses}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--handle', type=lambda value: int(value, 0), required=True)
    args = parser.parse_args()
    if not 0 <= args.handle < 4096:
        parser.error('ACL handle must be 0..4095')
    print(json.dumps(analyze(args.capture.read_bytes(), args.handle), indent=2))


if __name__ == '__main__':
    main()
