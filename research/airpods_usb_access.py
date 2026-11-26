#!/usr/bin/env python3
"""Offline USB vendor-request and console-route audit for A2096 6F25.

Executes selected original IO-extension functions. USB responses/stalls and
event delivery are intercepted; nothing is sent to a real device.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from airpods_firmware_usb import Machine, identify

EXPECTED = '633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b'
HID_REPORT_DESCRIPTOR = bytes.fromhex('0600ff0901a10185010901150026ff0075089540822201c0')
REQUEST = 0x200f1000
USB_CONTEXT = 0x200f2000
USB_SEND = 0x08035c48
USB_STALL = 0x080359d0
VENDOR = 0x080359e8


class VendorMachine(Machine):
    def __init__(self, image):
        digest, layout = identify(image)
        if digest != EXPECTED:
            raise ValueError('This audit is pinned to 6F25')
        super().__init__(image, layout)
        import unicorn
        self.calls = []
        self.u.hook_add(unicorn.UC_HOOK_CODE, self.hook)
        self.u.hook_add(unicorn.UC_HOOK_MEM_INVALID, self.invalid)

    def invalid(self, u, access, address, size, value, data):
        self.last_invalid = (u.reg_read(self.arm.UC_ARM_REG_PC), address)
        return False

    def ret(self, value=0):
        self.u.reg_write(self.arm.UC_ARM_REG_R0, value)
        self.u.reg_write(self.arm.UC_ARM_REG_PC, self.u.reg_read(self.arm.UC_ARM_REG_LR))

    def hook(self, u, address, size, data):
        a = self.arm
        if address == USB_SEND:
            pointer = u.reg_read(a.UC_ARM_REG_R1)
            length = u.reg_read(a.UC_ARM_REG_R2)
            if length > 256:
                raise RuntimeError('Unexpected USB response length')
            self.calls.append(dict(action='send_control_response', length=length,
                                   data_hex=bytes(u.mem_read(pointer, length)).hex() if pointer else ''))
            self.ret()
        elif address == USB_STALL:
            self.calls.append(dict(action='stall_control_pipe'))
            self.ret()
        elif address == 0x08035ca8:
            self.calls.append(dict(action='acknowledge_control_request'))
            self.ret()
        elif address == 0x08002644:
            pointer = u.reg_read(a.UC_ARM_REG_R0)
            self.calls.append(dict(action='post_internal_event',
                                   event=f'0x{self.word(pointer):08x}'))
            self.ret()


def trace_vendor(image, request_type, request, value, index, length,
                 initial_power=(0, 0)):
    m = VendorMachine(image)
    m.u.mem_write(REQUEST, struct.pack('<BBHHH', request_type, request, value, index, length))
    m.u.mem_write(USB_CONTEXT + 0x274, bytes([3]))
    m.u.mem_write(0x2000c0c0 + 4, struct.pack('<HH', *initial_power))
    # The function is registered for EP0 vendor requests, not an HID report.
    try:
        returned = m.run(VENDOR, USB_CONTEXT, REQUEST)
    except Exception as error:
        raise RuntimeError(f'Case {request_type:02x}/{request:02x} '
                           f'invalid={getattr(m, "last_invalid", None)} calls={m.calls}') from error
    return dict(bmRequestType=f'0x{request_type:02x}', bRequest=f'0x{request:02x}',
                wValue=f'0x{value:04x}', wIndex=index, wLength=length,
                return_value=returned, calls=m.calls,
                rear_usb_power_fields=list(struct.unpack('<HH',m.u.mem_read(0x2000c0c0 + 4,4))))


def analyze(image):
    if hashlib.sha256(image).hexdigest() != EXPECTED:
        raise ValueError('Unknown ioe1 SHA-256')
    requests = [
        trace_vendor(image, 0x40, 0x40, 120, 240, 0),
        trace_vendor(image, 0x40, 0x41, 0, 4, 0),
        trace_vendor(image, 0x40, 0x41, 0, 5, 0),
        trace_vendor(image, 0xc0, 0x41, 0, 4, 40),
        trace_vendor(image, 0xc0, 0x41, 0, 5, 90),
        trace_vendor(image, 0xc0, 0x41, 0, 6, 90),
        trace_vendor(image, 0x40, 0x42, 0, 0, 0),
    ]
    return dict(schema=1, build='6F25', firmware_sha256=EXPECTED,
                scope='offline original vendor callback with intercepted USB/event operations',
                code_patches=False, live_requests_sent=False,
                hooks={'0x08035c48': 'record control response; no USB hardware',
                       '0x080359d0': 'record stall; no USB hardware',
                       '0x08035ca8': 'record control acknowledgement; no USB hardware',
                       '0x08002644': 'record event; no scheduler'},
                requests=requests)


def analyze_sweep(image):
    """Bounded, offline setup-field sweep of the same pinned vendor callback."""
    if hashlib.sha256(image).hexdigest() != EXPECTED:
        raise ValueError('Unknown ioe1 SHA-256')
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
    return dict(schema=1, build='6F25', ioe1_sha256=EXPECTED,
                scope='offline original vendor callback; selected setup-field sweeps',
                code_patches=False, live_requests_sent=False,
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
