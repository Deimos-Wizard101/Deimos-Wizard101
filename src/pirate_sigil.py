"""Pirate101 auto sigil: run the dungeon behind a sigil over and over.

As on Wizard101, a quest that moves on when the player enters is followed until
it leads back out. Otherwise the enemies near the entrance are all there is to it.
"""
import math
import time

from loguru import logger

from piratepacer.utils import XYZ

from src.pirate_questing import ENTERING, EXITING, INTERACT_EVERY, LANDING, REACH, SETTLE, STEP_BACK, STEP_EVERY

ON_SIGIL = 100.0
CLEARED = 4.0                 # without an enemy in sight; the next ones may still be appearing
BEHIND = (300.0, 450.0, 600.0, 750.0, 900.0)  # the way out is behind where the player came in
LOOK = 2.0                    # for the zone to change
LOST_AFTER = 5                # rounds of looking for the way out


class PirateSigilFarmer:
    def __init__(self, client, quester, enemies, drink):
        self.client = client
        self.quester = quester
        self.enemies = enemies  # EnemyNames
        self.drink = drink      # takes a potion if one is needed; whether to wait for it
        self._sigil = None      # (zone, position)
        self._goal = None       # when entering
        self._dungeon = None    # the zone behind the sigil
        self._away = None       # where the dungeon lets the player out
        self._start = None      # position and yaw on coming in
        self._runs = 0
        self._quiet_until = 0.0
        self._arrived = 0.0
        self._acted = 0.0
        self._seen = 0.0        # an enemy
        self._steps = 0
        self._warned = False

    @staticmethod
    def _key(goal):
        return goal and (goal.quest_id, goal.goal_id)

    def _warn(self, text: str):
        if not self._warned:
            self._warned = True
            logger.warning(f"Client {self.client.title} - Auto sigil: {text}")

    async def tick(self):
        """Take the next step, if it is time for one."""
        client, now = self.client, time.monotonic()
        if not await client.in_world() or await client.is_freecam():
            return
        zone = await client.zone_name()
        if self._sigil is None:
            position = await client.dungeon_sigil()
            if position is None:
                return
            self._sigil = (zone, position)
            logger.info(f"Client {client.title} - At a sigil, farming it.")
        if await client.in_combat():
            self._seen, self._steps = now, 0
            await self.quester.tick()  # which remembers the fight
            return
        if zone == self._sigil[0]:
            if self._dungeon is not None:
                self._runs += 1
                self._away = await client.body_position()
                self._dungeon = None
                self._quiet_until = now + SETTLE
                logger.info(f"Client {client.title} - Auto sigil: {self._runs} runs done.")
            await self._enter(now)
        else:
            await self._run(zone, now)

    async def _enter(self, now: float):
        client = self.client
        if (await self.quester.advance_dialogue(client) or await self.quester.is_waiting(now)
                or now < self._quiet_until):
            return
        self._warned = False
        position = self._sigil[1]
        if (await client.body_position()).distance(position) > ON_SIGIL:
            self._arrived, self._acted = now, 0.0
            self._quiet_until = now + LANDING
            await client.teleport(position)
        elif now - self._arrived < LANDING or await self.drink():
            return
        else:
            goal = self._key(await client.quest_goal())
            if await client.enter_dungeon():
                self._goal = goal
                self._quiet_until = now + ENTERING
                logger.debug(f"Client {client.title} - Auto sigil: entering the dungeon.")
            elif now - self._acted >= INTERACT_EVERY and await client.can_interact():
                self._acted, self._goal = now, goal
                await client.interact()
            elif (now - max(self._arrived, self._acted) >= STEP_EVERY and self._away is not None
                    and self._away.distance(position) > REACH):
                # The prompt only appears for somebody coming closer.
                self._quiet_until = now + STEP_BACK
                await client.teleport(self._away)

    async def _run(self, zone: str, now: float):
        client = self.client
        if self._dungeon is None:
            self._dungeon, self._steps, self._warned = zone, 0, False
            self._start = (await client.body_position(), (await client.orientation()).yaw)
            self._seen = self._quiet_until = now + SETTLE
        goal = self._key(await client.quest_goal())
        if goal is not None and goal != self._goal:
            await self.quester.tick()
            return
        if zone != self._dungeon:
            self._warn("this is neither the dungeon nor the zone of the sigil. "
                       "It carries on once you are back at the sigil's zone.")
            return
        if (await self.quester.advance_dialogue(client) or await self.quester.is_waiting(now)
                or now < self._quiet_until):
            return
        pulls = self.enemies.pulls
        found = [e for e, template_id in await client.entities_with_templates()
                 if template_id in pulls and not pulls[template_id].is_ship]
        if found:
            self._seen, self._steps = now, 0
            await self.quester.hunt(found, now, self._start[0])
        elif now - self._seen >= CLEARED:
            await self._leave(goal, now)

    async def _leave(self, goal, now: float):
        client = self.client
        if await client.asks_to_leave():
            self._quiet_until = now + EXITING
            await client.leave_dungeon()
            return
        if goal is not None:
            await self.quester.tick()  # the quest is elsewhere, so its arrow leads out
            return
        if self._steps >= LOST_AFTER * len(BEHIND):
            self._warn("could not find the way out of this dungeon, please leave it by hand.")
            return
        if self._steps and await client.can_interact():
            await client.interact()
        else:
            (x, y, z), yaw = self._start
            back = BEHIND[self._steps % len(BEHIND)]
            await client.teleport(XYZ(x + math.sin(yaw) * back, y + math.cos(yaw) * back, z))
        self._steps += 1
        self._quiet_until = now + LOOK
