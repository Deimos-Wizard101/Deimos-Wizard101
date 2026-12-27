import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.utils import XYZ  # noqa: E402
from src import pirate_chests  # noqa: E402
from src.pirate_chests import PirateChestCollector  # noqa: E402


class FakeClient:
    title = "p1"

    def __init__(self, **chests):
        self.chests = {i: SimpleNamespace(gid=i, position=XYZ(x, 0, 0)) for i, x in enumerate(chests.values(), 1)}
        self.position = XYZ(0, 0, 0)
        self.fighting = False
        self.opens = True
        self.log = []

    async def in_world(self): return True
    async def is_freecam(self): return False
    async def in_combat(self): return self.fighting
    async def current_dialogue(self): return None
    async def body_position(self): return self.position
    async def combat_chests(self): return list(self.chests.values())

    def _near(self):
        return next((c for c in self.chests.values() if c.position.distance(self.position) < 100), None)

    async def can_interact(self): return self._near() is not None

    async def teleport(self, position, on_deck=False):
        assert on_deck, "chests also appear on the deck of a ship"
        self.log.append(position.x)
        self.position = position

    async def interact(self):
        self.log.append("open")
        if self.opens:
            del self.chests[self._near().gid]


class ChestTests(unittest.TestCase):
    def play(self, client, seconds, collector=None, start=100.0):
        collector = collector or PirateChestCollector(client)
        clock = [start]

        async def run():
            end = clock[0] + seconds
            while clock[0] < end:
                await collector.tick()
                clock[0] += 0.1 if collector.opening else 0.5
        with mock.patch.object(pirate_chests, "time", SimpleNamespace(monotonic=lambda: clock[0])):
            asyncio.run(run())
        return collector

    def test_opens_every_chest_nearest_first(self):
        client = FakeClient(far=900, near=300, here=20)
        collector = self.play(client, 2)
        self.assertEqual(client.log, ["open", 300, "open", 900, "open"])
        self.assertFalse(collector.busy)

    def test_keeps_the_player_there_until_done(self):
        self.assertTrue(self.play(FakeClient(a=300), 0.2).busy)

    def test_waits_for_the_fight(self):
        client = FakeClient(a=300)
        client.fighting = True
        collector = self.play(client, 10)
        self.assertFalse(collector.busy)
        self.assertEqual(client.log, [])

        # The last chest can appear after the others are already open.
        client.fighting = False
        self.play(client, 1, collector, start=110)
        self.assertEqual(client.log, [300, "open"])
        self.assertTrue(collector.busy)
        client.chests[9] = SimpleNamespace(gid=9, position=XYZ(600, 0, 0))
        self.play(client, 1, collector, start=112)
        self.assertEqual(client.log, [300, "open", 600, "open"])
        self.play(client, 2, collector, start=114)
        self.assertFalse(collector.busy)

    def test_leaves_a_chest_that_will_not_open(self):
        client = FakeClient(a=300)
        client.opens = False
        self.assertFalse(self.play(client, 30).busy)
        self.assertEqual(client.log[:2], [300, "open"])
        self.assertLessEqual(len(client.log), 1 + pirate_chests.GIVE_UP_AFTER / pirate_chests.INTERACT_EVERY)


if __name__ == "__main__":
    unittest.main()
