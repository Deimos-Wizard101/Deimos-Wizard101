"""The order of the player's companions and powers.

The client keeps both as numbered slots. Changing one is what closing the
companion or powers page does after dragging things around: the client renumbers
its own list and sends the server the new order.
"""
import struct
from dataclasses import dataclass

from .combat_data import table
from .memory import PirateMemoryError, resolve_unique
from .objects import CoreObject, PirateMemoryObject
from .scaleform import callee

# Both pages' save functions build a list object, fill it and hand it to a sender.
COMPANIONS_PATTERN = (
    "8B 42 70 53 FF D0 6A 01 6A 30 E8 ?? ?? ?? ?? 83 C4 08 89 44 24 ?? 85 C0 C6 84 24 ?? ?? ?? ?? 07 74 10 "
    "8B 4F 04 8B 17 51 52 8B C8 E8 ?? ?? ?? ?? EB 02 33 C0 50 8D 4C 24 ?? C6 84 24 ?? ?? ?? ?? 06 E8 ?? ?? ?? ?? "
    "8B 4C 24 ?? 8D 44 24 ?? 50 C6 84 24 ?? ?? ?? ?? 08 E8 ?? ?? ?? ?? 8D 4C 24 ?? C6 84 24 ?? ?? ?? ?? 06 E8"
)
COMPANION_CALLS = {"new": 10, "companion": 43, "share": 65, "add_companion": 87, "release": 104}
COMPANION_LIST_PATTERN = (
    "6A 01 6A 30 E8 ?? ?? ?? ?? 83 C4 08 89 44 24 38 85 C0 C6 84 24 ?? ?? ?? ?? 04 74 09 8B C8 E8 ?? ?? ?? ?? "
    "EB 02 33 C0 50 8D 4C 24 4C C6 84 24 ?? ?? ?? ?? 01 E8"
)
COMPANION_LIST_CALLS = {"companion_list": 30}
SEND_COMPANIONS_PATTERN = "80 7E 60 00 74 12 8B 4C 24 ?? 8D 44 24 ?? 50 E8 ?? ?? ?? ?? 8B 44 24 20 8B 4E 54"
SEND_COMPANIONS_CALLS = {"send_companions": 15}

POWER_LIST_PATTERN = (
    "6A 01 6A 30 33 DB E8 ?? ?? ?? ?? 83 C4 08 89 44 24 ?? 3B C5 C6 84 24 ?? ?? ?? ?? 05 74 09 8B C8 E8 ?? ?? ?? ?? "
    "EB 02 33 C0 50 8D 4C 24 ?? C6 84 24 ?? ?? ?? ?? 02 E8"
)
POWER_LIST_CALLS = {"power_list": 32}
ADD_POWER_PATTERN = "8B 40 3C 0F B7 CB 3B C1 74 0B 8B 4C 24 ?? 53 50 E8"
ADD_POWER_CALLS = {"add_power": 16}
SEND_POWERS_PATTERN = "8D 44 24 10 50 8B CB E8 ?? ?? ?? ?? 8D 8E AC 00 00 00 E8 ?? ?? ?? ?? 8D 4C 24 10 C7 44 24 30 FF FF FF FF E8"
SEND_POWERS_CALLS = {"send_powers": 7}

LIST_SIZE, ENTRY_SIZE = 0x30, 0x30  # what the client allocates for them
POWER_SLOT = 0x34  # PowerData, not in the reflection data


class ArmyBehavior(PirateMemoryObject):
    KI_TYPE = "ArmyBehavior"


class PowerBehavior(PirateMemoryObject):
    KI_TYPE = "PowerBehavior"


class UnitBehavior(PirateMemoryObject):
    KI_TYPE = "UnitBehavior"


class InventoryBehavior(PirateMemoryObject):
    KI_TYPE = "InventoryBehavior"


class PowerData(PirateMemoryObject):
    KI_TYPE = "PowerData"


