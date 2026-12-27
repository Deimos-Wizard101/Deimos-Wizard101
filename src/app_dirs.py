"""Where Deimos keeps its own writable files.

Every caller used to do ``Path(os.environ["APPDATA"]) / "Deimos"`` and fall back
to the working directory when APPDATA was unset. That fallback is wrong off
Windows and actively breaks read-only packaging -- a Nix store path or a mounted
AppImage -- where the working directory cannot be written at all.
"""
import os
import sys
from pathlib import Path


def data_dir() -> Path:
    """Writable per-user directory for settings, caches and downloads."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / "Deimos"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Deimos"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg) if xdg else Path.home() / ".local" / "share"
        return base / "Deimos"

    # APPDATA unset on Windows: fall back to the profile rather than the cwd.
    return Path.home() / "AppData" / "Roaming" / "Deimos"
