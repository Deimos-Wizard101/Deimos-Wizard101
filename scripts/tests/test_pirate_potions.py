import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.client import Vitals  # noqa: E402
from src import pirate_potions  # noqa: E402


class FakeClient:
    title = "p1"

    def __init__(self, health, mana, fighting=False, works=True):
        self.health, self.mana, self.fighting, self.works, self.used = health, mana, fighting, works, 0

    async def in_world(self): return True
    async def in_combat(self): return self.fighting
    async def is_held(self): return False
    async def vitals(self): return Vitals(self.health, 1000, self.mana, 300, 0, 0)

    async def use_potion(self):
        self.used += 1
        if self.works:
            self.health, self.mana = min(self.health + 400, 1000), self.mana - 100


class PotionTests(unittest.TestCase):
    def play(self, client, seconds=30):
        drinker, clock = pirate_potions.PiratePotionDrinker(client), [100.0]

        async def run():
            while clock[0] < 100 + seconds:
                await drinker.tick()
                clock[0] += 0.5
        with mock.patch.object(pirate_potions, "time", SimpleNamespace(monotonic=lambda: clock[0])), \
                mock.patch.object(pirate_potions, "logger"):
            asyncio.run(run())
        return client.used

    def test_drinks_until_no_longer_hurt(self):
        self.assertEqual(self.play(FakeClient(100, 260)), 2)
        self.assertEqual(self.play(FakeClient(500, 260)), 1)
        self.assertEqual(self.play(FakeClient(560, 260)), 0)

    def test_not_without_potions_or_in_a_fight(self):
        self.assertEqual(self.play(FakeClient(100, 99)), 0)
        self.assertEqual(self.play(FakeClient(100, 300, fighting=True)), 0)

    def test_gives_up_when_it_does_not_help(self):
        self.assertEqual(self.play(FakeClient(100, 300, works=False), 50), 3)


if __name__ == "__main__":
    unittest.main()
