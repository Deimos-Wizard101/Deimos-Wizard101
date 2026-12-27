"""Pirate101 playstyles: what the text means, and which orders it leads to."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from test_pirate_combat import OURS, POWERS, THEIRS, battle, unit  # noqa: E402

from piratepacer import combat_data  # noqa: E402
from wizwalker.extensions.wizsprinter.pirate_combat.playstyle import (  # noqa: E402
    DEFAULT, STANDARD, Chooser, PlaystyleError, assign, client_part, parse,
)
from wizwalker.extensions.wizsprinter.pirate_combat.tactics import Memory  # noqa: E402

CLASSES = {tuple(v): k for k, v in combat_data.table("classes").items()}
UNITS = {name: k for k, (name, _) in combat_data.table("units").items()}
CASTER = dict(WILL=105, STRENGTH=50, ACCURACY=214, SPELL_POWER=453, DAMAGE=277, ATTACKRANGE=6)


def named(u, name=None, kind=None):
    u.template = UNITS.get(name, 0)
    u.class_id = CLASSES[kind] if kind else 0
    return u


def choose(text, b, plan=0, memory=None):
    return Chooser(parse(text), b, b.plans[plan], memory or Memory()).choose()[0]


class ChoiceTests(unittest.TestCase):
    """One melee unit of ours next to a weak, a tough and a boss enemy."""

    def setUp(self):
        self.me = named(unit(7, OURS, (4, 4)), kind=("buccaneer", "player"))
        self.weak = named(unit(2, THEIRS, (4, 5), health=500), kind=("musketeer", "mook"))
        self.dodgy = named(unit(3, THEIRS, (4, 3), DODGE=300, talents=[("Riposte", 3)]),
                           kind=("swashbuckler", "elite"))
        self.boss = named(unit(4, THEIRS, (3, 4), health=9000), "Guard Capitan", ("buccaneer", "boss"))
        self.enemies = [self.weak, self.dodgy, self.boss]

    def battle(self, *more, **options):
        options.setdefault("targets", [e.position for e in self.enemies])
        return battle([self.me, *self.enemies, *more], **options)

    def target(self, text, **options):
        choice = choose(text, self.battle(**options))
        return choice.target and choice.target.gid

    def test_targets(self):
        for text, gid in {
            "attack @ boss": 4, "attack @ Guard Capitan": 4, 'attack @ "guard capitan"': 4,
            "attack @ weakest": 2, "attack @ strongest": 4, "attack @ any<swashbuckler>": 3,
            "attack @ any<not boss & health > 600>": 3, "attack @ any<dodge > self.accuracy>": 3,
            "attack @ any<riposte >= 3>": 3, "attack @ any<witchdoctor>, boss": 4,
            "attack @ any<witchdoctor> | attack @ strongest any<not boss>": 3,
        }.items():
            self.assertEqual(self.target(text), gid, text)

    def test_a_rule_that_cannot_be_used_is_passed_over(self):
        self.assertEqual(self.target("The Big Guns @ boss\nattack @ any<swashbuckler>"), 3)
        self.assertEqual(self.target("attack @ boss", targets=[(4, 5)]), 2)

    def test_turns_and_conditions(self):
        for text, holds in {
            "{1}": True, "{2}": False, "?(self.health < 40%)": False, "?(self.health > 40%)": True,
            "?(enemies.count >= 3 && boss.health > 5000)": True, "?(any<boss & witchdoctor>.count > 0)": False,
            "?(any(enemies).health < 600)": True, "?(all(enemies).health < 600)": False,
            "?(avg(enemies).health > 4000)": True, "?(self.adjacent == 3)": True,
            "?(fight.turn > 1)": False, "?(me.riposte == 0)": True,
        }.items():
            self.assertEqual(self.target(f"{text} attack @ any<swashbuckler>\nattack @ boss"),
                             3 if holds else 4, text)

    def test_a_condition_on_the_target_narrows_it_down(self):
        self.assertEqual(self.target("?(target.riposte > 0) attack"), 3)

    def test_avoided_enemies_are_a_last_resort(self):
        avoid = "avoid any<musketeer>, boss\n"
        self.assertEqual(self.target(avoid + "attack @ weakest"), 3)
        self.enemies = [self.weak]
        self.assertEqual(self.target(avoid + "attack @ weakest"), 2)

    def test_does_not_walk_up_to_avoided_enemies(self):
        self.me.position = (4, 0)
        self.enemies = [self.dodgy, named(unit(5, THEIRS, (0, 8)))]
        moves = [(4, 2), (2, 2)]
        near = lambda text: choose(text, self.battle(targets=[], moves=moves)).tile.position
        self.assertEqual(near("move @ any<riposte>"), (4, 2))
        self.assertEqual(near("avoid any<riposte>\nmove @ enemy"), (2, 2))

    def test_move_away(self):
        self.enemies = [self.weak]
        choice = choose("move @ away", self.battle(targets=[], moves=[(4, 3), (4, 0), (4, 6)]))
        self.assertEqual(choice.tile.position, (4, 0))

    def test_never(self):
        for ban in ("attack", "any<melee>"):
            self.assertNotEqual(choose(f"never {ban}", self.battle()).kind, "use")

    def test_pass_wins_over_auto(self):
        self.assertEqual(choose("pass", self.battle()).kind, "skip")


class PowerTests(unittest.TestCase):
    def test_powers_go_by_the_name_the_game_shows(self):
        me = unit(7, OURS, (4, 0), **CASTER)
        b = battle([me, unit(2, THEIRS, (4, 6))], targets=[(4, 6)], attack="magic",
                   powers=[("Power_Smite_03", [(4, 6)]), ("Power_EnergyBurst_03", [(4, 6)])])
        self.assertEqual(choose("The Big Guns", b).ability.power, POWERS["Power_Smite_03"])
        self.assertEqual(choose("mojo storm @ enemy", b).ability.power, POWERS["Power_EnergyBurst_03"])
        self.assertNotEqual(choose("never The Big Guns", b).name, "The Big Guns")
        self.assertNotEqual(choose("never any<aoe>", b).kind, "skip")

    def test_traps_go_next_to_their_target(self):
        me = unit(7, OURS, (4, 0))
        enemies = [unit(2, THEIRS, (0, 6)), named(unit(3, THEIRS, (8, 6)), kind=("buccaneer", "boss"))]
        b = battle([me, *enemies], powers=[("Power_ImprovedTrap_02", [(4, 1), (1, 6), (7, 6)])])
        self.assertEqual(choose("Bear Trap @ boss", b).tile.position, (7, 6))
        self.assertEqual(choose("Bear Trap @ nearest", b).tile.position[1], 6)

    def test_heals_the_ally_who_needs_it_most(self):
        me, hurt = unit(7, OURS, (4, 0), **CASTER), unit(5, OURS, (4, 2), health=700)
        b = battle([me, hurt, unit(6, OURS, (4, 3), health=2000), unit(2, THEIRS, (0, 11))],
                   powers=[("Power_Heal_03", [(4, 0), (4, 2), (4, 3)])])
        for text in ("any<heal> @ weakest ally", "?(any(allies).health < 50%) any<heal> @ ally"):
            self.assertEqual(choose(text, b).target.gid, 5, text)


class SectionTests(unittest.TestCase):
    TEXT = """
    ## default
    pass
    ## any<swashbuckler & health > 100>
    attack @ boss
    ## any<swashbuckler>
    pass
    ## El Toro
    attack @ weakest
    ## me
    attack @ strongest
    """

    def test_name_then_first_filter_then_default(self):
        enemies = [named(unit(2, THEIRS, (4, 5), health=500)),
                   named(unit(3, THEIRS, (4, 3), health=800), kind=("buccaneer", "boss")),
                   named(unit(4, THEIRS, (3, 4), health=2500))]
        expected = [(unit(7, OURS, (4, 4)), None, ("swashbuckler", "player"), 4),
                    (unit(8, OURS, (3, 5)), "El Toro", ("swashbuckler", "companion"), 2),
                    (unit(9, OURS, (5, 4)), None, ("swashbuckler", "companion"), 3),
                    (unit(10, OURS, (5, 5)), None, ("buccaneer", "companion"), None)]
        ours = [named(u, name, kind) for u, name, kind, _ in expected]
        b = battle([*ours, *enemies], targets=[e.position for e in enemies])
        for i, (*_, gid) in enumerate(expected):
            choice = choose(self.TEXT, b, i)
            self.assertEqual(choice.target and choice.target.gid, gid, i)

    def test_styles_change_the_weights(self):
        b = battle([unit(7, OURS, (4, 4)), unit(2, THEIRS, (4, 5))], targets=[(4, 5)])
        weigh = lambda text: Chooser(parse(text), b, b.plans[0], Memory()).tactics.weights
        self.assertEqual(weigh("style aggressive")["exposure"], 0.15)
        self.assertEqual(weigh("style careful\nweigh exposure 0.7")["exposure"], 0.7)
        self.assertEqual(weigh("## style mine\nweigh kill 9\n## me\nstyle mine")["kill"], 9)
        self.assertEqual(weigh("")["kill"], weigh(DEFAULT)["kill"])


class MistakeTests(unittest.TestCase):
    def test_errors_name_the_line_and_what_is_wrong(self):
        for text, message in {
            "auto\nweigh kil 2": "line 2: unknown weight 'kil'; did you mean 'kill'",
            "avoid any<ripost>": "did you mean 'riposte'",
            "?(self.dodge < 40%) auto": "only health",
            "style foo": "no style called 'foo'",
            "attack @ any<boss": "missing its closing >",
            "?(self.health < 5 auto": "missing its closing )",
            "?(target.health < 5) avoid boss": "cannot depend on a target",
            "attack @": "target is missing",
            "any<boom>": "unknown kind of action",
        }.items():
            with self.assertRaises(PlaystyleError, msg=text) as caught:
                parse(text)
            self.assertIn(message, str(caught.exception))

    def test_unknown_names_are_only_warned_about(self):
        self.assertIn("did you mean 'Mojo Storm'", parse("Mojo Strom @ boss").warnings[0])
        self.assertEqual(parse("## Old Scratch\nnever Doom Mojo!\nauto").warnings, [])
        self.assertEqual(STANDARD.warnings, [])


class FileTests(unittest.TestCase):
    TEXT = "### p1\nauto\n###p2\npass\nweigh kil 1"

    class Client:
        def __init__(self, title, playstyle=None):
            self.title, self.playstyle = title, playstyle

    def test_parts_keep_their_line_numbers(self):
        self.assertEqual(client_part(self.TEXT, 2), "\n\n\npass\nweigh kil 1")
        self.assertEqual(client_part("auto", 3), "auto")
        with self.assertRaisesRegex(PlaystyleError, "line 5"):
            parse(client_part(self.TEXT, 2))

    def test_assigning_to_clients(self):
        first, second, third = self.Client("p1"), self.Client("p2", "old"), self.Client("p3", "old")
        assign(self.TEXT, [first, second, third])
        self.assertEqual(len(first.playstyle.default.lines), 1)
        self.assertEqual(second.playstyle, "old")  # a mistake leaves it as it was
        self.assertIsNone(third.playstyle)

    def test_the_readme_example_is_valid(self):
        path = os.path.join(os.path.dirname(__file__), "..", "..", "README.md")
        with open(path, encoding="utf-8") as f:
            example = f.read().split("### Pirate101 playstyles")[1].split("```")[1]
        self.assertEqual(parse(client_part(example, 1)).warnings, [])


if __name__ == "__main__":
    unittest.main()
