import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from wizwalker.memory.type_dump import generate_type_dump, TypeDumpError
from wizwalker.memory.memory_reader import MemoryReader


class NativeTypeDumpTests(unittest.TestCase):
    def test_real_wiztype_parser_uses_native_reader(self):
        # One-node registry with a leaf sentinel, including the actual RIP-relative
        # pattern and pointers that wiztype follows before reading the class name.
        data = bytearray(8192)
        pattern = b'\xe8' + struct.pack('<i', 512 - 256 - 5) + b'\x48\x3b\x18\x74\x12'
        data[256:256 + len(pattern)] = pattern
        struct.pack_into('<i', data, 512 + 53, 1024 - 512 - 50 - 7)
        for address, value in [(1024, 1100), (1100, 1200), (1208, 1400),
                               (1400, 1200), (1416, 1200), (1440, 1600)]:
            struct.pack_into('<Q', data, address, value)
        data[1200 + 0x19] = 1
        data[1600 + 0x38:1600 + 0x38 + 6] = b'Window'
        struct.pack_into('<Q', data, 1600 + 0x48, 6)
        struct.pack_into('<Q', data, 1600 + 0x50, 15)
        process = SimpleNamespace(process_handle=object(),
                                  read_bytes=lambda addr, size: bytes(data[addr:addr + size]))
        with tempfile.TemporaryDirectory() as directory, \
             patch('wizwalker.memory.type_dump.sys.platform', 'darwin'), \
             patch('memobj.WindowsProcess.from_name', side_effect=AssertionError('Windows access')), \
             patch('pymem.process.module_from_name', return_value=object()), \
             patch.object(MemoryReader, '_read_module_regions', return_value=[(0, bytes(data))]) as read:
            path = generate_type_dump(Path(directory) / 'types.json', process)
            self.assertIn('Window', json.loads(path.read_text()))
            self.assertEqual(read.call_count, 1)  # Both patterns share one image read.

    def test_platform_error_is_not_reported_as_a_stale_signature(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch('wizwalker.memory.type_dump.sys.platform', 'darwin'), \
             patch('wizwalker.memory.type_dump_native.get_native_type_tree',
                   side_effect=PermissionError('cannot attach')):
            with self.assertRaises(TypeDumpError) as error:
                generate_type_dump(Path(directory) / 'types.json', object())
            self.assertIn('cannot attach', str(error.exception))
            self.assertNotIn('recompile', str(error.exception))


if __name__ == '__main__':
    unittest.main()
