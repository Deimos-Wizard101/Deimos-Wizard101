"""macOS implementations of wizwalker's OS-boundary helpers.

On macOS the Wizard101 client runs as a Windows PE under Wine/CrossOver (x86-64
via Rosetta 2) and is reached by pid through the Mach VM backend (see the
zhol-backed ``pymem`` shim). There is no ``/proc`` and no ``xdotool``.

Process discovery uses native argument vectors. Window handles are Wine PIDs;
geometry and input resolve the corresponding native window owner through Quartz.
Input requires Accessibility permission and reports failures to click callers.
"""
import os
import subprocess
from pathlib import Path
from typing import Optional

try:
    from loguru import logger
except Exception:  # pragma: no cover - logging is optional here
    class _Noop:
        def warning(self, *a, **k):
            pass

    logger = _Noop()

WIZARD_EXE = "WizardGraphicalClient.exe"
_PS_TIMEOUT = 5


# ---- process / instance ----
_WINE_LOADERS = {"wine", "wine64", "wineloader", "wineloader64", "wine-preloader", "wine64-preloader"}


def _basename(value):
    return value.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]


def _game_argv(argv):
    for _ in range(2):
        if not argv or _basename(argv[0]) not in _WINE_LOADERS:
            break
        argv = argv[1:]
    return bool(argv) and _basename(argv[0]).lower() == WIZARD_EXE.lower()


def _decode_process_argv(raw):
    import struct
    if len(raw) < 4:
        return []
    argc = struct.unpack_from("=i", raw)[0]
    if argc <= 0:
        return []
    try:
        offset = raw.index(b"\0", 4)
        while offset < len(raw) and raw[offset] == 0:
            offset += 1
        args = []
        for _ in range(argc):
            end = raw.index(b"\0", offset)
            args.append(os.fsdecode(raw[offset:end]))
            offset = end + 1
        return args
    except ValueError:
        return []


# Keep initialization lazy so importing the backend does not require macOS.
def _process_argv(pid):
    import ctypes
    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    sysctl = libc.sysctl
    sysctl.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                      ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
    sysctl.restype = ctypes.c_int
    maximum = ctypes.c_int()
    size = ctypes.c_size_t(ctypes.sizeof(maximum))
    mib = (ctypes.c_int * 2)(1, 8)  # CTL_KERN, KERN_ARGMAX
    if sysctl(mib, 2, ctypes.byref(maximum), ctypes.byref(size), None, 0) or maximum.value <= 0:
        return []
    raw = ctypes.create_string_buffer(maximum.value)
    size = ctypes.c_size_t(len(raw))
    mib = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
    if sysctl(mib, 3, raw, ctypes.byref(size), None, 0):
        return []
    return _decode_process_argv(raw.raw[:size.value])


def get_wizard_pids() -> list:
    """Identify the game using native argv boundaries, including direct Wine loads."""
    try:
        out = subprocess.run(
            ["/bin/ps", "-axww", "-o", "pid=,comm="],
            capture_output=True, text=True, check=False, timeout=_PS_TIMEOUT,
        ).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    pids = []
    for line in out.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) != 2 or not fields[0].isdigit():
            continue
        pid, executable = int(fields[0]), fields[1]
        base = _basename(executable)
        if base.lower() != WIZARD_EXE.lower() and base not in _WINE_LOADERS:
            continue
        # ps command output flattens spaces in paths and argument separators.
        # Wine may keep wineloader64 as argv[0] with the game as its first operand.
        if _game_argv(_process_argv(pid)):
            pids.append(pid)
    return pids


def pid_alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, just not ours to signal
    except OSError:
        return False


def check_if_process_running(handle) -> bool:
    """`handle` is the pymem ``process_handle`` (a zhol.Process) or a pid."""
    pid = getattr(handle, "pid", None)
    if pid is None and isinstance(handle, int):
        pid = handle
    return pid_alive(pid) if pid is not None else False


# ---- windows (CoreGraphics / Quartz) ----
# The memory/hook path is pid-based, so on macOS the "handle" IS the (Wine) pid.
# Window geometry/focus/input go through Quartz. The macOS NSWindow that Wine's Mac
# driver creates may be owned by a DIFFERENT macOS pid than the WizardGraphicalClient
# Wine pid (preloader/helper), so we resolve the game window by owner-pid first and
# fall back to a "Wizard101"-titled on-screen window, caching the resolution.
def windows_for_pid(pid: int) -> list:
    return [pid] if pid_alive(pid) else []


def main_window_for_pid(pid: int) -> Optional[int]:
    return pid if pid_alive(pid) else None


