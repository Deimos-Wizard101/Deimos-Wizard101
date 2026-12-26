"""Ship combat: the broadside powers and the buttons that use them.

The powers have no key bindings, only Scaleform buttons, so the buttons' own
handlers are what gets called. They send whatever they are given, and it is the
movie that greys out a power on cooldown or out of range, so ``use`` makes the
same checks first.
"""
import struct
from dataclasses import dataclass

from .memory import PirateMemoryError, resolve_unique
from .objects import CoreObject
from .scaleform import list_nodes, operand

INTERFACE = "BroadsideInterface"
BEHAVIOR = "BroadsideCombatBehavior"
EFFECTS = "GameEffectBehavior"
COOLDOWN = "BroadsidePowerCooldownEffect"
INVENTORY = "InventoryBehavior"
ITEM_POWERS = "BroadsidePowerListBehavior"
STORAGE = "ShipStorageBehavior"

CAN_USE_VALID = 0x54     # cmp byte [edi+valid],0 in the CanUsePower handler
CAN_USE_IN_RANGE = 0x5D

BEHAVIOR_POWERS = 0x28   # the behavior's template, which lists the powers
BEHAVIOR_TARGET = 0x48
POWER_LIST = 0x48
POWER_ID = 0x24          # BroadsidePowerEntry.m_powerID
EFFECT_LIST = 0x38
COOLDOWN_POWER = 0x78
LIST_VALUE = 8
STORAGE_SHIPS = 0x38
STORAGE_BOTTLED = 0x70
STORAGE_ACTIVE = 0x78     # global ID of the ship in use, kept while it is bottled
INVENTORY_ITEMS = 0x38
INVENTORY_EQUIPPED = 0x8C   # std::map keyed by the item's global ID
MAP_HEAD = 4
NODE_KEY = 0x10
NODE_NIL = 0x21


@dataclass(frozen=True)
class ShipFight:
    target: int      # global ID of the targeted ship, 0 without one
    powers: tuple    # the power buttons, in order
    ready: tuple     # those not on cooldown
    can_target: bool # the target is an enemy
    in_range: bool   # the target can be fired at from here
    interface: int


