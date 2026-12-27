"""Pirate101 auto combat: which order each unit gets, and when a turn is played.

Stats and talents are those of units seen in live fights."""
import asyncio
import os
import sys
import unittest
from dataclasses import replace
from unittest.mock import patch

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path[:0] = [ROOT, *(os.path.join(ROOT, "libs", lib) for lib in ("wizwalker", "wizsprinter", "piratepacer"))]

from piratepacer import combat_data  # noqa: E402
from piratepacer.combat import Ability, Battle, Code, Objective, Plan, Tile, Unit  # noqa: E402
from wizwalker.extensions.wizsprinter.pirate_combat import auto_combat  # noqa: E402
from wizwalker.extensions.wizsprinter.pirate_combat.auto_combat import PirateAutoCombat  # noqa: E402
from wizwalker.extensions.wizsprinter.pirate_combat.playstyle import STANDARD, STANDARD_WEIGHTS, Chooser  # noqa: E402
from wizwalker.extensions.wizsprinter.pirate_combat.tactics import Memory, Tactics, in_reach, in_the_way, revival, strike  # noqa: E402

COLUMNS, ROWS = 12, 9
SMITE, WAR_CRY = 626612, 601089
TALENTS = {v[n]: k for k, v in combat_data._data()["talents"].items() for n in ("name", "title") if n in v}
POWERS = {v["name"]: k for k, v in combat_data._data()["abilities"].items()}


def index(position):
    return position[0] * COLUMNS + position[1]


def unit(gid, side, position, health=3000, talents=(), **stats):
    base = dict(WILL=41, STRENGTH=100, AGILITY=61, ACCURACY=144, ARMOR=90, DODGE=131, MAXHP=3000,
                ATTACKRANGE=1, MOVERANGE=9, DAMAGE=320, SPELL_POWER=254, RESIST=0, COMMAND_RADIUS=1)
    return Unit(gid, 1 if side is OURS else 2 if side is THEIRS else 0, 0 if side is OURS else 1,
                health, position, owner=7 if side is OURS else 0, stats={**base, **stats},
                talents=[(TALENTS[n], r) for n, r in talents])


OURS, THEIRS, PROP = "ours", "theirs", "prop"


def battle(units, targets=(), moves=(), powers=(), stage=3, turn=1, attack="melee"):
    """``powers``: (name, positions it can be used on)."""
    tiles = [Tile(index((r, c)), 0x1000 + index((r, c)), (r, c))
             for r in range(ROWS) for c in range(COLUMNS)]
    plans = [Plan(u.gid, 1, 2,
                  Ability(2, 3, 0, combat_data.BASIC_ATTACKS[attack], [index(p) for p in targets]),
                  [Ability(10, 11, POWERS[n], combat_data.ability(POWERS[n]), [index(p) for p in at])
                   for n, at in powers],
                  [index(p) for p in moves])
             for u in units if u.owner == 7]
    return Battle(1, 2, 3, stage, turn, 7, {u.gid: u for u in units}, tiles, plans)


def best(b, memory=None, plan=0):
    return Chooser(STANDARD, b, b.plans[plan], memory or Memory()).choose()[0]