def get_all_wizard_handles() -> list:
    return get_wizard_pids()


def pid_for_window(win: int) -> Optional[int]:
    return win


def get_pid_from_handle(handle: int) -> int:
    return handle or 0


def _cg_window_list():
    import Quartz

    opts = (
        Quartz.kCGWindowListOptionOnScreenOnly
        | Quartz.kCGWindowListExcludeDesktopElements
    )
    return Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []


# pid (our Wine pid) -> the macOS owner pid of its game window, once resolved.
_WINDOW_OWNER_CACHE: dict = {}


def _find_game_window(win: int):
    """The CGWindowList entry for the game whose Wine pid is `win` (== handle).

    Matches the macOS window-owner pid first; otherwise accepts only an
    unambiguous, unclaimed 'Wizard101' window. Returns its info dict or None.
    """
    import Quartz  # noqa: F401

    try:
        wins = _cg_window_list()
    except Exception:
        return None

    owner = _WINDOW_OWNER_CACHE.get(win)
    want_pids = {owner} if owner else set()
    want_pids.add(win)

    owned = []
    titled = []
    for w in wins:
        bounds = w.get("kCGWindowBounds")
        if not bounds:
            continue
        area = float(bounds.get("Width", 0)) * float(bounds.get("Height", 0))
        owner_pid = w.get("kCGWindowOwnerPID")
        name = w.get("kCGWindowName") or ""
        if owner_pid in want_pids:
            owned.append((area, w))
        elif "Wizard101" in name and area > 10000:
            titled.append(w)
    # Never let another account's larger window override a PID match. A title
    # alone cannot identify the right account when several clients are open.
    best = max(owned, key=lambda item: item[0])[1] if owned else None
    if best is None and len(titled) == 1 and titled[0].get("kCGWindowOwnerPID") not in _WINDOW_OWNER_CACHE.values():
        best = titled[0]
    if best is not None:
        _WINDOW_OWNER_CACHE[win] = best.get("kCGWindowOwnerPID")
    return best


def window_rect(win: int):
    """(X, Y, WIDTH, HEIGHT) of the game window in global screen coords, or None."""
    info = _find_game_window(win)
    if info is None:
        return None
    b = info.get("kCGWindowBounds")
    try:
        return (int(b["X"]), int(b["Y"]), int(b["Width"]), int(b["Height"]))
    except (KeyError, TypeError, ValueError):
        return None


def set_window_geometry(win: int, x: int, y: int, w: int, h: int):
    """Move and resize this account's native window through Accessibility."""
    from ApplicationServices import (
        AXUIElementCreateApplication, AXUIElementCopyAttributeValue,
        AXUIElementSetAttributeValue, AXValueCreate, AXValueGetValue,
        kAXValueCGPointType, kAXValueCGSizeType,
    )

    info = _find_game_window(win)
    if info is None:
        raise RuntimeError(f"Cannot identify the macOS window for PID {win}")
    app = AXUIElementCreateApplication(int(info["kCGWindowOwnerPID"]))
    error, windows = AXUIElementCopyAttributeValue(app, "AXWindows", None)
    if error or not windows:
        raise RuntimeError(f"Cannot access game windows (Accessibility error {error})")
    bounds = info["kCGWindowBounds"]
    target = (bounds["X"], bounds["Y"], bounds["Width"], bounds["Height"])
    matches = []
    for window in windows:
        ep, position = AXUIElementCopyAttributeValue(window, "AXPosition", None)
        es, size = AXUIElementCopyAttributeValue(window, "AXSize", None)
        if ep or es:
            continue
        okp, point = AXValueGetValue(position, kAXValueCGPointType, None)
        oks, extent = AXValueGetValue(size, kAXValueCGSizeType, None)
        if okp and oks and all(abs(a - b) < 2 for a, b in zip((*point, *extent), target)):
            matches.append(window)
    if len(matches) != 1:
        raise RuntimeError(f"Cannot uniquely identify the Accessibility window for PID {win}")
    for attribute, kind, value in (
        ("AXSize", kAXValueCGSizeType, (float(w), float(h))),
        ("AXPosition", kAXValueCGPointType, (float(x), float(y))),
    ):
        error = AXUIElementSetAttributeValue(matches[0], attribute, AXValueCreate(kind, value))
        if error:
            raise RuntimeError(f"Setting {attribute} failed (Accessibility error {error})")


def get_foreground_window() -> Optional[int]:
    try:
        from AppKit import NSWorkspace

        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return int(app.processIdentifier()) if app else None
    except Exception:
        return None


