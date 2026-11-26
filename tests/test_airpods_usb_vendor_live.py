"""Offline checks for the live USB control CLI; no headset I/O."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock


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
        with self.assertRaisesRegex(ValueError, 'one OUT request'):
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

    def test_authorized_raw_bypasses_software_direction_and_length_limits(self):
        with self.assertRaisesRegex(ValueError, 'Length'):
            live.parse_control('c0:41:0:4:4096')
        self.assertEqual(live.parse_control('c0:41:0:4:4096', authorized=True)[6], 4096)
        self.assertEqual(live.parse_control('c0:41:0:4:0', authorized=True)[6], 0)
        self.assertEqual(live.select_requests('vendor', [], '40:41:0:4:0',
                                               authorized=True)[0][2], 0x40)
        with self.assertRaisesRegex(ValueError, '65535'):
            live.parse_control('c0:41:0:4:65536', authorized=True)

    def test_authorized_mode_keeps_device_enumeration_controls_intact(self):
        for setup, name in (('00:05:0:0:0', 'SET_ADDRESS'),
                            ('00:07:0:0:0', 'SET_DESCRIPTOR'),
                            ('00:09:0:0:0', 'SET_CONFIGURATION'),
                            ('01:0b:0:0:0', 'SET_INTERFACE'),
                            ('00:03:2:100:0', 'test mode')):
            with self.subTest(setup=setup):
                selected = live.select_requests('vendor', [], setup, authorized=True)
                with self.assertRaisesRegex(ValueError, name):
                    live.validate_device_safety(selected)

    def test_invalid_input_rejected(self):
        for spec in ('c0:41:0:4:0', 'c0:41:0:4:257', '100:41:0:4:40',
                     'c0:41:0:4', 'c0:41:0:4:40:1'):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                live.parse_control(spec)
        with self.assertRaisesRegex(ValueError, 'Unknown request'):
            live.select_requests('vendor', ['missing'], None)

    def test_usb_error_still_rebinds_and_saves_private_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            device = root / '1-1'
            interface = root / '1-1:1.0'
            driver = root / 'usbhid'
            for path in (device, interface, driver):
                path.mkdir()
            for name, value in (('bcdDevice', '9b0f'), ('bNumInterfaces', '1'),
                                ('busnum', '1'), ('devnum', '2')):
                (device / name).write_text(value)
            (interface / 'driver').symlink_to(driver)
            output = root / 'capture.json'
            real_open = os.open

            def open_usb_or_file(path, flags, mode=0o777):
                if str(path).startswith('/dev/bus/usb/'):
                    return real_open('/dev/null', flags, mode)
                return real_open(path, flags, mode)

            request = live.select_requests('vendor', [], 'c0:41:0:4:40')
            with mock.patch.object(live, 'check_output'), \
                    mock.patch.object(live, 'find_device', return_value=(device, interface, driver)), \
                    mock.patch.object(live.os, 'open', side_effect=open_usb_or_file), \
                    mock.patch.object(live.fcntl, 'ioctl', side_effect=OSError(32, 'Pipe stalled')):
                summary = live.probe(output, request)
            self.assertTrue(summary['rebound'])
            self.assertEqual(summary['requests'][0]['errno'], 32)
            self.assertEqual((driver / 'bind').read_text(), interface.name)
            self.assertTrue(output.exists())
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
