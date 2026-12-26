"""Find the client's Scaleform movies (dialogue, combat, ...) by name.

Pirate101 draws most of its interface in Scaleform, outside the window tree. Each
movie carries the C++ interface object its buttons call into, which in turn leads
to the game state behind it.
"""
import struct
from contextlib import contextmanager

from .memory import PirateMemoryError, resolve_unique

# The client's own "press the default button" action, which looks up the "Dialog"
# movie and its interface.
LOOKUP_PATTERN = (
    "8B CD C7 44 24 5C 01 00 00 00 E8 ?? ?? ?? ?? 8D 4C 24 18 8B F0 89 5C 24 58 FF 15 ?? ?? ?? ?? "
    "85 F6 74 4D 8B CE E8 ?? ?? ?? ?? 8B F8 85 FF 74 40 8B CF E8 ?? ?? ?? ?? 8B F0 85 F6 74 24 E8"
)
FIND_MOVIE_CALL = 0x0A
GET_INTERFACE_CALL = 0x25
VIEW_LOAD = -0x6F  # mov ebp,[eax+view], earlier in the same function

STRING_TEXT = 4  # the client's std::string objects start with a proxy pointer
LIST_NODE_VALUE = 8
MAP_NODE_NIL = 0x31  # in a movie's std::map of names to interfaces
MAX_NODES = 512  # a list changing under us must not loop forever


def operand(memory, address: int, opcode: str) -> int:
    """Address of the operand after ``opcode``, checked so that a rebuilt client
    fails instead of being misread."""
    expected = bytes.fromhex(opcode)
    if memory.read_bytes(address, len(expected)) != expected:
        raise PirateMemoryError(f"unexpected code at {address:#x}")
    return address + len(expected)


def callee(memory, address: int) -> int:
    return (address + 5 + memory.read_u32(operand(memory, address, "E8"))) & 0xFFFFFFFF


def list_nodes(memory, head: int) -> list:
    nodes = []
    node = memory.read_ptr(head)
    while node and node != head and len(nodes) < MAX_NODES:
        nodes.append(node)
        node = memory.read_ptr(node)
    return nodes


@contextmanager
def movie_name(memory, name: str):
    """A std::string in the client, for ``reach_movie``, followed by a free u32."""
    text = memory.allocate(32)
    try:
        raw = name.encode()
        memory.write_bytes(text, bytes(STRING_TEXT) + raw.ljust(16, b"\0") + struct.pack("<II", len(raw), 15))
        yield text
    finally:
        memory.free(text)


def _u32(value: int) -> bytes:
    return struct.pack("<I", value)


def _call(function: int) -> bytes:
    return b"\xb8" + _u32(function) + b"\xff\xd0"  # mov eax, fn; call eax


def reach_movie(at, client_global: int, name: int) -> list:
    """Steps for ``guarded`` that leave the named movie in eax."""
    return [
        (b"\x8b\x0d" + _u32(client_global) + b"\x85\xc9", b"\x74"),  # client
        (b"\x8b\x89" + _u32(at["view"]) + b"\x85\xc9", b"\x74"),     # view
        (b"\x68" + _u32(name) + _call(at["find_movie"]) + b"\x85\xc0", b"\x74"),
    ]


def guarded(steps: list, code: bytes) -> bytes:
    """``code`` behind (test, jump) steps, any of which skips the rest when it fails."""
    for body, jump in reversed(steps):
        if len(code) > 127:  # out of a short jump's reach
            jump = b"\x0f" + bytes([jump[0] + 0x10]) + _u32(len(code))
        else:
            jump += bytes([len(code)])
        code = body + jump + code
    return code


class MovieFinder:
    def __init__(self, memory, camera):
        self.memory = memory
        self.camera = camera  # knows the way to the game client
        self._layout = None

    def locate(self) -> dict:
        if self._layout is None:
            m = self.memory
            lookup = resolve_unique(m, LOOKUP_PATTERN, "movie lookup")
            find_movie = callee(m, lookup + FIND_MOVIE_CALL)
            get_interface = callee(m, lookup + GET_INTERFACE_CALL)
            self._layout = {
                "lookup": lookup,
                "find_movie": find_movie,
                "get_interface": get_interface,
                "view": m.read_u32(operand(m, lookup + VIEW_LOAD, "8B A8")),
                "movies": m.read_u8(operand(m, find_movie, "8B 41")),
                "movie_name": m.read_u32(operand(m, find_movie + 0x31, "05")),
                "interfaces": m.read_u8(operand(m, get_interface + 0x0E, "8D 7E")) + 4,
                "interface": m.read_u8(operand(m, get_interface + 0x54, "8B 4B")),
            }
        return self._layout

    def _movies(self) -> list:
        at, m = self.locate(), self.memory
        client = self.camera.game_client()
        view = client and m.read_ptr(client + at["view"])
        if not view:
            return []
        return [m.read_ptr(n + LIST_NODE_VALUE) for n in list_nodes(m, m.read_ptr(view + at["movies"]))]

    def interfaces(self, movie: int) -> list:
        """All the interface objects of a movie."""
        at, m = self.locate(), self.memory
        head = m.read_ptr(movie + at["interfaces"])
        found, pending = {}, [m.read_ptr(head + 4)]
        while pending and len(found) < MAX_NODES:
            node = pending.pop()
            if not node or node in found or m.read_u8(node + MAP_NODE_NIL):
                continue
            found[node] = m.read_ptr(node + at["interface"])
            pending += [m.read_ptr(node), m.read_ptr(node + 8)]
        return [interface for interface in found.values() if interface]

    def find_interface(self, class_name: str, classes) -> int:
        """The loaded interface object of this class, or 0."""
        for movie in self._movies():
            try:
                for interface in self.interfaces(movie):
                    if class_name in classes.of(interface):
                        return interface
            except PirateMemoryError:
                continue
        return 0

    def find(self, name: str):
        """(movie, interface) of the named movie, or (0, 0) if it is not loaded."""
        at, m = self.locate(), self.memory
        for movie in self._movies():
            try:
                found = m.read_std_string(movie + at["movie_name"] + STRING_TEXT)
            except PirateMemoryError:
                continue
            if found == name:
                interfaces = list_nodes(m, m.read_ptr(movie + at["interfaces"]))
                return movie, m.read_ptr(interfaces[0] + at["interface"]) if interfaces else 0
        return 0, 0
