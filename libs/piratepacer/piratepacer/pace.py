"""How fast time runs in the zone the player is in.

A zone advances everything in it from a timer of its own, which scales each
frame's elapsed time by a multiplier the client leaves at 1. Changing that needs
no clock hooks, and the connection to the server keeps running on real time.
"""
import struct

from .memory import PirateMemoryError, resolve_unique

# ClientZone::Update -- `lea edi,[esi+timer]`, then the timer's own update.
ZONE_PATTERN = "D9 EE 53 56 8B F1 57 51 8D BE ?? ?? ?? ?? D9 1C 24 8B CF E8"
# Timer::Update -- `elapsed *= multiplier; delta = elapsed`.
SCALE_PATTERN = "89 46 ?? D8 4E ?? D9 5E ?? D9 EE D8 56 ??"

NORMAL = 1.0
MAX_SPEED = 20.0


class ZonePace:
    def __init__(self, memory):
        self.memory = memory
        self._offset = None
        self._changed = None  # the zone we last sped up

    def locate(self) -> dict:
        if self._offset is None:
            zone = resolve_unique(self.memory, ZONE_PATTERN, "zone timer")
            scale = resolve_unique(self.memory, SCALE_PATTERN, "timer multiplier")
            self._offset = (self.memory.read_u32(zone + 10)
                            + self.memory.read_u8(scale + 5))
        return {"multiplier": self._offset}

    def set(self, zone: int, speed: float):
        """Run ``zone`` at ``speed``. A zone we never sped up is left alone at 1."""
        if speed == NORMAL and zone != self._changed:
            return
        address = zone + self.locate()["multiplier"]
        current = self.memory.read_f32(address)
        if not 0 < current <= MAX_SPEED:
            raise PirateMemoryError(f"implausible zone timer multiplier {current}")
        if current != struct.unpack("<f", struct.pack("<f", speed))[0]:
            self.memory.write_f32(address, speed)
        self._changed = None if speed == NORMAL else zone
