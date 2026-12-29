"""Pirate101 auto questing.

Every goal comes down to going where the quest arrow points and doing what is
there: walking into the enemy, pressing the interact key, or firing the ship's
broadsides. The arrow points at the next zone's door while the goal is elsewhere,
so travelling needs no handling of its own. Fights on the board are left to auto
combat.
"""
import math
import re
import time

from loguru import logger

from piratepacer.utils import XYZ
from piratepacer.quests import GoalType

from src.pirate_tokens import PirateTokenClearer

NUMBER = re.compile(r"[_ ]?\d+$")
ARRIVED = 50.0         # closer than this to the arrow's target counts as there
REACH = 300.0          # further from it than this, a prompt is for something else
SHIP_REACH = 2000.0    # ships drift, and what they use is large
NEW_TARGET = 500.0     # the arrow moving further than this counts as progress
SETTLE = 2.0           # after a zone change or a fight, before moving again
CLEARING = 15.0        # after leaving a vortex: the ship sails off by itself, and teleporting before leads back in
LANDING = 0.7          # for the prompt to change; much longer and a ship has drifted off
LOST_AFTER = 5         # teleports in a row that led to nothing
WHEEL_TRIES = 2        # before leaving a ship whose wheel cannot be taken
ABOARD_FOR = 45.0      # without progress in a port, while the game has the player on their ship
GOING_HOME = 3.0       # between tries of the skull button, which cools down after every zone
RETHINK = 5.0          # for the client to work out the way again
INTERACT_EVERY = 4.0   # collecting takes a moment, and pressing again cancels it
EXITING = 3.0          # for the zone to change
CLOSING = 1.5          # for a conversation to end
PRESSES = 4            # on one prompt before coming at it again
STEP_BACK = 1.0        # for the server to see the player away from an enemy or a prompt
HUNT_EVERY = 5.0       # for one enemy to take notice before trying the next
APART = 250.0          # from who to talk to, on the side where nobody else is; within REACH
ASIDE = 300.0          # when there is nowhere to step back to
SHIP_ASIDE = 12000.0   # out of reach at sea, and near enough for the enemy to stay loaded
SHIP_BACK = 60000.0    # a stormgate only answers to a ship entering its area, over 30000 wide
GROUP = 1500.0         # how far enemies that fight together stand apart
LOOK_AFTER = 3         # steps at a goal without its enemies before looking for them elsewhere
LOOK_FOR = 2.5         # for the game to load what is around
LOOK_APART = 1500.0    # between the places to look from
LOOK_CLOSER = 400.0    # the least that shrinks to when nothing was found
BOTTLING = 4.0         # for the server to put the ship away or bring it here
STEP_EVERY = 4.0       # with nothing to use: walking into a door the teleport landed short of
PRESS_AGAIN = 2.0      # the cooldown takes a moment to come back from the server
CHASE_EVERY = 4.0      # following a ship out of gun range
ENTERING = 12.0        # a sigil counts down from ten, and moving or pressing again leaves it
STUCK_AFTER = 120.0
HELD_FOR = 15.0         # do not wait longer than this for the game to let go of the player
DEFEATED_WITHIN = 30.0  # losing a fight ends in another zone this soon
HEAL_FOR = 10.0         # give up on a life fountain after this
REPAIRED = 0.95         # a ship repairs itself out of combat, in two to four minutes
BOARDABLE = 0.5         # share of its health at which a ship can be boarded by whoever is close to it
BOARD_BELOW = 0.65      # of our ship, before the enemy boards us. Whoever boards gets the first turn.
REPAIRING = 30.0        # without the ship getting any better, before carrying on
HURT = 0.75             # share of health below which the next fight can wait for a life fountain
BEATEN = 0.01           # health left after a defeat, at most
SINKINGS = 3            # on one quest, before leaving it to the user

DESCRIPTIONS = {
    GoalType.BOUNTY: "defeating enemies",
    GoalType.BOUNTY_COLLECT: "defeating enemies for items",
    GoalType.SCAVENGE: "collecting items",
    GoalType.SCAVENGE_FAKE: "collecting items",
    GoalType.PERSONA: "talking to someone",
    GoalType.WAYPOINT: "going somewhere",
    GoalType.USAGE: "using something",
}

