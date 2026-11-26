"""Offline checks for the live USB control CLI; no headset I/O."""
import importlib.util
from pathlib import Path
import unittest


PATH = Path(__file__).resolve().parents[1] / 'research' / 'airpods_usb_vendor_live.py'
SPEC = importlib.util.spec_from_file_location('airpods_usb_vendor_live', PATH)
live = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(live)


class ControlSelectionTests(unittest.TestCase):
    def test_vendor_default_only_verified_reads(self):
        self.assertEqual([row[0] for row in live.select_requests('vendor', [], None)],
                         ['vendor_os_4', 'vendor_os_5'])

    def test_raw_in_is_standalone(self):
        chosen = live.select_requests('vendor', [], 'c0:41:0:4:40')
        self.assertEqual(chosen, [('raw_control', 'raw', 0xc0, 0x41, 0, 4, 40)])

    def test_all_profile_is_read_only(self):
        chosen = live.select_requests('all', [], None)
        self.assertEqual(len(chosen), 10)
        self.assertTrue(all(row[2] & 0x80 for row in chosen))

    def test_catalog_contains_all_vendor_audit_cases(self):
        cases = {(row[2], row[3], row[4], row[5], row[6])
                 for row in live.CATALOG if row[1] == 'vendor'}
        self.assertEqual(len(cases), 7)
        self.assertEqual(set(live.FIRMWARE_AUDIT_RESULTS),
                         {row[0] for row in live.CATALOG if row[1] == 'vendor'})
        self.assertIn((0x40, 0x40, 120, 240, 0), cases)
        self.assertIn((0xc0, 0x41, 0, 6, 90), cases)

    def test_out_requires_explicit_single_selection(self):
        with self.assertRaisesRegex(ValueError, 'allow-out'):
            live.select_requests('vendor', ['vendor_os_4_out'], None)
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            live.select_requests('vendor', ['vendor_os_4_out', 'vendor_os_5_out'],
                                 None, allow_out=True)
        self.assertEqual(live.select_requests('vendor', ['vendor_os_4_out'],
                                               None, allow_out=True)[0][0],
                         'vendor_os_4_out')

    def test_raw_out_length_and_hex_validation(self):
        with self.assertRaisesRegex(ValueError, 'allow-out'):
            live.parse_control('40:41:0:4:0')
        with self.assertRaisesRegex(ValueError, 'length'):
            live.parse_control('21:09:0201:0:2', 'ff', True)
        with self.assertRaisesRegex(ValueError, 'Invalid'):
            live.parse_control('21:09:0201:0:1', 'gg', True)
        self.assertEqual(live.select_requests('vendor', [], '21:09:0201:0:2',
                                               '01 02', True)[0][6], 2)

    def test_invalid_input_rejected(self):
        for spec in ('c0:41:0:4:0', 'c0:41:0:4:257', '100:41:0:4:40',
                     'c0:41:0:4', 'c0:41:0:4:40:1'):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                live.parse_control(spec)
        with self.assertRaisesRegex(ValueError, 'Unknown request'):
            live.select_requests('vendor', ['missing'], None)


if __name__ == '__main__':
    unittest.main()
