"""The boards fights take place on, from the game's files.

A zone's file has the boards of the fights on land, and every ship has one for its
deck. Each tile has a place, whether one can walk on it, and who may start there.
"""
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from .utils import XYZ
from .zones import read_wad_file

TILE = re.compile(rb"\x4d\xf0\x99\xc9(....)(....)", re.DOTALL)
SPAWN = re.compile(rb"TEAM_\d|FLOCK_1|AVATAR_SPAWN")
LOCATION = b"\x6f\xa4\x62\x96"  # m_location of the object a board belongs to
TILE_LENGTH = 260
DECK = re.compile(rb"\x93\xcd\x32\x47(....)", re.DOTALL)  # the id of a ship's board
GRIDS = "ObjectData/Grids/"
PLAYER, SIDES, FLOCK = "AVATAR_SPAWN", ("TEAM_0", "TEAM_1"), "FLOCK_1"


@dataclass(frozen=True)
class Board:
    walkable: frozenset   # (x, y) of each
    ours: tuple           # where our side may start
    theirs: tuple
    position: XYZ = None  # in its zone; None for a deck

    @property
    def distances(self) -> list:
        """How far apart each two tiles are that the sides may start on."""
        return [max(abs(a - c), abs(b - d)) for a, b in self.ours for c, d in self.theirs]

    @property
    def gap(self) -> float:
        distances = self.distances
        return sum(distances) / len(distances)

    def beside(self, other: "Board") -> "Board":
        """The board for boarding ``other`` from this deck."""
        width = 1 + max(y for _, y in self.walkable)
        shift = lambda tiles: tuple((x, y + width) for x, y in tiles)
        return Board(self.walkable | set(shift(other.walkable)), self.ours, shift(other.ours))


def read_boards(data: bytes) -> list:
    """The boards in a serialized object or zone."""
    found, tiles, start = [], {}, 0
    matches = list(TILE.finditer(data))
    for i, match in enumerate(matches):
        at = struct.unpack("<II", match[1] + match[2])
        end = matches[i + 1].start() if i + 1 < len(matches) else match.end() + TILE_LENGTH
        body = data[match.end():end]
        if at == (0, 0):
            tiles, start = {}, match.start()
            found.append((start, tiles))
        tiles[at] = b"MF_WALK" in body, {tag.decode() for tag in SPAWN.findall(body)}
    boards = [_board(tiles, _location(data, start)) for start, tiles in found]
    return [board for board in boards if board is not None]


def _location(data: bytes, before: int):
    at = data.rfind(LOCATION, 0, before)
    return XYZ(*struct.unpack_from("<3f", data, at + 4)) if at >= 0 else None


def _board(tiles: dict, position):
    spawns = {tag: tuple(at for at, (_, tags) in tiles.items() if tag in tags) for tag in (PLAYER, FLOCK, *SIDES)}
    # The player starts among one of the teams.
    own = max(SIDES, key=lambda side: len(set(spawns[side]) & set(spawns[PLAYER])))
    other = SIDES[1 - SIDES.index(own)]
    ours, theirs = spawns[own] or spawns[PLAYER], spawns[other] or spawns[FLOCK]
    if not ours or not theirs:
        return None
    return Board(frozenset(at for at, (walk, _) in tiles.items() if walk), ours, theirs, position)


class ZoneBoards:
    def __init__(self, install):
        self.data = Path(install) / "Data" / "GameData" if install else None
        self._zones = {}

    def zone(self, path: str) -> list:
        """The boards in a zone such as ``Aquila/Interiors/AQ_C02_HydraCave_Int``."""
        if path not in self._zones:
            wad = self.data / (path.replace("/", "-") + ".wad") if self.data and path else None
            data = read_wad_file(wad, "gamedata.xml") if wad and wad.is_file() else None
            self._zones[path] = read_boards(data or b"")
        return self._zones[path]
