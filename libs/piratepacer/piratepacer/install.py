"""Locate the Pirate101 install (the directory holding Bin/Pirate.exe)."""
import os
import sys
from pathlib import Path

from . import GAME_EXE

ENV_KEY = "PIRATELAUNCH_GAME_PATH"


def _has_client(path: Path) -> bool:
    exe = path / "Bin" / GAME_EXE
    if exe.is_file():
        return True
    # Case-insensitive fallback for Wine/macOS bottles with odd casing.
    bin_dir = path / "Bin"
    return bin_dir.is_dir() and any(
        f.lower() == GAME_EXE.lower() for f in os.listdir(bin_dir)
    )


def _steam_libraries() -> list:
    roots = []
    if sys.platform == "win32":
        roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    elif sys.platform == "darwin":
        roots += [Path.home() / "Library/Application Support/Steam"]
    else:
        roots += [
            Path.home() / ".local/share/Steam",
            Path.home() / ".steam/steam",
            Path.home() / ".steam/root",
        ]
    libs = []
    for root in roots:
        libs.append(root / "steamapps")
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            for line in vdf.read_text(errors="replace").splitlines():
                line = line.strip()
                if line.startswith('"path"'):
                    value = line.split('"')[3].replace("\\\\", "\\")
                    libs.append(Path(value) / "steamapps")
        except OSError:
            pass
    return libs


def find_pirate_install(saved_path=None):
    candidates = [saved_path, os.environ.get(ENV_KEY)]
    for lib in _steam_libraries():
        candidates.append(lib / "common" / "Pirate101")
    if sys.platform == "win32":
        candidates.append(r"C:\ProgramData\KingsIsle Entertainment\Pirate101")
    elif sys.platform == "darwin":
        # The official app keeps its game files in a bottle outside the bundle.
        bottles = Path.home() / "Library/Application Support/Pirate101/Bottles"
        candidates += sorted(bottles.glob("*/drive_c/ProgramData/KingsIsle Entertainment/Pirate101"))
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_dir() and _has_client(path):
            return path
    return None


def configure_pirate_install(path):
    path = Path(path).expanduser()
    if path.name.lower() == "bin":
        path = path.parent
    if not _has_client(path):
        raise ValueError(f"{GAME_EXE} not found in {path}")
    os.environ[ENV_KEY] = str(path)
    return path


# The client pushes an input layer named FlyCam when its free camera turns on,
# but no shipped config defines one, so the camera would sit still while the
# movement keys kept walking the player.
_FLYCAM_KEYS = (
    ("FastFlyForward", "W", 1),
    ("FastFlyBackward", "S", 1),
    ("FlyForward", "W", 0),
    ("FlyBackward", "S", 0),
    ("FlyLeft", "A", 0),
    ("FlyRight", "D", 0),
    ("FlyUp", "E", 0),
    ("FlyDown", "Q", 0),
)
_LAYER_END = "</m_inputLayers>"


def _input_event(activate, deactivate="", key="", shift=0, button=0, mouse=""):
    return (
        '<m_inputEvents><Class Name="class InputEvent">'
        f"<m_activateEvent>{activate}</m_activateEvent>"
        f"<m_deactivateEvent>{deactivate}</m_deactivateEvent>"
        f"<m_command></m_command><m_key>{key}</m_key>"
        f"<m_alt>0</m_alt><m_ctrl>0</m_ctrl><m_shift>{shift}</m_shift>"
        f"<m_buttonID>{button}</m_buttonID><m_mouseType>{mouse}</m_mouseType>"
        "</Class></m_inputEvents>"
    )


def ensure_freecam_bindings(install) -> bool:
    """Bind the free camera's controls in the client's Config.xml.

    The client reads its bindings at startup, so this has to run before launch.
    Returns whether the bindings are in place; a config the client has not
    created yet is left for the next launch.
    """
    config = Path(install) / "Bin" / "Config.xml"
    try:
        text = config.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return False
    if "<m_name>FlyCam</m_name>" in text:
        return True
    end = text.rfind(_LAYER_END)
    if end < 0:
        return False
    end += len(_LAYER_END)
    events = [_input_event(f"{n}Start", f"{n}Stop", k, shift) for n, k, shift in _FLYCAM_KEYS]
    events += [
        _input_event("FlyMouseLook", mouse="move"),
        _input_event("FlyLookStart", "FlyLookEnd", button=1, mouse="button"),
        _input_event("FlyCameraZoom", mouse="wheel"),
    ]
    layer = "\r\n".join(
        [
            '<m_inputLayers><Class Name="class InputLayer">',
            "<m_name>FlyCam</m_name>",
            "<m_isExclusive>1</m_isExclusive>",
            "<m_allowPassThrough>0</m_allowPassThrough>",
            *events,
            "</Class></m_inputLayers>",
        ]
    )
    updated = f"{text[:end]}\r\n{layer}{text[end:]}".encode("utf-8")
    temporary = config.with_name("Config.xml.deimos")
    temporary.write_bytes(updated)
    os.replace(temporary, config)
    return True
