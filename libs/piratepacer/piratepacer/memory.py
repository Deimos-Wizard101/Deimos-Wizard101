"""32-bit memory access for the Pirate101 client, on top of zhol.

Pirate.exe is an x86 (PE32) image: pointers are 4 bytes, MSVC std::string is
24 bytes (16-byte SSO buffer, size, capacity) and absolute addresses fit in a
rel32-free `mov [abs32], reg`. Everything here is synchronous; the client layer
wraps calls for the asyncio backend.
"""
import re
import struct
import sys
import time
from contextlib import contextmanager

from loguru import logger

from . import GAME_EXE


PAUSE_TIMEOUT = 1.0  # seconds to keep retrying before patching regardless


class PirateMemoryError(Exception):
    pass


def compile_pattern(pattern: str) -> re.Pattern:
    """IDA-style "E8 ?? ?? ?? ?? 8B" -> regex over raw bytes."""
    out = b""
    for part in pattern.split():
        if part in ("?", "??"):
            out += b"."
        else:
            out += re.escape(bytes([int(part, 16)]))
    return re.compile(out, re.DOTALL)


class ByteSource:
    """Minimal read interface: a live process or an on-disk image (for tests)."""

    def read_bytes(self, addr: int, size: int) -> bytes:
        raise NotImplementedError

    def module_range(self):
        raise NotImplementedError

    def scan(self, pattern: str, limit: int = 16) -> list:
        base, size = self.module_range()
        rx = compile_pattern(pattern)
        data = self.read_bytes(base, size)
        return [base + m.start() for m in rx.finditer(data)][:limit]


    def read_u8(self, addr: int) -> int:
        return self.read_bytes(addr, 1)[0]

    def read_u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read_bytes(addr, 4))[0]


def resolve_unique(source, pattern: str, what: str) -> int:
    hits = source.scan(pattern, limit=4)
    if len(hits) != 1:
        raise PirateMemoryError(
            f"{what}: signature matched {len(hits)} times (need exactly 1)"
        )
    return hits[0]


class PirateMemory(ByteSource):
    def __init__(self, pid: int):
        import zhol

        self.pid = pid
        self.process = zhol.Process.open(pid)
        self._module = None

    def module_range(self):
        if self._module is None:
            for name, base, size in self.process.modules():
                if name.lower() == GAME_EXE.lower():
                    self._module = (base, size)
                    break
            else:
                raise PirateMemoryError(f"{GAME_EXE} module not found in pid {self.pid}")
        return self._module

    def scan(self, pattern: str, limit: int = 16) -> list:
        base, size = self.module_range()
        hits = self.process.pattern_scan(pattern, base, size)
        return [base + h for h in hits][:limit]

    def read_bytes(self, addr: int, size: int) -> bytes:
        if not addr:
            raise PirateMemoryError("null pointer read")
        try:
            return bytes(self.process.read_bytes(addr, size))
        except RuntimeError as e:
            raise PirateMemoryError(str(e)) from e

    def read_i32(self, addr: int) -> int:
        return struct.unpack("<i", self.read_bytes(addr, 4))[0]

    def read_u64(self, addr: int) -> int:
        return struct.unpack("<Q", self.read_bytes(addr, 8))[0]

    def read_f32(self, addr: int) -> float:
        return struct.unpack("<f", self.read_bytes(addr, 4))[0]

    def read_f64(self, addr: int) -> float:
        return struct.unpack("<d", self.read_bytes(addr, 8))[0]

    def read_vec3(self, addr: int):
        return struct.unpack("<fff", self.read_bytes(addr, 12))

    read_ptr = ByteSource.read_u32

    def read_std_string(self, addr: int, max_len: int = 1024) -> str:
        """MSVC x86 std::string: buf/ptr @0, size @0x10, capacity @0x14."""
        raw = self.read_bytes(addr, 24)
        size, cap = struct.unpack_from("<II", raw, 16)
        if size > max_len or cap < size or cap > 0x7FFFFFFF:
            raise PirateMemoryError(f"implausible std::string at {addr:#x}")
        if cap >= 16:
            ptr = struct.unpack_from("<I", raw, 0)[0]
            data = self.read_bytes(ptr, size) if size else b""
        else:
            data = raw[:size]
        return data.decode("utf-8", errors="replace")

    def read_std_wstring(self, addr: int, max_len: int = 1 << 20) -> str:
        """MSVC x86 std::wstring: like std::string, but 7 characters fit inline."""
        raw = self.read_bytes(addr, 24)
        size, cap = struct.unpack_from("<II", raw, 16)
        if size > max_len or cap < size or cap > 0x7FFFFFFF:
            raise PirateMemoryError(f"implausible std::wstring at {addr:#x}")
        if cap >= 8:
            ptr = struct.unpack_from("<I", raw, 0)[0]
            data = self.read_bytes(ptr, size * 2) if size else b""
        else:
            data = raw[:size * 2]
        return data.decode("utf-16-le", errors="replace")

    def write_bytes(self, addr: int, data: bytes):
        self.process.write_bytes(addr, data)

    def write_u32(self, addr: int, value: int):
        self.write_bytes(addr, struct.pack("<I", value & 0xFFFFFFFF))

    def write_f32(self, addr: int, value: float):
        self.write_bytes(addr, struct.pack("<f", value))

    def write_vec3(self, addr: int, xyz):
        self.write_bytes(addr, struct.pack("<fff", *xyz))

    def allocate(self, size: int) -> int:
        return self.process.allocate(size)

    def free(self, addr: int):
        try:
            self.process.free(addr)
        except Exception:
            pass

    @contextmanager
    def paused_outside(self, *ranges):
        """Hold the client still, with no thread inside any (address, size) range.

        A thread stopped partway through instructions that are then replaced would
        carry on in the middle of the new ones and crash the client."""
        if sys.platform == "darwin":
            # Thread positions are not available there (see zhol).
            yield
            return
        deadline = time.monotonic() + PAUSE_TIMEOUT
        try:
            while True:
                self.process.suspend()
                inside = any(start <= ip < start + size
                             for ip in self.process.instruction_pointers()
                             for start, size in ranges)
                if not inside:
                    break
                if time.monotonic() >= deadline:
                    logger.warning("Pirate101: a thread would not leave the code being patched")
                    break
                self.process.resume()
                time.sleep(0.001)
            yield
        finally:
            self.process.resume()

    def install_hook(self, site: int, shellcode: bytes, replaced_len: int):
        with self.paused_outside((site, replaced_len)):
            handle = self.process.install_hook(site, shellcode, replaced_len, True)
        # zhol's cave: the shellcode, the displaced bytes and the jump back.
        cave = (handle.cave_addr, len(shellcode) + replaced_len + 5)
        return Hook(self, handle, (site, replaced_len), cave)

    def one_shot_thiscall(self, site: int, site_len: int, function: int,
                          this: int, timeout: float = 5.0, args=()):
        """Call ``function(this, *args)`` once on whichever game thread reaches ``site``."""
        self.one_shot(site, site_len, _thiscall(function, this, args), timeout)

    def one_shot(self, site: int, site_len: int, code: bytes, timeout: float = 5.0):
        """Run ``code`` once on whichever game thread reaches ``site``.

        zhol's own rpc_via_hijack builds an x86-64 trampoline, so a 32-bit client
        needs this instead: a guarded payload on an ordinary hook that acts on
        one pass and then stands down. ``site`` must be free -- installing over a
        site this process has already hooked would chain onto that hook's jump.
        """
        flag = self.allocate(8)
        hook = None
        try:
            self.write_bytes(flag, bytes(8))
            hook = self.install_hook(site, _one_shot_payload(flag, code), site_len)
            self.write_bytes(flag, b"\x01")
            deadline = time.monotonic() + timeout
            while self.read_u8(flag) != 2:
                if time.monotonic() >= deadline:
                    raise PirateMemoryError(
                        "timed out waiting for the game thread to reach the call site"
                    )
                time.sleep(0.01)
        finally:
            # A payload still running owns the cave and the stack frame it made;
            # reclaiming either would take the client down with it. A process
            # that died mid-call leaves nothing to reclaim either.
            try:
                running = self.read_u8(flag) == 3
            except Exception:
                running = True
            if not running:
                if hook is not None:
                    hook.unhook()
                self.free(flag)


