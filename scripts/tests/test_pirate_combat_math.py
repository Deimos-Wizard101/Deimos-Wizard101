"""Pirate101 combat formulas against damage the r816418 client reported in a fight."""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "libs", "piratepacer"))

from piratepacer.combat_math import (  # noqa: E402
    CRIT_TIERS, HIT_TIERS, MAX_ARMOR, MIN_ARMOR, average, damage, hit_chance, ratio_bonus,
)

CAPTAIN = dict(dodge=106, armor=94, resist=50)
SOLDIER_2 = dict(dodge=131, armor=87, resist=37)
SOLDIER_3 = dict(dodge=133, armor=92, resist=0)
PROP = dict(dodge=0, armor=0, resist=0)
SMITE = dict(base=453, primary=105, accuracy=214, kind="armor")
BURST = dict(base=687, primary=102, accuracy=159, kind="resist", scale=1.5)
MORMO = dict(base=262, primary=102, kind="resist")
TORO = dict(base=424, primary=102, kind="armor")
PLAYER = dict(base=277, primary=105, kind="resist")
SCRATCH = dict(base=277, primary=103, kind="resist")

# attack, target, tier, damage shown by the client
SEEN = [
    (SMITE, PROP, 1.0, 661), (SMITE, CAPTAIN, 1.0, 505), (SMITE, SOLDIER_2, 1.0, 496),
    (SMITE, SOLDIER_3, 1.0, 472), (MORMO, SOLDIER_3, 1.0, 315), (TORO, SOLDIER_2, 1.0, 413),
    (PLAYER, SOLDIER_3, 1.0, 335), (SCRATCH, PROP, 1.0, 334), (SCRATCH, CAPTAIN, 1.0, 273),
    (BURST, CAPTAIN, 1.0, 1248), (BURST, SOLDIER_2, 1.0, 1227), (BURST, SOLDIER_3, 1.0, 1265),
    # what then landed
    (MORMO, SOLDIER_3, 2.0, 630), (TORO, SOLDIER_2, 2.0, 929),
    (PLAYER, SOLDIER_3, 1.33, 445), (SCRATCH, CAPTAIN, 1.33, 397),
]


class DamageTests(unittest.TestCase):
    def test_recorded_hits_fall_in_the_armor_roll(self):
        for attack, target, tier, seen in SEEN:
            bonus = ratio_bonus(attack["accuracy"], target["dodge"]) if "accuracy" in attack else 0
            low, high = (damage(attack["base"], attack["primary"], scale=attack.get("scale", 1.0),
                                tier=tier, bonus=bonus, reduction=target[attack["kind"]],
                                reduction_roll=roll) for roll in (MAX_ARMOR, MIN_ARMOR))
            with self.subTest(seen=seen):
                self.assertLessEqual(int(low), seen)
                self.assertGreaterEqual(high, seen)


class ChanceTests(unittest.TestCase):
    def test_hit_chance_is_capped(self):
        self.assertAlmostEqual(hit_chance(100, 100), 0.75)
        self.assertAlmostEqual(hit_chance(300, 0), 0.95)
        self.assertAlmostEqual(hit_chance(0, 300), 0.05)

    def test_tiers_cover_every_roll(self):
        for tiers in (HIT_TIERS, CRIT_TIERS):
            self.assertAlmostEqual(sum(chance for _, chance in tiers), 1.0)
        self.assertAlmostEqual(average(HIT_TIERS), 1.0)


if __name__ == "__main__":
    unittest.main()
