"""The names of Pirate101's enemies, built from the game's files and kept per version."""
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))
from piratepacer import enemies  # noqa: E402
from piratepacer.enemies import EnemyNames  # noqa: E402


SEA, LAND = 0x58BFB04F, 0x8274160A  # hashes of the pull range properties


def pull(name, distance):
    return struct.pack("<IIf", 96, name, distance)


def template(template_id, *names, refs=(), behavior=b""):
    data = b"BIND" + bytes(20) + struct.pack("<I", template_id) + b"\0" + behavior + b"\0"
    for name in names:
        data += bytes([2 * len(name)]) + name.encode()
    return data + b"\0" + b"".join(struct.pack("<I", r) for r in refs) + b"\0\0\0"


def lang(*rows):
    return "\r\n".join(["header", *(part for key, text in rows for part in (key, "", text))]).encode("utf-16")


def write_wad(path, files):
    entries = [(n.encode() + b"\0", zlib.compress(d), len(d)) for n, d in files.items()]
    at = 14 + sum(21 + len(n) for n, _, _ in entries)
    head, body = struct.pack("<5sIIB", b"KIWAD", 2, len(entries), 0), b""
    for name, packed, size in entries:
        head += struct.pack("<IIIBII", at + len(body), size, len(packed), 1, 0, len(name)) + name
        body += packed
    path.write_bytes(head + body)


FILES = {
    "ObjectData/Units/Boss.xml": template(500001, "UnitNames_00000001"),
    "ObjectData/Units/Walker.xml": template(500002, "UnitNames_00000002", behavior=b"MobArmyBehavior" + pull(LAND, 350)),
    "ObjectData/Mobs/Rosters/Crew.xml": template(500003, refs=[500001]),
    "ObjectData/Mobs/Flock.xml": template(500004, "ShipName_00000001", refs=[500003], behavior=pull(SEA, 7000)),
    "ObjectData/Mobs/Ship.xml": template(500005, "ShipName_00000002", behavior=b"AIShipCombatBehavior" + pull(SEA, 7000)),
    "ObjectData/Mobs/BatShip.xml": template(500009, "ShipName_00000003", behavior=b"AIShipCombatBehavior"),
    "ObjectData/Units/Henchman_Bat.xml": template(500007, behavior=pull(LAND, 350)),
    "ObjectData/Units/Calm.xml": template(500008, behavior=pull(LAND, 0)),
    "ObjectData/Items/Hat.xml": template(500006, "UnitNames_00000001"),
    "Locale/English/UnitNames.lang": lang(("00000001", "Doomtooth"), ("00000002", "Bat")),
    "Locale/English/ShipName.lang": lang(("00000001", "Flock"), ("00000002", "Cutthroat Ship"),
                                              ("00000003", "Bat Pirate Ship")),
    "Locale/English/Quest.lang": lang(("00000009", "Cutthroat Ships"), ("0000000A", "Nobody"),
                                           ("0000000B", "Bat Ships"), ("0000000C", "Cat Ships"),
                                           ("0000000D", "Pirate Bat"), ("0000000E", "Pirate")),
}


class EnemyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.install = Path(folder.name) / "game"
        self.cache = Path(folder.name) / "cache"
        self.cache.mkdir()
        (self.install / "Bin").mkdir(parents=True)
        (self.install / "Data" / "GameData").mkdir(parents=True)
        self.revision("r1.PirateDev")
        write_wad(self.install / "Data/GameData/Root.wad", FILES)
        patch = mock.patch.object(enemies, "cache_folder", lambda: self.cache)
        patch.start()
        self.addCleanup(patch.stop)

    def revision(self, name):
        (self.install / "Bin" / "revision.dat").write_text(name)

    def load(self):
        names = EnemyNames(self.install)
        with mock.patch.object(enemies, "build", wraps=enemies.build) as build:
            names.load()
        return names, build.call_count

    def test_finds_enemies_by_name(self):
        names, _ = self.load()
        for key, ids in (("UnitNames_00000001", {500004}),  # aboard the flock
                         ("UnitNames_00000002", {500002}),
                         ("ShipName_00000002", {500005}),
                         ("Quest_00000009", {500005}),  # a quest's own wording
                         ("Quest_0000000B", {500009}),  # short for "Bat Pirate Ship", and not the bat
                         ("Quest_0000000D", {500009})):  # the same ship, in another order
            self.assertEqual(names.template_ids(key), ids, key)
        self.assertIsNone(names.template_ids("Quest_0000000A"))
        self.assertIsNone(names.template_ids("Quest_0000000C"))
        self.assertIsNone(names.template_ids("Quest_0000000E"))
        self.assertIsNone(names.template_ids(""))

    def test_pull_ranges(self):
        expected = {500002: (350, False), 500004: (7000, False), 500005: (7000, True)}
        for _ in range(2):  # built, then read back
            self.assertEqual(self.load()[0].pulls, expected)

    def test_builds_once_per_version(self):
        self.assertEqual([self.load()[1], self.load()[1]], [1, 0])
        self.revision("r2.PirateDev")
        self.assertEqual([self.load()[1], self.load()[1]], [1, 0])
        self.assertEqual(len(list(self.cache.rglob("*.*"))), 1)

    def test_rebuilds_a_damaged_file(self):
        self.load()
        next(self.cache.rglob("*.json")).write_text("{")
        names, built = self.load()
        self.assertEqual((built, names.template_ids("UnitNames_00000002")), (1, {500002}))


if __name__ == "__main__":
    unittest.main()
