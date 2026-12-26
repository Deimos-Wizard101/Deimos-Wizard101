"""Offline check of the Pirate101 signatures against the installed client.

Run after a Pirate101 patch (no game launch needed):
    python scripts/tests/test_pirate101_signatures.py [path/to/Pirate101]
Covers piratepacer's hooks and wizlaunch's login patterns: each must match
exactly once, and displaced bytes must end on an instruction boundary.
"""
import os
import sys

# Run straight from a checkout, with or without piratepacer installed.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "libs", "piratepacer"))

from piratepacer.install import find_pirate_install  # noqa: E402
from piratepacer.memory import ImageSource  # noqa: E402
from piratepacer import hooks  # noqa: E402


def main():
    install = find_pirate_install(sys.argv[1] if len(sys.argv) > 1 else None)
    if not install:
        print("Pirate101 install not found")
        return 2
    exe = install / "Bin" / "Pirate.exe"
    src = ImageSource(exe)
    revision = (install / "Bin" / "revision.dat").read_text().strip()
    print(f"{exe} ({revision}) base={src.base:#x}")
    try:
        from iced_x86 import Decoder
    except ImportError:
        Decoder = None
    failed = False
    for cls in hooks.ALL_HOOKS + hooks.LOOT_NOTICE_HOOKS:
        hook = cls()
        try:
            site = hook.locate(src)
        except Exception as e:
            print(f"  {hook.name:16} FAIL {e}")
            failed = True
            continue
        info = {k: hex(v) for k, v in vars(hook).items()
                if k.endswith("_offset") and k != "site_offset"}
        boundary = "unchecked"
        if Decoder is not None:
            total = 0
            for ins in Decoder(32, src.read_bytes(site, 32), ip=site):
                total += ins.len
                if total >= hook.replaced_len:
                    break
            boundary = "ok" if total == hook.replaced_len else f"BAD ({total} != {hook.replaced_len})"
            failed |= total != hook.replaced_len
        print(f"  {hook.name:16} site={site:#x} replaced={hook.replaced_len} boundary={boundary} {info}")
    failed |= check_camera_patterns(src)
    failed |= check_login_patterns(src, Decoder)
    print("FAILED" if failed else "all signatures resolve")
    return 1 if failed else 0


def check_camera_patterns(src):
    """The free-camera toggle and the global the client is reached through."""
    import struct

    from piratepacer import camera, client, combat, crew, deck, dialogue, message_box, notices, ordering, pace, potions, quests, scaleform, services, ships, window

    failed = False
    for name, pattern in (("freecam toggle", camera.TOGGLE_PATTERN),
                          ("game client", camera.GAME_CLIENT_PATTERN),
                          ("account ID", client.USER_ID_PATTERN),
                          ("ship stop", client.STOP_SHIP_PATTERN)):
        hits = src.scan(pattern, limit=4)
        if len(hits) != 1:
            print(f"  {name:16} FAIL matched {len(hits)} times (need exactly 1)")
            failed = True
            continue
        extra = ""
        if name == "game client":
            raw = src.read_bytes(hits[0] + camera.GAME_CLIENT_GLOBAL_OFFSET, 4)
            extra = f" global={struct.unpack('<I', raw)[0]:#x}"
        if name == "ship stop":
            raw = src.read_bytes(hits[0] + client.STOP_SHIP_OPERAND, 4)
            extra = f" handler={struct.unpack('<I', raw)[0]:#x}"
        print(f"  {name:16} site={hits[0]:#x}{extra}")
    try:
        path = camera.FreeCamera(src)._resolve_state_path()
        print(f"  {'freecam state':16} path={[hex(v) for v in path]}")
    except Exception as e:
        print(f"  {'freecam state':16} FAIL {e}")
        failed = True
    movies = scaleform.MovieFinder(src, None)
    for name, resolve in (("camera", lambda: camera.FreeCamera(src)._resolve_camera_offsets()),
                          ("window", lambda: vars(window.GameWindow(src).locate())),
                          ("movies", movies.locate),
                          ("dialogue", dialogue.DialogueReader(src, movies).locate),
                          ("zone pace", pace.ZonePace(src).locate),
                          ("combat", combat.CombatReader(src, movies).locate),
                          ("quests", quests.QuestReader(src).locate),
                          ("interactions", lambda: {"global": quests.QuestReader(src).interactions_global(),
                                                    "interact": quests.QuestReader(src).interact_handler()}),
                          ("ship combat", ships.ShipCombat(src, movies, None).locate),
                          ("ship equipment", lambda: {"equip": ships.ShipCombat(src, movies, None).equip_handler()}),
                          ("notices", lambda: {"close": notices.Notices(src, movies).locate()}),
                          ("message box", message_box.MessageBox(src, movies, None).locate),
                          ("bed rest", lambda: {"cancel": crew.Crew(src, None, None, None).locate()}),
                          ("ship wheel", lambda: {"leave": deck.Deck(src, None).leave_handler()}),
                          ("potions", lambda: {"use": potions.Potions(src, None).locate()}),
                          ("services", services.ServiceMenu(src, None, None).locate),
                          ("ordering", ordering.Ordering(src, None).locate)):
        try:
            offsets = {k: hex(v) for k, v in resolve().items()
                       if isinstance(v, int) and not isinstance(v, bool)}
            print(f"  {name:16} {offsets}")
        except Exception as e:
            print(f"  {name:16} FAIL {e}")
            failed = True
    return failed


def check_login_patterns(src, Decoder):
    """wizlaunch's Pirate101 login lives outside piratepacer, but it scans the
    same executable, so a patch that moves either breaks login just as silently."""
    import importlib.util

    path = os.path.join(os.path.dirname(__file__), "..", "..",
                        "libs", "wizlaunch", "src", "login_unix.py")
    spec = importlib.util.spec_from_file_location("wizlaunch_login", path)
    login = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(login)

    failed = False
    for name, pattern, displaced in (
        ("console executor", login.PIRATE_EXECUTOR_PATTERN, 0),
        ("UI dispatch site", login.PIRATE_UI_SITE_PATTERN, login.PIRATE_UI_SITE_LEN),
    ):
        hits = src.scan(pattern, limit=4)
        if len(hits) != 1:
            print(f"  {name:16} FAIL matched {len(hits)} times (need exactly 1)")
            failed = True
            continue
        site = hits[0]
        boundary = "n/a" if not displaced else "unchecked"
        if displaced and Decoder is not None:
            total = 0
            for ins in Decoder(32, src.read_bytes(site, 32), ip=site):
                total += ins.len
                if total >= displaced:
                    break
            boundary = "ok" if total == displaced else f"BAD ({total} != {displaced})"
            failed |= total != displaced
        print(f"  {name:16} site={site:#x} replaced={displaced} boundary={boundary} (wizlaunch)")
    return failed


if __name__ == "__main__":
    sys.exit(main())