class AttackTests(unittest.TestCase):
    def test_a_gunner_moves_when_a_wall_is_in_the_way(self):
        me, foe = unit(1, OURS, (4, 4), ATTACKRANGE=3), unit(2, THEIRS, (4, 7))
        memory = Memory()
        choice = best(battle([me, foe], moves=[(3, 4), (4, 3)], attack="ranged"), memory)
        self.assertEqual((choice.kind, choice.spot), ("move", (3, 4)))
        memory.start_turn()
        me.position = (3, 4)
        choice = best(battle([me, foe], moves=[(4, 4), (5, 4)], attack="ranged"), memory)
        self.assertEqual((choice.kind, choice.spot), ("move", (5, 4)))

    def test_what_answers_walking_only_does_so_often_a_turn(self):
        for rank, free in ((1, True), (2, False)):
            first, second = unit(1, OURS, (4, 0)), unit(2, OURS, (5, 0))
            foe = unit(3, THEIRS, (4, 8), ATTACKRANGE=6, talents=[("Overwatch", rank)])
            b, memory = battle([first, second, foe], moves=[(4, 3), (5, 3)]), Memory()
            tactics = Tactics(b, b.plans[1], memory, STANDARD_WEIGHTS)
            self.assertGreater(tactics._walking((5, 3)), 0)
            lead = Tactics(b, b.plans[0], memory, STANDARD_WEIGHTS)
            lead.commit(next(o for o in lead._move() if o.spot == (4, 3)))
            self.assertEqual(tactics._walking((5, 3)) == 0, free)
            memory.start_turn()
            self.assertGreater(tactics._walking((5, 3)), 0)

    def test_sharing_the_danger_costs_less_than_facing_it_alone(self):
        me, foe = unit(1, OURS, (4, 0)), unit(3, THEIRS, (4, 6))
        weak, tough = unit(2, OURS, (4, 5), health=300), unit(2, OURS, (4, 5), DODGE=400, ARMOR=300)
        costs = [Tactics(b, b.plans[0], Memory(), STANDARD_WEIGHTS)._exposure((5, 5))
                 for b in (battle([me, foe]), battle([me, tough, foe]), battle([me, weak, foe]))]
        alone, with_tough, with_weak = costs
        self.assertGreater(alone, with_tough)
        self.assertGreater(with_tough, with_weak)

    def test_a_gunner_with_a_shot_takes_it(self):
        me, foe = unit(1, OURS, (4, 4), ATTACKRANGE=3), unit(2, THEIRS, (4, 7))
        choice = best(battle([me, foe], targets=[(4, 7)], moves=[(3, 4)], attack="ranged"))
        self.assertEqual(choice.kind, "use")

    def test_finishes_off_a_wounded_enemy(self):
        me = unit(1, OURS, (4, 4))
        fresh, dying = unit(2, THEIRS, (4, 5)), unit(3, THEIRS, (4, 3), health=200)
        self.assertEqual(best(battle([me, fresh, dying], targets=[(4, 5), (4, 3)])).target.gid, 3)

    def test_avoids_a_dodgy_riposte_unit(self):
        me = unit(1, OURS, (4, 4), ACCURACY=110, DODGE=60)
        plain = unit(2, THEIRS, (4, 5))
        angel = unit(3, THEIRS, (4, 3), ARMOR=40, DODGE=180, talents=[("Riposte", 3)])
        self.assertEqual(best(battle([me, plain, angel], targets=[(4, 5), (4, 3)])).target.gid, 2)

    def shaman(self, *mates):
        """One of the enemies that hit back at an attacker, but only at the first each turn."""
        frail = dict(ACCURACY=27, DODGE=22, DAMAGE=71, MAXHP=509, ARMOR=0, WILL=20, STRENGTH=20, AGILITY=20)
        crew = [unit(1 + i, OURS, p, health=422, **frail) for i, p in enumerate(((4, 3), (3, 4), *mates))]
        foe = unit(20, THEIRS, (4, 4), health=433, talents=[("Witch Hunter", 1)],
                   **{**frail, "DAMAGE": 73, "DODGE": 35, "ARMOR": 15, "MAXHP": 580, "SPELL_POWER": 87})
        return battle([*crew, foe], targets=[(4, 4)])

    def test_a_crew_does_not_stand_around_an_enemy_that_hits_back_once(self):
        b, memory = self.shaman((5, 4), (4, 5)), Memory()
        for plan in b.plans:
            chooser = Chooser(STANDARD, b, plan, memory)
            choice = chooser.choose()[0]
            self.assertEqual(choice.kind, "use")
            chooser.tactics.commit(choice)

    def test_a_counter_someone_else_took_is_free(self):
        b, memory = self.shaman(), Memory()
        cost = lambda plan: self.reactions(b, plan, memory)
        before = cost(1)
        first = Tactics(b, b.plans[0], memory, STANDARD_WEIGHTS)
        first.commit(next(o for o in first.options() if o.kind == "use"))
        self.assertGreater(before, 0)
        self.assertEqual(cost(1), 0)
        memory.start_turn()
        self.assertEqual(cost(1), before)

    @staticmethod
    def reactions(b, plan, memory):
        tactics = Tactics(b, b.plans[plan], memory, STANDARD_WEIGHTS)
        data, foe = b.plans[plan].basic.data, b.units[20]
        return tactics._reactions(foe, data, strike(tactics.unit, foe, data), tactics.unit.position)

    def test_ignores_props_and_the_dead(self):
        me, prop = unit(1, OURS, (4, 4)), unit(2, PROP, (4, 5), health=10)
        dead, enemy = unit(3, THEIRS, (4, 3), health=0), unit(4, THEIRS, (3, 3))
        self.assertEqual(best(battle([me, prop, dead, enemy],
                                     targets=[(4, 5), (4, 3), (3, 3)])).target.gid, 4)

    def test_the_objective_comes_first(self):
        me, easy, goal = unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 5), health=300), unit(3, THEIRS, (4, 3))
        goal.template = 77
        b = battle([me, easy, goal], targets=[(4, 5), (4, 3)])
        self.assertEqual(best(b).target.gid, 2)
        b.objectives = [Objective("KillUnit", "Kill Ebon", (77,))]
        self.assertEqual(best(b).target.gid, 3)

    def test_walks_up_to_the_objective(self):
        me, near, goal = unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 5)), unit(3, THEIRS, (4, 0))
        goal.template = 77
        b = battle([me, near, goal], moves=[(4, 1), (4, 6)])
        b.objectives = [Objective("KillUnit", "Kill Ebon", (77,))]
        self.assertEqual(best(b).spot, (4, 1))

    def totems(self, me, targets=(), moves=(), others=(), used=()):
        props = [replace(unit(n, PROP, p, health=-1), template=498079) for n, p in ((21, (0, 0)), (22, (0, 8)))]
        b = battle([me, *others, *props], targets=targets, moves=moves)
        b.objectives = [Objective("Interact", "VC_TurnTotems", (498079, 498079))]
        memory = Memory()
        memory.used.update(used)
        return b, memory

    def test_turns_the_totems_the_objective_wants(self):
        # The Gold Monkey's temple goes on for ever once its enemies are down, unless these are turned.
        b, memory = self.totems(unit(1, OURS, (3, 3)), targets=[(0, 0)], moves=[(1, 1), (2, 2)])
        choice = best(b, memory)
        self.assertEqual((choice.kind, choice.target.gid, choice.spot), ("use", 21, (1, 1)))

    def test_goes_on_to_the_totem_not_turned_yet(self):
        b, memory = self.totems(unit(1, OURS, (1, 1)), targets=[(0, 0)], moves=[(1, 0), (1, 3)], used=[21])
        choice = best(b, memory)
        self.assertEqual((choice.kind, choice.spot), ("move", (1, 3)))

    def test_two_units_go_to_two_totems(self):
        b, memory = self.totems(unit(1, OURS, (4, 4)), moves=[(3, 3), (3, 5)], others=[unit(5, OURS, (5, 4))])
        first = Chooser(STANDARD, b, b.plans[0], memory)
        first.tactics.commit(first.choose()[0])
        second = Chooser(STANDARD, b, b.plans[1], memory)
        second.tactics.commit(second.choose()[0])
        self.assertEqual(memory.claimed, {21, 22})

    def fires(self, me, *others, spots=((0, 0), (0, 1), (8, 8)), used=(), **offers):
        """Enemies keep coming in the Silver Stallion until its fires are out."""
        props = [replace(unit(21 + i, PROP, p, health=10), template=646337) for i, p in enumerate(spots)]
        b = battle([me, *others, *props], **offers)
        b.objectives = [Objective("KillUnit", "Fires", (646337,) * len(props))]
        memory = Memory()
        memory.used.update(used)
        return b, memory

    def test_destroys_the_props_the_objective_wants_gone(self):
        me, foe = unit(1, OURS, (2, 2)), unit(2, THEIRS, (2, 3))
        b, memory = self.fires(me, foe, targets=[(2, 3), (0, 0)], moves=[(1, 1)])
        choice = best(b, memory)
        self.assertEqual((choice.kind, choice.target.gid, choice.spot), ("use", 21, (1, 1)))

    def test_goes_to_the_props_to_destroy(self):
        me, foe = unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 6))
        b, memory = self.fires(me, foe, moves=[(2, 2), (4, 5)])
        self.assertEqual(best(b, memory).spot, (2, 2))

    def test_shoots_the_props_to_destroy_from_afar(self):
        b, memory = self.fires(unit(1, OURS, (3, 3), ATTACKRANGE=4), targets=[(0, 0)], moves=[(1, 1)],
                               attack="ranged")
        choice = best(b, memory)
        self.assertEqual((choice.target.gid, choice.spot), (21, (3, 3)))

    def test_one_blast_destroys_two_props(self):
        b, memory = self.fires(unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 5)), targets=[(4, 5)],
                               powers=[("Power_Smite_01", [(4, 5), (0, 0), (1, 1), (7, 7)])])
        chooser = Chooser(STANDARD, b, b.plans[0], memory)
        choice = chooser.choose()[0]
        self.assertIn(choice.tile.position, [(0, 0), (1, 1)])
        chooser.tactics.commit(choice)
        self.assertEqual([u.gid for u in Tactics(b, b.plans[0], memory, STANDARD_WEIGHTS).breakables], [23])

    def test_gives_up_on_a_prop_that_will_not_break(self):
        me, foe = unit(1, OURS, (1, 1)), unit(2, THEIRS, (1, 2))
        b, memory = self.fires(me, foe, targets=[(1, 2), (0, 0)], used=[21] * 4)
        self.assertEqual(best(b, memory).target.gid, 2)

    def test_props_no_objective_is_about_are_left_alone(self):
        b, memory = self.totems(unit(1, OURS, (3, 3)), targets=[(0, 0)], moves=[(1, 1)])
        b.objectives = []
        self.assertEqual(best(b, memory).kind, "skip")

    def test_spares_what_splits_unless_it_is_the_objective(self):
        me, split, goal = unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 5), health=50), unit(3, THEIRS, (4, 3))
        split.template, goal.template = 76, 77
        b, memory = battle([me, split, goal], targets=[(4, 5)]), Memory(regrows={76})
        self.assertEqual(best(b, memory).target.gid, 2)  # nothing else to go by
        b.objectives = [Objective("KillUnit", "Kill Ebon", (77,))]
        self.assertNotEqual(best(b, memory).kind, "use")
        split.health = 3000
        self.assertNotEqual(best(b, memory).kind, "use")
        b.objectives = [Objective("KillUnit", "Kill Scarlet", (76,))]
        self.assertEqual(best(b, memory).target.gid, 2)

    def test_learns_which_enemies_split(self):
        def after(old, new):
            combat = PirateAutoCombat(None)
            for foes in (old, new):
                units = [unit(7, OURS, (4, 4))]
                for gid, template, health in foes:
                    units.append(unit(gid, THEIRS, (4, gid), MAXHP=health))
                    units[-1].template = template
                combat._learn_regrowth(battle(units))
            return combat._regrows
        self.assertEqual(after([(2, 7, 900), (3, 8, 900)], [(3, 8, 900), (4, 7, 400), (5, 7, 400)]), {7})
        self.assertEqual(after([(2, 7, 900)], [(4, 7, 900), (5, 7, 900)]), set())  # only reinforcements
        self.assertEqual(after([(2, 7, 900)], [(2, 7, 900), (4, 7, 400), (5, 7, 400)]), set())
        self.assertEqual(after([(2, 7, 900)], []), set())

    def test_a_ranged_unit_stops_where_it_can_shoot_from(self):
        me, foe = unit(1, OURS, (4, 0), ATTACKRANGE=4), unit(2, THEIRS, (4, 9), MOVERANGE=18)
        b = battle([me, foe], moves=[(4, c) for c in range(1, 9)], attack="ranged")
        self.assertEqual(best(b).spot, (4, 5))

    def test_a_unit_waits_where_the_enemy_cannot_reach_it_yet(self):
        me, foe = unit(1, OURS, (4, 0), ATTACKRANGE=4), unit(2, THEIRS, (4, 9))
        b = battle([me, foe], moves=[(4, c) for c in range(1, 9)], attack="ranged")
        self.assertEqual(best(b).spot, (4, 3))

    def test_how_far_a_unit_reaches(self):
        # From recorded moves: a step takes 2 of its movement, a diagonal one 3.
        eight, nine = unit(2, THEIRS, (0, 0), MOVERANGE=8), unit(2, THEIRS, (0, 0), MOVERANGE=9)
        for spot, by_eight, by_nine in (((0, 5), True, True), ((0, 6), False, False),
                                        ((3, 3), True, True), ((4, 4), False, True), ((2, 5), False, True)):
            self.assertEqual((in_reach(eight, (0, 0), spot), in_reach(nine, (0, 0), spot)), (by_eight, by_nine), spot)

    def test_a_ranged_unit_moves_when_something_blocks_its_shot(self):
        me, foe, wall = unit(1, OURS, (4, 0), ATTACKRANGE=4), unit(2, THEIRS, (4, 3)), unit(3, PROP, (4, 1))
        moves = [(5, 0), (4, 2), (2, 1)]
        self.assertIn(best(battle([me, foe, wall], moves=moves, attack="ranged")).spot, moves)
        other = unit(4, PROP, (3, 1))
        self.assertEqual(best(battle([me, foe, wall, other], moves=[(3, 0), (2, 2)], attack="ranged")).spot, (2, 2))

    def test_what_is_in_the_line_of_fire(self):
        # From a fight: which tiles stopped the game from offering a shot.
        self.assertTrue(in_the_way((7, 2), (3, 4), (5, 3)))
        self.assertTrue(in_the_way((4, 0), (4, 3), (4, 1)))
        self.assertFalse(in_the_way((4, 0), (4, 3), (4, 4)))
        self.assertFalse(in_the_way((4, 0), (6, 2), (5, 0)))
        self.assertFalse(in_the_way((4, 0), (4, 3), (3, 1)))

    def test_finishes_the_weaker_enemy_first(self):
        me, fresh, hurt = unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 5)), unit(3, THEIRS, (4, 3), health=1500)
        self.assertEqual(best(battle([me, fresh, hurt], targets=[(4, 5), (4, 3)])).target.gid, 3)

    def test_the_closest_to_the_enemy_is_hit_the_most(self):
        me, friend, foe = unit(1, OURS, (4, 0)), unit(2, OURS, (4, 4)), unit(3, THEIRS, (4, 8))
        b = battle([me, friend, foe])
        tactics = Chooser(STANDARD, b, b.plans[0], Memory()).tactics
        self.assertGreater(tactics._exposure((4, 6)), tactics._exposure((4, 4)))
        self.assertGreater(tactics._exposure((4, 4)), tactics._exposure((4, 0)))

    def test_heals_the_one_to_protect(self):
        me, ward, other = unit(1, OURS, (4, 4)), unit(2, OURS, (4, 5), health=2000), unit(3, OURS, (4, 3), health=1500)
        ward.template = 77
        b = battle([me, ward, other, unit(4, THEIRS, (0, 0))])
        tactics = Chooser(STANDARD, b, b.plans[0], Memory()).tactics
        self.assertEqual((tactics.stake(ward), tactics.stake(other)), (1, 1))
        b.objectives = [Objective("ProtectUnit", "Keep them alive", (77,))]
        tactics = Chooser(STANDARD, b, b.plans[0], Memory()).tactics
        self.assertGreater(tactics.stake(ward), tactics.stake(other))

    def test_kill_talents_raise_the_value_of_a_killing_blow(self):
        dying, other = unit(2, THEIRS, (4, 5), health=150), unit(3, THEIRS, (4, 3))
        scores = []
        for talents in ((), [("Cleave", 3)]):
            b = battle([unit(1, OURS, (4, 4), talents=talents), dying, other], targets=[(4, 5)])
            scores.append(best(b).score)
        self.assertGreater(scores[1], scores[0] + 100)

    def test_the_next_unit_does_not_waste_a_hit_on_a_dead_enemy(self):
        a, b_ = unit(1, OURS, (4, 4)), unit(5, OURS, (3, 4), STRENGTH=90)
        dying, fresh = unit(2, THEIRS, (4, 5), health=30), unit(3, THEIRS, (3, 5))
        b, memory = battle([a, b_, dying, fresh], targets=[(4, 5), (3, 5)]), Memory()
        first = Chooser(STANDARD, b, b.plans[0], memory)
        choice = first.choose()[0]
        first.tactics.commit(choice)
        self.assertEqual((choice.target.gid, best(b, memory, 1).target.gid), (2, 3))

    def test_a_crippled_unit_rarely_hits(self):
        dragoon, swash = unit(1, THEIRS, (0, 0), ACCURACY=70), unit(2, OURS, (0, 1), DODGE=175)
        self.assertAlmostEqual(strike(dragoon, swash, combat_data.BASIC_ATTACKS["melee"]).hit, 0.05)