@dataclass(frozen=True)
class Companion:
    gid: int
    template_id: int
    name: str
    slot: int


@dataclass(frozen=True)
class Power:
    template_id: int
    name: str
    slot: int


def rearranged(current: list, wanted: list) -> list:
    """``current`` with ``wanted`` first, in that order, and the rest as they were."""
    if len(set(wanted)) != len(wanted):
        raise ValueError("the same thing is in the order twice")
    missing = [w for w in wanted if w not in current]
    if missing:
        raise ValueError(f"not in the current list (read it again?): {missing[0]}")
    return [*wanted, *(c for c in current if c not in wanted)]


def _u32(value: int) -> bytes:
    return struct.pack("<I", value & 0xFFFFFFFF)


class _Code:
    """Calls to run on the game thread. ``at`` is a scratch area for shared pointers."""

    def __init__(self, functions: dict):
        self.functions = functions
        self.code = b""

    def call(self, name: str, *args, this=None):
        """``this`` is an address, or None when ecx holds it already."""
        self.code += b"".join(b"\x68" + _u32(a) for a in reversed(args))
        if this is not None:
            self.code += b"\xb9" + _u32(this)               # mov ecx, this
        self.code += b"\xb8" + _u32(self.functions[name]) + b"\xff\xd0"  # mov eax, function; call eax

    def create(self, name: str, size: int, pointer: int, *args):
        """Make an object and store a shared pointer to it at ``pointer``. Arguments
        are numbers, or the instruction that pushes them."""
        self.call("new", size, 1)
        self.code += b"\x83\xc4\x08"                        # add esp, 8
        self.code += b"".join(a if isinstance(a, bytes) else b"\x68" + _u32(a) for a in reversed(args))
        self.code += b"\x8b\xc8\xb8" + _u32(self.functions[name]) + b"\xff\xd0"  # mov ecx, eax; call it
        self.code += b"\x50"                                # push eax
        self.call("share", this=pointer)

    def load_this(self, pointer: int):
        self.code += b"\x8b\x0d" + _u32(pointer)            # mov ecx, [pointer]

    def for_each(self, rows: list, body):
        """Run the code ``body()`` adds for each row, a tuple of numbers, with esi at the
        row and ebx counting. The rows go into the code: the client has little free
        space to put any in, too little for the same code once per row."""
        table = b"".join(_u32(value) for row in rows for value in row)
        self.code += b"\xe8" + _u32(len(table)) + table + b"\x5e"  # call past the table; pop esi
        self.code += b"\x33\xdb"                            # xor ebx, ebx
        start = len(self.code)
        body()
        self.code += b"\x83\xc6" + bytes([4 * len(rows[0])]) + b"\x43"     # add esi, row size; inc ebx
        self.code += b"\x81\xfb" + _u32(len(rows)) + b"\x0f\x8c"           # cmp ebx, rows; jl start
        self.code += _u32(start - len(self.code) - 4)

    def only_if(self, *checks) -> bytes:
        """The code, skipped unless every (address, value) still holds."""
        out = self.code
        for address, value in reversed(checks):
            # cmp dword ptr [address], value; jne past it all
            out = b"\x81\x3d" + _u32(address) + _u32(value) + b"\x0f\x85" + _u32(len(out)) + out
        return out


