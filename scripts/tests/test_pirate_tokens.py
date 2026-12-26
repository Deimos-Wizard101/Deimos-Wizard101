"""Clearing the tokens on the deck during a Pirate101 ship fight, and the memory behind it."""
import asyncio
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "libs", "piratepacer"), os.path.dirname(__file__)]

from piratepacer.deck import Deck, DeckToken  # noqa: E402
from piratepacer.objects import ClassNames  # noqa: E402
from piratepacer.utils import XYZ  # noqa: E402
from src import pirate_tokens  # noqa: E402
from test_pirate_questing import make_tree, tree_node  # noqa: E402
from test_pirate_world import Memory  # noqa: E402

WHEEL, NEAR, FAR = XYZ(0, 0, 0), XYZ(300, 0, 0), XYZ(900, 0, 0)
STEP = 0.5


class FakeShip:
    title = "p1"

    def __init__(self, tokens=(FAR, NEAR)):
        self.tokens = {i: position for i, position in enumerate(tokens)}
        self.here, self.wheel, self.deck, self.ready = WHEEL, True, True, False
        self.lets_go, self.usable, self.takes_back = True, True, True
        self.boarded = False
        self.log, self.clearing = [], None  # (token, time left)

    def step(self):
        if self.clearing:
            token, left = self.clearing
            self.clearing = (token, left - STEP) if left > STEP else None
            if not self.clearing:
                self.tokens.pop(token)

    async def is_on_deck(self): return self.deck
    async def in_combat(self): return self.boarded
    async def is_on_ship(self): return self.wheel or self.clearing is not None
    async def at_wheel(self): return self.wheel
    async def wheel_position(self): return WHEEL
    async def body_position(self): return self.here
    async def can_interact(self): return True
    async def ship_powers_ready(self): return self.ready
    async def deck_tokens(self): return [DeckToken(i, f"token {i}", p) for i, p in self.tokens.items()]

    async def leave_wheel(self):
        self.log.append("leave")
        self.wheel = not self.lets_go

    async def teleport(self, xyz, on_deck=False):
        assert not await self.is_on_ship(), "this would have moved the ship"
        self.here = xyz

    async def interact(self):
        assert not self.clearing, "pressing again cancels it"
        if self.here == WHEEL:
            self.log.append("wheel")
            self.wheel = self.takes_back
        elif self.usable:
            token = next(i for i, p in self.tokens.items() if p == self.here)
            self.log.append(token)
            self.clearing = (token, 3.0)


class ClearerTests(unittest.TestCase):
    def play(self, ship, seconds, clearer=None, start=100.0, cooling=True):
        clearer = clearer or pirate_tokens.PirateTokenClearer(ship)

        async def run():
            for i in range(int(seconds / STEP)):
                with mock.patch.object(pirate_tokens.time, "monotonic", lambda: start + i * STEP):
                    await clearer.tick(cooling)
                ship.step()
        asyncio.run(run())
        return clearer

    def test_clears_the_nearest_first_and_goes_back(self):
        ship = FakeShip()
        clearer = self.play(ship, 20)
        self.assertEqual(ship.log, ["leave", 1, 0, "wheel"])
        self.assertTrue(ship.wheel)
        self.assertFalse(clearer.busy)

    def test_finishes_one_and_goes_back_once_a_gun_is_ready(self):
        ship = FakeShip()
        clearer = self.play(ship, 3)
        ship.ready = True
        self.play(ship, 10, clearer, start=103, cooling=False)
        self.assertEqual(ship.log, ["leave", 1, "wheel"])

    def test_goes_back_right_after_being_boarded(self):
        ship = FakeShip()
        clearer = self.play(ship, 2)
        ship.boarded, ship.clearing = True, None
        self.play(ship, 40, clearer, start=102, cooling=False)
        self.assertFalse(clearer.busy)
        ship.boarded = False
        with mock.patch.object(pirate_tokens.time, "monotonic", lambda: 142.0):
            clearer.take_wheel()
        self.play(ship, 3, clearer, start=142, cooling=False)
        self.assertTrue(ship.wheel)

    def test_stays_at_the_wheel_without_a_reason_to_leave(self):
        for ship, cooling in ((FakeShip(tokens=()), True), (FakeShip(), False)):
            self.play(ship, 5, cooling=cooling)
            self.assertEqual(ship.log, [])

    def test_leaves_a_token_that_cannot_be_cleared(self):
        ship = FakeShip(tokens=(NEAR,))
        ship.usable = False
        with mock.patch.object(pirate_tokens.logger, "warning") as warning:
            self.play(ship, 60)
        self.assertEqual(ship.log, ["leave", "wheel"])
        self.assertEqual(warning.call_count, 1)

    def test_carries_on_when_the_wheel_cannot_be_left_or_taken(self):
        for name in ("lets_go", "takes_back"):
            ship = FakeShip()
            setattr(ship, name, False)
            with mock.patch.object(pirate_tokens.logger, "warning"):
                clearer = self.play(ship, 40)
            self.assertFalse(clearer.busy, name)

    def test_forgets_about_it_off_the_ship(self):
        ship = FakeShip()
        clearer = self.play(ship, 2)
        self.assertTrue(clearer.busy)
        ship.deck = False
        self.play(ship, 1, clearer, start=102)
        self.assertFalse(clearer.busy)


class DeckTests(unittest.TestCase):
    ME, SHIP = 702, 555

    def setUp(self):
        self.m = Memory()
        self.deck = Deck(self.m, ClassNames(self.m))

    def thing(self, kind, gid, **more):
        address = self.m.of_class(kind)
        return address, mock.Mock(
            behaviors=lambda: [mock.Mock(address=address)], global_id=lambda: gid,
            object_name=lambda: kind, location=lambda: XYZ(gid, 0, 0), **more)

    def test_at_the_wheel(self):
        for station in (0, 9):
            info, ship = self.thing("ShipInfoBehavior", self.SHIP)
            make_tree(self.m, info + 0x74, 0x21, lambda nil: self.user(self.ME, station, self.user(701, 8, nil, nil), nil))
            player = mock.Mock(on_deck=lambda: True, global_id=lambda: self.ME)
            player.parent = lambda: ship
            self.assertEqual(self.deck.at_wheel(player), bool(station))
        player.on_deck = lambda: False
        self.assertFalse(self.deck.at_wheel(player))

    def user(self, gid, station, left, right):
        node = tree_node(self.m, gid, 0x10, 8, 0x21, left, right)
        self.m.write_bytes(node + 0x18, station.to_bytes(8, "little"))
        return node

    def test_only_the_tokens_of_this_ship(self):
        things = []
        for gid, owner in ((1, self.SHIP), (2, 999), (3, self.SHIP)):
            token, thing = self.thing("DamageTokenBehavior", gid)
            self.m.write_bytes(token + 0x38, owner.to_bytes(8, "little"))
            things.append(thing)
        wheel = self.thing("SailingStationBehavior", 4)[1]
        ship = mock.Mock(global_id=lambda: self.SHIP, children=lambda: [things[0], wheel])
        self.assertEqual([t.gid for t in self.deck.tokens(ship, things)], [1, 3])
        self.assertEqual(self.deck.wheel(ship), XYZ(4, 0, 0))


if __name__ == "__main__":
    unittest.main()
