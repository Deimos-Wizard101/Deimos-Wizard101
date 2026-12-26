"""The state the player's companions are in, and taking them off bed rest.

A companion that is defeated gets a wound, which lowers its health for some hours,
and is put on bed rest until then. While resting it does not join fights. The
Cancel button on the companions page ends the rest, but not the wound.
"""
import struct
from dataclasses import dataclass

from .combat import Unit
from .memory import PirateMemoryError, resolve_unique
from .objects import CoreObject
from .ordering import ArmyBehavior, Companion
from .scaleform import LIST_NODE_VALUE, list_nodes, operand
from .ships import EFFECT_LIST, EFFECTS

RESTING, TASK, WOUND = "BedRestTaskEffect", "TaskEffect", "WoundEffect"

# What the Cancel button calls with the companion's UnitBehavior.
CANCEL_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 38 56 A1 ?? ?? ?? ?? 33 C4 50 8D 44 24 40 "
    "64 A3 00 00 00 00 8B F1 6A 10 8D 4C 24 14 E8 ?? ?? ?? ?? 8B 0D ?? ?? ?? ?? 68 {message}"
)
MESSAGE = b"MSG_UNITCANCELTASK"


@dataclass(frozen=True)
class CrewMember:
    companion: Companion
    unit: Unit       # its stats have its wounds taken off already
    wounds: int
    resting: bool    # on bed rest
    busy: bool       # on another task, which cancelling would throw away


class Crew:
    def __init__(self, memory, classes, ordering, combat):
        self.memory = memory
        self.classes = classes
        self.ordering = ordering
        self.combat = combat
        self._cancel = None

    def locate(self) -> int:
        if self._cancel is None:
            m = self.memory
            text = resolve_unique(m, "00 " + MESSAGE.hex(" ") + " 00", "bed rest message") + 1
            # The message's name is a string object filled in at startup.
            setup = resolve_unique(m, "68 " + struct.pack("<I", text).hex(" ") + " B9 ?? ?? ?? ?? FF 15",
                                   "bed rest message name")
            message = m.read_bytes(operand(m, setup + 5, "B9"), 4)
            self._cancel = resolve_unique(m, CANCEL_PATTERN.format(message=message.hex(" ")), "bed rest")
        return self._cancel

    def members(self, player) -> list:
        """The companions, in their order."""
        units = {u.global_id(): u for u in
                 self.ordering._behavior(player, ArmyBehavior).read_pirate_list("m_itemList", CoreObject)}
        return [self._member(companion, units[companion.gid]) for companion in self.ordering.companions(player)
                if companion.gid in units]

    def _member(self, companion, unit) -> CrewMember:
        m = self.memory
        behaviors = self.combat._behaviors(unit)
        effects = []
        if behaviors.get(EFFECTS):
            nodes = list_nodes(m, m.read_ptr(behaviors[EFFECTS] + EFFECT_LIST))
            effects = [self.classes.of(m.read_ptr(node + LIST_NODE_VALUE)) for node in nodes]
        class_id, level = self.combat._class(behaviors, companion.template_id)
        stats = self.combat._stats(behaviors)
        return CrewMember(
            companion,
            Unit(gid=companion.gid, team=0, alliance=0, health=int(stats.get("MAXHP", 0)), position=(0, 0),
                 stats=stats, talents=self.combat._talents(behaviors), template=companion.template_id,
                 class_id=class_id, level=level),
            wounds=sum(WOUND in effect for effect in effects),
            resting=any(RESTING in effect for effect in effects),
            busy=any(TASK in effect and RESTING not in effect for effect in effects))

    def player_unit(self, player) -> Unit:
        """The player as a combat unit, outside a fight."""
        behaviors = self.combat._behaviors(player)
        class_id, level = self.combat._class(behaviors, player.template_id())
        stats = self.combat._stats(behaviors)
        return Unit(gid=player.global_id(), team=0, alliance=0, health=int(stats.get("MAXHP", 0)), position=(0, 0),
                    stats=stats, talents=self.combat._talents(behaviors), template=player.template_id(),
                    class_id=class_id, level=level)

    def end_rest(self, player, companion, site: int, site_len: int):
        """Take a companion off bed rest, unless it is not on it any more."""
        for unit in self.ordering._behavior(player, ArmyBehavior).read_pirate_list("m_itemList", CoreObject):
            if unit.global_id() != companion.gid:
                continue
            if self._member(companion, unit).resting:
                behavior = self.combat._behaviors(unit).get("UnitBehavior")
                if not behavior:
                    raise PirateMemoryError("no companion to take off bed rest")
                self.memory.one_shot_thiscall(site, site_len, self.locate(), behavior)
            return
