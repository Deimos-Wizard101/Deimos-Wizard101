"""The deck of the player's ship: leaving and taking the wheel, and the tokens to clear.

In a ship fight the powers leave tokens on the deck. Fire, ice and the like harm the
ship until they expire, and repair tokens only heal it when somebody uses them.
"""
import struct
from dataclasses import dataclass

from .memory import PirateMemoryError, resolve_unique
from .utils import XYZ

# The event's name where ShipInfoBehavior subscribes to it; another class has its own copy.
EVENT_PATTERN = b"LeaveStation".hex(" ") + " 00 00 00 00 " + b"OnAddObject".hex(" ")

SHIP_INFO = "ShipInfoBehavior"
WHEEL = "SailingStationBehavior"
TOKEN = "DamageTokenBehavior"
TOKEN_SHIP = 0x38  # DamageTokenBehavior.m_shipGID

# ShipInfoBehavior's map of who is on board to the station they are at, 0 for none.
STATIONS = 0x74
MAP_HEAD = 4
NODE_KEY = 0x10
NODE_VALUE = 0x18
NODE_NIL = 0x21
MAX_NODES = 256


@dataclass(frozen=True)
class DeckToken:
    gid: int
    name: str
    position: XYZ


class Deck:
    def __init__(self, memory, classes):
        self.memory = memory
        self.classes = classes
        self._leave = None

    def leave_handler(self) -> int:
        """What ShipInfoBehavior subscribes to the event of the key that leaves a station."""
        if self._leave is None:
            m = self.memory
            text = resolve_unique(m, EVENT_PATTERN, "leave station event")
            site = resolve_unique(
                m, "68 " + struct.pack("<I", text).hex(" ") + " 8D 4C 24 ?? BF ?? ?? ?? ??", "leave station handler")
            self._leave = m.read_u32(site + 10)
        return self._leave

    def _behavior(self, owner, name: str) -> int:
        return next((b.address for b in owner.behaviors() if name in self.classes.of(b.address)), 0)

    def _station(self, info: int, player: int) -> int:
        """The station this player is at, 0 without one."""
        m = self.memory
        head = m.read_ptr(info + STATIONS + MAP_HEAD)
        node = m.read_ptr(head + 4)
        for _ in range(MAX_NODES):
            if not node or node == head or m.read_u8(node + NODE_NIL):
                return 0
            key = m.read_u64(node + NODE_KEY)
            if key == player:
                return m.read_u64(node + NODE_VALUE)
            node = m.read_ptr(node + 8 if key < player else node)
        raise PirateMemoryError("the ship's stations changed while they were read")

    def at_wheel(self, player) -> bool:
        if not player.on_deck():
            return False
        info = self._behavior(player.parent(), SHIP_INFO)
        return bool(info and self._station(info, player.global_id()))

    def leave_wheel(self, player, site: int, site_len: int):
        """Do what the key that leaves the wheel does, if the player is at it."""
        if self.at_wheel(player):
            info = self._behavior(player.parent(), SHIP_INFO)
            self.memory.one_shot_thiscall(site, site_len, self.leave_handler(), info)

    def wheel(self, ship):
        """Where the ship's wheel is, or None."""
        for child in ship.children():
            if self._behavior(child, WHEEL):
                return child.location()
        return None

    def tokens(self, ship, around) -> list:
        """The tokens on this ship, looked for among its own objects and ``around``."""
        mine, found = ship.global_id(), {}
        for thing in [*ship.children(), *around]:
            try:
                token = self._behavior(thing, TOKEN)
                if token and self.memory.read_u64(token + TOKEN_SHIP) == mine:
                    found[thing.global_id()] = DeckToken(thing.global_id(), thing.object_name(), thing.location())
            except PirateMemoryError:
                continue  # it left while we were reading
        return list(found.values())
