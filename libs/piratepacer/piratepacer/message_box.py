"""The client's message box, which it uses for warnings and for all kinds of questions.

Only two kinds are answered here, told apart by the functions behind their choices,
which works in every language: whether to leave a dungeon and lose the progress in it,
and the ones that only tell something, like a full bank.
"""
import struct

from .memory import PirateMemoryError, resolve_unique
from .notices import CLOSING
from .scaleform import callee, guarded, movie_name, operand, reach_movie

MOVIE_NAME = "MessageBox"
INTERFACE = "MessageBoxInterface"

# What "yes" calls: it tells the server that leaving is fine.
CONFIRM_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 4C 56 57 A1 ?? ?? ?? ?? 33 C4 50 8D 44 24 58 "
    "64 A3 00 00 00 00 8B F1 E8 ?? ?? ?? ?? 6A 10 8D 4C 24 2C E8 ?? ?? ?? ?? 68"
)
MESSAGE_AT = 0x37
MESSAGE = b"MSG_EXITCONFIRMTELEPORT\0"

# From the function's use of the "Dialog" movie; it answers message boxes as well.
INTERFACE_CALL = 0xA9
CHOOSE_CALL = 0xB6

CHOICES = 0x44         # of MessageBoxInterface
CHOICE_SIZE = 44
MAX_CHOICES = 8
CHOICE_DELEGATE = 28   # after its text; none on the "OK" the client adds to a box without choices
DELEGATE_FUNCTION = 0x28


class MessageBox:
    def __init__(self, memory, movies, classes):
        self.memory = memory
        self.movies = movies
        self.classes = classes
        self._layout = None

    def locate(self) -> dict:
        if self._layout is None:
            m = self.memory
            confirm = resolve_unique(m, CONFIRM_PATTERN, "leaving a dungeon")
            if m.read_bytes(m.read_u32(operand(m, confirm + MESSAGE_AT, "68")), len(MESSAGE)) != MESSAGE:
                raise PirateMemoryError("leaving a dungeon has changed")
            lookup = self.movies.locate()["lookup"]
            self._layout = {"confirm": confirm, "get_box": callee(m, lookup + INTERFACE_CALL),
                            "choose": callee(m, lookup + CHOOSE_CALL)}
        return self._layout

    def find_warning(self):
        """What ``accept`` needs if a box is open that can only be dismissed, or None."""
        box, begin, delegates = self._open()
        return (box, begin) if delegates == [0] else None

    def find_exit(self):
        """What ``accept`` needs if the question about leaving a dungeon is open, or None."""
        box, begin, delegates = self._open()
        if len(delegates) != 2 or not delegates[0]:
            return None
        function = self.memory.read_u32(delegates[0] + DELEGATE_FUNCTION)
        return (box, begin) if function == self.locate()["confirm"] else None

    def _open(self) -> tuple:
        """(message box, start of its choices, what each choice calls)"""
        nothing = 0, 0, []
        m = self.memory
        movie = self.movies.find(MOVIE_NAME)[0]
        if not movie or m.read_u8(movie + CLOSING):
            return nothing
        box = next((i for i in self.movies.interfaces(movie) if INTERFACE in self.classes.of(i)), 0)
        if not box:
            return nothing
        begin, end = struct.unpack("<II", m.read_bytes(box + CHOICES, 8))
        if not begin or not 0 < end - begin <= MAX_CHOICES * CHOICE_SIZE:
            return nothing
        return box, begin, [m.read_u32(c + CHOICE_DELEGATE) for c in range(begin, end, CHOICE_SIZE)]

    def accept(self, found, site: int, site_len: int):
        """Press the first choice of a box found above, if that one is still open."""
        with movie_name(self.memory, MOVIE_NAME) as name:
            self.memory.one_shot(site, site_len, _accept_code(
                {**self.movies.locate(), **self.locate()}, self.movies.camera.game_client_global, name, *found))


def _accept_code(at, client_global, name, box, begin) -> bytes:
    def u32(value):
        return struct.pack("<I", value)

    return guarded(reach_movie(at, client_global, name) + [
        (b"\x8b\xc8\xb8" + u32(at["get_box"]) + b"\xff\xd0\x3d" + u32(box), b"\x75"),
        (b"\x81\x3d" + u32(box + CHOICES) + u32(begin), b"\x75"),
    ], b"\x6a\x00\x8b\xc8\xb8" + u32(at["choose"]) + b"\xff\xd0")  # push 0; mov ecx, eax; call choose
