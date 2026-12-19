import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


spec = importlib.util.spec_from_file_location(
    "check_subtrees", Path(__file__).parents[1] / "check_subtrees.py"
)
check_subtrees = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_subtrees)


class SubtreeGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.remote = root / "upstream"
        self.repo = root / "deimos"
        for repo in (self.remote, self.repo):
            self.run_git("init", "-b", "main", str(repo))
            self.run_git("-C", str(repo), "config", "user.name", "Test")
            self.run_git("-C", str(repo), "config", "user.email", "test@example.invalid")
        self.run_git("-C", str(self.remote), "commit", "--allow-empty", "-m", "Initial")
        self.run_git("-C", str(self.remote), "checkout", "-b", "development")
        self.run_git("-C", str(self.remote), "commit", "--allow-empty", "-m", "Development")
        self.tip = self.run_git("-C", str(self.remote), "rev-parse", "HEAD")
        previous = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, previous)
        path = Path("libs/wizwalker/local.txt")
        path.parent.mkdir(parents=True)
        path.write_text("Deimos integration change\n")
        self.run_git("add", ".")
        self.run_git("commit", "-m", "Initial")
        self.subtrees = {"wizwalker": (str(self.remote), "development")}

    @staticmethod
    def run_git(*args):
        return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL, text=True).strip()

    def record_import(self, revision=None):
        self.run_git(
            "commit", "--allow-empty", "-m",
            "Import\n\ngit-subtree-dir: libs/wizwalker\n"
            f"git-subtree-split: {revision or self.tip}",
        )

    def result(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return check_subtrees.check_subtrees(self.subtrees)

    def test_current_development_allows_local_integration_changes(self):
        self.record_import()
        self.assertEqual(self.result(), 0)

    def test_upstream_advance_blocks_release(self):
        self.record_import()
        self.run_git("-C", str(self.remote), "commit", "--allow-empty", "-m", "New upstream")
        self.assertEqual(self.result(), 1)

    def test_wrong_branch_revision_blocks_release(self):
        self.record_import(self.run_git("-C", str(self.remote), "rev-parse", "main"))
        self.assertEqual(self.result(), 1)

    def test_missing_import_blocks_release(self):
        self.assertEqual(self.result(), 1)

    def test_unmerged_import_does_not_satisfy_gate(self):
        self.run_git("checkout", "-b", "unmerged")
        self.record_import()
        self.run_git("checkout", "main")
        self.assertEqual(self.result(), 1)

    def test_unavailable_upstream_blocks_release(self):
        self.record_import()
        self.subtrees["wizwalker"] = (str(self.remote / "missing"), "development")
        self.assertEqual(self.result(), 1)


if __name__ == "__main__":
    unittest.main()
