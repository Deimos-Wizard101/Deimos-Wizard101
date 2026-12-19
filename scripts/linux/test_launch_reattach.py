"""Run with Python and a built wizlaunch-cli path; launches no real game.

Exercises the actual launcher, exits it, then reads/writes the orphan's memory
from an unrelated process. Requires Linux with unprivileged user namespaces.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time


def main():
    cli = Path(sys.argv[1]).resolve()
    pid = None
    with tempfile.TemporaryDirectory(prefix="wizlaunch-reattach-") as directory:
        root = Path(directory)
        (root / "Bin").mkdir()
        (root / "Bin/WizardGraphicalClient.exe").touch()
        report = root / "report.json"
        runner = root / "proton"
        runner.write_text(f"#!{sys.executable}\n" + '''
import ctypes, json, os, sys, time
from pathlib import Path
buffer = ctypes.create_string_buffer(b"before")
Path(os.environ["TEST_REPORT"]).write_text(json.dumps({
    "pid": os.getpid(), "address": ctypes.addressof(buffer),
    "uid": os.getuid(), "gid": os.getgid(), "args": sys.argv[1:],
    "token": os.environ["WIZLAUNCH_LAUNCH_ID"],
    "namespaces": {kind: os.readlink("/proc/self/ns/" + kind)
                   for kind in ("user", "mnt", "pid")},
}))
time.sleep(30)
''')
        runner.chmod(0o700)
        env = dict(os.environ, WIZLAUNCH_PROTON=str(runner),
                   WIZLAUNCH_PREFIX=str(root / "prefix"),
                   STEAM_COMPAT_CLIENT_INSTALL_PATH=str(root), TEST_REPORT=str(report))
        try:
            # No window is created: timeout is expected, and ensures the launcher
            # exits before the independent memory-access check.
            subprocess.run([str(cli), "launch", "probe", "--path", str(root),
                                     "--timeout", "0"], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=10, check=True)
            deadline = time.monotonic() + 5
            while not report.exists() and time.monotonic() < deadline:
                time.sleep(.02)
            data = json.loads(report.read_text())
            pid = data["pid"]
            assert data["uid"] == os.getuid() and data["gid"] == os.getgid()
            assert data["namespaces"]["user"] != os.readlink("/proc/self/ns/user")
            for kind in ("mnt", "pid"):
                assert data["namespaces"][kind] == os.readlink("/proc/self/ns/" + kind)
            assert data["args"] == ["run", str(root / "Bin/WizardGraphicalClient.exe"),
                                    "-L", "login.us.wizard101.com", "12000"]
            assert data["token"]
            subprocess.run([sys.executable, "-c", '''
import os, sys
pid, address = map(int, sys.argv[1:])
fd = os.open(f"/proc/{pid}/mem", os.O_RDWR)
try:
    assert os.pread(fd, 6, address) == b"before"
    assert os.pwrite(fd, b"after!", address) == 6
    assert os.pread(fd, 6, address) == b"after!"
finally:
    os.close(fd)
''', str(pid), str(data["address"])], check=True)
            print("PASS: launcher exited; independent reader can read/write client memory; "
                  "host mounts, PID namespace, IDs, arguments and pairing token preserved")
        finally:
            if pid is None and report.exists():
                pid = json.loads(report.read_text())["pid"]
            if pid is not None:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass


if __name__ == "__main__":
    main()
