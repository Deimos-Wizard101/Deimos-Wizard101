"""Block publication when an imported subtree is behind its upstream branch."""

import re
import subprocess
import sys


SUBTREES = {
    name: (f"https://github.com/Deimos-Wizard101/{name}.git", branch)
    for name, branch in (
        ("kinif", "main"),
        ("updater", "main"),
        ("wizlaunch", "main"),
        ("wizpatch", "main"),
        ("wizsprinter", "main"),
        ("wizwalker", "development"),
    )
}


def git(*args):
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True, timeout=60
    ).stdout.strip()


def check_subtrees(subtrees=SUBTREES):
    failures = []
    for name, (remote, branch) in subtrees.items():
        prefix = f"libs/{name}"
        try:
            git("cat-file", "-e", f"HEAD:{prefix}")
            # Compare import revisions rather than trees: Deimos carries local
            # integration changes that must not be mistaken for stale imports.
            message = git(
                "log", "HEAD", "--topo-order", "-1", "--format=%B",
                f"--grep=^git-subtree-dir: {prefix}/*$",
            )
            split = re.search(r"^git-subtree-split: ([0-9a-f]{40})$", message, re.M)
            if not split:
                raise ValueError("missing subtree import revision in HEAD history")
            ref = f"refs/heads/{branch}"
            tip = git("ls-remote", "--exit-code", remote, ref).split()
            if len(tip) != 2 or tip[1] != ref:
                raise ValueError(f"cannot determine upstream {branch} revision")
            imported = split.group(1)
            if imported != tip[0]:
                raise ValueError(
                    f"imported {imported}, but {remote} ({branch}) is {tip[0]}; "
                    f"run git subtree pull --prefix={prefix} {remote} {branch} --squash"
                )
            print(f"OK: {prefix} matches {branch} at {imported[:12]}")
        except subprocess.CalledProcessError as exc:
            failures.append(f"{prefix}: {exc.stderr.strip() or str(exc)}")
        except (ValueError, subprocess.TimeoutExpired) as exc:
            failures.append(f"{prefix}: {exc}")
    for failure in failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(check_subtrees())
