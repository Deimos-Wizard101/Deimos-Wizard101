import json
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = Path(SPECPATH).parents[1]
sys.path.insert(0, str(root / 'src/linux_backend'))
info = json.loads(Path(os.environ['DEIMOS_BUNDLE_INFO']).read_text())
hidden = ['zhol', 'kinif', 'wizlaunch', 'objc', 'Foundation', 'AppKit', 'Quartz', 'ApplicationServices']
data = [(str(root / 'locale'), 'locale'), (str(root / 'Deimos-logo.png'), '.')]
binaries = []
for package in ('wizwalker', 'wizwalker.extensions.wizsprinter', 'lark', 'katsuba', 'wiztype', 'keystone'):
    hidden += collect_submodules(package)
    data += collect_data_files(package, include_py_files=package.startswith('wizwalker.extensions'))
    binaries += collect_dynamic_libs(package)

a = Analysis([str(root / 'Deimos.py')],
    pathex=[str(root / 'src/linux_backend'), str(root)],
    binaries=binaries, datas=data, hiddenimports=hidden,
    runtime_hooks=[str(root / 'scripts/macos/frozen_runtime.py')], excludes=['tkinter'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Deimos', console=False,
    argv_emulation=False, codesign_identity=os.environ.get('DEIMOS_SIGN_IDENTITY', '-'),
    entitlements_file=str(root / 'scripts/macos/launcher/launcher.entitlements'))
collection = COLLECT(exe, a.binaries, a.datas, name='Deimos')
app = BUNDLE(collection, name='Deimos.app', bundle_identifier=info['CFBundleIdentifier'],
    version=info['CFBundleVersion'], info_plist=info)
