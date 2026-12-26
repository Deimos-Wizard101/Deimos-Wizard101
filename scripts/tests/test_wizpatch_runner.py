"""What the patch-before-launch step asks the patcher, and what it makes of the answer."""
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src import wizpatch_runner  # noqa: E402

SUMMARY = "Done. 0 downloaded, 9 up-to-date, 0 skipped (missing), {} failed (of 9 records)."


@unittest.skipIf(sys.platform == "win32", "uses a shell script as the patcher")
class RunnerTests(unittest.TestCase):
    def run_patcher(self, failed, **kwargs):
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "wizpatch"
            exe.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > args\necho "{SUMMARY.format(failed)}"\n')
            exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
            with mock.patch.object(wizpatch_runner, "wizpatch_binary_path", lambda: exe):
                result = wizpatch_runner.patch_game_files(**kwargs)
            return result, (Path(directory) / "args").read_text().split("\n")[:-1]

    def test_files_that_did_not_download_are_a_failure(self):
        self.assertTrue(self.run_patcher(0, game_path="/g")[0])
        self.assertFalse(self.run_patcher(2, game_path="/g")[0])

    def test_pirate_uses_the_list_of_the_installed_edition(self):
        steam = "/x/steamapps/common/Pirate101"
        _, args = self.run_patcher(0, game_path=steam, game="pirate101")
        self.assertEqual(args[:5], ["patch", "--game", "pirate101", "--path", steam])
        self.assertIn("steam/Bin/*.exe", args)
        self.assertEqual(args[-2:], ["--platform", "steam"])
        _, args = self.run_patcher(0, game_path="/x/KingsIsle/Pirate101", game="pirate101")
        self.assertEqual(args[-2:], ["--platform", "windows"])

    def test_wizard_selection_is_unchanged(self):
        _, args = self.run_patcher(0, game_path="/g")
        self.assertEqual(args, ["patch", "--game", "wizard101", "--path", "/g", "Data/*", "Bin/*"])


if __name__ == "__main__":
    unittest.main()
