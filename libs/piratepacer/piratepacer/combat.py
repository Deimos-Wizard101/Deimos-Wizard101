"""Turn-based combat: read the board and give orders.

The client's combat interface keeps a planner for each unit the player commands,
listing the tiles it can move to and attack this turn. Orders go through the same
functions the client calls when a tile is clicked, so it applies its own checks and
draws the queued order as usual.
"""
import struct
from dataclasses import dataclass, field

from . import combat_data
from .memory import PirateMemoryError, resolve_unique
from .objects import (CombatStateBehavior, CoreObject, VictoryCondition, VictoryConditionInteract,
                      VictoryConditionKillUnit, VictoryConditionList, VictoryConditionProtectUnit)
from .scaleform import LIST_NODE_VALUE, STRING_TEXT, callee, list_nodes, operand

# CombatInterface::HandleTargetSet: a tile was clicked with a unit selected.
TARGET_SET_PATTERN = (
    "8B F1 8B 86 ?? ?? ?? ?? 8B 88 ?? ?? ?? ?? 8B 90 ?? ?? ?? ?? 89 4C 24 20 8B CA 6A 01 "
    "89 54 24 28 8B 90 ?? ?? ?? ?? 51 52 8B CE E8 ?? ?? ?? ?? 8B D8 85 DB 75 19"
)
SKIP_PATTERN = (
    "8B 88 ?? ?? ?? ?? 8B 90 ?? ?? ?? ?? 51 8B 4E ?? 52 E8 ?? ?? ?? ?? 33 C0 5E 83 C4 18 C2 04 00"
)
READY_PATTERN = (
    "8B 44 24 04 56 8B 71 ?? 68 ?? ?? ?? ?? 50 FF 15 ?? ?? ?? ?? 83 C4 08 8B CE 50 E8 ?? ?? ?? ?? "
    "33 C0 5E C2 04 00"
)
MOVIE_NAME = "Combat"
PLAN_STAGE = 3
MAX_TILES = 1024
PROP_TEAM = 0

# Combat data the reflection data does not cover.
UNIT_OBJECT = 0x150
STATS_VECTOR = 0xC0
STATS_ENTRY = 56
STATS_TOTAL = 0x28
STATS = (
    "WILL", "STRENGTH", "AGILITY", "ACCURACY", "ARMOR", "MAXHP", "CURRENT_HP", "DODGE",
    "ATTACKRANGE", "MOVERANGE", "ARMOR_PENETRATE", "COMMAND_RADIUS", "THREAT_GENERATION",
    "CRIT_RATING", "CRIT_DAMAGE", "DAMAGE", "DAMAGE_PHYSICAL", "DAMAGE_MAGICAL", "RESIST",
    "MAX_MANA", "CURRENT_MANA", "MAX_ENERGY", "CURRENT_ENERGY", "SPELL_POWER",
)
SHIP_STATS = {45: "SHIP_MAXHP", 46: "SHIP_CURRENT_HP"}
# Our side's units carry their talents; enemies only have them on their template.
TALENT_LISTS = {"TalentBehavior": (None, 0x38), "TalentBehaviorServer": (0x28, 0x48)}
TALENT_ID, TALENT_RANK = 0x24, 0x28
UNIT_CLASS, UNIT_LEVEL = 0x34, 0x38
ABILITY_TEMPLATE = 0x8C
ABILITY_CATEGORY = 0x6C
CATEGORIES = ("melee", "ranged", "magic")


@dataclass
class Unit:
    gid: int
    team: int
    alliance: int
    health: int
    position: tuple  # row, column
    owner: int = 0   # the player who commands it
    stats: dict = field(default_factory=dict)
    talents: list = field(default_factory=list)  # (template id, rank)
    template: int = 0
    class_id: int = 0
    level: int = 0

    @property
    def name(self) -> str:
        """The name the game shows; empty for players, who pick their own."""
        return combat_data.table("units").get(self.template, ("", 0))[0]

    @property
    def class_name(self) -> str:
        return combat_data.table("classes").get(self.class_id, ("", ""))[0]

    @property
    def rank(self) -> str:
        """mook, regular, elite, boss, companion, mercenary, player, pet or summon."""
        return combat_data.table("classes").get(self.class_id, ("", ""))[1]

    @property
    def is_prop(self) -> bool:
        return self.team == PROP_TEAM


@dataclass
class Tile:
    index: int
    address: int
    position: tuple


