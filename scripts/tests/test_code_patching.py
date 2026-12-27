"""Hook writes must not land under a thread that is executing the same bytes."""
import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path[:0] = [os.path.join(ROOT, "libs", "piratepacer"), os.path.join(ROOT, "libs", "wizwalker")]

from piratepacer.memory import PirateMemory  # noqa: E402
from wizwalker.memory.memory_reader import MemoryReader  # noqa: E402

SITE = 0x1000


class FakeProcess:
    """Records the call order; each suspend finds the thread at the next address."""

    def __init__(self, *positions):
        self.positions = list(positions)
        self.calls = []

    def suspend(self):
        self.calls.append("suspend")

    def resume(self):
        self.calls.append("resume")

    def instruction_pointers(self):
        return [0x9999, self.positions.pop(0) if len(self.positions) > 1 else self.positions[0]]


def write_with_piratepacer(process, write):
    memory = PirateMemory.__new__(PirateMemory)
    memory.process = process
    with memory.paused_outside((SITE, 6)):
        write()


def write_with_wizwalker(process, write):
    reader = MemoryReader(SimpleNamespace(
        process_handle=process, write_bytes=lambda address, value, size: write()))
    asyncio.run(reader.write_code(SITE, bytes(6)))


@unittest.skipUnless(sys.platform == "linux", "threads are only checked on Linux here")
class CodePatchingTests(unittest.TestCase):
    def each(self, *positions):
        for patcher in (write_with_piratepacer, write_with_wizwalker):
            process = FakeProcess(*positions)
            with self.subTest(patcher.__name__):
                yield patcher, process, lambda: process.calls.append("write")

    def test_waits_for_the_thread_to_leave(self):
        for patcher, process, write in self.each(SITE + 4, SITE, SITE + 6):
            patcher(process, write)
            self.assertEqual(process.calls, ["suspend", "resume"] * 2 + ["suspend", "write", "resume"])

    def test_stuck_thread_does_not_block_forever(self):
        with patch("piratepacer.memory.PAUSE_TIMEOUT", 0.01), \
                patch.object(MemoryReader, "PAUSE_TIMEOUT", 0.01):
            for patcher, process, write in self.each(SITE + 4):
                patcher(process, write)
                self.assertEqual(process.calls[-2:], ["write", "resume"])

    def test_failed_write_still_resumes(self):
        def fail():
            raise RuntimeError("write failed")
        for patcher, process, _ in self.each(SITE + 6):
            with self.assertRaises(RuntimeError):
                patcher(process, fail)
            self.assertEqual(process.calls[-1], "resume")


if __name__ == "__main__":
    unittest.main()
