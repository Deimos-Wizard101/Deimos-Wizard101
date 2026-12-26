# -*- mode: python ; coding: utf-8 -*-
# Linux build for the AppImage. Differs from Deimos.spec (Windows) in three ways:
# onedir instead of onefile (AppImage supplies its own compressed container, and
# a onefile bootloader would unpack to /tmp on every launch); no .ico/manifest/
# version resource, which are PE-only; and the Linux native extensions plus the
# pymem shim are bundled explicitly.
import os
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

hiddenimports = (
    collect_submodules('wizwalker')
    + collect_submodules('wizwalker.extensions.wizsprinter')
    + collect_submodules('wizwalker.extensions.wizsprinter.combat_backends')
    + collect_submodules('wizsprinter')
    + collect_submodules('lark')
    + collect_submodules('piratepacer')
)

datas = [
    ('Deimos-logo.png', '.'),
    ('locale', 'locale'),
]
# piratepacer ships its fallback type dump as package data.
datas += collect_data_files('piratepacer')
for pkg in ('wizwalker.extensions.wizsprinter',
            'wizwalker.extensions.wizsprinter.combat_backends'):
    datas += collect_data_files(pkg)
    datas += collect_data_files(pkg, include_py_files=True)

# The zhol-backed pymem shim is imported by module name, not by path, so it has
# to be inside the bundle rather than on PYTHONPATH.
datas += [('src/linux_backend', 'linux_backend')]

# zhol/kinif/wizlaunch are compiled extensions built outside PyInstaller's view.
# DEIMOS_NATIVE_DIR points at the directory holding them.
_native = os.environ.get(
    'DEIMOS_NATIVE_DIR',
    os.path.expanduser('~/.local/share/Deimos-linux/py'),
)
binaries = []
for _so in ('zhol.so', 'kinif.so', 'wizlaunch.so'):
    _p = os.path.join(_native, _so)
    if os.path.exists(_p):
        binaries.append((_p, '.'))
    else:
        raise SystemExit(
            f"{_p} not found. Build the native extensions first, or set "
            f"DEIMOS_NATIVE_DIR to the directory containing {_so}."
        )

# wizpatch is a normal Linux binary here (no .exe), used by "verify files before
# launch". Optional: the feature no-ops without it.
_wizpatch = os.path.join('libs', 'wizpatch', 'target', 'release', 'wizpatch')
if os.path.exists(_wizpatch):
    datas += [(_wizpatch, '.')]
else:
    print(f"WARNING: {_wizpatch} not found; file patching unavailable in this build.")

a = Analysis(
    ['Deimos.py'],
    pathex=['src/linux_backend'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='Deimos',
    debug=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False,
    upx=False,
    name='Deimos',
)
