"""Taking companions off bed rest, picking them, and the enemy stats that goes by."""
import asyncio
import os
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", "..", "libs", lib)
                for lib in ("wizwalker", "wizsprinter", "piratepacer")]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer import unit_stats  # noqa: E402
from piratepacer.combat import Unit  # noqa: E402
from piratepacer.crew import CrewMember  # noqa: E402
from piratepacer.ordering import Companion  # noqa: E402
from src import pirate_crew  # noqa: E402

MUSKETEER, SWASHBUCKLER = 656668, 656667
BASE = {"AGILITY": 85, "ACCURACY": 120, "DODGE": 80, "ARMOR": 10, "MAXHP": 2000, "DAMAGE": 200, "MOVERANGE": 8}


class StatsTests(unittest.TestCase):
    CURVES = {"MAXHP": [(1, 100), (11, 200), (21, 1200)], "ARMOR": [(1, 10)]}

    def test_reads_between_the_levels_a_class_gives(self):
        for level, health in ((0, 100), (1, 100), (6, 150), (16, 700), (99, 1200)):
            self.assertEqual(unit_stats.stats(self.CURVES, [], level)["MAXHP"], health)

    def test_applies_a_units_adjustments(self):
        found = unit_stats.stats(self.CURVES, [("MAXHP", "MULTADD", 0.5), ("MAXHP", "MULTADD", 0.25),
                                                ("ARMOR", "MULTIPLY", 0.5), ("ARMOR", "ADD", 4)], 11)
        self.assertEqual(found, {"MAXHP": 350, "ARMOR": 7})

    def test_reads_a_roster(self):
        def number(name, value):
            return struct.pack("<I", 96) + bytes.fromhex(name) + value
        data = b"".join(number("19e6914b", struct.pack("<I", unit)) + number("74668716", struct.pack("<f", share))
                        for unit, share in ((5, 0.25), (6, 0.75)))
        self.assertEqual(unit_stats.read_crew(data), [(5, 0.25), (6, 0.75)])


class FakeGame:
    title = "p1"

    def __init__(self, *members, stubborn=False):
        self.members, self.stubborn = list(members), stubborn
        self.fighting, self.log = False, []

    async def in_world(self): return True
    async def in_combat(self): return self.fighting
    async def zone_name(self): return "A/B"
    async def quest_goal(self): return None

    async def crew(self): return list(self.members)

    async def end_rest(self, companion):
        self.log.append(companion.name)
        if not self.stubborn:
            self.members = [CrewMember(m.companion, m.unit, m.wounds, m.resting and m.companion != companion, m.busy)
                            for m in self.members]

    async def set_companion_order(self, first):
        self.log.append([c.name for c in first])
        self.members.sort(key=lambda m: first.index(m.companion) if m.companion in first else len(first))


def member(name, resting=False, busy=False, class_id=MUSKETEER, **stats):
    stats = {**BASE, **stats}
    companion = Companion(hash(name), 0, name, 0)
    return CrewMember(companion, Unit(gid=0, team=0, alliance=0, health=stats["MAXHP"], position=(0, 0), stats=stats,
                                      class_id=class_id, level=50), int(resting), resting, busy)


class CrewTests(unittest.TestCase):
    def play(self, game, ticks=1, use_wounded=True, pick=False):
        enemies = SimpleNamespace(crew=lambda key, level: [], class_stats=lambda class_id, level: BASE)
        crew = pirate_crew.PirateCrew(game, enemies, SimpleNamespace(zone=lambda path: []))

        async def run():
            for i in range(ticks):
                with mock.patch.object(pirate_crew.time, "monotonic", lambda: 100.0 + 10 * i):
                    await crew.tick(use_wounded, pick)
        asyncio.run(run())
        return game

    def test_frees_only_those_the_next_fight_takes(self):
        game = FakeGame(member("a"), member("b", True), member("c", True), member("d", True))
        self.assertEqual(self.play(game, 3).log, ["b", "c"])

    def test_does_not_cancel_another_task(self):
        game = FakeGame(member("a", busy=True), member("b", True), member("c"), member("d"), member("e", True))
        self.assertEqual(self.play(game).log, ["b"])

    def test_leaves_everything_alone_when_off_or_in_a_fight(self):
        game = FakeGame(member("a", True))
        self.assertEqual(self.play(game, use_wounded=False).log, [])
        game.fighting = True
        self.assertEqual(self.play(game).log, [])

    def test_gives_up_on_one_that_stays_in_bed(self):
        game = FakeGame(member("a", True), member("b"), member("c"), member("d"), stubborn=True)
        self.assertEqual(self.play(game, 8).log, ["a"] * pirate_crew.MAX_TRIES)

    def test_picks_the_strongest_once(self):
        game = FakeGame(member("weak", DAMAGE=80), member("b"), member("c"), member("strong", True, DAMAGE=300))
        self.assertEqual(self.play(game, 3, pick=True).log, [["strong", "b", "c"], "strong"])

    def test_picks_among_the_rested_when_the_wounded_stay_in_bed(self):
        game = FakeGame(member("weak", DAMAGE=80), member("b"), member("c"), member("strong", True, DAMAGE=300))
        self.assertEqual(self.play(game, use_wounded=False, pick=True).log, [])

    def test_the_rating_depends_on_the_enemy(self):
        def foe(**stats):
            return [(Unit(gid=0, team=1, alliance=1, health=2000, position=(0, 0), class_id=SWASHBUCKLER,
                          stats={**BASE, **stats}), 1.0)]
        accurate, strong = member("a", ACCURACY=170).unit, member("b", DAMAGE=235).unit
        self.assertGreater(pirate_crew.rating(accurate, foe(DODGE=170)), pirate_crew.rating(strong, foe(DODGE=170)))
        self.assertGreater(pirate_crew.rating(strong, foe(ARMOR=100, DODGE=40)),
                           pirate_crew.rating(accurate, foe(ARMOR=100, DODGE=40)))

    def test_a_sturdy_companion_beats_a_frail_one_that_hits_harder(self):
        # Three frail ones lasted four turns against Stingtails, although they did the most damage.
        frail, sturdy = member("a", MAXHP=1000, DAMAGE=235).unit, member("b", MAXHP=1340, DAMAGE=200).unit
        tough, weak = ([(Unit(gid=0, team=1, alliance=1, health=h, position=(0, 0), class_id=SWASHBUCKLER,
                              stats={**BASE, "MAXHP": h}), 1.0)] for h in (1500, 300))
        self.assertGreater(pirate_crew.rating(sturdy, tough), pirate_crew.rating(frail, tough))
        self.assertGreater(pirate_crew.rating(frail, weak), pirate_crew.rating(sturdy, weak))

    def test_a_talent_that_is_no_reaction_does_not_count_as_one(self):
        foes = [(Unit(gid=0, team=1, alliance=1, health=2000, position=(0, 0), class_id=SWASHBUCKLER, stats=BASE), 1.0)]
        plain, obstinate = member("a").unit, member("b").unit
        obstinate.talents = [(1712533, 1)]
        self.assertEqual(pirate_crew.rating(plain, foes), pirate_crew.rating(obstinate, foes))


if __name__ == "__main__":
    unittest.main()
