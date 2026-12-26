"""Locate the game data inside native Steam installs and Wine app bundles."""
import os
import sys
from pathlib import Path

from piratepacer.install import configure_pirate_install


GAME_EXE = "wizardgraphicalclient.exe"
_configured_env = {}


def _set_runtime_env(key, value):
    if key not in os.environ or os.environ[key] == _configured_env.get(key):
        os.environ[key] = str(value)
        _configured_env[key] = str(value)


def _walk(root):
    # Wine's dosdevices links can lead back to the entire host filesystem.
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in {
            "dosdevices", "windows", "data", ".git", "__pycache__",
        })
        yield Path(directory), files


def _game_root(path):
    path = Path(path).expanduser()
    if path.is_file() and path.name.lower() == GAME_EXE:
        return path.parent.parent
    if path.name.lower() == "bin":
        path = path.parent
    for directory, files in _walk(path):
        if directory.name.lower() == "bin" and any(f.lower() == GAME_EXE for f in files):
            return directory.parent
        # Some wrappers link drive_c to a writable bottle outside the bundle.
        linked_drive = directory / "drive_c"
        if linked_drive.is_symlink() and linked_drive.is_dir():
            found = _game_root(linked_drive.resolve())
            if found:
                return found
    return None


def _mac_apps(app_name="wizard101"):
    for root in (Path("/Applications"), Path.home() / "Applications"):
        if root.is_dir():
            yield from sorted(p for p in root.glob("*.app") if app_name in p.name.lower())


def find_game_install(saved_path=None):
    candidates = [saved_path, os.environ.get("WIZLAUNCH_GAME_PATH")]
    if sys.platform == "darwin":
        support = Path.home() / "Library/Application Support"
        candidates += [support / "Wizard101/Bottles", *list(_mac_apps()), support / "CrossOver/Bottles"]
        candidates += [os.environ.get("WIZLAUNCH_PREFIX"), os.environ.get("WINEPREFIX")]
    elif sys.platform == "win32":
        candidates += [r"C:\Program Files (x86)\Steam\steamapps\common\Wizard101",
                       r"C:\ProgramData\KingsIsle Entertainment\Wizard101"]
    else:
        candidates += [Path.home() / ".local/share/Steam/steamapps/common/Wizard101",
                       Path.home() / ".steam/steam/steamapps/common/Wizard101"]
    for candidate in candidates:
        if candidate:
            if sys.platform != "darwin":
                path = Path(candidate).expanduser()
                if path.is_dir():
                    return path
                continue
            found = _game_root(candidate)
            if found:
                return found
    return None


def configure_game_install(path):
    """Resolve a selected .app to its game and use that app's Wine runtime."""
    path = Path(path).expanduser()
    if sys.platform != "darwin":
        os.environ["WIZLAUNCH_GAME_PATH"] = str(path)
        return path
    game = _game_root(path)
    if game is None:
        raise ValueError(f"WizardGraphicalClient.exe not found in {path}")
    os.environ["WIZLAUNCH_GAME_PATH"] = str(game)
    _use_mac_runtime(path, game, "wizard101")
    return game


def configure_pirate_game(path):
    """Like configure_game_install, since each game's app brings its own Wine."""
    game = configure_pirate_install(path)
    if sys.platform == "darwin":
        _use_mac_runtime(path, game, "pirate101")
    return game


def _use_mac_runtime(path, game, app_name):
    # A bundle may keep the actual bottle in Application Support, so inspect
    # both the chosen bundle and the resolved drive before looking elsewhere.
    prefix = next((p.parent for p in game.resolve().parents if p.name == "drive_c"), None)
    bundle = next((p for p in game.parents if p.suffix == ".app"), None)
    if Path(path).suffix == ".app":
        bundle = Path(path)
    apps = [bundle] if bundle else list(_mac_apps(app_name))
    if prefix and "CrossOver/Bottles" in str(prefix):
        apps = [Path("/Applications/CrossOver.app"), Path.home() / "Applications/CrossOver.app"]
    runner = None
    for app in apps:
        if not app:
            continue
        for directory, files in _walk(app / "Contents"):
            # The official wrapper keeps wine in Wizard101/, not bin/.
            for name in ("wine", "wine64"):
                candidate = directory / name
                if name in files and candidate.is_file() and os.access(candidate, os.X_OK):
                    runner = candidate
                    break
            if runner:
                break
        if runner:
            break
    if prefix and not (os.environ.get("WINEPREFIX") or os.environ.get("WIZLAUNCH_BOTTLE")):
        _set_runtime_env("WIZLAUNCH_PREFIX", prefix)
    if runner:
        _set_runtime_env("WIZLAUNCH_WINE", runner)
    # Standalone CrossOver wrappers use CX_BOTTLE too, even when their runtime
    # lives in Wizard101.app rather than a directory literally called CrossOver.
    selected_prefix = os.environ.get("WIZLAUNCH_PREFIX") or os.environ.get("WINEPREFIX")
    if selected_prefix:
        _set_runtime_env("CX_BOTTLE", Path(selected_prefix).name)
        _set_runtime_env("CX_BOTTLE_PATH", Path(selected_prefix).parent)
