"""Memory objects for Pirate101, the counterpart of wizwalker's memory_objects.

Offsets come from a type dump of the running client when one exists (see
``type_dumper.py`` / ``scripts/pirate101_type_dump.py``), else from the bundled
extract of the r772167 dump. Only PropertyClass members are resolvable this
way; engine fields that the old client code reached by hardcoded offsets
(MovementBehavior speed/input, the movement holds, zone-name string, window parent)
stay explicit constants on the objects below.
"""
import glob
import os
import re
import struct
from functools import lru_cache
from pathlib import Path

from .memory import PirateMemory, PirateMemoryError
from .type_dump import TypeDump, TypeDumpError
from .utils import XYZ, cache_folder

FALLBACK_DUMP = Path(__file__).with_name("type_offsets_r772167.json")


def _generated_type_dumps():
    """Newest first: the per-user cache the dumper writes to, then a
    ``type_dumps/`` directory beside the running app (a dev convenience)."""
    found = []
    for root in (cache_folder(), Path.cwd() / "type_dumps"):
        found += glob.glob(str(root / "*Pirate*.json"))
    return sorted(found, key=os.path.getmtime, reverse=True)


@lru_cache(maxsize=1)
def get_pirate_type_dump() -> TypeDump:
    explicit = os.environ.get("PIRATE_TYPE_DUMP")
    candidates = [explicit] if explicit else []
    candidates += _generated_type_dumps()
    candidates.append(str(FALLBACK_DUMP))
    last = None
    for path in candidates:
        if path and os.path.isfile(path):
            try:
                return TypeDump(path)
            except Exception as e:  # malformed dump: try the next one
                last = e
    raise TypeDumpError(f"no Pirate101 type dump available ({last})")


class PirateMemoryObject:
    KI_TYPE: str = None

    def __init__(self, memory: PirateMemory, address: int):
        self.memory = memory
        self.address = address

    def __repr__(self):
        return f"<{type(self).__name__} @ {self.address:#x}>"

    @classmethod
    def member(cls, name: str) -> int:
        return get_pirate_type_dump().offset(cls.KI_TYPE, name)

    def _addr(self, member: str) -> int:
        return self.address + self.member(member)

    def read_u32(self, member):  return self.memory.read_u32(self._addr(member))
    def read_i32(self, member):  return self.memory.read_i32(self._addr(member))
    def read_u64(self, member):  return self.memory.read_u64(self._addr(member))
    def read_f32(self, member):  return self.memory.read_f32(self._addr(member))
    def read_u8(self, member):   return self.memory.read_u8(self._addr(member))
    def read_bool(self, member): return bool(self.read_u8(member))
    def read_xyz(self, member):  return XYZ(*self.memory.read_vec3(self._addr(member)))
    def read_string(self, member):
        # Serialized std::string members carry a 4-byte header before the
        # MSVC string struct, like the serialized vectors (live-verified).
        return self.memory.read_std_string(self._addr(member) + 4)
    def write_xyz(self, member, xyz): self.memory.write_vec3(self._addr(member), (xyz.x, xyz.y, xyz.z))
    def write_f32(self, member, v): self.memory.write_f32(self._addr(member), v)

    def read_shared_vector(self, member, cls=None, max_len=4096):
        """A serialized Vector<SharedPointer<T>>: {pad, begin, end, cap} of (ptr, ctrl) pairs."""
        base = self._addr(member) + 4
        begin, end = struct.unpack("<II", self.memory.read_bytes(base, 8))
        if not begin or end < begin or (end - begin) % 8 or end - begin > 8 * max_len:
            return []
        raw = self.memory.read_bytes(begin, end - begin)
        ptrs = [struct.unpack_from("<I", raw, i)[0] for i in range(0, len(raw), 8)]
        if cls is None:
            return ptrs
        return [cls(self.memory, p) for p in ptrs if p]

    def read_pirate_list(self, member, cls=None, max_len=4096):
        """KI's PirateList<T>: {head, last, size}; nodes {next, prev, value} with
        low-two-bit tagged node pointers. `last` is a sentinel whose own value is
        uninitialized; its `next` is the first element."""
        base = self._addr(member)
        head, last, size = struct.unpack("<III", self.memory.read_bytes(base, 12))
        out = []
        sentinel = last & ~0x3
        node = self.memory.read_u32(sentinel) & ~0x3 if sentinel and size else 0
        for _ in range(min(size, max_len)):
            if not node:
                break
            nxt, _prev, value = struct.unpack("<III", self.memory.read_bytes(node, 12))
            node = nxt & ~0x3
            if value:
                out.append(cls(self.memory, value) if cls else value)
        return out


