"""The names Pirate101 shows for its zones and worlds, from its game files."""
import re
import struct
import zlib
from pathlib import Path

# gamedata.xml is serialized: this is the hash of the field holding the zone's
# name key, then the key's length.
ZONE_NAME = re.compile(rb"\x1f\x43\x76\x51.Zone_([0-9A-Za-z]{8})", re.DOTALL)


def read_wad(wad: Path, wanted):
    """The (name, bytes) of the files in a KingsIsle archive whose name is ``wanted``."""
    with open(wad, "rb") as f:
        magic, version, count = struct.unpack("<5sII", f.read(13))
        if magic != b"KIWAD":
            return
        if version >= 2:
            f.read(1)
        found = []
        for _ in range(count):
            offset, size, packed, is_packed, _crc, length = struct.unpack("<IIIBII", f.read(21))
            name = f.read(length).rstrip(b"\0").decode("latin-1")
            if wanted(name):
                found.append((name, offset, size, packed, is_packed))
        for name, offset, size, packed, is_packed in found:
            f.seek(offset)
            yield name, zlib.decompress(f.read(packed)) if is_packed else f.read(size)


def read_wad_file(wad: Path, name: str):
    """The bytes of one file in a KingsIsle archive, or None."""
    return next((data for _, data in read_wad(wad, lambda other: other == name)), None)


class ZoneNames:
    def __init__(self, install: Path):
        self.data = Path(install) / "Data" / "GameData"
        self._texts = None
        self._zones = {}

    def _text(self, key: str) -> str:
        if self._texts is None:
            raw = read_wad_file(self.data / "Root.wad", "Locale/English/Zone.lang") or b""
            lines = raw.decode("utf-16").splitlines()[1:]  # a header, then key / note / text
            self._texts = dict(zip(lines[::3], lines[2::3]))
        return self._texts.get(key, "")

    def zone(self, path: str) -> str:
        """The name of a zone such as ``SkullIsland/SI_H01_SkullIsland``, or its
        parent's if it has none; "" when neither does."""
        if path not in self._zones:
            wad = self.data / (path.replace("/", "-") + ".wad")
            found = ZONE_NAME.search(read_wad_file(wad, "gamedata.xml") or b"") if wad.is_file() else None
            name = self._text(found.group(1).decode()) if found else ""
            if not name and "/" in path:
                name = self.zone(path.rsplit("/", 1)[0])
            self._zones[path] = name
        return self._zones[path]

    def world(self, path: str) -> str:
        """The name of the world a zone path starts with."""
        segment = path.split("/")[0]
        return self._text(segment) or " ".join(re.findall("[A-Z][^A-Z]*", segment)) or segment
