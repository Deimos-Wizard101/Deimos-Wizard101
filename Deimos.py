import asyncio
import ctypes
import datetime
import os
import queue
import re
import statistics
import subprocess
import sys
import threading
import time
import traceback
if sys.platform == "darwin" and __name__ == "__main__" and not getattr(sys, "_deimos_launcher", False):
    from src.macos_runtime import launch_signed
    launch_signed(__file__, sys.argv[1:])
if sys.platform == "win32":
    import winreg
from typing import List

import pyperclip
import requests
import wizlaunch
import wizwalker
from loguru import logger

# import pypresence
from pypresence import AioPresence
from wizwalker import XYZ, HotkeyListener, Keycode, ModifierKeys, Orient, utils
from wizwalker.client_handler import Client, ClientHandler
from wizwalker.errors import HookNotActive, HookNotReady
from wizwalker.extensions.scripting import teleport_to_friend_from_list
from wizwalker.extensions.wizsprinter.pirate_combat import PirateAutoCombat, playstyle as pirate_playstyle
from wizwalker.extensions.wizsprinter.sprinty_combat import SprintyCombat
from wizwalker.extensions.wizsprinter.wiz_navigator import toZone, toZoneDisplayName
from wizwalker.memory.memory_objects.camera_controller import ElasticCameraController
from wizwalker.memory.memory_objects.window import Window
from wizwalker.utils import get_all_wizard_handles, get_foreground_window

from src import bot_registry, discsdk, updater, wizpatch_runner
from src import gui as deimosgui
from src.auto_pet import nomnom
from src.client_resizing import ClientResizingManager
from src.pirate_chests import PirateChestCollector
from src.pirate_wisps import PirateWispCollector
from src.pirate_crew import PirateCrew
from src.pirate_powers import PiratePowers
from src import game_mode
from src.pirate_resizing import PirateResizingManager
from src.command_parser import execute_flythrough, parse_command
from src.config_combat import (
    StrCombatConfigProvider,
    default_config,
    delegate_combat_configs,
)
from src.deimoslang import vm
from src.drop_logger import logging_loop, pirate_drops, find_new_stuff
from src.entity_collision import get_world_display_name, get_zone_display_name
from src.gui import GUIKeys
from src.gui_inputs import param_input, trunc
from src.paths import advance_dialog_path, decline_quest_path, play_button_path
from src.questing import Quester
from src.pirate_questing import PirateQuester
from src.pirate_potions import PiratePotionDrinker
from src.pirate_sigil import PirateSigilFarmer
from src.settings_manager import DeimosSettings
from src import app_dirs
from src.game_install import configure_game_install, configure_pirate_game
from piratepacer import GAME_ID as PIRATE_GAME_ID, GAME_NAME as PIRATE_GAME_NAME
from piratepacer.client import PirateClient
from piratepacer.install import (
    ensure_freecam_bindings,
    find_pirate_install,
)
from piratepacer.memory import PirateMemoryError
from piratepacer.instances import get_all_pirate_handles
from piratepacer.boards import ZoneBoards
from piratepacer.enemies import EnemyNames
from piratepacer.zones import ZoneNames
from src.startup import wait_for_client_or_close
from src.sigil import Sigil
from src.sprinty_client import SprintyClient

# from src.combat_new import Fighter
from src.stat_viewer import total_stats
from src.teleport_math import calc_Distance, collision_tp, navmap_tp, prewarm_zone
from src.tokenizer import tokenize
from src.utils import (  # , assign_pet_level
    auto_potions,
    auto_potions_force_buy,
    collect_wisps_with_limit,
    get_window_from_path,
    index_with_str,
    is_free,
    is_visible_by_path,
    override_wiz_install_using_handle,
    read_webpage,
    to_world,
    try_task_coro,
)
from src.world_to_screen import (
    get_camera_state,
    pirate_camera_state,
    project_point,
    world_to_screen,
)

if sys.platform == "win32":
    cMessageBox = ctypes.windll.user32.MessageBoxW
else:
    def cMessageBox(hwnd, text, caption, flags):
        logger.error(f"{caption}: {text}")
        return 0

tool_version: str = "3.15.0"
tool_name: str = "Deimos"
tool_author: str = "Deimos-Wizard101"
repo_name: str = tool_name + "-Wizard101"
branch: str = "main"
repo_path_raw: str = (
    f"https://raw.githubusercontent.com/{tool_author}/{repo_name}/refs/heads/{branch}"
)

type_format_dict = {
    "char": "<c",
    "signed char": "<b",
    "unsigned char": "<B",
    "bool": "?",
    "short": "<h",
    "unsigned short": "<H",
    "int": "<i",
    "unsigned int": "<I",
    "long": "<l",
    "unsigned long": "<L",
    "long long": "<q",
    "unsigned long long": "<Q",
    "float": "<f",
    "double": "<d",
}


def prepare_pirate_freecam(install):
    try:
        if not ensure_freecam_bindings(install):
            logger.warning(
                "Pirate101 has no config file yet; freecam controls will work from the next launch."
            )
    except (OSError, UnicodeError) as e:
        logger.warning(f"Could not add the Pirate101 freecam controls: {e}")


def remove_if_exists(file_name: str, sleep_after: float = 0.1):
    if os.path.exists(file_name):
        os.remove(file_name)
        time.sleep(sleep_after)


def download_file(
    url: str, file_name: str, delete_previous: bool = False, debug: str = True
):
    if delete_previous:
        remove_if_exists(file_name)
    if debug:
        print(f"Downloading {file_name}...")
    with requests.get(url, stream=True) as r:
        with open(file_name, "wb") as f:
            for chunk in r.iter_content(chunk_size=128000):
                f.write(chunk)


# Default settings — JSON in AppData is authoritative
speed_multiplier = 5.0
use_potions = True
rpc_status = True
drop_status = True
anti_afk_status = True
auto_puzzle_status = False
gui_on_top = True
gui_langcode = "en"
gui_font = "Segoe UI"
gui_font_size = 9
use_team_up = False
buy_potions = True
client_resizing = True
chained_teleport = True
faster_loading_screens = True
client_to_follow = None
client_to_boost = None
questing_friend_tp = False
gear_switching_in_solo_zones = False
hitter_client = None
kill_minions_first = False
automatic_team_based_combat = False
discard_duplicate_cards = True
ignore_pet_level_up = False
only_play_dance_game = False
check_for_updates = True
auto_install_updates = False

settings = DeimosSettings()
settings.migrate_theme_from_settings()

# Load theme from dedicated theme file
theme_dict = settings.get_theme()

# Override globals from settings.json (authoritative after migration)
_json_settings = settings.get_settings()
speed_multiplier = _json_settings.get("speed_multiplier", speed_multiplier)
combat_speedup = _json_settings.get("combat_speedup", 5.0)
use_wounded_companions = _json_settings.get("use_wounded_companions", True)
pick_companions = _json_settings.get("pick_companions", True)
pick_powers = _json_settings.get("pick_powers", True)
use_potions = _json_settings.get("use_potions", use_potions)
rpc_status = _json_settings.get("rich_presence", rpc_status)
drop_status = _json_settings.get("drop_logging", drop_status)
anti_afk_status = _json_settings.get("use_anti_afk", anti_afk_status)
auto_puzzle_status = _json_settings.get("auto_puzzle", auto_puzzle_status)
buy_potions = _json_settings.get("buy_potions", buy_potions)
client_resizing = _json_settings.get("client_resizing", client_resizing)
chained_teleport = _json_settings.get("chained_teleport", chained_teleport)
faster_loading_screens = _json_settings.get("faster_loading_screens", faster_loading_screens)
# Mirrors wizwalker Client._teleport_distance default; 0 disables hop splitting entirely.
CHAINED_TELEPORT_DISTANCE = 2000
client_resizing_manager = ClientResizingManager()
pirate_resizing_manager = PirateResizingManager()


async def _apply_account_window_config(client, handle, nick):
    """Apply a vault account's saved window/resolution/border config to its window.

    Only the window half (placement, resolution, borderless, resize border) — these
    need no in-game camera, so this runs at LAUNCH (before activate_hooks / player
    select). The camera frustum is corrected separately by the client-resizing tick
    loop once the client is hooked and the in-game camera exists."""
    try:
        cfg = wizlaunch.get_window_config(nick)
    except Exception:
        cfg = None
    if not cfg:
        return
    try:
        x, y, w, h, rw, rh, locked, borderless = cfg
        # Route through the manager so it reuses its single per-client forcer
        # (a second setMode hook would race the resize loop's forcer and fail).
        if not await client_resizing_manager.apply_account_window(
                client, handle, x, y, w, h, rw, rh, locked, borderless):
            raise RuntimeError("Game window is not available for placement")
        logger.info(
            f"Requested window config for '{nick}': window {w}x{h}, res {rw}x{rh} @ ({x},{y})"
            f"{', borderless' if borderless else ''}.")
    except Exception as e:
        logger.opt(exception=e).warning(f"Window config apply failed for '{nick}'")
gui_on_top = _json_settings.get("on_top", gui_on_top)
gui_langcode = _json_settings.get("locale", gui_langcode)
gui_font = _json_settings.get("font", gui_font)
gui_font_size = _json_settings.get("font_size", gui_font_size)
use_team_up = _json_settings.get("use_team_up", use_team_up)
client_to_follow = _json_settings.get("client_to_follow", client_to_follow)
client_to_boost = _json_settings.get("client_to_boost", client_to_boost)
questing_friend_tp = _json_settings.get("friend_teleport", questing_friend_tp)
gear_switching_in_solo_zones = _json_settings.get(
    "gear_switching_in_solo_zones", gear_switching_in_solo_zones
)
hitter_client = _json_settings.get("hitter_client", hitter_client)
ignore_pet_level_up = _json_settings.get("ignore_pet_level_up", ignore_pet_level_up)
only_play_dance_game = _json_settings.get("only_play_dance_game", only_play_dance_game)
kill_minions_first = _json_settings.get("kill_minions_first", kill_minions_first)
automatic_team_based_combat = _json_settings.get(
    "automatic_team_based_combat", automatic_team_based_combat
)
discard_duplicate_cards = _json_settings.get(
    "discard_duplicate_cards", discard_duplicate_cards
)
check_for_updates = _json_settings.get("check_for_updates", check_for_updates)
auto_install_updates = _json_settings.get("auto_install_updates", auto_install_updates)

while True:
    # An AppImage is read-only and a macOS app is signed, so those keep their bundled copies.
    if hasattr(sys, "_MEIPASS") and sys.platform == "win32":
        folder_path = os.path.join(
            sys._MEIPASS, "wizwalker/extensions/wizsprinter/traversalData"
        )
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
        download_file(
            "https://raw.githubusercontent.com/notfaj/wizsprinter/main/wizwalker/extensions/wizsprinter/traversalData/displayZones.txt",
            os.path.join(folder_path, "displayZones.txt"),
        )
        download_file(
            "https://raw.githubusercontent.com/notfaj/wizsprinter/main/wizwalker/extensions/wizsprinter/traversalData/gates_list.txt",
            os.path.join(folder_path, "gates_list.txt"),
        )
        download_file(
            "https://raw.githubusercontent.com/notfaj/wizsprinter/main/wizwalker/extensions/wizsprinter/traversalData/interactiveTeleporters.txt",
            os.path.join(folder_path, "interactiveTeleporters.txt"),
        )
        download_file(
            "https://raw.githubusercontent.com/notfaj/wizsprinter/main/wizwalker/extensions/wizsprinter/traversalData/objectLocations.txt",
            os.path.join(folder_path, "objectLocations.txt"),
        )
        download_file(
            "https://raw.githubusercontent.com/notfaj/wizsprinter/main/wizwalker/extensions/wizsprinter/traversalData/uniqueObjectLocations.txt",
            os.path.join(folder_path, "uniqueObjectLocations.txt"),
        )
        download_file(
            "https://raw.githubusercontent.com/notfaj/wizsprinter/main/wizwalker/extensions/wizsprinter/traversalData/zoneMap.txt",
            os.path.join(folder_path, "zoneMap.txt"),
        )
    break

speed_status = False
combat_status = False
dialogue_status = False
sigil_status = False
freecam_status = False
hotkey_status = False
questing_status = False
auto_pet_status = False
auto_potion_status = False
drops_disabled_status = False
side_quest_status = False
tool_status = True
original_client_locations = dict()

hotkeys_blocked = False

sigil_leader_pid: int = None
questing_leader_pid: int = None

questing_task: asyncio.Task = None
auto_pet_task: asyncio.Task = None
sigil_task: asyncio.Task = None
dialogue_task: asyncio.Task = None
combat_task: asyncio.Task = None
tp_task: asyncio.Task = None
speed_task: asyncio.Task = None
# Hooked Pirate101 clients (shared with main(); tool_finish unhooks them on exit).
pirate_clients_registry: list = []
pirate_speeds_registry: dict = {}
pet_task: asyncio.Task = None

bot_task: asyncio.Task = None
flythrough_task: asyncio.Task = None
highlight_task: asyncio.Task = None
entity_stream_task: asyncio.Task = None


def file_len(filepath) -> List[str]:
    # return the number of lines in a file
    f = open(filepath, "r")
    return len(f.readlines())


def generate_timestamp() -> str:
    # generates a timestamp and makes the symbols filename-friendly
    time = str(datetime.datetime.now())
    time_list = time.split(".")
    time_stamp = str(time_list[0])
    time_stamp = time_stamp.replace("/", "-").replace(":", "-")
    return time_stamp


def build_account_list_payload() -> list[dict]:
    """Enrich the saved-account list with per-account validation state for the
    launcher GUI. Each entry: {'nick', 'error' (None if valid), 'steam'}.

    Resilient to a locked/unavailable credential store: on Linux the store
    passphrase cannot be gathered from a GUI that has no terminal, so
    list_accounts may raise. Swallowing it keeps the command loop alive (the
    user can still hook already-running clients); accounts appear once the
    passphrase is supplied via WIZLAUNCH_STORE_PASSPHRASE."""
    payload = []
    try:
        nicks = wizlaunch.list_accounts()
    except Exception as e:
        logger.warning(f"Could not read the saved-account list (store locked?): {e}")
        return payload
    for nick in nicks:
        try:
            entry = {
                "nick": nick,
                "error": wizlaunch.validate_account(nick),
                "steam": wizlaunch.get_account_steam(nick),
            }
        except Exception as e:
            entry = {"nick": nick, "error": str(e), "steam": None}
        payload.append(entry)
    return payload


# Holds the ReleaseInfo for an update that has been found but not yet installed.
available_release = None


async def _check_for_updates(manual: bool = False):
    """Check GitHub for a newer release. Prompts the GUI (or auto-installs).

    ``manual`` distinguishes the user clicking "Check for Updates" (which always
    reports a result) from the silent startup check (which stays quiet unless an
    update is found).
    """
    global available_release

    # macOS updates go through Sparkle (native appcast + EdDSA-signed .app
    # updates), not the Windows GitHub-exe flow below. Sparkle shows its own UI,
    # so nothing is routed through the GUI queue. A dev run (plain Deimos.py, no
    # embedded framework) no-ops gracefully.
    if sys.platform == "darwin":
        from src import macos_sparkle

        if not macos_sparkle.started():
            macos_sparkle.start()
        if manual:
            macos_sparkle.check_for_updates()
        return

    if not updater.is_frozen():
        logger.debug("Update check skipped — not running as a frozen build.")
        if manual:
            gui_send_queue.put(
                deimosgui.GUICommand(
                    deimosgui.GUICommandType.UpdateProgress, ("uptodate", tool_version)
                )
            )
        return

    info = await asyncio.to_thread(updater.get_latest_release, tool_author, repo_name)
    if info is None:
        logger.debug("Update check returned no release info.")
        if manual:
            gui_send_queue.put(
                deimosgui.GUICommand(
                    deimosgui.GUICommandType.UpdateProgress, ("checkfailed", None)
                )
            )
        return

    if updater.is_newer(info.version, tool_version):
        if not info.exe_url:
            logger.warning(
                f"v{info.version} is available but has no download for this platform."
            )
            if manual:
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateProgress,
                        (
                            "error",
                            f"v{info.version} is available, but no auto-install package was found. Please update manually.",
                        ),
                    )
                )
            return

        available_release = info
        logger.info(f"Update available: v{info.version} (current v{tool_version}).")
        if auto_install_updates and not manual:
            await _do_apply_update()
        else:
            gui_send_queue.put(
                deimosgui.GUICommand(
                    deimosgui.GUICommandType.ShowUpdatePrompt,
                    {"version": info.version, "notes_url": info.notes_url},
                )
            )
    else:
        logger.debug(f"Deimos is up to date (v{tool_version}).")
        if manual:
            gui_send_queue.put(
                deimosgui.GUICommand(
                    deimosgui.GUICommandType.UpdateProgress, ("uptodate", tool_version)
                )
            )


async def _do_apply_update():
    """Download the pending update, unhook clients, then hand off to the helper."""
    info = available_release
    if info is None or not info.exe_url:
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateProgress,
                ("error", "No update is available to install."),
            )
        )
        return

    def _progress(pct):
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateProgress, ("progress", pct)
            )
        )

    gui_send_queue.put(
        deimosgui.GUICommand(
            deimosgui.GUICommandType.UpdateProgress, ("status", "Downloading update...")
        )
    )
    path = await asyncio.to_thread(
        updater.download_update, info.exe_url, info.sha256, progress_cb=_progress
    )
    if path is None:
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateProgress,
                ("error", "Download or verification failed. Please try again."),
            )
        )
        return

    gui_send_queue.put(
        deimosgui.GUICommand(
            deimosgui.GUICommandType.UpdateProgress,
            ("status", "Closing clients and restarting..."),
        )
    )

    # Unhook all clients cleanly before the executable is swapped out.
    try:
        await tool_finish()
    except Exception as e:
        logger.warning(f"Error during pre-update shutdown: {e}")

    if not updater.apply_and_relaunch(path):
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateProgress,
                (
                    "error",
                    "Could not start the updater. Please download the new version manually.",
                ),
            )
        )
        return

    # The helper is now waiting on our PID. Close the GUI and hard-exit so it can
    # replace the locked executable and relaunch it.
    gui_send_queue.put(deimosgui.GUICommand(deimosgui.GUICommandType.Close))
    await asyncio.sleep(0.5)
    os._exit(0)


async def mass_key_press(
    foreground_client: Client,
    background_clients: list[Client],
    pressed_key_name: str,
    key,
    duration: float = 0.1,
    debug: bool = False,
):
    # sends a given keystroke to all clients, handles foreground client seperately
    if debug and foreground_client:
        key_name = str(key)
        key_name = key_name.replace("Keycode.", "")
        logger.debug(
            f"{pressed_key_name} key pressed, sending {key_name} key press to all clients."
        )
    await asyncio.gather(
        *[p.send_key(key=key, seconds=duration) for p in background_clients]
    )
    # only send foreground key press if there is a client in foreground
    if foreground_client:
        await foreground_client.send_key(key=key, seconds=duration)


async def sync_camera(client: Client, xyz: XYZ = None, yaw: float = None):
    # Teleports the freecam to a specified position, yaw, etc.
    if not xyz:
        xyz = await client.body.position()

    if not yaw:
        yaw = await client.body.yaw()

    xyz.z += 200

    camera = await client.game_client.free_camera_controller()
    await camera.write_position(xyz)
    await camera.write_yaw(yaw)


async def xyz_sync(
    foreground_client: Client,
    background_clients: list[Client],
    turn_after: bool = True,
    debug: bool = False,
):
    # syncs client XYZ up with the one in foreground, doesn't work across zones or realms
    if background_clients:
        if debug:
            logger.debug("XYZ Sync hotkey pressed, syncing client locations.")
        if foreground_client:
            xyz = await foreground_client.body.position()
            yaw = await foreground_client.body.yaw()
        else:
            first_background_client = background_clients[0]
            xyz = await first_background_client.body.position()
            yaw = await first_background_client.body.yaw()

        await asyncio.gather(*[p.teleport(xyz, yaw=yaw) for p in background_clients])
        if turn_after:
            await asyncio.gather(
                *[p.send_key(key=Keycode.A, seconds=0.1) for p in background_clients]
            )
            await asyncio.gather(
                *[p.send_key(key=Keycode.D, seconds=0.1) for p in background_clients]
            )
        await asyncio.sleep(0.3)


async def quest_arrow_position(client: Client) -> XYZ:
    try:
        if await client.is_calescent_tracker_active():
            return await client.calescent_tracker_position.position()
    except (HookNotActive, HookNotReady):
        pass
    return await client.quest_position.position()


async def navmap_teleport(
    foreground_client: wizwalker.Client,
    background_clients: list[Client],
    mass_teleport: bool = False,
    debug: bool = False,
    xyz: XYZ = None,
):
    # Teleports the foreground client (or all clients) using ONLY the zone's collision
    # geometry — the walkable collision mesh + every collideable object — never the
    # (inaccurate) zone.nav navigation graph. collision_tp lands at the nearest
    # collision-valid point and walks any remaining gap to a walk-reachable target.
    async def client_navmap_teleport(client: Client, xyz: XYZ = None):
        if not xyz:
            xyz = await quest_arrow_position(client)
        from src.quest_targets import describe_active_goal, teleport_to_goal

        if debug:
            goal = await describe_active_goal(client)
            if goal:
                logger.debug(f"[quest] {client.title}: {goal}")
        if abs(xyz.x) < 1 and abs(xyz.y) < 1 and abs(xyz.z) < 1:
            # no arrow (most collect goals), use the quest data instead of teleporting to 0, 0, 0
            try:
                if await teleport_to_goal(client):
                    return
            except Exception as e:
                logger.debug(f"[quest] {client.title}: no-arrow quest TP failed ({e})")
            logger.info(f"[quest] {client.title}: no quest arrow and nothing in the quest data to go to")
            return
        await collision_tp(client, xyz)

    if debug:
        if mass_teleport:
            logger.debug("Mass TP hotkey pressed, teleporting all clients to quests.")
        else:
            logger.debug(
                f"Quest TP hotkey pressed, teleporting client {foreground_client.title} to quest."
            )
    clients_to_port = []
    if foreground_client:
        clients_to_port.append(foreground_client)
    if mass_teleport:
        for b in background_clients:
            clients_to_port.append(b)
        # decide which client's quest XYZ to obey. Chooses the most common Quest XYZ across all clients, if there is none and all clients are in the same zone then it obeys the foreground client. If the zone differs, each client obeys their own quest XYZ.
        list_modes = statistics.multimode(
            [await c.quest_position.position() for c in clients_to_port]
        )
        zone_names = [await p.zone_name() for p in clients_to_port]
        if len(list_modes) == 1:
            xyz = list_modes[0]
        else:
            if zone_names.count(zone_names[0]) == len(zone_names):
                if foreground_client:
                    xyz = await foreground_client.quest_position.position()

    # if mass teleport is off and no client is selected, this will default to p1
    if len(clients_to_port) == 0:
        if background_clients:
            clients_to_port.append(background_clients[0])

    # all clients teleport at the same time
    await asyncio.gather(*[client_navmap_teleport(p, xyz) for p in clients_to_port])


