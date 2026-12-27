"""Clears the tokens on the deck while the ship's guns are on cooldown, then goes back to the wheel."""
import time

from loguru import logger

REACH = 100.0         # closer than this counts as standing at it
LANDING = 0.5         # for the prompt to change
LET_GO = 4.0          # for the server to take the player off the wheel
REMOVING = 7.0        # clearing takes three to five seconds, and pressing again cancels it
GIVE_UP_AFTER = 16.0  # per token
AWAY = 45.0           # from the wheel, at most
BACK = 20.0           # to get hold of the wheel again
PRESS_AGAIN = 2.0     # at the wheel
REST = 60.0           # after something went wrong

LEAVING, CLEARING, RETURNING = "leaving", "clearing", "returning"


class PirateTokenClearer:
    def __init__(self, client):
        self.client = client
        self._phase = None
        self._since = 0.0
        self._rest_until = 0.0
        self._token = None
        self._reached = 0.0
        self._pressed = 0.0
        self._given_up = set()
        self.lost_wheel = 0  # times it could not be taken back

    @property
    def busy(self) -> bool:
        """Away from the wheel, so nothing else should move the player."""
        return self._phase is not None

    def _enter(self, phase, now: float):
        self._phase, self._since = phase, now
        self._token, self._reached, self._pressed = None, 0.0, 0.0

    def _fail(self, text: str, now: float):
        logger.warning(f"Client {self.client.title} - Ship tokens: {text}")
        self._enter(None, now)
        self._rest_until = now + REST

    async def tick(self, guns_cooling: bool) -> bool:
        """Take the next step; whether the player is away from the wheel for it."""
        client, now = self.client, time.monotonic()
        if self._phase is None:
            if not guns_cooling or now < self._rest_until or not await client.at_wheel():
                return False
            tokens = await self._tokens()
            if not tokens:
                return False
            logger.debug(f"Client {client.title} - Leaving the wheel to clear {len(tokens)} token(s).")
            self._enter(LEAVING, now)
            await client.leave_wheel()
            return True

        if not await client.is_on_deck() or await client.in_combat():  # boarded
            self._enter(None, now)
            return False
        at_wheel = await client.at_wheel()
        if self._phase == LEAVING:
            if at_wheel:
                if now - self._since >= LET_GO:
                    self._fail("the ship would not let go of the wheel.", now)
                    return False
                return True
            self._enter(CLEARING, now)
        if at_wheel:  # back at it, or the player took it
            self._enter(None, now)
            return False
        # Something holds the player, and moving now would move the ship.
        held = await client.is_on_ship()
        if self._phase == CLEARING:
            await self._clear(held, now)
        if self._phase == RETURNING:
            await self._return(held, now)
        return self.busy

    def take_wheel(self):
        """Go to the wheel from wherever on the deck the player is."""
        now = time.monotonic()
        if self._phase is None and now >= self._rest_until:
            logger.debug(f"Client {self.client.title} - Going to the ship's wheel.")
            self._enter(RETURNING, now)

    async def _tokens(self) -> list:
        return [t for t in await self.client.deck_tokens() if t.gid not in self._given_up]

    async def _go(self, position, now: float):
        self._reached = now
        await self.client.teleport(position, on_deck=True)

    async def _clear(self, held: bool, now: float):
        client = self.client
        tokens = await self._tokens()
        token = next((t for t in tokens if self._token and t.gid == self._token[0]), None)
        if token is not None and now - self._token[1] >= GIVE_UP_AFTER:
            logger.warning(f"Client {client.title} - Ship tokens: {token.name} would not go away, leaving it.")
            self._given_up.add(token.gid)
            tokens.remove(token)
            token = None
        if token is None:
            if not tokens or now - self._since >= AWAY or await client.ship_powers_ready():
                self._enter(RETURNING, now)
                return
            if held:
                return
            here = await client.body_position()
            token = min(tokens, key=lambda t: t.position.distance(here))
            self._token, self._pressed = (token.gid, now), 0.0
            logger.debug(f"Client {client.title} - Clearing {token.name}, {len(tokens)} left.")
            await self._go(token.position, now)
        elif held or self._pressed and now - self._pressed < REMOVING:
            return
        elif now - self._reached >= LANDING:
            if token.position.distance(await client.body_position()) > REACH:
                await self._go(token.position, now)
            elif await client.can_interact():
                self._pressed = now
                await client.interact()

    async def _return(self, held: bool, now: float):
        client = self.client
        if now - self._since >= BACK:
            self.lost_wheel += 1
            wheel, here = await client.wheel_position(), await client.body_position()
            self._fail(f"could not get back to the wheel (held {held}, wheel {wheel}, player {here}, "
                       f"prompt {await client.can_interact()}).", now)
            return
        wheel = await client.wheel_position()
        if held or wheel is None or now - self._reached < LANDING:
            return
        if wheel.distance(await client.body_position()) > REACH:
            await self._go(wheel, now)
        elif now - self._pressed >= PRESS_AGAIN and await client.can_interact():
            self._pressed = now
            await client.interact()
