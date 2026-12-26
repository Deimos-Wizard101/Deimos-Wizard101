"""Keeps the companions that should fight next available, and optionally picks them.

A fight takes the first companions in the player's order that are not on bed rest,
and a defeated one goes on it for hours. So the best ones soon stay behind, although
a wound costs far less than fighting with somebody many levels lower.
"""
import math
import time

from loguru import logger

from piratepacer import combat_data
from piratepacer.combat import Unit

from wizwalker.extensions.wizsprinter.pirate_combat.tactics import strike

FIELD = 3           # companions that join a fight the player is in alone
CHECK_EVERY = 2.0
MAX_TRIES = 3       # to get one off bed rest, before leaving it there
LONG_FIGHT = 5      # turns; surviving for longer is not worth more
REACTION = 0.25     # how often a talent's attack is set off per turn
TIGHT = 5.5         # tiles between the sides, on average; with less, everybody is soon in reach
FALLS = 0.1         # how often per turn a companion falls that is as healthy as this:
HEALTHY = 0.65      # its health compared to that of the enemies
ROOM = 0.3          # how much less exposed everybody is on a wide board
WORTH_IT = 1.05     # how much better a selection has to be to change the order for it
RANGED, MAGIC = "musketeer", "witchdoctor"
# Whom to expect when nothing says who the next fight is against.
ANYBODY = {class_id: 1.0 for class_id in (656671, 656672, 656673, 656674, 656675)}


def _attack(unit) -> dict:
    category = {RANGED: "ranged", MAGIC: "magic"}.get(unit.class_name, "melee")
    return combat_data.BASIC_ATTACKS[category]


def _openness(board) -> float:
    """From 0 on a board where both sides start in each other's reach to 1 on a wide one."""
    return min(1.0, max(0.0, board.gap - TIGHT)) if board is not None else 0.5


def risk(unit, foes: list, board=None) -> float:
    """The chance that a companion falls in any one turn.

    Fitted to 3000 turns of recorded fights, where nothing told as much as its health, wounds
    taken off: with a quarter less of it, a companion falls more than twice as often. Those
    who walk up to the enemy did not fall more often than others as healthy."""
    health = sum(foe.stats["MAXHP"] * share for foe, share in foes) / sum(share for _, share in foes)
    exposed = (1 - ROOM * _openness(board)) * HEALTHY * health / max(1, unit.health)
    return 1 - math.exp(-FALLS * exposed ** 3)


def rating(unit, foes: list, board=None) -> float:
    """The damage a companion should get to do to these enemies, (unit, share) each.

    One likely to fall counts for less than the turns it misses: the enemies turn on the
    others, and another wound weakens it in every fight until it is healed."""
    dealt = 0.0
    total = sum(share for _, share in foes)
    melee = _attack(unit)["category"] == "melee"
    distances = board.distances if board is not None else ()
    for foe, share in foes:
        attacks = strike(unit, foe, _attack(unit)).expected
        for template_id, rank in unit.talents:
            for trigger in combat_data.talent_triggers(template_id, rank):
                answer = combat_data.ability(trigger.get("ability")) or {}
                if answer.get("damage") and trigger.get("on"):
                    often = REACTION
                    if "AT_ENTER" in trigger["on"] and distances:
                        # Only sets off on enemies that come into reach, so not on those that start in it.
                        reach = 1 if answer["category"] in ("melee", "aura") else unit.stats.get("ATTACKRANGE", 1)
                        often *= sum(d > reach for d in distances) / len(distances)
                    attacks += often * trigger.get("chance", 1.0) * strike(unit, foe, answer).expected
        dealt += attacks * share / total
    stands = 1 - risk(unit, foes, board)
    turns = sum(stands ** turn for turn in range(LONG_FIGHT))
    if melee:
        turns = max(0.0, turns - 0.5)  # spent walking up to them
    return dealt * turns * stands ** LONG_FIGHT


