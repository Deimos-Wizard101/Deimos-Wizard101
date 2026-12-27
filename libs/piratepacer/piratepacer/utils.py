"""Small helpers piratepacer keeps to itself so it depends on nothing but zhol."""
import math
import os
import sys
from pathlib import Path
from typing import NamedTuple


class XYZ:
    """A world position. Deliberately duck-typed: distance/yaw accept anything
    with x/y/z so a position can be compared against wizwalker's XYZ."""

    __slots__ = ("x", "y", "z")

    def __init__(self, x: float, y: float, z: float):
        self.x = x
        self.y = y
        self.z = z

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __eq__(self, other):
        return (self.x, self.y, self.z) == (other.x, other.y, other.z)

    def __sub__(self, other):
        return self.distance(other)

    def __repr__(self):
        return f"<XYZ ({self.x}, {self.y}, {self.z})>"

    def distance(self, other) -> float:
        """Planar distance; the z axis is ignored, as in wizwalker."""
        return math.dist((self.x, self.y), (other.x, other.y))


class Orient(NamedTuple):
    pitch: float
    roll: float
    yaw: float


def cache_folder() -> Path:
    """Writable, per-user home for generated type dumps."""
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Caches"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    path = root / "piratepacer"
    path.mkdir(parents=True, exist_ok=True)
    return path