class ClassNames:
    """What class an object is, read from the client's own reflection data."""
    GETTER_SLOT = 0x0C       # vtable slot: push 0; call <property list getter>
    LIST_BASE = 0x0C         # PropertyList -> the base class's PropertyList
    LIST_TYPE = 0x10         # PropertyList -> Type
    TYPE_NAME = 0x20

    def __init__(self, memory: PirateMemory):
        self.memory = memory
        self._known = {}  # vtable -> names

    def _read(self, vtable: int) -> tuple:
        read = self.memory.read_bytes
        thunk = self.memory.read_ptr(vtable + self.GETTER_SLOT)
        code = read(thunk, 7)
        if code[:3] != b"\x6a\x00\xe8":
            return ()
        getter = (thunk + 7 + struct.unpack("<i", code[3:])[0]) & 0xFFFFFFFF
        # mov ecx, <the class's static PropertyList>; call <its constructor>
        found = re.search(rb"\xb9(....)\xe8", read(getter, 0xA0), re.DOTALL)
        names = []
        current = struct.unpack("<I", found.group(1))[0] if found else 0
        while current and len(names) < 16:
            kind = self.memory.read_ptr(current + self.LIST_TYPE)
            if not kind:
                break
            name = self.memory.read_std_string(kind + self.TYPE_NAME)
            names.append(name.removeprefix("class ").rstrip("*"))
            current = self.memory.read_ptr(current + self.LIST_BASE)
        return tuple(names)

    def of(self, address: int) -> tuple:
        """The class of the object at ``address`` followed by its bases, or ()."""
        vtable = self.memory.read_ptr(address)
        if vtable not in self._known:
            try:
                names = self._read(vtable)
            except PirateMemoryError:
                return ()
            if not names:
                return ()  # its reflection data is built on first use
            self._known[vtable] = names
        return self._known[vtable]