class PowerTests(unittest.TestCase):
    CASTER = dict(WILL=105, STRENGTH=50, ACCURACY=214, SPELL_POWER=453, DAMAGE=277, ATTACKRANGE=6)

    def test_smite_goes_where_it_catches_the_most_enemies(self):
        me = unit(1, OURS, (4, 0), **self.CASTER)
        group = [unit(2, THEIRS, (4, 6)), unit(3, THEIRS, (4, 7)), unit(4, THEIRS, (0, 6))]
        b = battle([me, *group], powers=[("Power_Smite_03", [(4, 6), (0, 6)])], attack="magic",
                   targets=[(4, 6), (0, 6)])
        choice = best(b)
        self.assertEqual((choice.ability.power, choice.tile.position), (SMITE, (4, 6)))

    def test_heals_the_wounded_rather_than_the_healthy(self):
        me = unit(1, OURS, (4, 0), **self.CASTER)
        hurt, well = unit(5, OURS, (4, 2), health=700), unit(6, OURS, (4, 3))
        b = battle([me, hurt, well, unit(2, THEIRS, (0, 11))],
                   powers=[("Power_Heal_03", [(4, 2), (4, 3)])])
        self.assertEqual(best(b).target.gid, 5)

    def test_does_not_repeat_a_running_buff(self):
        me = unit(1, OURS, (4, 0))
        b = battle([me, unit(2, THEIRS, (4, 11))], powers=[("Power_WarCry_03", [(4, 0)])])
        memory = Memory()
        chooser = Chooser(STANDARD, b, b.plans[0], memory)
        first = chooser.choose()[0]
        self.assertEqual(first.ability.power, WAR_CRY)
        chooser.tactics.commit(first)
        b.turn = 2
        self.assertNotEqual(best(b, memory).kind, "use")

    def test_counts_the_harm_to_our_own_side(self):
        me = unit(1, OURS, (4, 0), **self.CASTER)
        allies = [unit(g, OURS, (g, 1)) for g in (5, 6, 7)]
        b = battle([me, *allies, unit(2, THEIRS, (4, 6), MOVERANGE=0)],
                   powers=[("Attack_Magic_Radial_AllBoard_AllEntities", [(4, 0)])])
        self.assertNotEqual(best(b).kind, "use")

    def test_leaves_unknown_powers_alone(self):
        b = battle([unit(1, OURS, (4, 0)), unit(2, THEIRS, (4, 11))])
        b.plans[0].powers = [Ability(10, 11, 1, None, [index((4, 0))])]
        self.assertEqual(best(b).kind, "skip")


