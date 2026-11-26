"""Synthetic codec/capture checks; no hardware or audio output."""
from pathlib import Path
import struct
import sys
import unittest
import io
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'research'))
from analyze_airpods_audio import acl_packets, codec_configuration, sbc_frame
from analyze_airpods_crown import event
from airpods_settings_trial import SettingsProbe


class AudioCaptureTests(unittest.TestCase):
    def test_fragmented_acl_and_target_filter(self):
        header = b'btsnoop\0'+struct.pack('>II', 1, 2001)
        def record(field, payload):
            data = struct.pack('<HH', field, len(payload))+payload
            return struct.pack('>IIIIQ', len(data), len(data), 4, 0, 123456)+data
        data = header+record(0x2100, struct.pack('<HH', 6, 64)+b'abc')+record(0x1100, b'def')
        self.assertEqual(list(acl_packets(data, 256)), [(.123456, 4, 64, b'abcdef')])
        self.assertEqual(list(acl_packets(data, 257)), [])
        with self.assertRaises(ValueError):
            list(acl_packets(data[:-1], 256))

    def test_aac_negotiated_limit_and_vbr(self):
        config = codec_configuration(bytes.fromhex('0003080c01000708000280008483e8000800'))
        self.assertEqual(config, {'codec': 'AAC', 'object_type_bits': 128, 'rate': 48000,
                                 'channels': 2, 'vbr_allowed': True, 'bitrate_field': 256000})

    def test_sbc_xq_is_dual_channel_not_a_new_codec(self):
        config = codec_configuration(bytes.fromhex('b003041c010007060000141502270800'))
        self.assertEqual(config['channel_mode'], 'dual_channel')
        self.assertEqual(config['max_bitpool'], 39)
        for raw, size, rate in [('9cfd3500', 119, 357000), ('9cf52700', 168, 504000)]:
            frame = sbc_frame(bytes.fromhex(raw))
            self.assertEqual(frame['frame_bytes'], size)
            self.assertEqual(8*size*frame['rate']/frame['samples'], rate)

    def test_crown_changed_notification_and_press_release(self):
        # Exclude interim responses from changed-event counts.
        packet = bytes.fromhex('02110e0d4800001958310000020d60')
        self.assertEqual(event(packet), {'type': 'volume_changed', 'value': 96})
        self.assertIsNone(event(packet[:3]+b'\x0f'+packet[4:]))
        self.assertEqual(event(bytes.fromhex('00110e00487c4b00')),
                         {'type': 'passthrough', 'operation': '0x4b', 'released': False})
        self.assertTrue(event(bytes.fromhex('00110e00487ccb00'))['released'])

    def test_settings_refuses_unknown_original_and_crown_writes(self):
        probe = SettingsProbe('00:11:22:33:44:55', io.StringIO())
        probe.send = Mock()
        with self.assertRaises(RuntimeError):
            probe.trial()
        with self.assertRaises(ValueError):
            probe.setting(0x1c, b'\1\0\0\0')
        probe.send.assert_not_called()

    def test_failed_speed_trial_still_restores_original(self):
        probe = SettingsProbe('00:11:22:33:44:55', io.StringIO())
        probe.controls[0x17] = b'\0'*4
        probe.setting = Mock(side_effect=[RuntimeError('injected'), 'fresh_session'])
        with self.assertRaisesRegex(RuntimeError, 'injected'):
            probe.trial()
        self.assertEqual(probe.setting.call_args.args, (0x17, b'\0'*4))

    def test_restore_reopens_a_failed_control_socket(self):
        probe = SettingsProbe('00:11:22:33:44:55', io.StringIO())
        probe.sock = Mock()
        probe.connect = Mock()
        probe.setting = Mock(side_effect=[OSError('closed'), 'fresh_session'])
        self.assertEqual(probe.restore_setting(0x17, b'\0'*4), 'fresh_session')
        probe.sock.close.assert_called_once()
        probe.connect.assert_called_once()


if __name__ == '__main__':
    unittest.main()
