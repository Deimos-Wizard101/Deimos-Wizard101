"""Deimos must not write to a Pirate101 player the game has already deleted."""
import struct
import threading
import time
import unittest

from piratepacer.client import PirateClient
from piratepacer.hooks import PlayerHook
from piratepacer.memory import PirateMemoryError

SLOT = 0x1000


class Memory:
    def __init__(self):
        self.values = {SLOT: 0x5000, SLOT + 4: 7}
        self.written = []

    def read_u32(self, address):
        return self.values.get(address, 0)

    def write_f32(self, address, value):
        self.written.append(address)


class LivePlayerTest(unittest.TestCase):
    def setUp(self):
        self.client = PirateClient.__new__(PirateClient)
        self.client.memory = Memory()
        hook = PlayerHook()
        hook.slot, hook.TICK_TIMEOUT = SLOT, 0.1
        self.client.hooks = {"player": hook}
        self.hook = hook

    def write(self):
        import asyncio
        asyncio.run(self.client.write_speed_multiplier(2.0))

    def test_no_write_without_a_tick(self):
        with self.assertRaises(PirateMemoryError):
            self.write()
        self.assertEqual(self.client.memory.written, [])

    def test_uses_the_object_ticked_last(self):
        def tick():
            time.sleep(0.03)
            self.client.memory.values.update({SLOT: 0x9000, SLOT + 4: 8})
        threading.Thread(target=tick).start()
        self.write()
        self.assertEqual(self.client.memory.written[0] & ~0xFFF, 0x9000)

    def test_hook_counts_ticks(self):
        self.assertEqual(self.hook.shellcode(),
                         b"\x89\x35" + struct.pack("<I", SLOT) + b"\xff\x05" + struct.pack("<I", SLOT + 4))


if __name__ == "__main__":
    unittest.main()