class MoveTests(unittest.TestCase):
    def test_closes_in_on_free_tiles_only(self):
        units = [unit(1, OURS, (4, 0)), unit(5, OURS, (4, 4)), unit(2, THEIRS, (4, 11), MOVERANGE=0)]
        choice = best(battle(units, moves=[(4, 3), (4, 4), (0, 0)]))
        self.assertEqual((choice.kind, choice.tile.position), ("move", (4, 3)))

    def test_avoids_walking_into_repel_boarders(self):
        guard = unit(2, THEIRS, (4, 6), MOVERANGE=0, talents=[("RepelBoarders", 3)])
        choice = best(battle([unit(1, OURS, (4, 0)), guard], moves=[(4, 4), (4, 5)]))
        self.assertEqual(choice.tile.position, (4, 4))


class SpecialTests(unittest.TestCase):
    CASTER = dict(WILL=105, STRENGTH=50, ACCURACY=214, SPELL_POWER=453, DAMAGE=277, ATTACKRANGE=6)

    def test_charm_takes_the_enemy_who_would_hurt_its_friends_most(self):
        me = unit(7, OURS, (4, 0), **self.CASTER)
        weak, strong = unit(2, THEIRS, (4, 6), DAMAGE=150), unit(3, THEIRS, (0, 6), DAMAGE=900)
        b = battle([me, weak, strong], powers=[("Power_Charm_01", [(4, 6), (0, 6)])])
        self.assertEqual(best(b).target.gid, 3)

    def test_a_charmed_enemy_is_left_alone(self):
        b = battle([unit(7, OURS, (4, 4)), unit(2, THEIRS, (4, 5), health=300),
                    unit(3, THEIRS, (4, 3))], targets=[(4, 5), (4, 3)])
        self.assertEqual(best(b).target.gid, 2)
        self.assertEqual(best(b, Memory(charmed={2})).target.gid, 3)

    def caught(self, power, target, others, **stats):
        me = unit(7, OURS, (4, 0), ATTACKRANGE=5, **stats)
        b = battle([me, unit(2, THEIRS, target), *(unit(n, THEIRS, p) for n, p in enumerate(others, 3))],
                   powers=[(power, [target])], attack="ranged")
        tactics = Tactics(b, b.plans[0], Memory(), STANDARD_WEIGHTS)
        tile = next(t for t in b.tiles if t.position == target)
        return {u.position for u in tactics._affected(combat_data.ability(POWERS[power]), b.units[2], tile)}

    def test_the_shapes_of_areas(self):
        beside, corner = (4, 4), (5, 4)
        self.assertEqual(self.caught("Power_ExplosiveShot_03", (4, 3), [beside, corner]), {(4, 3), beside})
        self.assertEqual(self.caught("Power_ExplosiveShot_X_03", (4, 3), [beside, corner]), {(4, 3), corner})
        self.assertEqual(self.caught("Power_RapidFire_01", (4, 2), [(4, 4), (6, 2), (4, 6)]), {(4, 2), (4, 4)})
        self.assertEqual(self.caught("Power_Scattershot_01", (4, 2), [(5, 3), (8, 1)]), {(4, 2), (5, 3)})

    def test_a_team_buff_beats_waiting_for_the_enemy(self):
        me, mate = unit(7, OURS, (4, 0), ATTACKRANGE=4), unit(8, OURS, (5, 0), ATTACKRANGE=4)
        foes = [unit(n, THEIRS, (n, 6)) for n in (3, 4, 5)]
        for power in ("Power_Overwatch_TeamBuff_01", "Power_BurstFire_TeamBuff_01", "Power_DamageBuff_01"):
            b = battle([me, mate, *foes], powers=[(power, [(4, 0)])], attack="ranged")
            self.assertEqual(best(b).ability.power, POWERS[power], power)

    def test_shadow_step_avoids_what_walking_sets_off(self):
        me = unit(7, OURS, (4, 0))
        guard = unit(2, THEIRS, (4, 6), DAMAGE=900, MOVERANGE=18, talents=[("Repel Boarders", 3)])
        b = battle([me, guard], moves=[(4, 5)], powers=[("Power_Shadowstride_01", [(4, 5)])])
        choice = best(b)
        self.assertEqual((choice.name, choice.spot), ("Shadow Step", (4, 5)))

    def test_explosive_decoy_makes_a_fatal_hit_no_kill(self):
        attacker = unit(7, OURS, (4, 4), DAMAGE=5000)
        attack = combat_data.BASIC_ATTACKS["melee"]
        decoy = [("Explosive Decoy", 1)]
        fresh = strike(attacker, unit(2, THEIRS, (4, 5), talents=decoy), attack)
        self.assertEqual(fresh.kill, 0)
        self.assertGreater(fresh.down, 0.5)

    def test_explosive_decoy_works_once_a_fight(self):
        memory, me = Memory(), unit(7, OURS, (4, 4))
        for health, works in (3000, True), (750, False), (2000, False):
            enemy = unit(2, THEIRS, (4, 5), health=health, talents=[("Explosive Decoy", 1)])
            b = battle([me, enemy], targets=[(4, 5)])
            Tactics(b, b.plans[0], memory, {})
            self.assertEqual(revival(enemy) > 0, works, health)

    def test_charming_gaze_puts_off_attackers_next_to_it(self):
        me, friend = unit(7, OURS, (4, 4), DAMAGE=600), unit(5, OURS, (0, 0))
        plain = unit(2, THEIRS, (4, 5))
        gaze = unit(3, THEIRS, (4, 3), DODGE=125, talents=[("Charming Gaze", 1)])
        b = battle([me, friend, plain, gaze], targets=[(4, 5), (4, 3)])
        self.assertEqual(best(b).target.gid, 2)

    def test_blast_of_discord_needs_hurt_enemies(self):
        me = unit(7, OURS, (4, 0), **self.CASTER)
        for health, wanted in (3000, "pass"), (2000, "Blast of Discord"):
            enemies = [unit(2, THEIRS, (4, 9), health=health), unit(3, THEIRS, (4, 10), health=health)]
            b = battle([me, *enemies], powers=[("Power_PRV_AttackAllies_Start_01", [(4, 9)])])
            self.assertEqual(best(b).name, wanted)

    def test_multiplied_stats(self):
        me = unit(7, OURS, (4, 4))
        b = battle([me, unit(2, THEIRS, (4, 5))])
        changed = Tactics(b, b.plans[0], Memory(), {})._changed(me, [["DAMAGE", "multiply", 0.5]])
        self.assertEqual(changed.stats["DAMAGE"], 160)

    def test_prefers_a_kill_over_setting_off_a_decoy(self):
        me = unit(7, OURS, (4, 4))
        plain = unit(2, THEIRS, (4, 5), health=200)
        decoy = unit(3, THEIRS, (4, 3), health=200, talents=[("Explosive Decoy", 1)])
        self.assertEqual(best(battle([me, decoy, plain], targets=[(4, 3), (4, 5)])).target.gid, 2)


