"""Type-dump-backed offset resolution.

KingsIsle recompiles the client every patch, which shifts struct offsets (and
the x86 bytes the hooks scan for). The property *names* never change, and the
client ships its own reflection data — every ``PropertyClass`` member registered
with its current offset and type. A wiztype JSON dump of that registry lets
memory objects resolve offsets by member name instead of hardcoding literals.

The dump is generated from the user's OWN running client and cached, so nobody
hand-maintains offsets and nothing ships stale. It is keyed by CLIENT VERSION
(``Wizard_1_620``), not build (``r814353``): the type tree is compiled into the
executable and only changes on a version bump, so one dump serves every
``r8xxxxx`` content patch of that version.

``WIZWALKER_TYPE_DUMP`` points at a specific dump file, for working offline
against a client that isn't running.
"""
import functools
import json
import os
import sys
from pathlib import Path

from loguru import logger

from wizwalker.utils import get_cache_folder, get_wiz_install


class TypeDumpError(Exception):
    pass


class TypeDump:
    """Member-name -> offset lookups over a wiztype dump (V1 or V2)."""

    def __init__(self, path):
        self.path = Path(path)
        data = json.loads(self.path.read_text())

        # V2 keys classes by hash and carries the name inside; V1 keys by name.
        if isinstance(data, dict) and data.get("version") == 2:
            entries = data["classes"].values()
            self._by_name = {e["name"]: e for e in entries if e.get("name")}
        else:
            self._by_name = {
                name: {**entry, "name": name} for name, entry in data.items()
            }

        self._resolved: dict[str, dict[str, int]] = {}

    def _entry(self, name: str):
        return (
            self._by_name.get(name)
            or self._by_name.get(f"class {name}")
            or self._by_name.get(f"struct {name}")
        )

    def offsets(self, class_name: str) -> dict[str, int]:
        """All member offsets for ``class_name``, inherited members included."""
        if class_name in self._resolved:
            return self._resolved[class_name]

        entry = self._entry(class_name)
        if entry is None:
            raise TypeDumpError(
                f"class {class_name!r} not in type dump {self.path.name}"
            )

        offsets: dict[str, int] = {}
        for base in entry.get("bases", []):
            try:
                offsets.update(self.offsets(base))  # base first; own members win
            except TypeDumpError:
                pass  # base not in dump — resolve what we can
        for member, info in (entry.get("properties") or {}).items():
            offsets[member] = info["offset"]

        self._resolved[class_name] = offsets
        return offsets

    def offset(self, class_name: str, member: str) -> int:
        offsets = self.offsets(class_name)
        try:
            return offsets[member]
        except KeyError:
            raise TypeDumpError(
                f"{class_name} has no member {member!r} in {self.path.name}"
            )


def type_dump_dir() -> Path:
    """Writable, cross-platform home for generated dumps."""
    return get_cache_folder() / "type_dumps"


def type_dump_path(version: str) -> Path:
    """Where the dump for client version ``version`` lives."""
    return type_dump_dir() / f"{version}.json"


def client_version(revision: str) -> str:
    """``r803238.Wizard_1_610`` -> ``Wizard_1_610``; the type-tree cache key."""
    return revision.split(".", 1)[1] if "." in revision else revision


def read_revision() -> str:
    return (get_wiz_install() / "Bin" / "revision.dat").read_text().strip()


def generate_type_dump(path: Path, process=None) -> Path:
    """Dump the running client's type registry to ``path`` (atomic).

    V1 because katsuba's TypeList reads that shape; this resolver reads either.
    """
    import wiztype

    path.parent.mkdir(parents=True, exist_ok=True)
    logger.info(
        f"pulling the client's type registry via wiztype -> {path.name} "
        f"(one-time per client version, ~10-30s)"
    )
    try:
        if sys.platform == "win32":
            tree = wiztype.get_type_tree()
        else:
            from .type_dump_native import get_native_type_tree
            tree = get_native_type_tree(process)
    except Exception as e:
        raise TypeDumpError(
            f"wiztype could not read the client's type tree "
            f"({type(e).__name__}: {e})"
        ) from e

    tmp = path.with_suffix(".tmp")
    wiztype.JsonTypeDumperV1(tree).dump(tmp, indent=None)
    tmp.replace(path)
    return path


@functools.lru_cache(maxsize=1)
def get_type_dump(process=None) -> TypeDump:
    explicit = os.environ.get("WIZWALKER_TYPE_DUMP")
    if explicit:
        return TypeDump(explicit)

    try:
        version = client_version(read_revision())
    except OSError as e:
        raise TypeDumpError(f"could not read the client's revision.dat: {e}") from e

    cached = type_dump_path(version)
    if not cached.exists():
        # Needs a running client. One pull per client version, then never again.
        generate_type_dump(cached, process)

    return TypeDump(cached)
