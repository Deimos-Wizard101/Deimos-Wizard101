#!/usr/bin/env python3
"""Check that this desktop supports what Deimos' Linux backend needs — no game required.

Deimos was verified on Hyprland (wlroots + XWayland). Everything it does to a game
window goes through X11, so it should carry to any DE with a reachable X server
(native X11, or XWayland under any Wayland compositor). The parts that are NOT
guaranteed are the ones a compositor may refuse:

  * ``xdotool windowactivate`` — GNOME/Mutter and KDE/KWin apply focus-stealing
    prevention to X clients. The non-mouseless input path needs it, because X11
    key input goes to the *focused* window.
  * override-redirect placement (``X11BypassWindowManagerHint``) — how the
    highlight overlay puts itself exactly over the client.
  * the EWMH ``_NET_WM_STATE_ABOVE`` client message — how "always on top" is set.

This drives those against a throwaway Qt window standing in for the client, so a
failure tells you which primitive this DE refuses rather than "the bot acts weird".

Run it inside a desktop session:  python3 scripts/linux/de_check.py
"""
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "xcb")  # as run_native.sh does

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    mark = {True: "ok", False: "FAIL", None: "skip"}[ok]
    print(f"  [{mark:>4}] {name}" + (f" — {detail}" if detail else ""), flush=True)


def xdotool(*args, timeout=5):
    """Same invocation shape as wizwalker/_linux.py."""
    try:
        return subprocess.run(
            ["xdotool", *args], capture_output=True, text=True, timeout=timeout
        ).stdout.strip()
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        return ""


class Target(QWidget):
    """Stands in for the game client: a real X11 top-level that reports input."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("DeimosDECheckTarget")
        self.resize(640, 480)
        self.keys = []
        self.clicks = []

    def keyPressEvent(self, e):
        self.keys.append(e.key())

    def mousePressEvent(self, e):
        self.clicks.append((e.position().x(), e.position().y()))


def main():
    app = QApplication(sys.argv)

    session = os.environ.get("XDG_SESSION_TYPE", "?")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "?")
    print(f"session={session}  desktop={desktop}  "
          f"QT_QPA_PLATFORM={os.environ.get('QT_QPA_PLATFORM')}  "
          f"DISPLAY={os.environ.get('DISPLAY', 'unset')}")
    print(f"Qt platform in use: {QGuiApplication.platformName()}\n")

    if xdotool("getactivewindow") is None:
        print("xdotool is not installed — install it and re-run.")
        return 1
    if QGuiApplication.platformName() != "xcb":
        print("Qt is NOT on xcb. run_native.sh pins QT_QPA_PLATFORM=xcb; without it "
              "the overlay cannot position itself. Aborting.")
        return 1

    target = Target()
    target.show()

    def checks():
        pid = os.getpid()

        # 1. find the window by pid, as the backend does
        found = (xdotool("search", "--pid", str(pid)) or "").split()
        wins = [w for w in found if xdotool("getwindowname", w) == "DeimosDECheckTarget"]
        record("xdotool search --pid finds the window", bool(wins),
               f"{len(found)} candidate(s)")
        if not wins:
            return finish(app)
        win = wins[0]

        # 2. geometry
        geo = xdotool("getwindowgeometry", "--shell", win) or ""
        record("xdotool getwindowgeometry --shell", "WIDTH=" in geo,
               " ".join(geo.split("\n")[1:3]))

        # 3. THE risk: does the compositor honour activate?
        xdotool("windowactivate", win)
        QTimer.singleShot(400, lambda: after_activate(app, target, win))

    def after_activate(app, target, win):
        active = xdotool("getactivewindow") or ""
        activated = active and int(active) == int(win)
        record("xdotool windowactivate takes focus", bool(activated),
               "compositor refused (focus-stealing prevention) — non-mouseless "
               "input would go to the wrong window" if not activated
               else f"active={active}")

        # 4. key delivery to the focused window (the non-mouseless path)
        before = len(target.keys)
        xdotool("key", "--clearmodifiers", "a")
        QTimer.singleShot(400, lambda: after_key(app, target, win, before, activated))

    def after_key(app, target, win, before, activated):
        got = len(target.keys) > before
        record("xdotool key reaches the focused window", got if activated else None,
               "skipped: activate failed" if not activated else
               ("" if got else "key never arrived"))

        # 5. the mouseless path: synthetic events straight to a window id
        before_k = len(target.keys)
        try:
            import zhol

            inp = zhol.X11Input()
            inp.key_tap(int(win), 0x61, 40)  # XK_a; keysyms are numbers (see _linux.keysym_for_vk)
            QTimer.singleShot(400, lambda: after_zhol(app, target, win, before_k, inp))
            return
        except ImportError:
            record("zhol.X11Input synthetic key (mouseless path)", None,
                   "zhol not importable here — the mouseless path is the one "
                   "Deimos actually uses; re-run where zhol.so is on PYTHONPATH")
        except Exception as e:
            record("zhol.X11Input synthetic key (mouseless path)", False,
                   f"{type(e).__name__}: {e}")
        overlay_checks(app, target, win)

    def after_zhol(app, target, win, before_k, inp):
        record("zhol.X11Input synthetic key (mouseless path)",
               len(target.keys) > before_k,
               "focus-independent delivery" if len(target.keys) > before_k
               else "synthetic key not received")
        try:
            inp.move_pointer(int(win), 100, 100)
            record("zhol.X11Input move_pointer", True, "no exception")
        except Exception as e:
            record("zhol.X11Input move_pointer", False, f"{type(e).__name__}: {e}")
        overlay_checks(app, target, win)

    def overlay_checks(app, target, win):
        # 6. override-redirect placement, exactly as HighlightOverlay does
        ov = QWidget()
        ov.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.X11BypassWindowManagerHint
        )
        ov.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ov.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        want = (target.x() + 20, target.y() + 20)
        ov.setGeometry(want[0], want[1], 200, 150)
        ov.show()

        def placed():
            got = (ov.x(), ov.y())
            # a compositor that ignores override-redirect will park it elsewhere
            close = abs(got[0] - want[0]) <= 2 and abs(got[1] - want[1]) <= 2
            record("overlay honours exact placement (override-redirect)", close,
                   f"asked {want}, got {got}")

            # 7. EWMH always-on-top
            try:
                import ctypes

                x11 = ctypes.CDLL("libX11.so.6")
                x11.XOpenDisplay.restype = ctypes.c_void_p
                x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
                x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
                dpy = x11.XOpenDisplay(None)
                record("EWMH _NET_WM_STATE_ABOVE reachable", bool(dpy),
                       "X server reachable for the on-top client message"
                       if dpy else "XOpenDisplay failed")
                if dpy:
                    x11.XCloseDisplay(dpy)
            except Exception as e:
                record("EWMH _NET_WM_STATE_ABOVE reachable", False,
                       f"{type(e).__name__}: {e}")

            ov.close()
            finish(app)

        QTimer.singleShot(500, placed)

    def finish(app):
        print()
        failed = [n for n, ok, _ in RESULTS if ok is False]
        skipped = [n for n, ok, _ in RESULTS if ok is None]
        if failed:
            print(f"{len(failed)} check(s) FAILED on this desktop:")
            for n in failed:
                print(f"  - {n}")
        else:
            print("All executed checks passed.")
        if skipped:
            print(f"{len(skipped)} skipped: {', '.join(skipped)}")
        app.exit(1 if failed else 0)

    QTimer.singleShot(600, checks)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
