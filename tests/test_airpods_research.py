"""Offline framing, redaction and restoration checks; never open hardware."""
import io
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'research'))
from airpods_probe import PREFIX, Probe, make_rhid, unpack_rhid
from keyboard_caps_trial import report
from keyboard_status_trial import feature


class AirpodsResearchTests(unittest.TestCase):
    def test_rhid_multiple_subpackets(self):
        a = make_rhid(1, 4, 4, b'\x02\x01')
        b = make_rhid(2, 2, 3, b'\x02\x01'+struct.pack('<I', 100000))
        body = a[12:] + b[16:]
        decoded = unpack_rhid(PREFIX+struct.pack('<H', len(body))+body)
        self.assertEqual([(x[0], x[1], x[3]) for x in decoded],
                         [(4, 4, b'\x02\x01'), (2, 3, b'\x02\x01'+struct.pack('<I', 100000))])

    def test_rhid_rejects_truncation_and_bad_lengths(self):
        frame = make_rhid(1, 4, 4, b'\x02\x01')
        for cut in range(10, len(frame)):
            with self.assertRaises(ValueError):
                unpack_rhid(frame[:cut])
        bad = bytearray(frame)
        bad[16:20] = struct.pack('<I', 4 | (3 << 7) | (4 << 17))
        with self.assertRaises(ValueError):
            unpack_rhid(bad)

    def test_information_summary_omits_identifiers(self):
        probe = Probe('00:11:22:33:44:55', io.StringIO())
        fields = b'PRIVATE_NAME\0A2096\0Apple Inc.\0PRIVATE_SERIAL\0fw_active\0fw_pending\0hw\0'
        probe.parse(bytes.fromhex('040004001d00')+b'\0'*5+fields)
        summary = json.dumps(probe.result)
        self.assertNotIn('PRIVATE', summary)
        self.assertNotIn(probe.address, summary)
        self.assertEqual(probe.result['information']['model'], 'A2096')

    def test_failed_motion_write_still_restores_original(self):
        probe = Probe('00:11:22:33:44:55', io.StringIO())
        probe.devices[4] = {'service': 'devmotion6', 'reports':
                            [{'type': 'feature', 'id': '0x01', 'bytes_with_id': 5}]}
        old = struct.pack('<I', 200000)
        probe.get = Mock(return_value=(0, b'\0\x01'+old))
        probe.set_feature = Mock(side_effect=[RuntimeError('injected failure'), True])
        with self.assertRaisesRegex(RuntimeError, 'injected failure'):
            probe.motion_trial()
        self.assertEqual(probe.set_feature.call_args.args, (4, 1, old))
        self.assertTrue(probe.result['trials'][0]['restore_readback_ok'])

    def test_batch_restore_attempts_both_even_if_first_fails(self):
        probe = Probe('00:11:22:33:44:55', io.StringIO())
        probe.devices[1] = {'service': 'accel'}
        probe.get = Mock(side_effect=[(0, b'\0\x01'+b'\0'*4), (0, b'\0\x02'+b'\0'*4)])
        probe.set_feature = Mock(side_effect=[RuntimeError('write failed'), OSError('restore failed'), True])
        with self.assertRaisesRegex(RuntimeError, 'Batch restore not verified'):
            probe.batch_trial()
        self.assertEqual([call.args[1] for call in probe.set_feature.call_args_list], [1, 2, 1])

    def test_control_noop_and_fresh_session_confirmation(self):
        probe = Probe('00:11:22:33:44:55', io.StringIO())
        old, target = b'\1\0\0\0', b'\2\0\0\0'
        probe.controls[13] = old
        probe.send = Mock()
        self.assertEqual(probe.control(old), 'already_current')
        probe.send.assert_not_called()
        probe.sock = Mock()
        probe.receive = Mock()
        probe.connect = Mock(side_effect=lambda: probe.controls.update({13: target}))
        self.assertEqual(probe.control(target), 'fresh_session')
        probe.sock.close.assert_called_once()

    def test_keyboard_write_guards(self):
        with patch('fcntl.ioctl', side_effect=AssertionError('must not reach ioctl')):
            for raw in (b'\x35\0\0', b'\x97\0', b'\xb3\0\0'):
                with self.assertRaises(ValueError):
                    feature(0, raw)
            for raw in (b'\x09\x02\0\0', b'\x09\0\0\x01', b'\x35\0\0\0'):
                with self.assertRaises(ValueError):
                    report(0, raw)


if __name__ == '__main__':
    unittest.main()
