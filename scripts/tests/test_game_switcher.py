"""Drives the real GUI offscreen: switching games shows only what works in that game."""
import json
import os
import queue
import sys
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication, QCheckBox, QLabel  # noqa: E402

from src.game_mode import PIRATE, WIZARD  # noqa: E402
from src.gui import main as gui  # noqa: E402
from src.gui.commands import GUICommand, GUICommandType as T  # noqa: E402
from src.settings_manager import DEFAULT_THEME, DeimosSettings  # noqa: E402

PIRATE_TABS = ["Launcher", "Hotkeys", "Camera", "Dev Utils", "Flythrough", "Combat", "Console"]

CLIENTS = {
    "hooked": [
        {"title": "p1", "handle": 11, "account_nick": "Merle", "game": WIZARD},
        {"title": "p1", "handle": 21, "account_nick": "Morgan", "game": PIRATE},
        {"title": "p2", "handle": 22, "account_nick": None, "game": PIRATE},
    ],
    "unmanaged": [12], "unmanaged_pirate": [23],
    "managed_accounts": ["Merle", "Morgan"], "hooking": [],
    "active_accounts": {
        "Merle": {"game": WIZARD, "title": "p1"}, "Morgan": {"game": PIRATE, "title": "p1"},
        "Lark": {"game": PIRATE, "title": None},
    },
    "launching": [{"nick": "Lark", "status": "launching", "game": PIRATE}],
}


class Gui:
    """Runs the GUI's own event loop with a list of steps to take in it."""

    def __init__(self, steps, game=None):
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, "settings.json")
        self.settings = DeimosSettings(self.path)
        if game:
            self.settings.set_setting("game", game)
        self.sent, self.inbox, self.error, self.ctx = queue.Queue(), queue.Queue(), None, None
        self.steps = steps

        make = gui.GUIContext

        def context():
            self.ctx = make()
            return self.ctx

        gui.GUIContext = context
        QTimer.singleShot = staticmethod(lambda *_: None)
        run = QApplication.exec

        def driven(*_):
            app = QApplication.instance()
            try:
                app.processEvents()
                steps(self)
            except Exception as e:  # reported by the test, outside of Qt
                self.error = e
            self.inbox.put(GUICommand(T.Close))
            return run()

        QApplication.exec = driven
        try:
            gui.manage_gui(self.sent, self.inbox, dict(DEFAULT_THEME), "Deimos", "0", False, "en",
                           settings=self.settings)
        finally:
            QApplication.exec, gui.GUIContext = run, make
            gui.logger.remove(gui.console_sink)
        if self.error:
            raise self.error

    def tell(self, kind, data=None):
        self.inbox.put(GUICommand(kind, data))
        self.settle()

    def settle(self):
        import time
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            QApplication.instance().processEvents()
            time.sleep(0.005)

    def switch(self, game):
        self.ctx.window.findChild(gui.GameSwitch).buttons[game].click()
        self.settle()

    def commands(self, kind):
        found = []
        while not self.sent.empty():
            command = self.sent.get()
            if command.com_type is kind:
                found.append(command.data)
        return found

    def tabs(self):
        tabs = self.ctx.tabs
        return [tabs.tabText(i) for i in range(tabs.count()) if tabs.isTabVisible(i)]

    def hotkeys(self):
        return {aid for aid, row in self.ctx.registry.row_widgets.items() if not row.isHidden()}

    def rows(self, tag):
        view = self.ctx.widget_tags[tag]
        return [view.itemWidget(view.item(i)) for i in range(view.count())]

    def labels(self, tag):
        return [row.findChild(QLabel).text() for row in self.rows(tag)]


