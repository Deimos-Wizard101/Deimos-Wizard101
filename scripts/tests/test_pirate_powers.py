"""Ordering the powers for the next fight."""
import asyncio
import os
import sys
import unittest
from unittest import mock

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", "..", "libs", lib)
                for lib in ("wizwalker", "wizsprinter", "piratepacer")]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.combat import Unit  # noqa: E402
from piratepacer.ordering import Power  # noqa: E402
from src import pirate_powers  # noqa: E402
from src.pirate_powers import chance, line_up, values  # noqa: E402

INFERNO, BONFIRE, STORM, ROUSE, BEAR_TRAP = 490778, 490777, 732072, 426080, 569310
STATS = {"AGILITY": 110, "WILL": 50, "ACCURACY": 140, "DODGE": 80, "MAXHP": 2500, "DAMAGE": 200,
         "ATTACKRANGE": 4, "MOVERANGE": 8, "SPELL_POWER": 200}


def unit(**stats):
    stats = {**STATS, **stats}
    return Unit(gid=0, team=0, alliance=0, health=stats["MAXHP"], position=(0, 0), stats=stats, class_id=656668, level=60)


class FakeGame:
    title = "p1"

    def __init__(self, *powers):
        self.order, self.fighting, self.log = [Power(p, str(p), i) for i, p in enumerate(powers)], False, []

    async def in_world(self): return True
    async def in_combat(self): return self.fighting
    async def powers(self): return list(self.order)
    async def player_unit(self): return unit()
    async def crew(self): return []

    async def set_power_order(self, wanted):
        self.order = list(wanted)
        self.log.append([p.template_id for p in wanted])


class PowerTests(unittest.TestCase):
    def play(self, game, ticks=1):
        crew = mock.Mock(foes=mock.AsyncMock(return_value=[(unit(), 1.0)]))
        powers = pirate_powers.PiratePowers(game, crew)

        async def run():
            for i in range(ticks):
                with mock.patch.object(pirate_powers.time, "monotonic", lambda: 100.0 + 10 * i):
                    await powers.tick()
        asyncio.run(run())
        return game

    def test_puts_the_strongest_first_and_once(self):
        game = self.play(FakeGame(*[BEAR_TRAP] * 16, STORM, INFERNO, BONFIRE), 3)
        self.assertEqual(game.log, [[INFERNO, BONFIRE, STORM, *[BEAR_TRAP] * 16]])

    def test_leaves_a_list_alone_that_is_dealt_whole(self):
        self.assertEqual(self.play(FakeGame(BEAR_TRAP, STORM, INFERNO, BONFIRE)).log, [])

    def test_changes_nothing_during_a_fight(self):
        game = FakeGame(BEAR_TRAP, INFERNO)
        game.fighting = True
        self.assertEqual(self.play(game).log, [])

    def test_healing_is_worth_something_and_depends_on_nobody_being_hurt_now(self):
        found = values(unit(), [unit()], [(unit(), 1.0)], [ROUSE, BEAR_TRAP])
        self.assertGreater(found[ROUSE], 0)
        self.assertEqual(found[BEAR_TRAP], 0)

    def test_lines_up_enemies_by_their_shares(self):
        self.assertEqual("".join(line_up([("a", 0.75), ("b", 0.25)])).count("a"), 3)
        self.assertEqual(line_up([("a", 1.0)]), ["a"] * 4)

    def test_the_first_slots_are_the_likeliest(self):
        for slots in (5, 12, 15, 16, 31):
            found = [chance(slot, slots) for slot in range(slots)]
            self.assertEqual(found, sorted(found, reverse=True))
        self.assertGreater(chance(9, 10), 0.9)
        self.assertEqual(chance(25, 31), 0)


if __name__ == "__main__":
    unittest.main()
