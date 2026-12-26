"""Puts the powers that matter most for the next fight first in the player's list.

A fight deals the player's powers out over its turns, and the game says that "the lower
the number under each slot, the more likely a Power in that slot will appear earlier in
combat".
"""
import time
from collections import Counter
from dataclasses import replace

from loguru import logger

from piratepacer import combat_data
from piratepacer.combat import Ability, Battle, Plan, Tile

from .pirate_crew import FIELD, WORTH_IT
from wizwalker.extensions.wizsprinter.pirate_combat.playstyle import STANDARD_WEIGHTS
from wizwalker.extensions.wizsprinter.pirate_combat.tactics import Memory, Tactics

CHECK_EVERY = 5.0
SHORT = 15         # powers; a list up to this long is dealt nearly whole
HURT = 0.7         # the share of health our side has left, for what healing is worth
SIZE = 8           # of the board to try the powers on
OURS = ((6, 3), (6, 2), (6, 4), (7, 3))
THEIRS = ((2, 1), (2, 2), (2, 5), (2, 6))  # in pairs: powers with an area hit two enemies on average


def chance(slot: int, slots: int) -> float:
    """How likely the power in a slot, counted from 0, is in hand within a fight's first turns.

    Measured over 180 fights. A short list is dealt nearly whole, except for its end; of a
    long one, the first slots come up two times out of three and those past the 20th never."""
    if slots <= SHORT:
        return 0.95 if slot < max(10, slots - 2) else 0.15
    return max(0.0, 0.7 * (1 - (slot / 20) ** 2))


def line_up(foes: list) -> list:
    """As many enemies as the board has room for, in proportion to their shares."""
    total = sum(share for _, share in foes)
    picked, counts = [], Counter()
    for n in range(1, len(THEIRS) + 1):
        behind = max(range(len(foes)), key=lambda i: foes[i][1] / total * n - counts[i])
        counts[behind] += 1
        picked.append(foes[behind][0])
    return picked


def values(player, companions: list, foes: list, powers: list) -> dict:
    """What each power (a template id) is worth when it can be used on these enemies."""
    ours = [player, *companions[:FIELD]]
    units = {}
    for gid, (unit, position) in enumerate(zip(ours, OURS), 1):
        units[gid] = replace(unit, gid=gid, team=1, alliance=1, owner=1, position=position,
                             health=max(1, int(unit.stats.get("MAXHP", 0) * HURT)))
    for gid, (unit, position) in enumerate(zip(line_up(foes), THEIRS), len(units) + 1):
        units[gid] = replace(unit, gid=gid, team=2, alliance=2, owner=0, position=position)
    tiles = [Tile(row * SIZE + column, 0, (row, column)) for row in range(SIZE) for column in range(SIZE)]
    everywhere = [tile.index for tile in tiles]
    plan = Plan(gid=1, planner=0, vector=0, basic=None, moves=everywhere)
    battle = Battle(movie=0, interface=0, state=0, stage=0, turn=1, player=1, units=units, tiles=tiles, plans=[plan])
    tactics = Tactics(battle, plan, Memory(), {**STANDARD_WEIGHTS, "exposure": 0.0})
    found = {}
    for power in powers:
        ability = Ability(entry=0, address=0, power=power, data=combat_data.ability(power), targets=everywhere)
        found[power] = max((option.score for option in tactics._use(ability)), default=0.0)
    return found


class PiratePowers:
    """Keeps one client's powers in the best order for the next fight."""

    def __init__(self, client, crew):
        self.client = client
        self.crew = crew  # a PirateCrew, for the enemies to expect
        self._checked = 0.0
        self._first_order = True

    async def tick(self) -> bool:
        """Whether there was anything to check, as opposed to it not being time yet."""
        now, client = time.monotonic(), self.client
        if now - self._checked < CHECK_EVERY or not await client.in_world() or await client.in_combat():
            return False
        self._checked = now
        powers = await client.powers()
        player = await client.player_unit()
        foes = await self.crew.foes(player.level)
        if not powers or not foes:
            return True
        companions = [m.unit for m in await client.crew() if not (m.busy or m.resting)]
        worth = values(player, companions, foes, [p.template_id for p in powers])
        best = sorted(powers, key=lambda p: -max(0.0, worth[p.template_id]))
        total = lambda order: sum(chance(slot, len(order)) * max(0.0, worth[p.template_id])
                                  for slot, p in enumerate(order))
        if total(best) <= total(powers) * WORTH_IT:
            return True
        if self._first_order:
            self._first_order = False
            logger.info(f"Client {client.title} - The powers' order was: " + ", ".join(p.name for p in powers))
        logger.debug(f"Client {client.title} - Best powers for the next fight: "
                     + ", ".join(f"{p.name} ({worth[p.template_id]:.0f})" for p in best[:6]))
        await client.set_power_order(best)
        return True
