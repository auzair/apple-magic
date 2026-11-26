"""Controlled signal and USB transport gate; no audible playback."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import wave


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
import airpods_usb_audio as audio


class AudioGateTests(unittest.TestCase):
    def test_signal_has_measured_headroom_and_no_clipped_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.wav'
            result = audio.generate_tone(path)
            self.assertAlmostEqual(result['measured_peak_dbfs'], -30, delta=.05)
            self.assertAlmostEqual(result['source_headroom_db'], 30, delta=.05)
            self.assertEqual(result['clipped_samples'], 0)
            with wave.open(str(path), 'rb') as wav:
                self.assertEqual((wav.getframerate(), wav.getnchannels(),
                                  wav.getsampwidth(), wav.getnframes()),
                                 (48000, 2, 2, 96000))
            with self.assertRaises(FileExistsError):
                audio.generate_tone(path)

    def test_hid_endpoints_do_not_pass_audio_gate(self):
        hid = [{'usb_id': '05ac:1109', 'interfaces': [
            {'class_code': '03', 'subclass': '00', 'alternate': '0',
             'endpoints': [{'address': '0x02', 'type': 'Interrupt'}]}]}]
        sink = [{'name': 'fake', 'volume_percent': 20, 'mute': False}]
        with mock.patch.object(audio, 'usb_interfaces', return_value=hid), \
                mock.patch.object(audio, 'matching_usb_sinks', return_value=sink), \
                mock.patch.object(audio.os, 'geteuid', return_value=1000), \
                mock.patch.object(audio.subprocess, 'run') as player:
            self.assertFalse(audio.status()['ready'])
            with self.assertRaisesRegex(RuntimeError, 'No matching'):
                audio.play_verified('fake')
        player.assert_not_called()

    def test_isochronous_out_and_matching_sink_are_required(self):
        usb = [{'usb_id': '05ac:1109', 'interfaces': [
            {'class_code': '01', 'subclass': '02', 'alternate': '1',
             'endpoints': [{'address': '0x01', 'type': 'Isochronous'}]}]}]
        sink = [{'name': 'verified', 'volume_percent': 20, 'mute': False}]
        with mock.patch.object(audio, 'usb_interfaces', return_value=usb), \
                mock.patch.object(audio, 'matching_usb_sinks', return_value=sink):
            self.assertTrue(audio.status()['ready'])
        sink[0]['volume_percent'] = 50
        with mock.patch.object(audio, 'usb_interfaces', return_value=usb), \
                mock.patch.object(audio, 'matching_usb_sinks', return_value=sink), \
                mock.patch.object(audio.os, 'geteuid', return_value=1000), \
                mock.patch.object(audio.subprocess, 'run') as player:
            with self.assertRaisesRegex(RuntimeError, 'at most 40%'):
                audio.play_verified('verified')
        player.assert_not_called()


if __name__ == '__main__':
    unittest.main()
