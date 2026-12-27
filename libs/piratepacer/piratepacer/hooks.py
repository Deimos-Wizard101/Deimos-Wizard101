"""Base-pointer hooks for the 32-bit Pirate101 client.

Each hook finds one code site by signature, captures a register into a 4-byte
scratch slot the game itself writes (`mov [slot], reg`), and leaves the displaced
instructions + jump-back to zhol's `install_hook`. Signatures and the register
semantics were verified by disassembly against Pirate.exe r816418; where an
operand moved between revisions the hook reads it from the matched bytes
instead of hardcoding it.
"""
import struct
import time

from .memory import PirateMemoryError

MOV_ABS_FROM = {"eax": b"\xa3", "ecx": b"\x89\x0d", "edx": b"\x89\x15",
                "ebx": b"\x89\x1d", "esi": b"\x89\x35", "edi": b"\x89\x3d",
                "ebp": b"\x89\x2d"}


def mov_abs(reg: str, addr: int) -> bytes:
    return MOV_ABS_FROM[reg] + struct.pack("<I", addr)


class HookSpec:
    name = ""
    pattern = ""
    site_offset = 0        # from the match start to the first displaced byte
    replaced_len = 5       # whole instructions >= 5 bytes
    register = "esi"
    slot_size = 4

    def __init__(self):
        self.match = None
        self.matched = b""
        self.site = None
        self.slot = None
        self.handle = None

    def locate(self, source):
        hits = source.scan(self.pattern, limit=4)
        if not hits:
            hits = self._repair_stale(source)
        if len(hits) != 1:
            raise PirateMemoryError(
                f"{self.name}: signature matched {len(hits)} times (need exactly 1)"
            )
        self.match = hits[0]
        self.matched = source.read_bytes(self.match, len(self.pattern.split()))
        self.site = self.match + self.site_offset
        self.on_located()
        return self.site

    def on_located(self):
        pass

    def _repair_stale(self, source):
        """A previous session that died without unhooking leaves our `E9 rel32`
        over the site, so the signature no longer matches. Find the site with
        the displaced bytes wildcarded, follow the jump into zhol's cave (laid
        out [shellcode][original bytes][E9 back]) and restore the original bytes.
        Returns the match list to use (empty if nothing repairable was found)."""
        if not hasattr(source, "write_bytes"):
            return []
        parts = self.pattern.split()
        lo, hi = self.site_offset, self.site_offset + self.replaced_len
        masked = " ".join("??" if lo <= i < hi else b for i, b in enumerate(parts))
        repairable = []
        for hit in source.scan(masked, limit=256):
            site = hit + self.site_offset
            try:
                head = source.read_bytes(site, 5)
                if head[0] != 0xE9:
                    continue
                cave = site + 5 + struct.unpack("<i", head[1:5])[0]
                blob = source.read_bytes(cave, 64)
            except PirateMemoryError:
                continue
            back = site + self.replaced_len
            original = None
            for i in range(self.replaced_len, len(blob) - 5):
                if blob[i] == 0xE9 and cave + i + 5 + struct.unpack_from("<i", blob, i + 1)[0] == back:
                    original = blob[i - self.replaced_len:i]
                    break
            if original is None:
                continue
            if all(b in ("?", "??") or original[k] == int(b, 16) for k, b in enumerate(parts[lo:hi])):
                repairable.append((site, original))
        if len(repairable) != 1:
            return []
        site, original = repairable[0]
        with source.paused_outside((site, self.replaced_len)):
            source.write_bytes(site, original)
        return source.scan(self.pattern, limit=4)

    def shellcode(self) -> bytes:
        return mov_abs(self.register, self.slot)

    def install(self, memory):
        if self.site is None:
            self.locate(memory)
        self.slot = memory.allocate(self.slot_size)
        memory.write_bytes(self.slot, bytes(self.slot_size))
        self.handle = memory.install_hook(self.site, self.shellcode(), self.replaced_len)

    def remove(self, memory):
        if self.handle is not None:
            try:
                self.handle.unhook()
            except Exception:
                pass
            self.handle = None
        if self.slot is not None:
            memory.free(self.slot)
            self.slot = None

    def value(self, memory) -> int:
        return memory.read_u32(self.slot) if self.slot else 0


