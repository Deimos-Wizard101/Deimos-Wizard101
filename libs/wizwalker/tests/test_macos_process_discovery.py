import importlib.util
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'macos_backend', Path(__file__).resolve().parents[1] / 'wizwalker/_macos.py')
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)


class MacProcessDiscoveryTests(unittest.TestCase):
    game = '/Users/gabe/Library/Application Support/Wizard101/Bin/WizardGraphicalClient.exe'

    def test_native_arguments_preserve_spaces_and_exclude_environment(self):
        raw = struct.pack('=i', 3) + b'/tmp/wineloader64\0\0'
        raw += b'/tmp/wineloader64\0' + self.game.encode() + b'\0\0SECRET=unused\0'
        argv = backend._decode_process_argv(raw)
        self.assertEqual(argv, ['/tmp/wineloader64', self.game, ''])
        self.assertTrue(backend._game_argv(argv))
        for invalid in (b'', struct.pack('=i', -1), raw[:20], raw[:-20]):
            self.assertEqual(backend._decode_process_argv(invalid), [])

    def test_discovery_handles_direct_loader_and_rejects_unrelated_arguments(self):
        snapshot = f'101 {self.game}\n102 /tmp/wineloader64\n103 /usr/bin/grep\n'
        snapshot += '104 /tmp/wine64-preloader\n105 /tmp/wineloader64\n106 /tmp/wineloader64\n'
        args = {
            101: [self.game, '-L', 'host', '12000'],
            102: ['/tmp/wineloader64', self.game],
            104: ['/tmp/wine64-preloader', '/tmp/wineloader64', self.game],
            105: ['/tmp/wineloader64', 'winewrapper.exe', '--run', self.game],
            106: ['/tmp/wineloader64', 'notepad.exe', self.game],
        }
        with (patch.object(backend.subprocess, 'run', return_value=SimpleNamespace(stdout=snapshot)),
              patch.object(backend, '_process_argv', side_effect=lambda pid: args[pid])):
            self.assertEqual(backend.get_wizard_pids(), [101, 102, 104])

    def test_exited_or_unreadable_process_is_not_a_game(self):
        with (patch.object(backend.subprocess, 'run', return_value=SimpleNamespace(stdout='101 /tmp/wineloader64')),
              patch.object(backend, '_process_argv', return_value=[])):
            self.assertEqual(backend.get_wizard_pids(), [])


if __name__ == '__main__':
    unittest.main()
