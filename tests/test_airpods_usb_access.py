"""Selected 6F25 vendor callback checks, optional with external firmware."""
import os
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
from airpods_usb_access import analyze, analyze_sweep, inspect_image, trace_vendor


class USBAccessTests(unittest.TestCase):
    def test_unknown_firmware_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unknown ioe1'):
            analyze(b'wrong build')

    def test_sweep_rejects_unknown_firmware(self):
        with self.assertRaisesRegex(ValueError, 'Unknown ioe1'):
            analyze_sweep(b'wrong build')

    def test_unknown_image_can_be_inspected_without_semantic_claims(self):
        with self.assertRaisesRegex(ValueError, 'provide --offset'):
            inspect_image(b'0123456789')
        report = inspect_image(b'0123456789', offset=2, length=3)
        self.assertFalse(report['known_6f25'])
        self.assertEqual(report['hex'], b'234'.hex())
        self.assertNotIn('known_layout', report)
        with self.assertRaisesRegex(ValueError, 'Unknown ioe1'):
            trace_vendor(b'0123456789', 0xc0, 0x41, 0, 4, 40)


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

    def test_complete_vendor_sweep_and_live_hid_match(self):
        image = (Path(os.environ['AIRPODS_FIRMWARE_DIR'])/'ioe1.bin').read_bytes()
        sweep = analyze_sweep(image)
        self.assertEqual([r['nonstall_request_codes'] for r in sweep['code_scan']],
                         [['0x40', '0x41'], ['0x40', '0x41']])
        self.assertEqual([r['stalled_indices'] for r in sweep['index_scan']], [254, 254])
        self.assertEqual(sweep['index_scan'][1]['descriptor_indices'],
                         [{'index': 4, 'bytes': 40}, {'index': 5, 'bytes': 90}])
        self.assertEqual([r['returned'] for r in sweep['length_scan'][:9]],
                         [0, 1, 39, 40, 40, 40, 40, 40, 40])
        self.assertEqual([r['posted_event'] for r in sweep['power_transitions']],
                         [False, False, False, True, False, False, True])
        live = json.loads((ROOT/'validation/airpods-usb-reads-20261126.json').read_text())
        descriptor = next(r['hex'] for r in live['requests']
                          if r['name'] == 'hid_report_descriptor')
        self.assertEqual(sweep['hid_report_descriptor']['hex'], descriptor)
        self.assertFalse(sweep['intercepts'])
        inspected = inspect_image(image)
        self.assertTrue(inspected['known_6f25'])
        self.assertEqual(inspected['known_layout']['hid_descriptor_hex'], descriptor)
        self.assertEqual(inspect_image(image, offset=0x080359e8)['hex'], inspected['hex'])


if __name__ == '__main__':
    unittest.main()