def set_foreground_window(win: int) -> bool:
    return focus_window(win)


def get_window_title(handle: int, max_size: int = 100) -> str:
    info = _find_game_window(handle)
    if info:
        name = info.get("kCGWindowName")
        if name:
            return str(name)
    return "Wizard101"


def set_window_title(handle: int, title: str):
    # Wine owns its NSWindow title; not settable from outside without Accessibility
    # scripting. No-op (title is cosmetic for our features).
    pass


# ---- input (Quartz CGEvent; real events to the game window) ----
# Win32 wizwalker clicks by writing the cursor into memory (mouseless hook) and
# posting WM_LBUTTONDOWN. On macOS there is no HWND; like the Linux XTEST path we
# drive the real pointer/keyboard through CoreGraphics so Wine's Mac driver turns
# the native event into the Win32 message the game processes. Needs Accessibility
# permission on the host (same as global hotkeys).
_VK_TO_KEYSYM: dict = {}  # unused on macOS; kept for API parity

_warned_input = False


def _warn_input_once(msg: str = None):
    global _warned_input
    if not _warned_input:
        _warned_input = True
        logger.warning(
            msg
            or (
                "macOS input via CGEvent failed (needs pyobjc-framework-Quartz and "
                "Accessibility permission for the launcher). Input features disabled."
            )
        )


def keysym_for_vk(vk: int):
    # On macOS we post hardware keycodes directly; expose the macOS keycode so
    # callers that gate on "is this key sendable" still work.
    from wizwalker._macos_hotkey import _build_vk_to_mac

    return _build_vk_to_mac().get(vk)


_post_access_requested = False


def _ensure_post_access():
    """Recheck permission so denial/revocation never silently drops clicks."""
    import Quartz
    global _post_access_requested
    if Quartz.CGPreflightPostEventAccess():
        return
    if not _post_access_requested:
        _post_access_requested = True
        Quartz.CGRequestPostEventAccess()
    if not Quartz.CGPreflightPostEventAccess():
        raise RuntimeError(
            "macOS input denied: enable Deimos (or your Python launcher) in "
            "System Settings > Privacy & Security > Accessibility, then relaunch. "
            "Terminal permission does not grant access to Deimos.app."
        )


# The last game pid any windowed input touched, so the position-only mouse calls
# (move_mouse_abs / mouse_button carry no window) can target the same process.
_last_input_pid = None


def _remember_pid(win):
    global _last_input_pid
    if win:
        _last_input_pid = int(win)


def _post(event, pid: int = None):
    """Deliver a synthetic event. Prefer CGEventPostToPid(game pid): macOS 26.5 won't
    let a background, non-bundled process steal activation, so focus-then-post sends
    keys to whatever is actually frontmost — but posting straight to the game's pid
    reaches it regardless of focus (and without stealing the user's focus, which is
    what a bot wants). Falls back to the HID tap if no pid is known."""
    import Quartz

    _ensure_post_access()
    if event is None:
        raise RuntimeError("macOS could not create an input event")
    target = pid if pid is not None else _last_input_pid
    if target:
        Quartz.CGEventPostToPid(int(target), event)
    else:
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


_event_source = None
_event_source_tried = False


def _source():
    """One cached CGEventSource. Events created with a NULL source carry no HID/
    keyboard metadata and Wine's winemac.drv drops them (proven: keys only moved the
    character once a real HIDSystemState source was passed). Mouse events worked with
    None too, but we use the same source for consistency."""
    global _event_source, _event_source_tried
    if not _event_source_tried:
        _event_source_tried = True
        try:
            import Quartz

            _event_source = Quartz.CGEventSourceCreate(
                Quartz.kCGEventSourceStateHIDSystemState
            )
        except Exception:
            _event_source = None
    return _event_source


_ax_last = {}  # game pid -> monotonic time we last set it frontmost via AX


def _ax_set_frontmost(pid: int) -> bool:
    """Make the game's window the key window via the Accessibility API. On macOS 26
    this is what actually routes posted events to Wine: NSRunningApplication.activate
    is ignored for a background, non-bundled process, but AXUIElementSetAttributeValue
    (kAXFrontmost) gives Wine's window key status so CGEventPostToPid reaches it —
    WITHOUT changing the user-visible frontmost app (NSWorkspace still reports the
    user's real front app, and the real cursor/focus are untouched). Needs
    Accessibility permission (already required to post)."""
    try:
        from ApplicationServices import (
            AXUIElementCreateApplication,
            AXUIElementSetAttributeValue,
            kAXFrontmostAttribute,
        )

        app_el = AXUIElementCreateApplication(int(pid))
        error = AXUIElementSetAttributeValue(app_el, kAXFrontmostAttribute, True)
        if error:
            raise RuntimeError(f"Cannot activate game window (Accessibility error {error})")
        return True
    except Exception as e:
        _warn_input_once(
            "macOS input needs the Accessibility API (pip install "
            f"pyobjc-framework-ApplicationServices): {e}"
        )
        return False


