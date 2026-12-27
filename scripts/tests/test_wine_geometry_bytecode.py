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
        self._exercise_geometry(0x50000)

    def test_game_restoring_style_cannot_starve_geometry_or_resize_each_frame(self):
        # GetWindowInfo keeps returning the game's original non-resizable style,
        # including after our SetWindowLongPtr call and subsequent mode changes.
        self._exercise_geometry(0)

    def _exercise_geometry(self, style):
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

        state = ctypes.create_string_buffer(104)
        position = ctypes.create_string_buffer(16)
        nested = ctypes.c_uint64(0)
        calls = ctypes.c_uint32(0)
        imports = {
            'GetActiveWindow': imported('xor eax, eax; ret'),
            'GetWindowInfo': imported(f'mov dword ptr [rdx+36], {style}; mov eax, 1; ret'),
            'SetWindowLongPtrA': imported('ret'),
            'AdjustWindowRectEx': imported('mov eax, 1; ret'),
            'SetWindowPos': imported(f'''
                mov rax, {ctypes.addressof(calls)}
                inc dword ptr [rax]
                cmp dword ptr [rax], 1
                jne recorded
                push r8
                push r9
                sub rsp, 0x28
                mov rax, {ctypes.addressof(nested)}
                call [rax]
                add rsp, 0x28
                pop r9
                pop r8
              recorded:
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
        nested.value = address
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
            frame()
            self.assertEqual(struct.unpack_from('<I', state, 80)[0], 0)
            self.assertEqual(struct.unpack_from('<I', state, 76)[0], 1)
            self.assertEqual(struct.unpack('<4i', position.raw), (148, 161, 3598, 794))
            expected_calls = 1 if style else 2  # one style change, one placement
            self.assertEqual(calls.value, expected_calls)
            self.assertEqual(struct.unpack_from('<I', state, 100)[0], 0)
            for _ in range(10):
                frame()
            self.assertEqual(calls.value, expected_calls)
            # Re-enable explicitly after a video-mode reset, without restarting
            # continuous style enforcement or replaying the placement command.
            struct.pack_into('<I', state, 0, 1)
            frame()
            self.assertEqual(struct.unpack_from('<I', state, 0)[0], 3)
            self.assertEqual(struct.unpack_from('<I', state, 80)[0], 0)
            expected_calls += 0 if style else 1
            self.assertEqual(calls.value, expected_calls)
            for _ in range(10):
                frame()
            self.assertEqual(calls.value, expected_calls)
        finally:
            for block in blocks:
                block.close()
