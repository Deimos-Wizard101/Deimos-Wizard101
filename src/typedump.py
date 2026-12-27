# the client's type dump, shared with wizwalker's offset lookups and cached per client version.
# entity collision and the quest data reader use it to read game files with katsuba

import os
from pathlib import Path
from typing import Optional

from loguru import logger
from wizwalker.memory.type_dump import client_version, generate_type_dump, type_dump_dir, type_dump_path
from wizwalker.memory.type_dump import read_revision as _read_revision


def legacy_typelist_dir() -> Path:
    # where older versions kept their dumps. still read so an existing install doesn't dump again
    appdata = os.environ.get("APPDATA", "")
    base = Path(appdata) / "Deimos" if appdata else Path(os.getcwd())
    return base / "types"


def typelist_is_loadable(path: Path) -> bool:
    """Cheap validity probe: the cached dump exists, is non-empty, and katsuba can
    open it. Catches a corrupt/half-written cache so we re-dump instead of choking."""
    try:
        from katsuba.op import TypeList

        return path.exists() and path.stat().st_size > 0 and bool(TypeList.open(str(path)))
    except Exception:
        return False


def cached_type_lists(version: Optional[str]) -> list[Path]:
    # cached dumps, newest first. only the ones for that client version if one is given
    files = []
    for d in (type_dump_dir(), legacy_typelist_dir()):
        try:
            files += [
                p
                for p in d.glob("*.json")
                if (version is None or p.stem == version or p.stem.endswith("_" + version))
                and typelist_is_loadable(p)
            ]
        except Exception:
            continue
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def ensure_type_dump(allow_live_dump: bool = True) -> Optional[Path]:
    # path to a type dump for the installed client: a cached one, else a new one from the running client, else None
    try:
        version = client_version(_read_revision())
    except OSError:
        return None
    cached = cached_type_lists(version)
    if cached:
        return cached[0]
    if not allow_live_dump:
        return None
    path = type_dump_path(version)
    try:
        generate_type_dump(path)
    except Exception as e:
        logger.warning(f"[typedump] live type dump failed: {e}")
        return None
    return path if typelist_is_loadable(path) else None
