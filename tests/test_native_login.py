"""Credential-buffer and dispatch checks without authenticating against a server."""
import os
import ctypes
import mmap
import platform
import pathlib
import runpy
import struct
import sys
import types
import unittest
from unittest.mock import patch, Mock


class Process:
    def __init__(self):
        self.memory = {}
        self.freed = []
        self.dispatch = True
        self.ambiguous = False
        self.instruction = b"\x49\x8b\x8d\xd8\0\0\0"
        self.command = None
        self.timeout = None

    def module(self, name):
        return (0x140000000, 0x10000)

    def pattern_scan(self, pattern, base, size):
        if self.ambiguous:
            return [0x100, 0x200]
        return [0x100 if pattern.startswith("41") else 0x200 if pattern.startswith("??") else 0x300]

    def read_bytes(self, address, size):
        if size == 9:
            return struct.pack("<i", 0x1000) + b"\xe8" + struct.pack("<i", 0x2000)
        if size == 4:
            return struct.pack("<i", 0x3000)
        if size == 7:
            return self.instruction
        if size == 8:
            return struct.pack("<Q", 0x12340000)
        raise AssertionError((address, size))

    def allocate(self, size):
        address = 0x150000000 + len(self.memory) * 0x1000
        self.memory[address] = b"\0" * size
        return address

    def write_bytes(self, address, value):
        self.memory[address] = value

    def free(self, address):
        self.freed.append(address)

    def rpc_via_hijack(self, site, code, orig_len, done, timeout):
        assert site == 0x140000200 and orig_len == 7
        assert code[:4] == b"\x48\x83\xec\x28" and code[-5:] == b"\x48\x83\xc4\x28\xc3"
        self.timeout = timeout
        string = struct.unpack_from("<Q", code, 12)[0]
        pointer, reserved, length, capacity = struct.unpack("<QQQQ", self.memory[string])
        assert reserved == 0 and capacity == length
        assert self.memory[pointer][-1:] == b"\0"
        self.command = self.memory[pointer][:-1]
        assert length == len(self.command)
        return self.dispatch


