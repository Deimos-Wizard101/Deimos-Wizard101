"""Let Deimos reach the memory of a game running in an official macOS app.

Those apps ship Wine with the hardened runtime, and macOS keeps every other
program out of such a process unless its loaders carry get-task-allow. Adding it
means signing the loaders again, so the originals are kept for ``disable``.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile


LOADERS = ("wine-preloader", "wine64-preloader", "wineloader", "wineloader64")
ENTITLEMENT = "com.apple.security.get-task-allow"
BACKUP = ".deimos-debug-backup"
HARDENED = 0x10000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entitlements(path):
    result = subprocess.run(
        ["/usr/bin/codesign", "--display", "--entitlements", "-", "--xml", str(path)],
        check=True, capture_output=True,
    )
    return plistlib.loads(result.stdout) if result.stdout.strip() else {}


def _is_hardened(path):
    result = subprocess.run(["/usr/bin/codesign", "--display", "--verbose", str(path)], capture_output=True)
    flags = re.search(rb"flags=0x([0-9a-f]+)", result.stderr or b"")
    return bool(flags) and bool(int(flags[1], 16) & HARDENED)


def _loaders(runtime):
    return [name for name in LOADERS if (runtime / name).is_file() and not (runtime / name).is_symlink()]


def configured_runtime():
    """Folder of the Wine that the next launch will use."""
    wine = os.environ.get("WIZLAUNCH_WINE")
    return Path(wine).resolve().parent if wine else None


def is_blocked(runtime):
    """Whether macOS would keep Deimos out of games started by this Wine."""
    return any(
        _is_hardened(runtime / name) and entitlements(runtime / name).get(ENTITLEMENT) is not True
        for name in _loaders(runtime)
    )


def is_enabled(runtime):
    return (runtime / BACKUP).exists()


def _install(files, runtime):
    # Replaced rather than overwritten: a running game still has the old file open,
    # and macOS kills a program whose signed file changes underneath it.
    for source, name in files:
        staged = runtime / f".deimos-new-{name}"
        shutil.copy2(source, staged)
        os.replace(staged, runtime / name)


def enable(runtime):
    runtime = Path(runtime).resolve(strict=True)
    names = _loaders(runtime)
    if not names:
        raise RuntimeError(f"No Wine loaders found in {runtime}")
    backup = runtime / BACKUP
    previous = json.loads((backup / "manifest.json").read_text()) if backup.exists() else {}

    # Sign and verify copies before touching any installed loader.
    with tempfile.TemporaryDirectory(prefix=".deimos-sign-", dir=runtime) as work:
        work = Path(work)
        originals = work / "originals"
        originals.mkdir()
        records, signed = {}, []
        for name in names:
            source = runtime / name
            current = digest(source)
            if name in previous and current == previous[name]["enabled"]:
                shutil.copy2(backup / name, originals / name)
                records[name] = previous[name]
                continue
            values = entitlements(source)
            if values.get(ENTITLEMENT) is True:
                continue
            shutil.copy2(source, originals / name)
            staged = work / name
            shutil.copy2(source, staged)
            values[ENTITLEMENT] = True
            plist = work / "entitlements.plist"
            plist.write_bytes(plistlib.dumps(values))
            subprocess.run([
                "/usr/bin/codesign", "--force", "--sign", "-",
                "--preserve-metadata=identifier,flags,runtime",
                "--entitlements", str(plist), str(staged),
            ], check=True, capture_output=True)
            subprocess.run([
                "/usr/bin/codesign", "--verify", "--strict", str(staged),
            ], check=True, capture_output=True)
            if entitlements(staged) != values:
                raise RuntimeError(f"Entitlements did not survive signing {name}")
            records[name] = {"original": current, "enabled": digest(staged)}
            signed.append(name)
        if not signed:
            return False
        (originals / "manifest.json").write_text(json.dumps(records, indent=2))
        if backup.exists():
            # A game update replaced loaders that were signed before.
            backup.rename(work / "previous")
        originals.rename(backup)
        try:
            _install([(work / name, name) for name in signed], runtime)
        except BaseException:
            _install([(backup / name, name) for name in signed], runtime)
            shutil.rmtree(backup)
            if (work / "previous").exists():
                (work / "previous").rename(backup)
            raise
    return True


def disable(runtime):
    """Put the original loaders back."""
    runtime = Path(runtime).resolve(strict=True)
    backup = runtime / BACKUP
    if not backup.exists():
        raise RuntimeError("No Wine loader backup found")
    records = json.loads((backup / "manifest.json").read_text())
    for name, record in records.items():
        if digest(runtime / name) not in (record["original"], record["enabled"]):
            raise RuntimeError(f"{runtime / name} changed since it was signed; refusing to overwrite an updated loader")
    _install([(backup / name, name) for name in records], runtime)
    shutil.rmtree(backup)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runtime", type=Path, help="folder holding the app's wineloader")
    parser.add_argument("--restore", action="store_true", help="put the original signed loaders back")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.exit(1, "This only runs on macOS.\n")
    try:
        if args.restore:
            disable(args.runtime)
        else:
            enable(args.runtime)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Failed: {exc}\n")
    print("Done. Restart the game.")


if __name__ == "__main__":
    main()