def _ensure_game_key(pid: int):
    """Give the game key status before posting input. The AX set is cheap and
    idempotent, so always issue it; only pay the settle when (re)establishing key
    status after a gap, so rapid key/click sequences stay fast."""
    if not pid:
        return
    import time

    if not _ax_set_frontmost(pid):
        raise RuntimeError("Cannot activate game window for macOS input; check Accessibility permission")
    now = time.monotonic()
    last = _ax_last.get(int(pid))
    if last is None or now - last > 1.5:
        time.sleep(0.15)  # settle only when (re)establishing key status
    _ax_last[int(pid)] = now


def focus_window(win: int) -> bool:
    """Bring the game app to the foreground so it receives pointer/key events.
    Returns True if the activation call was issued."""
    info = _find_game_window(win)
    owner = info.get("kCGWindowOwnerPID") if info else _WINDOW_OWNER_CACHE.get(win, win)
    try:
        from AppKit import NSRunningApplication, NSApplicationActivateIgnoringOtherApps

        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(owner))
        if app is not None:
            app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
            return True
    except Exception as e:
        _warn_input_once(f"macOS focus_window failed: {e}")
    return False


def send_keydown_to_window(win: int, vk: int):
    """Press (and hold) a key — delivered straight to the game's pid, no focus."""
    mac_kc = keysym_for_vk(vk)
    if mac_kc is None:
        return
    try:
        import Quartz

        _remember_pid(win)
        _ensure_game_key(win)
        _post(Quartz.CGEventCreateKeyboardEvent(_source(), int(mac_kc), True), win)
    except Exception as e:
        _warn_input_once(f"macOS keydown failed: {e}")


def send_keyup_to_window(win: int, vk: int):
    """Release a key previously pressed with ``send_keydown_to_window``."""
    mac_kc = keysym_for_vk(vk)
    if mac_kc is None:
        return
    try:
        import Quartz

        _post(Quartz.CGEventCreateKeyboardEvent(_source(), int(mac_kc), False), win)
    except Exception as e:
        _warn_input_once(f"macOS keyup failed: {e}")


def send_key_to_window(win: int, vk: int):
    """Tap a key (down then up)."""
    send_keydown_to_window(win, vk)
    send_keyup_to_window(win, vk)


def move_mouse_to_window(win: int, x: int, y: int):
    """Move the pointer to (x, y) relative to the window's top-left (client area)."""
    _remember_pid(win)
    _ensure_game_key(win)  # so the move (and the click that follows) are processed
    rect = window_rect(win)
    if rect is None:
        return
    move_mouse_abs(rect[0] + int(x), rect[1] + int(y))


# The intended click position (global screen points) from the last move. We post
# mouse events carrying THIS location to the game pid and never warp the real
# cursor — Wine's macdrv uses the event location, and the user's pointer must not
# move (parity with "don't steal focus").
_last_mouse_pos = (0.0, 0.0)


def move_mouse_abs(x: int, y: int):
    """Record+post an absolute-screen (x, y) pointer move to the game, without
    moving the user's real cursor (no CGWarpMouseCursorPosition)."""
    global _last_mouse_pos
    try:
        import Quartz

        _last_mouse_pos = (float(x), float(y))
        pt = Quartz.CGPointMake(float(x), float(y))
        ev = Quartz.CGEventCreateMouseEvent(
            _source(), Quartz.kCGEventMouseMoved, pt, Quartz.kCGMouseButtonLeft
        )
        _post(ev)
    except Exception as e:
        _warn_input_once(f"macOS move_mouse failed: {e}")


