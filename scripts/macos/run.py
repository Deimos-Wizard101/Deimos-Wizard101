#!/usr/bin/env python3
"""Build a local Python environment and run Deimos through its signed host."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="reinstall dependencies after updating the checkout")
    args = parser.parse_args()
    if sys.platform != "darwin" or sys.version_info[:2] != (3, 13):
        parser.error("run this script with Python 3.13 on macOS")
    for tool in ("cargo", "git"):
        if not shutil.which(tool):
            parser.error(f"{tool} is required to build the native extensions")

    root = Path(__file__).resolve().parents[2]
    environment = root / ".venv-macos"
    python = environment / "bin/python3"
    ready = environment / ".deimos-ready"
    if not python.exists():
        venv.create(environment, with_pip=True)
    env = os.environ.copy()
    env["PYO3_PYTHON"] = str(python)
    if args.setup or not ready.exists():
        ready.unlink(missing_ok=True)
        subprocess.run([
            str(python), "-m", "pip", "install",
            *(str(root / "libs" / lib) for lib in ("wizwalker", "wizsprinter", "piratepacer", "wizlaunch", "kinif")),
            str(root),
        ], env=env, check=True)

        # Use the same backend revision as nix run, rather than whichever zhol
        # happens to be on PATH or the latest upstream commit.
        locked = json.loads((root / "flake.lock").read_text())["nodes"]["zhol-src"]["locked"]
        source = environment / "src/zhol"
        source.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", str(source)], check=True)
        subprocess.run([
            "git", "-C", str(source), "fetch", "--depth", "1",
            f'https://github.com/{locked["owner"]}/{locked["repo"]}.git', locked["rev"],
        ], check=True)
        subprocess.run(["git", "-C", str(source), "checkout", "--detach", "FETCH_HEAD"], check=True)
        env["CARGO_TARGET_DIR"] = str(source / "target")
        subprocess.run([
            "cargo", "build", "--locked", "--release", "--lib", "--features", "python",
            "--manifest-path", str(source / "Cargo.toml"),
        ], env=env, check=True)
        site = subprocess.check_output([
            str(python), "-c", "import sysconfig; print(sysconfig.get_path('platlib'))",
        ], text=True).strip()
        shutil.copy2(source / "target/release/libzhol.dylib", Path(site) / "zhol.so")
        ready.touch()

    os.chdir(root)
    os.execv(python, [str(python), str(root / "Deimos.py")])


if __name__ == "__main__":
    main()
