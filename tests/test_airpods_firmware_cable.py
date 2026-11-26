"""Offline packet corruption tests and optional original-firmware experiments."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
from airpods_firmware_cable import (
    analyze, crc16, decode_fifo_packets, require_hash, IOE_SHA256, RKOS_SHA256,
)


class CablePacketTests(unittest.TestCase):
    QUERY = bytes.fromhex('000200c000020142fd')
    SETUP = bytes.fromhex('0004ffc000040300020d6f')

    def test_known_crc_vectors(self):
        self.assertEqual(crc16(b'123456789'), 0xbb3d)
        self.assertEqual(crc16(self.QUERY[:-2]), 0x42fd)

    def test_query_and_concatenated_setup(self):
        self.assertEqual(decode_fifo_packets(self.QUERY)[0]['payload_hex'], '01')
        self.assertEqual([p['payload_hex'] for p in decode_fifo_packets(self.SETUP * 2)],
                         ['030002', '030002'])

    def test_each_single_bit_corruption_is_rejected(self):
        for packet in (self.QUERY, self.SETUP):
            for bit in range(len(packet) * 8):
                corrupted = bytearray(packet)
                corrupted[bit // 8] ^= 1 << (bit % 8)
                with self.subTest(packet=packet.hex(), bit=bit), self.assertRaises(ValueError):
                    decode_fifo_packets(corrupted)

    def test_every_nonempty_truncation_is_rejected(self):
        for packet in (self.QUERY, self.SETUP):
            for end in range(1, len(packet)):
                with self.subTest(end=end), self.assertRaises(ValueError):
                    decode_fifo_packets(packet[:end])

    def test_cleanup_is_not_misidentified_as_setup(self):
        with self.assertRaises(ValueError):
            decode_fifo_packets(bytes.fromhex('00000002006001'))

    def test_unknown_firmware_rejected_before_emulation(self):
        for name, digest in (('ioe1', IOE_SHA256), ('rkos', RKOS_SHA256)):
            with self.assertRaisesRegex(ValueError, 'Unknown ' + name):
                require_hash(b'unreviewed firmware', digest, name)


@unittest.skipUnless(os.environ.get('AIRPODS_FIRMWARE_DIR'),
                     'Set AIRPODS_FIRMWARE_DIR to unmodified 6F25 components for static checks')
class CableFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = Path(os.environ['AIRPODS_FIRMWARE_DIR'])
        cls.report = analyze((directory / 'ioe1.bin').read_bytes(),
                             (directory / 'rkos.bin').read_bytes())

    def test_static_crc_table_and_query_packet(self):
        self.assertEqual(self.report['method'], 'static bytes; no execution or hooks')
        self.assertEqual(self.report['crc_table_verified_entries'], 256)
        self.assertEqual(self.report['belfield_query_packet']['packet_hex'],
                         CablePacketTests.QUERY.hex())

    def test_static_sites_are_recorded_from_pinned_images(self):
        self.assertEqual(set(self.report['ioe1_code_sites']),
                         {'cable_id', 'pin_route', 'audio_identification'})
        self.assertEqual(set(self.report['rkos_code_sites']),
                         {'device_info', 'belfield_setup'})
        self.assertTrue(all(len(site['sha256']) == 64
                            for group in ('ioe1_code_sites', 'rkos_code_sites')
                            for site in self.report[group].values()))

    def test_call_targets_and_uart_strings_are_tied_to_pinned_bytes(self):
        calls = {row['label']: row for row in self.report['verified_thumb_bl_calls']}
        self.assertEqual(calls['belfield_device_info']['target'], '0x000aa324')
        self.assertEqual(calls['internal_b2p_product_id_send']['target'], '0x000ad40c')
        self.assertEqual(calls['b2p_product_id_dispatch']['target'], '0x08008cec')
        self.assertEqual(calls['rear_port_mode_four_flag']['target'], '0x0803751c')
        self.assertEqual(self.report['rear_port_state_handlers'][4],
                         {'state': 5, 'target': '0x080172e2'})
        self.assertIn('debug uart', [row['text'] for row in self.report['uart_string_sites']])
        self.assertFalse(self.report['uart_over_current_usb_verified'])


if __name__ == '__main__':
    unittest.main()
