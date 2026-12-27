"""Which objects a defeat goal is about, by the name key the goal gives its enemy.

A key stands for every object of that name, and for every ship or flock with
somebody of that name in its crew. "Vulture Ships" are the ships with any kind of
Vulture on them, and "Storm Scylla" is the ship called "Scylla Storm Head". That is worked out from the installed game's
files the first time it is needed, and again whenever the game changes. How close
each enemy lets the player get before it starts a fight comes from there too, and so
does who fights on its side and with what stats, and what board each ship's deck is.
"""
import json
import re
import struct
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from loguru import logger

from . import unit_stats
from .boards import DECK, GRIDS, Board, read_boards
from .utils import cache_folder
from .zones import read_wad

MOBS, ROSTERS, UNITS = "ObjectData/Mobs/", "ObjectData/Mobs/Rosters/", "ObjectData/Units/"
FOLDERS = (MOBS, UNITS, "ObjectData/GameObjects/", "ObjectData/NPCs/")
LOCALE = "Locale/English/"

ENEMY = b"MobArmyBehavior"
SHIP = b"AIShipCombatBehavior"
# m_fAggroRadius on land and m_fAggroRange at sea: size in bits, name hash, value.
PULL_RANGE = re.compile(rb"\x60\0\0\0(?:\x0a\x16\x74\x82|\x4f\xb0\xbf\x58)(....)", re.DOTALL)
CLASSES = UNITS + "Classes/"
SHIPS_FOLDER = "ObjectData/Ships/"
OWN_SIDE = "Henchman"  # companions are made from the same parts
FORMAT = 6  # of the saved file
TEMPLATE_ID = 24  # in a serialized object template, whose references are plain ids
SHIPS = re.compile(r"(.+) Ships?")
IRREGULAR = (("us", "i"), ("man", "men"), ("f", "ves"), ("fe", "ves"))
NAME_KEY = re.compile(rb"[A-Za-z0-9]*Names?_[0-9A-F]{8}|[A-Za-z0-9]+(?:Objects|NPC|Mobs?)_[0-9A-F]{8}")


class Pull(NamedTuple):
    range: float
    is_ship: bool


def _name_keys(data: bytes) -> set:
    """The name keys in a serialized object; each follows its length, doubled."""
    found = set()
    for match in NAME_KEY.finditer(data):
        for start in range(max(match.start(), 1), match.end()):
            if data[start - 1] == 2 * (match.end() - start):
                found.add(data[start:match.end()].decode())
                break
    return found


def _references(data: bytes, ids) -> set:
    return {i for (i,) in (struct.unpack_from("<I", data, at) for at in range(TEMPLATE_ID + 4, len(data) - 3))
            if i in ids}


def _plurals(text: str) -> tuple:
    found = [text + "s", text + "es", text[:-1] + "ies"]
    found += [text[:-len(end)] + many for end, many in IRREGULAR if text.endswith(end)]
    return tuple(found)


def build(root_wad: Path) -> dict:
    """The template ids of each name key, and the pull range of each template id."""
    texts, units, rosters, enemies, pulls = {}, {}, {}, {}, {}
    curves, builds, grids, decks = {}, {}, {}, {}
    wanted = lambda name: name.startswith((*FOLDERS, LOCALE, GRIDS, SHIPS_FOLDER)) and name.endswith((".xml", ".lang"))
    for name, data in read_wad(root_wad, wanted):
        if name.startswith(LOCALE):
            # a header, then key / note / text
            lines = data.decode("utf-16", "replace").splitlines()[1:]
            table = Path(name).stem
            texts.update((f"{table}_{key}", text) for key, text in zip(lines[::3], lines[2::3]) if text)
            continue
        if len(data) < TEMPLATE_ID + 4:
            continue
        template_id, = struct.unpack_from("<I", data, TEMPLATE_ID)
        if name.startswith(GRIDS):
            grids[template_id] = [[sorted(b.walkable), b.ours, b.theirs] for b in read_boards(data)[:1]]
            continue
        deck = DECK.search(data) if name.startswith((SHIPS_FOLDER, MOBS)) else None
        if deck:
            decks[template_id], = struct.unpack("<I", deck.group(1))
        if name.startswith(SHIPS_FOLDER):
            continue
        pull = PULL_RANGE.search(data)
        if pull and OWN_SIDE not in name:
            reach, = struct.unpack("<f", pull.group(1))
            if reach > 0:
                pulls[template_id] = Pull(reach, SHIP in data)
        if name.startswith(ROSTERS):
            rosters[template_id] = data
            continue
        if name.startswith(UNITS):
            units[template_id] = _name_keys(data)
            if name.startswith(CLASSES):
                curves[template_id] = unit_stats.read_curves(data)
            else:
                builds[template_id] = unit_stats.read_unit(data)
        if name.startswith(MOBS) or ENEMY in data:
            enemies[template_id] = (name, data)

    crews = {i: set().union(*(units[u] for u in _references(data, units))) for i, data in rosters.items()}
    fights = {}  # template id -> who it brings along, itself without a roster
    by_key, by_text = defaultdict(set), defaultdict(set)
    for template_id, (name, data) in enemies.items():
        keys = _name_keys(data)
        if name.startswith(MOBS):
            brings = _references(data, crews)
            keys = keys.union(*(crews[r] for r in brings))
            fights[template_id] = [entry for r in brings for entry in unit_stats.read_crew(rosters[r])]
        for key in keys:
            by_key[key].add(template_id)
            if key in texts:
                by_text[texts[key]].add(template_id)
    # Quests have texts of their own for the same names.
    for text in list(by_text):
        for plural in _plurals(text):
            by_text.setdefault(plural, by_text[text])
    ships = {}  # template id -> the words of each name it goes by
    for text, ids in by_text.items():
        for i in ids:
            if SHIP in enemies[i][1]:
                ships.setdefault(i, []).append(set(text.split()))
    for text in set(texts.values()) - set(by_text):
        shorthand = SHIPS.fullmatch(text)
        words = set((shorthand.group(1) if shorthand else text).split())
        if shorthand or len(words) > 1:
            found = {i for i, names in ships.items() if any(words <= name for name in names)}
            if found:
                by_text[text] = found
    for key, text in texts.items():
        if text in by_text:
            by_key[key] |= by_text[text]
    fights = {i: [(u, share) for u, share in fights.get(i) or [(i, 1.0)] if builds.get(u)] for i in enemies}
    fighters = {u for crew in fights.values() for u, _ in crew}
    return {"names": {key: sorted(ids) for key, ids in by_key.items()}, "pulls": pulls,
            "fights": {i: crew for i, crew in fights.items() if crew},
            "units": {u: builds[u] for u in fighters}, "classes": {i: c for i, c in curves.items() if c},
            "decks": {ship: grids[grid][0] for ship, grid in decks.items() if grids.get(grid)}}


