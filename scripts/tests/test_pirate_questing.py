"""Pirate101 auto questing: the decisions, and the quest and ship memory behind them."""
import asyncio
import os
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "libs", "piratepacer"), os.path.dirname(__file__)]

from piratepacer.memory import PirateMemoryError  # noqa: E402
from piratepacer.objects import ClassNames, ClientObject  # noqa: E402
from piratepacer.quests import GoalType, QuestGoal, QuestReader  # noqa: E402
from piratepacer.enemies import Pull  # noqa: E402
from piratepacer.windlanes import Windlane  # noqa: E402
from piratepacer.ships import ShipCombat, ShipFight, _use_code  # noqa: E402
from piratepacer.utils import XYZ  # noqa: E402
from src import pirate_questing  # noqa: E402
from test_pirate_world import Memory  # noqa: E402

HERE, THERE, FAR = XYZ(0, 0, 0), XYZ(1000, 0, 0), XYZ(9000, 0, 0)


class Mob:
    def __init__(self, gid, x):
        self.gid, self.position, self.name = gid, XYZ(x, 0, 0), f"mob {gid}"

    async def location(self):
        return self.position


class FakeClient:
    title = "p1"

    def __init__(self, kind=GoalType.PERSONA):
        self.goal = QuestGoal(1, 1, "", "", kind, "", False, 0)
        self.position, self.arrow, self.zone = HERE, THERE, "A"
        self.fighting = self.talking = self.reachable = self.sailing = self.freecam = False
        self.fight, self.mobs, self.log = None, [], []
        self.hp, self.fountain, self.held = 100, None, False
        self.starting = self.sigil = self.menu = self.asked = False
        self.keys_work, self.things, self.group = True, [], []
        self.hull, self.hull_change, self.enemy_hull = 1000, 0, 1.0
        self.ship, self.deck, self.own = "here", False, True
        self.shop, self.topics, self.aboard = False, [], False
        self.lanes, self.stopped = [], 0

    async def in_world(self): return True
    async def is_freecam(self): return self.freecam
    async def zone_name(self): return self.zone
    async def in_combat(self): return self.fighting
    async def quest_goal(self): return self.goal
    async def quest_position(self): return self.arrow
    async def body_position(self): return self.position
    async def can_interact(self): return self.reachable
    async def is_shop_prompt(self, target): return self.shop
    async def vitals(self):
        self.hull = min(1000, self.hull + self.hull_change)
        return mock.Mock(health_share=self.hp / 100, ship_share=self.hull / 1000, ship_health=self.hull,
                         max_ship_health=1000 if self.sailing else 0)

    async def hull_share(self, ship): return self.enemy_hull
    async def windlanes(self): return self.lanes
    async def stop_ship(self): self.stopped += 1

    async def go_home(self):
        self.log.append(("home",))

    async def prompt_owners(self):
        return {mob.gid for mob in self.group if mob.position.distance(self.position) < 50}

    async def is_ship_missing(self, position): return self.ship != "here"

    async def fetch_ship(self):
        self.log.append(("ship", self.ship))
        self.ship, was = {"elsewhere": "bottled", "bottled": "here"}[self.ship], self.ship
        return was == "bottled"

    async def life_fountain(self): return self.fountain
    async def is_on_ship(self): return self.sailing
    async def is_adrift(self): return self.deck
    async def is_on_deck(self): return self.aboard
    async def is_on_own_ship(self): return self.own
    async def is_held(self): return self.held
    async def is_sigil_starting(self): return self.starting
    async def ship_fight(self): return self.fight
    async def at_wheel(self): return self.sailing
    async def deck_tokens(self): return []
    async def entities_of(self, template_ids): return self.mobs
    async def entities(self): return self.things
    async def entities_with_templates(self): return [(mob, 77) for mob in (self.mobs or []) + self.group]

    async def teleport(self, xyz):
        self.position = xyz
        self.log.append(("teleport", xyz.x))

    async def interact(self):
        self.log.append(("interact",))
        self.menu = self.sigil

    async def enter_dungeon(self):
        entered, self.menu = self.menu, False
        if entered:
            self.log.append(("enter",))
        return entered

    async def pick_quest(self, quest_id):
        picked, self.topics = quest_id in self.topics, []
        if picked:
            self.log.append(("topic", quest_id))
        return picked

    async def asks_to_leave(self): return self.asked

    async def leave_dungeon(self):
        self.asked = False
        self.log.append(("leave",))

    async def tap_key(self, key, seconds=0.1):
        self.log.append(("key", key))
        if self.keys_work:
            self.position = XYZ(self.position.x + 30, 0, 0)

    async def use_ship_power(self, fight, power):
        self.log.append(("power", power))
        return True

    async def next_ship_target(self, fight):
        self.log.append(("target",))