@dataclass
class Ability:
    """A basic attack (``power`` 0) or a power, with the tiles it can be used on."""

    entry: int    # the element of the planner's ability vector holding it
    address: int
    power: int
    data: dict    # see combat_data; None if unknown
    targets: list = field(default_factory=list)  # tile indexes


@dataclass
class Plan:
    """What one of the player's units can do this turn."""

    gid: int
    planner: int
    vector: int  # start of the planner's ability vector
    basic: Ability
    powers: list = field(default_factory=list)
    moves: list = field(default_factory=list)  # tile indexes


@dataclass(frozen=True)
class Objective:
    """One of the things that decide the fight. They can change while it goes on."""

    kind: str           # what follows VictoryCondition in the game's class, like "KillUnit"
    name: str           # the game's own note on it, in English
    units: tuple = ()   # template ids of the units or props it is about


@dataclass
class Battle:
    movie: int
    interface: int
    state: int
    stage: int
    turn: int
    player: int   # whose units ``plans`` covers
    units: dict   # gid -> Unit
    tiles: list
    plans: list
    objectives: list = field(default_factory=list)

    @property
    def planning(self) -> bool:
        return self.stage == PLAN_STAGE

    def awaiting_plans(self) -> list:
        """Units of ours the client has not planned for. Some never get a plan, such as
        summons that act on their own; the rest just have not been set up yet."""
        planned = {plan.gid for plan in self.plans}
        return [u for u in self.units.values() if u.owner == self.player
                and u.health > 0 and not u.is_prop and u.gid not in planned]

    def enemies_of(self, unit: Unit) -> list:
        return [u for u in self.units.values()
                if u.alliance != unit.alliance and u.health > 0 and not u.is_prop]

    def allies_of(self, unit: Unit) -> list:
        return [u for u in self.units.values()
                if u.alliance == unit.alliance and u.health > 0 and not u.is_prop]


def read_stats(memory, address: int) -> dict:
    """The totals a StatsBehavior keeps, by name."""
    begin, end = struct.unpack("<II", memory.read_bytes(address + STATS_VECTOR, 8))
    count = (end - begin) // STATS_ENTRY if begin and end > begin else 0
    if not len(STATS) <= count <= 1024:
        raise PirateMemoryError("unexpected stats layout")
    raw = memory.read_bytes(begin, count * STATS_ENTRY)
    names = dict(enumerate(STATS)) | {i: name for i, name in SHIP_STATS.items() if i < count}
    return {name: struct.unpack_from("<f", raw, i * STATS_ENTRY + STATS_TOTAL)[0] for i, name in names.items()}