async def friend_teleport_sync(clients: list[wizwalker.Client], debug: bool):
    # uses the util for porting to friend via the friends list. Sends every client to p1. I really don't like this function, or this code, but it works and people want it so I have to have it in here sadly. Might rewrite it someday.
    if debug:
        logger.debug("Friend TP hotkey pressed, friend teleporting all clients to p1.")
    child_clients = clients[1:]
    for p in child_clients:
        async with p.mouse_handler:
            try:
                await teleport_to_friend_from_list(client=p, icon_list=1, icon_index=50)
            except Exception as e:
                logger.error(e)
                await asyncio.sleep(0)


async def kill_tool(debug: bool):
    # raises KeyboardInterrupt, forcing the tool to exit.
    if debug:
        logger.debug(f"Kill tool hotkey pressed, killing {tool_name}.")
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    raise deimosgui.ToolClosedException


async def tool_finish():
    global tool_status
    tool_status = False
    if "listener" in globals():
        try:
            await listener.stop()
        except Exception as e:
            logger.opt(exception=e).debug("hotkey listener shutdown error")
    # Restore the in-process resolution/resize asm hooks BEFORE closing clients.
    # They patch the game's own code and aren't tracked by the client's hook_handler,
    # so client.close() won't undo them — they must be uninstalled while the clients
    # (and their hook handlers) are still alive, or the game is left running with
    # jumps into a freed codecave. Runs on every close path (graceful + pre-update).
    try:
        await client_resizing_manager.shutdown()
    except Exception as e:
        logger.opt(exception=e).debug("client_resizing shutdown error")
    try:
        await pirate_resizing_manager.shutdown()
    except Exception as e:
        logger.opt(exception=e).debug("Pirate101 client_resizing shutdown error")

    # Pirate101 clients: restore speed and remove the code-cave hooks while the
    # process is alive; a stale jump left behind breaks re-hooking next session.
    for pc in list(pirate_clients_registry):
        try:
            if pc.is_running() and pc.hooked:
                original = pirate_speeds_registry.get(pc.process_id)
                if original is not None:
                    await pc.write_speed_multiplier(original)
                if await pc.is_freecam():
                    await pc.toggle_freecam()
        except Exception as e:
            logger.opt(exception=e).debug(f"Pirate101 client restore error ({pc.title})")
        try:
            await pc.close()
        except Exception as e:
            logger.opt(exception=e).debug(f"Pirate101 client shutdown error ({pc.title})")
    pirate_clients_registry.clear()

    if "walker" not in globals() or not walker.clients:
        return

    alive_clients = [p for p in walker.clients if p.is_running()]
    for p in alive_clients:
        try:
            original_speed = client_speeds.get(p.process_id)
            if original_speed is not None:
                await p.client_object.write_speed_multiplier(original_speed)
            p.title = "Wizard101"
            # Uncomment when freecam is fixed
            if await p.game_client.is_freecam():
                await p.camera_elastic()
            else:
                camera: ElasticCameraController = (
                    await p.game_client.elastic_camera_controller()
                )
                client_object = await p.body.parent_client_object()
                await camera.write_attached_client_object(client_object)
                await camera.write_check_collisions(True)
                await camera.set_distances(distance=300.0, minimum=150.0, maximum=450.0)
                await camera.write_zoom_resolution(150.0)
            await p.body.write_scale(1.0)
        except Exception:
            pass
    for p in walker.clients:
        try:
            await asyncio.wait_for(p.close(), timeout=10.0)
        except asyncio.TimeoutError:
            logger.warning(f"Timed out closing client '{p.title}', skipping.")
        except:
            pass
    # await walker.close()
    await asyncio.sleep(0)


