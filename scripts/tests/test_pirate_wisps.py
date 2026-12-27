import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.client import Vitals, Wisp  # noqa: E402
from piratepacer.enemies import Pull  # noqa: E402
from piratepacer.utils import XYZ  # noqa: E402
from src import pirate_wisps  # noqa: E402

FLOCK, SHIP, CRAB = 1, 2, 3
PULLS = {FLOCK: Pull(7000, False), SHIP: Pull(7000, True), CRAB: Pull(350, False)}


class FakeClient:
    title = "p1"

    def __init__(self, *wisps, enemies=(), sailing=False, health=50, mana=100, ship=100):
        self.reach = 9000 if sailing else 200
        self.found = [Wisp(i, kind, XYZ(x, 0, 0), self.reach) for i, (kind, x) in enumerate(wisps)]
        self.enemies = [(SimpleNamespace(position=XYZ(x, 0, 0)), kind) for kind, x in enemies]
        self.sailing, self.health, self.mana, self.ship = sailing, health, mana, ship
        self.position, self.zone, self.fighting, self.log = XYZ(0, 0, 0), "A", False, []
        self.starting = False

    async def in_world(self): return True
    async def is_freecam(self): return False
    async def zone_name(self): return self.zone
    async def in_combat(self): return self.fighting
    async def is_held(self): return False
    async def is_sigil_starting(self): return self.starting
    async def current_dialogue(self): return None
    async def body_position(self): return self.position
    async def is_on_ship(self): return self.sailing
    async def entities_with_templates(self): return self.enemies
    async def vitals(self): return Vitals(self.health, 100, self.mana, 100, self.ship, 100)
    async def wisps(self, sailing): return self.found

    async def teleport(self, spot):
        self.position = spot
        self.log.append(spot)
        for wisp in [w for w in self.found if w.position.distance(spot) <= self.reach]:
            self.found.remove(wisp)
            setattr(self, wisp.kind, 100)


class WispTests(unittest.TestCase):
    def play(self, client, seconds=15):
        collector = pirate_wisps.PirateWispCollector(client, SimpleNamespace(pulls=PULLS))
        clock = [100.0]

        async def run():
            while clock[0] < 100 + seconds:
                await collector.tick()
                clock[0] += 0.5
        with mock.patch.object(pirate_wisps, "time", SimpleNamespace(monotonic=lambda: clock[0])):
            asyncio.run(run())
        self.assertFalse(collector.busy)
        return [spot.x for spot in client.log]

    def test_picks_up_the_nearest_wisp_that_helps_and_returns(self):
        self.assertEqual(self.play(FakeClient(("health", 3000), ("mana", 500), ("health", 1000))), [1000, 0])

    def test_leaves_wisps_alone_when_not_needed(self):
        self.assertEqual(self.play(FakeClient(("health", 1000), health=95)), [])

    def test_land_enemies(self):
        self.assertEqual(self.play(FakeClient(("health", 1000), ("health", 3000), enemies=[(CRAB, 1200)])), [3000, 0])

    def test_keeps_out_of_a_flocks_range(self):
        client = FakeClient(("health", 50000), enemies=[(FLOCK, 55000)], sailing=True)
        self.play(client)
        self.assertEqual(client.health, 100)
        self.assertGreater(client.log[0].distance(XYZ(55000, 0, 0)), 9000)

    def test_ships_only_matter_below_half_ship_health(self):
        near_ship = dict(enemies=[(SHIP, 50000)], sailing=True)
        self.assertEqual(self.play(FakeClient(("health", 50000), **near_ship)), [50000, 0])
        self.assertEqual(self.play(FakeClient(("health", 50000), ship=40, **near_ship)), [])

    def test_stays_on_a_sigil_that_is_starting(self):
        client = FakeClient(("health", 1000))
        client.starting = True
        self.assertEqual(self.play(client), [])

    def test_waits_out_fights(self):
        client = FakeClient(("health", 1000))
        client.fighting = True
        self.assertEqual(self.play(client), [])


if __name__ == "__main__":
    unittest.main()
