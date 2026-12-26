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
    def tap(handle: int, key: str, seconds: float):
        from wizwalker import _macos

        # Virtual-key codes for letters and digits are their ASCII codes.
        vk = ord(key.upper())
        _macos.send_keydown_to_window(handle, vk)
        try:
            time.sleep(seconds)
        finally:
            _macos.send_keyup_to_window(handle, vk)

else:
    _display = None

    def tap(handle: int, key: str, seconds: float):
        global _display
        if _display is None:
            import zhol
            _display = zhol.X11Input()
        # X keysyms for letters and digits are their ASCII codes.
        _display.key_tap(handle, ord(key.lower()), int(seconds * 1000))