COLLECTING = (GoalType.USAGE, GoalType.SCAVENGE, GoalType.SCAVENGE_FAKE)
PLAYER = 1  # template id
VORTEX = "/Vortexes/"  # in the name of a zone


def _kind(entity) -> str:
    """Things to use for one goal can each have a template, and differ only in the number after their name."""
    return NUMBER.sub("", entity.name)


class PirateQuester:
    def __init__(self, client, advance_dialogue, enemy_names):
        self.client = client
        self.enemy_names = enemy_names
        self.tokens = PirateTokenClearer(client)
        self.advance_dialogue = advance_dialogue  # handles an open conversation; False without one
        self._zone = None
        self._left = ""      # the last zone the player was in
        self._goal = None
        self._target = None
        self._quiet_until = 0.0
        self._arrived = 0.0
        self._acted = 0.0
        self._targeted = 0.0
        self._chased = 0.0
        self._fired = {}  # power -> when
        self._boarded = 0.0
        self._progressed = 0.0
        self._warned = False
        self._hunted = set()
        self._looked = []    # places looked from, once the arrow led to no enemies
        self._apart = LOOK_APART
        self._empty = 0      # steps at the goal without its enemies
        self._steps = 0
        self._adrift = 0  # looks around a dock without the ship at it
        self._presses = 0    # on the prompt here, without anything coming of it
        self._beside = False  # already stepped away from others who answer the same key
        self._from = None    # where the last trip started
        self._entry = None   # where the player came into the zone
        self._landings = 0
        self._unknown_enemy = False
        self._fight = None   # (when it was last seen, its zone)
        self._healed = False  # looked at whether this zone's life fountain is needed
        self._healing_until = 0.0
        self._held_since = None
        self._ship_health = 0.0
        self._repaired_at = None  # when the ship was last seen getting better
        self._using = None        # the kind of thing used last in this zone
        self._skipped = set()     # those of it that are used up or were gone to instead of one
        self._silent = None       # target with one that showed no prompt
        self._homing = False
        self._at_sea = False      # the last fight was between ships
        self._prey = None         # global ID of the quest's ship being fought, while it is still around
        self._powers = None       # of the ship, as last logged
        self._sinkings = (None, 0)  # quest, times

    def _progress(self, now: float):
        self._progressed = now
        self._warned = False
        self._hunted.clear()
        self._looked, self._empty, self._apart = [], 0, LOOK_APART

    async def is_waiting(self, now: float) -> bool:
        """Whether the game is about to start a fight or a dungeon, so stay put."""
        if not (await self.client.is_held() or await self.client.is_sigil_starting()):
            self._held_since = None
            return False
        if self._held_since is None:
            self._held_since = now
        return now - self._held_since < HELD_FOR

    async def tick(self):
        """Take the next step, if it is time for one."""
        client, now = self.client, time.monotonic()
        if not await client.in_world():
            self._zone = None
            return
        if await client.is_freecam():
            return
        zone = await client.zone_name()
        if zone != self._zone:
            self._zone, self._target, self._entry, self._landings = zone, None, None, 0
            self._from, self._healed, self._prey = None, False, None
            self._using = self._silent = None
            self._skipped.clear()
            self._quiet_until = now + (CLEARING if VORTEX in self._left and VORTEX not in zone else SETTLE)
            self._left = zone
            self._progress(now)
        if await client.in_combat():
            await self.tokens.tick(False)  # or its time to get back to the wheel runs out meanwhile
            self._fight, self._at_sea, self._prey = (now, zone), False, None
            self._healing_until, self._healed = 0.0, False
            self._target, self._landings = None, 0
            self._quiet_until = now + SETTLE
            self._progress(now)
            return
        if await self.advance_dialogue(client):
            self._quiet_until = max(self._quiet_until, now + 1.0)
            self._progress(now)
            return
        if self.tokens.busy and await self.tokens.tick(False):
            self._progress(now)
            return
        if await self.is_waiting(now) or now < self._quiet_until:
            return
        if self._entry is None:
            self._entry = await client.body_position()
        if await self._heal(zone, now):
            return

        goal = await client.quest_goal()
        if goal is None:
            if self._goal is not None or not self._warned:
                logger.info(f"Client {client.title} - No active quest to follow.")
            self._goal, self._warned = None, True
            return
        if self._goal is None or (goal.quest_id, goal.goal_id) != (self._goal.quest_id, self._goal.goal_id):
            logger.debug(f"Client {client.title} - Questing: {DESCRIPTIONS.get(goal.type, 'following the quest')}.")
            self._target, self._landings, self._unknown_enemy, self._prey = None, 0, False, None
            self._progress(now)
            changed, self._goal = self._goal is not None, goal
            if changed:
                # Auto Dialogue may have just ended the conversation that did this.
                # Leaving before the game has closed it leaves the player stuck in it.
                self._quiet_until = now + CLOSING
                return
        self._goal = goal
        if goal.zone not in ("", zone) and await client.asks_to_leave():
            logger.debug(f"Client {client.title} - Questing: leaving the dungeon.")
            self._quiet_until = now + EXITING
            await client.leave_dungeon()
            return

        if self._sinkings[0] == goal.quest_id and self._sinkings[1] >= SINKINGS:
            return
        sailing = await client.is_on_ship()
        if sailing:
            self.tokens.lost_wheel = 0
        if await client.is_adrift():
            if await client.is_on_own_ship():
                if self.tokens.lost_wheel >= WHEEL_TRIES:
                    logger.info(f"Client {client.title} - Questing: cannot get back to the wheel, going to Skull Island.")
                    self.tokens.lost_wheel, self._quiet_until = 0, now + GOING_HOME
                    await client.go_home()
                    return
                self.tokens.take_wheel()
            elif not self._warned:
                self._warned = True
                logger.warning(f"Client {client.title} - Auto questing waits: this is another player's ship.")
            return
        if not sailing and now - self._progressed >= ABOARD_FOR and await client.is_on_deck():
            # Neither aboard nor ashore: no prompt shows up anywhere until the player leaves the zone.
            logger.info(f"Client {client.title} - Questing: stuck between ship and dock, going to Skull Island.")
            self._quiet_until = now + GOING_HOME
            await client.go_home()
            return
        # Enemies on the way to the goal's own zone are none of our business.
        hunting = goal.is_defeat and goal.zone in ("", zone)
        wanted = self.enemy_names.template_ids(goal.enemy) if hunting else None
        enemies = await client.entities_of(wanted) if wanted else []
        if hunting and wanted is None:
            enemies = await self._under_arrow(sailing)
        if hunting and wanted is None and not self._unknown_enemy:
            self._unknown_enemy = True
            logger.warning(f"Client {client.title} - Auto questing does not know which enemies this goal wants "
                           f"({goal.enemy or 'unnamed'}), so it only goes after those the arrow points at.")
        if sailing and self._prey is not None and all(e.gid != self._prey for e in enemies):
            # Ships move, and a hurt one that is left heals to full: stay with it until it
            # is sunk, boarded or gone, even when the arrow or the enemy list lose it.
            prey = next((e for e in await client.entities() if e.gid == self._prey), None)
            if prey is None:
                self._prey = None
            else:
                enemies = enemies + [prey]
        if sailing and await self._repair(enemies, now):
            return
        if enemies:
            self._target, self._landings = None, 0
            if sailing:
                self._fight, self._at_sea = (now, zone), True
            if not sailing and all(e.gid in self._hunted for e in enemies):
                enemies = enemies + await self._group_of(enemies)
            if not (sailing and await self._fire(enemies, now)):
                here = await client.body_position()
                away = XYZ(here.x + SHIP_ASIDE, here.y, here.z) if sailing else self._entry
                await self.hunt(enemies, now, away)
        else:
            await self._approach(hunting, sailing, now)
        if now - self._progressed >= STUCK_AFTER and not self._warned:
            self._warned = True
            logger.warning(
                f"Client {client.title} - Auto questing has made no progress for "
                f"{STUCK_AFTER / 60:.0f} minutes. This goal may need a hand."
            )

    async def _heal(self, zone: str, now: float) -> bool:
        """Use the life fountain of the zone the player wakes up in after a lost fight,
        or comes through badly hurt."""
        client = self.client
        if self._fight is None and not self._healing_until and self._healed:
            return False
        vitals = await client.vitals()
        if not (self._healed or self._healing_until) and (self._fight is None or self._fight[1] == zone):
            self._healed = True  # once per visit or fight, whether it works or not
            if vitals.health_share < HURT and await client.life_fountain() is not None:
                logger.info(f"Client {client.title} - Questing: hurt, going to the life fountain.")
                self._healing_until, self._acted = now + HEAL_FOR, 0.0
        if self._fight is not None:
            fought_at, fight_zone = self._fight
            if now - fought_at > DEFEATED_WITHIN:
                self._fight = None
            elif zone != fight_zone:
                self._fight = None
                if self._at_sea and vitals.health_share <= BEATEN and self._goal is not None:
                    self._sunk(self._goal.quest_id)
                if vitals.health_share < 1 and await client.life_fountain() is not None:
                    logger.info(f"Client {client.title} - Questing: defeated, going to the life fountain.")
                    self._healing_until, self._acted = now + HEAL_FOR, 0.0
        if vitals.health_share >= 1:
            self._healing_until = 0.0
        if not self._healing_until:
            return False
        fountain = await client.life_fountain()
        if fountain is None or now >= self._healing_until:
            logger.warning(f"Client {client.title} - Questing: the life fountain did not heal, carrying on.")
            self._healing_until = 0.0
            return False
        if (await client.body_position()).distance(fountain.position) > REACH:
            self._arrived = now
            await client.teleport(fountain.position)
        elif now - self._arrived >= LANDING and now - self._acted >= INTERACT_EVERY and await client.can_interact():
            self._acted = now
            await client.interact()
        return True

    def _sunk(self, quest_id: int):
        times = self._sinkings[1] + 1 if self._sinkings[0] == quest_id else 1
        self._sinkings = (quest_id, times)
        if times >= SINKINGS:
            logger.error(f"Client {self.client.title} - Auto questing stopped: this quest's ship fight was lost "
                         f"{times} times. The ship may need better equipment. Turn Auto Questing "
                         "off and on to try again.")

    async def _repair(self, enemies, now: float) -> bool:
        """Wait for a damaged ship to repair itself, unless it is fighting one of these."""
        fight, vitals = await self.client.ship_fight(), await self.client.vitals()
        target = next((e for e in enemies if e.gid == self._prey), None)
        if target is None and fight is not None and fight.can_target:
            target = next((e for e in enemies if e.gid == fight.target), None)
        # The game targets the next ship by itself once one is sunk.
        if target is not None and (vitals.ship_share > BOARD_BELOW or await self.client.hull_share(target) < 1):
            self._repaired_at = None
            return False
        if not vitals.max_ship_health or vitals.ship_share >= REPAIRED:
            self._repaired_at = None
            return False
        if self._repaired_at is None:
            logger.debug(f"Client {self.client.title} - Questing: waiting for the ship to repair itself "
                         f"({vitals.ship_health:.0f}/{vitals.max_ship_health:.0f}).")
            self._repaired_at = now
        elif vitals.ship_health < self._ship_health:
            self._repaired_at = now - REPAIRING  # under attack
        elif vitals.ship_health > self._ship_health:
            self._repaired_at = now
            self._progress(now)
        self._ship_health = vitals.ship_health
        if now - self._repaired_at >= REPAIRING:
            return False
        await self._anchor()  # every time: a ship leaving a dock sets off by itself, and the wind carries it away
        return True

    async def _anchor(self):
        """Stop the ship in the nearest windlane that enemy ships stay away from, or right here without one."""
        client, here = self.client, await self.client.body_position()
        ships = [(e.position, self.enemy_names.pulls[template_id].range + SHIP_ASIDE)
                 for e, template_id in await client.entities_with_templates()
                 if self.enemy_names.pulls.get(template_id) and self.enemy_names.pulls[template_id].is_ship]
        spots = [(point.distance(here), lane.reach, point) for lane in await client.windlanes()
                 for point in lane.points if all(point.distance(ship) > reach for ship, reach in ships)]
        if spots:
            away, reach, point = min(spots, key=lambda spot: spot[0])
            if away > reach:
                logger.debug(f"Client {client.title} - Questing: anchoring in the windlane at {point}.")
                self._target, self._landings = None, 0
                await client.teleport(point)
        await client.stop_ship()

    async def _fire(self, enemies, now: float) -> bool:
        """Fight the targeted ship if it is one of these. False when it is not."""
        client = self.client
        fight = await client.ship_fight()
        if fight is None:
            return False
        enemy = next((e for e in enemies if e.gid == fight.target), None)
        if enemy is None or not fight.can_target:
            if self._hunted and now - self._targeted >= 1.0:
                self._targeted = now
                await client.next_ship_target(fight)
            return False
        self._prey = enemy.gid
        if fight.powers != self._powers:
            self._powers = fight.powers
            logger.debug(f"Client {client.title} - Questing: the ship's powers are {fight.powers}, "
                         f"ready: {fight.ready}.")
        if not fight.in_range:
            if now - self._chased >= CHASE_EVERY:
                self._chased = now
                await client.teleport(enemy.position)
            return True
        if (await client.vitals()).ship_share <= BOARD_BELOW and await client.hull_share(enemy) <= BOARDABLE:
            if enemy.gid in await client.prompt_owners():
                if now - self._boarded >= PRESS_AGAIN:
                    logger.debug(f"Client {client.title} - Questing: boarding {enemy.name}.")
                    self._boarded = now
                    await client.interact()
            elif now - self._chased >= CHASE_EVERY:
                logger.debug(f"Client {client.title} - Questing: going to {enemy.name} to board it.")
                self._chased = now
                await client.teleport(enemy.position)
        for power in fight.ready:
            if now - self._fired.get(power, -PRESS_AGAIN) >= PRESS_AGAIN:
                if await client.use_ship_power(fight, power):
                    self._fired[power] = now
                else:
                    logger.debug(f"Client {client.title} - Questing: the client would not use ship power {power}.")
        if not fight.ready:
            await self.tokens.tick(True)
        self._progress(now)
        return True

    async def _go(self, target, now: float):
        self._landings += 1
        if self._landings > LOST_AFTER:
            # The arrow keeps its last position when the client finds no way from
            # here, so go back to where it had one and let it look again.
            logger.debug(f"Client {self.client.title} - Questing: the arrow led nowhere ({target}), starting over.")
            self._target, self._landings = None, 0
            self._quiet_until = now + RETHINK
            await self.client.teleport(self._entry)
            return
        logger.debug(f"Client {self.client.title} - Questing: teleporting to {target}.")
        await self.client.teleport(target)

    async def _approach(self, hunting: bool, sailing: bool, now: float):
        client = self.client
        if sailing and self._goal.is_anywhere:
            # Every world has a tavern cellar, and which is nearest changes on each side of a
            # stormgate, so the arrow leads back and forth. Skull Island's is always the same way.
            if not self._homing:
                logger.debug(f"Client {client.title} - Questing: any tavern cellar will do, going to Skull Island's.")
            self._homing = True
            self._quiet_until = now + GOING_HOME
            await client.stop_ship()
            await client.go_home()
            return
        self._homing = False
        target = await client.quest_position()
        if not (target.x or target.y or target.z):
            # The arrow only leads to the door of a tavern cellar: companions to promote wait in all of them.
            person = next((e for e in await client.entities() if e.gid == self._goal.object_id), None)
            if person is None:
                return  # the helper has not found a way yet
            target = person.position
        if self._looked:
            if not hunting and await self._go_to_another(self._looked[0], now):
                return
            # Not even when the arrow moves: without enemies loaded it only leads to
            # some place near the player.
            await self._look_around(now)
            return
        moved = self._target is None or target.distance(self._target) > ARRIVED
        if moved:
            if self._target is not None and target.distance(self._target) > NEW_TARGET:
                self._progress(now)
            self._target, self._arrived, self._acted, self._presses = target, now, 0.0, 0
            self._beside = False
            here = await client.body_position()
            if here.distance(target) > ARRIVED:
                self._from = here
                await self._go(target, now)
            return

        waited = now - self._arrived
        if waited < LANDING:
            return
        away = (await client.body_position()).distance(target)
        # The prompt at a dock without the player's ship boards somebody else's.
        travelling = not sailing and self._goal.zone not in ("", self._zone)
        if travelling and away <= REACH and await client.is_ship_missing(target):
            self._adrift += 1
            self._quiet_until = now + LANDING
            if self._adrift > 2:  # not merely still loading
                self._adrift, self._quiet_until = 0, now + BOTTLING
                if await client.fetch_ship():
                    logger.info(f"Client {client.title} - Questing: the ship is not at this dock, bringing it here.")
            return
        self._adrift = 0
        if (away <= (SHIP_REACH if sailing else REACH) and await client.can_interact()
                and not await client.is_shop_prompt(target)):
            if await client.enter_dungeon():
                logger.debug(f"Client {client.title} - Questing: entering the dungeon.")
                self._acted, self._landings, self._quiet_until = now, 0, now + ENTERING
            elif await client.pick_quest(self._goal.quest_id):
                logger.debug(f"Client {client.title} - Questing: picking this quest from the menu.")
                self._acted, self._landings, self._presses = now, 0, 0
            elif now - self._acted >= INTERACT_EVERY:
                self._acted, self._landings = now, 0
                if not (sailing or self._beside):
                    spot = await self._apart_from_others(target)
                    if spot is not None:
                        logger.debug(f"Client {client.title} - Questing: somebody else is in reach too, stepping aside.")
                        self._beside, self._acted = True, now - INTERACT_EVERY + LANDING
                        await client.teleport(spot)
                        return
                self._presses += 1
                if self._presses > PRESSES:
                    # The server may still have the player where this trip started.
                    logger.debug(f"Client {client.title} - Questing: nothing happens here, coming back to it.")
                    self._target, self._beside, self._quiet_until = None, False, now + STEP_BACK
                    await client.teleport(self._away(target, sailing))
                else:
                    self._using = await self._used_at(target) or self._using
                    await client.interact()
        elif away > ARRIVED:
            # Drifted or pushed off, or the server only now finished moving the player
            # through a door: leaving a ship ends at the prompt to board it again.
            self._arrived = now
            if hunting:
                self._landings = 0  # waiting for enemies to appear
            await self._go(target, now)
        elif sailing:
            if now - max(self._arrived, self._acted) >= STEP_EVERY:
                if await self._go_to_another(target, now):
                    return
                logger.debug(f"Client {client.title} - Questing: no prompt for the ship here, coming back to it.")
                self._target, self._landings, self._quiet_until = None, 0, now + STEP_BACK
                await client.teleport(self._away(target, sailing))
        elif now - self._acted >= STEP_EVERY:
            if not hunting and await self._go_to_another(target, now):
                return
            self._acted = now
            self._steps += 1
            self._empty += hunting
            if self._empty > LOOK_AFTER:
                logger.debug(f"Client {client.title} - Questing: no enemies here, looking around for them.")
                self._looked = [target]
                await self._look_around(now)
            elif self._steps % 2 or hunting:
                before = await client.body_position()
                await client.tap_key("W", 0.3)
                if hunting and before.distance(await client.body_position()) < 1:
                    # Keys do not always reach a window in the background, and the
                    # arrow only leads on once the player has moved.
                    self._target, self._landings, self._quiet_until = None, 0, now + STEP_BACK
                    await client.teleport(self._away(target))
            else:
                # Prompts only appear for somebody coming closer, and this one may
                # have become available after the player was already here.
                logger.debug(f"Client {client.title} - Questing: nothing to do here yet, coming back to it.")
                self._target, self._landings, self._quiet_until = None, 0, now + STEP_BACK
                await client.teleport(self._entry if self._entry.distance(target) > REACH else self._away(target))

    async def _apart_from_others(self, target):
        """Where only what is at the target answers the interact key, or None if nothing
        else does. The game decides who gets it, and that can be the other one every time."""
        owners = await self.client.prompt_owners()
        if len(owners) < 2:
            return None
        inside = [e.position for e in await self.client.entities() if e.gid in owners]
        others = [p for p in inside if p.distance(target) > ARRIVED]
        if not others or len(others) == len(inside):
            return None
        other = min(others, key=target.distance)
        x, y = target.x - other.x, target.y - other.y
        length = math.hypot(x, y)
        if not length:
            return None
        return XYZ(target.x + x / length * APART, target.y + y / length * APART, target.z)

    async def _used_at(self, target):
        """The kind of thing the prompt at the target is for."""
        owners = await self.client.prompt_owners()
        return next((_kind(e) for e, _ in await self.client.entities_with_templates()
                     if e.gid in owners and e.position.distance(target) <= SHIP_REACH), None)

    async def _go_to_another(self, target, now: float) -> bool:
        """The arrow leads to the nearest place for something to collect, whether it is there
        or somebody just took it. Near another one it leads to that."""
        other = await self._other_than(target)
        if other is None:
            if not self._looked:
                return False
            await self._look_around(now)
            return True
        logger.debug(f"Client {self.client.title} - Questing: it is gone from here, going to another one.")
        self._skipped.add(other.gid)
        self._looked = []
        self._target, self._landings, self._quiet_until = None, 0, now + STEP_BACK
        await self.client.teleport(other.position)
        return True

    async def _other_than(self, target):
        """The nearest thing like the one to use at the target, when that is missing or used up."""
        if self._goal.type not in COLLECTING or self._goal.zone not in ("", self._zone):
            return None
        things = await self.client.entities_with_templates()
        here = [(e, template_id) for e, template_id in things if e.position.distance(target) <= ARRIVED]
        if self._using is None:
            self._using = next((_kind(e) for e, template_id in here if template_id != PLAYER
                                and sum(_kind(e) == _kind(other) for other, _ in things) > 1), None)
        spent = {e.gid for e, _ in here if _kind(e) == self._using}
        if spent and (self._silent is None or self._silent.distance(target) > ARRIVED):
            self._silent = target  # it may only want somebody coming closer
            return None
        self._skipped |= spent
        left = [e for e, _ in things if _kind(e) == self._using and e.gid not in self._skipped]
        if not left and await self.client.is_on_ship():
            self._skipped.clear()
        elif not left and self._using is not None and not self._looked:
            logger.debug(f"Client {self.client.title} - Questing: none left here, looking around for more.")
            self._looked = [target]
        return min(left, key=lambda e: e.position.distance(target), default=None)

    def _away(self, target, sailing=False) -> XYZ:
        """Where to come at the target from again. The player may have been on it from the start."""
        if sailing:
            return XYZ(target.x + SHIP_BACK, target.y, target.z)
        return self._from or XYZ(target.x + ASIDE, target.y, target.z)

    async def _under_arrow(self, sailing: bool) -> list:
        """The enemies the arrow points at, for goals that call theirs by a name of their own.
        At sea that is a ship, and the others of its class sail with it."""
        target = await self.client.quest_position()
        around = [(e, t) for e, t in await self.client.entities_with_templates() if t in self.enemy_names.pulls]
        if not sailing:
            return [e for e, t in around if e.position.distance(target) <= ARRIVED]
        ships = [(e, t) for e, t in around if self.enemy_names.pulls[t].is_ship]
        pointed = min(ships, key=lambda ship: ship[0].position.distance(target), default=None)
        if pointed is None or pointed[0].position.distance(target) > SHIP_REACH:
            return []
        return [e for e, t in ships if t == pointed[1]]

    async def _group_of(self, enemies) -> list:
        """The other enemies next to these. A group can start its fight at only some of them."""
        wanted = {e.gid for e in enemies}
        return [e for e, template_id in await self.client.entities_with_templates()
                if e.gid not in wanted and template_id in self.enemy_names.pulls
                and any(e.position.distance(other.position) <= GROUP for other in enemies)]

    async def _look_around(self, now: float):
        """Go to the nearest part of the zone not seen yet. Enemies only load close by."""
        here = await self.client.body_position()
        places = [e.position for e in await self.client.entities() if "Camera" not in e.name
                  and all(e.position.distance(seen) >= self._apart for seen in self._looked)]
        if not places:
            self._apart = max(self._apart / 2, LOOK_CLOSER)
            self._looked, self._empty, self._target = [], 0, None  # start over from the goal
            self._skipped.clear()
            return
        place = min(places, key=here.distance)
        self._looked.append(place)
        self._quiet_until = now + LOOK_FOR
        await self.client.teleport(place)
        await self.client.tap_key("W", 0.5)  # some only appear once somebody walks in

    async def hunt(self, enemies, now: float, away):
        """Go to the nearest of these enemies that has not been tried yet. An enemy only
        notices somebody coming closer, so when already there this goes ``away`` first."""
        if now < self._quiet_until or self._hunted and now - self._chased < HUNT_EVERY:
            return
        self._chased = now
        left = [e for e in enemies if e.gid not in self._hunted]
        if not left:
            self._hunted.clear()
            left = enemies
        here = await self.client.body_position()
        nearest = min(left, key=lambda e: e.position.distance(here))
        if nearest.position.distance(here) < ARRIVED and away.distance(here) > ARRIVED:
            self._chased, self._quiet_until = now - HUNT_EVERY, now + STEP_BACK
            await self.client.teleport(away)
            return
        self._hunted.add(nearest.gid)
        logger.debug(f"Client {self.client.title} - going to {nearest.name}.")
        await self.client.teleport(await nearest.location())