class PlayerHook(HookSpec):
    """MovementBehavior::tick entry: `push esi; mov esi,ecx; push edi;
    mov edi,[esi+24h]; test edi,edi; je ...`. ESI = MovementBehavior (the
    "client object"); [esi+0x24] = the player ClientObject."""
    name = "player"
    pattern = ("56 8B F1 57 8B 7E ?? 85 FF 74 ?? E8 ?? ?? ?? ?? 50 8B 07 8B 10 8B CF "
               "FF D2 8B C8 E8 ?? ?? ?? ?? 84 C0 75 02")
    site_offset = 3      # push edi
    replaced_len = 6     # push edi (1) + mov edi,[esi+disp8] (3) + test edi,edi (2)
    register = "esi"
    slot_size = 8        # the MovementBehavior, then a count of its ticks
    TICK_TIMEOUT = 0.5

    def shellcode(self) -> bytes:
        # The displaced `test` sets the flags again after this inc.
        return super().shellcode() + b"\xff\x05" + struct.pack("<I", self.slot + 4)

    def live_value(self, memory) -> int:
        """The MovementBehavior the game is ticking right now. The captured pointer
        outlives a zone change but the object does not, and writing to it then
        corrupts whatever the game has put there."""
        if not self.slot:
            return 0
        before = memory.read_u32(self.slot + 4)
        deadline = time.monotonic() + self.TICK_TIMEOUT
        while memory.read_u32(self.slot + 4) == before:
            if time.monotonic() >= deadline:
                return 0
            time.sleep(0.002)
        return self.value(memory)

    def on_located(self):
        self.player_offset = self.matched[6]   # disp8 of `mov edi,[esi+XX]`


class QuestHook(HookSpec):
    """`fld dword [esi+disp32]; fstp [esp]; call ...; cmp byte [esi+..],0`
    inside QuestHelper's update. ESI = the QuestHelper; the fld reads the
    helper's cached player position, and the quest goal Vector3D sits 0x14
    bytes before it (live-verified r816418: goal @0xB74, player copy @0xB88)."""
    name = "quest"
    pattern = "D9 86 ?? ?? ?? ?? D9 1C 24 E8 ?? ?? ?? ?? 80 BE"
    site_offset = 0
    replaced_len = 6     # fld dword [esi+disp32]
    register = "esi"

    def on_located(self):
        self.position_offset = struct.unpack_from("<I", self.matched, 2)[0] - 0x14


class RootWindowHook(HookSpec):
    """`mov esi,ecx; mov ecx,[esi+disp32]; test ecx,ecx; jne ...; xor al,al;
    jmp ...; mov eax,[ecx]`. ECX = the window manager. The Root window pointer
    is at manager+0xAC (live-verified); the instruction's own displacement is a
    neighbouring member, kept only as a fallback candidate."""
    ROOT_OFFSET = 0xAC
    name = "root_window"
    pattern = "8B F1 8B 8E ?? 00 00 00 85 C9 75 ?? 32 C0 E9 ?? ?? ?? ?? 8B 01"
    site_offset = 0
    replaced_len = 8     # mov esi,ecx (2) + mov ecx,[esi+disp32] (6)
    register = "ecx"

    def on_located(self):
        self.disp_offset = struct.unpack_from("<I", self.matched, 4)[0]
        self.root_offset = self.ROOT_OFFSET

    def root_candidates(self):
        seen = []
        for off in (self.ROOT_OFFSET, self.disp_offset + 8, self.disp_offset, self.disp_offset + 4, self.disp_offset + 12):
            if off not in seen:
                seen.append(off)
        return seen


class LootNoticeHook(HookSpec):
    """Entry of a listener for the client's "item gained" UI events, made to return
    at once. The inventory has its own listeners, so items still arrive."""
    replaced_len = 7     # push -1 (2) + push imm32 (5)

    def shellcode(self) -> bytes:
        return b"\x33\xc0\xc2\x04\x00"  # xor eax,eax; ret 4


class ItemPopupHook(LootNoticeHook):
    name = "item_popup"
    pattern = ("6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 14 53 55 56 57 A1 ?? ?? ?? ?? 33 C4 50 "
               "8D 44 24 28 64 A3 00 00 00 00 8B F9 89 7C 24 14 8B 74 24 38 8D 44 24 20 50 68 ?? ?? ?? ?? "
               "8B CE E8")


class ItemChatHook(LootNoticeHook):
    name = "item_chat"
    pattern = ("6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 81 EC A0 01 00 00 A1 ?? ?? ?? ?? 33 C4 "
               "89 84 24 9C 01 00 00 53 56 57 A1 ?? ?? ?? ?? 33 C4 50 8D 84 24 B0 01 00 00 "
               "64 A3 00 00 00 00 A1")


class ItemStackHook(LootNoticeHook):
    """Popup and chat line for more of an item already held."""
    name = "item_stack"
    pattern = ("6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 81 EC AC 01 00 00 A1 ?? ?? ?? ?? 33 C4 "
               "89 84 24 A8 01 00 00 55 56 57 A1 ?? ?? ?? ?? 33 C4 50 8D 84 24 BC 01 00 00 "
               "64 A3 00 00 00 00 89 4C 24 28")


# Installed only while loot notices are off.
LOOT_NOTICE_HOOKS = (ItemPopupHook, ItemChatHook, ItemStackHook)
ALL_HOOKS = (PlayerHook, QuestHook, RootWindowHook)
REQUIRED_HOOKS = ("player",)
