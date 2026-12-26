"""Auto sigil against a small dungeon: a sigil zone "A" and a zone "D" behind it."""
import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.enemies import Pull  # noqa: E402
from piratepacer.quests import GoalType, QuestGoal  # noqa: E402
from piratepacer.utils import XYZ, Orient  # noqa: E402
from src import pirate_questing, pirate_sigil  # noqa: E402

SIGIL, START, ARROW, DOOR = XYZ(5000, 0, 0), XYZ(0, 0, 0), XYZ(0, -9000, 0), XYZ(0, 590, 0)
MOB = 7


def goal(number, kind=GoalType.PERSONA, zone="elsewhere"):
    return QuestGoal(1, number, "", "", kind, zone, False, 0)


class FakeGame:
    title = "p1"

    def __init__(self, quest=goal(1), inside=None):
        self.now = 100.0
        self.zone, self.position = "A", SIGIL
        self.quest, self.inside = quest, inside  # inside: the goal the dungeon gives
        self.menu = self.lost = self.asks = self.asked = False  # asks: before letting the player out
        self.unseen = 0  # times the sigil does not notice the player
        self.enter_at = self.fight_until = None
        self.mobs, self.runs, self.fights, self.log = [], 0, 0, []

    def update(self):
        if self.enter_at is not None and self.now >= self.enter_at:
            self.enter_at, self.zone, self.position = None, "D", START
            self.mobs = [1, 2]
            self.quest = self.inside or self.quest
        if self.fight_until is not None and self.now >= self.fight_until:
            self.fight_until, self.mobs = None, []
            if self.lost:
                self.zone = "hub"
            elif self.inside:
                self.quest = goal(3)

    async def in_world(self): return True
    async def is_freecam(self): return False
    async def zone_name(self): return self.zone
    async def in_combat(self): return self.fight_until is not None
    async def quest_goal(self): return self.quest
    async def quest_position(self): return ARROW
    async def body_position(self): return self.position
    async def orientation(self): return Orient(0, 0, 0.0)
    async def is_on_ship(self): return False
    async def is_adrift(self): return False
    async def is_held(self): return False
    async def is_sigil_starting(self): return self.enter_at is not None
    async def vitals(self): return mock.Mock(health_share=1)
    async def life_fountain(self): return None
    async def can_interact(self): return self.zone == "A" and self.position == SIGIL and not self.unseen
    async def tap_key(self, key, seconds=0.1): pass
    async def asks_to_leave(self): return self.asked

    async def leave_dungeon(self):
        assert not self.mobs, "left before the dungeon was cleared"
        self.asked = False
        self.leave()

    def leave(self):
        self.zone, self.position, self.runs, self.unseen = "A", XYZ(4000, 0, 0), self.runs + 1, 1

    async def dungeon_sigil(self):
        return SIGIL if self.zone == "A" and self.position.distance(SIGIL) < 500 else None

    async def interact(self): self.menu = True

    async def enter_dungeon(self):
        if not self.menu:
            return False
        self.menu, self.enter_at = False, self.now + 10
        return True

    def _mobs(self):
        return [SimpleNamespace(gid=i, name="mob", position=XYZ(0, -2000 * i, 0),
                                location=lambda i=i: self._at(XYZ(0, -2000 * i, 0))) for i in self.mobs]

    async def _at(self, xyz): return xyz
    async def entities_with_templates(self): return [(m, MOB) for m in self._mobs()]
    async def entities_of(self, ids): return self._mobs()

    async def teleport(self, xyz):
        assert self.enter_at is None, "left the sigil during its countdown"
        self.position = xyz
        self.log.append((self.zone, round(xyz.x), round(xyz.y)))
        if xyz != SIGIL and self.zone == "A":
            self.unseen = 0
        if self.zone == "D":
            out = ARROW if self.quest else DOOR
            if self.mobs and any(m.position == xyz for m in self._mobs()):
                self.fight_until, self.fights = self.now + 20, self.fights + 1
            elif xyz.distance(out) < 50:
                if self.asks:
                    self.asked = True
                else:
                    self.leave()


class SigilTests(unittest.TestCase):
    def play(self, game, seconds, thirsty=0):
        async def talk(client): return False

        async def drink():
            nonlocal thirsty
            thirsty -= 1
            return thirsty >= 0
        enemies = SimpleNamespace(pulls={MOB: Pull(350, False)}, template_ids=lambda key: {MOB})
        quester = pirate_questing.PirateQuester(game, talk, enemies)
        farmer = pirate_sigil.PirateSigilFarmer(game, quester, enemies, drink)

        async def run():
            end = game.now + seconds
            while game.now < end:
                game.update()
                await farmer.tick()
                game.now += 0.5
        clock = SimpleNamespace(monotonic=lambda: game.now)
        with mock.patch.object(pirate_questing, "time", clock), mock.patch.object(pirate_sigil, "time", clock):
            asyncio.run(run())
        return farmer

    def test_clears_the_room_and_goes_again(self):
        game = FakeGame()
        self.play(game, 200)
        self.assertGreaterEqual(game.runs, 3)
        self.assertGreaterEqual(game.fights, game.runs)

    def test_follows_a_quest_that_starts_inside(self):
        game = FakeGame(inside=goal(2, GoalType.BOUNTY, "D"))
        self.play(game, 60)
        self.assertGreaterEqual(game.runs, 1)
        self.assertGreaterEqual(game.fights, 1)

    def test_finds_the_way_out_without_a_quest(self):
        game = FakeGame(quest=None)
        self.play(game, 120)
        self.assertGreaterEqual(game.runs, 2)

    def test_says_yes_to_leaving_a_cleared_dungeon(self):
        for quest in (None, goal(1)):
            game = FakeGame(quest=quest)
            game.asks = True
            self.play(game, 150)
            self.assertGreaterEqual(game.runs, 2)

    def test_waits_for_a_potion_before_going_in(self):
        game = FakeGame()
        self.play(game, 20, thirsty=1000)
        self.assertEqual((game.zone, game.enter_at), ("A", None))

    def test_does_nothing_away_from_a_sigil(self):
        game = FakeGame()
        game.position = START
        self.play(game, 30)
        self.assertEqual(game.log, [])

    def test_stays_put_after_a_defeat(self):
        game = FakeGame()
        game.lost = True
        self.play(game, 120)
        self.assertEqual(game.zone, "hub")
        self.assertFalse([step for step in game.log if step[0] == "hub"])


if __name__ == "__main__":
    unittest.main()