async def main():
    global tool_status
    global original_client_locations
    global listener
    logger.info(
        f"Deimos v{tool_version}"
    )
    listener = HotkeyListener()
    foreground_client: Client = None
    background_clients = []
    foreground_pirate = None
    selected_game = game_mode.valid(settings.get_setting("game"))
    unavailable_actions = set()  # what the GUI hides in the selected game
    pirate_tasks: dict[str, asyncio.Task] = {}
    pirate_opening_chests = set()  # clients that should stay where they are
    pirate_getting_wisps = set()
    pirate_off_wheel = set()  # clients clearing the tokens on their ship
    pirate_drops_disabled = False
    pirate_side_quests = False
    await asyncio.sleep(0)
    listener.start()
    if sys.platform == "linux" and not getattr(listener, "_devices", True):
        logger.warning(
            "Hotkeys are off: Deimos cannot read the keyboard. Add your user to the "
            "'input' group and log in again. The GUI buttons still work."
        )

    def get_foreground_pirate_client():
        if not pirate_clients:
            return None
        fg = get_foreground_window()
        for c in pirate_clients:
            if c.window_handle == fg and c.hooked:
                return c
        return None

    def pirate_mode(game=None) -> bool:
        return (selected_game if game is None else game) == game_mode.PIRATE

    def _mcp_clients(game):
        if game == "pirate101":
            return [c for c in pirate_clients if c.hooked]
        return list(walker.clients)

    def _mcp_notify(data):
        gui_send_queue.put(deimosgui.GUICommand(deimosgui.GUICommandType.MCPUpdate, data))

    def _cancel_bot_task():
        global bot_task
        if bot_task is not None and not bot_task.cancelled():
            bot_task.cancel()
            logger.debug("Bot Killed")
        bot_task = None

    def _replace_bot_task(coro):
        global bot_task
        _cancel_bot_task()
        bot_task = asyncio.create_task(try_task_coro(coro, walker.clients, True))
        task = bot_task

        def _on_done(_t, _task=task):
            if bot_task is None or bot_task is _task:
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("BotStatus", "Disabled"),
                    )
                )

        bot_task.add_done_callback(_on_done)
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateWindow,
                ("BotStatus", "Enabled"),
            )
        )
        return bot_task

    async def _mcp_control(name, game, client, args):
        # Explicit-game only; never changes selected_game or foreground client.
        def _running(task):
            return task is not None and not task.done()

        def _automation_status():
            if pirate_mode(game):
                return {
                    "game": game,
                    "combat": _running(pirate_tasks.get("combat")),
                    "questing": _running(pirate_tasks.get("questing")),
                    "dialogue": _running(pirate_tasks.get("dialogue")),
                    "sigil": _running(pirate_tasks.get("sigil")),
                    "speed": _running(pirate_tasks.get("speed")),
                    "potions": _running(pirate_tasks.get("potions")),
                    "bot": False,
                }
            return {
                "game": game,
                "combat": _running(combat_task),
                "questing": _running(questing_task),
                "dialogue": _running(dialogue_task),
                "sigil": _running(sigil_task),
                "speed": _running(speed_task),
                "potions": bool(auto_potion_status),
                "bot": _running(bot_task),
            }

        if name == "automation_status":
            return _automation_status()
        if name == "teleport" and client is not None:
            await client.teleport(XYZ(args["x"], args["y"], args["z"]))
            if "yaw" in args:
                await (client if pirate_mode(game) else client.body).write_yaw(args["yaw"])
            return {"ok": True}
        if name in ("automation", "hotkey", "set_playstyle"):
            if not _mcp_clients(game):
                raise ValueError(f"No hooked clients for {game!r}")
            if not pirate_mode(game) and freecam_status:
                raise ValueError("Mutations are rejected while Wizard101 freecam is active")
        if name == "automation":
            toggles = {
                "combat": lambda: toggle_combat_hotkey(False, game=game),
                "questing": lambda: toggle_questing_hotkey(game=game),
                "dialogue": lambda: toggle_dialogue_hotkey(game=game),
                "sigil": lambda: toggle_sigil_hotkey(game=game),
                "speed": lambda: toggle_speed_hotkey(game=game),
                "potions": lambda: toggle_auto_potion_hotkey(game=game),
            }
            action, enabled = args["action"], bool(args["enabled"])
            if _automation_status()[action] != enabled:
                await toggles[action]()
            return _automation_status()
        if name == "hotkey":
            if client is None:
                raise ValueError("hotkey requires an explicit client")
            action = args["action"]
            if pirate_mode(game):
                if action == "interact":
                    await (client.interact() if await client.can_interact() else client.tap_key("X"))
                elif action == "quest_teleport":
                    await pirate_quest_teleport(client, mass=False)
                elif action == "xyz_sync":
                    await pirate_xyz_sync(client)
                else:
                    raise ValueError(f"Unknown pirate hotkey {action!r}")
            else:
                if action == "interact":
                    await client.send_key(key=Keycode.X, seconds=0.1)
                elif action == "quest_teleport":
                    await navmap_teleport(client, [], mass_teleport=False, debug=True)
                elif action == "xyz_sync":
                    await xyz_sync(client, [c for c in _mcp_clients(game) if c is not client], turn_after=True, debug=True)
                else:
                    raise ValueError(f"Unknown wizard hotkey {action!r}")
            return {"ok": True}
        if name == "set_playstyle":
            await set_playstyle(str(args["text"]), game=game)
            return {"ok": True, "game": game}
        if name in ("start_bot", "stop_bot"):
            if pirate_mode(game):
                raise ValueError(f"{name} is wizard101 only")
            if name == "stop_bot":
                _cancel_bot_task()
                return {"ok": True, "game": game, "bot": False}
            if not walker.clients:
                raise ValueError(f"No hooked clients for {game!r}")
            text = str(args["text"])
            split = text.splitlines()
            expert_mode = bool(split) and split[0].strip() == "###deimos_expertmode" and bool("\n".join(split[1:]).strip())
            if expert_mode:
                validated_vm = vm.VM(walker.clients)
                try:
                    validated_vm.load_from_text(text)
                except Exception as e:
                    raise ValueError(f"invalid expert mode script: {e}") from e
                async def _mcp_bot():
                    first = True
                    while True:
                        v = validated_vm if first else vm.VM(walker.clients)
                        is_first = first
                        first = False
                        try:
                            if not is_first:
                                v.load_from_text(text)
                            v.running = True
                            while v.running:
                                await v.step()
                        except Exception as e:
                            logger.exception(e)
                        v.running = False
                        if v.killed:
                            break
                        await asyncio.sleep(1)
            else:
                lines = [ln for ln in split if ln.strip()]
                async def _mcp_bot():
                    while True:
                        for line in lines:
                            await parse_command(walker.clients, line)
                        await asyncio.sleep(1)
            _replace_bot_task(_mcp_bot)
            return {"ok": True, "game": game, "bot": True}
        raise ValueError(f"unsupported MCP control: {name!r}")

    from src.mcp_tools import GameTools as _MCPGameTools
    from src.mcp_server import MCPServer as _MCPSERVER
    _mcp_tools = _MCPGameTools(_mcp_clients, _mcp_control)
    mcp_server = _MCPSERVER(_mcp_tools.tools, _mcp_tools.call, _mcp_notify)

    def selected_clients() -> list:
        """The hooked clients of the game Deimos is set to."""
        if pirate_mode():
            return [c for c in pirate_clients if c.hooked]
        return walker.clients

    def pirate_target():
        """The Pirate101 client an action applies to: the focused one, else the last
        focused, else the first hooked. None while Deimos is set to Wizard101."""
        if not pirate_mode():
            return None
        pc = get_foreground_pirate_client()
        if pc is not None:
            return pc
        if foreground_pirate in pirate_clients and foreground_pirate.hooked:
            return foreground_pirate
        return next((c for c in pirate_clients if c.hooked), None)

    def target_client():
        """The client a single-client action of the GUI applies to, in either game."""
        return pirate_target() if pirate_mode() else foreground_client

    async def selected_camera(client):
        if isinstance(client, PirateClient):
            return await client.selected_camera()
        return await client.game_client.selected_camera_controller()

    async def elastic_camera(client):
        if isinstance(client, PirateClient):
            return await client.elastic_camera()
        return await client.game_client.elastic_camera_controller()

    async def in_freecam(client) -> bool:
        if isinstance(client, PirateClient):
            return await client.is_freecam()
        return freecam_status

    async def find_target_entity(client, wanted):
        """The entity the GUI names: {"gid": ..., "name": ...}, or just a name."""
        if not isinstance(wanted, dict):
            wanted = {"name": str(wanted)}
        gid_str, name_str = wanted.get("gid", ""), wanted.get("name", "")
        gid = None
        if gid_str:
            try:
                gid = int(gid_str)
            except ValueError:
                logger.error(f"Invalid GID: {gid_str}")
        if isinstance(client, PirateClient):
            found = await client.find_entity(gid=gid) if gid is not None else None
            if found is None and name_str:
                found = await client.find_entity(name_str)
            return found
        sprinter = SprintyClient(client)
        if gid is not None:
            for entity in await sprinter.get_base_entity_list():
                if await entity.global_id_full() == gid:
                    return entity
        if name_str:
            entities = await sprinter.get_base_entities_with_vague_name(name_str)
            if entities:
                return await sprinter.find_closest_of_entities(entities)
        return None

    def set_pirate_status(tag: str, enabled: bool):
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateWindow,
                (f"{tag}Status", bool_to_string(enabled), game_mode.PIRATE),
            )
        )

    async def toggle_pirate_task(name: str, tag: str, loop, what: str) -> bool:
        """Start or stop one of the loops that serve every Pirate101 client."""
        task = pirate_tasks.pop(name, None)
        if task is None:
            pirate_tasks[name] = asyncio.create_task(try_task_coro(loop, []))
        else:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        logger.debug(f"{'Enabling' if task is None else 'Disabling'} Pirate101 {what}.")
        set_pirate_status(tag, task is None)
        return task is None

    async def pirate_xyz_sync(leader):
        try:
            pos = await leader.body_position()
        except Exception as e:
            logger.error(f"Pirate101 XYZ sync: cannot read '{leader.title}' position: {e}")
            return
        for c in pirate_clients:
            if c is leader or not c.hooked:
                continue
            try:
                await c.teleport(pos)
                logger.debug(f"Pirate101 XYZ sync: moved '{c.title}' to {pos}")
            except Exception as e:
                logger.error(f"Pirate101 XYZ sync failed for '{c.title}': {e}")

    async def pirate_quest_teleport(leader, mass: bool):
        targets = [leader]
        if mass:
            targets += [c for c in pirate_clients if c is not leader and c.hooked]
        for c in targets:
            try:
                pos = await c.quest_teleport()
                logger.debug(f"Pirate101 quest teleport: '{c.title}' -> {pos}")
            except Exception as e:
                logger.error(f"Pirate101 quest teleport failed for '{c.title}': {e}")

    async def pirate_speed_switching():
        # MovementBehavior is recreated on zone changes; keep re-applying.
        while True:
            for c in list(pirate_clients):
                if not c.hooked:
                    continue
                try:
                    if abs(await c.speed_multiplier() - float(speed_multiplier)) > 1e-3:
                        await c.write_speed_multiplier(float(speed_multiplier))
                except Exception:
                    pass
            await asyncio.sleep(0.3)

    async def _restore_pirate_speeds():
        for c in list(pirate_clients):
            if not c.hooked:
                continue
            try:
                await c.write_speed_multiplier(pirate_speeds.get(c.process_id, 1.0))
            except Exception:
                pass

    async def pirate_combat_speedup():
        failing = set()
        while True:
            for pc in [c for c in pirate_clients if c.hooked]:
                try:
                    await pc.apply_pace(float(combat_speedup))
                    failing.discard(pc)
                except Exception as e:
                    # Reads fail for a moment while a fight or zone is torn down.
                    if pc not in failing and pc.is_running():
                        logger.debug(f"Pirate101 speedup failed for '{pc.title}': {e}")
                    failing.add(pc)
            await asyncio.sleep(0.1)

    async def toggle_combat_speedup_hotkey():
        if await toggle_pirate_task("speedup", "Speedup", pirate_combat_speedup, "combat/ship speedup"):
            return
        for pc in [c for c in pirate_clients if c.hooked]:
            try:
                await pc.restore_pace()
            except Exception as e:
                logger.debug(f"Pirate101 speed not restored for '{pc.title}': {e}")

    async def x_press_hotkey():
        if pirate_mode():
            logger.debug("X Press hotkey pressed, pressing X on every Pirate101 client.")
            async def press(c):
                await (c.interact() if await c.can_interact() else c.tap_key("X"))

            for error in await asyncio.gather(*map(press, selected_clients()), return_exceptions=True):
                if error is not None:
                    logger.error(f"Pirate101 X Press failed: {error}")
            return
        await mass_key_press(
            foreground_client,
            background_clients,
            "X Press",
            Keycode.X,
            duration=0.1,
            debug=True,
        )

    async def xyz_sync_hotkey():
        pc = pirate_target()
        if pc is not None:
            await pirate_xyz_sync(pc)
            return
        await xyz_sync(
            foreground_client, background_clients, turn_after=True, debug=True
        )

    async def navmap_teleport_hotkey():
        pc = pirate_target()
        if pc is not None:
            await pirate_quest_teleport(pc, mass=False)
            return
        if not freecam_status:
            await navmap_teleport(
                foreground_client, background_clients, mass_teleport=False, debug=True
            )

    async def mass_navmap_teleport_hotkey():
        pc = pirate_target()
        if pc is not None:
            await pirate_quest_teleport(pc, mass=True)
            return
        if not freecam_status:
            await navmap_teleport(
                foreground_client, background_clients, mass_teleport=True, debug=True
            )

    async def toggle_speed_hotkey(*, game=None):
        global speed_task
        global gui_send_queue

        if pirate_mode(game):
            if not await toggle_pirate_task("speed", "Speedhack", pirate_speed_switching, "speed multiplier"):
                await _restore_pirate_speeds()
            return
        if not freecam_status:
            if speed_task is not None and not speed_task.cancelled():
                speed_task.cancel()
                speed_task = None
                logger.debug("Speed hotkey pressed, disabling speed multiplier.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("SpeedhackStatus", "Disabled"),
                    )
                )
                for client in walker.clients:
                    await client.client_object.write_speed_multiplier(
                        client_speeds[client.process_id]
                    )

            else:
                logger.debug("Speed hotkey pressed, enabling speed multiplier.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("SpeedhackStatus", "Enabled"),
                    )
                )
                speed_task = asyncio.create_task(
                    try_task_coro(speed_switching, walker.clients)
                )

    async def friend_teleport_sync_hotkey():
        if not freecam_status:
            await friend_teleport_sync(walker.clients, debug=True)

    async def kill_tool_hotkey():
        # await tool_finish()
        # try:
        # 	await kill_tool(debug=True)
        # except deimosgui.ToolClosedException:
        # 	pass
        # finally:
        # 	gui_send_queue.put(deimosgui.GUICommand(deimosgui.GUICommandType.Close))
        # global tool_status
        # tool_status = False;
        logger.debug(f"Kill tool hotkey pressed, closing {tool_name}.")
        if walker.clients != 0:
            gui_send_queue.put(
                deimosgui.GUICommand(deimosgui.GUICommandType.CloseFromBackend)
            )
        # raise deimosgui.ToolClosedException

    async def toggle_combat_hotkey(debug: bool = True, *, game=None):
        global combat_task
        global gui_send_queue

        if pirate_mode(game):
            await toggle_pirate_task("combat", "Combat", pirate_combat, "auto combat")
            return
        for client in walker.clients:
            client.combat_status ^= True

        if not freecam_status:
            if combat_task is not None and not combat_task.cancelled():
                combat_task.cancel()
                combat_task = None
                if debug:
                    logger.debug("Combat hotkey pressed, disabling auto combat.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("CombatStatus", "Disabled"),
                    )
                )

            else:
                if debug:
                    logger.debug("Combat hotkey pressed, enabling auto combat.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("CombatStatus", "Enabled"),
                    )
                )
                combat_task = asyncio.create_task(
                    try_task_coro(combat_loop, walker.clients, True)
                )

    async def toggle_dialogue_hotkey(*, game=None):
        global dialogue_task
        global gui_send_queue
        global side_quest_status

        if pirate_mode(game):
            await toggle_pirate_task("dialogue", "Dialogue", pirate_dialogue, "auto dialogue")
            return
        if not freecam_status:
            if dialogue_task is not None and not dialogue_task.cancelled():
                side_quest_status = False
                dialogue_task.cancel()
                dialogue_task = None
                logger.debug("Dialogue hotkey pressed, disabling auto dialogue.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("DialogueStatus", "Disabled"),
                    )
                )

            else:
                # side_quest_log_str = ""
                # side_quest_status = side_quests
                # if side_quest_status:
                # 	side_quest_log_str += " and auto side quests functionality"
                logger.debug("Dialogue hotkey pressed, enabling auto dialogue.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("DialogueStatus", "Enabled"),
                    )
                )
                dialogue_task = asyncio.create_task(
                    try_task_coro(dialogue_loop, walker.clients, True)
                )

    async def toggle_dialogue_side_quests_hotkey():
        global side_quest_status
        nonlocal pirate_side_quests
        if pirate_mode():
            pirate_side_quests ^= True
            logger.debug(f"Pirate101 side quest acceptance {bool_to_string(pirate_side_quests)}.")
            set_pirate_status("SideQuestAccept", pirate_side_quests)
            return
        side_quest_status ^= True
        status_str = "Enabled" if side_quest_status else "Disabled"
        logger.debug(f"Side quests hotkey pressed, side quest acceptance {status_str}.")
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateWindow,
                ("SideQuestAcceptStatus", status_str),
            )
        )

    async def toggle_sigil_hotkey(*, game=None):
        global sigil_task
        global questing_status
        global questing_task
        global gui_send_queue

        if pirate_mode(game):
            if "questing" in pirate_tasks:
                await toggle_pirate_task("questing", "Questing", pirate_questing, "auto questing")
            enabled = await toggle_pirate_task("sigil", "Sigil", pirate_sigil, "auto sigil")
            if enabled and "combat" not in pirate_tasks:
                logger.info("Auto Combat is off, so auto sigil will wait for you in every fight.")
            return

        if not freecam_status:
            for p in walker.clients:
                p.sigil_status ^= True
                if p.sigil_status:
                    p.questing_status = False
                    p.auto_pet_status = False

            if sigil_task is not None and not sigil_task.cancelled():
                sigil_task.cancel()
                sigil_task = None
                logger.debug("Sigil hotkey pressed, disabling auto sigil.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("SigilStatus", "Disabled"),
                    )
                )

            else:
                logger.debug("Sigil hotkey pressed, enabling auto sigil.")
                if questing_task is not None and not questing_task.cancelled():
                    logger.debug("Questing hotkey pressed, disabling auto questing.")
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            ("QuestingStatus", "Disabled"),
                        )
                    )
                    questing_task.cancel()
                    for p in walker.clients:
                        p.questing_status = False
                    questing_status = False
                    questing_task = None

                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("SigilStatus", "Enabled"),
                    )
                )
                sigil_task = asyncio.create_task(
                    try_task_coro(sigil_loop, walker.clients, True)
                )

    async def toggle_freecam_hotkey(debug: bool = True):
        global freecam_status
        pc = pirate_target()
        if pc is not None:
            if not await pc.in_world():
                logger.info("Freecam is only available once the Pirate101 character is in the world.")
                return
            await pc.toggle_freecam()
            enabled = await pc.is_freecam()
            if debug:
                logger.debug(
                    f"Freecam hotkey pressed, "
                    f"{'enabling' if enabled else 'disabling'} Pirate101 freecam."
                )
            set_pirate_status("Freecam", enabled)
            return
        if foreground_client:
            if await is_free(foreground_client):
                if await foreground_client.game_client.is_freecam():
                    if debug:
                        logger.debug("Freecam hotkey pressed, disabling freecam.")
                    await foreground_client.camera_elastic()
                    freecam_status = False
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            ("FreecamStatus", "Disabled"),
                        )
                    )

                else:
                    if debug:
                        logger.debug("Freecam hotkey pressed, enabling freecam.")

                    await sync_camera(foreground_client)
                    await foreground_client.camera_freecam()
                    freecam_status = True
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            ("FreecamStatus", "Enabled"),
                        )
                    )

    async def enter_freecam(client):
        if isinstance(client, PirateClient):
            if not await client.is_freecam():
                await client.toggle_freecam()
        elif not await client.game_client.is_freecam():
            await client.camera_freecam()

    async def leave_freecam(client):
        if isinstance(client, PirateClient):
            if await client.is_freecam():
                await client.toggle_freecam()
        else:
            await client.camera_elastic()

    async def tp_to_freecam_hotkey():
        pc = pirate_target()
        if pc is not None:
            if not await pc.in_world() or not await pc.is_freecam():
                logger.info("Freecam TP: turn on freecam in the Pirate101 client first.")
                return
            logger.debug(f"Teleporting Pirate101 client {pc.title} to its freecam position.")
            camera_pos = await pc.camera_position()
            await toggle_freecam_hotkey(False)
            await pc.teleport(camera_pos)
            return
        if foreground_client:
            logger.debug(
                "Freecam TP hotkey pressed, teleporting foreground client to freecam position."
            )
            if await foreground_client.game_client.is_freecam():
                camera = await foreground_client.game_client.free_camera_controller()
                camera_pos = await camera.position()
                await toggle_freecam_hotkey(False)
                await foreground_client.teleport(
                    camera_pos, wait_on_inuse=True, purge_on_after_unuser_fixer=True
                )

    async def toggle_questing_hotkey(*, game=None):
        global sigil_task
        global questing_task
        global questing_status
        global sigil_status
        global gui_send_queue

        if pirate_mode(game):
            if "sigil" in pirate_tasks:
                await toggle_pirate_task("sigil", "Sigil", pirate_sigil, "auto sigil")
            enabled = await toggle_pirate_task("questing", "Questing", pirate_questing, "auto questing")
            if enabled and "combat" not in pirate_tasks:
                logger.info("Auto combat is off, so auto questing will wait for you to finish each fight.")
            if enabled and "chests" not in pirate_tasks:
                logger.info("Auto Chest is off, so auto questing will leave the chests from fights behind.")
            return
        if not freecam_status:
            questing_status ^= True
            for p in walker.clients:
                p.questing_status ^= True

            if questing_task is not None and not questing_task.cancelled():
                logger.debug("Questing hotkey pressed, disabling auto questing.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("QuestingStatus", "Disabled"),
                    )
                )
                questing_task.cancel()
                questing_task = None

            else:
                for p in walker.clients:
                    p.sigil_status = False

                if sigil_task is not None and not sigil_task.cancelled():
                    logger.debug("Sigil hotkey pressed, disabling auto sigil.")
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            ("SigilStatus", "Disabled"),
                        )
                    )
                    sigil_task.cancel()
                    sigil_task = None
                    for p in walker.clients:
                        p.sigil_status = False
                    sigil_status = False

                logger.debug("Questing hotkey pressed, enabling auto questing.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("QuestingStatus", "Enabled"),
                    )
                )
                questing_task = asyncio.create_task(
                    try_task_coro(questing_loop, walker.clients, True)
                )

    async def toggle_auto_pet_hotkey():
        global auto_pet_task
        global auto_pet_status

        if not freecam_status:
            auto_pet_status ^= True
            for p in walker.clients:
                p.auto_pet_status ^= True

            if auto_pet_task is not None and not auto_pet_task.cancelled():
                logger.debug(f"Disabling auto pet.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("Auto PetStatus", "Disabled"),
                    )
                )
                auto_pet_task.cancel()
                auto_pet_task = None

            else:
                logger.debug(f"Enabling auto pet.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("Auto PetStatus", "Enabled"),
                    )
                )
                auto_pet_task = asyncio.create_task(
                    try_task_coro(auto_pet_loop, walker.clients, True)
                )

    async def toggle_auto_potion_hotkey(*, game=None):
        global auto_potion_status

        if pirate_mode(game):
            await toggle_pirate_task("potions", "Auto Potion", pirate_auto_potion, "auto potion")
            return

        if not freecam_status:
            auto_potion_status ^= True

            if auto_potion_status:
                logger.debug(f"Enabling auto potion.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("Auto PotionStatus", "Enabled"),
                    )
                )
            else:
                logger.debug(f"Disabling auto potion.")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("Auto PotionStatus", "Disabled"),
                    )
                )

    async def toggle_drops_hotkey():
        global drops_disabled_status
        global gui_send_queue
        nonlocal pirate_drops_disabled

        if pirate_mode():
            pirate_drops_disabled ^= True
            logger.debug(f"{'Disabling' if pirate_drops_disabled else 'Enabling'} Pirate101 drops.")
            for client in selected_clients():
                try:
                    await (client.disable_drops() if pirate_drops_disabled else client.enable_drops())
                except Exception as e:
                    logger.debug(f"Failed to change drops for '{client.title}': {e}")
            set_pirate_status("No Drops", pirate_drops_disabled)
            return
        if not freecam_status:
            drops_disabled_status ^= True

            if drops_disabled_status:
                logger.debug("Drops hotkey pressed, disabling drops.")
                for client in walker.clients:
                    try:
                        await client.disable_drops()
                    except Exception as e:
                        logger.debug(f"Failed to disable drops: {e}")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("No DropsStatus", "Enabled"),
                    )
                )
            else:
                logger.debug("Drops hotkey pressed, enabling drops.")
                for client in walker.clients:
                    try:
                        await client.enable_drops()
                    except Exception as e:
                        logger.debug(f"Failed to enable drops: {e}")
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("No DropsStatus", "Disabled"),
                    )
                )

    # Generic hotkey callback factory — sends InvokeAction to GUI thread,
    # which calls the button's click handler. Works for ANY registered action.
    def _make_hotkey_callback(action_id):
        async def _callback():
            gui_send_queue.put(
                deimosgui.GUICommand(deimosgui.GUICommandType.InvokeAction, action_id)
            )

        return _callback

    # Kill tool needs a direct async callback since it must work even with no GUI
    _kill_tool_callback = kill_tool_hotkey

    _active_bindings = {}  # action_id -> {"key": str, "modifiers": [str]}

    _FREECAM_ACTIONS = {"toggle_freecam", "freecam_tp"}

    async def enable_hotkeys(exclude_freecam: bool = False, debug: bool = False):
        global hotkey_status
        if not hotkey_status:
            if debug:
                logger.debug("Client selected, starting hotkey listener.")
            hotkeys = settings.get_hotkeys()
            for action_id, binding in hotkeys.items():
                if binding is None:
                    continue
                if action_id == "kill_tool":
                    continue  # kill_tool registered separately, always bound
                if action_id in unavailable_actions:
                    continue
                if exclude_freecam and action_id in _FREECAM_ACTIONS:
                    continue
                mods = ModifierKeys.NOREPEAT
                for m in binding.get("modifiers", []):
                    mods |= ModifierKeys[m]
                try:
                    await listener.add_hotkey(
                        Keycode[binding["key"]],
                        _make_hotkey_callback(action_id),
                        modifiers=mods,
                    )
                    _active_bindings[action_id] = binding
                except Exception as e:
                    logger.debug(f"Failed to register hotkey for {action_id}: {e}")
            hotkey_status = True

    async def disable_hotkeys(
        exclude_freecam: bool = False, debug: bool = False, exclude_kill: bool = True
    ):
        global hotkey_status
        if hotkey_status:
            if debug:
                logger.debug("Client not selected, stopping hotkey listener.")
            for action_id, binding in list(_active_bindings.items()):
                if exclude_kill and action_id == "kill_tool":
                    continue
                if exclude_freecam and action_id in _FREECAM_ACTIONS:
                    continue
                mods = ModifierKeys.NOREPEAT
                for m in binding.get("modifiers", []):
                    mods |= ModifierKeys[m]
                try:
                    await listener.remove_hotkey(
                        Keycode[binding["key"]], modifiers=mods
                    )
                    del _active_bindings[action_id]
                except Exception as e:
                    logger.debug(f"Failed to remove hotkey for {action_id}: {e}")
            hotkey_status = False

    def get_foreground_client():
        if not walker.clients:
            return None
        foreground = [c for c in walker.clients if c.is_foreground]
        if len(foreground) > 0:
            return foreground[0]
        if not foreground_client:
            return walker.clients[0]
        return foreground_client

    def get_background_clients():
        return [c for c in walker.clients if not c.is_foreground]

    async def foreground_client_switching():
        await asyncio.sleep(2)
        # enable hotkeys if a client is selected, disable if none are
        while True:
            await asyncio.sleep(0.1)
            if pirate_mode():
                focused = get_foreground_pirate_client() is not None
            else:
                focused = any(c.is_foreground for c in walker.clients)
            if focused:
                await enable_hotkeys(debug=True)
            else:
                await disable_hotkeys(debug=True)

    async def assign_foreground_clients():
        # assigns the foreground client and a list of background clients
        nonlocal foreground_client
        nonlocal background_clients
        nonlocal foreground_pirate
        while True:
            foreground_client = get_foreground_client()
            background_clients = get_background_clients()
            pc = get_foreground_pirate_client()
            if pc is not None:
                foreground_pirate = pc
            elif foreground_pirate not in pirate_clients:
                foreground_pirate = None
            await asyncio.sleep(0.1)

    async def speed_switching():
        # handles updating the speed multiplier if a zone or realm change happens
        modified_speed = (int(speed_multiplier) - 1) * 100
        while True:
            await asyncio.sleep(0.1)
            # if speed multiplier is enabled, rewrite the multiplier value if the speed changes. If speed mult is disabled, rewrite the original untouched speed multiplier only if it equals the multiplier speed
            if not freecam_status:
                await asyncio.sleep(0.2)
                for c in walker.clients:
                    if await c.client_object.speed_multiplier() != modified_speed:
                        await c.client_object.write_speed_multiplier(modified_speed)

    async def is_client_in_combat_loop():
        async def async_in_combat(client: Client):
            # battle = Fighter(client)
            # while True:
            # 	if await battle.is_fighting():
            # 		client.in_combat = True
            # 	else:
            # 		client.in_combat = False
            # 	await asyncio.sleep(0.1)
            while True:
                # print(await client.game_client.is_freecam())
                if not freecam_status:
                    client.in_combat = await client.in_battle()
                await asyncio.sleep(0.1)

        await asyncio.gather(*[async_in_combat(p) for p in walker.clients])

    async def combat_loop():
        logger.catch()

        # waits for combat for every client and handles them seperately.
        async def async_combat(client: Client):
            while True:
                await asyncio.sleep(1)
                if not freecam_status:
                    while not await client.in_battle():
                        await asyncio.sleep(1)

                    if await client.in_battle():
                        logger.debug(
                            f"Client {client.title} in combat, handling combat."
                        )

                        # CONFIG COMBAT
                        battle = SprintyCombat(
                            client, StrCombatConfigProvider(client.combat_config), True
                        )
                        await battle.wait_for_combat()

        await asyncio.gather(*[async_combat(p) for p in walker.clients])

    async def pirate_combat():
        players = {}
        crews = {}
        powers = {}
        failures = {}
        failing = set()
        enemies = EnemyNames(find_pirate_install(settings.get_setting("pirate_game_path")))
        boards = ZoneBoards(enemies.install)
        try:
            await asyncio.to_thread(enemies.load)
        except Exception as e:
            logger.error(f"Could not read Pirate101's enemies, so companions will not be picked for each fight: {e}")
        while True:
            for pc in [c for c in pirate_clients if c.hooked]:
                try:
                    crew = crews.setdefault(pc, PirateCrew(pc, enemies, boards))
                    if await crew.tick(use_wounded_companions, pick_companions):
                        failures[pc] = 0
                    if pick_powers:
                        await powers.setdefault(pc, PiratePowers(pc, crew)).tick()
                except Exception as e:
                    # Reads fail for a moment on every zone change.
                    failures[pc] = failures.get(pc, 0) + 1
                    if failures[pc] == 3 and pc.is_running():
                        logger.error(f"Pirate101 companions and powers could not be readied for '{pc.title}': {e}")
                try:
                    if pc not in players:
                        players[pc] = PirateAutoCombat(pc)
                    await players[pc].tick()
                    failing.discard(pc)
                except Exception as e:
                    if pc not in failing and pc.is_running():
                        logger.error(f"Pirate101 auto combat failed for '{pc.title}': {e}")
                    failing.add(pc)
            await asyncio.sleep(0.5)

    async def pirate_auto_chest():
        collectors = {}
        failures = {}
        try:
            while True:
                for pc in [c for c in pirate_clients if c.hooked]:
                    collector = collectors.setdefault(pc, PirateChestCollector(pc))
                    try:
                        await collector.tick()
                        failures[pc] = 0
                    except Exception as e:
                        # Reads fail for a moment on every zone change.
                        failures[pc] = failures.get(pc, 0) + 1
                        if failures[pc] == 6 and pc.is_running():
                            logger.error(f"Pirate101 auto chest failed for '{pc.title}': {e}")
                    (pirate_opening_chests.add if collector.busy else pirate_opening_chests.discard)(pc)
                await asyncio.sleep(0.1 if any(c.opening for pc, c in collectors.items() if pc.hooked) else 0.5)
        finally:
            pirate_opening_chests.clear()

    async def pirate_auto_potion():
        drinkers = {}
        failures = {}
        while True:
            for pc in [c for c in pirate_clients if c.hooked]:
                try:
                    await drinkers.setdefault(pc, PiratePotionDrinker(pc)).tick()
                    failures[pc] = 0
                except Exception as e:
                    # Reads fail for a moment on every zone change.
                    failures[pc] = failures.get(pc, 0) + 1
                    if failures[pc] == 6 and pc.is_running():
                        logger.error(f"Pirate101 auto potion failed for '{pc.title}': {e}")
            await asyncio.sleep(0.5)

    async def pirate_auto_wisps():
        enemies = EnemyNames(find_pirate_install(settings.get_setting("pirate_game_path")))
        try:
            await asyncio.to_thread(enemies.load)
        except Exception as e:
            logger.error(f"Could not read Pirate101's enemies, so auto wisps cannot keep clear of them and stays off: {e}")
            return
        collectors = {}
        failures = {}
        try:
            while True:
                for pc in [c for c in pirate_clients if c.hooked and c not in pirate_opening_chests | pirate_off_wheel]:
                    collector = collectors.setdefault(pc, PirateWispCollector(pc, enemies))
                    try:
                        await collector.tick()
                        failures[pc] = 0
                    except Exception as e:
                        # Reads fail for a moment on every zone change.
                        failures[pc] = failures.get(pc, 0) + 1
                        if failures[pc] == 6:
                            collector.busy = False
                            if pc.is_running():
                                logger.error(f"Pirate101 auto wisps failed for '{pc.title}': {e}")
                    (pirate_getting_wisps.add if collector.busy else pirate_getting_wisps.discard)(pc)
                await asyncio.sleep(0.5)
        finally:
            pirate_getting_wisps.clear()

    async def dialogue_loop():
        # auto advances dialogue for every client, individually and concurrently
        async def async_dialogue(client: Client):
            while True:
                if not freecam_status:
                    if await is_visible_by_path(client, advance_dialog_path):
                        if (
                            await is_visible_by_path(client, decline_quest_path)
                            and not side_quest_status
                        ):
                            await client.send_key(key=Keycode.ESC)
                            await asyncio.sleep(0.1)
                            await client.send_key(key=Keycode.ESC)
                        else:
                            await client.send_key(key=Keycode.SPACEBAR)
                await asyncio.sleep(0.1)

        await asyncio.gather(*[async_dialogue(p) for p in walker.clients])

    async def advance_pirate_dialogue(pc) -> bool:
        """Press on in an open conversation, or dismiss a warning or the page about
        something the player just got. False when there is none of them."""
        if await pc.dismiss_warning():
            carried, limit = await pc.backpack()
            if carried >= limit:
                logger.error(f"Client {pc.title} - The backpack is full ({carried}/{limit}). New items go to the bank, "
                             "and are destroyed once that is full too. Sell or trash some.")
            else:
                logger.debug(f"Client {pc.title} - Pressed OK on a message.")
            return True
        notice = await pc.current_notice()
        if notice is not None:
            logger.debug(f"Client {pc.title} - Closing the {notice} page.")
            await pc.close_notice(notice)
            return True
        dialogue = await pc.current_dialogue()
        if dialogue is None:
            return False
        # Accepting a confirmation spends the player's gold.
        if not dialogue.is_confirmation:
            if dialogue.can_decline and not pirate_side_quests:
                await pc.decline_dialogue(dialogue)
            elif dialogue.can_advance:
                await pc.advance_dialogue(dialogue)
        return True

    async def run_pirate_quester(what: str, make):
        """Tick what ``make(client, enemy_names)`` returns for every client."""
        enemy_names = EnemyNames(find_pirate_install(settings.get_setting("pirate_game_path")))
        try:
            await asyncio.to_thread(enemy_names.load)
        except Exception as e:
            logger.error(f"Could not read Pirate101's enemy names, so {what} will not go after enemies: {e}")

        async def quest(pc):
            quester = make(pc, enemy_names)
            tokens = getattr(quester, "quester", quester).tokens
            failures = 0
            denied = False
            while pc.hooked:
                try:
                    if pc not in pirate_opening_chests and pc not in pirate_getting_wisps:
                        await quester.tick()
                        (pirate_off_wheel.add if tokens.busy else pirate_off_wheel.discard)(pc)
                    failures = 0
                except PermissionError as e:
                    # Key presses stay blocked until the user allows them.
                    if not denied:
                        denied = True
                        logger.error(f"Pirate101 {what} cannot press keys for '{pc.title}': {e}")
                except Exception as e:
                    # Reads fail for a moment on every zone change.
                    failures += 1
                    if failures == 6 and pc.is_running():
                        logger.error(f"Pirate101 {what} failed for '{pc.title}': {e}")
                await asyncio.sleep(0.5)

        running = {}
        try:
            while True:
                for pc in [c for c in pirate_clients if c.hooked]:
                    if pc not in running or running[pc].done():
                        running[pc] = asyncio.create_task(quest(pc))
                await asyncio.sleep(0.5)
        finally:
            for task in running.values():
                task.cancel()
            pirate_off_wheel.clear()

    async def pirate_questing():
        await run_pirate_quester(
            "auto questing", lambda pc, enemies: PirateQuester(pc, advance_pirate_dialogue, enemies))

    async def pirate_sigil():
        def make(pc, enemies):
            drinker = PiratePotionDrinker(pc)

            async def drink():
                # Auto Potion does it on its own.
                return use_potions and "potions" not in pirate_tasks and await drinker.tick()
            return PirateSigilFarmer(pc, PirateQuester(pc, advance_pirate_dialogue, enemies), enemies, drink)

        await run_pirate_quester("auto sigil", make)

    async def pirate_dialogue():
        failing = set()
        while True:
            for pc in [c for c in pirate_clients if c.hooked]:
                try:
                    await advance_pirate_dialogue(pc)
                    failing.discard(pc)
                except Exception as e:
                    if pc not in failing and pc.is_running():
                        logger.error(f"Pirate101 auto dialogue failed for '{pc.title}': {e}")
                    failing.add(pc)
            await asyncio.sleep(0.1)

    # logger.catch()
    async def questing_loop():
        # Auto questing on a per client basis.
        async def async_questing(client: Client):
            client.character_level = await client.stats.reference_level()

            while True:
                await asyncio.sleep(1)

                if client in walker.clients and questing_status:
                    if questing_leader_pid is not None and len(walker.clients) > 1:
                        if client.process_id == questing_leader_pid:
                            # if follow leader is off, quest on all clients, passing through only the leader
                            logger.debug(
                                f"Client {client.title} - Handling questing for all clients."
                            )
                            questing = Quester(
                                client, walker.clients, questing_leader_pid
                            )
                            await questing.auto_quest_leader(
                                questing_friend_tp,
                                gear_switching_in_solo_zones,
                                hitter_client,
                                ignore_pet_level_up,
                                only_play_dance_game,
                            )
                    else:
                        # if follow leader is off, quest on all clients, passing through only the leader
                        logger.debug(f"Client {client.title} - Handling questing.")
                        questing = Quester(client, walker.clients, None)
                        await questing.auto_quest(
                            ignore_pet_level_up, only_play_dance_game
                        )

        await asyncio.gather(*[async_questing(p) for p in walker.clients])

    async def anti_afk_questing_loop():
        async def async_afk_questing(client: Client):
            while True:
                global questing_task

                await asyncio.sleep(0.1)
                if not freecam_status:
                    client_xyz = await client.body.position()
                    await asyncio.sleep(120)
                    client_xyz_2 = await client.body.position()
                    distance_moved = calc_Distance(client_xyz, client_xyz_2)
                    if (
                        distance_moved < 5.0
                        and not await client.in_battle()
                        and not client.feeding_pet_status
                        and not client.entity_detect_combat_status
                    ):
                        # During questing, one or more clients may be waiting outside while the others are completing a solo zone quest - we do not want to restart in these cases
                        client_in_solo_zone = False
                        for p in walker.clients:
                            if p.in_solo_zone:
                                client_in_solo_zone = True

                        # restart questing
                        if (
                            questing_task is not None
                            and not questing_task.cancelled()
                            and not client_in_solo_zone
                        ):
                            logger.debug(
                                f"Questing appears to have halted - restarting."
                            )
                            questing_task.cancel()
                            questing_task = None
                            await asyncio.sleep(1.0)

                            if questing_task is None:
                                questing_task = asyncio.create_task(
                                    try_task_coro(questing_loop, walker.clients, True)
                                )

        await asyncio.gather(*[async_afk_questing(p) for p in walker.clients])

    # logger.catch()
    async def auto_pet_loop():
        # Auto questing on a per client basis.
        async def async_auto_pet(client: Client):
            while True:
                await asyncio.sleep(1)

                if client in walker.clients and auto_pet_status:
                    await nomnom(
                        client,
                        ignore_pet_level_up=ignore_pet_level_up,
                        only_play_dance_game=only_play_dance_game,
                    )

        await asyncio.gather(*[async_auto_pet(p) for p in walker.clients])

    async def nearest_duel_circle_distance_and_xyz(sprinter: SprintyClient):
        min_distance = None
        circle_xyz = None

        try:
            entities = await sprinter.get_base_entity_list()
        except ValueError:
            return None, None

        for entity in entities:
            try:
                entity_name = await entity.object_name()
            except wizwalker.MemoryReadError:
                entity_name = ""

            if entity_name == "Duel Circle":
                entity_pos = await entity.location()
                distance = calc_Distance(
                    entity_pos, await sprinter.client.body.position()
                )

                if min_distance is None:
                    min_distance = distance
                    circle_xyz = entity_pos
                elif distance < min_distance:
                    min_distance = distance
                    circle_xyz = entity_pos
                # print('distance to duel circle: ', distance)

        return min_distance, circle_xyz

    async def is_duel_circle_joinable(p: Client):
        sprinter = SprintyClient(p)
        await asyncio.sleep(7)

        distance, duel_circle_xyz = await nearest_duel_circle_distance_and_xyz(sprinter)
        # if after 7 seconds we are not in a battle position, we either teleported while invincible or teleported to a non-joinable fight
        if distance is not None:
            if not (590 < distance < 610):
                logger.debug(
                    "Bad teleport.  Returning " + p.title + " to safe location."
                )
                if p.original_location_before_combat is not None:
                    await p.teleport(p.original_location_before_combat)
                    p.original_location_before_combat = None
                else:
                    position = await p.body.position()
                    await p.teleport(XYZ(position.x, position.y, position.z - 350))

                p.entity_detect_combat_status = False

                return False

            return True
        else:
            return False

    async def entity_detect_combat_loop():
        async def detect_combat(p: Client):
            global original_client_locations
            sprinter = SprintyClient(p)

            other_clients = []
            for c in walker.clients:
                if c != p:
                    other_clients.append(c)

            safe_distance = 620
            while True:
                await asyncio.sleep(0.5)

                if p.questing_status:
                    if p.just_entered_combat is not None:
                        # 5 seconds have passed since the client entered combat
                        if time.time() >= (p.just_entered_combat + 7):
                            # we are actually in combat
                            if await p.in_battle():
                                p.just_entered_combat = None
                            # if we aren't in combat after 7 seconds, something went wrong - duel circle is likely not joinable
                            else:
                                # client_being_helped is None when you are the client that is being helped
                                if p.client_being_helped is not None:
                                    is_circle_joinable = await is_duel_circle_joinable(
                                        p
                                    )
                                    # check_duel_circle_joinable = [asyncio.create_task(is_duel_circle_joinable(helper)) for helper in p.helper_clients]
                                    # done, pending = await asyncio.wait(check_duel_circle_joinable)
                                    #
                                    # is_circle_joinable = True
                                    # for d in done:
                                    # 	is_circle_joinable = d.result()

                                    if not is_circle_joinable:
                                        p.client_being_helped.duel_circle_joinable = (
                                            False
                                        )
                                        logger.debug(
                                            "Client "
                                            + p.client_being_helped.title
                                            + " - "
                                            + "Duel circle not joinable - teleports halted."
                                        )
                                        p.client_being_helped = None

                    if p.just_entered_combat is None:
                        if True:
                            (
                                distance,
                                duel_circle_xyz,
                            ) = await nearest_duel_circle_distance_and_xyz(sprinter)

                            if distance is None:
                                if p.entity_detect_combat_status:
                                    p.just_left_combat = True
                                else:
                                    p.entity_detect_combat_status = False

                            # When fully in combat (once running animation occurs and selection phase begins) clients in any battle order are ~600 away from the center of the duel circle
                            # extra leeway on this allows clients to teleport more quickly to ensure that they arrive before the selection phase even starts
                            elif distance < safe_distance:
                                p.entity_detect_combat_status = True

                                # original_client_locations = dict()
                                all_fighting_clients = [p]

                                # don't teleport clients to duel circles that are closed off, and don't teleport clients if they are in separate instances
                                if p.duel_circle_joinable and not p.in_solo_zone:
                                    p.helper_clients = []
                                    none_in_solo_zone = True
                                    all_already_in_battle = False
                                    for c in other_clients:
                                        client_is_hitter_client = False
                                        if hitter_client is not None:
                                            if hitter_client in c.title:
                                                client_is_hitter_client = True
                                                all_already_in_battle = True
                                                for cl in walker.clients:
                                                    if hitter_client not in cl.title:
                                                        if not cl.entity_detect_combat_status:
                                                            all_already_in_battle = (
                                                                False
                                                            )

                                                        if cl.in_solo_zone:
                                                            none_in_solo_zone = False

                                        # if we are the hitter client, we've confirmed that we are the last to teleport, and no one is in a solo zone, or we are not the hitter client, then we can teleport
                                        if (
                                            client_is_hitter_client
                                            and all_already_in_battle
                                            and none_in_solo_zone
                                        ) or not client_is_hitter_client:
                                            if (
                                                await is_free(c)
                                                and not c.entity_detect_combat_status
                                                and not c.invincible_combat_timer
                                                and c.just_entered_combat is None
                                            ):
                                                # player_distance = calc_Distance(await c.body.position(), await p.body.position())
                                                # print('player distance between [', c.title, '] and [', p.title, '] is: ', player_distance)

                                                if hitter_client is not None:
                                                    if (
                                                        all_already_in_battle
                                                        and hitter_client in c.title
                                                    ):
                                                        # slight delay to ensure hitter makes it to the circle last
                                                        await asyncio.sleep(1.0)

                                                if (
                                                    await c.zone_name()
                                                    == await p.zone_name()
                                                ):
                                                    if not c.entity_detect_combat_status:
                                                        c.entity_detect_combat_status = True
                                                        c.just_entered_combat = (
                                                            time.time()
                                                        )
                                                        c.original_location_before_combat = await c.body.position()
                                                        original_client_locations.update(
                                                            {
                                                                c.process_id: await c.body.position()
                                                            }
                                                        )
                                                        c.client_being_helped = p
                                                        if c not in p.helper_clients:
                                                            p.helper_clients.append(c)
                                                            all_fighting_clients.append(
                                                                c
                                                            )

                                                        logger.debug(
                                                            "Combat detected from client "
                                                            + p.title
                                                            + " - teleporting client "
                                                            + c.title
                                                        )
                                                        try:
                                                            await c.teleport(
                                                                duel_circle_xyz
                                                            )
                                                            # just_entered_combat = True
                                                        except ValueError:
                                                            c.just_entered_combat = None
                                                            pass
                                helper_clients = []

                            else:
                                if p.entity_detect_combat_status:
                                    p.just_left_combat = True
                                else:
                                    p.entity_detect_combat_status = False

                            if p.just_left_combat and await is_free(p):
                                p.just_left_combat = False
                                # collect wisps, up to a certain number
                                await collect_wisps_with_limit(p, limit=2)
                                await asyncio.sleep(0.3)

                                # return helper clients to their previous safe location
                                if p.process_id in original_client_locations:
                                    logger.debug(
                                        "Client "
                                        + p.title
                                        + " - "
                                        + "Returning to safe location. "
                                    )

                                    try:
                                        await p.teleport(
                                            original_client_locations.get(p.process_id)
                                        )
                                        original_client_locations.pop(p.process_id)
                                    except ValueError:
                                        print(traceback.print_exc())
                                        p.original_location_before_combat = None

                                # just_left_combat = False

                                # Mark wizard as invincible, as clients can get stuck standing in the middle of another client's battle circle due to teleporting while invincibile
                                logger.debug(
                                    "Client "
                                    + p.title
                                    + " - "
                                    + "Battle teleports off while invulnerable"
                                )
                                p.invincible_combat_timer = True
                                p.entity_detect_combat_status = False
                                p.duel_circle_joinable = True
                                p.client_being_helped = None
                                # p.just_entered_combat = None

                                # Timer seems to be about 6.5 seconds to become draggable again
                                await asyncio.sleep(6.5)
                                logger.debug(
                                    "Client "
                                    + p.title
                                    + " - "
                                    + "Battle teleports re-enabled"
                                )
                                p.invincible_combat_timer = False

        await asyncio.gather(*[detect_combat(p) for p in walker.clients])

    async def sigil_loop():
        # Auto sigil on a per client basis.
        async def async_sigil(client: Client):
            while True:
                await asyncio.sleep(1)
                if (
                    client in walker.clients
                    and client.sigil_status
                    and not freecam_status
                ):
                    sigil = Sigil(client, walker.clients, sigil_leader_pid)
                    await sigil.wait_for_sigil()

        await asyncio.gather(*[async_sigil(p) for p in walker.clients])

    async def anti_afk_loop():
        # anti AFK implementation on a per client basis.
        if not anti_afk_status:
            return

        async def async_anti_afk(client: Client):
            # await client.root_window.debug_print_ui_tree()
            # print(await client.body.position())
            while True:
                global questing_task

                await asyncio.sleep(0.1)
                if not freecam_status:
                    client_xyz = await client.body.position()
                    await asyncio.sleep(350)
                    client_xyz_2 = await client.body.position()
                    distance_moved = calc_Distance(client_xyz, client_xyz_2)
                    if (
                        distance_moved < 5.0
                        and not await client.in_battle()
                        and not client.feeding_pet_status
                        and not client.entity_detect_combat_status
                        and not sigil_status
                    ):
                        logger.debug(
                            f"Client {client.title} - AFK client detected, moving slightly."
                        )
                        await client.send_key(key=Keycode.A)
                        await asyncio.sleep(0.1)
                        await client.send_key(key=Keycode.D)

        await asyncio.gather(
            pirate_anti_afk(), *[async_anti_afk(p) for p in walker.clients]
        )

    async def pirate_anti_afk():
        idle = {}
        failing = set()
        while True:
            for pc in [c for c in pirate_clients if c.hooked]:
                try:
                    if not await pc.in_world():
                        idle.pop(pc, None)
                        continue
                    position = await pc.body_position()
                    last, since = idle.get(pc, (None, 0))
                    if last is None or position.distance(last) >= 5.0:
                        idle[pc] = (position, time.monotonic())
                    elif (
                        # The client reports activity at most every 10 minutes, so an
                        # interval that divides that keeps its reports close together.
                        time.monotonic() - since >= 300
                        and not await pc.in_combat()
                        and not await pc.is_freecam()
                    ):
                        logger.debug(
                            f"Client {pc.title} - AFK client detected, moving slightly."
                        )
                        idle[pc] = (position, time.monotonic())
                        # Key presses do not always reach a window in the background.
                        await pc.teleport(XYZ(position.x + 10, position.y, position.z))
                        await asyncio.sleep(0.5)
                        await pc.teleport(position)
                    failing.discard(pc)
                except Exception as e:
                    if pc not in failing and pc.is_running():
                        logger.error(f"Pirate101 anti AFK failed for '{pc.title}': {e}")
                    failing.add(pc)
            await asyncio.sleep(5)

    # Track which window handles were launched by us, mapped to account nickname
    launched_account_map: dict[int, str] = {}
    # Handles whose saved window/resolution/border config has been applied (at
    # launch, before hooks) — so we apply it exactly once even across hook retries.
    window_config_applied: set[int] = set()
    initial_setup_complete = False
    # Handles explicitly released via UnhookClient — skip in continuous detection
    released_handles: set[int] = set()
    # Handles currently mid-hook (activate_hooks in progress)
    _hooking_in_progress: set[int] = set()
    # Handle -> the in-flight task waiting for that client's hooks to come ready.
    # Each vault-launched client hooks in its OWN task so one still sitting at
    # character select (player_struct not written yet) can't block the detection
    # loop or the other clients' hooking. Cancelled if its window closes first.
    _hooking_tasks: dict[int, "asyncio.Task"] = {}
    # Nickname -> pre-spawn launch stage ("verifying"/"patching"/"launching") for the
    # client-manager placeholder rows shown before a window handle exists. Owned by the
    # main loop; auto-cleared once the account's client hooks (its walker.Client appears).
    launching_status: dict[str, str] = {}
    launching_games: dict[str, str] = {}  # nickname -> the game it is launching

    # Pirate101 clients live beside wizwalker's `walker.clients`, never inside it:
    # every always-on loop and toggle iterates walker.clients with Wizard101
    # assumptions, so the Pirate set only feeds the game-agnostic paths
    # (client manager, speed, XYZ sync, quest teleport).
    pirate_clients: list = pirate_clients_registry
    pirate_managed_handles: list = []
    pirate_speeds: dict[int, float] = pirate_speeds_registry

    def _pirate_handle_set() -> set:
        try:
            return set(get_all_pirate_handles())
        except Exception as e:
            logger.debug(f"Pirate101 handle scan failed: {e}")
            return set()

    def _next_client_title(clients) -> str:
        """The first free pX; each game counts its own clients."""
        existing = set()
        for c in clients:
            if c.title.startswith("p") and c.title[1:].isdigit():
                existing.add(int(c.title[1:]))
        num = 1
        while num in existing:
            num += 1
        return f"p{num}"

    def _drop_pirate_client(pc, release: bool = False):
        if pc.window_handle in pirate_managed_handles:
            pirate_managed_handles.remove(pc.window_handle)
        if pc in pirate_clients:
            pirate_clients.remove(pc)
        pirate_speeds.pop(pc.process_id, None)
        _hooking_in_progress.discard(pc.window_handle)
        if release:
            released_handles.add(pc.window_handle)

    def _mask_uid(uid) -> str:
        s = str(uid)
        return "****" if len(s) <= 4 else "*" * (len(s) - 4) + s[-4:]

    def _kill_process_by_handle(handle):
        """Terminate the OS process behind a window handle."""
        try:
            pid = utils.get_pid_from_handle(handle)
            if pid:
                if sys.platform == "win32":
                    PROCESS_TERMINATE = 0x0001
                    h_proc = ctypes.windll.kernel32.OpenProcess(
                        PROCESS_TERMINATE, False, pid
                    )
                    if h_proc:
                        ctypes.windll.kernel32.TerminateProcess(h_proc, 1)
                        ctypes.windll.kernel32.CloseHandle(h_proc)
                else:
                    import os, signal
                    os.kill(pid, signal.SIGKILL)
        except Exception as e:
            logger.error(f"Failed to kill process for handle {handle}: {e}")

    def _build_hooked_clients_info():
        # Prune stale entries for handles whose windows no longer exist
        wizard_handles = set(get_all_wizard_handles())
        pirate_handles = _pirate_handle_set()
        all_handles = wizard_handles | pirate_handles
        for pc in pirate_clients[:]:
            if pc.window_handle not in pirate_handles or not pc.is_running():
                _drop_pirate_client(pc)
                launched_account_map.pop(pc.window_handle, None)
                logger.info(f"Pirate101 client '{pc.title}' disconnected.")
        stale = [h for h in launched_account_map if h not in all_handles]
        for h in stale:
            nick = launched_account_map.pop(h)
            # A launched client whose window vanished before it hooked: clear its
            # pre-spawn placeholder so it doesn't spin forever.
            if nick:
                launching_status.pop(nick, None)
            _hooking_in_progress.discard(h)
            # Window closed before its wizard was selected: cancel the pending
            # hook-wait task so it doesn't spin reading a dead process forever.
            _pending_hook = _hooking_tasks.pop(h, None)
            if _pending_hook is not None and not _pending_hook.done():
                _pending_hook.cancel()
            window_config_applied.discard(h)
            client_resizing_manager.drop_keep_alive(h)

        hooked = []
        managed_accounts = set(launched_account_map.values())
        for c in walker.clients:
            nick = launched_account_map.get(c.window_handle)
            hooked.append(
                {"title": c.title, "handle": c.window_handle, "account_nick": nick, "game": "wizard101"}
            )
            # Also detect accounts via player_gid for manually-hooked clients
            if not nick:
                gid = getattr(c, "player_gid", None)
                if gid:
                    vault_nick = wizlaunch.get_nickname_by_gid(gid)
                    if vault_nick:
                        managed_accounts.add(vault_nick)
        for pc in pirate_clients:
            hooked.append(
                {
                    "title": pc.title,
                    "handle": pc.window_handle,
                    "account_nick": launched_account_map.get(pc.window_handle),
                    "game": PIRATE_GAME_ID,
                }
            )
        # Which game each account is logged into; it cannot be in both at once.
        active_accounts = {}
        for info in hooked:
            nick = info["account_nick"]
            if nick is None and info["game"] == game_mode.WIZARD:
                client = next(c for c in walker.clients if c.window_handle == info["handle"])
                gid = getattr(client, "player_gid", None)
                nick = wizlaunch.get_nickname_by_gid(gid) if gid else None
            if nick:
                active_accounts[nick] = {"game": info["game"], "title": info["title"]}
        for handle, nick in launched_account_map.items():
            game = game_mode.PIRATE if handle in pirate_handles else game_mode.WIZARD
            active_accounts.setdefault(nick, {"game": game, "title": None})
        for nick in launching_status:
            game = launching_games.get(nick, game_mode.WIZARD)
            active_accounts.setdefault(nick, {"game": game, "title": None})
        # Unmanaged = running game handles not currently managed
        managed = set(walker._managed_handles)
        unmanaged = sorted(wizard_handles - managed)
        unmanaged_pirate = sorted(pirate_handles - set(pirate_managed_handles))
        # Drop launch placeholders whose account is now hooked (its window exists and
        # renders as a real/hooking row), so the pre-spawn row hands off seamlessly.
        hooked_nicks = {info["account_nick"] for info in hooked if info["account_nick"]}
        for n in list(launching_status):
            if n in hooked_nicks:
                launching_status.pop(n, None)
        return {
            "hooked": hooked,
            "unmanaged": unmanaged,
            "unmanaged_pirate": unmanaged_pirate,
            "managed_accounts": sorted(managed_accounts),
            "hooking": sorted(_hooking_in_progress),
            "active_accounts": active_accounts,
            "launching": [
                {"nick": n, "status": s, "game": launching_games.get(n, game_mode.WIZARD)}
                for n, s in launching_status.items()
            ],
        }

    def _send_hooked_clients_update():
        gui_send_queue.put(
            deimosgui.GUICommand(
                deimosgui.GUICommandType.UpdateHookedClients,
                _build_hooked_clients_info(),
            )
        )

    async def _apply_chained_teleport(client):
        await client.modify_teleport_distance(
            CHAINED_TELEPORT_DISTANCE if chained_teleport else 0
        )

    async def _apply_auto_puzzle(client):
        # Ahmarra auto-puzzle is a hook-written memory flag; set it per the
        # 'Auto Puzzle (Ahmarra)' General setting. Needs the hook active, so
        # swallow+log if a client isn't fully hooked yet.
        try:
            if auto_puzzle_status:
                await client.enable_auto_puzzle()
            else:
                await client.disable_auto_puzzle()
        except Exception as e:
            logger.debug(f"Failed to apply auto puzzle setting: {e}")

    async def _apply_faster_loading_screens(client):
        if sys.platform != "linux":
            return
        try:
            if isinstance(client, PirateClient):
                await client.skip_transitions(faster_loading_screens)
            elif faster_loading_screens:
                await client.hook_handler.activate_transition_skip_hook()
            else:
                await client.hook_handler.deactivate_transition_skip_hook()
        except (wizwalker.errors.HookAlreadyActivated, wizwalker.errors.HookNotActive):
            pass
        except Exception as e:
            logger.debug(f"Failed to apply faster loading screens setting: {e}")

    async def _init_client_attrs(client):
        """Initialize all per-client attributes. Called once per client after hooking."""
        client_speeds[client.process_id] = await client.client_object.speed_multiplier()
        await _apply_chained_teleport(client)
        await _apply_auto_puzzle(client)
        await _apply_faster_loading_screens(client)
        client.combat_status = False
        client.questing_status = False
        client.sigil_status = False
        client.auto_pet_status = False
        client.feeding_pet_status = False
        client.use_team_up = use_team_up
        client.dance_hook_status = False
        client.entity_detect_combat_status = False
        client.invincible_combat_timer = False
        client.just_entered_combat = None
        client.just_left_combat = False
        client.helper_clients = []
        client.client_being_helped = None
        client.original_location_before_combat = None
        client.duel_circle_joinable = True
        client.in_solo_zone = False
        client.wizard_name = None
        client.character_level = await client.stats.reference_level()
        client.discard_duplicate_cards = discard_duplicate_cards
        client.kill_minions_first = kill_minions_first
        client.automatic_team_based_combat = automatic_team_based_combat
        client.latest_drops = ""
        client.combat_config = default_config
        client.use_potions = use_potions
        client.buy_potions = buy_potions
        client.client_to_follow = client_to_follow

        # Resolve vault nickname via account-level user_id
        try:
            uid = await client.game_client.user_id()
            logger.debug(
                f"[GID] _init_client_attrs '{client.title}': user_id={_mask_uid(uid)}"
            )
            if uid and uid != 0:
                client.player_gid = uid
                vault_nick = wizlaunch.get_nickname_by_gid(uid)
                if vault_nick and client.window_handle not in launched_account_map:
                    launched_account_map[client.window_handle] = vault_nick
                nick = launched_account_map.get(client.window_handle)
                if nick:
                    wizlaunch.update_player_gid(nick, uid)
                    logger.debug(
                        f"[GID] Saved user_id {_mask_uid(uid)} for vault account '{nick}'"
                    )
            else:
                client.player_gid = None
                logger.debug(
                    f"[GID] _init_client_attrs '{client.title}': user_id is 0, deferring"
                )
        except Exception as e:
            client.player_gid = None
            logger.debug(f"[GID] _init_client_attrs '{client.title}': exception {e}")

        # Set follower/leader statuses for auto questing/sigil
        if client_to_follow and client_to_follow in client.title:
            global sigil_leader_pid
            sigil_leader_pid = client.process_id
        if client_to_boost and client_to_boost in client.title:
            global questing_leader_pid
            questing_leader_pid = client.process_id

    async def _auto_hook_client(nc, handle):
        """Wait for a vault-launched client's hooks to come ready, then finish
        registering it. Runs as its own task (one per client) so a client still
        at character select — whose player_struct isn't written until a wizard is
        selected — doesn't block the detection loop or the other clients' hooking.
        It completes whenever THIS client's wizard is selected, however long that
        takes; only a closed window (task cancellation) or a real error aborts it."""
        try:
            try:
                await nc.activate_hooks()
            except wizwalker.errors.HookAlreadyActivated:
                pass
            await _init_client_attrs(nc)
            nick = launched_account_map.get(handle)
            logger.info(f"Auto-hooked vault-launched client '{nc.title}' ({nick}).")
            _restart_always_on_tasks()
            _restart_active_toggle_tasks()
        except asyncio.CancelledError:
            # Window closed before its wizard was selected — roll back registration
            # so the handle is clean (re-detected fresh if the window reappears).
            if handle in walker._managed_handles:
                walker._managed_handles.remove(handle)
            if nc in walker.clients:
                walker.clients.remove(nc)
            raise
        except Exception as e:
            logger.error(
                f"Failed to auto-hook vault-launched client (handle {handle}): {e}"
            )
            # A failed hook needs an explicit retry, not another attempt every tick.
            released_handles.add(handle)
            if handle in walker._managed_handles:
                walker._managed_handles.remove(handle)
            if nc in walker.clients:
                walker.clients.remove(nc)
        finally:
            _hooking_in_progress.discard(handle)
            _hooking_tasks.pop(handle, None)
            _send_hooked_clients_update()

    pirate_playstyle_text = ""

    async def set_playstyle(text, game=None):
        nonlocal pirate_playstyle_text
        if pirate_mode(game):
            pirate_playstyle_text = str(text)
            pirate_playstyle.assign(pirate_playstyle_text, pirate_clients)
            return
        if not walker.clients:
            logger.info("This GUI option requires hooks to be active, skipping.")
            return
        combat_configs = delegate_combat_configs(str(text), len(walker.clients))
        for i, client in enumerate(walker.clients):
            client.combat_config = combat_configs.get(i, default_config)
        if combat_task is not None and not combat_task.done():
            await toggle_combat_hotkey(False, game=game)
            await toggle_combat_hotkey(False, game=game)

    async def _match_pirate_account(nc) -> bool:
        """Tie a client to its vault account by the ID both games log in with."""
        try:
            uid = await nc.user_id()
        except Exception as e:
            logger.debug(f"[GID] '{nc.title}': exception {e}")
            return False
        if not uid:
            return False
        nc.player_gid = uid
        nick = launched_account_map.get(nc.window_handle) or wizlaunch.get_nickname_by_gid(uid)
        if nick:
            launched_account_map[nc.window_handle] = nick
            wizlaunch.update_player_gid(nick, uid)
            logger.debug(f"[GID] '{nc.title}' is vault account '{nick}' ({_mask_uid(uid)})")
        return bool(nick)

    async def _finish_pirate_hook(nc):
        await nc.activate_hooks()
        await _apply_faster_loading_screens(nc)
        await _match_pirate_account(nc)
        pirate_playstyle.assign(pirate_playstyle_text, [nc])
        try:
            pirate_speeds[nc.process_id] = await nc.speed_multiplier()
        except Exception:
            pirate_speeds[nc.process_id] = 1.0
        if "speed" in pirate_tasks:
            try:
                await nc.write_speed_multiplier(float(speed_multiplier))
            except Exception:
                pass
        if pirate_drops_disabled:
            try:
                await nc.disable_drops()
            except Exception as e:
                logger.debug(f"Failed to disable drops: {e}")

    async def _auto_hook_pirate_client(nc, handle):
        """Pirate101 twin of _auto_hook_client for vault-launched clients."""
        try:
            await _finish_pirate_hook(nc)
            nick = launched_account_map.get(handle)
            logger.info(f"Auto-hooked vault-launched Pirate101 client '{nc.title}' ({nick}).")
        except asyncio.CancelledError:
            _drop_pirate_client(nc)
            raise
        except Exception as e:
            logger.error(f"Failed to auto-hook Pirate101 client (handle {handle}): {e}")
            _drop_pirate_client(nc, release=True)
        finally:
            _hooking_in_progress.discard(handle)
            _hooking_tasks.pop(handle, None)
            _send_hooked_clients_update()

    async def _hook_pirate_client_manually(handle):
        if handle in pirate_managed_handles:
            logger.debug(f"Pirate101 handle {handle} already managed, skipping.")
            _send_hooked_clients_update()
            return
        try:
            nc = PirateClient(handle)
        except Exception as e:
            logger.error(f"Cannot open Pirate101 client (handle {handle}): {e}")
            _send_hooked_clients_update()
            return
        pirate_managed_handles.append(handle)
        pirate_clients.append(nc)
        nc.title = _next_client_title(pirate_clients)
        _hooking_in_progress.add(handle)
        _send_hooked_clients_update()
        try:
            await _finish_pirate_hook(nc)
            logger.info(f"Manually hooked Pirate101 client '{nc.title}' (handle {handle}).")
        except Exception as e:
            logger.error(f"Failed to hook Pirate101 client (handle {handle}): {e}")
            _drop_pirate_client(nc)
        finally:
            _hooking_in_progress.discard(handle)
            _send_hooked_clients_update()

    async def _release_pirate_client(pc, release: bool):
        _drop_pirate_client(pc, release=release)
        await pirate_resizing_manager.teardown_client(pc)
        try:
            await pc.close()
        except Exception as e:
            logger.debug(f"Pirate101 unhook error for '{pc.title}': {e}")

    async def verify_game_files(nicknames, game_path, game):
        # The patcher runs on a worker thread and only flips this slot (atomic);
        # polling it here keeps walker/GUI state on the event loop.
        phase = {"stage": "verifying"}
        fut = asyncio.get_running_loop().run_in_executor(
            None,
            lambda: wizpatch_runner.patch_game_files(
                game_path,
                game=game,
                status_cb=lambda s: phase.__setitem__("stage", s),
            ),
        )
        last_stage = "verifying"
        while not fut.done():
            if phase["stage"] != last_stage:
                last_stage = phase["stage"]
                for n in nicknames:
                    if n in launching_status:
                        launching_status[n] = last_stage
                _send_hooked_clients_update()
            await asyncio.sleep(0.1)
        if not await fut:
            logger.warning(
                "[wizpatch] game-file verification failed or unavailable; "
                "launching with existing files."
            )

    async def handle_gui():
        nonlocal pirate_playstyle_text
        nonlocal selected_game, unavailable_actions

        async def handle_coord_error(error: wizwalker.errors.MemoryReadError):
            if await is_visible_by_path(foreground_client, play_button_path):
                return
            if await foreground_client.is_loading():
                return
            if await foreground_client.zone_name() is None:
                return
            raise wizwalker.errors.MemoryReadError(
                f"{error} (Occurred in zone: {current_zone})"
            ) from error

        async def _highlight_entity_loop(client, entity_info):
            """Continuously update the highlight overlay at an entity's projected screen position."""
            entity, entity_height = entity_info
            half_w = entity_height * 0.3  # approximate half-width in world units
            try:
                while True:
                    try:
                        cam = (
                            pirate_camera_state(await client.camera_view())
                            if isinstance(client, PirateClient)
                            else await get_camera_state(client)
                        )
                        if cam is not None:
                            pos = await entity.location()
                            ex, ey, ez = pos.x, pos.y, pos.z
                            # Project feet and head to get screen-space bounding rect
                            feet = project_point(cam, ex, ey, ez)
                            head = project_point(cam, ex, ey, ez + entity_height)
                            if feet is not None and head is not None:
                                # Project a point offset to the right in world space for width
                                rx = cam["right_x"]
                                ry = cam["right_y"]
                                center_mid = project_point(
                                    cam, ex, ey, ez + entity_height * 0.5
                                )
                                side = project_point(
                                    cam,
                                    ex + rx * half_w,
                                    ey + ry * half_w,
                                    ez + entity_height * 0.5,
                                )
                                if center_mid is not None and side is not None:
                                    screen_hw = abs(side[0] - center_mid[0])
                                else:
                                    # Fallback: width proportional to height
                                    screen_hw = abs(head[1] - feet[1]) * 0.3
                                screen_hw = max(screen_hw, 10)  # minimum width
                                x1 = (
                                    int(center_mid[0] - screen_hw)
                                    if center_mid
                                    else int(feet[0] - screen_hw)
                                )
                                x2 = (
                                    int(center_mid[0] + screen_hw)
                                    if center_mid
                                    else int(feet[0] + screen_hw)
                                )
                                y1 = min(head[1], feet[1])
                                y2 = max(head[1], feet[1])
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateHighlightBox,
                                        (client.window_handle, x1, y1, x2, y2),
                                    )
                                )
                            elif feet is not None:
                                # Head behind camera - just show small box at feet
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateHighlightBox,
                                        (
                                            client.window_handle,
                                            feet[0] - 30,
                                            feet[1] - 60,
                                            feet[0] + 30,
                                            feet[1],
                                        ),
                                    )
                                )
                            else:
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateHighlightBox,
                                        None,
                                    )
                                )
                        else:
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateHighlightBox, None
                                )
                            )
                    except (wizwalker.errors.MemoryReadError, PirateMemoryError):
                        pass
                    except Exception as e:
                        logger.debug(f"Highlight loop error: {e}")
                    await asyncio.sleep(0.033)
            except asyncio.CancelledError:
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateHighlightBox, None
                    )
                )
                return

        async def _highlight_ui_window_loop(client, name_path):
            """Continuously update the highlight overlay at a UI window's screen position."""
            try:
                while True:
                    try:
                        if isinstance(client, PirateClient):
                            box = await client.window_rect_at(name_path)
                        else:
                            box = None
                            window = await get_window_from_path(
                                client.root_window, name_path
                            )
                            if window:
                                rect = await window.scale_to_client()
                                box = (rect.x1, rect.y1, rect.x2, rect.y2)
                        if box:
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateHighlightBox,
                                    (client.window_handle, *box),
                                )
                            )
                        else:
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateHighlightBox, None
                                )
                            )
                    except (wizwalker.errors.MemoryReadError, PirateMemoryError):
                        pass
                    except Exception as e:
                        logger.debug(f"UI highlight loop error: {e}")
                    await asyncio.sleep(0.033)
            except asyncio.CancelledError:
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateHighlightBox, None
                    )
                )
                return

        async def _entity_stream_loop(client):
            """Continuously fetch entity list and send to GUI, sorted by distance."""
            try:
                while True:
                    try:
                        is_pirate = isinstance(client, PirateClient)
                        if is_pirate:
                            entities = await client.entities()
                            player_pos = await client.body_position()
                        else:
                            sprinter = SprintyClient(client)
                            entities = await sprinter.get_base_entity_list()
                            player_pos = await client.body.position()
                        entity_data = []
                        for entity in entities:
                            entity_height = 170.0
                            if is_pirate:
                                entity_pos, entity_name, gid = entity.position, entity.name, entity.gid
                                entity_height *= entity.scale
                            else:
                                entity_pos = await entity.location()
                                entity_name = await entity.object_name()
                                gid = await entity.global_id_full()
                            try:
                                body = None if is_pirate else await entity.actor_body()
                                if body is not None:
                                    h = await body.height()
                                    s = await body.scale()
                                    if h > 0:
                                        entity_height = h * s
                            except Exception:
                                pass
                            dx = entity_pos.x - player_pos.x
                            dy = entity_pos.y - player_pos.y
                            dz = entity_pos.z - player_pos.z
                            distance = (dx * dx + dy * dy + dz * dz) ** 0.5
                            display = f"{entity_name} (dist: {trunc(distance, 1)}) - XYZ({trunc(entity_pos.x, 3)}, {trunc(entity_pos.y, 3)}, {trunc(entity_pos.z, 3)})"
                            entity_data.append(
                                {
                                    "entity": entity,
                                    "name": entity_name,
                                    "x": entity_pos.x,
                                    "y": entity_pos.y,
                                    "z": entity_pos.z,
                                    "height": entity_height,
                                    "gid": 0 if entity_name == "Player Object" else gid,
                                    "distance": distance,
                                    "display": display,
                                }
                            )
                        entity_data.sort(key=lambda e: e["distance"])
                        gui_send_queue.put(
                            deimosgui.GUICommand(
                                deimosgui.GUICommandType.UpdateEntityListData,
                                entity_data,
                            )
                        )
                    except (wizwalker.errors.MemoryReadError, PirateMemoryError):
                        pass
                    except Exception as e:
                        logger.debug(f"Entity stream error: {e}")
                    await asyncio.sleep(1.0)
            except asyncio.CancelledError:
                return

        # GUI is started on the main thread; queues are set up before main() runs
        global gui_send_queue
        global bot_task
        global flythrough_task
        global gui_thread
        global recv_queue
        global combat_task
        global dialogue_task
        global sigil_task
        global questing_task
        global speed_task
        global auto_pet_task
        global highlight_task
        global entity_stream_task
        global client_resizing  # assigned in the settings-update handler below; read at line ~2299
        global faster_loading_screens
        enemy_stats = []
        current_pos = None
        current_rotation = None
        # The same three for the Pirate101 client in use
        pirate_status = ("", XYZ(0, 0, 0), Orient(0, 0, 0))
        pirate_shown = None

        # Pause/resume state for client disconnect resilience
        paused_task_names = None
        previous_client_count = None
        # Track total wizard handle count to detect when unmanaged clients appear/disappear
        last_known_handle_count = 0
        # Zone whose collision caches we've kicked off a background pre-warm for, so the
        # first teleport (after hooking or a zone change) isn't stuck building them.
        last_prewarm_zone = None

        while True:
            if pirate_mode():
                pt = pirate_target()
                try:
                    if pt is not None:
                        zone, pos, rot = await pt.zone_name(), XYZ(0, 0, 0), Orient(0, 0, 0)
                        if await pt.in_world():
                            at, facing = await pt.body_position(), await pt.orientation()
                            pos = XYZ(trunc(at.x, 3), trunc(at.y, 3), trunc(at.z, 3))
                            rot = Orient(*(trunc(angle, 3) for angle in facing[:3]))
                        pirate_status = (zone, pos, rot)
                        shown = (
                            ("FreecamStatus", bool_to_string(await pt.is_freecam())),
                            ("Title", f"Client: {pt.title}"),
                            ("Zone", f"Zone: {zone}"),
                            ("xyz", f"Position (XYZ): {pos.x}, {pos.y}, {pos.z}"),
                            ("pry", f"Orientation (PRY): {rot.pitch}, {rot.roll}, {rot.yaw}"),
                        )
                    else:
                        shown = (
                            ("FreecamStatus", "Disabled"), ("Title", "Client: None"), ("Zone", "Zone: "),
                            ("xyz", "Position (XYZ): "), ("pry", "Orientation (PRY): "),
                        )
                    if shown != pirate_shown:
                        pirate_shown = shown
                        for tag, text in shown:
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow, (tag, text, game_mode.PIRATE)
                                )
                            )
                except Exception as e:
                    logger.debug(f"Pirate101 status read failed for '{pt.title}': {e}")
            if walker.clients and foreground_client:
                try:
                    current_zone = await foreground_client.zone_name()
                    if current_zone and not await foreground_client.is_loading():
                        if current_zone != last_prewarm_zone:
                            # New zone (or first hook): build its collision/walkability caches
                            # in the background now, during the loading screen / idle time, so
                            # the first collision teleport there is instant. Fire-and-forget.
                            last_prewarm_zone = current_zone
                            asyncio.create_task(prewarm_zone(foreground_client, current_zone))
                        if await foreground_client.game_client.is_freecam():
                            camera = await foreground_client.game_client.free_camera_controller()
                            current_pos = await camera.position()
                            current_rotation: Orient = await camera.orientation()
                            current_pos.x = trunc(current_pos.x, 3)
                            current_pos.y = trunc(current_pos.y, 3)
                            current_pos.z = trunc(current_pos.z, 3)
                            current_rotation.yaw = trunc(current_rotation.yaw, 3)
                            current_rotation.pitch = trunc(current_rotation.pitch, 3)
                            current_rotation.roll = trunc(current_rotation.roll, 3)
                        else:
                            if parent := await foreground_client.client_object.parent():
                                if await parent.object_name() == "Player Object":
                                    children = await parent.children()
                                    for pet_object in children:
                                        current_pos = await pet_object.location()
                                        current_rotation = (
                                            await pet_object.orientation()
                                        )
                                else:
                                    current_pos: XYZ = (
                                        await foreground_client.body.position()
                                    )
                                    current_rotation: Orient = (
                                        await foreground_client.body.orientation()
                                    )
                                    current_pos.x = trunc(current_pos.x, 3)
                                    current_pos.y = trunc(current_pos.y, 3)
                                    current_pos.z = trunc(current_pos.z, 3)
                                    current_rotation.yaw = trunc(
                                        current_rotation.yaw, 3
                                    )
                                    current_rotation.pitch = trunc(
                                        current_rotation.pitch, 3
                                    )
                                    current_rotation.roll = trunc(
                                        current_rotation.roll, 3
                                    )
                    else:
                        current_pos: XYZ = XYZ(0, 0, 0)
                        current_rotation: Orient = Orient(0, 0, 0)

                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            ("Title", f"Client: {foreground_client.title}"),
                        )
                    )
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            ("Zone", f"Zone: {current_zone}"),
                        )
                    )
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            (
                                "xyz",
                                f"Position (XYZ): {current_pos.x}, {current_pos.y}, {current_pos.z}",
                            ),
                        )
                    )
                    gui_send_queue.put(
                        deimosgui.GUICommand(
                            deimosgui.GUICommandType.UpdateWindow,
                            (
                                "pry",
                                f"Orientation (PRY): {current_rotation.pitch}, {current_rotation.roll}, {current_rotation.yaw}",
                            ),
                        )
                    )
                except Exception:
                    # Client process likely closed — remove dead clients, keep title gaps
                    count_before = len(walker.clients)
                    dead = walker.remove_dead_clients()
                    if dead:
                        # Clean up managed handles so get_new_clients() can detect relaunched clients
                        for c in dead:
                            if c.window_handle in walker._managed_handles:
                                walker._managed_handles.remove(c.window_handle)
                            launched_account_map.pop(c.window_handle, None)
                            _hooking_in_progress.discard(c.window_handle)
                            logger.info(f"Client '{c.title}' disconnected.")
                        _send_hooked_clients_update()

                        # Record which tasks were active, then cancel them all
                        active_tasks = set()
                        task_vars = {
                            "combat": combat_task,
                            "dialogue": dialogue_task,
                            "sigil": sigil_task,
                            "questing": questing_task,
                            "speed": speed_task,
                            "bot": bot_task,
                            "auto_pet": auto_pet_task,
                        }
                        for name, task in task_vars.items():
                            if task is not None and not task.cancelled():
                                active_tasks.add(name)
                                task.cancel()

                        if "combat" in active_tasks:
                            combat_task = None
                        if "dialogue" in active_tasks:
                            dialogue_task = None
                        if "sigil" in active_tasks:
                            sigil_task = None
                        if "questing" in active_tasks:
                            questing_task = None
                        if "speed" in active_tasks:
                            speed_task = None
                        if "bot" in active_tasks:
                            bot_task = None
                        if "auto_pet" in active_tasks:
                            auto_pet_task = None

                        # Reset per-client status flags on remaining alive clients
                        for c in walker.clients:
                            c.combat_status = False
                            c.sigil_status = False
                            c.questing_status = False
                            c.feeding_pet_status = False
                            c.entity_detect_combat_status = False

                        if active_tasks:
                            previous_client_count = count_before
                            paused_task_names = active_tasks
                            logger.info(
                                f"Client(s) disconnected. Bot tasks paused. Waiting for client count to be restored ({len(walker.clients)}/{previous_client_count})."
                            )
                            if "bot" in active_tasks:
                                logger.warning(
                                    "Bot script was interrupted and cannot be auto-resumed. Please restart it manually."
                                )

                        if not walker.clients:
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow,
                                    ("Title", f"Client: None"),
                                )
                            )
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow,
                                    ("Zone", f"Zone: "),
                                )
                            )
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow,
                                    ("xyz", f"Position (XYZ): "),
                                )
                            )
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow,
                                    ("pry", f"Orientation (PRY): "),
                                )
                            )
                    await asyncio.sleep(0.5)
            elif not walker.clients:
                await asyncio.sleep(0.1)

            for pc in [c for c in pirate_clients if c.hooked and c.player_gid is None]:
                if await _match_pirate_account(pc):
                    _send_hooked_clients_update()

            # Retry user_id resolution for hooked clients that don't have one yet
            if initial_setup_complete and walker.clients:
                for c in walker.clients:
                    if getattr(c, "player_gid", None) is None:
                        try:
                            uid = await c.game_client.user_id()
                            if uid and uid != 0:
                                logger.debug(
                                    f"[GID] Retry resolved '{c.title}': user_id={_mask_uid(uid)}"
                                )
                                c.player_gid = uid
                                vault_nick = wizlaunch.get_nickname_by_gid(uid)
                                if (
                                    vault_nick
                                    and c.window_handle not in launched_account_map
                                ):
                                    launched_account_map[c.window_handle] = vault_nick
                                    _send_hooked_clients_update()
                                nick = launched_account_map.get(c.window_handle)
                                if nick:
                                    wizlaunch.update_player_gid(nick, uid)
                                    logger.debug(
                                        f"[GID] Retry saved user_id {_mask_uid(uid)} for '{nick}'"
                                    )
                                    _send_hooked_clients_update()
                            else:
                                logger.debug(
                                    f"[GID] Retry '{c.title}': user_id still 0"
                                )
                        except Exception as e:
                            logger.debug(f"[GID] Retry '{c.title}': exception {e}")

            # Continuous detection — only auto-hook vault-launched clients
            if initial_setup_complete and not paused_task_names:
                all_handles = set(get_all_wizard_handles())
                managed = set(walker._managed_handles)
                unmanaged = all_handles - managed - released_handles

                # Auto-hook any unmanaged handle that was launched via the vault (in
                # launch order). Register each synchronously (so titles/handles stay
                # consistent), then hand the blocking hook-wait to a per-client task —
                # a client still at character select no longer stalls the others or the
                # detection loop; each finishes whenever ITS wizard is selected.
                launch_order = [h for h in launched_account_map if h in unmanaged]
                for handle in launch_order:
                    if handle in _hooking_tasks:
                        continue  # already waiting on this handle's hooks
                    walker._managed_handles.append(handle)
                    nc = walker.client_cls(handle)
                    walker.clients.append(nc)
                    nc.title = _next_client_title(walker.clients)
                    _hooking_in_progress.add(handle)
                    _send_hooked_clients_update()
                    # Apply the saved window/resolution/border config NOW (before
                    # activate_hooks / player select) — it needs no in-game camera.
                    # Gated on the client-resizing setting so the whole resolution/
                    # resize/window-hook subsystem is one optional switch. Once per
                    # handle; the camera frustum is corrected later by the tick loop
                    # when the camera exists. Off-thread so it never blocks detection.
                    _wc_nick = launched_account_map.get(handle)
                    if client_resizing and _wc_nick and handle not in window_config_applied:
                        window_config_applied.add(handle)
                        asyncio.create_task(
                            _apply_account_window_config(nc, handle, _wc_nick)
                        )
                    _hooking_tasks[handle] = asyncio.create_task(
                        _auto_hook_client(nc, handle)
                    )

                # Vault-launched Pirate101 clients hook the same way, into their own list.
                pirate_handles = _pirate_handle_set()
                pirate_unmanaged = pirate_handles - set(pirate_managed_handles) - released_handles
                for handle in [h for h in launched_account_map if h in pirate_unmanaged]:
                    if handle in _hooking_tasks:
                        continue
                    try:
                        nc = PirateClient(handle)
                    except Exception as e:
                        logger.error(f"Cannot open Pirate101 client (handle {handle}): {e}")
                        released_handles.add(handle)
                        continue
                    pirate_managed_handles.append(handle)
                    pirate_clients.append(nc)
                    nc.title = _next_client_title(pirate_clients)
                    _hooking_in_progress.add(handle)
                    _send_hooked_clients_update()
                    _hooking_tasks[handle] = asyncio.create_task(
                        _auto_hook_pirate_client(nc, handle)
                    )
                all_handles |= pirate_handles

                # Reflect external window open/close in the manager UI.
                current_handle_count = len(all_handles)
                if current_handle_count != last_known_handle_count:
                    last_known_handle_count = current_handle_count
                    _send_hooked_clients_update()

            # Poll for new clients when in paused state (waiting for reconnection)
            if paused_task_names and len(walker.clients) < previous_client_count:
                new_clients = walker.get_new_clients()
                if new_clients:
                    # Assign titles — fill gaps using the next available number
                    existing_nums = set()
                    for c in walker.clients:
                        if c.title.startswith("p") and c.title[1:].isdigit():
                            existing_nums.add(int(c.title[1:]))

                    for nc in new_clients:
                        num = 1
                        while num in existing_nums:
                            num += 1
                        nc.title = f"p{num}"
                        existing_nums.add(num)

                    # Hook new clients individually
                    for nc in new_clients:
                        _hooking_in_progress.add(nc.window_handle)
                        _send_hooked_clients_update()
                        try:
                            await nc.activate_hooks()
                        except wizwalker.errors.HookAlreadyActivated:
                            logger.debug(
                                f"Client '{nc.title}' already hooked, skipping."
                            )
                        except Exception as e:
                            logger.error(f"Failed to hook client '{nc.title}': {e}")
                        finally:
                            _hooking_in_progress.discard(nc.window_handle)
                        await _init_client_attrs(nc)
                        logger.info(f"New client '{nc.title}' hooked.")
                    _send_hooked_clients_update()

                    # Check if count restored
                    if len(walker.clients) >= previous_client_count:
                        # Re-enable tasks that were active before disconnect
                        resumable = paused_task_names - {"bot"}
                        for name in resumable:
                            if name == "combat":
                                for c in walker.clients:
                                    c.combat_status = True
                                combat_task = asyncio.create_task(
                                    try_task_coro(combat_loop, walker.clients, True)
                                )
                            elif name == "dialogue":
                                dialogue_task = asyncio.create_task(
                                    try_task_coro(dialogue_loop, walker.clients, True)
                                )
                            elif name == "sigil":
                                for c in walker.clients:
                                    c.sigil_status = True
                                sigil_task = asyncio.create_task(
                                    try_task_coro(sigil_loop, walker.clients, True)
                                )
                            elif name == "questing":
                                for c in walker.clients:
                                    c.questing_status = True
                                questing_task = asyncio.create_task(
                                    try_task_coro(questing_loop, walker.clients, True)
                                )
                            elif name == "speed":
                                speed_task = asyncio.create_task(
                                    try_task_coro(speed_switching, walker.clients)
                                )
                            elif name == "auto_pet":
                                for c in walker.clients:
                                    c.feeding_pet_status = True
                                auto_pet_task = asyncio.create_task(
                                    try_task_coro(auto_pet_loop, walker.clients, True)
                                )

                        previous_client_count = None
                        paused_task_names = None
                        _restart_always_on_tasks()
                        logger.info("Client count restored. Resuming bot tasks.")

            # Stuff sent by the window
            try:
                # Eat as much as the queue gives us. We will be freed by exception
                while True:
                    com = recv_queue.get_nowait()
                    match com.com_type:
                        case deimosgui.GUICommandType.Close | deimosgui.GUICommandType.AttemptedClose:
                            raise deimosgui.ToolClosedException
                        case deimosgui.GUICommandType.CheckForUpdates:
                            asyncio.create_task(_check_for_updates(manual=True))
                        case deimosgui.GUICommandType.ApplyUpdate:
                            asyncio.create_task(_do_apply_update())
                        case deimosgui.GUICommandType.MCPControl:
                            if isinstance(com.data, int):
                                await mcp_server.start(com.data)
                            elif com.data is None:
                                await mcp_server.stop()
                        case deimosgui.GUICommandType.SetGame:
                            game, unavailable = com.data
                            if game != selected_game:
                                logger.debug(f"Switched to {game_mode.GAMES[game]}.")
                            selected_game, unavailable_actions = game, set(unavailable)
                            # They come back, for this game, once one of its windows is focused.
                            await disable_hotkeys()
                        case deimosgui.GUICommandType.ToggleOption:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            match com.data:
                                case GUIKeys.toggle_speedhack:
                                    await toggle_speed_hotkey()
                                case GUIKeys.toggle_combat:
                                    await toggle_combat_hotkey()
                                case GUIKeys.toggle_combat_speedup:
                                    await toggle_combat_speedup_hotkey()
                                case GUIKeys.toggle_auto_chest:
                                    await toggle_pirate_task("chests", "Chest", pirate_auto_chest, "auto chest")
                                case GUIKeys.toggle_auto_wisps:
                                    await toggle_pirate_task("wisps", "Wisps", pirate_auto_wisps, "auto wisps")
                                case GUIKeys.toggle_dialogue:
                                    await toggle_dialogue_hotkey()
                                case GUIKeys.toggle_sigil:
                                    await toggle_sigil_hotkey()
                                case GUIKeys.toggle_questing:
                                    await toggle_questing_hotkey()
                                case GUIKeys.toggle_auto_pet:
                                    await toggle_auto_pet_hotkey()
                                case GUIKeys.toggle_auto_potion:
                                    await toggle_auto_potion_hotkey()
                                case GUIKeys.toggle_drops:
                                    await toggle_drops_hotkey()
                                case GUIKeys.toggle_freecam:
                                    await toggle_freecam_hotkey()
                                # case 'Side Quests':
                                # 	await toggle_side_quests()
                                case GUIKeys.toggle_camera_collision:
                                    if client := target_client():
                                        camera = await elastic_camera(client)
                                        collision_status = (
                                            await camera.check_collisions()
                                        )
                                        collision_status ^= True
                                        logger.debug(
                                            f"Camera Collisions {bool_to_string(collision_status)}"
                                        )
                                        await camera.write_check_collisions(
                                            collision_status
                                        )
                                case GUIKeys.toggle_show_expanded_logs:
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.UpdateConsole
                                        )
                                    )
                                case _:
                                    logger.debug(f"Unknown window toggle: {com.data}")
                        case deimosgui.GUICommandType.Copy:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            zone, pos, rot = (
                                pirate_status if pirate_mode()
                                else (current_zone, current_pos, current_rotation)
                            )
                            match com.data:
                                case GUIKeys.copy_zone:
                                    logger.debug("Copied Zone")
                                    pyperclip.copy(zone)
                                case GUIKeys.copy_position:
                                    logger.debug("Copied Position")
                                    pyperclip.copy(
                                        f"XYZ({pos.x}, {pos.y}, {pos.z})"
                                    )
                                case GUIKeys.copy_rotation:
                                    logger.debug("Copied Rotation")
                                    pyperclip.copy(
                                        f"Orient({rot.pitch}, {rot.roll}, {rot.yaw})"
                                    )
                                case GUIKeys.copy_entity_list:
                                    if target_client():
                                        logger.debug("Opening Entity List")
                                        gui_send_queue.put(
                                            deimosgui.GUICommand(
                                                deimosgui.GUICommandType.ShowEntityListPopup
                                            )
                                        )
                                case GUIKeys.copy_camera_position:
                                    if client := target_client():
                                        camera = await selected_camera(client)
                                        camera_pos = await camera.position()
                                        logger.debug("Copied Selected Camera Position")
                                        pyperclip.copy(
                                            f"XYZ({camera_pos.x}, {camera_pos.y}, {camera_pos.z})"
                                        )
                                case GUIKeys.copy_camera_rotation:
                                    if client := target_client():
                                        camera = await selected_camera(client)
                                        (
                                            camera_pitch,
                                            camera_roll,
                                            camera_yaw,
                                        ) = await camera.orientation()
                                        logger.debug("Copied Camera Rotations")
                                        pyperclip.copy(
                                            f"Orient({camera_pitch}, {camera_roll}, {camera_yaw})"
                                        )
                                case GUIKeys.copy_ui_tree:
                                    if (pt := pirate_target()) is not None:
                                        tree = await pt.window_tree(max_depth=16)
                                        lines = [f"{'-' * depth} [{name}] {kind}" for depth, name, kind, _ in tree]
                                        ui_tree = "\n".join(lines) + "\n"
                                        texts = {line: node[3] for line, node in zip(lines, tree) if node[3]}
                                        logger.debug(f"Copied UI Tree for Pirate101 client {pt.title}")
                                        pyperclip.copy(ui_tree)
                                        if tree:
                                            logger.success("Available UI Paths:")
                                            gui_send_queue.put(
                                                deimosgui.GUICommand(
                                                    deimosgui.GUICommandType.ShowUITreePopup,
                                                    (ui_tree, texts),
                                                )
                                            )
                                    elif foreground_client:
                                        foreground: Client = foreground_client
                                        ui_tree = ""
                                        ui_tree_texts = {}
                                        ui_tree_windows = []

                                        async def collect_node(
                                            window: Window,
                                            depth: int = 0,
                                            depth_symbol: str = "-",
                                        ):
                                            (
                                                name,
                                                type_name,
                                                children,
                                            ) = await asyncio.gather(
                                                window.name(),
                                                window.maybe_read_type_name(),
                                                utils.wait_for_non_error(
                                                    window.children
                                                ),
                                            )
                                            line = f"{depth_symbol * depth} [{name}] {type_name}"
                                            child_results = await asyncio.gather(
                                                *(
                                                    collect_node(c, depth + 1)
                                                    for c in children
                                                )
                                            )
                                            return [(line, window)] + [
                                                entry
                                                for sub in child_results
                                                for entry in sub
                                            ]

                                        ui_tree_windows = await collect_node(
                                            foreground.root_window
                                        )
                                        ui_tree = (
                                            "\n".join(
                                                line for line, _ in ui_tree_windows
                                            )
                                            + "\n"
                                        )

                                        async def _safe_text(line, window):
                                            try:
                                                text = await window.maybe_text()
                                                if text:
                                                    ui_tree_texts[line] = text
                                            except Exception:
                                                pass

                                        await asyncio.gather(
                                            *(
                                                _safe_text(l, w)
                                                for l, w in ui_tree_windows
                                            )
                                        )
                                        logger.debug(
                                            f"Copied UI Tree for client {foreground.title}"
                                        )
                                        pyperclip.copy(ui_tree)
                                        # with open('ui_tree.txt', 'w') as f:
                                        # 	f.write(ui_tree)
                                        if ui_tree:
                                            logger.success("Available UI Paths:")
                                            gui_send_queue.put(
                                                deimosgui.GUICommand(
                                                    deimosgui.GUICommandType.ShowUITreePopup,
                                                    (ui_tree, ui_tree_texts),
                                                )
                                            )
                                        else:
                                            logger.error(
                                                "Failed to load UI tree. Please try again."
                                            )
                                case GUIKeys.copy_stats:
                                    if enemy_stats:
                                        logger.debug("Copied Stats")
                                        pyperclip.copy("\n".join(enemy_stats))
                                    else:
                                        logger.info(
                                            "No stats are loaded. Select an enemy index corresponding to its position on the duel circle, then click the copy button."
                                        )

                                case GUIKeys.copy_logs:
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.CopyConsole, None
                                        )
                                    )
                                case _:
                                    logger.debug(f"Unknown copy value: {com.data}")
                        case deimosgui.GUICommandType.Teleport:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            match com.data:
                                case GUIKeys.hotkey_quest_tp:
                                    await navmap_teleport_hotkey()
                                case GUIKeys.mass_hotkey_mass_tp:
                                    await mass_navmap_teleport_hotkey()
                                case GUIKeys.hotkey_freecam_tp:
                                    await tp_to_freecam_hotkey()
                                case _:
                                    logger.debug(f"Unknown teleport type: {com.data}")
                        case deimosgui.GUICommandType.CustomTeleport:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                _, pos, rot = (
                                    pirate_status if pirate_mode()
                                    else (None, current_pos, current_rotation)
                                )
                                x_input = param_input(com.data["X"], pos.x)
                                y_input = param_input(com.data["Y"], pos.y)
                                z_input = param_input(com.data["Z"], pos.z)
                                yaw_input = param_input(com.data["Yaw"], rot.yaw)
                                custom_xyz = XYZ(x=x_input, y=y_input, z=z_input)
                                logger.debug(
                                    f"Teleporting client {client.title} to {custom_xyz}, yaw= {yaw_input}"
                                )
                                await client.teleport(custom_xyz)
                                await (client if pirate_mode() else client.body).write_yaw(yaw_input)
                        case deimosgui.GUICommandType.EntityTeleport:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                entity = await find_target_entity(client, com.data)
                                if entity:
                                    await client.teleport(await entity.location())
                        case deimosgui.GUICommandType.SelectEnemy:
                            if not walker.clients:
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindowValues,
                                        ("EnemyInput", []),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindowValues,
                                        ("AllyInput", []),
                                    )
                                )
                                continue
                            if (
                                foreground_client
                                and await foreground_client.in_battle()
                            ):
                                (
                                    ally_index,
                                    enemy_index,
                                    base_damage,
                                    school_id,
                                    crit_status,
                                    force_school_status,
                                    swapped,
                                    view_side,
                                ) = com.data
                                if not base_damage:
                                    base_damage = None
                                else:
                                    base_damage = int(base_damage)
                                view_target = view_side == "enemy"
                                result = await total_stats(
                                    foreground_client,
                                    ally_index,
                                    enemy_index,
                                    base_damage,
                                    school_id,
                                    crit_status,
                                    force_school_status,
                                    swapped=swapped,
                                    view_target=view_target,
                                )
                                if result is None:
                                    continue
                                (
                                    stat_lines,
                                    ally_names,
                                    enemy_names,
                                    ally_i,
                                    enemy_i,
                                    school_name,
                                    slot_info,
                                ) = result
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("stat_viewer", stat_lines),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindowValues,
                                        ("EnemyInput", enemy_names),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindowValues,
                                        ("AllyInput", ally_names),
                                    )
                                )
                                if enemy_i < len(enemy_names):
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.UpdateWindow,
                                            ("EnemyInput", enemy_names[enemy_i]),
                                        )
                                    )
                                if ally_i < len(ally_names):
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.UpdateWindow,
                                            ("AllyInput", ally_names[ally_i]),
                                        )
                                    )
                                # school_name not sent to dropdown — but sent as calc_school for readout
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("calc_school", school_name),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("slot_info", slot_info),
                                    )
                                )
                            else:
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindowValues,
                                        ("EnemyInput", []),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindowValues,
                                        ("AllyInput", []),
                                    )
                                )
                        case deimosgui.GUICommandType.XYZSync:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            await xyz_sync_hotkey()
                        case deimosgui.GUICommandType.XPress:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            await x_press_hotkey()
                        case deimosgui.GUICommandType.FriendTeleport:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            await friend_teleport_sync_hotkey()
                        case deimosgui.GUICommandType.ToggleDialogueSideQuests:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            await toggle_dialogue_side_quests_hotkey()
                        case deimosgui.GUICommandType.RebindHotkey:
                            action_id, new_key, new_mods = com.data
                            # Remove old binding from listener if active
                            old_binding = _active_bindings.get(action_id)
                            if old_binding:
                                old_mods = ModifierKeys.NOREPEAT
                                for m in old_binding.get("modifiers", []):
                                    old_mods |= ModifierKeys[m]
                                try:
                                    await listener.remove_hotkey(
                                        Keycode[old_binding["key"]], modifiers=old_mods
                                    )
                                except Exception:
                                    pass
                                del _active_bindings[action_id]
                            # Register new binding
                            if new_key:
                                callback = (
                                    _kill_tool_callback
                                    if action_id == "kill_tool"
                                    else _make_hotkey_callback(action_id)
                                )
                                if (
                                    hotkey_status and action_id not in unavailable_actions
                                ) or action_id == "kill_tool":
                                    mods = ModifierKeys.NOREPEAT
                                    for m in new_mods:
                                        mods |= ModifierKeys[m]
                                    try:
                                        await listener.add_hotkey(
                                            Keycode[new_key], callback, modifiers=mods
                                        )
                                        _active_bindings[action_id] = {
                                            "key": new_key,
                                            "modifiers": new_mods,
                                        }
                                    except Exception as e:
                                        logger.debug(
                                            f"Failed to register rebound hotkey for {action_id}: {e}"
                                        )
                            else:
                                pass  # settings already cleared by GUI side
                            logger.debug(
                                f"Hotkey rebound: {action_id} -> {new_key} {new_mods}"
                            )
                        case deimosgui.GUICommandType.AnchorCam:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                if await in_freecam(client):
                                    await toggle_freecam_hotkey()
                                camera = await elastic_camera(client)
                                entity = await find_target_entity(client, com.data)
                                if entity and pirate_mode():
                                    logger.debug(f"Anchoring camera to entity {entity.name}")
                                    await camera.write_target(entity.address)
                                elif entity:
                                    logger.debug(
                                        f"Anchoring camera to entity {await entity.object_name()}"
                                    )
                                    await camera.write_attached_client_object(entity)
                        # case deimosgui.GUICommandType.SetPetWorld:
                        # 	if (com.data[1] is None):
                        # 		logger.debug('Invalid pet world selected!')
                        # 	else:
                        # 		logger.debug(f'Setting Auto Pet World to {com.data[1]}')
                        # 		assign_pet_level(com.data[1])
                        case deimosgui.GUICommandType.SetCamPosition:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                if not await in_freecam(client):
                                    await toggle_freecam_hotkey()
                                camera = await selected_camera(client)
                                camera_pos: XYZ = await camera.position()
                                (
                                    camera_pitch,
                                    camera_roll,
                                    camera_yaw,
                                ) = await camera.orientation()
                                x_input = param_input(com.data["X"], camera_pos.x)
                                y_input = param_input(com.data["Y"], camera_pos.y)
                                z_input = param_input(com.data["Z"], camera_pos.z)
                                yaw_input = param_input(com.data["Yaw"], camera_yaw)
                                roll_input = param_input(com.data["Roll"], camera_roll)
                                pitch_input = param_input(
                                    com.data["Pitch"], camera_pitch
                                )
                                input_pos = XYZ(x_input, y_input, z_input)
                                logger.debug(
                                    f"Teleporting Camera to {input_pos}, yaw={yaw_input}, roll={roll_input}, pitch={pitch_input}"
                                )
                                await camera.write_position(input_pos)
                                await camera.update_orientation(
                                    Orient(pitch_input, roll_input, yaw_input)
                                )
                        case deimosgui.GUICommandType.SetCamDistance:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                camera = await elastic_camera(client)
                                current_zoom = await camera.distance()
                                if pirate_mode():
                                    current_min = await camera.min_distance()
                                    current_max = await camera.max_distance()
                                    distance_input = param_input(
                                        com.data["Distance"], current_zoom
                                    )
                                    min_input = param_input(com.data["Min"], current_min)
                                    max_input = param_input(com.data["Max"], current_max)
                                    logger.debug(
                                        f"Setting camera distance to {distance_input}, min={min_input}, max={max_input}"
                                    )
                                    if com.data["Distance"]:
                                        await camera.write_distance_target(distance_input)
                                        await camera.write_distance(distance_input)
                                    if com.data["Min"]:
                                        await camera.write_min_distance(min_input)
                                    if com.data["Max"]:
                                        await camera.write_max_distance(max_input)
                                else:
                                    current_min, current_max = await camera.distance_bounds()
                                    try:
                                        distance_input = (
                                            param_input(com.data["Distance"], current_zoom)
                                            if com.data["Distance"] else None
                                        )
                                        min_input = (
                                            param_input(com.data["Min"], current_min)
                                            if com.data["Min"] else None
                                        )
                                        max_input = (
                                            param_input(com.data["Max"], current_max)
                                            if com.data["Max"] else None
                                        )
                                        await camera.set_distances(
                                            distance=distance_input, minimum=min_input,
                                            maximum=max_input, limit_wheel=True
                                        )
                                    except ValueError as error:
                                        logger.warning(f"Invalid camera distance settings: {error}")
                                    except Exception as error:
                                        logger.opt(exception=error).warning("Could not apply camera distance settings")
                        case deimosgui.GUICommandType.PopulateCamera:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                camera = await selected_camera(client)
                                camera_pos = await camera.position()
                                (
                                    camera_pitch,
                                    camera_roll,
                                    camera_yaw,
                                ) = await camera.orientation()
                                elastic = await elastic_camera(client)
                                current_zoom = await elastic.distance()
                                if pirate_mode():
                                    current_min = await elastic.min_distance()
                                    current_max = await elastic.max_distance()
                                else:
                                    current_min, current_max = await elastic.distance_bounds()
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamXInput", f"{camera_pos.x:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamYInput", f"{camera_pos.y:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamZInput", f"{camera_pos.z:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamYawInput", f"{camera_yaw:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamRollInput", f"{camera_roll:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamPitchInput", f"{camera_pitch:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamEntityInput", "Player Object"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamDistanceInput", f"{current_zoom:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamMinInput", f"{current_min:.2f}"),
                                    )
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamMaxInput", f"{current_max:.2f}"),
                                    )
                                )
                                logger.debug(
                                    "Populated camera fields with current values."
                                )
                        case deimosgui.GUICommandType.PopulatePlayerGID:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if client := target_client():
                                gid = await (
                                    client.global_id() if pirate_mode()
                                    else client.game_client.player_gid()
                                )
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("CamEntityGIDInput", str(gid)),
                                    )
                                )
                        case deimosgui.GUICommandType.GoToZone:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if foreground_client:
                                clients = [foreground_client]
                                if com.data[0]:
                                    for c in background_clients:
                                        clients.append(c)
                                zoneChanged = await toZoneDisplayName(
                                    clients, com.data[1]
                                )
                                if zoneChanged == 0:
                                    logger.debug(
                                        "Reached destination zone: "
                                        + await foreground_client.zone_name()
                                    )
                                else:
                                    logger.error(
                                        "Failed to go to zone.  It may be spelled incorrectly, or may not be supported."
                                    )
                        case deimosgui.GUICommandType.GoToWorld:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if foreground_client:
                                clients = [foreground_client]
                                if com.data[0]:
                                    for c in background_clients:
                                        clients.append(c)
                                await to_world(clients, com.data[1])
                        case deimosgui.GUICommandType.GoToBazaar:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if foreground_client:
                                clients = [foreground_client]
                                if com.data:
                                    for c in background_clients:
                                        clients.append(c)
                                zoneChanged = await toZone(
                                    clients,
                                    "WizardCity/WC_Streets/Interiors/WC_OldeTown_AuctionHouse",
                                )
                                if zoneChanged == 0:
                                    logger.debug(
                                        "Reached destination zone: "
                                        + await foreground_client.zone_name()
                                    )
                                else:
                                    logger.error(
                                        "Failed to go to zone.  It may be spelled incorrectly, or may not be supported."
                                    )
                        case deimosgui.GUICommandType.RefillPotions:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            if foreground_client:
                                clients = [foreground_client]
                                if com.data:
                                    for c in background_clients:
                                        clients.append(c)
                                await asyncio.gather(
                                    *[
                                        auto_potions_force_buy(client, True)
                                        for client in clients
                                    ]
                                )
                        case deimosgui.GUICommandType.ExecuteFlythrough:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue

                            async def _flythrough(client, commands):
                                try:
                                    await enter_freecam(client)
                                    await execute_flythrough(
                                        await selected_camera(client), commands
                                    )
                                    await leave_freecam(client)
                                finally:
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.UpdateWindow,
                                            ("FlythroughStatus", "Disabled"),
                                        )
                                    )

                            if client := target_client():
                                flythrough_client = client
                                flythrough_task = asyncio.create_task(_flythrough(client, com.data))
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("FlythroughStatus", "Enabled"),
                                    )
                                )
                        case deimosgui.GUICommandType.KillFlythrough:
                            if flythrough_task is not None and not flythrough_task.done():
                                flythrough_task.cancel()
                                await asyncio.gather(flythrough_task, return_exceptions=True)
                                await leave_freecam(flythrough_client)
                            flythrough_task = None
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow,
                                    ("FlythroughStatus", "Disabled"),
                                )
                            )
                        case deimosgui.GUICommandType.HighlightEntity:
                            if highlight_task and not highlight_task.done():
                                highlight_task.cancel()
                            if (client := target_client()) and com.data:
                                highlight_task = asyncio.create_task(
                                    _highlight_entity_loop(client, com.data)
                                )

                        case deimosgui.GUICommandType.HighlightUIWindow:
                            if highlight_task and not highlight_task.done():
                                highlight_task.cancel()
                            if (client := target_client()) and com.data:
                                highlight_task = asyncio.create_task(
                                    _highlight_ui_window_loop(client, com.data)
                                )

                        case deimosgui.GUICommandType.ClearHighlight:
                            if highlight_task and not highlight_task.done():
                                highlight_task.cancel()
                                highlight_task = None
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateHighlightBox, None
                                )
                            )

                        case deimosgui.GUICommandType.StartEntityStream:
                            if entity_stream_task and not entity_stream_task.done():
                                entity_stream_task.cancel()
                            if client := target_client():
                                entity_stream_task = asyncio.create_task(
                                    _entity_stream_loop(client)
                                )

                        case deimosgui.GUICommandType.StopEntityStream:
                            if entity_stream_task and not entity_stream_task.done():
                                entity_stream_task.cancel()
                                entity_stream_task = None

                        case deimosgui.GUICommandType.ExecuteBot:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            command_data: str = com.data
                            expert_mode = command_data.startswith(
                                "###deimos_expertmode"
                            )

                            async def run_bot():
                                logger.debug("Started Bot")
                                if expert_mode:
                                    while True:
                                        v = vm.VM(walker.clients)
                                        try:
                                            v.load_from_text(command_data)
                                            v.running = True
                                            while v.running:
                                                await v.step()
                                        except Exception as e:
                                            logger.exception(e)
                                        v.running = False
                                        if v.killed:
                                            break
                                        await asyncio.sleep(1)
                                else:
                                    split_commands = command_data.splitlines()
                                    web_commands_strs = ["webpage", "pull", "embed"]
                                    new_commands = []
                                    for command_str in split_commands:
                                        command_tokens = tokenize(command_str)
                                        if (
                                            command_tokens
                                            and command_tokens[0].lower
                                            in web_commands_strs
                                        ):
                                            web_commands = read_webpage(
                                                command_tokens[1]
                                            )
                                            new_commands.extend(web_commands)
                                        else:
                                            new_commands.append(command_str)
                                    while True:
                                        for command_str in new_commands:
                                            await parse_command(
                                                walker.clients, command_str
                                            )
                                        await asyncio.sleep(1)

                            _replace_bot_task(run_bot)
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateWindow,
                                    ("BotStatus", "Enabled"),
                                )
                            )
                        case deimosgui.GUICommandType.KillBot:
                            if not walker.clients:
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            _cancel_bot_task()
                        case deimosgui.GUICommandType.SearchBots:
                            if not walker.clients or not foreground_client:
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.BotSearchResults,
                                        {"error": "no_clients"},
                                    )
                                )
                                continue
                            search_client = foreground_client

                            async def _search_bots():
                                try:
                                    current_zone = await search_client.zone_name()
                                except Exception:
                                    current_zone = None
                                if not current_zone:
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.BotSearchResults,
                                            {"error": "no_zone"},
                                        )
                                    )
                                    return
                                client_count = len(walker.clients)
                                search_count = client_count
                                try:
                                    found_bots = await asyncio.to_thread(
                                        bot_registry.search_compatible_bots,
                                        current_zone,
                                        search_count,
                                    )
                                except Exception as e:
                                    logger.error(f"Bot registry search failed: {e}")
                                    gui_send_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.BotSearchResults,
                                            {"error": "network"},
                                        )
                                    )
                                    return
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.BotSearchResults,
                                        {
                                            "zone": current_zone,
                                            "client_count": client_count,
                                            "bots": found_bots,
                                        },
                                    )
                                )

                            asyncio.create_task(_search_bots())
                        case deimosgui.GUICommandType.ImportSearchedBot:
                            bot_path, run_after_import = com.data

                            async def _import_searched_bot(path: str, run: bool):
                                try:
                                    bot_text = await asyncio.to_thread(
                                        bot_registry.fetch_bot_text, path
                                    )
                                except Exception as e:
                                    logger.error(f"Failed to download bot {path}: {e}")
                                    return
                                gui_send_queue.put(
                                    deimosgui.GUICommand(
                                        deimosgui.GUICommandType.UpdateWindow,
                                        ("bot_creator", bot_text),
                                    )
                                )
                                if run:
                                    # Reuse the existing bot runner by re-enqueueing as a normal ExecuteBot command
                                    recv_queue.put(
                                        deimosgui.GUICommand(
                                            deimosgui.GUICommandType.ExecuteBot,
                                            bot_text,
                                        )
                                    )

                            asyncio.create_task(
                                _import_searched_bot(bot_path, run_after_import)
                            )
                        case deimosgui.GUICommandType.PrepareBotPublish:
                            # Best-effort: supply the current zone and Discord username to
                            # prefill the publish form. Publishing must still work with no
                            # client hooked / Discord closed, so this never errors.
                            publish_zone = ""
                            if foreground_client:
                                try:
                                    publish_zone = (
                                        await foreground_client.zone_name() or ""
                                    )
                                except Exception:
                                    publish_zone = ""
                            # Blocking named-pipe I/O — keep it off the event loop.
                            discord_username = (
                                await asyncio.to_thread(discsdk.get_discord_username)
                                or ""
                            )
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.BotPublishContext,
                                    {
                                        "zone": publish_zone,
                                        "discord_username": discord_username,
                                    },
                                )
                            )
                        case deimosgui.GUICommandType.SetPlaystyles:
                            await set_playstyle(str(com.data))
                            continue
                        case deimosgui.GUICommandType.SetScale:
                            if not selected_clients():
                                logger.info(
                                    "This GUI option requires hooks to be active, skipping."
                                )
                                continue
                            desired_scale = param_input(com.data, 1.0)
                            logger.debug(f"Set Scale to {desired_scale}")
                            await asyncio.gather(
                                *[
                                    (client if pirate_mode() else client.body).write_scale(desired_scale)
                                    for client in selected_clients()
                                ]
                            )

                        case deimosgui.GUICommandType.LoadAccounts:
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateAccountList,
                                    build_account_list_payload(),
                                )
                            )

                        case deimosgui.GUICommandType.SaveAccount:
                            nickname, steam, creds = com.data
                            try:
                                if creds is None:
                                    # Windows: the OS CredUI dialog collects them.
                                    await asyncio.to_thread(
                                        wizlaunch.prompt_save_account, nickname
                                    )
                                else:
                                    username, password = creds
                                    await asyncio.to_thread(
                                        wizlaunch.save_account, nickname, username, password
                                    )
                                # Persist the per-account Steam-mode choice so the
                                # entry is fully configured (and validates clean).
                                wizlaunch.set_account_steam(nickname, bool(steam))
                                logger.info(f"Account '{nickname}' saved.")
                            except RuntimeError as e:
                                logger.info(f"Account save cancelled or failed: {e}")
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateAccountList,
                                    build_account_list_payload(),
                                )
                            )

                        case deimosgui.GUICommandType.UpdateAccount:
                            nickname, steam = com.data
                            wizlaunch.set_account_steam(nickname, bool(steam))
                            logger.info(f"Account '{nickname}' updated.")
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateAccountList,
                                    build_account_list_payload(),
                                )
                            )

                        case deimosgui.GUICommandType.DeleteAccount:
                            wizlaunch.delete_account(com.data)
                            logger.info(f"Account '{com.data}' removed.")
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.UpdateAccountList,
                                    build_account_list_payload(),
                                )
                            )

                        case deimosgui.GUICommandType.LaunchInstance:
                            nicknames, game_path = com.data
                            if not game_path:
                                game_path = str(utils.get_wiz_install())
                            game_path = str(configure_game_install(game_path))
                            utils.override_wiz_install_location(game_path)
                            already_managed = _build_hooked_clients_info()["active_accounts"]
                            nicknames = [
                                n for n in nicknames if n not in already_managed
                            ]
                            if not nicknames:
                                logger.info(
                                    "All selected accounts are already launched and hooked."
                                )
                            else:
                                logger.info(
                                    f"Launching {len(nicknames)} instance(s)..."
                                )
                            verify = bool(settings.get_setting("verify_patch_files"))
                            # Show a client-manager placeholder per launching account
                            # immediately, so the user sees a spinner the moment they click.
                            if nicknames:
                                for n in nicknames:
                                    launching_status[n] = "verifying" if verify else "launching"
                                    launching_games[n] = game_mode.WIZARD
                                _send_hooked_clients_update()
                            # Clear any released handles so newly launched clients get auto-hooked
                            released_handles.clear()
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.ClearLaunchCheckboxes
                                )
                            )
                            # Optionally verify/patch game files before spawning the client.
                            # Opt-in ("verify_patch_files"); a failure only warns — we still launch.
                            if nicknames and verify:
                                await verify_game_files(nicknames, game_path, game_mode.WIZARD)
                            # Spawn+login stage.
                            if nicknames:
                                for n in nicknames:
                                    if n in launching_status:
                                        launching_status[n] = "launching"
                                _send_hooked_clients_update()
                            results = {}
                            _t_launch = time.time()
                            logger.info(
                                f"launch_instances (wizlaunch v{getattr(wizlaunch, '__version__', '?')}): "
                                f"{len(nicknames)} client(s)..."
                            )
                            try:
                                results = await asyncio.to_thread(
                                    wizlaunch.launch_instances, nicknames, game_path
                                )
                                for nickname, handle in results.items():
                                    launched_account_map[handle] = nickname
                                    logger.info(f"Launched and logged in '{nickname}'.")
                                logger.info(
                                    f"launch_instances returned {len(results)}/{len(nicknames)} "
                                    f"in {time.time() - _t_launch:.1f}s"
                                )
                            except Exception as e:
                                logger.error(f"Error launching instances: {e}")
                            finally:
                                # Launched accounts keep their "launching" placeholder until
                                # their client hooks (auto-cleared in _build_hooked_clients_info).
                                # Drop placeholders for any that never got a handle so they don't
                                # linger as a stuck spinner.
                                launched = set(results)
                                for n in nicknames:
                                    if n not in launched:
                                        launching_status.pop(n, None)
                                if nicknames:
                                    _send_hooked_clients_update()

                        case deimosgui.GUICommandType.LaunchPirateInstance:
                            nicknames, pirate_path = com.data
                            install = find_pirate_install(pirate_path or None)
                            if install is None:
                                logger.error(
                                    "Pirate101 install not found; set its path in the Launcher settings."
                                )
                                continue
                            pirate_path = str(configure_pirate_game(install))
                            already_managed = _build_hooked_clients_info()["active_accounts"]
                            nicknames = [n for n in nicknames if n not in already_managed]
                            if not nicknames:
                                logger.info(
                                    "All selected accounts are already launched and hooked."
                                )
                                continue
                            logger.info(f"Launching {len(nicknames)} Pirate101 instance(s)...")
                            verify = bool(settings.get_setting("verify_patch_files"))
                            for n in nicknames:
                                launching_status[n] = "verifying" if verify else "launching"
                                launching_games[n] = game_mode.PIRATE
                            released_handles.clear()
                            _send_hooked_clients_update()
                            gui_send_queue.put(
                                deimosgui.GUICommand(
                                    deimosgui.GUICommandType.ClearLaunchCheckboxes
                                )
                            )
                            if verify:
                                await verify_game_files(nicknames, pirate_path, game_mode.PIRATE)
                                for n in nicknames:
                                    if n in launching_status:
                                        launching_status[n] = "launching"
                                _send_hooked_clients_update()
                            prepare_pirate_freecam(install)
                            results = {}
                            _t_launch = time.time()
                            try:
                                results = await asyncio.to_thread(
                                    wizlaunch.launch_instances,
                                    nicknames,
                                    pirate_path,
                                    game=PIRATE_GAME_ID,
                                )
                                for nickname, handle in results.items():
                                    launched_account_map[handle] = nickname
                                    logger.info(f"Launched Pirate101 client for '{nickname}'.")
                                logger.info(
                                    f"launch_instances (pirate101) returned {len(results)}/{len(nicknames)} "
                                    f"in {time.time() - _t_launch:.1f}s"
                                )
                            except Exception as e:
                                logger.error(f"Error launching Pirate101 instances: {e}")
                            finally:
                                for n in nicknames:
                                    if n not in results:
                                        launching_status.pop(n, None)
                                _send_hooked_clients_update()

                        case deimosgui.GUICommandType.ReorderAccounts:
                            wizlaunch.reorder_accounts(com.data)

                        case deimosgui.GUICommandType.ReorderClients:
                            handles = com.data
                            clients = pirate_clients if pirate_mode() else walker.clients
                            client_map = {c.window_handle: c for c in clients}
                            new_order = [
                                client_map[h] for h in handles if h in client_map
                            ]
                            remaining = [
                                c
                                for c in clients
                                if c.window_handle not in set(handles)
                            ]
                            clients[:] = new_order + remaining
                            for i, c in enumerate(clients):
                                c.title = f"p{i + 1}"
                            _send_hooked_clients_update()

                        case deimosgui.GUICommandType.UnhookClient:
                            handle = com.data
                            pc = next((c for c in pirate_clients if c.window_handle == handle), None)
                            if pc is not None:
                                await _release_pirate_client(pc, release=True)
                                logger.info(f"Unhooked Pirate101 client (handle {handle}).")
                                _send_hooked_clients_update()
                                continue
                            for c in walker.clients[:]:
                                if c.window_handle == handle:
                                    # Stop managing the handle BEFORE tearing down so
                                    # the resizing tick loop can't re-arm hooks during
                                    # the teardown/close awaits.
                                    released_handles.add(handle)
                                    if c.window_handle in walker._managed_handles:
                                        walker._managed_handles.remove(c.window_handle)
                                    walker.clients.remove(c)
                                    # Restore the in-process resolution/resize asm
                                    # hooks while the client is still alive — close()
                                    # rewrites the hook codecave, so leaving these
                                    # jumps patched into the game = dangling jump =
                                    # crash. Must happen before c.close().
                                    try:
                                        await client_resizing_manager.teardown_client(handle, c)
                                    except Exception as e:
                                        logger.opt(exception=e).debug(
                                            f"resize teardown failed for {handle}"
                                        )
                                    try:
                                        c.title = "Wizard101"
                                        await c.close()
                                    except Exception:
                                        pass
                                    logger.info(f"Unhooked client (handle {handle}).")
                                    break
                            _send_hooked_clients_update()
                            if walker.clients:
                                _restart_always_on_tasks()
                                _restart_active_toggle_tasks()

                        case deimosgui.GUICommandType.HookClient:
                            handle = com.data
                            # Remove from released set so it can be managed
                            released_handles.discard(handle)
                            if handle in _pirate_handle_set():
                                await _hook_pirate_client_manually(handle)
                                continue
                            # Check handle is still valid and not already managed
                            if handle in walker._managed_handles:
                                logger.debug(
                                    f"Handle {handle} already managed, skipping."
                                )
                                _send_hooked_clients_update()
                                continue
                            all_handles = get_all_wizard_handles()
                            if handle not in all_handles:
                                logger.error(f"Handle {handle} no longer exists.")
                                _send_hooked_clients_update()
                                continue
                            # Create client, assign title, hook, init
                            try:
                                nc = walker.client_cls(handle)
                            except Exception as e:
                                logger.error(f"Cannot open client (handle {handle}): {e}")
                                _send_hooked_clients_update()
                                continue
                            walker._managed_handles.append(handle)
                            walker.clients.append(nc)
                            nc.title = _next_client_title(walker.clients)
                            _hooking_in_progress.add(handle)
                            _send_hooked_clients_update()
                            try:
                                await nc.activate_hooks()
                                await _init_client_attrs(nc)
                                logger.info(
                                    f"Manually hooked client '{nc.title}' (handle {handle})."
                                )
                            except wizwalker.errors.HookAlreadyActivated:
                                await _init_client_attrs(nc)
                                logger.info(
                                    f"Manually hooked client '{nc.title}' (handle {handle}, already hooked)."
                                )
                            except Exception as e:
                                logger.error(
                                    f"Failed to hook client (handle {handle}): {e}"
                                )
                                walker._managed_handles.remove(handle)
                                walker.clients.remove(nc)
                                _hooking_in_progress.discard(handle)
                                _send_hooked_clients_update()
                                continue
                            _hooking_in_progress.discard(handle)
                            _send_hooked_clients_update()
                            _restart_always_on_tasks()
                            _restart_active_toggle_tasks()

                        case deimosgui.GUICommandType.KillClient:
                            handle = com.data
                            pc = next((c for c in pirate_clients if c.window_handle == handle), None)
                            if pc is not None:
                                await _release_pirate_client(pc, release=False)
                                launched_account_map.pop(handle, None)
                                _kill_process_by_handle(handle)
                                released_handles.discard(handle)
                                logger.info(f"Killed Pirate101 client (handle {handle}).")
                                _send_hooked_clients_update()
                                continue
                            # If handle belongs to a hooked client, unhook first
                            for c in walker.clients[:]:
                                if c.window_handle == handle:
                                    if c.window_handle in walker._managed_handles:
                                        walker._managed_handles.remove(c.window_handle)
                                    walker.clients.remove(c)
                                    # Restore resolution/resize asm hooks before
                                    # close() clears the codecave (dangling jump =
                                    # crash, even briefly before the process dies).
                                    try:
                                        await client_resizing_manager.teardown_client(handle, c)
                                    except Exception as e:
                                        logger.opt(exception=e).debug(
                                            f"resize teardown failed for {handle}"
                                        )
                                    try:
                                        c.title = "Wizard101"
                                        await c.close()
                                    except Exception:
                                        pass
                                    launched_account_map.pop(handle, None)
                                    break
                            # Terminate the OS process
                            _kill_process_by_handle(handle)
                            released_handles.discard(handle)
                            logger.info(f"Killed client (handle {handle}).")
                            _send_hooked_clients_update()
                            if walker.clients:
                                _restart_always_on_tasks()
                                _restart_active_toggle_tasks()

                        case deimosgui.GUICommandType.RelaunchClient:
                            handle, nickname = com.data
                            pc = next((c for c in pirate_clients if c.window_handle == handle), None)
                            if pc is not None:
                                await _release_pirate_client(pc, release=False)
                                launched_account_map.pop(handle, None)
                                _kill_process_by_handle(handle)
                                released_handles.discard(handle)
                                logger.info(
                                    f"Killed Pirate101 client for relaunch (handle {handle}, account '{nickname}')."
                                )
                                _send_hooked_clients_update()
                                try:
                                    install = find_pirate_install(
                                        settings.get_setting("pirate_game_path")
                                    )
                                    if install is None:
                                        raise RuntimeError("Pirate101 install not found")
                                    pirate_path = str(configure_pirate_game(install))
                                    prepare_pirate_freecam(install)
                                    await asyncio.sleep(1)
                                    new_handle = await asyncio.to_thread(
                                        wizlaunch.launch_instance, nickname, pirate_path, game=PIRATE_GAME_ID
                                    )
                                    launched_account_map[new_handle] = nickname
                                    logger.info(f"Relaunched Pirate101 client for '{nickname}'.")
                                    _send_hooked_clients_update()
                                except Exception as e:
                                    logger.error(f"Error relaunching Pirate101 '{nickname}': {e}")
                                continue
                            # Unhook the hooked client
                            for c in walker.clients[:]:
                                if c.window_handle == handle:
                                    if c.window_handle in walker._managed_handles:
                                        walker._managed_handles.remove(c.window_handle)
                                    walker.clients.remove(c)
                                    # Restore resolution/resize asm hooks before
                                    # close() clears the codecave (dangling jump =
                                    # crash, even briefly before the process dies).
                                    try:
                                        await client_resizing_manager.teardown_client(handle, c)
                                    except Exception as e:
                                        logger.opt(exception=e).debug(
                                            f"resize teardown failed for {handle}"
                                        )
                                    try:
                                        c.title = "Wizard101"
                                        await c.close()
                                    except Exception:
                                        pass
                                    launched_account_map.pop(handle, None)
                                    break
                            # Kill the process
                            _kill_process_by_handle(handle)
                            released_handles.discard(handle)
                            logger.info(
                                f"Killed client for relaunch (handle {handle}, account '{nickname}')."
                            )
                            _send_hooked_clients_update()
                            # Relaunch via wizlaunch (credentials stay in Rust)
                            try:
                                game_path = str(configure_game_install(utils.get_wiz_install()))
                                await asyncio.sleep(1)
                                new_handle = await asyncio.to_thread(
                                    wizlaunch.launch_instance, nickname, game_path
                                )
                                launched_account_map[new_handle] = nickname
                                logger.info(f"Relaunched and logged in '{nickname}'.")
                                _send_hooked_clients_update()
                            except Exception as e:
                                logger.error(f"Error relaunching '{nickname}': {e}")
                            if walker.clients:
                                _restart_always_on_tasks()
                                _restart_active_toggle_tasks()

                        case deimosgui.GUICommandType.UpdateSettings:
                            global \
                                speed_multiplier, \
                                combat_speedup, \
                                use_wounded_companions, \
                                pick_companions, \
                                pick_powers, \
                                use_potions, \
                                rpc_status, \
                                drop_status, \
                                anti_afk_status
                            global \
                                buy_potions, \
                                use_team_up, \
                                client_to_follow, \
                                client_to_boost
                            global \
                                questing_friend_tp, \
                                gear_switching_in_solo_zones, \
                                hitter_client
                            global ignore_pet_level_up, only_play_dance_game
                            global \
                                kill_minions_first, \
                                automatic_team_based_combat, \
                                discard_duplicate_cards
                            global check_for_updates, auto_install_updates
                            global chained_teleport
                            global auto_puzzle_status
                            settings_dict = com.data
                            for key, value in settings_dict.items():
                                match key:
                                    case "speed_multiplier":
                                        speed_multiplier = value
                                    case "combat_speedup":
                                        combat_speedup = value
                                    case "use_wounded_companions":
                                        use_wounded_companions = value
                                    case "pick_companions":
                                        pick_companions = value
                                    case "pick_powers":
                                        pick_powers = value
                                    case "use_potions":
                                        use_potions = value
                                    case "rich_presence":
                                        rpc_status = value
                                    case "drop_logging":
                                        drop_status = value
                                    case "use_anti_afk":
                                        anti_afk_status = value
                                    case "buy_potions":
                                        buy_potions = value
                                    case "use_team_up":
                                        use_team_up = value
                                    case "client_to_follow":
                                        client_to_follow = value
                                    case "client_to_boost":
                                        client_to_boost = value
                                    case "friend_teleport":
                                        questing_friend_tp = value
                                    case "gear_switching_in_solo_zones":
                                        gear_switching_in_solo_zones = value
                                    case "hitter_client":
                                        hitter_client = value
                                    case "ignore_pet_level_up":
                                        ignore_pet_level_up = value
                                    case "only_play_dance_game":
                                        only_play_dance_game = value
                                    case "kill_minions_first":
                                        kill_minions_first = value
                                    case "automatic_team_based_combat":
                                        automatic_team_based_combat = value
                                    case "discard_duplicate_cards":
                                        discard_duplicate_cards = value
                                    case "check_for_updates":
                                        check_for_updates = value
                                    case "auto_install_updates":
                                        auto_install_updates = value
                                    case "client_resizing":
                                        client_resizing = value
                                    case "faster_loading_screens":
                                        faster_loading_screens = value
                                        for c in list(walker.clients) + [pc for pc in pirate_clients if pc.hooked]:
                                            await _apply_faster_loading_screens(c)
                                    case "chained_teleport":
                                        chained_teleport = value
                                        for c in walker.clients:
                                            try:
                                                await _apply_chained_teleport(c)
                                            except Exception as e:
                                                logger.debug(f"Failed to apply chained teleport setting: {e}")
                                    case "auto_puzzle":
                                        auto_puzzle_status = value
                                        for c in walker.clients:
                                            await _apply_auto_puzzle(c)
                            logger.debug(
                                f"Settings updated: {list(settings_dict.keys())}"
                            )

            except queue.Empty:
                pass
            except deimosgui.ToolClosedException:
                # The user asked to close while clients are attached. This is the
                # graceful-shutdown signal, NOT a crashed handler — let it propagate
                # out of handle_gui so the main loop runs tool_finish() (unhooks every
                # client and restores each patched site) before the process exits.
                # Swallowing it here is what left the GUI running with clients hooked.
                raise
            except Exception as _cmd_err:
                # Containment: a command/hotkey handler raised. Log it and keep the
                # command loop alive. Letting it escape kills handle_gui, which
                # silently freezes the whole GUI (every later click ignored). A single
                # unsupported feature (e.g. freecam needing remote thread exec on Linux)
                # must never brick the app.
                _ct = getattr(locals().get("com"), "com_type", "?")
                logger.opt(exception=_cmd_err).error(f"Command handler for {_ct} crashed (continuing)")

            if walker.clients:
                gui_send_queue.put(
                    deimosgui.GUICommand(
                        deimosgui.GUICommandType.UpdateWindow,
                        ("Auto PetStatus", bool_to_string(auto_pet_status)),
                    )
                )

            await asyncio.sleep(0.1)

        else:
            while True:
                await asyncio.sleep(1)

    async def potion_usage_loop():
        # Auto potion usage on a per client basis.
        async def async_potion(client: Client):
            if use_potions:
                while True:
                    await asyncio.sleep(1)
                    if (
                        auto_potion_status
                        and await is_free(client)
                        and not any(
                            [
                                freecam_status,
                                client.sigil_status,
                                client.questing_status,
                            ]
                        )
                    ):
                        await auto_potions(client, buy=False)

        await asyncio.gather(*[async_potion(p) for p in walker.clients])

    async def rpc_loop():
        if not rpc_status:
            return

        async def _close_rpc(rpc):
            """Close RPC and its underlying transport to avoid ResourceWarning."""
            try:
                if hasattr(rpc, "sock_writer") and rpc.sock_writer:
                    rpc.sock_writer.close()
                    await rpc.sock_writer.wait_closed()
            except Exception:
                pass
            try:
                await rpc.close()
            except Exception:
                pass

        async def pirate_place(zone_name):
            """How to call a zone: its world, then its own name if that adds anything."""
            nonlocal pirate_zones
            if pirate_zones is None:
                install = find_pirate_install(settings.get_setting("pirate_game_path"))
                if install is None:
                    return zone_name.split("/")[0]
                pirate_zones = ZoneNames(install)
            world = await asyncio.to_thread(pirate_zones.world, zone_name)
            zone = await asyncio.to_thread(pirate_zones.zone, zone_name)
            return f"{world} - {zone}" if zone and zone != world else world

        async def wizard_place(zone_name):
            if zone_name:
                zone_list = zone_name.split("/")
                if len(zone_list):
                    status_str = zone_list[0]
                else:
                    status_str = zone_name

                # parse zone name and make it more visually appealing
                if len(zone_list) > 1:
                    if "Housing_" in zone_name:
                        status_str = status_str.replace("Housing_", "")
                        end_zone_list = zone_list[-1].split("_")
                        end_zone = f" - {end_zone_list[-1]}"

                    elif "Housing" in zone_name:
                        end_zone_list = zone_list[-1].split("_")

                        if "School" in zone_list:
                            status_str = end_zone_list[0] + "House"

                        else:
                            status_str = zone_list[1]

                        end_zone = f" - {end_zone_list[-1]}"

                    else:
                        end_zone = None

                    if not end_zone:
                        area_list: list[str] = zone_list[-1].split("_")
                        del area_list[0]

                        for a in area_list.copy():
                            if any([s.isdigit() for s in a]):
                                area_list.remove(a)

                        seperator = " "
                        area = seperator.join(area_list)
                        zone_word_list = re.findall("[A-Z][^A-Z]*", area)
                        if zone_word_list:
                            end_zone = f" - {seperator.join(zone_word_list)}"

                        else:
                            end_zone = ""

            else:
                end_zone = ""

            status_str = status_str.replace("DragonSpire", "Dragonspyre")
            status_list = status_str.split("_")
            if len(status_list[0]) <= 3:
                del status_list[0]

            seperator = " "
            status_str = seperator.join(status_list)

            status_list = re.findall("[A-Z][^A-Z]*", status_str)
            status_str = seperator.join(status_list)

            if "ext" in end_zone.lower():
                end_zone = " - Outside"

            elif "int" in end_zone.lower():
                end_zone = " - Inside"

            # Prefer the canonical zone name straight from the game files (e.g.
            # "Azteca/AZ_Z00_Zocalo" -> "The Zocalo"); the heuristic above is the fallback
            # for zones with no resolvable name. Cached after the first lookup, and run in
            # a thread so the one-time resolver warm-up can't stall the RPC loop.
            if zone_name:
                try:
                    _zone_display = await asyncio.to_thread(
                        get_zone_display_name, zone_name
                    )
                except Exception:
                    _zone_display = None
                if _zone_display:
                    _world_seg = zone_name.split("/")[0]
                    if "_" in _world_seg:
                        # Instanced zones (Housing_*, dungeon codes like DD_*/G14_*) have
                        # internal-code prefixes, and the zone's own name is already
                        # complete — show it alone, e.g. "In Everafter Village".
                        status_str = _zone_display
                        end_zone = ""
                    else:
                        # Real world: canonical name from WorldNames.lang, e.g.
                        # "In Wizard City - The Commons".
                        try:
                            _world = await asyncio.to_thread(
                                get_world_display_name, _world_seg
                            )
                        except Exception:
                            _world = _world_seg
                        status_str = _world or _world_seg
                        end_zone = f" - {_zone_display}"

            return f"{status_str}{end_zone}"

        rpc = None
        pirate_zones = None
        place = ""
        client = None
        shown_game = None
        while True:
            await asyncio.sleep(1)

            # The focused client of either game, else the last one shown, else the
            # first of the game Deimos is set to
            pirates = [c for c in pirate_clients if c.hooked]
            clients = selected_clients() + pirates + walker.clients
            foreground = get_foreground_window()
            focused = next((c for c in clients if c.window_handle == foreground), None)
            client = focused or (client if client in clients else next(iter(clients), None))
            sailor = client in pirates
            game = None if client is None else game_mode.PIRATE if sailor else game_mode.WIZARD

            # Each game is its own Discord application, which a connection can't change
            if rpc is not None and game != shown_game:
                try:
                    await rpc.clear()
                except Exception:
                    pass
                await _close_rpc(rpc)
                rpc = None
            if client is None:
                continue
            if game != shown_game:
                shown_game, place = game, ""

            # Connect / reconnect
            if rpc is None:
                try:
                    rpc = AioPresence(game_mode.DISCORD_APPS[game])
                    await rpc.connect()
                except Exception as e:
                    logger.debug(f"Discord RPC connection failed: {e}")
                    await _close_rpc(rpc)
                    rpc = None
                    await asyncio.sleep(15)
                    continue

            try:
                zone_name = await client.zone_name()
            except Exception:
                client = None
                continue

            if zone_name:
                place = await (pirate_place if sailor else wizard_place)(zone_name)

            try:
                in_battle = await (client.in_combat() if sailor else client.in_battle())
                sailing = sailor and await client.is_on_ship()
            except Exception:
                client = None
                continue

            if in_battle:
                task_str = "Fighting In"

            elif sailing:
                task_str = "Sailing in"

            elif sailor:
                task_str = "Questing In" if "questing" in pirate_tasks else "In"

            elif questing_status:
                task_str = "Questing In"

            elif sigil_status:
                task_str = "Farming In"

            else:
                task_str = "In"

            # Assign if a client is currently selected or not
            if client.window_handle != foreground:
                details_pane = "Idle"

            else:
                details_pane = "Active"

            try:
                # Update the discord RPC status
                await rpc.update(
                    state=f"{task_str} {place}", details=details_pane
                )

            except Exception:
                await _close_rpc(rpc)
                rpc = None

    def ban_thread():
        shake = discsdk.serialize_message(
            discsdk.Opcodes.Handshake,
            {"v": discsdk.rpc_version, "client_id": str(discsdk.app_id)},
        )
        while True:
            try:
                banlistcontents = requests.get(
                    f"https://raw.githubusercontent.com/{tool_author}/{tool_name.lower()}-bans/main/{tool_name}Bans.txt"
                ).content.decode()
                banlist = set(
                    [x.split(" ")[0].strip() for x in banlistcontents.splitlines()]
                )

                handle = discsdk.connect()
                discsdk.send(handle, shake)
                resp = discsdk.recv(handle)
                discsdk.close(handle)

                user_id = resp["data"]["user"]["id"]
                if user_id in banlist:
                    break
            except:
                pass

            time.sleep(5 * 60)

    async def drop_logging_loop():
        # Auto potion usage on a per client basis.
        await asyncio.gather(
            pirate_drop_logging(), *[logging_loop(p) for p in walker.clients]
        )

    async def pirate_drop_logging():
        seen = {}
        while True:
            await asyncio.sleep(1)
            for pc in [c for c in pirate_clients if c.hooked]:
                try:
                    chat = await pc.chat_text()
                except PirateMemoryError:
                    continue
                if chat is None:
                    continue
                drops = "\n".join(pirate_drops(chat))
                if pc in seen:
                    for drop in filter(None, find_new_stuff(seen[pc], drops).split("\n")):
                        logger.debug(f"{pc.title} New Drop: {drop}")
                seen[pc] = drops

    def _pirate_window_layout(pc):
        nick = launched_account_map.get(pc.window_handle)
        return wizlaunch.get_window_config(nick) if nick else None

    async def client_resizing_loop():
        # Arms freeform window resizing (sizing border + crisp backbuffer forcing +
        # camera-aspect correction) on game clients when the "Client Resizing"
        # setting is on; tears everything down (incl. asm hooks) when off / on exit.
        try:
            while True:
                try:
                    ready_clients = [c for c in walker.clients
                                     if c.window_handle not in _hooking_in_progress]
                    await client_resizing_manager.tick(ready_clients, client_resizing)
                except Exception as e:
                    logger.opt(exception=e).debug("client_resizing tick error")
                await pirate_resizing_manager.tick(
                    [c for c in pirate_clients if c.hooked],
                    client_resizing, _pirate_window_layout)
                await asyncio.sleep(0.3)
        finally:
            try:
                await client_resizing_manager._teardown_all()
            except Exception:
                pass

    await asyncio.sleep(0)
    global walker
    walker = ClientHandler()
    # walker.clients = []
    global gui_task
    gui_task = asyncio.create_task(handle_gui())
    await asyncio.sleep(2)
    # logger.debug("1")

    # Silent startup update check (frozen builds only; respects user setting)
    if check_for_updates:
        asyncio.create_task(_check_for_updates(manual=False))

    async def ban_watcher():
        known_ban = False
        try:
            if sys.platform == "win32":
                rkey = winreg.OpenKeyEx(
                    winreg.HKEY_CURRENT_USER,
                    r"SOFTWARE\Slackaduts\Deimos",
                    access=winreg.KEY_READ,
                )
                a = winreg.QueryValueEx(rkey, "badboy")[0]
                known_ban = a != 0
        except:
            pass

        if not known_ban:
            ban_task = threading.Thread(target=ban_thread)
            ban_task.daemon = True  # make thread die with deimos if it exist
            ban_task.start()
            while ban_task.is_alive():
                await asyncio.sleep(1)
        try:
            if sys.platform == "win32":
                rkey = winreg.CreateKeyEx(
                    winreg.HKEY_CURRENT_USER,
                    r"SOFTWARE\Slackaduts\Deimos",
                    access=winreg.KEY_ALL_ACCESS,
                )
                winreg.SetValueEx(rkey, "badboy", 0, winreg.REG_DWORD, 1)
        except:
            pass
        cMessageBox(
            None,
            "Deimos has encountered a fatal error (Code 0C24). Please contact slackaduts on discord for more info.",
            "Deimos error",
            0x10 | 0x1000,
        )
        sys.exit(0)

    async def hooking_logic():
        await asyncio.sleep(0.1)
        if not (get_all_wizard_handles() or get_all_pirate_handles()):
            logger.debug("Waiting for a Wizard101 or Pirate101 client to be opened...")
            while not (get_all_wizard_handles() or get_all_pirate_handles()):
                await asyncio.sleep(1)
        if get_all_wizard_handles():
            override_wiz_install_using_handle()
        logger.debug(
            "Game client(s) detected. Hook clients from the Launcher tab."
        )

    if not await wait_for_client_or_close(hooking_logic(), gui_task):
        return
    logger.debug("Ready. Hook clients from the Launcher tab.")
    global client_speeds
    client_speeds = {}
    _send_hooked_clients_update()
    initial_setup_complete = True

    # Register kill_tool hotkey (always bound, separate from enable/disable cycle)
    _kill_binding = settings.get_hotkeys().get("kill_tool")
    if _kill_binding:
        _kill_mods = ModifierKeys.NOREPEAT
        for _m in _kill_binding.get("modifiers", []):
            _kill_mods |= ModifierKeys[_m]
        await listener.add_hotkey(
            Keycode[_kill_binding["key"]], kill_tool_hotkey, modifiers=_kill_mods
        )
        _active_bindings["kill_tool"] = _kill_binding
    await enable_hotkeys()
    logger.debug("Hotkeys ready!")
    tool_status = True
    exc = None

    async def tool_active():
        while tool_status:
            await asyncio.sleep(0.1)

    all_tasks = {}

    # Names of always-on tasks that use walker.clients snapshots and must be
    # restarted when the client list changes.
    SNAPSHOT_TASK_NAMES = [
        "anti_afk_loop",
        "is_client_in_combat_loop",
        "entity_detect_combat_loop",
        "potion_usage_loop",
        "drop_logging_loop",
        "anti_afk_questing_loop",
    ]
    SNAPSHOT_TASK_FUNCS = {
        "anti_afk_loop": anti_afk_loop,
        "is_client_in_combat_loop": is_client_in_combat_loop,
        "entity_detect_combat_loop": entity_detect_combat_loop,
        "potion_usage_loop": potion_usage_loop,
        "drop_logging_loop": drop_logging_loop,
        "anti_afk_questing_loop": anti_afk_questing_loop,
    }

    def _restart_always_on_tasks():
        """Cancel and recreate snapshot-based always-on tasks so they pick up new clients."""
        for name in SNAPSHOT_TASK_NAMES:
            old = all_tasks.get(name)
            if old is not None and not old.cancelled():
                old.cancel()
            all_tasks[name] = asyncio.create_task(SNAPSHOT_TASK_FUNCS[name]())

    def _restart_active_toggle_tasks():
        """Cancel and recreate any currently-active toggle tasks so they pick up new clients."""
        global \
            combat_task, \
            dialogue_task, \
            sigil_task, \
            questing_task, \
            speed_task, \
            auto_pet_task

        if combat_task is not None and not combat_task.cancelled():
            combat_task.cancel()
            for c in walker.clients:
                c.combat_status = True
            combat_task = asyncio.create_task(
                try_task_coro(combat_loop, walker.clients, True)
            )

        if dialogue_task is not None and not dialogue_task.cancelled():
            dialogue_task.cancel()
            dialogue_task = asyncio.create_task(
                try_task_coro(dialogue_loop, walker.clients, True)
            )

        if sigil_task is not None and not sigil_task.cancelled():
            sigil_task.cancel()
            for c in walker.clients:
                c.sigil_status = True
            sigil_task = asyncio.create_task(
                try_task_coro(sigil_loop, walker.clients, True)
            )

        if questing_task is not None and not questing_task.cancelled():
            questing_task.cancel()
            for c in walker.clients:
                c.questing_status = True
            questing_task = asyncio.create_task(
                try_task_coro(questing_loop, walker.clients, True)
            )

        if speed_task is not None and not speed_task.cancelled():
            speed_task.cancel()
            speed_task = asyncio.create_task(
                try_task_coro(speed_switching, walker.clients)
            )

        if auto_pet_task is not None and not auto_pet_task.cancelled():
            auto_pet_task.cancel()
            for c in walker.clients:
                c.feeding_pet_status = True
            auto_pet_task = asyncio.create_task(
                try_task_coro(auto_pet_loop, walker.clients, True)
            )

    try:
        all_tasks["foreground_client_switching"] = asyncio.create_task(
            foreground_client_switching()
        )
        all_tasks["assign_foreground_clients"] = asyncio.create_task(
            assign_foreground_clients()
        )
        all_tasks["anti_afk_loop"] = asyncio.create_task(anti_afk_loop())
        all_tasks["is_client_in_combat_loop"] = asyncio.create_task(
            is_client_in_combat_loop()
        )
        all_tasks["entity_detect_combat_loop"] = asyncio.create_task(
            entity_detect_combat_loop()
        )
        all_tasks["potion_usage_loop"] = asyncio.create_task(potion_usage_loop())
        all_tasks["rpc_loop"] = asyncio.create_task(rpc_loop())
        all_tasks["drop_logging_loop"] = asyncio.create_task(drop_logging_loop())
        all_tasks["client_resizing_loop"] = asyncio.create_task(client_resizing_loop())
        all_tasks["anti_afk_questing_loop"] = asyncio.create_task(
            anti_afk_questing_loop()
        )
        all_tasks["ban_watcher"] = asyncio.create_task(ban_watcher())
        all_tasks["tool_active"] = asyncio.create_task(tool_active())
        all_tasks["gui"] = gui_task

        while True:
            if gui_task.done():
                await gui_task
                break
            pending = [t for t in all_tasks.values() if t is not None and not t.done()]
            if not pending:
                break
            done, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_EXCEPTION)

            should_exit = False
            for t in done:
                exc = t.exception()
                if exc is None:
                    continue
                elif isinstance(exc, deimosgui.ToolClosedException):
                    logger.info("Tool close triggered by user.")
                    should_exit = True
                elif t == all_tasks.get("gui"):
                    # GUI task errors are always fatal
                    logger.opt(exception=exc).error("GUI task crashed")
                    should_exit = True
                else:
                    # Client-dependent task died (memory error, dead process, etc.)
                    # Non-fatal — the client is likely closed
                    task_name = next((k for k, v in all_tasks.items() if v is t), "?")
                    logger.opt(exception=exc).warning(f"Task '{task_name}' ended")
            if should_exit:
                break

    finally:
        try:
            await mcp_server.stop()
        except Exception:
            pass
        for task in [*all_tasks.values(), *pirate_tasks.values()]:
            if task is not None and not task.cancelled():
                task.cancel()
        # Also cancel any active toggle tasks
        for task in [
            combat_task,
            dialogue_task,
            sigil_task,
            questing_task,
            speed_task,
            auto_pet_task,
            bot_task,
        ]:
            if task is not None and not task.cancelled():
                task.cancel()

        await asyncio.gather(
            *(t for t in [*all_tasks.values(), *pirate_tasks.values()] if t is not None),
            *(t for t in [combat_task, dialogue_task, sigil_task, questing_task,
                         speed_task, auto_pet_task, bot_task] if t is not None),
            return_exceptions=True,
        )


