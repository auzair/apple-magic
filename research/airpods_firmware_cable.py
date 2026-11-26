#!/usr/bin/env python3
"""Static A2096 cable firmware checks and Belfield packet decoder.

Reads unmodified 6F25 ioe1/rkos images without executing firmware or
intercepting peripheral operations. Historical modeled-peripheral results
remain in validation/airpods-cable-emulation-6F25-20261126.json.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct


IOE_SHA256 = '633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b'
RKOS_SHA256 = '09b9957a5b906d7dae62def086bd0422d926e655691096b118c0539e89ba3780'
IOE_BASE = 0x08002000
FLOW_CALLS = (
    ('ioe1', 'rear_port_idbus_transaction', 0x08016eec, 0x08018654),
    ('ioe1', 'mikey_pin_route', 0x0801722a, 0x08017ade),
    ('ioe1', 'usb_pin_route', 0x080170a0, 0x08017ade),
    ('rkos', 'belfield_device_info', 0x0009489e, 0x000aa324),
    ('rkos', 'belfield_mode_four_setup', 0x000948dc, 0x000aa4a4),
    ('rkos', 'internal_b2p_product_id_send', 0x0009547c, 0x000ad40c),
    ('ioe1', 'b2p_product_id_dispatch', 0x0801dabe, 0x08008cec),
    ('ioe1', 'aux_mode_request', 0x08008d3a, 0x08008cc0),
    ('ioe1', 'rear_port_mode_four_route', 0x080172e8, 0x08017ade),
    ('ioe1', 'rear_port_mode_four_flag', 0x0801730e, 0x0803751c),
)
UART_STRINGS = (
    ('ioe1', 0x66057, b'transport:enum<uart|usb>(uart)'),
    ('ioe1', 0x6623b, b'usb serial'),
    ('ioe1', 0x6625f, b'debug uart'),
    ('rkos', 0xd5c44, b'UART0'),
    ('rkos', 0xd5c4a, b'UART1'),
)
REAR_STATE_TARGETS = (
    0x080170f8, 0x08017206, 0x08017228, 0x080172a4, 0x080172e2,
    0x08017316, 0x0801732e, 0x0801733a, 0x08017348,
)


def require_hash(image, expected, name):
    digest = hashlib.sha256(image).hexdigest()
    if digest != expected:
        raise ValueError(f'Unknown {name} SHA-256; refusing unreviewed addresses')
    return digest


def crc16(data):
    """Belfield FIFO packet CRC: reflected 0xa001, initial/final XOR zero."""
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return value


def decode_fifo_packets(data):
    """Validate the firmware's length-prefixed setup packets, not wire samples."""
    packets = []
    offset = 0
    while offset < len(data):
        if len(data) - offset < 6:
            raise ValueError('Truncated FIFO packet header')
        header = data[offset:offset + 6]
        length = header[1]
        if not 1 <= length <= 13 or header[0] != 0 or header[3:5] != b'\xc0\x00' or header[5] != length:
            raise ValueError('Unsupported FIFO packet header')
        end = offset + length + 7
        if end > len(data):
            raise ValueError('Truncated FIFO packet')
        packet = data[offset:end]
        checksum = crc16(packet[:-2])
        if int.from_bytes(packet[-2:], 'big') != checksum:
            raise ValueError('FIFO packet CRC mismatch')
        packets.append(dict(header_hex=header.hex(), payload_hex=packet[6:-2].hex(),
                            crc_hex=f'{checksum:04x}', packet_hex=packet.hex()))
        offset = end
    return packets


def code_digest(image, base, address, length):
    offset = address - base
    if offset < 0 or offset + length > len(image):
        raise ValueError('Static code site outside pinned image')
    return hashlib.sha256(image[offset:offset + length]).hexdigest()