class QuesterTests(unittest.TestCase):
    def test_sails_up_again_when_no_prompt_shows_or_it_does_nothing(self):
        aside = [("teleport", THERE.x + pirate_questing.SHIP_BACK), ("teleport", THERE.x)]
        client = FakeClient()
        client.sailing = True
        self.play(client, 12)
        self.assertEqual(client.log[:3], [("teleport", THERE.x)] + aside)
        client = FakeClient()
        client.sailing = client.reachable = True
        self.play(client, 40)
        self.assertEqual(client.log[1:7], [("interact",)] * pirate_questing.PRESSES + aside)

    def test_goes_to_another_one_when_somebody_took_it(self):
        for sailing in (True, False):
            client = FakeClient(GoalType.USAGE)
            client.sailing, client.reachable = sailing, True
            client.group = [Mob(1, THERE.x), Mob(2, 90000), Mob(3, 50000)]
            quester = self.play(client, 5)
            self.assertIn(("interact",), client.log)
            client.reachable, client.group, client.log = False, client.group[1:], []
            self.play(client, 8, quester, start=105)
            self.assertEqual(client.log[0], ("teleport", 50000))

    def test_another_one_can_have_its_own_template(self):
        client = FakeClient(GoalType.USAGE)
        client.group = [Mob(1, THERE.x), Mob(2, 90000), Mob(3, 50000)]
        for mob, name in zip(client.group, ("CR_IndianGrave_04", "CR_IndianGrave_01", "CR_Cactus_01")):
            mob.name = name
        client.entities_with_templates = lambda: asyncio.sleep(0, [(mob, 70 + mob.gid) for mob in client.group])
        self.play(client, 20)
        self.assertIn(("teleport", 90000), client.log)
        self.assertNotIn(("teleport", 50000), client.log)

    def test_goes_to_another_one_when_this_one_is_used_up(self):
        client = FakeClient(GoalType.USAGE)
        client.group = [Mob(1, THERE.x), Mob(2, 90000), Mob(3, 50000)]
        self.play(client, 20)
        self.assertIn(("teleport", 50000), client.log)
        client = FakeClient(GoalType.PERSONA)
        client.group = [Mob(1, THERE.x), Mob(3, 50000)]
        self.play(client, 20)
        self.assertNotIn(("teleport", 50000), client.log)

    def test_looks_for_more_when_all_it_can_see_are_used_up(self):
        client = FakeClient(GoalType.USAGE)
        client.group = [Mob(1, THERE.x), Mob(2, 3000)]
        rock, far = Mob(3, 9000), Mob(4, 12000)
        rock.name = "Rock"
        client.things = [rock]

        async def loaded():
            near = client.position.distance(far.position) < 5000
            return [(mob, 77) for mob in client.group + [rock] + [far] * near]
        client.entities_with_templates = loaded
        self.play(client, 60)
        self.assertIn(("teleport", 9000), client.log)
        self.assertIn(("teleport", 12000), client.log)

    def test_stays_put_while_the_game_holds_the_player(self):
        client = FakeClient()
        client.held = True
        quester = self.play(client, 10)
        self.assertEqual(client.log, [])
        client.held = False
        self.play(client, 3, quester, start=110)
        self.assertEqual(client.log[0], ("teleport", THERE.x))

    def test_comes_at_an_enemy_from_a_distance_again(self):
        client = FakeClient(GoalType.BOUNTY)
        client.mobs = [Mob(1, 5000)]
        self.play(client, 11)
        self.assertEqual(client.log, [("teleport", 5000), ("teleport", HERE.x), ("teleport", 5000)])

    def test_moves_without_the_keyboard_when_that_does_nothing(self):
        client = FakeClient(GoalType.BOUNTY)
        client.keys_work = False
        self.play(client, 12)
        self.assertEqual(client.log[:4], [("teleport", THERE.x), ("key", "W"), ("teleport", HERE.x),
                                          ("teleport", THERE.x)])

    def test_moves_without_the_keyboard_from_where_it_was_turned_on(self):
        client = FakeClient(GoalType.BOUNTY)
        client.keys_work, client.position = False, THERE
        self.play(client, 12)
        aside = ("teleport", THERE.x + pirate_questing.ASIDE)
        self.assertEqual(client.log[:3], [("key", "W"), aside, ("teleport", THERE.x)])

    def test_tries_the_enemies_next_to_one_that_does_not_fight(self):
        client = FakeClient(GoalType.BOUNTY)
        client.mobs, client.group = [Mob(1, 5000)], [Mob(2, 5600), Mob(3, 9000)]
        self.play(client, 12)
        self.assertEqual([e[1] for e in client.log][:2], [5000, 5600])
        self.assertNotIn(("teleport", 9000), client.log)

    def test_looks_for_enemies_that_are_not_where_the_arrow_leads(self):
        client = FakeClient(GoalType.BOUNTY)
        client.things = [Mob(i, x) for i, x in enumerate((1200, 9000, 4000, 4500))]
        client.things[3].name = "CinematicCamera"
        quester = self.play(client, 22)
        moves = [e[1] for e in client.log if e[0] == "teleport"]
        self.assertEqual(moves[:4], [THERE.x, THERE.x, 4000, 9000])
        client.mobs = [Mob(9, 7000)]
        client.log.clear()
        self.play(client, 3, quester, start=200)
        self.assertEqual(client.log[0], ("teleport", 7000))

    def test_walks_into_places_and_looks_closer_each_round(self):
        # Bert Finny only appears to somebody walking up to him.
        client = FakeClient(GoalType.BOUNTY)
        client.things = [Mob(0, THERE.x + 2000), Mob(1, THERE.x + 2900)]
        quester = self.play(client, 22)
        first = [e[1] for e in client.log if e[0] == "teleport"]
        self.assertIn(THERE.x + 2000, first)
        self.assertNotIn(THERE.x + 2900, first)
        self.assertEqual(client.log[client.log.index(("teleport", THERE.x + 2000)) + 1], ("key", "W"))
        self.play(client, 40, quester, start=200)
        self.assertIn(("teleport", THERE.x + 2900), client.log)

    def test_comes_back_to_a_prompt_that_does_nothing(self):
        client = FakeClient()
        client.reachable = True
        self.play(client, 26)
        presses = [("interact",)] * pirate_questing.PRESSES
        self.assertEqual(client.log[:7], [("teleport", THERE.x), *presses, ("teleport", HERE.x), ("teleport", THERE.x)])

    def test_steps_away_from_somebody_else_in_reach(self):
        client = FakeClient()
        client.position, client.reachable = THERE, True
        person = mock.Mock(gid=1, position=THERE)
        other = mock.Mock(gid=2, position=XYZ(THERE.x - 300, THERE.y, THERE.z))
        client.things = [person, other]

        async def prompt_owners():
            return {e.gid for e in client.things if e.position.distance(client.position) < 330}
        client.prompt_owners = prompt_owners
        self.play(client, 5)
        self.assertEqual(client.log[:2], [("teleport", THERE.x + pirate_questing.APART), ("interact",)])

    def test_leaves_a_dungeon_only_for_a_goal_elsewhere(self):
        for zone, left in (("B", True), ("A", False), ("", False)):
            client = FakeClient()
            client.goal, client.asked = QuestGoal(1, 1, "", "", GoalType.PERSONA, zone, False, 0), True
            self.play(client, 6)
            self.assertEqual(("leave",) in client.log, left, zone)

    def test_does_not_leave_a_conversation_that_is_just_ending(self):
        client = FakeClient()
        quester = self.play(client, 3)
        client.goal, client.arrow = QuestGoal(1, 2, "", "", GoalType.PERSONA, "", False, 0), FAR
        self.play(client, 1, quester, start=103)
        self.assertEqual(client.log, [])
        self.play(client, 4, quester, start=104)
        self.assertEqual(client.log[0], ("teleport", FAR.x))

    def test_enters_a_dungeon_and_waits_for_it(self):
        client = FakeClient()
        client.reachable = client.sigil = True
        self.play(client, 12)
        self.assertEqual(client.log, [("teleport", THERE.x), ("interact",), ("enter",)])

    def test_enters_through_a_menu_that_is_already_open(self):
        client = FakeClient()
        client.position, client.reachable, client.menu = THERE, True, True
        self.play(client, 5)
        self.assertEqual(client.log, [("enter",)])

    def test_waits_for_a_sigil_without_a_menu(self):
        client = FakeClient()
        client.position, client.reachable = THERE, True
        quester = self.play(client, 3)
        client.starting = True
        self.play(client, 10, quester, start=103)
        self.assertEqual(client.log, [])

    def lose(self, client):
        """Fight, then wake up somewhere else."""
        quester = self.play(client, 5)
        client.fighting = True
        self.play(client, 3, quester, start=105)
        client.fighting, client.zone, client.hp = False, "hub", 1
        client.fountain, client.reachable = Mob(9, 7000), True
        return quester

    def test_heals_at_the_fountain_after_a_defeat(self):
        client = FakeClient()
        quester = self.lose(client)
        self.play(client, 5, quester, start=108)
        self.assertEqual(client.log[:2], [("teleport", 7000), ("interact",)])
        client.hp = 100
        client.reachable = False
        self.play(client, 3, quester, start=113)
        self.assertEqual(client.log[0], ("teleport", THERE.x))

    def test_gives_up_on_a_fountain_that_does_not_heal(self):
        client = FakeClient()
        quester = self.lose(client)
        client.reachable = False
        self.play(client, 20, quester, start=108)
        self.assertIn(("teleport", THERE.x), client.log)

    def test_a_won_fight_needs_a_fountain_only_when_it_hurt(self):
        for hp in (90, 40):
            client = FakeClient()
            client.fountain = Mob(9, 7000)
            quester = self.play(client, 5)
            client.fighting = True
            self.play(client, 3, quester, start=105)
            client.fighting, client.hp = False, hp
            self.play(client, 10, quester, start=108)
            self.assertEqual(("teleport", 7000) in client.log, hp < 75)

    def test_heals_when_it_was_turned_on_hurt_and_only_tries_once(self):
        client = FakeClient()
        client.fountain, client.hp = Mob(9, 7000), 30
        self.play(client, 60)
        self.assertEqual(client.log[0], ("teleport", 7000))
        self.assertEqual(client.log.count(("teleport", 7000)), 1)

    def play(self, client, seconds, quester=None, start=100.0):
        async def talk(pc):
            return pc.talking

        quester = quester or pirate_questing.PirateQuester(
            client, talk, mock.Mock(pulls={77: None},
                                      template_ids=lambda key: None if client.mobs is None else {1}))

        async def run():
            for step in range(int(seconds * 2)):
                with mock.patch.object(pirate_questing.time, "monotonic", lambda: start + step / 2):
                    await quester.tick()
        client.log.clear()
        asyncio.run(run())
        return quester

    def test_hunts_who_the_arrow_points_at_when_the_goal_names_nobody_known(self):
        # "The Persistent Valvida Brothers", whom no enemy is called.
        client = FakeClient(GoalType.BOUNTY)
        client.mobs, client.group = None, [Mob(7, 5000), Mob(8, 1000)]
        self.play(client, 10)
        # Being on top of him starts nothing, so it leaves and comes back.
        self.assertEqual(client.log[:3], [("teleport", 1000), ("teleport", 0), ("teleport", 1000)])
        self.assertNotIn(("teleport", 5000), client.log)

    def test_goes_to_the_arrow_and_presses_the_key(self):
        client = FakeClient()
        client.reachable = True
        self.play(client, 10)
        # Tried again only after a pause, with no second teleport.
        self.assertEqual(client.log, [("teleport", 1000), ("interact",), ("interact",)])

    def test_goes_to_the_companion_the_goal_names_when_the_arrow_is_gone(self):
        client = FakeClient()
        client.goal, client.arrow = QuestGoal(1, 1, "", "", GoalType.PERSONA, "", False, 5), HERE
        client.reachable = True
        client.things = [SimpleNamespace(gid=4, position=THERE), SimpleNamespace(gid=5, position=FAR)]
        self.play(client, 10)
        self.assertEqual(client.log, [("teleport", 9000), ("interact",), ("interact",)])

    def test_goes_to_skull_island_for_any_tavern_cellar(self):
        client = FakeClient()
        client.goal, client.sailing = QuestGoal(1, 1, "", "", GoalType.PERSONA, "", False, 5), True
        self.play(client, 10)
        self.assertEqual(set(client.log), {("home",)})
        self.assertLess(len(client.log), 5)

    def test_picks_its_quest_when_somebody_has_several(self):
        client = FakeClient()
        client.reachable, client.topics = True, [7, 1]
        self.play(client, 4)
        self.assertEqual(client.log, [("teleport", 1000), ("topic", 1)])

    def test_goes_home_when_stuck_between_ship_and_dock(self):
        client = FakeClient()
        client.aboard = True
        self.play(client, 40)
        self.assertNotIn(("home",), client.log)
        self.play(client, 60)
        self.assertIn(("home",), client.log)

    def test_does_not_open_a_shop_on_the_way(self):
        client = FakeClient()
        client.reachable = client.shop = True
        self.play(client, 20)
        self.assertNotIn(("interact",), client.log)

    def test_a_drifting_ship_still_gets_to_press_the_key(self):
        client = FakeClient()
        client.sailing = client.reachable = True
        quester = self.play(client, 3)
        client.position = XYZ(1200, 0, 0)
        self.play(client, 4, quester, start=103)
        self.assertEqual(client.log, [("interact",)])
        client.reachable = False
        self.play(client, 1, quester, start=107)
        self.assertEqual(client.log, [("teleport", 1000)])

    def test_the_next_item_is_a_new_target(self):
        client = FakeClient(GoalType.SCAVENGE)
        client.reachable = True
        quester = self.play(client, 5)
        client.arrow = XYZ(1100, 0, 0)
        self.play(client, 2, quester, start=105)
        self.assertEqual(client.log[0], ("teleport", 1100))

    def test_waits_through_fights_talks_and_freecam(self):
        for state in ("fighting", "talking", "freecam"):
            client = FakeClient()
            setattr(client, state, True)
            self.play(client, 10)
            self.assertEqual(client.log, [], state)

    def test_goes_after_each_enemy_of_the_goal(self):
        client = FakeClient(GoalType.BOUNTY)
        client.mobs = [Mob(1, 3000), Mob(2, 1500)]
        self.play(client, 20)
        self.assertEqual(client.log[:4], [("teleport", 1500), ("teleport", 3000), ("teleport", HERE.x), ("teleport", 1500)])

    def test_waits_at_the_goal_without_enemies(self):
        for mobs in ([], None):
            client = FakeClient(GoalType.BOUNTY)
            client.mobs = mobs
            with mock.patch.object(pirate_questing.logger, "warning") as warning:
                self.play(client, 20)
            self.assertEqual(client.log[0], ("teleport", 1000))
            self.assertEqual({e for e in client.log if e[0] == "teleport"}, {("teleport", 1000)})
            self.assertEqual(warning.call_count, mobs is None)

    def test_walks_into_a_door(self):
        client = FakeClient(GoalType.WAYPOINT)
        self.play(client, 5)
        self.assertEqual(client.log, [("teleport", 1000), ("key", "W")])

    def test_comes_back_for_a_prompt_that_did_not_appear(self):
        client = FakeClient(GoalType.PERSONA)
        go = client.teleport

        async def teleport(xyz):
            await go(xyz)
            client.reachable = xyz == THERE and ("teleport", HERE.x) in client.log
        client.teleport = teleport
        self.play(client, 12)
        self.assertEqual(client.log[:5], [("teleport", THERE.x), ("key", "W"), ("teleport", HERE.x),
                                          ("teleport", THERE.x), ("interact",)])

    def test_comes_back_to_someone_it_was_turned_on_next_to(self):
        aside = ("teleport", THERE.x + pirate_questing.ASIDE)
        for reachable in (False, True):  # without a prompt, and with one that does nothing
            client = FakeClient(GoalType.PERSONA)
            client.position, client.keys_work, client.reachable = THERE, False, reachable
            self.play(client, 40)
            self.assertIn(aside, client.log)
            self.assertEqual(client.log[client.log.index(aside) + 1], ("teleport", THERE.x))

    def test_nothing_to_do_without_a_goal_or_a_path(self):
        client = FakeClient()
        client.goal = None
        self.play(client, 10)
        client.goal, client.arrow = QuestGoal(1, 1, "", "", GoalType.PERSONA, "", False, 0), HERE
        self.play(client, 10)
        self.assertEqual(client.log, [])

    def test_says_so_once_when_stuck(self):
        for kind in (GoalType.WAYPOINT, GoalType.BOUNTY):
            client = FakeClient(kind)
            client.mobs = [Mob(1, 1500)]
            with mock.patch.object(pirate_questing.logger, "warning") as warning:
                self.play(client, 300)
            self.assertEqual(warning.call_count, 1, kind)

    def ship(self, **changes):
        fight = dict(target=7, powers=(1, 2), ready=(2,), can_target=True, in_range=True, interface=0)
        client = FakeClient(GoalType.BOUNTY)
        client.sailing, client.fight = True, ShipFight(**{**fight, **changes})
        client.position, client.mobs = client.arrow, [Mob(7, 9000)]
        return client

    def test_ship_fight(self):
        client = self.ship(ready=(1, 2))
        self.play(client, 4)  # quiet for the first two seconds
        self.assertEqual(client.log, [("power", 1), ("power", 2)])
        client = self.ship(ready=())
        self.play(client, 4)
        self.assertEqual(client.log, [])

    def test_boards_before_it_can_be_boarded(self):
        for hull, theirs, boards in ((600, 0.5, True), (900, 0.5, False), (600, 0.6, False)):
            client = self.ship(ready=())
            client.hull, client.enemy_hull = hull, theirs
            client.group = list(client.mobs)  # whose prompt shows once close
            self.play(client, 4)
            self.assertEqual(client.log, [("teleport", 9000), ("interact",)] if boards else [], (hull, theirs))

    def test_repairs_the_ship_before_going_anywhere(self):
        client = self.ship(target=0, can_target=False)
        client.hull, client.hull_change = 500, 10
        quester = self.play(client, 10)
        self.assertEqual(client.log, [])
        client.hull = 1000
        self.play(client, 3, quester, start=110)
        self.assertEqual(client.log[0], ("teleport", 9000))

    def test_repairs_in_the_nearest_windlane_without_enemy_ships(self):
        lane = Windlane((XYZ(5000, 0, 0), XYZ(80000, 0, 0), XYZ(200000, 0, 0)), 6500.0)
        for lanes, start, moves in (([lane], 20000, [("teleport", 80000)]), ([lane], 78000, []), ([], 20000, [])):
            client = self.ship(target=0, can_target=False)
            client.hull, client.hull_change = 500, 10
            client.position, client.lanes, client.group = XYZ(start, 0, 0), lanes, [Mob(8, 5000)]
            quester = self.play(client, 0)
            quester.enemy_names.pulls = {77: Pull(3000.0, True)}
            self.play(client, 10, quester)
            self.assertEqual(client.log, moves)
            self.assertGreater(client.stopped, 10)
        client.position, client.lanes = XYZ(150000, 0, 0), [lane]  # carried away
        self.play(client, 3, quester, start=110)
        self.assertEqual(client.log, [("teleport", 200000)])

    def test_does_not_wait_for_repairs_that_do_not_come_or_in_a_fight(self):
        client = self.ship(target=0, can_target=False)
        client.hull = 500
        self.play(client, 25)
        self.assertEqual(client.log, [])
        client = self.ship(target=0, can_target=False)
        client.hull = 500
        self.play(client, 40)
        self.assertIn(("teleport", 9000), client.log)
        client = self.ship(target=0, can_target=False)
        client.hull, client.hull_change = 900, -1  # shot at
        self.play(client, 6)
        self.assertIn(("teleport", 9000), client.log)
        for hull, theirs in ((500, 0.9), (800, 1.0)):
            client = self.ship()
            client.hull, client.enemy_hull = hull, theirs
            self.play(client, 4)
            self.assertIn(("power", 2), client.log)

    def test_repairs_before_fighting_the_next_ship(self):
        client = self.ship()  # already targeted, but untouched
        client.hull, client.hull_change = 100, 10
        self.play(client, 10)
        self.assertEqual(client.log, [])

    def test_heals_after_sinking_and_leaves_a_hopeless_ship_fight(self):
        client, quester, start = self.ship(), None, 100
        for sinking in range(pirate_questing.SINKINGS):
            client.sailing, client.zone, client.hp, client.mobs = True, "sea", 100, [Mob(7, 9000)]
            client.reachable = False
            quester = self.play(client, 5, quester, start=start)
            self.assertIn(("power", 2), client.log)
            client.sailing, client.zone, client.hp, client.mobs = False, "hub", 1, []
            client.position = HERE
            client.fountain, client.reachable = Mob(9, 7000), True
            with mock.patch.object(pirate_questing.logger, "error") as error:
                self.play(client, 5, quester, start=start + 5)
            self.assertEqual(client.log[:2], [("teleport", 7000), ("interact",)])
            self.assertEqual(error.called, sinking == pirate_questing.SINKINGS - 1)
            start += 60
        client.sailing, client.zone, client.hp, client.mobs = True, "sea", 100, [Mob(7, 9000)]
        self.play(client, 10, quester, start=start)
        self.assertEqual(client.log, [])

    def test_clears_tokens_only_while_every_gun_cools_down(self):
        for ready, cleared in (((), True), ((2,), False)):
            client = self.ship(ready=ready)
            quester = self.play(client, 3)
            quester.tokens = mock.Mock(busy=False, tick=mock.AsyncMock(return_value=True))
            self.play(client, 1, quester, start=103)
            self.assertEqual(quester.tokens.tick.called, cleared)

    def test_leaves_the_player_alone_away_from_the_wheel(self):
        client = self.ship(ready=(1, 2))
        client.sailing = False
        quester = self.play(client, 0)
        quester.tokens = mock.Mock(busy=True, tick=mock.AsyncMock(return_value=True))
        self.play(client, 10, quester)
        self.assertEqual(client.log, [])

    def test_ignores_enemies_that_are_not_the_goal(self):
        elsewhere = QuestGoal(1, 1, "", "", GoalType.BOUNTY, "B", False, 0)
        for goal in (elsewhere, QuestGoal(1, 1, "", "", GoalType.PERSONA, "A", False, 0)):
            client = self.ship(ready=(1, 2))
            client.goal, client.reachable, client.position = goal, True, HERE
            self.play(client, 6)
            self.assertEqual(client.log, [("teleport", 1000), ("interact",)])
        client = FakeClient()
        client.goal, client.mobs = elsewhere, [Mob(5, 1500)]
        self.play(client, 12)
        self.assertNotIn(("teleport", 1500), client.log)

    def test_starts_over_when_the_arrow_leads_nowhere(self):
        client = FakeClient()
        client.sailing, client.position = True, XYZ(5, 0, 0)
        go = client.teleport

        async def drift(xyz):
            await go(xyz)
            client.position = XYZ(xyz.x + 400, 0, 0)
            if xyz.x == 5:
                client.arrow = FAR
        client.teleport = drift
        self.play(client, 18)
        self.assertEqual(client.log[:7], [("teleport", 1000)] * pirate_questing.LOST_AFTER
                         + [("teleport", 5), ("teleport", 9000)])

    def test_does_not_board_the_ship_it_just_left(self):
        client = FakeClient()
        client.reachable = True
        go = client.teleport

        async def dropped_at_the_dock(xyz):
            await go(xyz)
            if client.log.count(("teleport", 1000)) == 1:
                client.position = XYZ(3400, 0, 0)
        client.teleport = dropped_at_the_dock
        self.play(client, 6)
        self.assertEqual(client.log, [("teleport", 1000), ("teleport", 1000), ("interact",)])

    def test_lets_the_ship_sail_clear_of_a_vortex(self):
        client = FakeClient()
        client.zone = "SkullIsland/Vortexes/V/Isle"
        quester = self.play(client, 6)
        client.log.clear()
        client.zone, client.position, client.sailing = "SkullIsland/Skyways/S", HERE, True
        self.play(client, 12, quester, start=106.0)
        self.assertEqual(client.log, [])
        self.play(client, 6, quester, start=118.0)
        self.assertIn(("teleport", 1000), client.log)

    def test_takes_the_wheel_when_on_deck(self):
        client = FakeClient()
        client.deck = True
        quester = self.play(client, 0)
        quester.tokens = mock.Mock(busy=False, lost_wheel=0)
        self.play(client, 6, quester)
        self.assertEqual(client.log, [])
        quester.tokens.take_wheel.assert_called()
        client.own, quester.tokens = False, mock.Mock(busy=False, lost_wheel=0)
        self.play(client, 6, quester)
        self.assertEqual(client.log, [])
        quester.tokens.take_wheel.assert_not_called()

    def test_goes_home_when_the_wheel_cannot_be_taken(self):
        client = FakeClient()
        client.deck = True
        quester = self.play(client, 0)
        quester.tokens = mock.Mock(busy=False, lost_wheel=pirate_questing.WHEEL_TRIES)
        self.play(client, 6, quester)
        self.assertEqual(client.log, [("home",)])
        self.assertEqual(quester.tokens.lost_wheel, 0)

    def test_a_fight_does_not_use_up_the_time_to_get_back_to_the_wheel(self):
        client = FakeClient()
        client.deck = client.aboard = True
        client.at_wheel = mock.AsyncMock(return_value=False)
        client.wheel_position = mock.AsyncMock(return_value=None)
        quester = self.play(client, 4)
        self.assertTrue(quester.tokens.busy)
        client.fighting = True
        self.play(client, 60, quester, start=104)
        client.fighting = False
        self.play(client, 6, quester, start=164)
        self.assertTrue(quester.tokens.busy)

    def test_brings_the_ship_to_the_dock(self):
        client = FakeClient()
        client.ship, client.reachable = "elsewhere", True  # by somebody else's ship
        client.goal = QuestGoal(1, 1, "", "", GoalType.PERSONA, "B", False, 0)
        self.play(client, 30)
        self.assertEqual([e for e in client.log if e[0] != "teleport"][:3],
                         [("ship", "elsewhere"), ("ship", "bottled"), ("interact",)])

    def test_leaves_ships_the_goal_does_not_want(self):
        client = self.ship(ready=(1, 2))
        client.mobs = [Mob(8, 5000)]
        self.play(client, 6)
        self.assertEqual([e for e in client.log if e[0] == "power"], [])
        self.assertEqual(client.log[:2], [("teleport", 5000), ("target",)])

    def test_stays_near_a_ship_that_is_far_from_the_entrance(self):
        client = self.ship(target=0)
        client.position, client.mobs = XYZ(250000, 0, 0), [Mob(7, client.arrow.x)]
        head = client.mobs[0]

        async def loaded(template_ids):
            return [head] if head.position.distance(client.position) < 100000 else []
        client.entities_of = loaded
        self.play(client, 15)
        self.assertNotIn(("teleport", 250000), client.log)
        self.assertIn(("target",), client.log)

    def test_follows_a_ship_out_of_range(self):
        client = self.ship(in_range=False)
        self.play(client, 4)
        self.assertEqual(client.log, [("teleport", 9000)])

    def test_stays_with_a_hurt_ship_that_the_enemy_list_loses(self):
        # Leaving a hurt ship heals it to full, so the fight would start over every time.
        client = self.ship(ready=(2,))
        client.hull, client.enemy_hull = 500, 0.6
        client.lanes = [Windlane((XYZ(80000, 0, 0),), 6500.0)]
        quester = self.play(client, 4)
        self.assertIn(("power", 2), client.log)
        client.things, client.mobs = list(client.mobs), []  # it sailed off from under the arrow
        self.play(client, 10, quester, start=104)
        self.assertNotIn(("teleport", 80000), client.log)
        self.assertIn(("power", 2), client.log)
        client.things = []  # sunk
        self.play(client, 4, quester, start=114)
        self.assertEqual(client.log[0], ("teleport", 80000))

    def test_fights_the_ships_of_the_class_the_arrow_points_at(self):
        # "Defeat Armada Fusilier" names "Armada Troops", which no ship or unit is called.
        for arrow, fights in ((9500, True), (30000, False)):
            client = self.ship(ready=(2,))
            client.mobs, client.group = None, [Mob(7, 9000), Mob(8, 12000)]
            client.arrow, client.hull, client.enemy_hull = XYZ(arrow, 0, 0), 500, 0.6
            client.lanes = [Windlane((XYZ(80000, 0, 0),), 6500.0)]
            quester = self.play(client, 0)
            quester.enemy_names.pulls = {77: Pull(3000.0, True)}
            self.play(client, 6, quester)
            self.assertEqual(("power", 2) in client.log, fights, arrow)
            self.assertEqual(("teleport", 80000) in client.log, not fights, arrow)

    def test_picks_an_enemy_ship(self):
        for changes in ({"target": 0}, {"can_target": False}):
            client = self.ship(**changes)
            self.play(client, 5)
            self.assertIn(("target",), client.log)
            self.assertNotIn(("power", 2), client.log)


