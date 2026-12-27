"""Freeform window sizing through the client's own renderer.

In windowed mode ``GamebryoPresenter::Update`` compares the window's client area
with the backbuffer every frame and rebuilds the renderer when they differ, so
nothing has to be hooked to keep the picture crisp and the mouse aligned. Out of
the box that is unusable for two reasons, both handled here:

* the window has no sizing border and is clamped to the monitor. When a window
  manager picks the size, the clamp and the manager fight forever and the client
  rebuilds its renderer without end. The presenter's "resizeable" flag, which the
  client leaves off, removes the clamp and adds the border;
* the client may be fullscreen.

Everything is written straight into the presenter and picked up by its next
Update. ``GameClient::SetResolution`` would do the same but also overwrites the
video settings the player saved.
"""

from .memory import PirateMemoryError, resolve_unique

# GamebryoPresenter::Start -- `mov ecx,[presenter system]`.
SYSTEM_PATTERN = "33 C0 8B 0D ?? ?? ?? ?? 3A C3 0F 94 44 24 17 3B CB 74 0D E8"
# GamebryoPresenterSystem -- the vector of presenters.
PRESENTERS_PATTERN = (
    "8D 71 ?? 8D 44 24 1C 50 8B CE C7 44 24 18 00 00 00 00 E8 ?? ?? ?? ?? 8B 4E 04 85 C9 75 04"
)
# GamebryoPresenter::Update -- adopts the window's size and requests a rebuild.
RESIZE_PATTERN = (
    "3B 86 ?? ?? ?? ?? 75 08 3B 8E ?? ?? ?? ?? 74 31 89 86 ?? ?? ?? ?? 89 8E ?? ?? ?? ?? "
    "80 BF ?? ?? ?? ?? 00 74 07 8B CF E8 ?? ?? ?? ?? 8B 86 ?? ?? ?? ?? 50 8B CF E8 ?? ?? ?? ?? "
    "C6 86 ?? ?? ?? ?? 01"
)
# The windowed-mode layout -- picks the window style from the resizeable flag.
STYLE_PATTERN = (
    "38 9E ?? ?? ?? ?? 57 89 5C 24 14 C7 86 ?? ?? ?? ?? 00 00 CB 00 74 0A "
    "C7 86 ?? ?? ?? ?? ?? ?? ?? ?? BD 02 00 00 00 39 AE ?? ?? ?? ??"
)
STYLE_IMMEDIATE_OFFSET = 29
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_POPUP = 0x80000000

MODE_WINDOWED = 0


class GameWindow:
    def __init__(self, memory):
        self.memory = memory
        self._located = False

    def locate(self):
        if self._located:
            return self
        u32 = self.memory.read_u32
        system = resolve_unique(self.memory, SYSTEM_PATTERN, "presenter system")
        presenters = resolve_unique(self.memory, PRESENTERS_PATTERN, "presenter list")
        resize = resolve_unique(self.memory, RESIZE_PATTERN, "presenter resize")
        style = resolve_unique(self.memory, STYLE_PATTERN, "window style")
        self.system_global = u32(system + 4)
        # vector object, then its `begin` pointer
        self.presenters_offset = self.memory.read_u8(presenters + 2) + 4
        self.width_offset = u32(resize + 2)
        self.height_offset = u32(resize + 10)
        self.pending_offset = u32(resize + 60)
        self.resizable_offset = u32(style + 2)
        self.style_offset = u32(style + 13)
        self.mode_offset = u32(style + 40)
        self.style_immediate = style + STYLE_IMMEDIATE_OFFSET
        self._located = True
        return self

    def presenter(self) -> int:
        self.locate()
        read = self.memory.read_ptr
        system = read(self.system_global)
        first = system and read(system + self.presenters_offset)
        presenter = first and read(first)
        if not presenter:
            raise PirateMemoryError("the Pirate101 renderer is not running yet")
        return presenter

    def render_size(self):
        presenter = self.presenter()
        return (self.memory.read_u32(presenter + self.width_offset),
                self.memory.read_u32(presenter + self.height_offset))

    def is_windowed(self) -> bool:
        return self.memory.read_u32(self.presenter() + self.mode_offset) == MODE_WINDOWED

    def rebuild_pending(self) -> bool:
        return self.memory.read_u8(self.presenter() + self.pending_offset) != 0

    def enable_resizing(self, borderless: bool = False) -> bool:
        """Make the window windowed and freely sizable; the backbuffer follows it.
        Returns whether a rebuild had to be requested."""
        presenter = self.presenter()
        style = WS_POPUP if borderless else WS_OVERLAPPEDWINDOW
        if self.memory.read_u32(self.style_immediate) != style:
            self.memory.write_u32(self.style_immediate, style)
        restyled = self.memory.read_u32(presenter + self.style_offset) != style
        resizable = self.memory.read_u8(presenter + self.resizable_offset)
        if resizable and not restyled and self.is_windowed():
            return False
        self.memory.write_bytes(presenter + self.resizable_offset, b"\x01")
        self.memory.write_u32(presenter + self.mode_offset, MODE_WINDOWED)
        self.memory.write_bytes(presenter + self.pending_offset, b"\x01")
        return True

    def release(self):
        """Undo the code change. The resizeable flag stays: it is what keeps a
        window of arbitrary size out of the clamp loop described above."""
        if self._located and self.memory.read_u32(self.style_immediate) != WS_OVERLAPPEDWINDOW:
            self.memory.write_u32(self.style_immediate, WS_OVERLAPPEDWINDOW)