class EnemyNames:
    def __init__(self, install):
        self.install = Path(install) if install else None
        self._ids = {}
        self.pulls = {}  # template id -> Pull
        self._fights, self._units, self._classes, self._decks = {}, {}, {}, {}

    def _cache_file(self, root_wad: Path) -> Path:
        try:
            revision = (self.install / "Bin" / "revision.dat").read_text().strip()
        except OSError:
            revision = "unknown"
        # The size as well: a patch can stop between the two files.
        revision = re.sub(r"[^\w.-]", "_", revision)
        return cache_folder() / "enemies" / f"{revision}-{root_wad.stat().st_size}-v{FORMAT}.json"

    def load(self):
        """Read the names, building them first if the game is new or has changed."""
        if self.install is None:
            raise FileNotFoundError("no Pirate101 install found")
        root_wad = self.install / "Data" / "GameData" / "Root.wad"
        cached = self._cache_file(root_wad)
        try:
            self._use(json.loads(cached.read_text()))
            return
        except (OSError, ValueError, KeyError):
            pass
        logger.info("Reading enemy names from the Pirate101 files. This happens once per game version.")
        built = build(root_wad)
        self._use(built)
        cached.parent.mkdir(exist_ok=True)
        for old in cached.parent.glob("*.json"):
            old.unlink(missing_ok=True)
        partial = cached.with_suffix(".tmp")
        partial.write_text(json.dumps(built, separators=(",", ":")))
        partial.replace(cached)

    def _use(self, data: dict):
        self._ids = data["names"]
        self.pulls = {int(i): Pull(*pull) for i, pull in data["pulls"].items()}
        self._fights, self._units, self._classes, self._decks = (
            {int(i): entry for i, entry in data[kind].items()} for kind in ("fights", "units", "classes", "decks"))

    def template_ids(self, name_key: str):
        """The template ids of the enemies called this, or None if the name is not known."""
        found = self._ids.get(name_key)
        return None if found is None else frozenset(found)

    def deck(self, ship: int):
        """The board of a ship's deck, by the ship's template id, or None."""
        found = self._decks.get(ship)
        if found is None:
            return None
        walkable, ours, theirs = (tuple(map(tuple, tiles)) for tiles in found)
        return Board(frozenset(walkable), ours, theirs)

    def class_stats(self, class_id: int, level: float) -> dict:
        """What an ordinary unit of this class has at this level."""
        return unit_stats.stats(self._classes.get(class_id, {}), [], level)

    def crew(self, name_key: str, level: float) -> list:
        """Who fights on the side of the enemies called this: (class id, stats, share) each."""
        shares = defaultdict(float)
        for template_id in self.template_ids(name_key) or ():
            crew = self._fights.get(template_id, ())
            total = sum(share for _, share in crew)
            for unit, share in crew:
                shares[unit] += share / total if total else 1 / len(crew)
        found = []
        for unit, share in shares.items():
            class_id, adjustments = self._units[unit]
            if class_id in self._classes and share > 0:
                found.append((class_id, unit_stats.stats(self._classes[class_id], adjustments, level), share))
        return found
