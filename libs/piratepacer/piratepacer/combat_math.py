"""Pirate101's combat formulas, as the client evaluates them.

The constants are CombatConfig.xml's; the shape of each formula comes from the
ability files' value adjustments and the client code that evaluates them.
"""
MIN_ARMOR, MAX_ARMOR = 0.75, 1.25  # the share of armor or resist a hit is reduced by
RATIO_BONUS = 0.125                # per 1.0 of accuracy/dodge above even
MAX_RATIO = 3.0
PRIMARY_BONUS = 0.002              # per point of Strength, Agility or Will
BASE_HIT_CHANCE = 0.75

# (multiplier, chance)
HIT_TIERS = ((0.75, 0.17), (1.0, 0.66), (1.25, 0.17))
CRIT_TIERS = ((1.33, 0.50), (1.66, 0.35), (2.0, 0.15))  # Epic, Super, Mega


def _clamp(value, low, high):
    return max(low, min(high, value))


def average(tiers) -> float:
    return sum(multiplier * chance for multiplier, chance in tiers)


def ratio_bonus(accuracy: float, dodge: float) -> float:
    """What out-aiming the target adds to a power's damage and to crit chance."""
    ratio = _clamp(accuracy / dodge, 1.0, MAX_RATIO) if dodge > 0 else MAX_RATIO
    return (ratio - 1.0) * RATIO_BONUS


def hit_chance(accuracy: float, dodge: float) -> float:
    """For basic attacks. ``dodge`` is what the target has left after movement."""
    return BASE_HIT_CHANCE + _clamp((accuracy - dodge) / 100, -0.7, 0.2)


def damage(base: float, primary: float, *, scale: float = 1.0, tier: float = 1.0,
           bonus: float = 0.0, reduction: float = 0.0, reduction_roll: float = 1.0) -> float:
    """One hit. ``base`` is weapon damage or spell power, ``reduction`` the target's
    armor (physical) or resist (magical), and ``bonus`` a power's ratio_bonus."""
    return base * (1 + PRIMARY_BONUS * primary + bonus) * scale * tier - reduction * reduction_roll
