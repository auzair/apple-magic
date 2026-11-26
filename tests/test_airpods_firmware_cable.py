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
                     'Set AIRPODS_FIRMWARE_DIR to unmodified 6F25 components for emulator tests')
class CableFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = Path(os.environ['AIRPODS_FIRMWARE_DIR'])
        cls.report = analyze((directory / 'ioe1.bin').read_bytes(),
                             (directory / 'rkos.bin').read_bytes())

    def test_id_requires_connection_expected_response_and_successful_reads(self):
        cases = self.report['cached_id']
        self.assertEqual([c['returned'] for c in cases], [1, 0, 0, 0, 0])
        self.assertEqual(cases[0]['output_hex'], '04f100000000')

    def test_usb_and_mikey_have_different_routes_in_both_orientations(self):
        routes = self.report['pin_routes']
        writes = [[t['tx_hex'] for t in route['transfers'] if t['rx_length'] == 0]
                  for route in routes]
        self.assertEqual(writes, [['02b8', '0189'], ['0238', '010b'],
                                 ['028b', '0198'], ['0283', '01b0']])

    def test_recognized_id_selects_aux_without_enabling_usb(self):
        for case in self.report['audio_identification']:
            with self.subTest(case=case):
                self.assertEqual(case['cached_id'], int(case['device_id'], 16))
                self.assertEqual(case['usb_audio_flag'], 0)
                if case['device_id'] == '0xba01':
                    self.assertEqual(case['desired_mode'], 3)
                    self.assertEqual(case['events'], ['0x06000000', '0x08000010'])
                else:
                    self.assertEqual(case['desired_mode'], case['current_mode'])
                    self.assertIn('0x08000025', case['events'])

    def test_device_info_prefix_offset_and_fifo_drain_bound(self):
        complete, _, _, _, _, bounded = self.report['belfield_queries']
        fixture = bytes.fromhex(complete['synthetic_fifo_hex'])
        self.assertEqual(complete['output_hex'], fixture[15:42].hex())
        self.assertEqual(complete['device_id'], '0xba01')
        self.assertEqual(bounded['output_hex'], complete['output_hex'])
        self.assertEqual(sum(r['register'] == '0x400007' for r in bounded['reads']), 117)
        self.assertEqual(bounded['remaining_fifo_bytes'], 125)

    def test_success_return_does_not_prove_complete_device_info(self):
        cases = {c['case']: c for c in self.report['belfield_queries']}
        for name in ('empty_fifo', 'truncated_info', 'status_error'):
            self.assertEqual(cases[name]['returned'], '0x00000000')
            self.assertEqual(cases[name]['device_id'], '0x0000')
        self.assertEqual(cases['disabled']['returned'], '0x80000008')
        self.assertEqual(cases['disabled']['writes'], [])

    def test_original_packet_builder_matches_independent_checksum(self):
        self.assertEqual(self.report['crc_table_verified_entries'], 256)
        packets = self.report['belfield_mode4']['packets']
        self.assertEqual(len(packets), 10)
        self.assertEqual(packets[0]['packet_hex'], CablePacketTests.SETUP.hex())
        self.assertEqual(packets[-1]['payload_hex'], '030000')
        for packet in packets:
            self.assertEqual(decode_fifo_packets(bytes.fromhex(packet['packet_hex'])), [packet])


if __name__ == '__main__':
    unittest.main()
