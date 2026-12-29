"""A hooked Pirate101 client, the Pirate-side counterpart of wizwalker's Client.

Only the surface Deimos needs is implemented: identity (handle/pid/title),
hook lifecycle, player position/orientation/zone, speed, teleport, the quest
goal position and a few UI-tree helpers. Memory access is synchronous zhol
work; the async methods run it off the event loop so a slow read never stalls
the backend.
"""
import asyncio
import time
from dataclasses import dataclass

from loguru import logger
from .utils import XYZ, Orient

from . import GAME_ID, keyboard
from .camera import FreeCamera
from .combat import PLAN_STAGE, CombatReader, read_stats
from .crew import Crew
from .deck import Deck
from .dialogue import DialogueReader
from .hooks import ALL_HOOKS, LOOT_NOTICE_HOOKS, REQUIRED_HOOKS
from .instances import pid_from_handle, pid_alive, set_window_client_rect, window_rect
from .memory import PirateMemory, PirateMemoryError, resolve_unique
from .message_box import MessageBox
from .notices import Notices
from .objects import ClassNames, ClientObject, Window
from .ordering import InventoryBehavior, Ordering
from .transition import TransitionSkip
from .pace import NORMAL, ZonePace
from .potions import Potions
from .quests import QuestReader
from .scaleform import MovieFinder, list_nodes
from .services import ENTER_NOW, QUEST, RESUME, ServiceMenu
from .ships import ShipCombat
from .window import GameWindow
from .windlanes import read_windlane

# MovementBehavior is an engine object (not in the reflection data): offsets
# from piratepacer, the player pointer re-read from the hook's own displacement.
MB_SPEED = 0x3C
SHIP_FLAGS = 0x44  # InertialMovementBehavior
SHIP_STOPPED = 0x100
SHIP_CONTROLLER = 0x108
# The ship's controller subscribing its handler to the space key's event.
STOP_SHIP_PATTERN = "68 ?? ?? ?? ?? 8D 4C 24 ?? BB ?? ?? ?? ?? FF 15 ?? ?? ?? ?? 8B 4E 2C 55 53 56 8D 54 24 ?? 52 C7 44 24 ?? 0D 00 00 00 E8"
STOP_SHIP_OPERAND = 10
LOOT_OWNERS = 0x4C  # CombatLootInfoBehavior: the players the chest is for
LOOT_TAKEN = 0x74
POTION = 100  # what one takes from the mana bar
# TeleportCooldownInterface::GoToOrigin
GO_HOME_PATTERN = (
    "83 EC 14 56 8B F1 C7 44 24 04 00 00 00 00 E8 ?? ?? ?? ?? 83 F8 64 7E 07 E8 ?? ?? ?? ?? EB 39 6A 0F "
    "68 ?? ?? ?? ?? 8D 4C 24 10 E8 ?? ?? ?? ?? 68 ?? ?? ?? ?? 68 ?? ?? ?? ?? 68 ?? ?? ?? ?? 68 17 02 00 00"
)
SHOP_ASIDE = 300  # how far a shopkeeper is from where a quest leads when it does not mean them
LIFE_FOUNTAINS = {437178, 492130}
DOCKS = {511078}
DOCK_REACH = 600.0  # from the place to board a ship
# Picked up by coming close: template id -> what it restores, whether it is at sea.
WISPS = {516237: ("health", False), 518079: ("mana", False), 476091: ("health", True), 476092: ("mana", True)}
SIGIL_STATE = 0x4C  # SigilBehavior.m_eState
SIGIL_READY, SIGIL_COMPLETING = 1, 4
SIGIL_STRATEGY = 0x64  # SigilBehavior.m_pStrategyInfo
DUNGEON_STRATEGY = "PirateInstanceSigilStrategyInfo"  # others start player fights
SIGIL_REACH = 500.0
WISP_REACH = {False: 200.0, True: 9000.0}
MB_INPUT = 0xA8


# Where the client stores the account's ID after login, inside GameClient.
USER_ID_PATTERN = (
    "8B 08 8B 40 04 89 8E ?? ?? ?? ?? 89 4C 24 14 8D BE ?? ?? ?? ?? 68 ?? ?? ?? ?? 8B CF"
)
USER_ID_OPERAND = 7

PLAYER_NAME = "Player Object"
CHAT_LOG_PATH = ("WorldView", "ChatWindow", "chatLogContainer", "chatLogContainerInterior", "chatLog")