class CoreObject(PirateMemoryObject):
    KI_TYPE = "CoreObject"
    # Engine-side fields not in the reflection data (verified in r816418 code:
    # `cmp dword ptr [edi+0D8h],0` right after the player load in MovementBehavior::tick).
    TEMPLATE_PTR = 0x38
    ZONE_PTR = 0x78
    PARENT_PTR = 0x7C
    CHILDREN = 0x8C
    CHANGED = 0xC0  # what the next update has to pass on to the model
    MOVEMENT_HOLDS = 0xD8

    # Bits of CHANGED, as the client's own setters raise them.
    ORIENTATION_CHANGED = 0x0E
    SCALE_CHANGED = 0x10

    def global_id(self):      return self.read_u64("m_globalID.m_full")
    def perm_id(self):        return self.read_u64("m_permID")
    def template_id(self):    return self.read_u32("m_templateID")
    def location(self):       return self.read_xyz("m_location")
    def write_location(self, xyz): self.write_xyz("m_location", xyz)
    def orientation(self):    return self.memory.read_vec3(self._addr("m_orientation"))
    def scale(self):          return self.read_f32("m_fScale")

    def _mark_changed(self, bits: int):
        flags = self.address + self.CHANGED
        self.memory.write_u32(flags, self.memory.read_u32(flags) | bits)

    def write_yaw(self, yaw: float):
        self.memory.write_f32(self._addr("m_orientation") + 8, yaw)
        self._mark_changed(self.ORIENTATION_CHANGED)

    def write_scale(self, scale: float):
        self.write_f32("m_fScale", scale)
        self._mark_changed(self.SCALE_CHANGED)

    def object_name(self) -> str:
        template = self.memory.read_ptr(self.address + self.TEMPLATE_PTR)
        return GameObjectTemplate(self.memory, template).object_name() if template else ""

    def children(self) -> list:
        begin, end = struct.unpack("<II", self.memory.read_bytes(self.address + self.CHILDREN, 8))
        if not begin or end < begin or (end - begin) % 8 or end - begin > 8 * 16384:
            return []
        raw = self.memory.read_bytes(begin, end - begin)
        pointers = (struct.unpack_from("<I", raw, i)[0] for i in range(0, len(raw), 8))
        return [ClientObject(self.memory, p) for p in pointers if p]

    def zone_tag_id(self):    return self.read_u32("m_zoneTagID")
    def behaviors(self):      return self.read_shared_vector("m_behaviors", BehaviorInstance)
    def inactive_behaviors(self): return self.read_shared_vector("m_inactiveBehaviors", BehaviorInstance)

    def zone(self):
        p = self.memory.read_ptr(self.address + self.ZONE_PTR)
        return ClientZone(self.memory, p) if p else None

    def parent(self):
        p = self.memory.read_ptr(self.address + self.PARENT_PTR)
        return CoreObject(self.memory, p) if p else None

    def on_deck(self) -> bool:
        """Anywhere else the player's parent is the zone's root, which holds every
        object there and has no template: moving that would move the whole zone."""
        parent = self.parent()
        return parent is not None and parent.template_id() != 0

    def on_boat(self) -> bool:
        """At the wheel, so that the ship is what moves; otherwise they walk its deck."""
        return self.on_deck() and self.movement_holds() != 0

    def movement_holds(self) -> int:
        """How many things keep this object from moving on its own: sailing, a fight
        about to start, ... The server is not told about moves made meanwhile."""
        return self.memory.read_i32(self.address + self.MOVEMENT_HOLDS)


class ClientObject(CoreObject):
    KI_TYPE = "ClientObject"


class GameObjectTemplate(PirateMemoryObject):
    KI_TYPE = "GameObjectTemplate"

    def object_name(self) -> str:
        return self.read_string("m_objectName")


class BehaviorInstance(PirateMemoryObject):
    KI_TYPE = "BehaviorInstance"
    TEMPLATE_PTR = 0x28  # not serialized

    def template(self):
        p = self.memory.read_ptr(self.address + self.TEMPLATE_PTR)
        return BehaviorTemplate(self.memory, p) if p else None

    def name(self) -> str:
        t = self.template()
        return t.behavior_name() if t else ""


class BehaviorTemplate(PirateMemoryObject):
    KI_TYPE = "BehaviorTemplate"

    def behavior_name(self) -> str:
        return self.read_string("m_behaviorName")


class ClientZone(PirateMemoryObject):
    KI_TYPE = "ClientZone"
    NAME_STRING = 0x28  # engine std::string (not serialized)

    def zone_id(self):
        return self.read_u32("m_id")

    def name(self) -> str:
        try:
            return self.memory.read_std_string(self.address + self.NAME_STRING)
        except PirateMemoryError:
            return ""