class NativeLoginTests(unittest.TestCase):
    def setUp(self):
        self.process = Process()
        backend = types.SimpleNamespace(Process=types.SimpleNamespace(open=lambda pid: self.process))
        path = pathlib.Path(__file__).parents[1] / "src/login_unix.py"
        for active in (patch.dict(sys.modules, zhol=backend), patch("time.sleep")):
            active.start()
            self.addCleanup(active.stop)
        self.module = runpy.run_path(str(path))
        self.login = self.module["login"]

    def test_dispatch_and_erase_utf8_credentials(self):
        with patch.object(sys, "platform", "linux"):
            self.login(123, "example", "pässword")
        self.assertEqual(self.process.command, "login example pässword".encode())
        self.assertEqual(len(self.process.freed), 2)
        self.assertFalse(any(self.process.memory[0x150000000]))

    def test_timeout_still_erases_credentials(self):
        self.process.dispatch = False
        with patch.object(sys, "platform", "linux"), self.assertRaisesRegex(RuntimeError, "timed out"):
            self.login(123, "example", "test-only")
        self.assertFalse(any(self.process.memory[0x150000000]))
        self.assertEqual(len(self.process.freed), 2)

    def test_macos_waits_for_authentication_after_ui_dispatch(self):
        events = []
        def dispatch(process, site, code, timeout):
            events.append("UI dispatch")
            process.rpc_via_hijack(site, code, 7, 0, timeout * 1000)
        def verify(process, client_global, timeout):
            self.assertEqual((client_global, timeout), (0x140000300 + 7 + 0x3000, 45))
            events.append("authentication")
            self.assertEqual(process.freed, [])
            self.assertTrue(any(process.memory[0x150000000]))
        with patch.object(sys, "platform", "darwin"), patch.dict(self.login.__globals__,
                _dispatch_macos_ui=dispatch, _wait_for_login=verify):
            self.login(123, "example", "test-only")
        self.assertEqual(events, ["UI dispatch", "authentication"])
        self.assertEqual(self.process.command, b"login example test-only")
        self.assertEqual(len(self.process.freed), 2)
        self.assertFalse(any(self.process.memory[0x150000000]))

    def test_dispatch_without_authentication_is_not_success(self):
        with patch.object(sys, "platform", "darwin"), patch.dict(self.login.__globals__,
                _dispatch_macos_ui=Mock(),
                _wait_for_login=Mock(side_effect=RuntimeError("not authenticated"))):
            with self.assertRaisesRegex(RuntimeError, "not authenticated"):
                self.login(123, "example", "test-only")
        self.assertFalse(any(self.process.memory[0x150000000]))

    def test_account_id_confirmation_waits_and_times_out(self):
        process = Mock()
        process.read_bytes.side_effect = [struct.pack("<Q", 0x1000), bytes(8),
                                         struct.pack("<Q", 0x1000), struct.pack("<Q", 123)]
        self.module['_wait_for_login'](process, 0x100, 10)
        self.assertEqual(process.read_bytes.call_args.args, (0x1000 + 0x21258, 8))
        process.read_bytes.side_effect = [struct.pack("<Q", 0x1000), bytes(8)]
        with self.assertRaisesRegex(RuntimeError, "did not confirm authentication"):
            self.module['_wait_for_login'](process, 0x100, 0)

    def test_platform_timeout_defaults_and_override(self):
        path = pathlib.Path(__file__).parents[1] / "src/login_unix.py"
        backend = types.SimpleNamespace(Process=types.SimpleNamespace(open=lambda pid: self.process))
        for platform, seconds in [("darwin", 600), ("linux", 180)]:
            with self.subTest(platform=platform), patch.object(sys, "platform", platform), \
                 patch.dict(sys.modules, zhol=backend), patch.dict(os.environ, {}, clear=True):
                login = runpy.run_path(str(path))["login"]
                def dispatch(process, site, code, timeout):
                    process.rpc_via_hijack(site, code, 7, 0, timeout * 1000)
                with patch.dict(login.__globals__, _dispatch_macos_ui=dispatch, _wait_for_login=Mock()):
                    login(123, "example", "test-only")
                    self.assertEqual(self.process.timeout, seconds * 1000)
                    with patch.dict(os.environ, WIZLAUNCH_LOGIN_WAIT="42"):
                        login(123, "example", "test-only")
                        self.assertEqual(self.process.timeout, 42000)

    @unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64",
                         "executes x86-64 bytecode on Linux")
    def test_ui_trampoline_claims_once_before_recursive_dispatch(self):
        done = ctypes.c_ubyte(0)
        calls = []
        function = None
        @ctypes.CFUNCTYPE(None)
        def callback():
            calls.append(1)
            if len(calls) == 1:
                function()
        callback_address = ctypes.cast(callback, ctypes.c_void_p).value
        code = (b"\x48\x83\xec\x28\x48\xb8" + struct.pack("<Q", callback_address)
                + b"\xff\xd0\x48\x83\xc4\x28\xc3")
        with mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC) as memory:
            address = ctypes.addressof(ctypes.c_char.from_buffer(memory))
            memory[4095] = 0xc3
            trampoline = self.module['_ui_login_trampoline'](
                ctypes.addressof(done), code, b"\x90" * 7, address + 4095)
            memory[:len(trampoline)] = trampoline
            function = ctypes.CFUNCTYPE(None)(address)
            function()
            function()
            self.assertEqual(done.value, 1)
            self.assertEqual(len(calls), 1)

    def test_ui_hook_is_restored_after_success_and_timeout(self):
        for complete in (True, False):
            with self.subTest(complete=complete):
                process = Mock()
                original = b"\x49\x8b\x8d\xd8\0\0\0"
                process.read_bytes.side_effect = [original, b"\x01" if complete else b"\0"]
                process.allocate.return_value = 0x3000
                process.allocate_near.return_value = 0x4000
                if complete:
                    self.module['_dispatch_macos_ui'](process, 0x2000,
                        b"\x48\x83\xec\x28\x48\x83\xc4\x28\xc3", 0)
                else:
                    with self.assertRaisesRegex(RuntimeError, "UI-thread login"):
                        self.module['_dispatch_macos_ui'](process, 0x2000,
                            b"\x48\x83\xec\x28\x48\x83\xc4\x28\xc3", 0)
                self.assertEqual(process.write_code.call_args.args, (0x2000, original))

    def test_ambiguous_pattern_does_not_write_memory(self):
        self.process.ambiguous = True
        with self.assertRaisesRegex(RuntimeError, "exactly once"):
            self.login(123, "example", "test-only")
        self.assertEqual(self.process.memory, {})

    def test_unexpected_instruction_does_not_write_memory(self):
        self.process.instruction = b"\x48\x8b\x05\0\0\0\0"  # RIP-relative
        with patch.object(sys, "platform", "linux"), self.assertRaisesRegex(RuntimeError, "instruction"):
            self.login(123, "example", "test-only")
        self.assertEqual(self.process.memory, {})


if __name__ == "__main__":
    unittest.main()
