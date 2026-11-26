"""USB CLI selection and privacy checks; no physical USB I/O."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
import airpods_usb as cli
import airpods_usb_vendor_live as low


class USBCLITests(unittest.TestCase):
    def test_catalog_describes_all_cases(self):
        rows = low.catalog_rows()
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum(row['group'] == 'vendor' for row in rows), 7)
        self.assertTrue(all(row['description'] and row['live_result'] for row in rows))
        self.assertTrue(all(row['firmware_site'] for row in rows if row['group'] == 'vendor'))
        self.assertEqual([row['bmRequestType'] for row in rows[:3]],
                         ['0xc0', '0xc0', '0xc0'])

    def test_monitor_rejects_out_before_probe(self):
        with mock.patch.object(low, 'probe') as probe, redirect_stderr(StringIO()), \
                self.assertRaises(SystemExit) as error:
            cli.main(['monitor', 'vendor_os_4_out'])
        self.assertEqual(error.exception.code, 2)
        probe.assert_not_called()

    def test_send_requires_allow_out_before_probe(self):
        with mock.patch.object(low, 'probe') as probe, redirect_stderr(StringIO()), \
                self.assertRaises(SystemExit) as error:
            cli.main(['send', 'vendor_os_4_out'])
        self.assertEqual(error.exception.code, 2)
        probe.assert_not_called()

    def test_authorized_out_goes_directly_to_one_control_transfer(self):
        summary = {'usb_id': '05ac:1109', 'rebound': True, 'requests': [],
                   'private_raw_journal_host': 'test', 'private_raw_journal_path': '/tmp/test'}
        with mock.patch.object(low, 'probe', return_value=summary) as probe, \
                redirect_stdout(StringIO()):
            cli.main(['control', '40:41:0:4:0', '--authorized', '--json'])
        self.assertTrue(probe.call_args.kwargs['authorized'])
        self.assertEqual(probe.call_args.args[1][0][2], 0x40)

    def test_read_defaults_to_two_verified_in_requests(self):
        expected = {'usb_id': '05ac:1109', 'rebound': True, 'requests': [],
                    'private_raw_journal_host': 'test', 'private_raw_journal_path': '/tmp/test'}
        with mock.patch.object(low, 'probe', return_value=expected) as probe, \
                redirect_stdout(StringIO()):
            cli.main(['read', '--json'])
        self.assertEqual([row[0] for row in probe.call_args.args[1]],
                         ['vendor_os_4', 'vendor_os_5'])
        self.assertEqual(probe.call_args.kwargs['repeat'], 1)

    def test_legacy_journal_summary_is_sanitized(self):
        raw = {'schema': 1, 'serial': 'PRIVATE-SERIAL', 'rebound': True,
               'rows': [{'wIndex': 4, 'wLength': 40, 'returned_bytes': 40,
                         'raw_hex': 'PRIVATE-BYTES', 'sha256': 'abc'}]}
        summary = cli.journal_summary(raw, Path('/var/lib/apple-magic/airpods-research/old.json'))
        encoded = json.dumps(summary)
        self.assertNotIn('PRIVATE-SERIAL', encoded)
        self.assertNotIn('PRIVATE-BYTES', encoded)
        self.assertEqual(summary['requests'][0]['name'], 'vendor_os_4')

    def test_binary_payload_file_is_not_put_on_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'payload.bin'
            path.write_bytes(b'\x00\xff')
            args = type('Args', (), {'data_file': path, 'data_hex': None})()
            self.assertEqual(cli.payload_hex(args), '00ff')
        selected = low.select_requests('vendor', [], '40:41:0:4:2', '00ff', True)
        self.assertEqual(selected[0][6], 2)


if __name__ == '__main__':
    unittest.main()
