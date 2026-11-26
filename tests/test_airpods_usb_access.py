"""Selected 6F25 vendor callback checks, optional with external firmware."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
from airpods_usb_access import analyze


class USBAccessTests(unittest.TestCase):
    def test_unknown_firmware_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unknown ioe1'):
            analyze(b'wrong build')


@unittest.skipUnless(os.environ.get('AIRPODS_FIRMWARE_DIR'),
                     'Set AIRPODS_FIRMWARE_DIR to 6F25 components for callback tests')
class USBAccessFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = analyze((Path(os.environ['AIRPODS_FIRMWARE_DIR'])/'ioe1.bin').read_bytes())['requests']

    def test_power_request_only_posts_internal_event(self):
        row = self.rows[0]
        self.assertEqual(row['rear_usb_power_fields'], [240, 120])
        self.assertEqual([x['action'] for x in row['calls']],
                         ['post_internal_event', 'acknowledge_control_request'])
        self.assertEqual(row['calls'][0]['event'], '0x05000007')

    def test_descriptor_request_uses_index_and_is_bounded(self):
        self.assertEqual([x['calls'][0]['length'] for x in self.rows[1:5]], [0, 0, 40, 90])
        self.assertEqual(self.rows[3]['calls'][0]['data_hex'][:20], '28000000000104000100')
        self.assertEqual(self.rows[4]['calls'][0]['data_hex'][:20], '5a000000000105000100')
        self.assertEqual([x['calls'][0]['action'] for x in self.rows[5:]],
                         ['stall_control_pipe', 'stall_control_pipe'])


if __name__ == '__main__':
    unittest.main()
