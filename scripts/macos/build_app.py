#!/usr/bin/env python3
"""Build a self-contained, signed Deimos.app using the active Python environment."""
import argparse
import base64
import importlib.util
import json
import os
import platform
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from bundle_tools import ROOT, TEST_ID, check_portable, run, sign_app, sparkle_distribution


def bundle_info(version, public_key, feed_url, *, test_receipt=None):
    if len(base64.b64decode(public_key, validate=True)) != 32:
        raise ValueError('Sparkle public key must decode to 32 bytes')
    url = urlparse(feed_url)
    if url.scheme != 'https' and not (test_receipt and url.scheme == 'http' and url.hostname == 'localhost'):
        raise ValueError('Use HTTPS; only the isolated localhost test may use HTTP')
    info = {
        'CFBundleIdentifier': TEST_ID if test_receipt else 'com.slackaduts.deimos',
        'CFBundleVersion': version, 'CFBundleShortVersionString': version,
        'LSMinimumSystemVersion': '12.0', 'NSHighResolutionCapable': True,
        'SUFeedURL': feed_url, 'SUPublicEDKey': public_key,
        'SUEnableAutomaticChecks': not bool(test_receipt),
        'SUScheduledCheckInterval': 86400,
    }
    if test_receipt:
        info['DeimosSparkleTestReceipt'] = str(Path(test_receipt).resolve())
        info['NSAppTransportSecurity'] = {'NSExceptionDomains': {
            'localhost': {'NSExceptionAllowsInsecureHTTPLoads': True},
        }}
    return info


def build_app(output, info, sparkle, identity='-'):
    if sys.platform != 'darwin' or sys.version_info[:2] != (3, 13):
        raise RuntimeError('Build with Python 3.13 on macOS (nix develop also works)')
    for module in ('PyInstaller', 'zhol', 'kinif', 'wizlaunch', 'PyQt6', 'Foundation'):
        if importlib.util.find_spec(module) is None:
            raise RuntimeError(f'Missing {module} in {sys.executable}; use the documented build environment')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    config = output / 'bundle-info.json'
    config.write_text(json.dumps(info))
    env = os.environ.copy()
    # PyInstaller invokes `arch -arm64` for isolated Python children. Nix's
    # coreutils arch cannot do that; Apple tools must win PATH lookup while
    # sys.executable keeps the selected Nix/venv Python and its dependencies.
    env['PATH'] = os.pathsep.join(['/usr/bin', '/bin', '/usr/sbin', '/sbin', env.get('PATH', '')])
    env.update(DEIMOS_BUNDLE_INFO=str(config), DEIMOS_SIGN_IDENTITY=identity)
    run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
        '--distpath', output / 'dist', '--workpath', output / 'build',
        ROOT / 'scripts/macos/Deimos-macos.spec', env=env, cwd=ROOT)
    app = output / 'dist/Deimos.app'
    shutil.copytree(sparkle / 'Sparkle.framework', app / 'Contents/Frameworks/Sparkle.framework',
                    symlinks=True)
    sign_app(app, identity)
    check_portable(app)
    # Exercise the packaged interpreter/imports without Python/Nix environment
    # variables. The frozen entry point handles these flags before starting Qt.
    clean_env = {k: v for k, v in os.environ.items()
                 if not k.startswith(('PYTHON', 'DYLD_', 'QT_', 'NIX_'))}
    clean_env['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    run(app / 'Contents/MacOS/Deimos', '--deimos-process-check', env=clean_env, cwd='/', timeout=20)
    run(app / 'Contents/MacOS/Deimos', '--deimos-bundle-check', env=clean_env, cwd='/', timeout=120)
    print(f'Built {app} ({platform.machine()}, version {info["CFBundleVersion"]})', flush=True)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public-key', default=os.environ.get('SU_PUBLIC_ED_KEY'), required=not os.environ.get('SU_PUBLIC_ED_KEY'))
    parser.add_argument('--feed-url', default='https://github.com/Deimos-Wizard101/Deimos-Wizard101/releases/latest/download/appcast.xml')
    parser.add_argument('--version', default=os.environ.get('DEIMOS_VERSION'))
    parser.add_argument('--output', type=Path, default=ROOT / 'scripts/macos/target')
    parser.add_argument('--sparkle-dir', default=os.environ.get('SPARKLE_DIR'))
    parser.add_argument('--sign-identity', default=os.environ.get('CODESIGN_IDENTITY', '-'))
    args = parser.parse_args()
    version = args.version or re.search(r'^tool_version: str = "([^"]+)"',
                                       (ROOT / 'Deimos.py').read_text(), re.M)[1]
    build_app(args.output, bundle_info(version, args.public_key, args.feed_url),
              sparkle_distribution(args.sparkle_dir), args.sign_identity)


if __name__ == '__main__':
    main()