def tree_node(memory, key, key_at, key_size, nil_at, left=0, right=0):
    node = memory.new(0x40)
    memory.u32(node, left, 0, right)
    memory.write_bytes(node + key_at, key.to_bytes(key_size, "little"))
    memory.write_bytes(node + nil_at, b"\0")
    return node


def make_tree(memory, at, nil_at, build):
    head = memory.new(0x40)
    memory.write_bytes(head + nil_at, b"\1")
    memory.u32(at + 4, head)
    memory.u32(head + 4, build(head))


class MemoryTests(unittest.TestCase):
    def test_reads_the_active_goal(self):
        m = Memory()
        reader = QuestReader(m)
        reader._layout = {"quest": 0x10, "goal": 0x18, "quests": 0x20, "goals": 0xD4}
        helper, quest, goal = m.new(), m.new(), m.new()
        m.write_bytes(helper + 0x10, struct.pack("<QI", 0x5_0000_0009, 3))
        m.string(quest + 0x4C + 4, "Quest_Title")
        m.string(goal + 0x44 + 4, "Goal")
        m.string(goal + 0xB8 + 4, "Skull/Island/Zone_With_A_Long_Name")
        m.u32(goal + 0x84, 1)
        m.write_bytes(goal + 0xD8, struct.pack("<Q", 77))

        def quests(nil):
            node = tree_node(m, 0x5_0000_0009, 0x10, 8, 0x21, nil, nil)
            m.u32(node + 0x18, quest)
            return tree_node(m, 0x5_0000_0001, 0x10, 8, 0x21, nil, node)

        def goals(nil):
            node = tree_node(m, 3, 0x0C, 2, 0x19, nil, nil)
            m.u32(node + 0x10, goal)
            return tree_node(m, 8, 0x0C, 2, 0x19, node, nil)
        make_tree(m, helper + 0x20, 0x21, quests)
        make_tree(m, quest + 0xD4, 0x19, goals)
        block, nodes = m.new(), [m.new(0x10) for _ in range(3)]
        m.u32(goal + 0x8C, block)
        m.u32(block + 0x28, nodes[0])
        for i, node in enumerate(nodes):
            m.u32(node, nodes[(i + 1) % 3])
        for node, token, value in zip(nodes[1:], ("LOCATION", "TALLYTEXT2"), ("Here", "UnitNames_00000841")):
            madlib = m.new()
            m.string(madlib + 0x2C, token)
            m.string(madlib + 0x48, value)
            m.u32(node + 8, madlib)
        found = reader.goal(helper)
        self.assertEqual(found.enemy, "UnitNames_00000841")
        self.assertEqual((found.quest, found.name, found.type, found.object_id, found.done),
                         ("Quest_Title", "Goal", GoalType.BOUNTY, 77, False))
        self.assertEqual(found.zone, "Skull/Island/Zone_With_A_Long_Name")
        self.assertTrue(found.is_defeat)
        m.u32(helper + 0x18, 4)
        self.assertIsNone(reader.goal(helper))
        m.write_bytes(helper + 0x10, bytes(8))
        self.assertIsNone(reader.goal(helper))

    def ship(self):
        m = Memory()

        def listing(at, values):
            nodes = [m.new(0x10) for _ in range(len(values) + 1)]
            m.u32(at, nodes[0])
            for i, node in enumerate(nodes):
                m.u32(node, nodes[(i + 1) % len(nodes)])
                if i:
                    m.u32(node + 8, values[i - 1])

        powers = []
        for power in (90, 11):
            entry = m.new(0x30)
            m.u32(entry + 0x24, power)
            powers.append(entry)
        listed = m.new()
        listing(listed + 0x48, powers)
        broadside = m.of_class("BroadsideCombatBehaviorGraphicalClient", "BroadsideCombatBehavior")
        m.u32(broadside + 0x28, listed)
        m.write_bytes(broadside + 0x48, struct.pack("<Q", 555))
        cooling = m.of_class("BroadsidePowerCooldownEffect", "GameEffect")
        m.u32(cooling + 0x78, 12)
        other = m.of_class("SpeedEffect", "GameEffect")
        m.u32(other + 0x78, 13)
        effects = m.of_class("GameEffectBehaviorClient", "GameEffectBehavior")
        listing(effects + 0x38, [other, cooling])

        items = {}
        for gid, item_powers in ((701, [12]), (702, []), (703, [99]), (704, [13, 14])):
            template = m.new()
            listing(template + 0x48, item_powers)
            behavior = m.of_class("BroadsidePowerListBehavior")
            m.u32(behavior + 0x28, template)
            items[m.new()] = (gid, behavior)
        inventory = m.of_class("PirateInventoryBehaviorClient", "InventoryBehavior")
        listing(inventory + 0x38, list(items))
        equipped = m.new()
        m.u32(inventory + 0x8C, equipped)
        make_tree(m, equipped, 0x21, lambda nil: tree_node(
            m, 702, 0x10, 8, 0x21,
            tree_node(m, 701, 0x10, 8, 0x21, nil, nil), tree_node(m, 704, 0x10, 8, 0x21, nil, nil)))
        fake_item = lambda memory, address: mock.Mock(
            global_id=lambda: items[address][0], behaviors=lambda: [mock.Mock(address=items[address][1])])
        patcher = mock.patch("piratepacer.ships.CoreObject", fake_item)
        patcher.start()
        self.addCleanup(patcher.stop)
        interface = m.of_class("BroadsideInterface")
        m.write_bytes(interface + 0xA9, b"\1\0")
        movies = mock.Mock(find_interface=lambda name, classes: interface)
        combat = ShipCombat(m, movies, ClassNames(m))
        combat._layout = {"valid": 0xA9, "in_range": 0xAA, "can_use": 0, "use": 0, "next_target": 0}
        ship = mock.Mock(behaviors=lambda: [mock.Mock(address=a) for a in (effects, broadside, inventory)])
        return combat, ship

    def test_reads_the_ship_powers(self):
        combat, ship = self.ship()
        fight = combat.fight(ship)
        self.assertEqual((fight.target, fight.powers, fight.ready), (555, (11, 12, 13, 14), (11, 13, 14)))
        self.assertEqual((fight.can_target, fight.in_range), (True, False))
        with self.assertRaises(PirateMemoryError):
            combat.use(fight, 12, 0, 0)

    def test_use_checks_first_on_the_game_thread(self):
        try:
            from iced_x86 import Decoder, Mnemonic
        except ImportError:
            self.skipTest("iced_x86 is not installed")
        at = {"can_use": 0x111111, "use": 0x222222}
        code = _use_code(at, 0x500000, 0x600000, 42, 0x700000)
        listing = list(Decoder(32, code, ip=0x1000))
        self.assertFalse(any(i.is_invalid for i in listing))
        end = 0x1000 + len(code)
        jumps = [i for i in listing if i.near_branch_target]
        self.assertEqual([(i.mnemonic, i.near_branch_target) for i in jumps],
                         [(Mnemonic.JNE, end), (Mnemonic.JE, end)])


if __name__ == "__main__":
    unittest.main()
