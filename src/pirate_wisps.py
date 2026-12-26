"""Picks up health and mana wisps when the player is low, away from enemies that would start a fight."""
import math
import time

from loguru import logger

from piratepacer.utils import XYZ

NEEDED = 0.9          # look for wisps below this share of the maximum
SHIP_BOARDED = 0.5    # enemy ships board a ship with less than this share of its health
STAY = 1.5            # for the server to notice the player near the wisp
TRY_AGAIN = 60.0      # before going back to the same wisp
SETTLE = 2.0          # after a zone change or a fight
MARGIN = {False: 150.0, True: 2000.0}  # on land, at sea: enemies move around


class PirateWispCollector:
    def __init__(self, client, enemies):
        self.client = client
        self.enemies = enemies  # EnemyNames
        self.busy = False       # away from where the player was
        self._zone = None
        self._quiet_until = 0.0
        self._visited = {}      # wisp -> when
        self._from = None
        self._until = 0.0

    def _reset(self, now: float):
        self.busy, self._from, self._quiet_until = False, None, now + SETTLE

    async def tick(self):
        """Take the next step towards the nearest useful wisp, if there is one."""
        client, now = self.client, time.monotonic()
        if not await client.in_world() or await client.is_freecam():
            self.busy, self._zone = False, None
            return
        zone = await client.zone_name()
        if zone != self._zone:
            self._zone = zone
            self._visited.clear()
            self._reset(now)
        if (await client.in_combat() or await client.is_held() or await client.is_sigil_starting()
                or await client.current_dialogue() is not None):
            self._reset(now)
        if now < self._quiet_until or now < self._until:
            return

        vitals = await client.vitals()
        needs = {kind for kind, share in (("health", vitals.health_share), ("mana", vitals.mana_share))
                 if share < NEEDED}
        spot = await self._next(needs, vitals, now) if needs else None
        if spot is not None:
            if self._from is None:
                self._from = await client.body_position()
            self.busy, self._until = True, now + STAY
            await client.teleport(spot)
        elif self._from is not None:
            back, self._from, self.busy = self._from, None, False
            if self._is_safe(back, await self._dangers(vitals), await client.is_on_ship()):
                await client.teleport(back)

    async def _next(self, needs: set, vitals, now: float):
        client = self.client
        sailing = await client.is_on_ship()
        wisps = [w for w in await client.wisps(sailing)
                 if w.kind in needs and now - self._visited.get(w.gid, -TRY_AGAIN) >= TRY_AGAIN]
        if not wisps:
            return None
        dangers = await self._dangers(vitals)
        here = await client.body_position()
        for wisp in sorted(wisps, key=lambda w: w.position.distance(here)):
            for spot in self._spots(wisp, sailing):
                if self._is_safe(spot, dangers, sailing):
                    self._visited[wisp.gid] = now
                    logger.debug(f"Client {client.title} - Picking up a {wisp.kind} wisp.")
                    return spot
        return None

    @staticmethod
    def _spots(wisp, sailing: bool):
        """Where to stand for a wisp. The sea has room to keep some distance from it."""
        yield wisp.position
        if sailing:
            for step in range(8):
                angle = step * math.pi / 4
                yield XYZ(wisp.position.x + math.cos(angle) * wisp.reach * 0.7,
                          wisp.position.y + math.sin(angle) * wisp.reach * 0.7, wisp.position.z)

    async def _dangers(self, vitals) -> list:
        """(position, range) of the enemies that would start a fight."""
        pulls = self.enemies.pulls
        found = []
        for entity, template_id in await self.client.entities_with_templates():
            pull = pulls.get(template_id)
            if pull is not None and (not pull.is_ship or vitals.ship_share < SHIP_BOARDED):
                found.append((entity.position, pull.range))
        return found

    @staticmethod
    def _is_safe(spot, dangers, sailing: bool) -> bool:
        return all(spot.distance(position) > reach + MARGIN[sailing] for position, reach in dangers)