class CombatReader:
    def __init__(self, memory, movies, classes=None):
        self.classes = classes
        self.memory = memory
        self.movies = movies
        self._layout = None
        self._behavior_names = {}  # template -> name

    def locate(self) -> dict:
        if self._layout is not None:
            return self._layout
        m = self.memory

        def u32(address, opcode):
            return m.read_u32(operand(m, address, opcode))

        def u8(address, opcode):
            return m.read_u8(operand(m, address, opcode))

        clicked = resolve_unique(m, TARGET_SET_PATTERN, "combat target")
        skip = resolve_unique(m, SKIP_PATTERN, "combat skip")
        ready = resolve_unique(m, READY_PATTERN, "combat ready")
        planner_of = callee(m, clicked + 0x2A)
        tile_at = callee(m, clicked + 0x63)
        ability_of = callee(m, clicked + 0x77)
        can_attack = callee(m, clicked + 0xA4)
        can_move = callee(m, clicked + 0xFC)
        power_of = callee(m, ability_of + 0x4F)
        self._layout = {
            "state": u8(clicked + 0x55, "8B 4E"),
            "grid": u32(clicked + 0x58, "8B 89"),
            "planners": u32(planner_of, "8B 81"),
            "planner_gid": u8(planner_of + 0x37, "8B 48"),
            "abilities": u32(ability_of + 0x1C, "8D B1") + 4,
            "tiles": u32(tile_at + 3, "8B 8E"),
            "tile_index": u32(clicked + 0x97, "0F B7 87"),
            "tile_position": u32(clicked + 0xAD, "81 C7"),
            "is_basic": u8(clicked + 0xB3, "80 7D"),
            "move_tiles": u8(can_move + 7, "39 69"),
            "attack_tiles": u8(can_attack + 7, "39 69"),
            "move": callee(m, clicked + 0x11D),
            "attack_kind": callee(m, clicked + 0x14C),
            "uses_approach": callee(m, clicked + 0x166),
            "approach_tile": callee(m, clicked + 0x176),
            "attack": callee(m, clicked + 0x282),
            "interact": callee(m, clicked + 0x25B),
            "power": callee(m, clicked + 0x225),
            "no_target": u32(clicked + 0xD6, "8B 15"),
            "power_data": u8(power_of, "8B 41"),
            "power_id": u8(power_of + 8, "8B 40"),
            "skip": callee(m, skip + 0x11),
            "ready": callee(m, ready + 0x1A),
        }
        return self._layout

    def _vector(self, address: int, limit: int = MAX_TILES) -> list:
        """The 4-byte words of a std::vector whose begin pointer is at ``address``."""
        begin, end = struct.unpack("<II", self.memory.read_bytes(address, 8))
        size = end - begin
        if not begin or size <= 0:
            return []
        if size % 4 or size > limit * 8:
            raise PirateMemoryError(f"implausible combat list at {address:#x}")
        return list(struct.unpack(f"<{size // 4}I", self.memory.read_bytes(begin, size)))

    def _interface(self):
        movie, interface = self.movies.find(MOVIE_NAME)
        state = interface and self.memory.read_ptr(interface + self.locate()["state"])
        return movie, interface, state

    def state(self):
        """The fight in progress, or None."""
        state = self._interface()[2]
        return CombatStateBehavior(self.memory, state) if state else None

    def _behaviors(self, unit_object: CoreObject) -> dict:
        found = {}
        for behavior in unit_object.behaviors() + unit_object.inactive_behaviors():
            template = self.memory.read_ptr(behavior.address + behavior.TEMPLATE_PTR)
            if template not in self._behavior_names:
                self._behavior_names[template] = behavior.name()
            found[self._behavior_names[template]] = behavior.address
        return found

    def _stats(self, behaviors: dict) -> dict:
        address = behaviors.get("StatsBehavior")
        if not address:
            return {}
        return read_stats(self.memory, address)

    def _talents(self, behaviors: dict) -> list:
        m = self.memory
        for name, (holder, offset) in TALENT_LISTS.items():
            address = behaviors.get(name)
            if address and holder is not None:
                address = m.read_ptr(address + holder)
            if address:
                talents = [m.read_ptr(node + LIST_NODE_VALUE)
                           for node in list_nodes(m, m.read_ptr(address + offset))]
                return [(m.read_u32(t + TALENT_ID), m.read_u8(t + TALENT_RANK))
                        for t in talents if t]
        return []

    def _class(self, behaviors: dict, template: int) -> tuple:
        """A unit's class id and level."""
        known = combat_data.table("classes")
        address = behaviors.get("UnitBehavior") or behaviors.get("UnitBehaviorServer")
        if address:
            class_id, level = struct.unpack("<II", self.memory.read_bytes(address + UNIT_CLASS, 8))
            if class_id in known:
                return class_id, level
        return combat_data.table("units").get(template, ("", 0))[1], 0

    def _units(self, state) -> dict:
        units = {}
        for unit in state.units():
            if unit.on_sideboard() or unit.hidden():
                continue
            target = self.memory.read_ptr(unit.address + UNIT_OBJECT)
            prop = unit.team_id() == PROP_TEAM
            known = CoreObject(self.memory, target) if target and not prop else None
            behaviors = self._behaviors(known) if known else {}
            template = CoreObject(self.memory, target).template_id() if target else 0
            class_id, level = self._class(behaviors, template)
            units[unit.object_id()] = Unit(
                gid=unit.object_id(), team=unit.team_id(), alliance=unit.alliance_id(),
                health=unit.health(), position=unit.grid_position(), owner=unit.player_id(),
                stats=self._stats(behaviors), talents=self._talents(behaviors),
                template=template, class_id=class_id, level=level,
            )
        return units

    def _objectives(self, conditions: list) -> list:
        """Those not reached yet."""
        found = []
        for condition in conditions:
            if condition.read_bool("m_bIsComplete"):
                continue
            names = self.classes.of(condition.address)
            if "VictoryConditionList" in names:
                inner = VictoryConditionList(self.memory, condition.address)
                found += self._objectives(inner.read_pirate_list("m_conditions", VictoryCondition))
                continue
            units = ()
            for cls, listed in ((VictoryConditionKillUnit, "m_unitList"), (VictoryConditionProtectUnit, "m_unitList"),
                                (VictoryConditionInteract, "m_propList")):
                if cls.KI_TYPE in names:
                    units = tuple(cls(self.memory, condition.address).read_pirate_list(listed))
            kind = names[0].removeprefix("VictoryCondition").removesuffix("Client")
            found.append(Objective(kind, condition.read_string("m_sDebugTag"), units))
        return found

    def _ability(self, entry: int, address: int, unit: Unit) -> Ability:
        at, m = self.locate(), self.memory
        power = 0
        if m.read_u8(address + at["is_basic"]):
            template = m.read_ptr(address + ABILITY_TEMPLATE)
            category = m.read_u32(template + ABILITY_CATEGORY) if template else None
            if category is None or category >= len(CATEGORIES):
                category = 0 if unit.stats.get("ATTACKRANGE", 1) <= 1 else 1
            data = combat_data.BASIC_ATTACKS[CATEGORIES[category]]
        else:
            source = m.read_ptr(address + at["power_data"])
            power = m.read_u32(source + at["power_id"]) if source else 0
            data = combat_data.ability(power)
        return Ability(entry=entry, address=address, power=power, data=data,
                       targets=self._vector(address + at["attack_tiles"]))

    def _plans(self, interface: int, units: dict, player: int) -> list:
        """The client also plans for units we don't command, enemies included."""
        at, m = self.locate(), self.memory
        plans = []
        for node in list_nodes(m, m.read_ptr(interface + at["planners"])):
            planner = m.read_ptr(node + LIST_NODE_VALUE)
            unit = units.get(m.read_u64(planner + at["planner_gid"]))
            if unit is None or unit.owner != player or unit.is_prop or unit.health <= 0:
                continue
            vector = m.read_ptr(planner + at["abilities"])
            abilities = [self._ability(vector + 8 * i, address, unit)
                         for i, address in enumerate(self._vector(planner + at["abilities"])[::2])
                         if address]
            basic = next((a for a in abilities if not a.power), None)
            if basic is None:
                continue
            plans.append(Plan(
                gid=unit.gid, planner=planner, vector=vector, basic=basic,
                powers=[a for a in abilities if a.power],
                moves=self._vector(basic.address + at["move_tiles"]),
            ))
        return plans

    def battle(self, player: int):
        """Everything about the fight in progress, or None. ``player`` is the global id
        of the player whose units to plan for. The board is only read while planning."""
        movie, interface, address = self._interface()
        if not address:
            return None
        at, m = self.locate(), self.memory
        state = CombatStateBehavior(m, address)
        stage, turn = state.current_stage(), state.current_turn()
        if stage != PLAN_STAGE:
            return Battle(movie, interface, address, stage, turn, player, {}, [], [])
        grid = m.read_ptr(address + at["grid"])
        tiles = []
        for tile in self._vector(grid + at["tiles"])[::2] if grid else []:
            index = struct.unpack("<H", m.read_bytes(tile + at["tile_index"], 2))[0]
            position = struct.unpack("<II", m.read_bytes(tile + at["tile_position"], 8))
            tiles.append(Tile(index, tile, position))
        units = self._units(state)
        return Battle(
            movie=movie, interface=interface, state=address,
            stage=stage, turn=turn, player=player,
            units=units, tiles=tiles, plans=self._plans(interface, units, player),
            objectives=self._objectives(state.conditions()),
        )

    def _order(self, battle: Battle, emit, site: int, site_len: int, plan: Plan = None,
               ability: Ability = None):
        """Run the instructions ``emit(code, scratch)`` adds, provided the client is
        still planning the same turn when the game thread gets there."""
        m = self.memory
        find = self.movies.locate()
        stage = battle.state + CombatStateBehavior.member("m_nCurrentStage")
        turn = battle.state + CombatStateBehavior.member("m_nCurrentTurn")
        scratch = m.allocate(48)
        try:
            name = MOVIE_NAME.encode()
            m.write_bytes(scratch, bytes(STRING_TEXT) + name.ljust(16, b"\0")
                          + struct.pack("<II", len(name), 15))
            m.write_bytes(scratch + 32, struct.pack("<iii", -1, -1, 0))
            code = Code()
            code.raw("8B 0D", self.movies.camera.game_client_global)  # mov ecx,[client]
            code.raw("85 C9").jump("74", "end")
            code.raw("8B 89", find["view"])                           # mov ecx,[ecx+view]
            code.raw("85 C9").jump("74", "end")
            code.call(find["find_movie"], scratch)
            code.raw("3D", battle.movie).jump("75", "end")            # cmp eax,movie
            for address, expected in (
                (battle.interface + self.locate()["state"], battle.state),
                (stage, PLAN_STAGE),
                (turn, battle.turn),
                *(((plan.planner + self.locate()["abilities"], plan.vector),
                   (ability.entry, ability.address)) if ability else ()),
            ):
                code.raw("81 3D", address, expected).jump("75", "end")
            emit(code, scratch + 32)
            code.raw("C7 05", scratch + 40, 1)                        # reached the end
            code.label("end")
            m.one_shot(site, site_len, code.build())
            if not m.read_u32(scratch + 40):
                raise PirateMemoryError("the turn moved on before the order was given")
        finally:
            m.free(scratch)

    def move(self, battle, plan, tile, site, site_len):
        at = self.locate()
        self._order(battle, lambda code, _: code.call(
            at["move"], *_gid(plan.gid), tile.address + at["tile_position"], this=battle.state,
        ), site, site_len, plan, plan.basic)

    def use(self, battle, plan, ability: Ability, target, tile, site, site_len):
        """Use an attack or power on ``target``, standing on ``tile``, or on the tile
        itself if ``target`` is None. For those that need to walk up first, the client
        picks where to stand; -1,-1 means where the unit is."""
        at = self.locate()
        position = tile.address + at["tile_position"]
        power = (ability.power, 0) if ability.power else ()
        order = at["power" if ability.power else "interact" if target is not None and target.is_prop else "attack"]

        if target is None:
            nobody = _gid(self.memory.read_u64(at["no_target"]))
            self._order(battle, lambda code, _: code.call(
                order, *_gid(plan.gid), *nobody, position, *power, this=battle.state,
            ), site, site_len, plan, ability)
            return

        def emit(code, stand):
            code.call(at["attack_kind"], position, this=ability.address)
            code.raw("85 C0").jump("74", "end")
            code.raw("8B C8")                                         # mov ecx,eax
            code.call(at["uses_approach"])
            code.raw("84 C0").raw("B8", tile.address).jump("74", "chosen")
            code.call(at["approach_tile"], plan.planner, ability.address, tile.address, 1,
                      this=battle.interface)
            code.raw("85 C0").jump("74", "send")
            code.label("chosen")
            for i in (0, 4):
                code.raw("8B 88", at["tile_position"] + i)            # mov ecx,[eax+pos]
                code.raw("89 0D", stand + i)                          # mov [stand],ecx
            code.label("send")
            code.call(order, *_gid(plan.gid), *_gid(target.gid), stand, *power, this=battle.state)

        self._order(battle, emit, site, site_len, plan, ability)

    def skip(self, battle, plan, site, site_len):
        self._order(battle, lambda code, _: code.call(
            self.locate()["skip"], *_gid(plan.gid), this=battle.state,
        ), site, site_len, plan)

    def ready(self, battle, site, site_len):
        """Press Done: the turn plays out once everyone in the fight is ready."""
        self._order(battle, lambda code, _: code.call(
            self.locate()["ready"], 1, this=battle.state,
        ), site, site_len)


def _gid(gid: int) -> tuple:
    return gid & 0xFFFFFFFF, gid >> 32


class Code:
    """Just enough of an x86 assembler for short call sequences."""

    def __init__(self):
        self._bytes = bytearray()
        self._labels = {}
        self._jumps = []

    def raw(self, opcode: str, *operands):
        self._bytes += bytes.fromhex(opcode)
        for value in operands:
            self._bytes += struct.pack("<I", value & 0xFFFFFFFF)
        return self

    def jump(self, short_opcode: str, label: str):
        """Conditional jump, given as its rel8 opcode and emitted as rel32."""
        self._bytes += bytes([0x0F, int(short_opcode, 16) + 0x10]) + bytes(4)
        self._jumps.append((len(self._bytes), label))
        return self

    def call(self, function: int, *args, this: int = None):
        for value in reversed(args):
            self.raw("68", value)
        if this is not None:
            self.raw("B9", this)
        return self.raw("B8", function).raw("FF D0")

    def label(self, name: str):
        self._labels[name] = len(self._bytes)

    def build(self) -> bytes:
        for end, label in self._jumps:
            struct.pack_into("<i", self._bytes, end - 4, self._labels[label] - end)
        return bytes(self._bytes)
