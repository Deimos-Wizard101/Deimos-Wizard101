"""The combat and ship speedup: what runs fast, and that normal speed comes back."""
import asyncio
import os
import struct
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))

from piratepacer.client import PirateClient  # noqa: E402
from piratepacer.combat import PLAN_STAGE  # noqa: E402
from piratepacer.memory import PirateMemoryError  # noqa: E402
from piratepacer.pace import ZonePace  # noqa: E402

OFFSET = 0x104


class FakeMemory:
    def __init__(self):
        self.values = {}
        self.writes = []

    def read_f32(self, address):
        return self.values.get(address, 1.0)

    def write_f32(self, address, value):
        value = struct.unpack("<f", struct.pack("<f", value))[0]
        self.values[address] = value
        self.writes.append((address, value))


def client(stage, zone=0x1000):
    pc = object.__new__(PirateClient)
    pc.memory = FakeMemory()
    pc.pace = ZonePace(pc.memory)
    pc.pace._offset = OFFSET
    pc.hooks = {"player": object()}
    pc.stage, pc.zone_address, pc.sailing = stage, zone, False
    pc._combat_state = lambda: pc.stage and SimpleNamespace(current_stage=lambda: pc.stage) or None
    pc._live_movement_behavior = lambda: 0x2000
    pc._player_object = lambda: SimpleNamespace(
        zone=lambda: SimpleNamespace(address=pc.zone_address), on_boat=lambda: pc.sailing)
    return pc


def pace(pc, speed=3.3):
    asyncio.run(pc.apply_pace(speed))
    return round(pc.memory.read_f32(pc.zone_address + OFFSET), 3)


class PaceTests(unittest.TestCase):
    def test_only_playback_runs_fast(self):
        pc = client(0)
        self.assertEqual(pace(pc), 1.0)
        self.assertEqual(pc.memory.writes, [])
        for stage, expected in ((5, 3.3), (PLAN_STAGE, 1.0), (4, 3.3), (7, 3.3), (8, 1.0), (0, 1.0)):
            pc.stage = stage
            self.assertEqual(pace(pc), expected, stage)

    def test_sailing_runs_fast_but_planning_a_fight_aboard_does_not(self):
        pc = client(0)
        pc.sailing = True
        for stage, expected in ((0, 3.3), (PLAN_STAGE, 1.0), (5, 3.3), (8, 3.3)):
            pc.stage = stage
            self.assertEqual(pace(pc), expected, stage)
        pc.stage, pc.sailing = 0, False
        self.assertEqual(pace(pc), 1.0)

    def test_writes_only_on_change(self):
        pc = client(5)
        pace(pc)
        pace(pc)
        self.assertEqual(len(pc.memory.writes), 1)

    def test_does_not_touch_a_zone_it_never_sped_up(self):
        pc = client(5)
        pace(pc)
        pc.stage, pc.zone_address = 0, 0x9000
        pace(pc)
        self.assertEqual(len(pc.memory.writes), 1)

    def test_closing_restores_normal_speed(self):
        pc = client(5)
        pace(pc)
        pc.hooks = {"player": SimpleNamespace(remove=lambda memory: None)}
        pc._close_sync()
        self.assertEqual(pc.memory.values[0x1000 + OFFSET], 1.0)

    def test_refuses_something_that_is_not_a_multiplier(self):
        pc = client(5)
        pc.memory.values[0x1000 + OFFSET] = 5e9
        with self.assertRaises(PirateMemoryError):
            pace(pc)
        self.assertEqual(pc.memory.writes, [])


if __name__ == "__main__":
    unittest.main()
