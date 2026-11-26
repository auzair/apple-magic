#!/usr/bin/env python3
"""Offline A2096/6F25 cable-identification experiments; no device or network I/O.

Executes original selected functions with explicit peripheral/event/log/delay
hooks. Synthetic FIFO responses are fixtures, not captures from a real cable.
Requires Unicorn and independently obtained, unmodified ioe1/rkos components.
"""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import struct

from airpods_firmware_usb import Machine, identify


IOE_SHA256 = '633419aca1687a4dacbcdde948daa2613845fd0782af222a6160cd62b5f1e05b'
RKOS_SHA256 = '09b9957a5b906d7dae62def086bd0422d926e655691096b118c0539e89ba3780'
REAR_STATE = 0x20006008
AUDIO_STATE = 0x20000870
AUDIO_FLAGS = 0x20004f26
DEVICE_INFO = 0x20049c0c
RKOS_RETURN = 0x000ff000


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
    """Validate this firmware's length-prefixed setup packets, not wire samples.

    Does not accept the separate seven-byte query cleanup sequence. Unknown
    header fields are preserved rather than assigned protocol semantics.
    """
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


class CableMachine(Machine):
    """IO-extension firmware with a modeled Tristar register bus/event sink."""
    def __init__(self, image, *, status=0x80, reply=0x75,
                 cable_id=bytes.fromhex('04f100000000'), fail_register=None):
        require_hash(image, IOE_SHA256, 'ioe1')
        _, layout = identify(image)
        super().__init__(image, layout)
        import unicorn
        self.registers = {0x0c: status, 0x20: reply}
        self.registers.update({0x21 + i: value for i, value in enumerate(cable_id)})
        self.fail_register = fail_register
        self.transfers, self.events = [], []
        self.u.mem_write(0x200000a0, bytes(3))
        self.u.hook_add(unicorn.UC_HOOK_CODE, self.hook)

    def ret(self, result=0):
        self.u.reg_write(self.arm.UC_ARM_REG_R0, result)
        self.u.reg_write(self.arm.UC_ARM_REG_PC, self.u.reg_read(self.arm.UC_ARM_REG_LR))

    def hook(self, u, address, size, data):
        a = self.arm
        if address == 0x08002644:
            pointer = u.reg_read(a.UC_ARM_REG_R0)
            self.events.append(f'0x{self.word(pointer):08x}')
            self.ret()
        elif address == 0x08003eb4:
            bus, slave, txp, txlen = [u.reg_read(reg) for reg in
                                     (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1,
                                      a.UC_ARM_REG_R2, a.UC_ARM_REG_R3)]
            sp = u.reg_read(a.UC_ARM_REG_SP)
            rxp, rxlen = struct.unpack('<II', u.mem_read(sp, 8))
            if bus != 1 or slave != 0x34 or txlen not in (1, 2) or rxlen > 6:
                raise RuntimeError('Unexpected Tristar transfer shape')
            tx = bytes(u.mem_read(txp, txlen))
            failed = tx[0] == self.fail_register
            transfer = dict(bus=bus, address_argument='0x34', tx_hex=tx.hex(),
                            rx_length=rxlen, modeled_failure=failed)
            if not failed:
                if rxlen:
                    if txlen != 1:
                        raise RuntimeError('Unexpected Tristar read')
                    rx = bytes(self.registers[tx[0] + i] for i in range(rxlen))
                    u.mem_write(rxp, rx)
                    transfer['rx_hex'] = rx.hex()
                elif txlen == 2:
                    self.registers[tx[0]] = tx[1]
                else:
                    raise RuntimeError('Unexpected Tristar write')
            self.transfers.append(transfer)
            self.ret(1 if failed else 0)


