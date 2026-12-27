"""Reading the boards of fights, and what their size means for picking companions."""
import asyncio
import os
import struct
import sys
import unittest
from types import SimpleNamespace

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", "..", "libs", lib)
                for lib in ("wizwalker", "wizsprinter", "piratepacer")]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from piratepacer.boards import LOCATION, read_boards  # noqa: E402
from piratepacer.combat import Unit  # noqa: E402
from piratepacer.quests import GoalType, QuestGoal  # noqa: E402
from piratepacer.utils import XYZ  # noqa: E402
from src import pirate_crew  # noqa: E402
from src.pirate_crew import PirateCrew, rating, risk  # noqa: E402

MUSKETEER, SWASHBUCKLER = 656668, 656667
STATS = {"AGILITY": 85, "ACCURACY": 120, "DODGE": 80, "ARMOR": 10, "MAXHP": 3000, "DAMAGE": 200, "MOVERANGE": 8}


def serialized(width, height, x=0.0, hole=None, tags=("TEAM_1", "TEAM_0")):
    data = LOCATION + struct.pack("<3f", x, 0, 0) + b"Battle Board"
    for column in range(width):
        for row in range(height):
            tag = tags[0] if row == 0 else tags[1] if row == height - 1 else ""
            tag += "AVATAR_SPAWN" if row == 0 else ""
            walk = "MF_INVALID" if (column, row) == hole else "MF_INVALID|MF_WALK"
            data += b"\x4d\xf0\x99\xc9" + struct.pack("<II", column, row) + tag.encode() + walk.encode()
    return data


def unit(health, class_id=MUSKETEER, **stats):
    return Unit(gid=0, team=0, alliance=0, health=health, position=(0, 0), stats={**STATS, "MAXHP": health, **stats},
                class_id=class_id, level=60)


TIGHT, WIDE = read_boards(serialized(4, 4)) + read_boards(serialized(6, 11))
FOES = [(unit(3000, SWASHBUCKLER), 1.0)]


class BoardTests(unittest.TestCase):
    def test_reads_each_board(self):
        one, two = read_boards(serialized(3, 5, hole=(1, 2)) + serialized(2, 9, x=50.0))
        self.assertEqual((len(one.walkable), len(two.walkable)), (14, 18))
        self.assertEqual(set(one.ours), {(0, 0), (1, 0), (2, 0)})
        self.assertEqual((one.gap, two.gap), (4, 8))
        self.assertEqual(two.position.x, 50.0)

    def test_boarding_puts_the_decks_side_by_side(self):
        deck, = read_boards(serialized(3, 5, tags=("", "FLOCK_1")))
        both = deck.beside(deck)
        self.assertEqual((len(both.walkable), both.gap), (30, 5))

    def test_health_and_little_room_decide_who_falls(self):
        self.assertGreater(risk(unit(1500), FOES, WIDE), 1.5 * risk(unit(2000), FOES, WIDE))
        self.assertGreater(risk(unit(2000), FOES, TIGHT), risk(unit(2000), FOES, WIDE))

    def test_a_wounded_fighter_is_worth_less_in_close_quarters(self):
        wounded, sturdy = unit(1700, DAMAGE=300), unit(2400)
        self.assertGreater(rating(wounded, FOES, WIDE), rating(sturdy, FOES, WIDE))
        self.assertLess(rating(wounded, FOES, TIGHT), rating(sturdy, FOES, TIGHT))


class ExpectedBoardTests(unittest.TestCase):
    def board(self, goal_zone, zones, ships=(), kind=GoalType.BOUNTY):
        async def returns(value): return value
        goal = QuestGoal(1, 1, "", "", kind, goal_zone, False, 0, "key")
        client = SimpleNamespace(quest_goal=lambda: returns(goal), zone_name=lambda: returns("A/Here"),
                                 quest_position=lambda: returns(XYZ(90, 0, 0)), own_ship_template=lambda: returns(1))
        enemies = SimpleNamespace(deck={1: TIGHT, 2: TIGHT}.get, template_ids=lambda key: ships)
        return asyncio.run(PirateCrew(client, enemies, SimpleNamespace(zone=lambda z: zones.get(z, []))).board())

    def test_takes_the_one_the_quest_leads_to(self):
        boards = read_boards(serialized(4, 4, x=0) + serialized(4, 9, x=100))
        self.assertEqual(self.board("A/Here", {"A/Here": boards}).position.x, 100)

    def test_flocks_fight_on_our_deck_and_crews_on_both(self):
        self.assertEqual(self.board("A/Skyways/B", {}), TIGHT)
        self.assertEqual(self.board("A/Skyways/B", {}, ships=(9, 2)), TIGHT.beside(TIGHT))

    def test_knows_when_it_does_not_know(self):
        self.assertIsNone(self.board("A/House", {}))
        self.assertGreater(rating(unit(2000), FOES, None), 0)


if __name__ == "__main__":
    unittest.main()