class ShipCombat:
    def __init__(self, memory, movies, classes):
        self.memory = memory
        self.movies = movies
        self.classes = classes
        self._layout = None
        self._equip = None

    def _handler(self, name: str) -> int:
        """The function a movie callback of this name is registered with."""
        m = self.memory
        text = resolve_unique(m, "00 " + name.encode().hex(" ") + " 00", name) + 1
        site = resolve_unique(m, "B8 ?? ?? ?? ?? 50 68 " + struct.pack("<I", text).hex(" "), f"{name} handler")
        return m.read_u32(site + 1)

    def locate(self) -> dict:
        if self._layout is None:
            m = self.memory
            can_use = self._handler("CanUsePower")
            self._layout = {
                "can_use": can_use,
                "use": self._handler("PowerUsed"),
                "next_target": self._handler("SelectNextTarget"),
                "valid": m.read_u32(operand(m, can_use + CAN_USE_VALID, "80 BF")),
                "in_range": m.read_u32(operand(m, can_use + CAN_USE_IN_RANGE, "80 BF")),
            }
        return self._layout

    def _behavior(self, ship, name: str) -> int:
        return next((b.address for b in ship.behaviors() if name in self.classes.of(b.address)), 0)

    def _values(self, head: int) -> list:
        return [self.memory.read_ptr(node + LIST_VALUE) for node in list_nodes(self.memory, head)]

    def _equipped(self, inventory: int) -> set:
        m = self.memory
        head = m.read_ptr(m.read_ptr(inventory + INVENTORY_EQUIPPED) + MAP_HEAD)
        found, pending = {}, [m.read_ptr(head + 4)]
        while pending:
            node = pending.pop()
            if node in found or m.read_u8(node + NODE_NIL):
                continue
            if len(found) >= 256:
                raise PirateMemoryError("the ship's equipment could not be read")
            found[node] = m.read_u64(node + NODE_KEY)
            pending += [m.read_ptr(node), m.read_ptr(node + 8)]
        return set(found.values())

    def _item_powers(self, ship) -> list:
        """The powers of the ship's equipment, which most of the buttons come from."""
        m = self.memory
        inventory = self._behavior(ship, INVENTORY)
        if not inventory:
            return []
        equipped, powers = self._equipped(inventory), []
        for address in self._values(m.read_ptr(inventory + INVENTORY_ITEMS)):
            item = CoreObject(m, address)
            listing = self._behavior(item, ITEM_POWERS) if item.global_id() in equipped else 0
            if listing:
                head = m.read_ptr(m.read_ptr(listing + BEHAVIOR_POWERS) + POWER_LIST)
                powers += [m.read_u32(node + LIST_VALUE) for node in list_nodes(m, head)]
        return powers

    def powers(self, ship) -> tuple:
        """The ship's powers in the order of their buttons, and those not on cooldown."""
        m = self.memory
        broadside = self._behavior(ship, BEHAVIOR)
        listing = m.read_ptr(broadside + BEHAVIOR_POWERS) if broadside else 0
        if not listing:
            return (), ()
        # The first power is the ship's basic shot, which has no button.
        own = [m.read_u32(p + POWER_ID) for p in self._values(m.read_ptr(listing + POWER_LIST))[1:]]
        powers = tuple(dict.fromkeys(own + self._item_powers(ship)))
        effects = self._behavior(ship, EFFECTS)
        if not effects:
            raise PirateMemoryError("the ship's cooldowns could not be read")
        cooling = {
            m.read_u32(e + COOLDOWN_POWER)
            for e in self._values(m.read_ptr(effects + EFFECT_LIST)) if COOLDOWN in self.classes.of(e)
        }
        return powers, tuple(p for p in powers if p not in cooling)

    def fight(self, ship):
        """The state of the ship's guns, or None when there is nothing to fire them with."""
        at, m = self.locate(), self.memory
        interface = self.movies.find_interface(INTERFACE, self.classes)
        broadside = self._behavior(ship, BEHAVIOR)
        if not interface or not broadside or not m.read_ptr(broadside + BEHAVIOR_POWERS):
            return None
        powers, ready = self.powers(ship)
        return ShipFight(
            target=m.read_u64(broadside + BEHAVIOR_TARGET),
            powers=powers,
            ready=ready,
            can_target=bool(m.read_u8(interface + at["valid"])),
            in_range=bool(m.read_u8(interface + at["in_range"])),
            interface=interface,
        )

    def use(self, fight: ShipFight, power: int, site: int, site_len: int) -> bool:
        """Press a power's button if the client would let the player; returns whether it did."""
        if power not in fight.ready:
            raise PirateMemoryError("this power is on cooldown")
        at, m = self.locate(), self.memory
        done = m.allocate(8)
        try:
            m.write_bytes(done, bytes(8))
            m.one_shot(site, site_len, _use_code(at, fight.interface, m.read_u32(fight.interface), power, done))
            return bool(m.read_u8(done))
        finally:
            m.free(done)

    def equip_handler(self) -> int:
        if self._equip is None:
            self._equip = self._handler("RequestEquipItem")
        return self._equip

    def active_template(self, player) -> int:
        """The template id of the ship in use, or 0."""
        ship_id = self.active(player)[0]
        ships = self._values(self.memory.read_ptr(self._behavior(player, STORAGE) + STORAGE_SHIPS)) if ship_id else ()
        return next((s.template_id() for s in (CoreObject(self.memory, a) for a in ships)
                     if s.global_id() == ship_id), 0)

    def active(self, player) -> tuple:
        """The global ID of the ship in use, 0 without one, and whether it is bottled."""
        storage = self._behavior(player, STORAGE)
        if not storage:
            return 0, True
        return self.memory.read_u64(storage + STORAGE_ACTIVE), bool(self.memory.read_u8(storage + STORAGE_BOTTLED))

    def bottle(self, ship_id: int, bottled: bool, site: int, site_len: int):
        """Do what the hand button of the ship equipment window does."""
        m = self.memory
        request = m.allocate(8)  # its ID is returned here
        try:
            m.one_shot_thiscall(site, site_len, self.equip_handler(), request,
                                args=(request, ship_id & 0xFFFFFFFF, ship_id >> 32, int(not bottled)))
        finally:
            m.free(request)

    def next_target(self, fight: ShipFight, site: int, site_len: int):
        m = self.memory
        m.one_shot(site, site_len, _guarded(
            fight.interface, m.read_u32(fight.interface), _call(self.locate()["next_target"], fight.interface)
        ))


def _u32(value) -> bytes:
    return struct.pack("<I", value)


def _call(function, this, *args) -> bytes:
    pushes = b"".join(b"\x68" + _u32(a) for a in reversed(args))
    return pushes + b"\xb9" + _u32(this) + b"\xb8" + _u32(function) + b"\xff\xd0"  # mov ecx; mov eax; call eax


def _guarded(interface, vtable, body) -> bytes:
    """Run ``body`` only while the interface is still the object that was read."""
    return b"\x81\x3d" + _u32(interface) + _u32(vtable) + b"\x75" + bytes([len(body)]) + body


def _use_code(at, interface, vtable, power, done) -> bytes:
    use = _call(at["use"], interface, power) + b"\xc6\x05" + _u32(done) + b"\x01"
    ask = _call(at["can_use"], interface, power) + b"\x84\xc0\x74" + bytes([len(use)])
    return _guarded(interface, vtable, ask + use)
