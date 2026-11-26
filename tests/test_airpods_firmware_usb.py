"""Offline descriptor corruption tests; no emulator dependency or hardware."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
from airpods_firmware_usb import decode_configuration, identify


class FirmwareUSBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = json.loads((ROOT / 'validation/airpods-usb-emulation-6F25-20261126.json').read_text())
        cls.configs = [bytes.fromhex(d['descriptor_hex']) for d in report['descriptors']]

    def test_unknown_firmware_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unknown ioe1'):
            identify(b'not an approved firmware image')

    def test_real_descriptors_distinguish_uac_from_cdc(self):
        decoded = [decode_configuration(b) for b in self.configs]
        self.assertEqual([len(d['audio_formats']) for d in decoded], [0, 2, 2, 0, 0])
        playback, capture = decoded[1]['audio_formats']
        self.assertEqual((playback['channels'], capture['channels']), (2, 1))
        self.assertEqual((playback['subframe_bytes'], playback['valid_bits'], playback['sample_rates_hz']),
                         (4, 24, [48000]))

    def test_every_truncated_configuration_is_rejected(self):
        for blob in self.configs:
            for cut in range(len(blob)):
                with self.assertRaises(ValueError):
                    decode_configuration(blob[:cut])

    def test_zero_length_descriptor_does_not_loop(self):
        blob = bytearray(self.configs[1])
        blob[9] = 0
        with self.assertRaisesRegex(ValueError, 'descriptor length'):
            decode_configuration(blob)

    def test_inconsistent_interface_count_is_rejected(self):
        blob = bytearray(self.configs[1])
        blob[4] += 1
        with self.assertRaisesRegex(ValueError, 'Interface count'):
            decode_configuration(blob)

    def test_truncated_sample_rate_list_is_rejected(self):
        blob = bytearray(self.configs[1])
        offset = blob.index(bytes.fromhex('0b24020102041801'))
        blob[offset + 7] = 2
        with self.assertRaisesRegex(ValueError, 'Type I format'):
            decode_configuration(blob)


if __name__ == '__main__':
    unittest.main()
