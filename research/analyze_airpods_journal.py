#!/usr/bin/env python3
"""Summarize sensor frames from one private airpods_probe journal, without IDs.

Does not output raw frames, plist properties, device names, addresses or serials.
Vector offsets follow the live accel/gyro descriptors. Physical units and axes
are not calibrated; fused motion and CMA payloads remain opaque here.
"""
import argparse
import collections
import json
from pathlib import Path
import plistlib
import statistics
import struct
from airpods_probe import unpack_rhid


def analyze(path):
    services, phases = {}, {}
    for line in Path(path).read_text().splitlines():
        row = json.loads(line)
        if row.get('direction') != 'in':
            continue
        counts = collections.Counter()
        for dev, kind, header, payload in unpack_rhid(bytes.fromhex(row['hex'])):
            if kind == 0 and payload.startswith(b'<?xml'):
                services[dev] = plistlib.loads(payload).get('AccessoryService', 'unknown')
            elif kind == 2:
                service = services.get(dev, 'unknown')
                if service not in ('accel', 'gyro', 'devmotion6', 'cma'):
                    continue
                key = (row['phase'], service)
                state = phases.setdefault(key, {'lengths': collections.Counter(), 'ids': collections.Counter(),
                    'vectors': [], 'frame_times': [], 'batch_sizes': collections.Counter()})
                counts[key] += 1
                state['lengths'][len(payload)] += 1
                if len(payload) > 1:
                    state['ids'][hex(payload[1])] += 1
                if service in ('accel', 'gyro') and len(payload) == 29 and payload[:2] == b'\0\x01':
                    state['vectors'].append(struct.unpack_from('<3i', payload, 2))
        for key, count in counts.items():
            phases[key]['batch_sizes'][count] += 1
            phases[key]['frame_times'].append(row['time'])
    result = []
    for (phase, service), state in phases.items():
        times = state['frame_times']
        gaps = [b-a for a, b in zip(times, times[1:])]
        item = {'phase': phase, 'service': service, 'payload_lengths': dict(state['lengths']),
                'report_ids': dict(state['ids']), 'input_reports_per_frame': dict(state['batch_sizes']),
                'frame_interval_median_seconds': statistics.median(gaps) if gaps else None}
        if state['vectors']:
            item['xyz_raw_min'] = [min(v[i] for v in state['vectors']) for i in range(3)]
            item['xyz_raw_max'] = [max(v[i] for v in state['vectors']) for i in range(3)]
            item['vector_norm_raw_median'] = statistics.median(sum(x*x for x in v)**.5 for v in state['vectors'])
        result.append(item)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('journal')
    print(json.dumps(analyze(parser.parse_args().journal), indent=2))
