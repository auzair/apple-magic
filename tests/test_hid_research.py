"""Offline descriptor and read-guard checks; never open hardware."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
from hid_inventory import reports
from probe_known_reads import get_report


class HidResearchTests(unittest.TestCase):
    def test_live_descriptor_report_lengths(self):
        nodes = json.loads((ROOT / 'validation/hid-inventory-20261126.json').read_text())
        lengths = {(n['kind'], n['interface'], r['type'], r['id']): r['bytes_with_id']
                   for n in nodes for r in reports(bytes.fromhex(n['descriptor_hex']))}
        self.assertEqual(len(nodes), 7)
        self.assertEqual(lengths['keyboard', 1, 'input', '0x01'], 10)
        self.assertEqual(lengths['keyboard', 1, 'feature', '0x09'], 4)
        self.assertEqual(lengths['trackpad', 2, 'output', '0x53'], 64)
        self.assertEqual(lengths['trackpad', 1, 'input', '0x44'], 1388)
        self.assertNotIn(('trackpad', 1, 'feature', '0x99'), lengths)

    def test_global_push_pop_and_unnumbered_reports(self):
        result = reports(bytes.fromhex('85 01 75 08 95 02 81 02 a4 75 01 95 03 81 01 b4 81 02'))
        self.assertEqual(result[0]['bits'], 35)
        self.assertEqual(result[0]['bytes_with_id'], 6)
        plain = reports(bytes.fromhex('75 08 95 02 81 02'))
        self.assertEqual(plain[0]['bytes_with_id'], 2)

    def test_probe_rejects_pairing_and_wrong_interface_before_open(self):
        with patch('probe_known_reads.os.open', side_effect=AssertionError('must not open')):
            for typ, rid in [(3, 0x35), (3, 0xb3), (2, 0x53), (3, 0xd9)]:
                with self.assertRaises(ValueError):
                    get_report({'kind': 'keyboard', 'interface': 0}, typ, rid)


if __name__ == '__main__':
    unittest.main()