def mouse_button(button: int, down: bool):
    """Press/release a mouse button at the last posted move position (NOT the real
    cursor). 1=left, 2=middle, 3=right (xdotool numbering, for cross-platform
    callers)."""
    try:
        import Quartz

        if down and _last_input_pid:
            _ensure_game_key(_last_input_pid)
        pos = Quartz.CGPointMake(_last_mouse_pos[0], _last_mouse_pos[1])
        if button == 3:
            etype = Quartz.kCGEventRightMouseDown if down else Quartz.kCGEventRightMouseUp
            cg_btn = Quartz.kCGMouseButtonRight
        elif button == 2:
            etype = Quartz.kCGEventOtherMouseDown if down else Quartz.kCGEventOtherMouseUp
            cg_btn = Quartz.kCGMouseButtonCenter
        else:
            etype = Quartz.kCGEventLeftMouseDown if down else Quartz.kCGEventLeftMouseUp
            cg_btn = Quartz.kCGMouseButtonLeft
        ev = Quartz.CGEventCreateMouseEvent(_source(), etype, pos, cg_btn)
        _post(ev)
    except Exception as e:
        _warn_input_once(f"macOS mouse_button failed: {e}")


def _mouse_target(win: int, x: int, y: int):
    _ensure_post_access()
    info = _find_game_window(win)
    if info is None:
        raise RuntimeError(f"Cannot identify the macOS game window for PID {win}")
    bounds = info["kCGWindowBounds"]
    return int(info["kCGWindowOwnerPID"]), (bounds["X"] + x, bounds["Y"] + y), info


def _mouse_event(pid, position, event_type, button, window):
    import Quartz
    from AppKit import NSEvent
    import time

    bounds = window["kCGWindowBounds"]
    number = int(window["kCGWindowNumber"])
    # Process-directed CGEvents bypass WindowServer hit testing. Build an
    # AppKit event with an explicit window and bottom-left local coordinates.
    local = (position[0] - bounds["X"],
             bounds["Height"] - (position[1] - bounds["Y"]))
    native = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
        event_type, local, 0, time.monotonic(), number, None, 0, 1,
        1.0 if event_type in (Quartz.kCGEventLeftMouseDown,
                             Quartz.kCGEventRightMouseDown,
                             Quartz.kCGEventOtherMouseDown) else 0.0,
    )
    if native is None or native.CGEvent() is None:
        raise RuntimeError("macOS could not create a window-targeted mouse event")
    event = native.CGEvent()
    Quartz.CGEventSetLocation(event, Quartz.CGPointMake(*position))
    for field, value in (
        (Quartz.kCGMouseEventButtonNumber, button),
        (Quartz.kCGMouseEventWindowUnderMousePointer, number),
        (Quartz.kCGMouseEventWindowUnderMousePointerThatCanHandleThisEvent, number),
    ):
        Quartz.CGEventSetIntegerValueField(event, field, value)
    _post(event, pid)


def synthetic_move(win: int, x: int, y: int):
    """Post window-relative motion to Wine's native window owner."""
    import Quartz
    pid, position, window = _mouse_target(win, x, y)
    _mouse_event(pid, position, Quartz.kCGEventMouseMoved, Quartz.kCGMouseButtonLeft, window)


def synthetic_click(win: int, x: int, y: int, button: int = 1, hold_ms: int = 40):
    """Post a complete click, propagating permission and event failures.

    Geometry is resolved per click; targets stay local across concurrent clients.
    """
    import Quartz
    import time
    buttons = {
        1: (Quartz.kCGMouseButtonLeft, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp),
        2: (Quartz.kCGMouseButtonCenter, Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp),
        3: (Quartz.kCGMouseButtonRight, Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp),
    }
    if button not in buttons:
        raise ValueError(f"Unsupported mouse button: {button}")
    pid, position, window = _mouse_target(win, x, y)
    logger.debug("macOS click: game PID {}, owner {}, window {}, client ({}, {}), screen {}, bounds {}",
                 win, pid, window["kCGWindowNumber"], x, y, position, window["kCGWindowBounds"])
    _ensure_game_key(pid)
    cg_button, down, up = buttons[button]
    _mouse_event(pid, position, Quartz.kCGEventMouseMoved, cg_button, window)
    time.sleep(0.02)  # let Wine process hover before the button press
    _mouse_event(pid, position, down, cg_button, window)
    try:
        time.sleep(max(hold_ms, 1) / 1000)
    finally:
        _mouse_event(pid, position, up, cg_button, window)


# ---- install path ----
def get_wiz_install(override: Optional[str]) -> Path:
    if override:
        return Path(override).absolute()
    env = os.environ.get("WIZLAUNCH_GAME_PATH")
    if env:
        return Path(env).absolute()
    candidates = [
        Path.home()
        / "Library/Application Support/Wizard101/Bottles/wizard101/drive_c"
        / "ProgramData/KingsIsle Entertainment/Wizard101",
        Path("/Applications/Wizard101"),
    ]
    for c in candidates:
        if c.exists():
            return c
    raise Exception("Wizard101 install not found (set WIZLAUNCH_GAME_PATH)")