class Ordering:
    def __init__(self, memory, classes):
        self.memory = memory
        self.classes = classes
        self._functions = None

    def locate(self) -> dict:
        if self._functions is None:
            found = {}
            for pattern, calls, what in (
                (COMPANIONS_PATTERN, COMPANION_CALLS, "companion order"),
                (COMPANION_LIST_PATTERN, COMPANION_LIST_CALLS, "companion order list"),
                (SEND_COMPANIONS_PATTERN, SEND_COMPANIONS_CALLS, "companion order sender"),
                (POWER_LIST_PATTERN, POWER_LIST_CALLS, "power order list"),
                (ADD_POWER_PATTERN, ADD_POWER_CALLS, "power order entry"),
                (SEND_POWERS_PATTERN, SEND_POWERS_CALLS, "power order sender"),
            ):
                site = resolve_unique(self.memory, pattern, what)
                found |= {name: callee(self.memory, site + at) for name, at in calls.items()}
            self._functions = found
        return self._functions

    def _behavior(self, owner, cls):
        for behavior in owner.behaviors():
            if cls.KI_TYPE in self.classes.of(behavior.address):
                return cls(self.memory, behavior.address)
        raise PirateMemoryError(f"no {cls.KI_TYPE} to read")

    def _companions(self, player) -> tuple:
        army = self._behavior(player, ArmyBehavior)
        found = {}
        for unit in army.read_pirate_list("m_itemList", CoreObject):
            behavior = self._behavior(unit, UnitBehavior)
            slot_at = behavior._addr("m_nArmySlot")
            slot, = struct.unpack("<H", self.memory.read_bytes(slot_at, 2))
            known = table("units").get(unit.template_id())
            found[Companion(unit.global_id(), unit.template_id(),
                            known[0] if known else unit.object_name(), slot)] = slot_at
        return army, dict(sorted(found.items(), key=lambda item: item[0].slot))

    def companions(self, player) -> list:
        return list(self._companions(player)[1])

    def set_companions(self, player, wanted: list, site: int, site_len: int):
        army, slots = self._companions(player)
        order = rearranged(list(slots), wanted)
        if order == list(slots):
            return

        def build(code, pointers):
            the_list, entry = pointers, pointers + 8
            code.create("companion_list", LIST_SIZE, the_list)

            def add():
                code.code += b"\x8b\x06\x66\x89\x18"         # mov eax, [esi]; mov [eax], bx
                code.create("companion", ENTRY_SIZE, entry, b"\xff\x76\x04", b"\xff\x76\x08")  # push [esi+4], [esi+8]
                code.load_this(the_list)
                code.call("add_companion", entry)
                code.call("release", this=entry)
            code.for_each([(slots[c], c.gid & 0xFFFFFFFF, c.gid >> 32) for c in order], add)
            code.call("send_companions", the_list, this=army.address)
            code.call("release", this=the_list)
        self._run(army, "m_itemList", build, site, site_len)

    def _powers(self, player) -> tuple:
        behavior = self._behavior(player, PowerBehavior)
        found = []
        for data in behavior.read_pirate_list("m_powers", PowerData):
            template_id = data.read_u32("m_powerID")
            known = table("abilities").get(template_id) or {}
            found.append(Power(template_id, known.get("title") or known.get("name") or "",
                               self.memory.read_u32(data.address + POWER_SLOT)))
        return behavior, sorted(found, key=lambda power: power.slot)

    def powers(self, player) -> list:
        return self._powers(player)[1]

    def set_powers(self, player, wanted: list, site: int, site_len: int):
        behavior, current = self._powers(player)
        moves = [(power.slot, index) for index, power in enumerate(rearranged(current, wanted))
                 if power.slot != index]
        if not moves:
            return

        def build(code, pointers):
            code.create("power_list", LIST_SIZE, pointers)
            for old, new in moves:
                code.load_this(pointers)
                code.call("add_power", old, new)
            code.call("send_powers", pointers, this=behavior.address)
            code.call("release", this=pointers)
        self._run(behavior, "m_powers", build, site, site_len)

    def _run(self, behavior, member: str, build, site: int, site_len: int):
        memory = self.memory
        code = _Code(self.locate())
        pointers = memory.allocate(16)
        memory.write_bytes(pointers, bytes(16))
        build(code, pointers)
        size_at = behavior._addr(member) + 8
        try:
            memory.one_shot(site, site_len, code.only_if(
                (behavior.address, memory.read_u32(behavior.address)),
                (size_at, memory.read_u32(size_at))))
        except PirateMemoryError:
            raise  # timed out, so the code may still be running
        except Exception:
            memory.free(pointers)
            raise
        memory.free(pointers)
