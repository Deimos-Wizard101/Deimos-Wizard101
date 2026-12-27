"""Drinking a potion, by calling what the button on the health bar calls.

A potion is a hundred points of the bar next to health, which the game calls mana.
"""
from .memory import PirateMemoryError, resolve_unique
from .scaleform import operand

MOVIE_NAME = "HealthBar"
# HealthBarInterface's UsePotion(), which first checks that one can be used.
USE_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 4C A1 ?? ?? ?? ?? 33 C4 50 8D 44 24 50 "
    "64 A3 00 00 00 00 E8 ?? ?? ?? ?? 84 C0 74 ?? 6A 10 8D 4C 24 24 E8 ?? ?? ?? ?? 68"
)
MESSAGE_AT = 0x37
MESSAGE = b"MSG_USEPOTION\0"


class Potions:
    def __init__(self, memory, movies):
        self.memory = memory
        self.movies = movies
        self._use = None

    def locate(self) -> int:
        if self._use is None:
            m = self.memory
            use = resolve_unique(m, USE_PATTERN, "potion button")
            if m.read_bytes(m.read_u32(operand(m, use + MESSAGE_AT, "68")), len(MESSAGE)) != MESSAGE:
                raise PirateMemoryError("the potion button has changed")
            self._use = use
        return self._use

    def use(self, site: int, site_len: int):
        health_bar = self.movies.find(MOVIE_NAME)[1]
        if not health_bar:
            raise PirateMemoryError("no health bar to take a potion from")
        self.memory.one_shot_thiscall(site, site_len, self.locate(), health_bar)