class Window(PirateMemoryObject):
    KI_TYPE = "Window"
    PARENT_PTR = 0x54  # not serialized
    TEXT = 0x1C8       # m_sText, on these classes and their subclasses
    TEXT_CLASSES = {"ControlText", "ControlEdit", "ControlRichEdit", "ControlList",
                    "ControlFreeChat", "WindowTip"}

    def text(self, classes: ClassNames) -> str:
        """What the window shows, or "" for one that has no text."""
        if self.TEXT_CLASSES.isdisjoint(classes.of(self.address)):
            return ""
        return self.memory.read_std_wstring(self.address + self.TEXT + 4)

    def name(self) -> str:
        try:
            return self.read_string("m_sName")
        except PirateMemoryError:
            return ""

    def children(self):
        return self.read_shared_vector("m_Children", Window, max_len=512)

    def rect(self):
        return struct.unpack("<iiii", self.memory.read_bytes(self._addr("m_Window"), 16))

    def style(self):  return self.read_u32("m_Style")
    def flags(self):  return self.read_u32("m_Flags")

    def parent(self):
        p = self.memory.read_ptr(self.address + self.PARENT_PTR)
        return Window(self.memory, p) if p else None

    def walk(self, max_depth=12):
        stack = [(0, self)]
        seen = set()
        while stack:
            depth, w = stack.pop()
            if w.address in seen or depth > max_depth:
                continue
            seen.add(w.address)
            yield depth, w
            try:
                kids = w.children()
            except PirateMemoryError:
                kids = []
            stack.extend((depth + 1, k) for k in reversed(kids))

    def find(self, path):
        node = self
        for name in path:
            node = next((c for c in node.children() if c.name() == name), None)
            if node is None:
                return None
        return node


class CombatGrid(PirateMemoryObject):
    KI_TYPE = "CombatGrid"

    def columns(self): return self.read_u32("m_columns")
    def rows(self):    return self.read_u32("m_rows")
    def origin(self):  return self.read_xyz("m_vOrigin")
    def center(self):  return self.read_xyz("m_vCenter")


class CombatUnit(PirateMemoryObject):
    KI_TYPE = "CombatUnit"

    def team_id(self):     return self.read_i32("m_nTeamID")
    def alliance_id(self): return self.read_u8("m_nAllianceID")
    def player_id(self):   return self.read_u64("m_nPlayerID")
    def object_id(self):   return self.read_u64("m_nObjectID")
    def health(self):      return self.read_i32("m_nHealth")
    def status(self):      return self.read_i32("m_nStatus")
    def hidden(self):      return self.read_bool("m_bHidden")
    def on_sideboard(self): return self.read_bool("m_bOnSideboard")

    def grid_position(self):
        return struct.unpack("<II", self.memory.read_bytes(self._addr("m_nPosition"), 8))


class CombatTeam(PirateMemoryObject):
    KI_TYPE = "CombatTeam"

    def team_id(self):      return self.read_i32("m_nTeamID")
    def alliance_id(self):  return self.read_i32("m_nAllianceID")
    def team_type(self):    return self.read_u8("m_nTeamType")
    def player_count(self): return self.read_u32("m_nPlayerCount")


class VictoryCondition(PirateMemoryObject):
    KI_TYPE = "VictoryCondition"


class VictoryConditionKillUnit(PirateMemoryObject):
    KI_TYPE = "VictoryConditionKillUnit"


class VictoryConditionProtectUnit(PirateMemoryObject):
    KI_TYPE = "VictoryConditionProtectUnit"


class VictoryConditionInteract(PirateMemoryObject):
    KI_TYPE = "VictoryConditionInteract"


class VictoryConditionList(PirateMemoryObject):
    KI_TYPE = "VictoryConditionList"


class CombatStateBehavior(PirateMemoryObject):
    KI_TYPE = "CombatStateBehavior"

    def current_stage(self): return self.read_i32("m_nCurrentStage")
    def current_turn(self):  return self.read_i32("m_nCurrentTurn")
    def fast_combat(self):   return self.read_bool("m_bFastCombat")
    def combat_type(self):   return self.read_i32("m_eCombatType")

    def grid(self):
        p = self.read_u32("m_pCombatGrid")
        return CombatGrid(self.memory, p) if p else None

    def teams(self): return self.read_pirate_list("m_teams", CombatTeam)
    def units(self): return self.read_pirate_list("m_units", CombatUnit)
    def conditions(self): return self.read_pirate_list("m_conditions", VictoryCondition)
