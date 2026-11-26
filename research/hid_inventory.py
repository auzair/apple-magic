#!/usr/bin/env python3
"""Read supported devices' Linux HID descriptors, without device commands."""
import json
from pathlib import Path

PRODUCTS = {'0267': 'keyboard', '0265': 'trackpad', '1109': 'airpods_max'}


def reports(raw):
    state, stack, local, result = {}, [], {}, {}
    offset = 0
    while offset < len(raw):
        prefix = raw[offset]
        offset += 1
        if prefix == 0xfe:
            size = raw[offset]
            offset += 2 + size
            continue
        size = (0, 1, 2, 4)[prefix & 3]
        value = int.from_bytes(raw[offset:offset+size], 'little')
        offset += size
        typ, tag = (prefix >> 2) & 3, prefix >> 4
        if typ == 1:
            if tag == 10:
                stack.append(dict(state))
            elif tag == 11:
                state = stack.pop()
            else:
                state[tag] = value
        elif typ == 2:
            local.setdefault(tag, []).append(value)
        elif typ == 0:
            if tag in (8, 9, 11):
                direction = {8: 'input', 9: 'output', 11: 'feature'}[tag]
                rid = state.get(8, 0)
                key = (direction, rid)
                item = result.setdefault(key, {'type': direction, 'id': f'0x{rid:02x}', 'bits': 0, 'fields': []})
                bits = state.get(7, 0) * state.get(9, 0)
                item['fields'].append({'bit_offset': item['bits'], 'size': state.get(7, 0),
                                       'count': state.get(9, 0), 'usage_page': hex(state.get(0, 0)),
                                       'usages': local.get(0, []), 'flags': hex(value)})
                item['bits'] += bits
            local = {}
    for (_, rid), item in result.items():
        item['bytes_with_id'] = (item['bits'] + 7) // 8 + bool(rid)
    return list(result.values())


def inventory():
    result = []
    for raw in sorted(Path('/sys/class/hidraw').glob('hidraw*')):
        hid = (raw / 'device').resolve()
        uevent = dict(line.split('=', 1) for line in (hid / 'uevent').read_text().splitlines())
        hid_id = uevent.get('HID_ID', '')
        if not hid_id.startswith('0003:000005AC:') or hid_id[-4:].lower() not in PRODUCTS:
            continue
        iface = next(p for p in hid.parents if (p / 'bInterfaceNumber').exists())
        usb = next(p for p in iface.parents if (p / 'idVendor').exists())
        descriptor = (hid / 'report_descriptor').read_bytes()
        endpoints = [{name: (ep / name).read_text().strip() for name in
                      ('bEndpointAddress', 'bmAttributes', 'wMaxPacketSize', 'bInterval')}
                     for ep in sorted(iface.glob('ep_*'))]
        result.append({'kind': PRODUCTS[hid_id[-4:].lower()], 'usb_id': '05ac:' + hid_id[-4:].lower(),
                       'interface': int((iface / 'bInterfaceNumber').read_text(), 16),
                       'hidraw': '/dev/' + raw.name, 'driver': (hid / 'driver').resolve().name,
                       'usbfs': f"/dev/bus/usb/{int((usb/'busnum').read_text()):03}/{int((usb/'devnum').read_text()):03}",
                       'usb_release': (usb / 'bcdDevice').read_text().strip(),
                       'usb_speed_mbps': (usb / 'speed').read_text().strip(),
                       'descriptor_hex': descriptor.hex(), 'reports': reports(descriptor), 'endpoints': endpoints})
    return result


if __name__ == '__main__':
    print(json.dumps(inventory(), indent=2))
