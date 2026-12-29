"""The screen shown while changing zones.

"TransitionStart" creates the Scaleform "Transition" movie and "TransitionEnd" fades
it out over 26 frames once the zone has already loaded. With the start handler
returning early no movie exists, so the world appears as soon as it is ready.
"""
import struct

from .memory import PirateMemoryError

PATCH = bytes.fromhex("31c0c3")      # xor eax,eax ; ret
PROLOGUE = bytes.fromhex("6aff68")   # push -1 ; push <seh handler>


def _hexpat(data: bytes) -> str:
    return " ".join(f"{b:02x}" for b in data)


class TransitionSkip:
    def __init__(self, memory):
        self.memory = memory
        self._handler = None
        self._patched = False

    def locate(self) -> int:
        if self._handler is None:
            self._handler = self._find_handler()
        return self._handler

    def _find_handler(self) -> int:
        mem = self.memory
        base, size = mem.module_range()
        movie_names = [h + 1 for h in mem.scan(_hexpat(b"\0Transition\0"), limit=64)]
        found = set()
        for name in (h + 1 for h in mem.scan(_hexpat(b"\0TransitionStart\0"), limit=64)):
            # command registration: push <name> ; lea ecx,[esp+x] ; mov ebp,<handler>
            for site in mem.scan(f"68 {_hexpat(struct.pack('<I', name))} 8d 4c 24 ?? bd ?? ?? ?? ??", limit=4):
                handler = struct.unpack("<I", mem.read_bytes(site + 10, 4))[0]
                if not base <= handler < base + size:
                    continue
                body = mem.read_bytes(handler, 0x120)
                if any(b"\x68" + struct.pack("<I", va) in body for va in movie_names):
                    found.add(handler)
        if len(found) != 1:
            raise PirateMemoryError(f"TransitionStart handler: {len(found)} candidates (need exactly 1)")
        return found.pop()

    @property
    def enabled(self) -> bool:
        return self._patched

    def enable(self):
        if self._patched:
            return
        handler = self.locate()
        head = self.memory.read_bytes(handler, len(PATCH))
        if head not in (PROLOGUE, PATCH):
            raise PirateMemoryError(f"TransitionStart handler {handler:#x} has unexpected bytes {head.hex()}")
        with self.memory.paused_outside((handler, 16)):
            self.memory.write_bytes(handler, PATCH)
        self._patched = True

    def disable(self):
        if not self._patched:
            return
        with self.memory.paused_outside((self._handler, 16)):
            self.memory.write_bytes(self._handler, PROLOGUE)
        self._patched = False
