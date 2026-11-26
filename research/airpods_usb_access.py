#!/usr/bin/env python3
"""Static, non-executing USB vendor-branch inspection for A2096 6F25.

The known-build model is reconstructed from the pinned code at 0x080359e8
and 0x0801aa9c. No firmware function is executed, hooked, or intercepted.
Unknown images can be inspected as raw byte windows without semantic claims.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

EXPECTED = '633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b'
HID_REPORT_DESCRIPTOR = bytes.fromhex('0600ff0901a10185010901150026ff0075089540822201c0')
FLASH_BASE = 0x08002000
VENDOR = 0x080359e8
POWER = 0x0801aa9c
TABLES = {4: (0x0806ff3c, 40), 5: (0x0806fee0, 90)}


def window(image, address, length):
    offset = address - FLASH_BASE if address >= FLASH_BASE else address
    if offset < 0 or length < 1 or offset + length > len(image):
        raise ValueError('Byte window outside firmware image')
    return image[offset:offset + length]


def require_known(image):
    if hashlib.sha256(image).hexdigest() != EXPECTED:
        raise ValueError('Unknown ioe1 SHA-256; known-branch reconstruction requires 6F25')


def inspect_image(image, offset=None, length=128, disassemble=False):
    """Inspect bytes directly; unknown builds receive no 6F25 semantics."""
    digest = hashlib.sha256(image).hexdigest()
    known = digest == EXPECTED
    if offset is None:
        if not known:
            raise ValueError('Unknown ioe1 image: provide --offset for raw inspection')
        offset = VENDOR - FLASH_BASE
    file_offset = offset - FLASH_BASE if offset >= FLASH_BASE else offset
    data = window(image, file_offset, length)
    report = dict(schema=1, method='static bytes; no execution or interception',
                  sha256=digest, image_bytes=len(image), known_6f25=known,
                  offset=f'0x{file_offset:x}', length=length, hex=data.hex())
    if known:
        hid_offset = image.find(HID_REPORT_DESCRIPTOR)
        if hid_offset < 0 or image.find(HID_REPORT_DESCRIPTOR, hid_offset + 1) >= 0:
            raise ValueError('Expected one exact 6F25 HID report descriptor')
        report['known_layout'] = dict(vendor_callback=f'0x{VENDOR:08x}',
                                      power_helper=f'0x{POWER:08x}',
                                      hid_descriptor=f'0x{FLASH_BASE + hid_offset:08x}',
                                      hid_descriptor_hex=HID_REPORT_DESCRIPTOR.hex(),
                                      tables={str(index): dict(address=f'0x{address:08x}',
                                                              length=size,
                                                              sha256=hashlib.sha256(table(image, index)).hexdigest())
                                              for index, (address, size) in TABLES.items()})
    if disassemble:
        try:
            from capstone import Cs, CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB
        except ImportError as error:
            raise ImportError('Install capstone to use --disassemble') from error
        decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        address = FLASH_BASE + file_offset
        report['disassembly'] = [dict(address=f'0x{ins.address:08x}',
                                       mnemonic=ins.mnemonic, operands=ins.op_str)
                                 for ins in decoder.disasm(data, address)]
    return report


def table(image, index):
    address, length = TABLES[index]
    data = window(image, address, length)
    if int.from_bytes(data[:4], 'little') != length:
        raise ValueError('Static descriptor length does not match pinned table')
    return data


def trace_vendor(image, request_type, request, value, index, length,
                 initial_power=(0, 0)):
    """Reconstruct this pinned callback's branch outcomes without execution."""
    require_known(image)
    calls = []
    stored = list(initial_power)
    if request == 0x40:
        if index != stored[0] and value != stored[1]:
            stored = [index, value]
            calls.append(dict(action='post_internal_event', event='0x05000007'))
        calls.append(dict(action='acknowledge_control_request'))
    elif request == 0x41 and index in TABLES:
        data = table(image, index)[:length]
        calls.append(dict(action='send_control_response', length=len(data),
                          data_hex=data.hex()))
    else:
        calls.append(dict(action='stall_control_pipe'))
    return dict(bmRequestType=f'0x{request_type:02x}', bRequest=f'0x{request:02x}',
                wValue=f'0x{value:04x}', wIndex=index, wLength=length,
                return_value=0, calls=calls, rear_usb_power_fields=stored)


