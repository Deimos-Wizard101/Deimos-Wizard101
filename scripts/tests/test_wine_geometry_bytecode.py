"""Execute the geometry hook with deterministic Win64 API stubs, without Wine."""
import ctypes
import mmap
import platform
import struct
import sys
import unittest

from wizwalker.extensions.wizsprinter.resolution_hook import _WINE_WINDOW_ASM, _assemble


@unittest.skipUnless(sys.platform == 'linux' and platform.machine() == 'x86_64',
                     'executes x86-64 hook bytecode on Linux')
class WineGeometryBytecodeTests(unittest.TestCase):
    def test_inactive_window_capture_allows_real_geometry_acknowledgement(self):
        blocks = []
        slots = []

        def executable(source):
            code = _assemble(source.replace('; ', '\n'))
            block = mmap.mmap(-1, len(code), prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
            block.write(code)
            blocks.append(block)
            return ctypes.addressof(ctypes.c_char.from_buffer(block))

        def imported(source):
            slot = ctypes.c_uint64(executable(source))
            slots.append(slot)
            return ctypes.addressof(slot)

        state = ctypes.create_string_buffer(100)
        position = ctypes.create_string_buffer(16)
        imports = {
            'GetActiveWindow': imported('xor eax, eax; ret'),
            'GetWindowInfo': imported('mov dword ptr [rdx+36], 0x50000; mov eax, 1; ret'),
            'SetWindowLongPtrA': imported('ret'),
            'AdjustWindowRectEx': imported('mov eax, 1; ret'),
            'SetWindowPos': imported(f'''
                mov rax, {ctypes.addressof(position)}
                mov [rax], r8d
                mov [rax+4], r9d
                mov ecx, [rsp+0x28]
                mov [rax+8], ecx
                mov ecx, [rsp+0x30]
                mov [rax+12], ecx
                mov eax, 1
                ret
            '''),
        }
        address = executable(_WINE_WINDOW_ASM.format(state=ctypes.addressof(state), **imports) + '\nret')
        frame = ctypes.CFUNCTYPE(None)(address)
        try:
            struct.pack_into('<I', state, 0, 1)
            struct.pack_into('<Iiiii', state, 80, 1, 148, 161, 3598, 794)
            frame()
            # Reproduces the original failure: a live frame hook cannot service
            # geometry when GetActiveWindow returns NULL during background attach.
            self.assertEqual(struct.unpack_from('<I', state, 80)[0], 1)
            self.assertEqual(struct.unpack_from('<I', state, 76)[0], 0)
            # The HWND captured from WndProc is supplied independently of focus.
            struct.pack_into('<Q', state, 8, 0x10042)
            frame()
            self.assertEqual(struct.unpack_from('<I', state, 80)[0], 0)
            self.assertEqual(struct.unpack_from('<I', state, 76)[0], 1)
            self.assertEqual(struct.unpack('<4i', position.raw), (148, 161, 3598, 794))
        finally:
            for block in blocks:
                block.close()