@logger.catch()
async def run_backend():
    try:
        await main()
    except deimosgui.ToolClosedException:
        logger.info("Tool close triggered by user.")
    finally:
        try:
            await tool_finish()
        finally:
            gui_send_queue.put(deimosgui.GUICommand(deimosgui.GUICommandType.Close))


def bool_to_string(input: bool):
    if input:
        return "Enabled"

    else:
        return "Disabled"


if __name__ == "__main__":
    current_log = logger.add(
        # Absolute, under the per-user data dir: a relative "logs/" resolves
        # against the cwd, which is read-only in a packaged build (Nix store,
        # mounted AppImage) and aborts startup.
        app_dirs.data_dir() / "logs" / f"{tool_name} - {generate_timestamp()}.log",
        encoding="utf-8",
        enqueue=True,
        backtrace=True,
    )

    # Set up GUI queues before starting anything
    gui_send_queue = queue.Queue()
    recv_queue = queue.Queue()

    # Run async backend in a background thread so the GUI can run on the main thread (required by Qt)
    backend_thread = threading.Thread(target=lambda: asyncio.run(run_backend()), daemon=True)
    backend_thread.start()

    # Run GUI on the main thread (swap queue order: sending from window = receiving from backend)
    deimosgui.manage_gui(
        recv_queue,
        gui_send_queue,
        theme_dict,
        tool_name,
        tool_version,
        gui_on_top,
        gui_langcode,
        gui_font,
        gui_font_size,
        tool_author,
        settings=settings,
    )

    backend_thread.join()
    logger.remove(current_log)
