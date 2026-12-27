"""Key presses for one client's window, which does not need to be focused."""
import sys
import time

if sys.platform == "win32":
    import ctypes

    _WM_KEYDOWN, _WM_KEYUP = 0x100, 0x101

    def tap(handle: int, key: str, seconds: float):
        send = ctypes.windll.user32.SendMessageW
        send(handle, _WM_KEYDOWN, ord(key.upper()), 0)
        try:
            time.sleep(seconds)
        finally:
            send(handle, _WM_KEYUP, ord(key.upper()), 0)

elif sys.platform == "darwin":
    # Hardware key codes (Carbon kVK_ANSI_*), which follow the keyboard's layout
    # rather than the alphabet.
    _KEY_CODES = {
        "A": 0, "B": 11, "C": 8, "D": 2, "E": 14, "F": 3, "G": 5, "H": 4, "I": 34,
        "J": 38, "K": 40, "L": 37, "M": 46, "N": 45, "O": 31, "P": 35, "Q": 12,
        "R": 15, "S": 1, "T": 17, "U": 32, "V": 9, "W": 13, "X": 7, "Y": 16, "Z": 6,
        "0": 29, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26,
        "8": 28, "9": 25,
    }
    _source = None

    def _make_key_window(pid: int):
        """Have the game accept keys; the app the user is in stays in front."""
        from ApplicationServices import (
            AXUIElementCreateApplication,
            AXUIElementSetAttributeValue,
            kAXFrontmostAttribute,
        )

        app = AXUIElementCreateApplication(pid)
        error = AXUIElementSetAttributeValue(app, kAXFrontmostAttribute, True)
        if error:
            raise RuntimeError(f"Cannot activate the Pirate101 window (Accessibility error {error})")
        time.sleep(0.15)

    def tap(handle: int, key: str, seconds: float):
        global _source
        import Quartz

        code = _KEY_CODES[key.upper()]
        if not Quartz.CGPreflightPostEventAccess():
            Quartz.CGRequestPostEventAccess()
            raise PermissionError(
                "macOS blocked the key press: allow Deimos in System Settings > "
                "Privacy & Security > Accessibility, then relaunch it"
            )
        if _source is None:
            # Wine drops key events that have no source.
            _source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
        down, up = (Quartz.CGEventCreateKeyboardEvent(_source, code, pressed) for pressed in (True, False))
        if _source is None or down is None or up is None:
            raise RuntimeError("macOS could not create a key event")
        # On macOS a client's handle is its pid.
        _make_key_window(handle)
        Quartz.CGEventPostToPid(handle, down)
        try:
            time.sleep(seconds)
        finally:
            Quartz.CGEventPostToPid(handle, up)

else:
    _display = None

    def tap(handle: int, key: str, seconds: float):
        global _display
        if _display is None:
            import zhol
            _display = zhol.X11Input()
        # X keysyms for letters and digits are their ASCII codes.
        _display.key_tap(handle, ord(key.lower()), int(seconds * 1000))
