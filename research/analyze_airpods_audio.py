#!/usr/bin/env python3
"""Read a private Linux btmon btsnoop file; emit only codec/transport statistics.

Use on the capture host as root. Select the AirPods ACL handle explicitly.
Never prints addresses, keys, raw audio, signalling payloads, or packet dumps.
RTP identification assumes an A2DP-only audio trial with payload type 96.
"""
import argparse
import collections
import json
from pathlib import Path
import statistics
import struct


def acl_packets(data, handle):
    if data[:16] != b'btsnoop\0'+struct.pack('>II', 1, 2001):
        raise ValueError('Expected Linux monitor btsnoop v1, datalink 2001')
    pos, pending = 16, {}
    while pos < len(data):
        if pos+24 > len(data):
            raise ValueError('Truncated btsnoop record header')
        original, size, flags, drops, timestamp = struct.unpack_from('>IIIIQ', data, pos)
        pos += 24
        if size != original or pos+size > len(data) or drops:
            raise ValueError('Incomplete or dropped capture records')
        packet = data[pos:pos+size]
        pos += size
        opcode, index = flags & 65535, flags >> 16
        if opcode not in (4, 5) or index != 0:
            continue
        if len(packet) < 4:
            raise ValueError('Truncated ACL header')
        field, length = struct.unpack_from('<HH', packet)
        if field & 4095 != handle:
            continue
        if length != len(packet)-4:
            raise ValueError('ACL length mismatch')
        boundary = (field >> 12) & 3
        if boundary in (0, 2):
            if opcode in pending:
                raise ValueError('Incomplete previous L2CAP packet')
            pending[opcode] = bytearray(packet[4:])
        elif boundary == 1 and opcode in pending:
            pending[opcode].extend(packet[4:])
        else:
            continue  # Capture may start in the middle of one packet.
        payload = pending[opcode]
        if len(payload) < 4:
            continue
        size, cid = struct.unpack_from('<HH', payload)
        if len(payload) > size+4:
            raise ValueError('L2CAP length mismatch')
        if len(payload) == size+4:
            del pending[opcode]
            yield timestamp/1e6, opcode, cid, bytes(payload[4:])
    if pending:
        raise ValueError('Capture ends in an incomplete L2CAP packet')


def sbc_frame(payload):
    if len(payload) < 4 or payload[0] != 0x9c:
        raise ValueError('Not an SBC frame')
    flags, bitpool = payload[1:3]
    rate = (16000, 32000, 44100, 48000)[flags >> 6]
    blocks, mode, subbands = 4*(1+((flags >> 4) & 3)), (flags >> 2) & 3, 8 if flags & 1 else 4
    channels = 1 if mode == 0 else 2
    bits = blocks*bitpool*(channels if mode < 2 else 1)+(subbands if mode == 3 else 0)
    length = 4+subbands*channels//2+(bits+7)//8
    return {'rate': rate, 'blocks': blocks, 'mode': ('mono', 'dual_channel', 'stereo', 'joint_stereo')[mode],
            'subbands': subbands, 'bitpool': bitpool, 'frame_bytes': length,
            'samples': blocks*subbands}


def codec_configuration(packet):
    # AVDTP single-packet SET_CONFIGURATION command; configuration TLVs only.
    if len(packet) < 4 or packet[0] & 15 or packet[1] != 3:
        return None
    pos, codec = 4, None
    while pos+2 <= len(packet):
        category, size = packet[pos:pos+2]
        value = packet[pos+2:pos+2+size]
        if len(value) != size:
            return None
        pos += size+2
        if category != 7 or len(value) < 2 or value[0] != 0:
            continue
        if value[1] == 0 and len(value) == 6:
            codec = {'codec': 'SBC', 'rate': {1: 48000, 2: 44100, 4: 32000, 8: 16000}.get(value[2] >> 4),
                     'channel_mode': {1: 'joint_stereo', 2: 'stereo', 4: 'dual_channel', 8: 'mono'}.get(value[2] & 15),
                     'min_bitpool': value[4], 'max_bitpool': value[5]}
        elif value[1] == 2 and len(value) == 8:
            raw = value[2:]
            codec = {'codec': 'AAC', 'object_type_bits': raw[0],
                     'rate': {8: 48000, 16: 44100}.get((raw[1] << 4) | (raw[2] >> 4)),
                     'channels': {4: 2, 8: 1}.get(raw[2] & 12), 'vbr_allowed': bool(raw[3] & 128),
                     'bitrate_field': ((raw[3] & 127) << 16) | (raw[4] << 8) | raw[5]}
    return codec if pos == len(packet) else None


