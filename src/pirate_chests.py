"""Opens the chests a Pirate101 fight leaves behind; the fight is not over until they are."""
import time

from loguru import logger

REACH = 100.0         # closer than this counts as standing at the chest
SPAWN_TIME = 4.0      # chests appear one by one over the first seconds after a fight
LANDING = 0.3         # the prompt still belongs to the last chest right after a teleport
INTERACT_EVERY = 0.5  # opening is instant, so a chest that is still there was not opened
GIVE_UP_AFTER = 10.0  # per chest


class PirateChestCollector:
    def __init__(self, client):
        self.client = client
        self.busy = False     # there are or may be chests to open, so stay here
        self.opening = False  # there are, so come back soon
        self._chest = None
        self._started = 0.0
        self._arrived = 0.0
        self._acted = 0.0
        self._wait_until = 0.0
        self._given_up = set()

    async def tick(self):
        """Take the next step towards opening the nearest chest, if there is one."""
        client, now = self.client, time.monotonic()
        self.busy = self.opening = False
        if not await client.in_world() or await client.is_freecam():
            return
        if await client.in_combat():
            self._chest = None
            self._given_up.clear()
            self._wait_until = now + SPAWN_TIME
            return
        chests = [c for c in await client.combat_chests() if c.gid not in self._given_up]
        self.busy = bool(chests) or now < self._wait_until
        if not chests:
            self._chest = None
            return
        if await client.current_dialogue() is not None:
            return
        self.opening = True

        here = await client.body_position()
        chest = next((c for c in chests if c.gid == self._chest), None)
        if chest is None:
            chest = min(chests, key=lambda c: c.position.distance(here))
            self._chest, self._started, self._arrived, self._acted = chest.gid, now, 0.0, 0.0
            logger.debug(f"Client {client.title} - Opening a chest, {len(chests)} left.")
        if now - self._started >= GIVE_UP_AFTER:
            logger.warning(f"Client {client.title} - A chest would not open, leaving it.")
            self._given_up.add(chest.gid)
            self._chest = None
        elif chest.position.distance(here) > REACH:
            if now - self._arrived >= INTERACT_EVERY:
                self._arrived = now
                await client.teleport(chest.position, on_deck=True)
        elif now - self._arrived >= LANDING and now - self._acted >= INTERACT_EVERY:
            if await client.can_interact():
                self._acted = now
                await client.interact()
