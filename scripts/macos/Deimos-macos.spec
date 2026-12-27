import json
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = Path(SPECPATH).parents[1]
sys.path.insert(0, str(root / 'src/linux_backend'))
sys.path.insert(0, str(root / 'scripts/macos'))
from collect_wizwalker import collect_wizwalker
info = json.loads(Path(os.environ['DEIMOS_BUNDLE_INFO']).read_text())
hidden = ['Deimos', 'zhol', 'kinif', 'wizlaunch', 'objc', 'Foundation', 'AppKit', 'Quartz', 'ApplicationServices']
data = [(str(root / 'locale'), 'locale'), (str(root / 'Deimos-logo.png'), '.')]
binaries = []
wizpatch = root / 'libs/wizpatch/target/release/wizpatch'
if not wizpatch.exists():
    raise SystemExit(f'{wizpatch} not found. Build it first: '
                     'cargo build --release --manifest-path libs/wizpatch/Cargo.toml')
binaries.append((str(wizpatch), '.'))
# Importing wizwalker during discovery initializes its platform runtime inside
# PyInstaller's isolated child. Walk its installed namespace (including the
# separate wizsprinter distribution) without executing those imports.
walker_modules, walker_data, walker_binaries = collect_wizwalker(sys.path)
hidden += walker_modules
data += walker_data
binaries += walker_binaries
for package in ('lark', 'katsuba', 'wiztype', 'keystone', 'piratepacer'):
    hidden += collect_submodules(package)
    data += collect_data_files(package, include_py_files=package.startswith('wizwalker.extensions'))
    binaries += collect_dynamic_libs(package)

a = Analysis([str(root / 'scripts/macos/frozen_runtime.py')],
    pathex=[str(root / 'src/linux_backend'), str(root), str(root / 'scripts/macos')],
    binaries=binaries, datas=data, hiddenimports=hidden,
    runtime_hooks=[], excludes=['tkinter'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Deimos', console=False,
    argv_emulation=False, codesign_identity=os.environ.get('DEIMOS_SIGN_IDENTITY', '-'),
    entitlements_file=str(root / 'scripts/macos/launcher/launcher.entitlements'))
collection = COLLECT(exe, a.binaries, a.datas, name='Deimos')
app = BUNDLE(collection, name='Deimos.app', bundle_identifier=info['CFBundleIdentifier'],
    version=info['CFBundleVersion'], info_plist=info)