def thumb_bl_target(image, base, address):
    """Decode one Thumb-2 BL immediate and return its static target."""
    offset = address - base
    if offset < 0 or offset + 4 > len(image):
        raise ValueError('BL site outside pinned image')
    first, second = struct.unpack_from('<HH', image, offset)
    if first & 0xf800 != 0xf000 or second & 0xd000 != 0xd000:
        raise ValueError(f'Expected Thumb BL at 0x{address:08x}')
    sign = first >> 10 & 1
    j1, j2 = second >> 13 & 1, second >> 11 & 1
    i1, i2 = 1 ^ (j1 ^ sign), 1 ^ (j2 ^ sign)
    displacement = ((sign << 24) | (i1 << 23) | (i2 << 22)
                    | ((first & 0x3ff) << 12) | ((second & 0x7ff) << 1))
    if sign:
        displacement -= 1 << 25
    return (address + 4 + displacement) & 0xffffffff


def trace_flow_sites(ioe1, rkos):
    images = {'ioe1': (ioe1, IOE_BASE), 'rkos': (rkos, 0)}
    calls = []
    for component, label, address, expected in FLOW_CALLS:
        image, base = images[component]
        target = thumb_bl_target(image, base, address)
        if target != expected:
            raise ValueError(f'Unexpected {label} target at 0x{address:08x}')
        calls.append(dict(component=component, label=label,
                          call_site=f'0x{address:08x}', target=f'0x{target:08x}',
                          instruction_hex=image[address-base:address-base+4].hex()))
    strings = []
    for component, offset, value in UART_STRINGS:
        image, _ = images[component]
        if image[offset:offset+len(value)+1] != value + b'\x00':
            raise ValueError(f'Expected {component} UART string at 0x{offset:x}')
        strings.append(dict(component=component, file_offset=f'0x{offset:x}', text=value.decode()))
    table_address = 0x080170e6
    state_table = []
    for index, expected in enumerate(REAR_STATE_TARGETS):
        relative = struct.unpack_from('<H', ioe1, table_address - IOE_BASE + 2*index)[0]
        target = table_address + 2*relative
        if target != expected:
            raise ValueError(f'Unexpected rear-port state {index+1} target')
        state_table.append(dict(state=index+1, target=f'0x{target:08x}'))
    return calls, strings, state_table


def analyze(ioe1, rkos):
    """Verify pinned component identities, packet table, CRC table, and code sites."""
    require_hash(ioe1, IOE_SHA256, 'ioe1')
    require_hash(rkos, RKOS_SHA256, 'rkos')
    crc_table = struct.unpack_from('<256H', rkos, 0xd363a)
    if not all(crc16(bytes([index])) == value for index, value in enumerate(crc_table)):
        raise ValueError('Firmware CRC table disagrees with independent implementation')
    query = decode_fifo_packets(rkos[0xd1a18:0xd1a21])[0]
    ioe_sites = {name: dict(address=f'0x{address:08x}', length=64,
                            sha256=code_digest(ioe1, IOE_BASE, address, 64))
                 for name, address in (('cable_id', 0x080183f6),
                                       ('pin_route', 0x08017920),
                                       ('audio_identification', 0x08008cec))}
    rkos_sites = {name: dict(address=f'0x{address:08x}', length=64,
                             sha256=code_digest(rkos, 0, address, 64))
                  for name, address in (('device_info', 0xaa324),
                                        ('belfield_setup', 0xaa4a4))}
    calls, uart_strings, state_table = trace_flow_sites(ioe1, rkos)
    return dict(schema=2, build='6F25', method='static bytes; no execution or hooks',
                ioe1_sha256=IOE_SHA256, rkos_sha256=RKOS_SHA256,
                crc_table_verified_entries=256, belfield_query_packet=query,
                ioe1_code_sites=ioe_sites, rkos_code_sites=rkos_sites,
                verified_thumb_bl_calls=calls, uart_string_sites=uart_strings,
                rear_port_state_handlers=state_table,
                uart_over_current_usb_verified=False,
                historical_modeled_result='validation/airpods-cable-emulation-6F25-20261126.json',
                actual_cable_id_captured=False, actual_audio_frames_captured=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ioe1', type=Path)
    parser.add_argument('rkos', type=Path)
    args = parser.parse_args()
    try:
        result = analyze(args.ioe1.read_bytes(), args.rkos.read_bytes())
    except (ValueError, OSError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