class PirateCrew:
    """Looks after one client's companions between fights."""

    def __init__(self, client, enemies, boards):
        self.client = client
        self.enemies = enemies
        self.boards = boards  # a ZoneBoards
        self._checked = 0.0
        self._tries = {}
        self._first_order = True

    async def foes(self, level: int) -> list:
        """Whom to expect in the next fight, (unit, share) each."""
        goal = await self.client.quest_goal()
        found = self.enemies.crew(goal.enemy, level) if goal is not None and goal.enemy else []
        found = found or [(class_id, stats, share) for class_id, share in ANYBODY.items()
                          if (stats := self.enemies.class_stats(class_id, level))]
        return [(Unit(gid=0, team=1, alliance=1, health=int(stats.get("MAXHP", 0)), position=(0, 0),
                      stats=stats, class_id=class_id, level=level), share) for class_id, stats, share in found]

    async def board(self):
        """The board to expect the next fight on, or None if there is no telling."""
        client, goal = self.client, await self.client.quest_goal()
        here = await client.zone_name()
        zone = goal.zone if goal is not None and goal.zone else here
        found = self.boards.zone(zone)
        if found:
            if goal is not None and zone == here and goal.is_defeat:
                target = await client.quest_position()
                return min(found, key=lambda board: board.position.distance(target))
            return sorted(found, key=lambda board: board.gap)[len(found) // 2]
        if "/Skyways/" not in zone:
            return None
        deck = self.enemies.deck(await client.own_ship_template())
        if deck is None or goal is None:
            return deck
        # Flocks come aboard; to fight a crew one boards its ship.
        others = [self.enemies.deck(i) for i in self.enemies.template_ids(goal.enemy) or ()]
        other = next((board for board in others if board is not None), None)
        return deck.beside(other) if other is not None else deck

    async def tick(self, use_wounded: bool, pick: bool) -> bool:
        """Whether there was anything to check, as opposed to it not being time yet."""
        now = time.monotonic()
        client = self.client
        if not (use_wounded or pick) or now - self._checked < CHECK_EVERY:
            return False
        if not await client.in_world() or await client.in_combat():
            return False
        self._checked = now
        crew = await client.crew()
        self._tries = {m.companion.gid: self._tries.get(m.companion.gid, 0) for m in crew if m.resting}
        ready = [m for m in crew if not m.busy and (
            not m.resting or use_wounded and self._tries[m.companion.gid] < MAX_TRIES)]
        if pick:
            ready = await self._pick(crew, ready)
        for member in ready[:FIELD]:
            if member.resting:
                gid = member.companion.gid
                logger.debug(f"Client {client.title} - Taking {member.companion.name} off bed rest "
                             f"(wounds: {member.wounds}).")
                await client.end_rest(member.companion)
                self._tries[gid] += 1
                if self._tries[gid] == MAX_TRIES:
                    logger.error(f"Client {client.title} - {member.companion.name} does not get off bed rest.")
        return True

    async def _pick(self, crew: list, ready: list) -> list:
        """``ready`` with the best ones for the next fight first, which the game is told too."""
        foes = await self.foes(max((m.unit.level for m in crew), default=1))
        if not foes:
            return ready
        board = await self.board()
        ratings = {m.companion.gid: rating(m.unit, foes, board) for m in ready}
        best = sorted(ready, key=lambda m: -ratings[m.companion.gid])
        worth = lambda members: sum(ratings[m.companion.gid] for m in members[:FIELD])
        if worth(best) <= worth(ready) * WORTH_IT:
            return ready
        client = self.client
        if self._first_order:
            self._first_order = False
            logger.info(f"Client {client.title} - The companions' order was: "
                        + ", ".join(m.companion.name for m in crew))
        logger.debug(f"Client {client.title} - Best companions for the next fight: " + ", ".join(
            f"{m.companion.name} ({ratings[m.companion.gid]:.0f})" for m in best[:FIELD])
            + (f" on a board of {len(board.walkable)} tiles, {board.gap:.1f} apart" if board is not None else ""))
        await client.set_companion_order([m.companion for m in best[:FIELD]])
        return best