class SwitcherTests(unittest.TestCase):
    app = None

    def test_everything_follows_the_game(self):
        shot = os.environ.get("DEIMOS_SHOTS")

        def steps(g):
            tags = g.ctx.widget_tags
            self.assertEqual(g.ctx.game, WIZARD)
            self.assertEqual(len(g.tabs()), 9)
            title = next(label for label in g.ctx.titlebar.findChildren(QLabel) if label.text() == "Deimos v0")
            self.assertLessEqual(abs(title.geometry().center().x() - g.ctx.titlebar.rect().center().x()), 1)
            self.assertIn("toggle_sigil", g.hotkeys())
            self.assertFalse(g.hotkeys() & {"toggle_combat_speedup", "toggle_auto_chest", "toggle_auto_wisps"})
            g.tell(T.UpdateAccountList, ["Merle", "Morgan", "Lark", "Piper"])
            g.tell(T.UpdateHookedClients, CLIENTS)
            self.assertEqual(g.labels("AccountList"),
                             ["Merle", "Morgan (Pirate101 - p1)", "Lark (Pirate101)", "Piper"])
            self.assertEqual([row.findChild(QCheckBox).isEnabled() for row in g.rows("AccountList")],
                             [False, False, False, True])
            self.assertEqual(g.labels("HookedClientsList"),
                             ["p1 (Merle)", "Available Clients", "Wizard101 (12)"])
            # The other game reports in the background without showing here.
            g.tell(T.UpdateWindow, ("CombatStatus", "Enabled", PIRATE))
            g.tell(T.UpdateWindow, ("Zone", "Zone: Skull Island", PIRATE))
            g.tell(T.UpdateWindow, ("SigilStatus", "Enabled"))
            self.assertFalse(tags["CombatStatus"].isChecked())
            self.assertNotIn("Skull", tags["Zone"].text())
            tags["combat_config"].setPlainText("wizard")
            width = g.ctx.window.width()
            if shot:
                g.ctx.window.grab().save(f"{shot}/wizard.png")
            g.commands(T.SetGame)

            g.ctx.tabs.setCurrentIndex(g.tabs().index("Stats"))
            g.settle()
            g.switch(PIRATE)
            self.assertEqual(g.tabs(), PIRATE_TABS)
            self.assertEqual(g.ctx.tabs.currentIndex(), 0)
            self.assertEqual(g.ctx.window.width(), width)
            self.assertLessEqual({"toggle_combat_speedup", "toggle_auto_chest", "toggle_auto_wisps"}, g.hotkeys())
            self.assertNotIn("friend_tp", g.hotkeys())
            self.assertIn("toggle_sigil", g.hotkeys())
            self.assertIn("toggle_questing", g.hotkeys())
            self.assertEqual(g.labels("AccountList"),
                             ["Merle (Wizard101 - p1)", "Morgan", "Lark", "Piper"])
            self.assertEqual(g.labels("HookedClientsList"),
                             ["p1 (Morgan)", "p2", "Lark", "Available Clients", "Pirate101 (23)"])
            self.assertTrue(tags["CombatStatus"].isChecked())
            self.assertEqual(tags["Zone"].text(), "Zone: Skull Island")
            self.assertEqual(tags["combat_config"].toPlainText(), "")
            (game, hidden), = g.commands(T.SetGame)
            self.assertEqual(game, PIRATE)
            hidden = set(hidden)
            self.assertIn("toggle_auto_pet", hidden)
            self.assertIn("go_to_zone", hidden)
            self.assertIn("mass_zone", hidden)
            self.assertFalse(hidden & {"set_playstyles", "x_press", "custom_tp", "set_scale", "toggle_flythrough"})
            self.assertTrue(tags["ZoneInput"].isHidden())
            self.assertFalse(tags["scale"].isHidden())
            # A hotkey for something hidden does nothing.
            g.tell(T.InvokeAction, "toggle_auto_pet")
            self.assertEqual(g.commands(T.ToggleOption), [])
            g.tell(T.InvokeAction, "toggle_combat")
            self.assertEqual(g.commands(T.ToggleOption), ["togglecombat"])
            if shot:
                g.ctx.window.grab().save(f"{shot}/pirate.png")
                g.ctx.tabs.setCurrentIndex(1)
                g.settle()
                g.ctx.window.grab().save(f"{shot}/pirate_hotkeys.png")
                for name in ("Camera", "Dev Utils", "Flythrough"):
                    index = next(i for i in range(g.ctx.tabs.count()) if g.ctx.tabs.tabText(i) == name)
                    g.ctx.tabs.setCurrentIndex(index)
                    g.settle()
                    g.ctx.window.grab().save(f"{shot}/pirate_{name}.png")

            # Launching uses the selected game and the plain nickname.
            g.rows("AccountList")[3].findChild(QCheckBox).setChecked(True)
            g.ctx.registry.callbacks["launch_login"]()
            self.assertEqual(g.commands(T.LaunchPirateInstance)[0][0], ["Piper"])

            g.switch(WIZARD)
            self.assertEqual(tags["combat_config"].toPlainText(), "wizard")
            self.assertFalse(tags["CombatStatus"].isChecked())
            self.assertTrue(tags["SigilStatus"].isChecked())
            g.switch(PIRATE)

        g = Gui(steps)
        with open(g.path) as f:
            self.assertEqual(json.load(f)["settings"]["game"], PIRATE)


class RememberedTests(unittest.TestCase):
    def test_starts_in_the_last_game_and_hides_its_settings(self):
        def steps(g):
            self.assertEqual(g.tabs(), PIRATE_TABS)
            self.assertEqual(g.commands(T.SetGame)[0][0], PIRATE)
            from src.gui import settings_dialog
            seen = {}
            dialog = settings_dialog.QDialog
            real = dialog.exec
            for game in (PIRATE, WIZARD):
                g.ctx.game = game
                dialog.exec = lambda d: seen.setdefault(game, {
                    w.text() for kind in (QCheckBox, QLabel) for w in d.findChildren(kind)})
                try:
                    settings_dialog.show_settings_dialog(g.ctx)
                finally:
                    dialog.exec = real
            self.assertIn("Combat/Ship Speedup", seen[PIRATE])
            self.assertNotIn("Combat/Ship Speedup", seen[WIZARD])
            self.assertLess(len(seen[PIRATE]), len(seen[WIZARD]))

        Gui(steps, game=PIRATE)


if __name__ == "__main__":
    # Qt allows one application per process, so each case gets its own.
    if len(sys.argv) > 1:
        unittest.main()
    import subprocess
    cases = ("SwitcherTests", "RememberedTests")
    sys.exit(max(subprocess.run([sys.executable, __file__, case]).returncode for case in cases))
