from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.macos import enable_wine_debugging as repair


class WineDebuggingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runtime = Path(temp.name)
        self.values = {"com.apple.security.cs.allow-unsigned-executable-memory": True}
        self.originals = {}
        for name in repair.LOADERS:
            content = b"original " + name.encode()
            (self.runtime / name).write_bytes(content)
            self.originals[name] = content

    def codesign(self, command, **kwargs):
        path = Path(command[-1])
        if "--display" in command:
            values = dict(self.values)
            if path.read_bytes().endswith(b" signed"):
                values[repair.ENTITLEMENT] = True
            return subprocess.CompletedProcess(command, 0, plistlib.dumps(values))
        if "--sign" in command:
            plist = Path(command[command.index("--entitlements") + 1])
            self.assertEqual(plistlib.loads(plist.read_bytes()), {
                **self.values, repair.ENTITLEMENT: True,
            })
            self.assertIn("--preserve-metadata=identifier,flags,runtime", command)
            path.write_bytes(path.read_bytes() + b" signed")
        return subprocess.CompletedProcess(command, 0)

    @patch.object(repair.subprocess, "run")
    def test_repair_repeat_and_restore(self, run):
        run.side_effect = self.codesign
        repair.repair(self.runtime)
        for name, content in self.originals.items():
            self.assertEqual((self.runtime / name).read_bytes(), content + b" signed")
            self.assertEqual((self.runtime / ".deimos-debug-backup" / name).read_bytes(), content)
        calls = run.call_count
        self.assertIn("already enabled", repair.repair(self.runtime))
        self.assertEqual(run.call_count, calls)
        repair.repair(self.runtime, restore=True)
        self.assertFalse((self.runtime / ".deimos-debug-backup").exists())
        for name, content in self.originals.items():
            self.assertEqual((self.runtime / name).read_bytes(), content)

    @patch.object(repair.subprocess, "run")
    def test_failed_signing_leaves_install_untouched(self, run):
        def fail(command, **kwargs):
            if "--sign" in command and command[-1].endswith("wineloader"):
                raise subprocess.CalledProcessError(1, command)
            return self.codesign(command, **kwargs)
        run.side_effect = fail
        with self.assertRaises(subprocess.CalledProcessError):
            repair.repair(self.runtime)
        for name, content in self.originals.items():
            self.assertEqual((self.runtime / name).read_bytes(), content)
        self.assertFalse((self.runtime / ".deimos-debug-backup").exists())

    @patch.object(repair.subprocess, "run")
    def test_restore_does_not_overwrite_a_game_update(self, run):
        run.side_effect = self.codesign
        repair.repair(self.runtime)
        updated = self.runtime / "wineloader64"
        updated.write_bytes(b"updated by game installer")
        with self.assertRaisesRegex(RuntimeError, "changed since the repair"):
            repair.repair(self.runtime, restore=True)
        self.assertEqual(updated.read_bytes(), b"updated by game installer")


if __name__ == "__main__":
    unittest.main()
