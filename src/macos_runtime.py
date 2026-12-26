"""Run a Python checkout in the same entitled host used by the Nix package."""
import os
from pathlib import Path
import subprocess
import sys


def launch_signed(script, args):
    root = Path(script).resolve().parent
    launcher = root / "scripts/macos/launcher"
    env = os.environ.copy()
    env["PYO3_PYTHON"] = sys.executable
    env["CARGO_TARGET_DIR"] = str(launcher / "target")
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--manifest-path", str(launcher / "Cargo.toml")],
        env=env, check=True,
    )
    host = launcher / "target/release/deimos-launcher"
    subprocess.run([
        "/usr/bin/codesign", "--force", "--sign", "-",
        "--entitlements", str(launcher / "launcher.entitlements"), str(host),
    ], check=True)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(host)], check=True)
    env["PYTHONHOME"] = sys.base_prefix
    # Embedding does not activate a venv. Carry its actual import paths across
    # exec, including the native pymem shim that must precede third-party modules.
    env["PYTHONPATH"] = os.pathsep.join([
        str(root / "src/linux_backend"), *filter(None, sys.path),
    ])
    env.setdefault("QT_QPA_PLATFORM", "cocoa")
    os.execve(host, [str(host), str(script), *args], env)
