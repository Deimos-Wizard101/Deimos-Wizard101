import hashlib
import os
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src import updater

ASSETS = ["Deimos-v9.0.0.zip", "Deimos.exe", "Deimos.exe.sha256", "Deimos-9.0.0-x86_64.AppImage",
          "Deimos-9.0.0-x86_64.AppImage.sha256", "Deimos-9.0.0-macos-arm64.zip"]


def release(url, **_):
    if url.endswith(".sha256"):
        return Mock(text=f"HASH-{url}  name")
    return Mock(json=lambda: {"tag_name": "v9.0.0", "assets": [
        {"name": name, "browser_download_url": f"https://host/{name}"} for name in ASSETS]})


class UpdaterTests(unittest.TestCase):
    def latest(self, platform, env):
        with patch.object(sys, "platform", platform), patch.dict(os.environ, env, clear=True), \
                patch.object(updater.requests, "get", side_effect=release):
            return updater.get_latest_release("a", "b")

    def test_each_platform_gets_its_own_build(self):
        info = self.latest("win32", {})
        self.assertEqual(info.exe_url, "https://host/Deimos.exe")
        self.assertEqual(info.sha256, "hash-https://host/deimos.exe.sha256")
        info = self.latest("linux", {"APPIMAGE": "/apps/Deimos.AppImage"})
        self.assertEqual(info.exe_url, "https://host/Deimos-9.0.0-x86_64.AppImage")
        self.assertTrue(info.sha256.endswith(".appimage.sha256"))

    def test_linux_without_an_appimage_has_nothing_to_install(self):
        info = self.latest("linux", {})
        self.assertEqual((info.version, info.exe_url, info.sha256), ("9.0.0", None, None))

    @unittest.skipUnless(sys.platform == "linux", "replaces and starts an AppImage")
    def test_appimage_is_replaced_and_restarted(self):
        with TemporaryDirectory() as home:
            target, started = Path(home) / "My Deimos.AppImage", Path(home) / "started"
            target.write_text("old")
            body = f'#!/bin/sh\necho "$LD_LIBRARY_PATH|$APPDIR|$PATH" > "{started}.tmp"; mv "{started}.tmp" "{started}"\n'.encode()
            response = Mock(headers={"Content-Length": str(len(body))}, iter_content=lambda chunk_size: [body])
            response.__enter__ = lambda _: response
            response.__exit__ = lambda *_: None
            env = {"APPIMAGE": str(target), "APPDIR": "/tmp/.mount_x", "LD_LIBRARY_PATH": "/tmp/.mount_x/usr/bin",
                   "PATH": os.environ["PATH"] + ":/tmp/.mount_x/usr/bin/helpers"}
            with patch.dict(os.environ, env), patch.object(updater.requests, "get", return_value=response), \
                    patch.object(updater.os, "getpid", return_value=2 ** 22 + 1):
                new = updater.download_update("https://host/x", hashlib.sha256(body).hexdigest())
                self.assertEqual(new.parent, target.parent)
                self.assertTrue(updater.apply_and_relaunch(new))
            self.assertEqual(target.read_bytes(), body)
            self.assertFalse(new.exists())
            deadline = time.time() + 5
            while not started.exists() and time.time() < deadline:
                time.sleep(0.05)
            self.assertNotIn(".mount_x", started.read_text())


if __name__ == "__main__":
    unittest.main()
