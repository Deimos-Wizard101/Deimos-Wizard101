"""Enable Deimos memory access to the official Wizard101 Wine loaders."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile


LOADERS = ("wine-preloader", "wine64-preloader", "wineloader", "wineloader64")
DEFAULT_RUNTIME = Path(
    "/Applications/Wizard101.app/Contents/SharedSupport/wizard101/Wizard101"
)
ENTITLEMENT = "com.apple.security.get-task-allow"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entitlements(path):
    result = subprocess.run(
        ["/usr/bin/codesign", "--display", "--entitlements", "-", "--xml", str(path)],
        check=True, capture_output=True,
    )
    return plistlib.loads(result.stdout) if result.stdout.strip() else {}


def repair(runtime, restore=False):
    runtime = Path(runtime).resolve(strict=True)
    backup = runtime / ".deimos-debug-backup"
    if backup.exists():
        records = json.loads((backup / "manifest.json").read_text())
        for name, record in records.items():
            if digest(runtime / name) not in (record["original"], record["enabled"]):
                raise RuntimeError(
                    f"{runtime / name} changed since the repair; refusing to overwrite an updated loader"
                )
        if restore:
            for name in records:
                shutil.copy2(backup / name, runtime / name)
            shutil.rmtree(backup)
            return "Original Wine loaders restored. Restart Wizard101."
        if all(digest(runtime / name) == record["enabled"] for name, record in records.items()):
            return "Wine debugging is already enabled. Restart Wizard101 if it was running."
        raise RuntimeError("An interrupted repair needs --restore before trying again")
    if restore:
        raise RuntimeError("No Wine loader backup found")

    # Sign and verify copies before touching any installed loader. Keep the
    # originals because re-signing also changes the enclosing app's signature.
    with tempfile.TemporaryDirectory(prefix=".deimos-sign-", dir=runtime) as work:
        work = Path(work)
        originals = work / "originals"
        originals.mkdir()
        records = {}
        for name in LOADERS:
            source = runtime / name
            if source.is_symlink() or not source.is_file():
                raise RuntimeError(f"Expected a regular Wine loader: {source}")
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
            ], check=True)
            subprocess.run([
                "/usr/bin/codesign", "--verify", "--strict", str(staged),
            ], check=True)
            if entitlements(staged) != values:
                raise RuntimeError(f"Entitlements did not survive signing {name}")
            records[name] = {"original": digest(source), "enabled": digest(staged)}
        if not records:
            return "Wine loaders already allow debugging."
        (originals / "manifest.json").write_text(json.dumps(records, indent=2))
        originals.rename(backup)
        try:
            for name in records:
                shutil.copy2(work / name, runtime / name)
        except BaseException:
            for name in records:
                shutil.copy2(backup / name, runtime / name)
            shutil.rmtree(backup)
            raise
    return "Wine debugging enabled. Restart Wizard101 before using Launch & Login."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--restore", action="store_true", help="restore the original signed loaders")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.exit(1, "This repair only runs on macOS.\n")
    try:
        print(repair(args.runtime, args.restore))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Wine loader repair failed: {exc}\n")


if __name__ == "__main__":
    main()
