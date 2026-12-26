"""Shared packaging operations; all signing uses Apple's and Sparkle's tools."""
import hashlib
import plistlib
import subprocess
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPARKLE_VERSION = '2.11.0'
SPARKLE_SHA256 = '34940e60a4f8a0b1c3bcbb8a6ecc15a0708b55d0b667e9a3bfc732df354bb89e'
TEST_ID = 'com.slackaduts.deimos.sparkletest'
ENTITLEMENTS = ROOT / 'scripts/macos/launcher/launcher.entitlements'


def run(*args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def sparkle_distribution(directory=None):
    if directory:
        path = Path(directory).expanduser().resolve()
    else:
        path = Path.home() / 'Library/Caches/Deimos/build' / f'Sparkle-{SPARKLE_VERSION}'
        if not (path / 'bin/sign_update').exists():
            path.mkdir(parents=True, exist_ok=True)
            url = f'https://github.com/sparkle-project/Sparkle/releases/download/{SPARKLE_VERSION}/Sparkle-{SPARKLE_VERSION}.tar.xz'
            archive = path / 'download.tar.xz'
            urllib.request.urlretrieve(url, archive)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != SPARKLE_SHA256:
                raise RuntimeError('Sparkle download checksum mismatch')
            with tarfile.open(archive) as source:
                source.extractall(path, filter='data')
            archive.unlink()
    for name in ('Sparkle.framework', 'bin/generate_keys', 'bin/sign_update'):
        if not (path / name).exists():
            raise RuntimeError(f'Missing Sparkle component: {path / name}')
    return path


def read_plist(app):
    return plistlib.loads((app / 'Contents/Info.plist').read_bytes())


def write_plist(app, info):
    (app / 'Contents/Info.plist').write_bytes(plistlib.dumps(info))


def sign_app(app, identity='-'):
    # Sparkle's nested helpers retain the vendor's signatures. Sign the outer
    # bundle after embedding it; --deep signing would rewrite those helpers.
    run('/usr/bin/codesign', '--force', '--sign', identity,
        '--entitlements', ENTITLEMENTS, app)
    run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)
    result = run('/usr/bin/codesign', '--display', '--entitlements', '-', '--xml',
                 app, capture_output=True)
    if plistlib.loads(result.stdout).get('com.apple.security.cs.debugger') is not True:
        raise RuntimeError('App executable is missing its debugger entitlement')


def check_portable(app):
    """Reject external symlinks and build-machine-only Mach-O dependencies."""
    app = app.resolve()
    magic = {b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe',
             b'\xbe\xba\xfe\xca', b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca'}
    for path in app.rglob('*'):
        if path.is_symlink():
            if not path.resolve().is_relative_to(app) or not path.exists():
                raise RuntimeError(f'Non-portable bundle symlink: {path}')
            continue
        if not path.is_file():
            continue
        with path.open('rb') as stream:
            if stream.read(4) not in magic:
                continue
        output = run('/usr/bin/otool', '-L', path, capture_output=True, text=True).stdout
        for line in output.splitlines():
            if not line.startswith('\t'):
                continue
            dependency = line.strip().split(' (', 1)[0]
            if dependency.startswith('/') and not dependency.startswith(('/usr/lib/', '/System/Library/')):
                raise RuntimeError(f'External library in {path}: {dependency}')