class BelfieldMachine:
    """RTKit selected functions with a synthetic register/FIFO peripheral."""
    def __init__(self, image, fifo=b'', enabled=True, status_error=False):
        require_hash(image, RKOS_SHA256, 'rkos')
        import unicorn as uc
        from unicorn import arm_const as arm
        self.arm = arm
        self.u = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        self.u.mem_map(0, 0x100000)
        self.u.mem_write(0, image)
        self.u.mem_protect(0, 0x100000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.u.mem_map(0x20000000, 0x100000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        # Only this reviewed enable bit is initialized; this is not an RTKit boot.
        self.u.mem_write(0x20049394, bytes([int(enabled)]))
        self.fifo = deque(fifo)
        self.status_error = status_error
        self.writes, self.reads, self.delays, self.fifo_groups = [], [], [], []
        self.log_calls = 0
        self.u.hook_add(uc.UC_HOOK_CODE, self.hook)

    def ret(self, value=0):
        self.u.reg_write(self.arm.UC_ARM_REG_R0, value)
        self.u.reg_write(self.arm.UC_ARM_REG_PC, self.u.reg_read(self.arm.UC_ARM_REG_LR))

    def hook(self, u, address, size, data):
        a = self.arm
        if address == 0xaa1bc:
            register, value = [u.reg_read(reg) for reg in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1)]
            if value > 255:
                raise RuntimeError('Unexpected non-byte Belfield write')
            self.writes.append(dict(register=f'0x{register:06x}', value=f'0x{value:02x}'))
            self.ret()
        elif address == 0xaa294:
            register = u.reg_read(a.UC_ARM_REG_R0)
            if register == 0x400006:
                value = int(bool(self.fifo))
            elif register == 0x400002:
                value = int(self.status_error)
            elif register == 0x400007 and self.fifo:
                value = self.fifo.popleft()
            else:
                raise RuntimeError(f'Unmodeled Belfield read 0x{register:x}')
            self.reads.append(dict(register=f'0x{register:06x}', value=f'0x{value:02x}'))
            self.ret(value)
        elif address == 0xc7464:
            self.delays.append(u.reg_read(a.UC_ARM_REG_R0))
            self.ret()
        elif address == 0xc82a6:
            self.log_calls += 1
            self.ret()
        elif address == 0xaa73c:
            # Observe arguments only; execute the original packet-building code.
            pointer, length = [u.reg_read(reg) for reg in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1)]
            if length > 256:
                raise RuntimeError('Unexpected Belfield table length')
            self.fifo_groups.append(bytes(u.mem_read(pointer, length)).hex())

    def run(self, address, *args):
        a = self.arm
        self.u.reg_write(a.UC_ARM_REG_SP, 0x200f0000)
        self.u.reg_write(a.UC_ARM_REG_LR, RKOS_RETURN | 1)
        for register, value in zip((a.UC_ARM_REG_R0, a.UC_ARM_REG_R1, a.UC_ARM_REG_R2), args):
            self.u.reg_write(register, value)
        self.u.emu_start(address | 1, RKOS_RETURN, timeout=1000000, count=100000)
        if self.u.reg_read(a.UC_ARM_REG_PC) != RKOS_RETURN:
            raise RuntimeError('Function did not return within bounded emulation')
        return self.u.reg_read(a.UC_ARM_REG_R0)


