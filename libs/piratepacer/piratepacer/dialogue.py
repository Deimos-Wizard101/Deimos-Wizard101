"""NPC dialogue: read the open conversation and press its buttons.

Pirate101 draws dialogue in a Scaleform movie named "Dialog", so none of it is in
the window tree. A controller object behind the movie holds the pages, and the
client's own button handlers act on that controller; they are what gets called
here, so no input is sent and the window needs no focus.
"""
import struct
from dataclasses import dataclass

from .memory import resolve_unique
from .scaleform import STRING_TEXT, callee, guarded, list_nodes, movie_name, operand, reach_movie

PRESS_RIGHT_CALL = 0x63  # in the function scaleform.LOOKUP_PATTERN finds

# The left button's handler; it differs from its siblings in the vtable slot called.
PRESS_LEFT_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 10 53 56 57 A1 ?? ?? ?? ?? 33 C4 50 "
    "8D 44 24 20 64 A3 00 00 00 00 8D 44 24 18 50 81 C1 ?? ?? ?? ?? E8 ?? ?? ?? ?? 8B 70 04 85 F6 "
    "8B 18 89 5C 24 10 89 74 24 14 74 0C 8D 4E 04 BA 01 00 00 00 F0 0F C1 11 8B 7C 24 1C 85 FF "
    "C7 44 24 28 00 00 00 00 74 2A 8D 47 04 83 C9 FF F0 0F C1 08 75 1E 8B 17 8B 42 04 8B CF FF D0 "
    "8D 4F 08 83 CA FF F0 0F C1 11 75 09 8B 07 8B 50 08 8B CF FF D2 85 DB 74 09 8B 03 8B 50 4C"
)
# QuestDialogController's finish: state, quest offer and kind.
FINISH_PATTERN = (
    "57 8B F9 83 7F ?? 02 74 68 83 BF ?? ?? ?? ?? 00 53 56 75 4C 8B 1D ?? ?? ?? ?? 8D B7 ?? ?? ?? ?? 68"
)
# ActorDialogController: the page after the current one.
NEXT_PAGE_PATTERN = (
    "8B 81 ?? ?? ?? ?? 8B 91 ?? ?? ?? ?? 53 8B 1D ?? ?? ?? ?? 56 8B 74 24 0C 89 06 8D 81 ?? ?? ?? ?? "
    "8B 0E 85 C9 57 8B 78 04 89 56 04"
)
# Decline is offered unless the quest says otherwise.
DECLINE_RULE_PATTERN = "8B 8F ?? ?? ?? ?? 8B 89 ?? ?? ?? ?? 83 F9 01 0F 95 C2 50 8B CB"
# QuestDialogController's constructor: the vtable.
QUEST_VTABLE_PATTERN = "C7 06 ?? ?? ?? ?? C7 46 2C ?? ?? ?? ?? C7 46 40 ?? ?? ?? ?? 88 9E 80 01 00 00 A1"
RIGHT_ENABLED_SLOT = 0x50  # vtable: mov al,[ecx+enabled]; ret

MOVIE_NAME = "Dialog"
STATE_OPEN = 1
CANNOT_DECLINE = 1


@dataclass(frozen=True)
class Dialogue:
    """One moment of an open conversation."""

    kind: str
    page: int
    pages: int
    can_advance: bool
    can_decline: bool  # the Decline button is on screen
    controller: int
    entry: int

    @property
    def is_confirmation(self) -> bool:
        """A prompt that charges the player gold when accepted."""
        return self.kind == "Confirm"


class DialogueReader:
    def __init__(self, memory, movies):
        self.memory = memory
        self.movies = movies
        self._layout = None

    def locate(self) -> dict:
        if self._layout is not None:
            return self._layout
        m = self.memory
        u32 = m.read_u32

        press_left = resolve_unique(m, PRESS_LEFT_PATTERN, "dialogue left button")
        finish = resolve_unique(m, FINISH_PATTERN, "dialogue state")
        next_page = resolve_unique(m, NEXT_PAGE_PATTERN, "dialogue pages")
        decline = resolve_unique(m, DECLINE_RULE_PATTERN, "dialogue decline rule")
        vtable = u32(resolve_unique(m, QUEST_VTABLE_PATTERN, "quest dialogue") + 2)
        enabled = u32(vtable + RIGHT_ENABLED_SLOT)
        self._layout = {
            "press_right": callee(m, self.movies.locate()["lookup"] + PRESS_RIGHT_CALL),
            "press_left": press_left,
            "quest_vtable": vtable,
            "controller": u32(operand(m, press_left + 0x2B, "81 C1")),
            "state": m.read_u8(finish + 5),
            "quest": u32(finish + 11),
            "kind": u32(finish + 28),
            "entry": u32(next_page + 8),
            "entries": u32(next_page + 28) + 4,
            "decline_rule": u32(decline + 8),
            "enabled": u32(operand(m, enabled, "8A 81")),
        }
        return self._layout

    def _controller(self) -> int:
        interface = self.movies.find(MOVIE_NAME)[1]
        return self.memory.read_ptr(interface + self.locate()["controller"]) if interface else 0

    def current(self):
        """The open conversation, or None."""
        controller = self._controller()
        if not controller:
            return None
        at, m = self.locate(), self.memory
        if m.read_u32(controller + at["state"]) != STATE_OPEN:
            return None
        entry = m.read_ptr(controller + at["entry"])
        entries = list_nodes(m, m.read_ptr(controller + at["entries"]))
        if entry not in entries:
            return None
        page = entries.index(entry) + 1
        kind, can_decline = "", False
        if m.read_ptr(controller) == at["quest_vtable"]:
            kind = m.read_std_string(controller + at["kind"] + STRING_TEXT)
            quest = m.read_ptr(controller + at["quest"])
            if quest and page == len(entries):
                can_decline = m.read_u32(quest + at["decline_rule"]) != CANNOT_DECLINE
        return Dialogue(
            kind=kind,
            page=page,
            pages=len(entries),
            can_advance=bool(m.read_u8(controller + at["enabled"])),
            can_decline=can_decline,
            controller=controller,
            entry=entry,
        )

    def press(self, dialogue: Dialogue, decline: bool, site: int, site_len: int):
        """Press the right (or Decline) button, if ``dialogue`` is still what is shown.

        The movie is looked up again on the game thread and compared there: the
        player may have clicked, or closed it, since it was read."""
        at, m = self.locate(), self.memory
        with movie_name(m, MOVIE_NAME) as name:
            m.one_shot(site, site_len, _press_code(
                {**self.movies.locate(), **at}, self.movies.camera.game_client_global, name, dialogue,
                at["press_left"] if decline else at["press_right"],
            ))


def _press_code(at, client_global, name, dialogue, handler) -> bytes:
    def u32(value):
        return struct.pack("<I", value)

    return guarded(reach_movie(at, client_global, name) + [
        # This only ever finds the dialogue's own kind of interface.
        (b"\x8b\xc8\xb8" + u32(at["get_interface"]) + b"\xff\xd0\x85\xc0", b"\x74"),
        (b"\x8b\xc8"                                                       # mov ecx, eax
         + b"\x81\xb9" + u32(at["controller"]) + u32(dialogue.controller), b"\x75"),
        (b"\x81\x3d" + u32(dialogue.controller + at["entry"]) + u32(dialogue.entry), b"\x75"),
    ], b"\xb8" + u32(handler) + b"\xff\xd0")
