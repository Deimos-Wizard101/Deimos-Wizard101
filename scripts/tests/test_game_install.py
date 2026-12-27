import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src import game_install


class GameInstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.app = self.root / "Applications/Wizard101.app"
        self.runner = self.app / "Contents/SharedSupport/wizard101/bin/wine"
        self.runner.parent.mkdir(parents=True)
        self.runner.touch(mode=0o755)
        self.pirate_app = self.root / "Applications/Pirate101.app"
        self.pirate_runner = self.pirate_app / "Contents/SharedSupport/pirate101/bin/wine"
        self.pirate_runner.parent.mkdir(parents=True)
        self.pirate_runner.touch(mode=0o755)
        self.apps = {"wizard101": self.app, "pirate101": self.pirate_app}
        for context in (patch.dict(os.environ, {}, clear=True),
                        patch.object(game_install.sys, "platform", "darwin"),
                        patch.object(Path, "home", return_value=self.home),
                        patch.object(game_install, "_mac_apps", side_effect=lambda name="wizard101": iter([self.apps[name]])),
                        patch.dict(game_install._configured_env, {}, clear=True)):
            context.start()
            self.addCleanup(context.stop)

    def install(self, prefix):
        game = prefix / "drive_c/Program Files/KingsIsle Entertainment/Wizard101"
        (game / "Bin").mkdir(parents=True)
        (game / "Bin/WizardGraphicalClient.exe").touch()
        return game

    def test_bundled_install_uses_its_prefix_and_runner(self):
        prefix = self.app / "Contents/Resources/wineprefix"
        game = self.install(prefix)
        self.assertEqual(game_install.find_game_install(), game)
        self.assertEqual(game_install.configure_game_install(self.app), game)
        self.assertEqual(os.environ["WIZLAUNCH_WINE"], str(self.runner))
        self.assertEqual(os.environ["WIZLAUNCH_PREFIX"], str(prefix))
        self.assertEqual(os.environ["CX_BOTTLE_PATH"], str(prefix.parent))

    def test_each_game_uses_its_own_runtime(self):
        support = self.home / "Library/Application Support"
        game = self.install(support / "Wizard101/Bottles/wizard101")
        pirate_prefix = support / "Pirate101/Bottles/pirate101_64"
        pirate = pirate_prefix / "drive_c/ProgramData/KingsIsle Entertainment/Pirate101"
        (pirate / "Bin").mkdir(parents=True)
        (pirate / "Bin/Pirate.exe").touch()
        game_install.configure_game_install(game)
        self.assertEqual(game_install.configure_pirate_game(pirate), pirate)
        self.assertEqual(os.environ["WIZLAUNCH_WINE"], str(self.pirate_runner))
        self.assertEqual(os.environ["WIZLAUNCH_PREFIX"], str(pirate_prefix))
        self.assertEqual(os.environ["CX_BOTTLE"], "pirate101_64")
        game_install.configure_game_install(game)
        self.assertEqual(os.environ["WIZLAUNCH_WINE"], str(self.runner))
        self.assertEqual(os.environ["CX_BOTTLE"], "wizard101")

    def test_official_user_bottle_is_preferred_to_bundled_template(self):
        game = self.install(self.home / "Library/Application Support/Wizard101/Bottles/wizard101")
        self.install(self.app / "Contents/SharedSupport/templates/wizard101")
        self.assertEqual(game_install.find_game_install(), game)
        game_install.configure_game_install(game)
        self.assertEqual(os.environ["WIZLAUNCH_WINE"], str(self.runner))

    def test_official_runtime_outside_bin(self):
        self.runner.unlink()
        runtime = self.app / "Contents/SharedSupport/wizard101"
        runner = runtime / "Wizard101/wine"
        runner.parent.mkdir()
        runner.touch(mode=0o755)
        # These are library directories, not launchers.
        (runtime / "lib/wine").mkdir(parents=True)
        (runtime / "lib64/wine").mkdir(parents=True)
        template = self.install(runtime / "support/wizard101")
        user_game = self.install(
            self.home / "Library/Application Support/Wizard101/Bottles/wizard101"
        )
        for selected, expected in ((self.app, template), (user_game, user_game)):
            with self.subTest(selected=selected):
                self.assertEqual(game_install.configure_game_install(selected), expected)
                self.assertEqual(os.environ["WIZLAUNCH_WINE"], str(runner))
                prefix = next(p.parent for p in expected.parents if p.name == "drive_c")
                self.assertEqual(os.environ["WIZLAUNCH_PREFIX"], str(prefix))
                self.assertEqual(os.environ["CX_BOTTLE"], "wizard101")
                self.assertEqual(os.environ["CX_BOTTLE_PATH"], str(prefix.parent))

    def test_saved_bundle_with_external_drive_link(self):
        prefix = self.home / "bottle"
        game = self.install(prefix)
        resources = self.app / "Contents/Resources"
        resources.mkdir()
        (resources / "drive_c").symlink_to(prefix / "drive_c", target_is_directory=True)
        found = game_install.find_game_install(str(self.app))
        self.assertEqual(found, game)
        game_install.configure_game_install(self.app)
        self.assertEqual(os.environ["WIZLAUNCH_PREFIX"], str(prefix))

    def test_explicit_runtime_overrides_survive_discovery(self):
        game = self.install(self.home / "bottle")
        os.environ.update(WIZLAUNCH_WINE="/custom/wine", WIZLAUNCH_PREFIX="/custom/prefix")
        game_install.configure_game_install(game)
        self.assertEqual(os.environ["WIZLAUNCH_WINE"], "/custom/wine")
        self.assertEqual(os.environ["WIZLAUNCH_PREFIX"], "/custom/prefix")

    def test_changing_selected_game_updates_auto_prefix(self):
        first = self.install(self.home / "first")
        second = self.install(self.home / "second")
        game_install.configure_game_install(first)
        game_install.configure_game_install(second)
        self.assertEqual(os.environ["WIZLAUNCH_PREFIX"], str(self.home / "second"))

    def test_empty_app_does_not_count_as_an_install(self):
        self.assertIsNone(game_install.find_game_install())
        with self.assertRaises(ValueError):
            game_install.configure_game_install(self.app)

    def test_bin_selection_resolves_to_game_root(self):
        game = self.install(self.home / "bottle")
        self.assertEqual(game_install.configure_game_install(game / "Bin"), game)

    def test_dosdevices_host_link_is_not_traversed(self):
        game = self.install(self.home / "other")
        links = self.app / "Contents/Resources/dosdevices"
        links.mkdir(parents=True)
        (links / "z:").symlink_to(self.home, target_is_directory=True)
        self.assertIsNone(game_install.find_game_install())


if __name__ == "__main__":
    unittest.main()