class Hook:
    """An installed hook, removed only once no thread is running through it."""

    def __init__(self, memory, handle, site, cave):
        self.memory = memory
        self.handle = handle
        self.ranges = (site, cave)

    def unhook(self):
        with self.memory.paused_outside(*self.ranges):
            self.handle.unhook()


def _thiscall(function: int, this: int, args=()) -> bytes:
    return (
        b"".join(b"\x68" + struct.pack("<I", a & 0xFFFFFFFF)   # push arg; the callee pops
                 for a in reversed(args))
        + b"\xb9" + struct.pack("<I", this)                    # mov ecx, this
        + b"\xb8" + struct.pack("<I", function) + b"\xff\xd0"   # mov eax, fn; call eax
    )


def _one_shot_payload(flag: int, code: bytes) -> bytes:
    """Runs on every pass, acts only while armed. Flag: 1 armed, 3 running
    (re-entry has to be blocked -- the callee can pump the UI), 2 done."""
    body = (
        b"\xc6\x05" + struct.pack("<I", flag) + b"\x03"        # mov byte [flag],3
        + code
        + b"\xc6\x05" + struct.pack("<I", flag) + b"\x02"      # mov byte [flag],2
    )
    return (
        b"\x9c\x60"                                            # pushfd; pushad
        + b"\x80\x3d" + struct.pack("<I", flag) + b"\x01"      # cmp byte [flag],1
        + b"\x0f\x85" + struct.pack("<I", len(body))           # jne past body
        + body
        + b"\x61\x9d"                                          # popad; popfd
    )


class ImageSource(ByteSource):
    """Reads from a PE32 file as if it were mapped at its preferred base.
    Used to validate signatures offline, against the installed Pirate.exe."""

    def __init__(self, path):
        self.path = str(path)
        with open(self.path, "rb") as f:
            self.data = f.read()
        d = self.data
        off = struct.unpack_from("<I", d, 0x3C)[0]
        nsec = struct.unpack_from("<H", d, off + 6)[0]
        optsz = struct.unpack_from("<H", d, off + 20)[0]
        magic = struct.unpack_from("<H", d, off + 24)[0]
        if magic != 0x10B:
            raise PirateMemoryError("expected a PE32 (32-bit) image")
        self.base = struct.unpack_from("<I", d, off + 24 + 28)[0]
        self.size = struct.unpack_from("<I", d, off + 24 + 56)[0]
        so = off + 24 + optsz
        self.sections = []
        for i in range(nsec):
            s = d[so + 40 * i: so + 40 * i + 40]
            vs, va, rs, ro = struct.unpack_from("<IIII", s, 8)
            self.sections.append((va, vs, ro, rs))
        self.image = bytearray(self.size)
        for va, vs, ro, rs in self.sections:
            n = min(rs, self.size - va)
            self.image[va:va + n] = d[ro:ro + n]

    def module_range(self):
        return (self.base, self.size)

    def read_bytes(self, addr: int, size: int) -> bytes:
        rva = addr - self.base
        if rva < 0 or rva + size > self.size:
            raise PirateMemoryError(f"read outside image: {addr:#x}")
        return bytes(self.image[rva:rva + size])