def analyze(ioe1, rkos):
    require_hash(ioe1, IOE_SHA256, 'ioe1')
    require_hash(rkos, RKOS_SHA256, 'rkos')
    import unicorn
    cached = []
    for name, kwargs in (
        ('synthetic_id', {}), ('unplugged', {'status': 0}),
        ('other_response', {'reply': 0x77}),
        ('status_read_failure', {'fail_register': 0x0c}),
        ('id_read_failure', {'fail_register': 0x21}),
    ):
        m = CableMachine(ioe1, **kwargs)
        result = m.run(0x080183f6, 0x200f1000)
        cached.append(dict(case=name, returned=result,
                           output_hex=bytes(m.u.mem_read(0x200f1000, 6)).hex(),
                           transfers=m.transfers))
    routes = []
    for orientation, status in ((1, 0x80), (2, 0xc0)):
        for mode in (1, 2):
            m = CableMachine(ioe1, status=status)
            m.u.mem_write(REAR_STATE + 0x24, bytes(4))
            m.run(0x08017920, mode, 1)
            routes.append(dict(orientation=orientation, mode=mode,
                               stored_mode=m.word(REAR_STATE + 0x3c),
                               transfers=m.transfers))
    audio = []
    for device_id in (0xba01, 0xba00, 0x01ba, 0):
        for initial in (7, 6):
            m = CableMachine(ioe1)
            m.u.mem_write(AUDIO_STATE + 4, struct.pack('<II', initial, initial))
            m.u.mem_write(AUDIO_FLAGS, bytes(8))
            m.u.mem_write(AUDIO_FLAGS + 2, b'\x01')
            m.run(0x08008cec, device_id)
            audio.append(dict(device_id=f'0x{device_id:04x}', current_mode=initial,
                              desired_mode=m.word(AUDIO_STATE + 8),
                              cached_id=int.from_bytes(m.u.mem_read(AUDIO_FLAGS + 6, 2), 'little'),
                              usb_audio_flag=m.u.mem_read(AUDIO_FLAGS, 1)[0], events=m.events))
    info = bytearray(range(27))
    info[16:18] = bytes.fromhex('01ba')
    fifo = bytes(range(0xa0, 0xaf)) + info
    cases = (
        ('complete_info', fifo, True, False),
        ('empty_fifo', b'', True, False),
        ('truncated_info', fifo[:25], True, False),
        ('status_error', fifo, True, True),
        ('disabled', fifo, False, False),
        ('drain_limit', fifo + bytes(200), True, False),
    )
    queries = []
    for name, fixture, enabled, error in cases:
        m = BelfieldMachine(rkos, fixture, enabled, error)
        result = m.run(0xaa324)
        output = bytes(m.u.mem_read(DEVICE_INFO, 27))
        queries.append(dict(case=name, returned=f'0x{result:08x}',
                            synthetic_fifo_hex=fixture.hex(), output_hex=output.hex(),
                            device_id=f'0x{int.from_bytes(output[16:18], "little"):04x}',
                            remaining_fifo_bytes=len(m.fifo), writes=m.writes,
                            reads=m.reads, delay_arguments=m.delays, log_calls=m.log_calls))
    m = BelfieldMachine(rkos)
    configured = m.run(0xaa4a4, 4, 0, 0)
    setup_bytes = bytes(int(w['value'], 16) for w in m.writes if w['register'] == '0x400004')
    crc_table = struct.unpack_from('<256H', rkos, 0xd363a)
    if not all(crc16(bytes([index])) == value for index, value in enumerate(crc_table)):
        raise RuntimeError('Firmware CRC table disagrees with independent implementation')
    return dict(schema=1, build='6F25', scope='offline selected functions with modeled peripherals',
                ioe1_sha256=IOE_SHA256, rkos_sha256=RKOS_SHA256,
                unicorn_version=unicorn.__version__, code_patches=False,
                instruction_limit_per_call=100000, timeout_us_per_call=1000000,
                hooks={'ioe1': {'0x08003eb4': 'synthetic Tristar register transfers',
                                '0x08002644': 'record event; do not run scheduler'},
                       'rkos': {'0x000aa1bc': 'record peripheral register write; return success',
                                '0x000aa294': 'synthetic peripheral status/RX FIFO',
                                '0x000c7464': 'record delay argument; no wait',
                                '0x000c82a6': 'discard log output',
                                '0x000aa73c': 'observe arguments; execute original instructions'}},
                rkos_ram='zeroed except reviewed enable bit; not a full boot',
                synthetic_cable_id_notice='04f100000000 is a public generic accessory example, not an owner cable capture',
                cached_id=cached, pin_routes=routes, audio_identification=audio,
                belfield_queries=queries,
                belfield_query_packet=decode_fifo_packets(rkos[0xd1a18:0xd1a21])[0],
                crc_table_verified_entries=256,
                belfield_mode4=dict(returned=f'0x{configured:08x}', writes=m.writes,
                                    reads=m.reads, delay_arguments=m.delays,
                                    packet_table_arguments=m.fifo_groups,
                                    packets=decode_fifo_packets(setup_bytes)),
                actual_cable_id_captured=False, actual_audio_frames_captured=False,
                device_usb_audio_demonstrated=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ioe1', type=Path)
    parser.add_argument('rkos', type=Path)
    args = parser.parse_args()
    try:
        result = analyze(args.ioe1.read_bytes(), args.rkos.read_bytes())
    except (ValueError, ImportError, OSError) as exc:
        parser.exit(2, f'{exc}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