def analyze(image):
    require_known(image)
    requests = [
        trace_vendor(image, 0x40, 0x40, 120, 240, 0),
        trace_vendor(image, 0x40, 0x41, 0, 4, 0),
        trace_vendor(image, 0x40, 0x41, 0, 5, 0),
        trace_vendor(image, 0xc0, 0x41, 0, 4, 40),
        trace_vendor(image, 0xc0, 0x41, 0, 5, 90),
        trace_vendor(image, 0xc0, 0x41, 0, 6, 90),
        trace_vendor(image, 0x40, 0x42, 0, 0, 0),
    ]
    return dict(schema=2, build='6F25', firmware_sha256=EXPECTED,
                scope='static reconstruction of pinned vendor callback branches; no execution',
                code_patches=False, live_requests_sent=False, intercepts=False,
                code_windows={'vendor': window(image, VENDOR, 0x5c).hex(),
                              'power': window(image, POWER, 0x2c).hex()},
                requests=requests)


def analyze_sweep(image):
    """Enumerate the static reconstruction's outcomes; do not execute code."""
    require_known(image)
    offset = image.find(HID_REPORT_DESCRIPTOR)
    if offset < 0 or image.find(HID_REPORT_DESCRIPTOR, offset + 1) >= 0:
        raise ValueError('Expected one exact retail HID report descriptor')
    code_scan = []
    for typ in (0x40, 0xc0):
        outcomes = Counter()
        nonstall = []
        for request in range(256):
            row = trace_vendor(image, typ, request, 0, 4, 90 if typ & 0x80 else 0)
            action = row['calls'][0]['action']
            outcomes[action] += 1
            if action != 'stall_control_pipe':
                nonstall.append(f'0x{request:02x}')
        code_scan.append(dict(bmRequestType=f'0x{typ:02x}', index=4,
                              nonstall_request_codes=nonstall, outcomes=dict(outcomes)))
    index_scan = []
    for typ in (0x40, 0xc0):
        responses = []
        stalled = 0
        for index in range(256):
            row = trace_vendor(image, typ, 0x41, 0, index, 90 if typ & 0x80 else 0)
            call = row['calls'][0]
            if call['action'] == 'stall_control_pipe':
                stalled += 1
            else:
                responses.append(dict(index=index, bytes=call['length']))
        index_scan.append(dict(bmRequestType=f'0x{typ:02x}',
                               descriptor_indices=responses, stalled_indices=stalled))
    length_scan = []
    for index in (4, 5):
        for requested in (0, 1, 39, 40, 41, 89, 90, 91, 256):
            row = trace_vendor(image, 0xc0, 0x41, 0, index, requested)
            length_scan.append(dict(index=index, requested=requested,
                                    returned=row['calls'][0]['length']))
    transitions = []
    for previous, requested in (((0, 0), (0, 0)), ((0, 0), (1, 0)),
                                ((0, 0), (0, 1)), ((0, 0), (1, 1)),
                                ((7, 8), (7, 9)), ((7, 8), (9, 8)),
                                ((7, 8), (9, 10))):
        row = trace_vendor(image, 0x40, 0x40, requested[1], requested[0], 0,
                           initial_power=previous)
        transitions.append(dict(previous=list(previous), requested=list(requested),
                                stored=row['rear_usb_power_fields'],
                                posted_event=any(c['action'] == 'post_internal_event'
                                                 for c in row['calls'])))
    return dict(schema=2, build='6F25', ioe1_sha256=EXPECTED,
                scope='static branch reconstruction, selected setup-field enumeration',
                code_patches=False, live_requests_sent=False, intercepts=False,
                code_scan=code_scan, index_scan=index_scan, length_scan=length_scan,
                power_transitions=transitions,
                hid_report_descriptor=dict(hex=HID_REPORT_DESCRIPTOR.hex(),
                                           flash_offset=f'0x{offset:x}',
                                           flash_address=f'0x{0x08002000 + offset:08x}',
                                           report_id=1, input_payload_bytes=64,
                                           input_only=True))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sweep', action='store_true',
                        help='Sweep all 256 vendor codes and indices offline; summarize HID descriptor')
    parser.add_argument('ioe1', type=Path)
    args=parser.parse_args()
    print(json.dumps(analyze_sweep(args.ioe1.read_bytes()) if args.sweep
                     else analyze(args.ioe1.read_bytes()), indent=2))


if __name__=='__main__':
    main()
