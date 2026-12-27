"""Member-name -> offset lookups over a wiztype-shaped type dump.

KingsIsle recompiles the client every patch, which shifts struct offsets. The
property *names* never change, and the client ships its own reflection data:
every ``PropertyClass`` member registered with its current offset. Resolving
offsets by member name means nothing here hardcodes a literal that a patch can
invalidate.

``type_dumper.py`` produces these dumps from a running client; the reader is
the same shape wizwalker uses for Wizard101, so a dump from either game loads
here unchanged.
"""
import json
from pathlib import Path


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
                pass  # base not in dump -- resolve what we can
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