def analyze(data, handle):
    streams, configurations = {}, []
    for clock, direction, cid, packet in acl_packets(data, handle):
        if direction != 4 or cid < 64:
            continue
        config = codec_configuration(packet)
        if config and config not in configurations:
            configurations.append(config)
        if len(packet) > 12 and packet[0] == 128 and packet[1] & 127 == 96:
            seq, timestamp = struct.unpack_from('>HI', packet, 2)
            streams.setdefault(cid, []).append((clock, seq, timestamp, packet[12:]))
    results = []
    for packets in streams.values():
        sequence = [((b[1]-a[1]) & 65535) for a, b in zip(packets, packets[1:])]
        steps = [((b[2]-a[2]) & 0xffffffff) for a, b in zip(packets, packets[1:])]
        if not steps:
            continue
        sbc, frame_count, codec_bytes, per_packet_samples = [], 0, 0, []
        is_sbc = all(len(p[3]) > 4 and 0 < p[3][0] <= 15 and p[3][1] == 0x9c for p in packets)
        if is_sbc:
            for _, _, _, payload in packets:
                count, pos, samples = payload[0], 1, 0
                for _ in range(count):
                    frame = sbc_frame(payload[pos:])
                    pos += frame['frame_bytes']
                    samples += frame['samples']
                    frame_count += 1
                    if frame not in sbc:
                        sbc.append(frame)
                if pos != len(payload):
                    raise ValueError('SBC frame lengths do not fill packet')
                codec_bytes += pos-1
                per_packet_samples.append(samples)
            rates = {s['rate'] for s in sbc}
            if len(rates) != 1:
                raise ValueError('SBC sample rate changed within stream')
            rate = rates.pop()
            media_seconds = sum(per_packet_samples)/rate
        else:
            aac = [c for c in configurations if c['codec'] == 'AAC']
            if len(aac) != 1 or not aac[0]['rate']:
                raise ValueError('Need an unambiguous AAC negotiation in capture')
            rate = aac[0]['rate']
            media_seconds = (sum(steps)+statistics.median(steps))/rate
            codec_bytes = sum(len(p[3]) for p in packets)
        # Avoid startup/drain silence when comparing the steady synthetic signal.
        central = [(i, p) for i, p in enumerate(packets)
                   if rate <= ((p[2]-packets[0][2]) & 0xffffffff) < 11*rate]
        central_samples = sum(per_packet_samples[i] if is_sbc else statistics.median(steps) for i, _ in central)
        central_bytes = sum(len(p[3])-(1 if is_sbc else 0) for _, p in central)
        results.append({'codec': 'SBC' if is_sbc else 'AAC/LATM', 'packets': len(packets),
            'sample_rate': rate, 'sequence_discontinuities': sum(s != 1 for s in sequence),
            'rtp_timestamp_steps': sorted(set(steps)), 'media_seconds': media_seconds,
            'host_first_to_last_seconds': packets[-1][0]-packets[0][0],
            'codec_payload_bits_per_second': codec_bytes*8/media_seconds,
            'payload_bytes_min': min(len(p[3]) for p in packets),
            'payload_bytes_max': max(len(p[3]) for p in packets),
            'central_window': {'selection': 'RTP media offsets 1 <= t < 11 seconds',
                               'seconds': central_samples/rate,
                               'codec_payload_bits_per_second': central_bytes*8*rate/central_samples if central_samples else None},
            **({'sbc_frames': frame_count, 'sbc_frame_formats': sbc} if is_sbc else {})})
    return {'scope': 'Host HCI transport only; no acoustic quality, RF retry, or end-to-end latency measurement',
            'configurations_observed': configurations, 'streams': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--handle', type=lambda v: int(v, 0), required=True)
    args = parser.parse_args()
    if not 0 <= args.handle < 4096:
        parser.error('ACL handle must be 0..4095')
    print(json.dumps(analyze(args.capture.read_bytes(), args.handle), indent=2))


if __name__ == '__main__':
    main()
