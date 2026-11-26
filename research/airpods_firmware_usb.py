#!/usr/bin/env python3
"""Offline, hash-pinned A2096 IO-extension USB branch analysis.

Reads an extracted Apple ioe1.bin; never opens USB, Bluetooth, or a network
connection. Requires Unicorn only for emulation. No firmware is distributed.
This executes selected functions, not a complete headset or USB controller.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import struct


BUILDS = {
    '633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b': {
        'build': '6F25', 'predicate': 0x080031c4, 'audio_init': 0x08008c74,
        'selector': 0x0801bd78, 'builder': 0x0801bb84,
        'variant': 0x200107e4, 'lock': 0x20001e38, 'nv': 0x20019e0c,
    },
    'e42ceba4d1fefd07adb630851303e89189258e4b7f0e2c464715b3f379501cd8': {
        'build': '5E135', 'predicate': 0x080031b8, 'audio_init': 0x08008c6c,
        'selector': 0x0801bd54, 'builder': 0x0801bb60,
        'variant': 0x200107e8, 'lock': 0x20001e30, 'nv': 0x20019e14,
    },
}
FLASH_BASE = 0x08002000
DATA_OFFSET = 0x75244
DATA_LENGTH = 0x2538
AUDIO_FLAG = 0x20004f26
RETURN = 0x080ff000


def identify(image):
    digest = hashlib.sha256(image).hexdigest()
    if digest not in BUILDS:
        raise ValueError('Unknown ioe1 SHA-256; refusing to execute unreviewed addresses')
    return digest, BUILDS[digest]


def decode_configuration(blob):
    """Decode only the configuration/interface/UAC1 fields used in this study."""
    if len(blob) < 9 or blob[:2] != b'\x09\x02':
        raise ValueError('Missing USB configuration header')
    if struct.unpack_from('<H', blob, 2)[0] != len(blob):
        raise ValueError('Configuration total length mismatch')
    interfaces, formats, endpoints = [], [], []
    current = None
    offset = 0
    while offset < len(blob):
        if offset + 2 > len(blob):
            raise ValueError('Truncated descriptor header')
        length, kind = blob[offset:offset + 2]
        if length < 2 or offset + length > len(blob):
            raise ValueError('Invalid descriptor length')
        d = blob[offset:offset + length]
        if kind == 4:
            if length != 9:
                raise ValueError('Invalid interface descriptor')
            current = dict(number=d[2], alternate=d[3], endpoints=d[4],
                           class_code=d[5], subclass=d[6], protocol=d[7])
            interfaces.append(current)
        elif kind == 0x24 and current and current['class_code'] == 1 and current['subclass'] == 2:
            if length >= 4 and d[2:4] == b'\x02\x01':
                if length < 8 or not d[7] or length != 8 + 3 * d[7]:
                    raise ValueError('Invalid or unsupported discrete Type I format')
                formats.append(dict(interface=current['number'], alternate=current['alternate'],
                                    channels=d[4], subframe_bytes=d[5], valid_bits=d[6],
                                    sample_rates_hz=[int.from_bytes(d[i:i + 3], 'little')
                                                     for i in range(8, length, 3)]))
        elif kind == 5:
            if length < 7 or current is None:
                raise ValueError('Invalid endpoint descriptor')
            endpoints.append(dict(interface=current['number'], alternate=current['alternate'],
                                  address=f'0x{d[2]:02x}', attributes=f'0x{d[3]:02x}',
                                  max_packet_bytes=int.from_bytes(d[4:6], 'little'), interval=d[6]))
        offset += length
    if len({i['number'] for i in interfaces}) != blob[4]:
        raise ValueError('Interface count mismatch')
    return dict(total_bytes=len(blob), interface_count=blob[4], interfaces=interfaces,
                audio_formats=formats, endpoints=endpoints)


class Machine:
    def __init__(self, image, layout, rdp=0xcc, locked=1, nv35=0):
        import unicorn as uc
        from unicorn import arm_const as arm
        self.arm, self.layout = arm, layout
        self.u = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
        self.u.mem_map(0x08000000, 0x100000)
        self.u.mem_map(0x20000000, 0x100000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.u.mem_map(0x40022000, 0x1000, uc.UC_PROT_READ)
        self.u.mem_write(FLASH_BASE, image)
        self.u.mem_protect(0x08000000, 0x100000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.u.mem_write(0x20000000, image[DATA_OFFSET:DATA_OFFSET + DATA_LENGTH])
        self.u.mem_write(0x40022020, struct.pack('<I', rdp))
        self.u.mem_write(layout['lock'], bytes([locked]))
        self.u.mem_write(layout['nv'] + 0x35, bytes([nv35]))
        # Disable logging only; no code patches, hooks, or stubbed callees.
        self.u.mem_write(0x200000a0, b'\0')

    def run(self, address, *args):
        arm = self.arm
        self.u.reg_write(arm.UC_ARM_REG_SP, 0x200f0000)
        self.u.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        for reg, value in zip((arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2), args):
            self.u.reg_write(reg, value)
        self.u.emu_start(address | 1, RETURN, timeout=1000000, count=100000)
        if self.u.reg_read(arm.UC_ARM_REG_PC) != RETURN:
            raise RuntimeError('Function failed to return within bounded emulation')
        return self.u.reg_read(arm.UC_ARM_REG_R0)

    def word(self, address):
        return struct.unpack('<I', self.u.mem_read(address, 4))[0]


def analyze(image):
    digest, layout = identify(image)
    import unicorn
    trials = []
    # Explicitly test the stored flag and a hypothetical forced runtime flag.
    for rdp, locked, nv35, force_audio in itertools.product((0xaa, 0xbb, 0xcc), (0, 1), (0, 1, 255), (False, True)):
        m = Machine(image, layout, rdp, locked, nv35)
        predicate = m.run(layout['predicate'])
        returned = m.run(layout['audio_init'])
        audio_flag = m.u.mem_read(AUDIO_FLAG, 1)[0]
        if force_audio:
            m.u.mem_write(AUDIO_FLAG, b'\1')
        m.run(layout['selector'])
        trials.append(dict(rdp=f'0x{rdp:02x}', console_locked=locked, nv35=nv35,
                           predicate=predicate, audio_init_return=returned,
                           audio_flag_after_init=audio_flag, forced_runtime_audio=force_audio,
                           selected_variant=m.word(layout['variant'])))
    variants = []
    for variant in range(5):
        m = Machine(image, layout)
        # Hypothetical in-memory variants to exercise descriptor construction.
        m.u.mem_write(layout['variant'], struct.pack('<I', variant))
        pointer = m.run(layout['builder'], 0x200f1000)
        length = int.from_bytes(m.u.mem_read(0x200f1000, 2), 'little')
        if not 9 <= length <= 4096:
            raise RuntimeError('Unexpected descriptor size')
        blob = bytes(m.u.mem_read(pointer, length))
        variants.append(dict(variant=variant, descriptor_hex=blob.hex(), **decode_configuration(blob)))
    return dict(schema=1, scope='offline selected-function emulation; no hardware I/O',
                build=layout['build'], ioe1_sha256=digest, unicorn_version=unicorn.__version__,
                instruction_limit_per_call=100000, timeout_us_per_call=1000000,
                log_mask_disabled=True, code_patches=False, stubbed_callees=False,
                addresses={key: hex(value) for key, value in layout.items() if key != 'build'},
                trials=trials, reachable_variants=sorted({t['selected_variant'] for t in trials}),
                descriptors=variants, device_usb_audio_demonstrated=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ioe1', type=Path, help='Extracted, unmodified 5E135 or 6F25 ioe1.bin')
    args = parser.parse_args()
    try:
        result = analyze(args.ioe1.read_bytes())
    except (ValueError, ImportError, OSError) as exc:
        parser.exit(2, f'{exc}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
