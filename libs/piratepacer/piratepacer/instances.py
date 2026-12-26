"""Find running Pirate101 clients and their main windows.

Matching is by executable name (Bin/Pirate.exe) rather than window class, so
the same code serves Windows, Proton on Linux and Wine on macOS. Handles are the
same kind of value wizwalker uses on each platform (HWND / X11 id / pid), so the
Deimos client manager can treat both games' handles uniformly.
"""
import os
import sys
from typing import Optional

from . import GAME_EXE


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.windll.kernel32
    _user32 = ctypes.windll.user32

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    def get_pirate_pids() -> list:
        pids = []
        snapshot = _kernel32.CreateToolhelp32Snapshot(0x2, 0)
        if snapshot == -1:
            return pids
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            if _kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
                while True:
                    if entry.szExeFile.lower() == GAME_EXE.lower():
                        pids.append(int(entry.th32ProcessID))
                    if not _kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                        break
        finally:
            _kernel32.CloseHandle(snapshot)
        return pids

    def pid_alive(pid: int) -> bool:
        handle = _kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            _kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            _kernel32.CloseHandle(handle)

    _EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def main_window_for_pid(pid: int) -> Optional[int]:
        best = []

        def _cb(hwnd, _lparam):
            owner = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != pid or not _user32.IsWindowVisible(hwnd):
                return True
            rect = wintypes.RECT()
            _user32.GetWindowRect(hwnd, ctypes.byref(rect))
            area = max(rect.right - rect.left, 0) * max(rect.bottom - rect.top, 0)
            if area > 1:
                best.append((area, hwnd))
            return True

        _user32.EnumWindows(_EnumWindowsProc(_cb), 0)
        return max(best)[1] if best else None

    def pid_for_window(handle: int) -> Optional[int]:
        owner = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(owner))
        return int(owner.value) or None

    def window_rect(handle: int):
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect)):
            return None
        return (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)

    def set_window_client_rect(handle: int, x: int, y: int, w: int, h: int) -> bool:
        """Move the window to (x, y) and make its client area w x h."""
        hwnd = wintypes.HWND(handle)
        style = _user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
        ex_style = _user32.GetWindowLongW(hwnd, -20) & 0xFFFFFFFF
        rect = wintypes.RECT(0, 0, w, h)
        _user32.AdjustWindowRectEx(ctypes.byref(rect), wintypes.DWORD(style), False,
                                   wintypes.DWORD(ex_style))
        flags = 0x0004 | 0x0010  # SWP_NOZORDER | SWP_NOACTIVATE
        return bool(_user32.SetWindowPos(hwnd, None, x, y, rect.right - rect.left,
                                         rect.bottom - rect.top, flags))

    def kill_pid(pid: int):
        handle = _kernel32.OpenProcess(0x0001, False, pid)
        if handle:
            _kernel32.TerminateProcess(handle, 1)
            _kernel32.CloseHandle(handle)

elif sys.platform == "darwin":
    import signal
    import subprocess

    def get_pirate_pids() -> list:
        try:
            out = subprocess.run(
                ["/bin/ps", "-axww", "-o", "pid=,command="],
                capture_output=True, text=True, check=False, timeout=5,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            return []
        pids = []
        for line in out.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) != 2:
                continue
            pid, command = parts
            argv = command.split()
            # Wine may keep its loader as argv[0]; the game path follows.
            if any(_basename(a).lower() == GAME_EXE.lower() for a in argv[:3]):
                pids.append(int(pid))
        return pids

    def pid_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def main_window_for_pid(pid: int) -> Optional[int]:
        # wizwalker's macOS backend uses the pid as the handle; mirror that.
        return pid

    def pid_for_window(handle: int) -> Optional[int]:
        return handle

    def window_rect(handle: int):
        return None

    def set_window_client_rect(handle: int, x: int, y: int, w: int, h: int) -> bool:
        return False

    def kill_pid(pid: int):
        os.kill(pid, signal.SIGTERM)

else:
    import signal
    import subprocess

    # xdotool talks to the X server, which can briefly stall (compositor hiccup,
    # workspace switch under XWayland). These calls run synchronously inside the
    # backend's asyncio loop, so one that never returns freezes the backend.
    _XDOTOOL_TIMEOUT = 5

    def _xdotool(args) -> str:
        try:
            return subprocess.run(
                ["xdotool", *args], capture_output=True, text=True,
                check=False, timeout=_XDOTOOL_TIMEOUT,
            ).stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return ""

    def get_pirate_pids() -> list:
        pids = []
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                with open(f"/proc/{entry}/cmdline", "rb") as f:
                    argv0 = f.read().split(b"\x00", 1)[0]
            except OSError:
                continue
            if _basename(argv0.decode(errors="replace")).lower() == GAME_EXE.lower():
                pids.append(int(entry))
        return pids

    def pid_alive(pid: int) -> bool:
        return os.path.isdir(f"/proc/{pid}")

    def window_rect(handle: int):
        values = {}
        for line in _xdotool(["getwindowgeometry", "--shell", str(handle)]).splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                values[key] = value
        try:
            return (int(values["X"]), int(values["Y"]),
                    int(values["WIDTH"]), int(values["HEIGHT"]))
        except (KeyError, ValueError):
            return None

    def set_window_client_rect(handle: int, x: int, y: int, w: int, h: int) -> bool:
        """Ask the window manager for a client area; it may choose another."""
        _xdotool(["windowsize", str(handle), str(w), str(h)])
        _xdotool(["windowmove", str(handle), str(x), str(y)])
        return window_rect(handle) == (x, y, w, h)

    def main_window_for_pid(pid: int) -> Optional[int]:
        """The largest named, non-degenerate window the pid owns: Wine also
        creates tiny helper windows the game never draws into."""
        windows = []
        for line in _xdotool(["search", "--pid", str(pid)]).splitlines():
            if not line.strip().isdigit():
                continue
            handle = int(line)
            rect = window_rect(handle)
            if rect and rect[2] > 1 and rect[3] > 1 and _xdotool(["getwindowname", str(handle)]):
                windows.append((rect[2] * rect[3], handle))
        return max(windows)[1] if windows else None

    def pid_for_window(handle: int) -> Optional[int]:
        out = _xdotool(["getwindowpid", str(handle)])
        return int(out) if out.isdigit() else None

    def kill_pid(pid: int):
        os.kill(pid, signal.SIGTERM)


def get_all_pirate_handles() -> list:
    handles = []
    for pid in get_pirate_pids():
        win = main_window_for_pid(pid)
        if win is not None:
            handles.append(win)
    return handles


def pid_from_handle(handle: int) -> int:
    return pid_for_window(handle) or 0
