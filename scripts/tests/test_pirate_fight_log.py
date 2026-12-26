"""Recording fights, and the report made from that."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", "..", "libs", lib)
                for lib in ("wizwalker", "wizsprinter", "piratepacer")]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.combat import PLAN_STAGE, Ability, Battle, Objective, Unit  # noqa: E402
from piratepacer.combat_data import BASIC_ATTACKS  # noqa: E402
from scripts.pirate_fight_log import FightLog  # noqa: E402
from scripts.pirate_fight_report import blows, read, report  # noqa: E402
from wizwalker.extensions.wizsprinter.pirate_combat.tactics import Option  # noqa: E402

ME, FOE = 11, 22
STATS = {"ACCURACY": 200, "DODGE": 50, "DAMAGE": 200, "MAXHP": 1000}


class FakeClient:
    title, playstyle = "p1", None
    health, left = {ME: 700, FOE: 0}, 700

    async def quest_goal(self): return SimpleNamespace(enemy="Key_1")
    async def zone_name(self): return "A/B"
    async def powers(self): return [SimpleNamespace(template_id=7)]
    async def vitals(self): return SimpleNamespace(health=self.left)


def battle(turn, stage=PLAN_STAGE, state=1, foe=900):
    units = {ME: Unit(ME, 1, 0, 800, (0, 0), ME, dict(STATS)), FOE: Unit(FOE, 2, 1, foe, (1, 1), 0, dict(STATS))}
    return Battle(0, 0, state, stage, turn, ME, units if stage == PLAN_STAGE else {}, [], [])


def seen(client, turn, results=None, reached=False):
    """What a look at the fight gives while a turn plays out."""
    return SimpleNamespace(state=1, stage=PLAN_STAGE + 1, turn=turn, planning=False, health=client.health,
                           results=results or {}, reached=reached)


def hit(who, whom, damage, left):
    return "hit", who, whom, 656520, damage, 0, 2, 2, 16, 0, left


class FightLogTests(unittest.TestCase):
    def record(self, client, after=None, results=((), ()), reached=False):
        async def run(log):
            for turn, foe in ((1, 900), (2, 600)):
                now = battle(turn, foe=foe)
                await log.turn(now)
                attack = Ability(0, 0, 0, BASIC_ATTACKS["ranged"])
                log.order(now, ME, Option("use", 5.0, attack, now.units[FOE], affected=[now.units[FOE]]), [])
                await log.ordered(now)
                for look in results[turn - 1] or ({},):
                    await log.follow(seen(client, turn, look, reached))
            await log.follow(after)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "new", "fights.jsonl")
            asyncio.run(run(FightLog(client, path)))
            return read(path)

    def test_a_won_fight(self):
        fight, = self.record(FakeClient())
        self.assertEqual(fight["start"]["enemy"], "Key_1")
        self.assertEqual((fight["end"]["result"], fight["end"]["turns"]), ("won", 2))
        self.assertEqual([len(turn["new"]) for turn in fight["turns"]], [2, 0])
        self.assertEqual(fight["end"]["health"], {"0": 700, "1": 0})
        text = "\n".join(report([fight]))
        self.assertIn("1 fights: 1 won", text)
        self.assertRegex(text, r"Ranged Attack +2 +\d+ +450\b")

    def test_units_are_kept_when_a_turn_has_to_be_ordered_again(self):
        async def run(log):
            await log.turn(battle(1))  # the turn moved on before the orders were given
            await log.turn(battle(2))
            await log.ordered(battle(2))
            await log.turn(battle(3))
            await log.ordered(battle(3))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "fights.jsonl")
            asyncio.run(run(FightLog(FakeClient(), path)))
            with open(path) as f:
                turns = [e for e in map(json.loads, f) if e["event"] == "turn"]
        self.assertEqual([len(t["new"]) for t in turns], [2, 0])

    def test_a_lost_fight(self):
        client = FakeClient()
        client.health, client.left = {ME: 0, FOE: 500}, 0
        self.assertEqual(self.record(client)[0]["end"]["result"], "lost")

    def test_a_pet_that_is_left_does_not_save_a_lost_fight(self):
        client, make = FakeClient(), battle
        client.health = {ME: 0, FOE: 500, 33: 31}

        def with_pet(*args, **kwargs):
            now = make(*args, **kwargs)
            if now.units:
                now.units[33] = Unit(33, 3, 0, 31, (2, 2), 0, dict(STATS))
            return now
        with patch.dict(globals(), battle=with_pet):
            self.assertEqual(self.record(client)[0]["end"]["result"], "lost")

    def test_the_objective_decides_when_enemies_are_left(self):
        make = battle

        def with_objective(*args, **kwargs):
            now = make(*args, **kwargs)
            if now.units:
                now.units[FOE].template = 77
                now.units[44] = Unit(44, 4, 1, 800, (3, 3), 0, dict(STATS))
            now.objectives = objectives
            return now
        for objectives, foe, result in (([Objective("KillUnit", "Kill Main Head", (77,))], 0, "won"),
                                        ([Objective("KillUnit", "Kill Main Head", (77,))], 300, "unknown"),
                                        ([Objective("Survive", "")], 300, "won"),
                                        ([], 0, "unknown")):
            client = FakeClient()
            client.health = {ME: 700, FOE: foe, 44: 800}
            with patch.dict(globals(), battle=with_objective):
                self.assertEqual(self.record(client)[0]["end"]["result"], result)

    def test_a_fight_is_won_when_all_objectives_are_reached(self):
        client = FakeClient()
        client.health = {ME: 700, FOE: 300}
        self.assertEqual(self.record(client)[0]["end"]["result"], "unknown")
        self.assertEqual(self.record(client, reached=True)[0]["end"]["result"], "won")

    def test_a_fight_is_won_by_its_objective_though_the_player_fell(self):
        client, make = FakeClient(), battle
        client.health, client.left = {ME: 0, FOE: 0, 33: 90, 44: 800}, 0

        def with_crew(*args, **kwargs):
            now = make(*args, **kwargs)
            if now.units:
                now.units[FOE].template = 77
                now.units[33] = Unit(33, 1, 0, 90, (2, 2), ME, dict(STATS))
                now.units[44] = Unit(44, 2, 1, 800, (3, 3), 0, dict(STATS))
            now.objectives = [Objective("KillUnit", "", (77,))]
            return now
        with patch.dict(globals(), battle=with_crew):
            self.assertEqual(self.record(client)[0]["end"]["result"], "won")

    def test_what_everybody_did_is_recorded_once(self):
        first, second = hit(FOE, ME, 42, 758), hit(FOE, ME, 58, 700)
        fight, = self.record(FakeClient(), results=(
            ({0x10: ("ability", FOE, 656520), 0x20: first}, {0x20: first}, {0x20: second}), ({0x20: hit(ME, FOE, 600, 0)},)))
        self.assertEqual([entry["turn"] for entry in fight["blows"]], [1, 2])
        self.assertEqual(fight["blows"][0]["blows"], [
            ["ability", 1, 656520], ["hit", 1, 0, 656520, 42, 0, 2, 2, 16, 0, 758],
            ["hit", 1, 0, 656520, 58, 0, 2, 2, 16, 0, 700]])
        self.assertIn("2x2 50", "\n".join(blows([fight])))

    def test_the_last_blow_decides_when_the_fight_is_gone_before_it_lands(self):
        client = FakeClient()
        client.health = {ME: 700, FOE: 300}
        fight, = self.record(client, results=((), ({0x20: hit(ME, FOE, 300, 0)},)))
        self.assertEqual(fight["end"]["result"], "won")

    def test_healing_and_poison_are_recorded_and_poison_can_end_a_fight(self):
        client = FakeClient()
        client.health = {ME: 700, FOE: 300}
        fight, = self.record(client, results=(
            ({0x10: ("heal", ME, ME, 5, 90, 700)},), ({0x20: ("pulse", FOE, 26, 0)},)))
        self.assertEqual([entry["blows"] for entry in fight["blows"]], [[["heal", 0, 0, 5, 90, 700]], [["pulse", 1, 26, 0]]])
        self.assertEqual(fight["end"]["result"], "won")

    def test_the_next_fight_is_another(self):
        self.assertEqual(self.record(FakeClient(), battle(1, state=2))[0]["end"]["turns"], 2)

    def test_trouble_does_not_reach_the_fight(self):
        client = FakeClient()
        client.quest_goal = None
        with self.assertRaises(FileNotFoundError):
            self.record(client)


if __name__ == "__main__":
    unittest.main()
