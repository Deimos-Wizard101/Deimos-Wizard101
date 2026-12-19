"""Credential-buffer and dispatch checks without authenticating against a server."""
import os
import pathlib
import runpy
import struct
import sys
import types
import unittest
from unittest.mock import patch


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
        return [0x100 if pattern.startswith("41") else 0x200]

    def read_bytes(self, address, size):
        if size == 9:
            return struct.pack("<i", 0x1000) + b"\xe8" + struct.pack("<i", 0x2000)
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
        assert site == (0 if sys.platform == "darwin" else 0x140000200) and orig_len == 7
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
        with patch.dict(sys.modules, zhol=backend):
            self.login = runpy.run_path(str(path))["login"]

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

    def test_macos_uses_rosetta_safe_rpc_without_an_inline_site(self):
        self.process.instruction = b"invalid"
        with patch.object(sys, "platform", "darwin"):
            self.login(123, "example", "test-only")
        self.assertEqual(self.process.command, b"login example test-only")
        self.assertEqual(len(self.process.freed), 2)

    def test_platform_timeout_defaults_and_override(self):
        path = pathlib.Path(__file__).parents[1] / "src/login_unix.py"
        backend = types.SimpleNamespace(Process=types.SimpleNamespace(open=lambda pid: self.process))
        for platform, seconds in [("darwin", 600), ("linux", 180)]:
            with self.subTest(platform=platform), patch.object(sys, "platform", platform), \
                 patch.dict(sys.modules, zhol=backend), patch.dict(os.environ, {}, clear=True):
                login = runpy.run_path(str(path))["login"]
                login(123, "example", "test-only")
                self.assertEqual(self.process.timeout, seconds * 1000)
                with patch.dict(os.environ, WIZLAUNCH_LOGIN_WAIT="42"):
                    login(123, "example", "test-only")
                    self.assertEqual(self.process.timeout, 42000)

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
