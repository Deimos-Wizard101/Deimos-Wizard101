"""piratepacer - a Pirate101 memory library, the Pirate side of wizwalker.

Everything Pirate-specific lives here: install discovery, process/window
discovery, the 32-bit memory layer, its base-pointer hooks, the memory objects
those hooks reach, and the type-registry dumper that keeps their offsets
current. It depends only on zhol (memory access) and loguru; wizwalker is a
Wizard101 library and is deliberately not a dependency.

The package root stays import-light on purpose -- constants and XYZ only -- so
the offline tools (signature checks, type dumps) can use ``piratepacer.memory``
and ``piratepacer.hooks`` without pulling in a client or a memory backend.
"""
from .utils import XYZ

GAME_ID = "pirate101"
GAME_NAME = "Pirate101"
GAME_EXE = "Pirate.exe"
STEAM_APP_ID = "620620"
LOGIN_SERVER = "login.us.pirate101.com:12000"

__all__ = ["GAME_ID", "GAME_NAME", "GAME_EXE", "STEAM_APP_ID", "LOGIN_SERVER", "XYZ"]
