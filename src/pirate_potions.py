"""Drinks a potion between fights when a Pirate101 character is hurt."""
import time

from loguru import logger

HURT = 0.55         # share of health, as for Wizard101
SETTLE = 1.0        # after a fight or a zone change
DRINK_EVERY = 4.0   # for the server to answer
GIVE_UP_AFTER = 3   # potions in a row that did not help
GIVE_UP_FOR = 60.0


class PiratePotionDrinker:
    def __init__(self, client):
        self.client = client
        self._quiet_until = 0.0
        self._health = None  # before the last potion
        self._failed = 0

    async def tick(self) -> bool:
        """Drink one if it is needed. Whether one was, or has yet to take effect."""
        client, now = self.client, time.monotonic()
        if not await client.in_world() or await client.in_combat() or await client.is_held():
            self._quiet_until = now + SETTLE
            return False
        if now < self._quiet_until:
            return self._health is not None
        vitals = await client.vitals()
        if self._health is not None:
            self._failed = 0 if vitals.health > self._health else self._failed + 1
            self._health = None
            if self._failed >= GIVE_UP_AFTER:
                logger.warning(f"Client {client.title} - Potions are not helping, trying again in a minute.")
                self._failed, self._quiet_until = 0, now + GIVE_UP_FOR
                return False
        if vitals.health_share < HURT and vitals.potions:
            logger.debug(f"Client {client.title} - Drinking a potion, {vitals.potions} left.")
            self._health, self._quiet_until = vitals.health, now + DRINK_EVERY
            await client.use_potion()
            return True
        return False
