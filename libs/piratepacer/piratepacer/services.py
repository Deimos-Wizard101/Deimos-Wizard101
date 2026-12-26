"""The menu of options that some things open when used, such as a dungeon's sigil
offering to enter now or to find a team. It is a Scaleform movie; the client's own
click handler is what gets called here, so no input is sent."""
import struct

from .memory import resolve_unique
from .scaleform import guarded, movie_name, reach_movie

MOVIE_NAME = "Services"
ENTER_NOW = "DungeonSigilOption"  # "Find A Team" is DungeonQueueOption
RESUME = "DungeonReturnOption"      # back into the dungeon the player left or was defeated in
QUEST = "GoalEntry"               # a quest that somebody has something to say about
QUEST_ID = 0xC0
OPTION_ENABLED = 0x24             # ServiceOptionBase.m_bEnabled
# Long dungeons warn first how long they take. The warning wraps the actual option.
WARNING = "ConfirmOption"
WARNED_ABOUT = 0x148              # ConfirmOption.m_optionToConfirm
WARNING_TEXT = 0xC0               # its text's key, a std::string
# "You will lose all progress in your prior dungeon." Never accepted.
LOSES_PROGRESS = "Dungeon_Sigil_ExistingClusterConfirm"

# ServiceDisplayInterface's OnOptionClick(index).
CLICK_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 28 56 57 A1 ?? ?? ?? ?? 33 C4 50 "
    "8D 44 24 34 64 A3 00 00 00 00 8B F1 8B 7C 24 44 85 FF 0F 8C ?? ?? ?? ?? 8B 4E ?? 85 C9 75 04"
)
OPTIONS_AT = 0x35
PICKED = 28  # after the name in the block movie_name makes
CHOSEN_AT = 0xDF  # mov byte ptr [esi+chosen],1


class ServiceMenu:
    def __init__(self, memory, movies, classes):
        self.memory = memory
        self.movies = movies
        self.classes = classes
        self._layout = None

    def locate(self) -> dict:
        if self._layout is None:
            m = self.memory
            click = resolve_unique(m, CLICK_PATTERN, "menu option click")
            if m.read_bytes(click + CHOSEN_AT, 2) != b"\xc6\x46":
                raise ValueError("menu option click has changed")
            self._layout = {"click": click, "options": m.read_u8(click + OPTIONS_AT),
                            "chosen": m.read_u8(click + CHOSEN_AT + 2)}
        return self._layout

    def find(self, kind: str, quest_id: int = 0):
        """What ``pick`` needs for an option that is there and enabled, or None:
        (menu, start of its options, index, option, whether it warns first)."""
        menu = self.movies.find(MOVIE_NAME)[1]
        if not menu:
            return None
        at, m = self.locate(), self.memory
        begin, end = struct.unpack("<II", m.read_bytes(menu + at["options"], 8))
        if not begin or not 0 < end - begin <= 64 * 8 or m.read_u8(menu + at["chosen"]):
            return None
        for index in range((end - begin) // 8):
            option = m.read_ptr(begin + index * 8)
            if not option or not m.read_u8(option + OPTION_ENABLED):
                continue
            classes = self.classes.of(option)
            if kind in classes and (not quest_id or m.read_u64(option + QUEST_ID) == quest_id):
                return menu, begin, index, option, False
            if WARNING in classes:
                inner = m.read_ptr(option + WARNED_ABOUT)
                if inner and kind in self.classes.of(inner) and not self._loses_progress(option):
                    return menu, begin, index, option, True
        return None

    def _loses_progress(self, option: int) -> bool:
        return self.memory.read_std_string(option + WARNING_TEXT) == LOSES_PROGRESS

    def pick(self, found, site: int, site_len: int) -> bool:
        """Click an option from ``find``, going past its warning as the client does
        for a player who turned those off. False if that menu was no longer open."""
        m = self.memory
        with movie_name(m, MOVIE_NAME) as name:
            m.write_u32(name + PICKED, 0)
            m.one_shot(site, site_len, _pick_code(
                {**self.movies.locate(), **self.locate()}, self.movies.camera.game_client_global, name, *found))
            return m.read_u32(name + PICKED) != 0


def _pick_code(at, client_global, name, menu, begin, index, option, warns) -> bytes:
    def u32(value):
        return struct.pack("<I", value)

    slot = begin + index * 8  # a shared pointer
    click = b"\xb9" + u32(menu) + b"\x6a" + bytes([index]) + b"\xb8" + u32(at["click"]) + b"\xff\xd0"
    if warns:
        # The menu holds the actual option while it is clicked.
        words = (0, 4)
        click = (b"".join(b"\xff\x35" + u32(slot + w) for w in words)
                 + b"".join(b"\xa1" + u32(option + WARNED_ABOUT + w) + b"\xa3" + u32(slot + w) for w in words)
                 + click + b"".join(b"\x8f\x05" + u32(slot + w) for w in reversed(words)))
    return guarded(reach_movie(at, client_global, name) + [
        (b"\x8b\x40" + bytes([at["interfaces"]]) + b"\x8b\x00"                     # the movie's first interface
         + b"\x81\x78" + bytes([at["interface"]]) + u32(menu), b"\x75"),
        (b"\x81\x3d" + u32(menu + at["options"]) + u32(begin), b"\x75"),
        (b"\x81\x3d" + u32(slot) + u32(option), b"\x75"),
        (b"\x80\x3d" + u32(menu + at["chosen"]) + b"\0", b"\x75"),
    ], click + b"\xc6\x05" + u32(name + PICKED) + b"\x01")
