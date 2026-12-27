import os
from pathlib import Path
import unittest
from unittest.mock import patch

from src import macos_runtime


class ExecCalled(Exception):
    pass


class MacRuntimeTests(unittest.TestCase):
    def test_python_entrypoint_builds_signs_and_preserves_venv_imports(self):
        script = str(Path("Deimos.py").resolve())
        with patch.object(macos_runtime.subprocess, "run") as run, \
             patch.object(macos_runtime.os, "execve", side_effect=ExecCalled) as execute, \
             patch.object(macos_runtime.sys, "path", ["/venv/site-packages"]), \
             patch.object(macos_runtime.sys, "executable", "/venv/bin/python3"), \
             patch.object(macos_runtime.sys, "base_prefix", "/python"), \
             patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ExecCalled):
                macos_runtime.launch_signed(script, ["--example"])
        commands = [c.args[0] for c in run.call_args_list]
        self.assertEqual(commands[0][:3], ["cargo", "build", "--locked"])
        self.assertIn("--entitlements", commands[1])
        self.assertEqual(commands[2][1:3], ["--verify", "--strict"])
        host, argv, env = execute.call_args.args
        self.assertEqual(Path(host).name, "deimos-launcher")
        self.assertEqual(argv[1:], [script, "--example"])
        self.assertIn("/venv/site-packages", env["PYTHONPATH"])
        self.assertTrue(env["PYTHONPATH"].split(os.pathsep)[0].endswith("src/linux_backend"))
        self.assertEqual(env["PYTHONHOME"], "/python")
        self.assertEqual(env["QT_QPA_PLATFORM"], "cocoa")


if __name__ == "__main__":
    unittest.main()