class FakeClient:
    playstyle = None

    def __init__(self, *battles, failures=0):
        self.battles, self.calls, self.failures = list(battles), [], failures

    async def battle(self):
        return self.battles.pop(0) if len(self.battles) > 1 else self.battles[0]

    def __getattr__(self, name):
        async def order(*args):
            if name != "ready_turn" and self.failures:
                self.failures -= 1
                raise RuntimeError("no")
            self.calls.append(name)
        return order


@patch.object(auto_combat, "ORDER_DELAY", 0)
class TurnTests(unittest.TestCase):
    FIGHT = [unit(1, OURS, (4, 4)), unit(2, THEIRS, (4, 5))]

    def play(self, client, ticks=1):
        async def run():
            combat, played = PirateAutoCombat(client), []
            for _ in range(ticks):
                try:
                    played.append(await combat.tick())
                except RuntimeError:
                    played.append(None)
            return played
        return asyncio.run(run())

    def test_each_turn_is_played_once(self):
        client = FakeClient(battle(self.FIGHT, targets=[(4, 5)]))
        self.assertEqual(self.play(client, 3), [True, False, False])
        self.assertEqual(client.calls, ["order_use", "ready_turn"])

    def test_waits_for_every_unit_to_be_planned_for(self):
        b = battle([*self.FIGHT, unit(5, OURS, (3, 4))], targets=[(4, 5)])
        late = b.plans.pop()
        client = FakeClient(b)
        self.assertEqual(self.play(client), [False])
        self.assertEqual(client.calls, [])
        b.plans.append(late)
        self.assertEqual(self.play(client), [True])
        self.assertEqual(client.calls, ["order_use", "order_use", "ready_turn"])

    def test_plays_on_without_units_that_act_on_their_own(self):
        b = battle([*self.FIGHT, unit(5, OURS, (3, 4))], targets=[(4, 5)])
        b.plans.pop()
        client = FakeClient(b)
        with patch.object(auto_combat, "SETUP_TIME", 0):
            self.assertEqual(self.play(client), [True])

    def test_waits_outside_the_planning_stage(self):
        for b in (None, battle(self.FIGHT, stage=5)):
            client = FakeClient(b)
            self.assertEqual(self.play(client), [False])
            self.assertEqual(client.calls, [])

    def test_stops_if_the_turn_ends_midway(self):
        client = FakeClient(battle(self.FIGHT), battle(self.FIGHT, stage=5))
        self.assertEqual(self.play(client), [False])
        self.assertEqual(client.calls, [])

    def test_a_failing_unit_does_not_hold_up_the_turn_forever(self):
        client = FakeClient(battle(self.FIGHT, targets=[(4, 5)]), failures=99)
        self.assertEqual(self.play(client, 4), [None, None, True, False])
        self.assertEqual(client.calls, ["ready_turn"])


class CodeTests(unittest.TestCase):
    def test_jump_lands_on_its_label(self):
        code = Code()
        code.raw("85 C0").jump("74", "end").call(0x1234, 7, this=9)
        code.label("end")
        self.assertEqual(code.build().hex(), "85c0" "0f8411000000" "6807000000b909000000b834120000ffd0")


if __name__ == "__main__":
    unittest.main()