@dataclass(frozen=True)
class Vitals:
    health: float
    max_health: float
    mana: float
    max_mana: float
    ship_health: float
    max_ship_health: float

    @property
    def health_share(self) -> float:
        return self.health / self.max_health if self.max_health else 1.0

    @property
    def mana_share(self) -> float:
        return self.mana / self.max_mana if self.max_mana else 1.0

    @property
    def potions(self) -> int:
        return int(self.mana // POTION)

    @property
    def ship_share(self) -> float:
        return self.ship_health / self.max_ship_health if self.max_ship_health else 0.0


@dataclass(frozen=True)
class Wisp:
    gid: int
    kind: str
    position: XYZ
    reach: float


class OffLoop:
    """The methods of ``target`` as coroutines that keep memory access off the event loop."""

    def __init__(self, target):
        self._target = target

    def __getattr__(self, name):
        method = getattr(self._target, name)

        async def call(*args):
            return await asyncio.to_thread(method, *args)
        return call


class Entity:
    """An object near the player, as it was when listed."""

    def __init__(self, source: ClientObject, name: str):
        self._source = source
        self.name = name
        self.address = source.address
        self.gid = source.global_id()
        self.position = source.location()
        self.scale = source.scale()

    def _location(self) -> XYZ:
        if self._source.global_id() != self.gid:
            raise PirateMemoryError(f"{self.name} is gone")
        return self._source.location()

    async def location(self) -> XYZ:
        """Where it is now."""
        return await asyncio.to_thread(self._location)


class PirateClient:
    game = GAME_ID

    def __init__(self, window_handle: int):
        self.window_handle = window_handle
        self.process_id = pid_from_handle(window_handle)
        if not self.process_id:
            raise PirateMemoryError(f"no process for window {window_handle}")
        self.title = "Pirate101"
        self.memory = PirateMemory(self.process_id)
        self.camera = FreeCamera(self.memory)
        self.window = GameWindow(self.memory)
        movies = MovieFinder(self.memory, self.camera)
        self.dialogue = DialogueReader(self.memory, movies)
        self.classes = ClassNames(self.memory)
        self.combat = CombatReader(self.memory, movies, self.classes)
        self.pace = ZonePace(self.memory)
        self.transitions = TransitionSkip(self.memory)
        self.quests = QuestReader(self.memory)
        self.ships = ShipCombat(self.memory, movies, self.classes)
        self.deck = Deck(self.memory, self.classes)
        self.ordering = Ordering(self.memory, self.classes)
        self.crew_state = Crew(self.memory, self.classes, self.ordering, self.combat)
        self.potions = Potions(self.memory, movies)
        self.notices = Notices(self.memory, movies)
        self.message_box = MessageBox(self.memory, movies, self.classes)
        self._go_home = None
        self.services = ServiceMenu(self.memory, movies, self.classes)
        self._user_id_offset = None
        self._stop_handler = None
        self.hooks = {}
        self.hooked = False
        self._hook_lock = asyncio.Lock()
        # Deimos-side bookkeeping mirrors the wizwalker client attributes it pokes.
        self.player_gid = None
        self.helper_clients = []
        self.client_being_helped = None
        self.playstyle = None

    def __repr__(self):
        return f"<PirateClient {self.title} handle={self.window_handle} pid={self.process_id}>"

    def is_running(self) -> bool:
        return pid_alive(self.process_id)

    def _activate_hooks_sync(self):
        failures = {}
        for cls in ALL_HOOKS:
            hook = cls()
            try:
                hook.install(self.memory)
                self.hooks[hook.name] = hook
            except Exception as e:
                failures[hook.name] = e
                hook.remove(self.memory)
        missing = [n for n in REQUIRED_HOOKS if n not in self.hooks]
        if missing:
            self._close_sync()
            raise PirateMemoryError(
                f"required Pirate101 hook(s) failed: "
                + "; ".join(f"{n}: {failures.get(n)}" for n in missing)
            )
        for name, err in failures.items():
            logger.warning(f"Pirate101 optional hook '{name}' not installed: {err}")

    async def activate_hooks(self):
        async with self._hook_lock:
            if self.hooked:
                return
            await asyncio.to_thread(self._activate_hooks_sync)
            self.hooked = True

    def _close_sync(self):
        try:
            self._set_pace_sync(NORMAL)
        except Exception as e:
            logger.debug(f"Pirate101 zone speed not restored: {e}")
        try:
            self.transitions.disable()
        except Exception as e:
            logger.debug(f"Pirate101 transition screen not restored: {e}")
        for hook in list(self.hooks.values()):
            hook.remove(self.memory)
        self.hooks.clear()
        self.hooked = False

    async def close(self):
        async with self._hook_lock:
            await asyncio.to_thread(self._close_sync)

    def _hook_value(self, name: str) -> int:
        hook = self.hooks.get(name)
        if hook is None:
            raise PirateMemoryError(f"Pirate101 hook '{name}' is not active")
        return hook.value(self.memory)

    def _movement_behavior(self) -> int:
        return self._hook_value("player")

    def _live_movement_behavior(self) -> int:
        """For writing: raises while the game has no player, as when changing zones."""
        hook = self.hooks.get("player")
        if hook is None:
            raise PirateMemoryError("Pirate101 hook 'player' is not active")
        mb = hook.live_value(self.memory)
        if not mb:
            raise PirateMemoryError("player not in world")
        return mb

    def _player(self) -> int:
        mb = self._movement_behavior()
        if not mb:
            return 0
        return self.memory.read_ptr(mb + self.hooks["player"].player_offset)

    def _player_object(self):
        player = self._player()
        return ClientObject(self.memory, player) if player else None

    def _position_owner(self):
        """The object whose position moves the player: the ship while sailing."""
        player = self._player_object()
        if player is None:
            return None
        if player.on_boat():
            boat = player.parent()
            if boat is not None:
                return boat
        return player

    async def _run(self, fn, *args):
        return await asyncio.to_thread(fn, *args)

    async def in_world(self) -> bool:
        try:
            return bool(await self._run(self._player))
        except PirateMemoryError:
            return False

    async def player_object(self) -> int:
        return await self._run(self._player)

    def _require_owner(self):
        owner = self._position_owner()
        if owner is None:
            raise PirateMemoryError("player not in world")
        return owner

    def _require_player(self):
        player = self._player_object()
        if player is None:
            raise PirateMemoryError("player not in world")
        return player

    def _live_player(self):
        """The player, for writing to it or having the game act on it."""
        self._live_movement_behavior()
        return self._require_player()

    async def body_position(self) -> XYZ:
        return await self._run(lambda: self._require_owner().location())

    async def orientation(self) -> Orient:
        return Orient(*await self._run(lambda: self._require_owner().orientation()))

    async def write_yaw(self, yaw: float):
        def _write():
            self._live_movement_behavior()
            self._require_owner().write_yaw(yaw)
        await self._run(_write)

    async def scale(self) -> float:
        return await self._run(lambda: self._require_player().scale())

    async def write_scale(self, scale: float):
        await self._run(lambda: self._live_player().write_scale(scale))

    async def user_id(self) -> int:
        """The logged-in account's ID, 0 before login."""
        def _read():
            if self._user_id_offset is None:
                site = resolve_unique(self.memory, USER_ID_PATTERN, "account ID")
                self._user_id_offset = self.memory.read_u32(site + USER_ID_OPERAND)
            game_client = self.camera.game_client()
            return self.memory.read_u64(game_client + self._user_id_offset) if game_client else 0
        return await self._run(_read)

    async def global_id(self) -> int:
        return await self._run(lambda: self._require_player().global_id())

    async def is_on_ship(self) -> bool:
        def _read():
            player = self._player_object()
            return player is not None and player.on_boat()
        return await self._run(_read)

    async def is_on_deck(self) -> bool:
        """On board a ship, at its wheel or not."""
        def _read():
            player = self._player_object()
            return player is not None and player.on_deck()
        return await self._run(_read)

    async def is_adrift(self) -> bool:
        """On a ship at sea without being at its wheel. In a port, where the game also
        puts the player on deck, one just walks ashore."""
        if await self.is_on_ship() or not await self.is_on_deck():
            return False
        return not await self.entities_of(DOCKS)

    async def is_held(self) -> bool:
        """Whether the game keeps the player in place on land, as before a fight."""
        def _read():
            player = self._player_object()
            return player is not None and not player.on_boat() and player.movement_holds() != 0
        return await self._run(_read)

    async def zone_name(self) -> str:
        def _read():
            player = self._player_object()
            zone = player.zone() if player is not None else None
            return zone.name() if zone is not None else ""
        try:
            return await self._run(_read)
        except PirateMemoryError:
            return ""

    async def zone_tag_id(self) -> int:
        return await self._run(lambda: self._require_player().zone_tag_id())

    async def behavior_names(self) -> list:
        def _read():
            player = self._require_player()
            return [b.name() for b in player.behaviors()]
        return await self._run(_read)

    async def entities(self) -> list:
        """Every object the client has around the player, the player included."""
        def _read():
            player = self._require_player()
            root = player
            for _ in range(8):  # player, ship, world
                parent = root.parent()
                if parent is None:
                    break
                root = parent
            found = []
            for child in ClientObject(self.memory, root.address).children():
                try:
                    is_player = child.address == player.address
                    found.append(Entity(child, PLAYER_NAME if is_player else child.object_name()))
                except PirateMemoryError:
                    continue  # it left while we were reading
            return found
        return await self._run(_read)

    async def entities_with_templates(self) -> list:
        """The entities around, each with the id of the template it was made from."""
        entities = await self.entities()

        def _read():
            found = []
            for entity in entities:
                try:
                    found.append((entity, entity._source.template_id()))
                except PirateMemoryError:
                    continue  # it left while we were reading
            return found
        return await self._run(_read)

    async def entities_of(self, template_ids) -> list:
        """The entities around that were made from one of these templates."""
        return [e for e, template_id in await self.entities_with_templates() if template_id in template_ids]

    async def life_fountain(self):
        """The life fountain of this zone, or None. It heals through the interact key."""
        return next(iter(await self.entities_of(LIFE_FOUNTAINS)), None)

    def _stats(self, owner) -> dict:
        for behavior in owner.behaviors():
            if self.classes.of(behavior.address)[:1] == ("StatsBehavior",):
                return read_stats(self.memory, behavior.address)
        raise PirateMemoryError("no stats to read")

    async def hull_share(self, ship) -> float:
        """The share of its health a ship from ``entities()`` has left."""
        stats = await self._run(lambda: self._stats(ship._source))
        return stats["SHIP_CURRENT_HP"] / stats["SHIP_MAXHP"] if stats.get("SHIP_MAXHP") else 1.0

    async def vitals(self) -> Vitals:
        """The health and mana of the player, and the health of the ship while sailing."""
        def _read():
            player = self._require_player()
            own = self._stats(player)
            ship = self._stats(player.parent()) if player.on_deck() else {}
            return Vitals(own["CURRENT_HP"], own["MAXHP"], own["CURRENT_MANA"], own["MAX_MANA"],
                          ship.get("SHIP_CURRENT_HP", 0.0), ship.get("SHIP_MAXHP", 0.0))
        return await self._run(_read)

    async def use_potion(self):
        """Press the potion button. The game ignores it when a potion cannot be used."""
        await self._on_game_thread(self.potions.use)

    async def windlanes(self) -> list:
        """The windlanes of the skyway the player is in."""
        entities = await self.entities()

        def _read():
            found = []
            for entity in entities:
                try:
                    found.append(read_windlane(self.memory, self.classes, entity._source))
                except PirateMemoryError:
                    continue  # it left while we were reading
            return [lane for lane in found if lane]
        return await self._run(_read)

    async def wisps(self, sailing: bool) -> list:
        """The wisps around that can be picked up on land, or at sea."""
        return [Wisp(e.gid, WISPS[template_id][0], e.position, WISP_REACH[sailing])
                for e, template_id in await self.entities_with_templates()
                if template_id in WISPS and WISPS[template_id][1] == sailing]

    async def companions(self) -> list:
        """The player's companions in their order; the first ones join fights first."""
        return await self._run(lambda: self.ordering.companions(self._require_player()))

    async def set_companion_order(self, wanted: list):
        """Put these (from ``companions()``) first, in this order. The rest follow as they were."""
        await self._reorder(self.ordering.companions, self.ordering.set_companions, wanted)

    async def crew(self) -> list:
        """The companions in their order, with their stats and whether they can fight."""
        return await self._run(lambda: self.crew_state.members(self._require_player()))

    async def player_unit(self):
        """The player's own stats and talents, as a combat unit."""
        return await self._run(lambda: self.crew_state.player_unit(self._require_player()))

    async def end_rest(self, companion):
        """Take a companion off bed rest, wounded as it may be."""
        await self._on_game_thread(
            lambda site, site_len: self.crew_state.end_rest(self._live_player(), companion, site, site_len))

    async def backpack(self):
        """How many items the player carries and may carry."""
        def _read():
            behavior = self.ordering._behavior(self._require_player(), InventoryBehavior)
            return (self.memory.read_u32(behavior._addr("m_itemList") + 8), behavior.read_u32("m_maximumSize"))
        return await self._run(_read)

    async def powers(self) -> list:
        """The player's powers in their order."""
        return await self._run(lambda: self.ordering.powers(self._require_player()))

    async def set_power_order(self, wanted: list):
        """Put these (from ``powers()``) first, in this order. The rest follow as they were."""
        await self._reorder(self.ordering.powers, self.ordering.set_powers, wanted)

    async def _reorder(self, read, write, wanted):
        if await self.in_combat():
            raise PirateMemoryError("the order cannot be changed during a fight")

        def _write(site, site_len):
            write(self._live_player(), wanted, site, site_len)

        def _is_done():
            names = [(entry.template_id, entry.name) for entry in read(self._require_player())[:len(wanted)]]
            return names == [(entry.template_id, entry.name) for entry in wanted]
        await self._on_game_thread(_write)
        if not await self._run(_is_done):
            raise PirateMemoryError("the client did not take the new order")

    async def combat_chests(self) -> list:
        """The chests a fight left for this player that are still to be opened."""
        entities = await self.entities()

        def _read():
            me = self._require_player().global_id()
            return [e for e in entities if self._is_chest_for(e, me)]
        return await self._run(_read)

    def _is_chest_for(self, entity, player: int) -> bool:
        m = self.memory
        try:
            for b in entity._source.behaviors():
                if "CombatLootInfoBehavior" in self.classes.of(b.address):
                    owners = list_nodes(m, m.read_ptr(b.address + LOOT_OWNERS))
                    return not m.read_u8(b.address + LOOT_TAKEN) and any(m.read_u64(n + 8) == player for n in owners)
        except PirateMemoryError:
            pass  # it left while we were reading
        return False

    async def find_entity(self, name: str = "", gid: int = None):
        """The entity with this ID, or the nearest whose name contains ``name``."""
        entities = await self.entities()
        if gid is not None:
            return next((e for e in entities if e.gid == gid), None)
        here = await self.body_position()
        named = [e for e in entities if name.lower() in e.name.lower()]
        return min(named, key=lambda e: e.position.distance(here), default=None)

    async def speed_multiplier(self) -> float:
        def _read():
            mb = self._movement_behavior()
            return self.memory.read_f32(mb + MB_SPEED) if mb else 1.0
        return await self._run(_read)

    async def write_speed_multiplier(self, value: float):
        def _write():
            self.memory.write_f32(self._live_movement_behavior() + MB_SPEED, float(value))
        await self._run(_write)

    async def skip_transitions(self, enabled: bool):
        await self._run(self.transitions.enable if enabled else self.transitions.disable)

    def _set_pace_sync(self, speed: float):
        if "player" not in self.hooks:
            return
        self._live_movement_behavior()
        player = self._player_object()
        zone = player.zone() if player is not None else None
        if zone is not None:
            self.pace.set(zone.address, speed)

    async def apply_pace(self, speed: float):
        """Run the zone at ``speed`` while a fight plays out or the player sails, and
        normally otherwise.
        Planning stays at normal speed too, so its countdown does. Call it often:
        nothing in the client tells us when a stage changes."""
        def _apply():
            state = self._combat_state()
            stage = state.current_stage() if state is not None else 0
            if 0 < stage < 8:
                fast = stage != PLAN_STAGE
            else:
                player = self._player_object()
                fast = player is not None and player.on_boat()
            self._set_pace_sync(speed if fast else NORMAL)
        await self._run(_apply)

    async def restore_pace(self):
        await self._run(self._set_pace_sync, NORMAL)

    def _moving_ship(self) -> int:
        """The controller of the ship the player is sailing, or 0 if it is stopped."""
        player = self._player_object()
        if player is None or not player.on_boat():
            return 0
        for b in self._require_owner().behaviors():
            if "InertialMovementBehavior" in self.classes.of(b.address):
                if self.memory.read_u32(b.address + SHIP_FLAGS) & SHIP_STOPPED:
                    return 0
                return self.memory.read_ptr(b.address + SHIP_CONTROLLER)
        return 0

    async def stop_ship(self):
        """Do what the space key does at sea, unless the ship is stopped already: the
        key also sets it going again."""
        def _is_needed():
            if not self._moving_ship():
                return False
            if self._stop_handler is None:
                site = resolve_unique(self.memory, STOP_SHIP_PATTERN, "ship stop")
                self._stop_handler = self.memory.read_u32(site + STOP_SHIP_OPERAND)
            return True

        def _press(site, site_len):
            controller = self._moving_ship()
            if controller:
                self.memory.one_shot_thiscall(site, site_len, self._stop_handler, controller)

        if "root_window" in self.hooks and await self._run(_is_needed):
            await self._on_game_thread(_press)

    def _teleport_sync(self, xyz, nudge=True):
        self._live_movement_behavior()
        self._require_owner().write_location(xyz)
        if nudge:
            # Pulse the movement-input bits so the client sends the new position.
            for flag in (64, 32, 0):
                self.memory.write_u32(self._live_movement_behavior() + MB_INPUT, flag)
                time.sleep(0.03)

    async def teleport(self, xyz: XYZ, nudge: bool = True, on_deck: bool = False):
        """Move the player, or their ship while they are at its wheel. Somebody walking
        the deck at sea stays put unless ``on_deck`` says it is a place there: they
        would leave the ship behind."""
        if not on_deck and await self.is_adrift():
            logger.debug(f"Client {self.title} - Not teleporting off the deck of a ship. Take its wheel first.")
            return
        # A ship keeps its speed through a teleport, and would sail straight past.
        await self.stop_ship()
        await self._run(self._teleport_sync, xyz, nudge)

    async def quest_position(self) -> XYZ:
        def _read():
            hook = self.hooks.get("quest")
            base = self._hook_value("quest")
            if not base:
                raise PirateMemoryError("quest goal not available yet")
            return XYZ(*self.memory.read_vec3(base + hook.position_offset))
        return await self._run(_read)

    async def quest_teleport(self):
        pos = await self.quest_position()
        await self.teleport(pos)
        return pos

    async def quest_goal(self):
        """The goal the quest arrow leads to, or None."""
        def _read():
            helper = self._hook_value("quest")
            return self.quests.goal(helper) if helper else None
        return await self._run(_read)

    async def can_interact(self) -> bool:
        """Whether the interact key would do something here."""
        return await self._run(self.quests.interactions) > 0

    async def prompt_owners(self) -> set:
        """Global ids of what the interact key would use here."""
        return await self._run(self.quests.interaction_owners)

    async def is_shop_prompt(self, target) -> bool:
        """Whether the interact key would only open a shop or a trainer's list, by somebody
        who is not at ``target``."""
        owners = await self.prompt_owners()
        near = [e for e in await self.entities() if e.gid in owners]

        def _sells(entity):
            return any("VendorBehavior" in name or "TrainPlayerBehavior" in name for behavior in entity._source.behaviors()
                       for name in self.classes.of(behavior.address))
        return bool(near) and all([e.position.distance(target) > SHOP_ASIDE and await self._run(lambda: _sells(e))
                                   for e in near])

    async def interact(self):
        """Do what the interact key does. Key presses stop arriving once the window
        has been in the background for a while; this does not depend on them."""
        await self._on_game_thread(self.quests.interact)

    async def enter_dungeon(self) -> bool:
        """If the menu of a dungeon's sigil is open, pick "Resume", or "Enter Now" when
        that is not there. Never gives up the progress in another dungeon for it."""
        return await self._pick(lambda: self.services.find(RESUME) or self.services.find(ENTER_NOW))

    async def pick_quest(self, quest_id: int) -> bool:
        """If somebody's menu of what to talk about is open, pick this quest."""
        return await self._pick(lambda: self.services.find(QUEST, quest_id))

    async def _pick(self, find) -> bool:
        found = await self._run(find)
        if found is None:
            return False
        picked = []
        await self._on_game_thread(lambda *site: picked.append(self.services.pick(found, *site)))
        return picked[0]

    async def asks_to_leave(self) -> bool:
        """Whether the game is asking if the player wants to leave the dungeon."""
        return await self._run(self.message_box.find_exit) is not None

    async def leave_dungeon(self):
        """Say yes to that. The dungeon starts over the next time."""
        found = await self._run(self.message_box.find_exit)
        if found is not None:
            await self._on_game_thread(self.message_box.accept, found)

    async def _sigils(self) -> list:
        """The (entity, SigilBehavior) of the sigils the player stands at."""
        entities = await self.entities()

        def _read():
            here, found = self._require_owner().location(), []
            for entity in entities:
                if entity.position.distance(here) > SIGIL_REACH:
                    continue
                try:
                    found += [(entity, b.address) for b in entity._source.behaviors()
                              if "SigilBehavior" in self.classes.of(b.address)]
                except PirateMemoryError:
                    continue  # it left while we were reading
            return found
        return await self._run(_read)

    async def is_sigil_starting(self) -> bool:
        """Whether the sigil the player stands at is counting down or letting them in."""
        sigils = await self._sigils()
        return await self._run(lambda: any(
            SIGIL_READY < self.memory.read_i32(address + SIGIL_STATE) <= SIGIL_COMPLETING for _, address in sigils))

    async def dungeon_sigil(self):
        """Where the dungeon sigil the player stands at is, or None."""
        sigils = await self._sigils()

        def _read():
            for entity, address in sigils:
                strategy = self.memory.read_ptr(address + SIGIL_STRATEGY)
                if strategy and DUNGEON_STRATEGY in self.classes.of(strategy):
                    return entity.position
            return None
        return await self._run(_read)

    async def ship_fight(self):
        """The guns of the ship the player is sailing, or None."""
        def _read():
            player = self._player_object()
            ship = player.parent() if player is not None and player.on_boat() else None
            return self.ships.fight(ship) if ship is not None else None
        return await self._run(_read)

    async def use_ship_power(self, fight, power: int) -> bool:
        used = []
        await self._on_game_thread(lambda *site: used.append(self.ships.use(fight, power, *site)))
        return used[0]

    async def next_ship_target(self, fight):
        await self._on_game_thread(self.ships.next_target, fight)

    async def ship_powers_ready(self) -> bool:
        """Whether a power is off cooldown on the ship the player is on, at the wheel or not."""
        return await self._run(lambda: self._on_board(lambda ship: bool(self.ships.powers(ship)[1]), False))

    async def is_ship_missing(self, position: XYZ) -> bool:
        """Whether this is where one boards a ship, and the player's own is not at this
        dock. A story that moves the player somewhere leaves the ship behind."""
        around = await self.entities_with_templates()
        if not any(t in DOCKS and e.position.distance(position) <= DOCK_REACH for e, t in around):
            return False
        ship_id, _ = await self._run(lambda: self.ships.active(self._require_player()))
        return bool(ship_id) and all(e.gid != ship_id for e, _ in around)

    async def is_on_own_ship(self) -> bool:
        """Whether the ship the player is on is theirs, and not one of another player."""
        def _read():
            player = self._require_player()
            return player.on_deck() and player.parent().global_id() == self.ships.active(player)[0]
        return await self._run(_read)

    async def own_ship_template(self) -> int:
        """The template id of the player's ship, or 0 without one."""
        return await self._run(lambda: self.ships.active_template(self._require_player()))

    async def go_home(self):
        """What the skull button does: go to Skull Island. Does nothing while that cools down."""
        def _call(site, site_len):
            if self._go_home is None:
                self._go_home = resolve_unique(self.memory, GO_HOME_PATTERN, "skull button")
            button = self.services.movies.find_interface("TeleportCooldownInterface", self.classes)
            if button:
                self.memory.one_shot_thiscall(site, site_len, self._go_home, button)
        await self._on_game_thread(_call)

    async def fetch_ship(self) -> bool:
        """Bottle the ship, or unbottle it here if it is bottled. Returns whether it is on its way."""
        ship_id, bottled = await self._run(lambda: self.ships.active(self._require_player()))
        await self._on_game_thread(lambda *site: self.ships.bottle(ship_id, not bottled, *site))
        return bottled

    def _on_board(self, read, otherwise):
        player = self._require_player()
        return read(ClientObject(self.memory, player.parent().address)) if player.on_deck() else otherwise

    async def at_wheel(self) -> bool:
        return await self._run(lambda: self.deck.at_wheel(self._require_player()))

    async def leave_wheel(self):
        """Stop the ship and step away from its wheel."""
        await self.stop_ship()
        await self._on_game_thread(lambda *site: self.deck.leave_wheel(self._live_player(), *site))

    async def wheel_position(self):
        """Where the wheel of the ship the player is on is, or None."""
        return await self._run(lambda: self._on_board(self.deck.wheel, None))

    async def deck_tokens(self) -> list:
        """The tokens on the deck of the ship the player is on."""
        around = [entity._source for entity in await self.entities()]
        return await self._run(lambda: self._on_board(lambda ship: self.deck.tokens(ship, around), []))

    def _combat_state(self):
        return self.combat.state()

    async def combat_state(self):
        return await self._run(self._combat_state)

    async def combat_stage(self) -> int:
        def _read():
            csb = self._combat_state()
            if csb is None:
                return 0
            return csb.current_stage()
        try:
            return await self._run(_read)
        except PirateMemoryError:
            return 0

    async def in_combat(self) -> bool:
        return 0 < await self.combat_stage() < 8

    async def fight_health(self) -> dict:
        """The health of everyone in the fight, by global id, whatever its stage."""
        def _read():
            state = self.combat.state()
            return {unit.object_id(): unit.health() for unit in state.units()} if state is not None else {}
        return await self._run(_read)

    async def battle(self):
        """The board, units and legal orders of the fight in progress, or None."""
        def _read():
            if self.combat.state() is None:
                return None
            return self.combat.battle(self._require_player().global_id())
        return await self._run(_read)

    async def order_move(self, battle, plan, tile):
        await self._on_game_thread(self.combat.move, battle, plan, tile)

    async def order_use(self, battle, plan, ability, target, tile):
        await self._on_game_thread(self.combat.use, battle, plan, ability, target, tile)

    async def order_skip(self, battle, plan):
        await self._on_game_thread(self.combat.skip, battle, plan)

    async def ready_turn(self, battle):
        await self._on_game_thread(self.combat.ready, battle)

    def _root_window(self):
        hook = self.hooks.get("root_window")
        manager = self._hook_value("root_window")
        if not manager:
            return None
        for off in hook.root_candidates():
            try:
                root = self.memory.read_ptr(manager + off)
                if root and Window(self.memory, root).name() == "Root":
                    hook.root_offset = off
                    return Window(self.memory, root)
            except PirateMemoryError:
                continue
        return None

    async def root_window(self):
        return await self._run(self._root_window)

    def _window_text(self, window) -> str:
        try:
            return window.text(self.classes)
        except PirateMemoryError:
            return ""

    async def window_tree(self, max_depth: int = 12) -> list:
        """[(depth, name, class, text)] of the live UI tree, for the dev tools."""
        def _walk():
            root = self._root_window()
            if root is None:
                return []
            return [(depth, window.name(), next(iter(self.classes.of(window.address)), ""),
                     self._window_text(window)) for depth, window in root.walk(max_depth)]
        return await self._run(_walk)

    async def chat_text(self):
        """Everything in the chat window, with its formatting tags; None without one."""
        def _read():
            root = self._root_window()
            log = root.find(CHAT_LOG_PATH) if root is not None else None
            return log.text(self.classes) if log is not None else None
        return await self._run(_read)

    async def window_rect_at(self, path):
        """Where a UI window is drawn, (left, top, right, bottom) in the client area."""
        def _read():
            root = self._root_window()
            window = root.find(path) if root is not None else None
            if window is None:
                return None
            left, top, right, bottom = window.rect()
            width, height = right - left, bottom - top
            parent = window.parent()
            while parent is not None:
                x, y, *_ = parent.rect()
                left, top = left + x, top + y
                parent = parent.parent()
            # The root covers the whole picture, in the interface's own units.
            root_left, _, root_right, _ = root.rect()
            scale = self.camera.render_size()[0] / max(1, root_right - root_left)
            return tuple(int(v * scale) for v in (left, top, left + width, top + height))
        return await self._run(_read)

    async def window_from_path(self, path):
        def _find():
            root = self._root_window()
            return root.find(path) if root is not None else None
        return await self._run(_find)

    async def _on_game_thread(self, action, *args):
        """Run ``action(*args, site, site_len)`` with the root-window hook's site to
        itself: that site is on the game thread and already proven to run, and a
        one-shot payload cannot share a site with an installed hook."""
        def borrow_site():
            hook = self.hooks.get("root_window")
            if hook is None:
                raise PirateMemoryError(
                    "this needs the Pirate101 root_window hook, which is not active"
                )
            hook.remove(self.memory)
            try:
                action(*args, hook.site, hook.replaced_len)
            finally:
                hook.install(self.memory)

        await self._change_hooks(borrow_site)

    async def _change_hooks(self, change):
        """The worker thread outlives a cancelled caller, so the lock has to as well:
        otherwise close() could run in the middle and leave a hook behind."""
        async def locked():
            async with self._hook_lock:
                await self._run(change)

        await asyncio.shield(locked())

    async def current_notice(self):
        """The name of an open page about something the player just got, or None."""
        return await self._run(self.notices.current)

    async def close_notice(self, name: str):
        await self._on_game_thread(self.notices.close, name)

    async def dismiss_warning(self) -> bool:
        """Press OK on a message box that only tells something, like a full bank. False when there is none."""
        found = await self._run(self.message_box.find_warning)
        if found is None:
            return False
        await self._on_game_thread(self.message_box.accept, found)
        return True

    async def current_dialogue(self):
        """The open NPC conversation, or None."""
        return await self._run(self.dialogue.current)

    async def advance_dialogue(self, dialogue):
        """Press More / Done / Accept, whichever ``dialogue`` is showing."""
        await self._on_game_thread(self.dialogue.press, dialogue, False)

    async def decline_dialogue(self, dialogue):
        """Press Decline on a quest offer."""
        if not dialogue.can_decline:
            raise PirateMemoryError("this dialogue has no Decline button")
        await self._on_game_thread(self.dialogue.press, dialogue, True)

    async def disable_drops(self):
        """Stop the client announcing items it receives, in popups and in chat."""
        def install():
            if not self.hooked:
                raise PirateMemoryError("hooks are not active")
            added = []
            try:
                for cls in LOOT_NOTICE_HOOKS:
                    if cls.name not in self.hooks:
                        hook = cls()
                        added.append(hook)
                        hook.install(self.memory)
                        self.hooks[hook.name] = hook
            except Exception:
                for hook in added:
                    self.hooks.pop(hook.name, None)
                    hook.remove(self.memory)
                raise

        await self._change_hooks(install)

    async def enable_drops(self):
        def remove():
            for cls in LOOT_NOTICE_HOOKS:
                hook = self.hooks.pop(cls.name, None)
                if hook is not None:
                    hook.remove(self.memory)

        await self._change_hooks(remove)

    async def tap_key(self, key: str, seconds: float = 0.1):
        """Press a letter or digit key in this client's window, focused or not."""
        await self._run(keyboard.tap, self.window_handle, key, seconds)

    async def toggle_freecam(self):
        """Flip the client's own free camera on or off."""
        await self._on_game_thread(self.camera.toggle)

    async def is_freecam(self) -> bool:
        return await self._run(self.camera.is_active)

    async def camera_position(self) -> XYZ:
        return await self._run(self.camera.position)

    async def selected_camera(self):
        """The camera controller in charge of the view."""
        return OffLoop(await self._run(self.camera.selected))

    async def camera_view(self) -> dict:
        """What is needed to project a point in the world onto the window."""
        return await self._run(
            lambda: {**self.camera.selected().view(), "size": self.camera.render_size()}
        )

    async def elastic_camera(self):
        """The camera controller that follows the player."""
        return OffLoop(await self._run(self.camera.elastic))

    async def fit_camera_aspect(self):
        await self._run(self.camera.fit_aspect)

    async def restore_camera_aspect(self):
        await self._run(self.camera.restore_aspect)

    def window_rectangle(self):
        return window_rect(self.window_handle)

    async def enable_window_resizing(self, borderless: bool = False, timeout: float = 5.0):
        """Switch to a freely sizable window and wait for the client to adopt it."""
        def _enable():
            # Leaving fullscreen changes the display mode, and the client answers
            # that by re-applying its saved (fullscreen) setting during the very
            # rebuild we asked for. Asking again once it has settled sticks.
            deadline = time.monotonic() + timeout
            settled = 0
            while settled < 5:
                if time.monotonic() >= deadline:
                    raise PirateMemoryError("the client did not switch to a resizable window")
                if self.window.rebuild_pending():
                    settled = 0
                elif not self.window.enable_resizing(borderless):
                    settled += 1
                else:
                    settled = 0
                time.sleep(0.1)
        await self._run(_enable)

    async def release_window_resizing(self):
        await self._run(self.window.release)

    async def place_window(self, x: int, y: int, width: int, height: int) -> bool:
        return await self._run(
            set_window_client_rect, self.window_handle, x, y, width, height
        )
