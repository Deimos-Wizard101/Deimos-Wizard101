"""The windlanes of a skyway: the paths where the wind carries ships along."""
from dataclasses import dataclass

from .memory import PirateMemoryError
from .objects import PirateMemoryObject
from .scaleform import list_nodes
from .utils import XYZ

LIST_HEAD = 4     # of a serialized list member
LIST_VALUE = 8


@dataclass(frozen=True)
class Windlane:
    points: tuple  # XYZ, along its center
    reach: float   # how far from the center it has an effect


class SkywayObjectBehavior(PirateMemoryObject):
    KI_TYPE = "SkywayObjectBehavior"


class FieldEmitter(PirateMemoryObject):
    KI_TYPE = "FieldEmitter"


class PathRange(PirateMemoryObject):
    KI_TYPE = "PathRange"

    def points(self) -> tuple:
        head = self.memory.read_ptr(self._addr("m_controlPoints") + LIST_HEAD)
        return tuple(XYZ(*self.memory.read_vec3(node + LIST_VALUE)) for node in list_nodes(self.memory, head))


class LaneField(PirateMemoryObject):
    KI_TYPE = "LaneField"

    def distance(self) -> float:
        return self.memory.read_f64(self._addr("m_fDistance"))


def read_windlane(memory, classes, source):
    """The windlane an object is, or None. Stormgates are the same kind of object."""
    for behavior in source.behaviors():
        if "SkywayObjectBehavior" not in classes.of(behavior.address):
            continue
        emitter = memory.read_ptr(SkywayObjectBehavior(memory, behavior.address)._addr("m_spFieldEmitter"))
        if not emitter:
            return None
        emitter = FieldEmitter(memory, emitter)
        path, field = memory.read_ptr(emitter._addr("m_range")), memory.read_ptr(emitter._addr("m_field"))
        if not path or not field or "PathRange" not in classes.of(path) or "LaneField" not in classes.of(field):
            return None
        points = PathRange(memory, path).points()
        return Windlane(points, LaneField(memory, field).distance()) if points else None
    return None
