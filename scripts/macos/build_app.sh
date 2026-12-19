#!/usr/bin/env bash
# Assemble Deimos.app — the macOS bundle Sparkle updates.
#
# Layout:
#   Deimos.app/Contents/
#     Info.plist                      (from Deimos-Info.plist.in; version + pubkey)
#     MacOS/deimos-launcher           (the signed libpython host; CFBundleExecutable)
#     Resources/app/                  Deimos.py, src/, deimosgui/, assets, libs/wiz*
#     Resources/py/                   zhol.so, kinif.so, wizlaunch.so
#     Resources/python/               embedded interpreter + site-packages (PyQt6,
#                                     pyobjc-*, numpy, shapely, …)
#     Frameworks/Sparkle.framework    the updater
#
# Launched by LaunchServices, the executable gets no args and no PYTHONPATH, so
# the launcher must run in BUNDLE MODE: when it has no script arg, resolve
# Resources/app/Deimos.py and build PYTHONPATH from the bundle dirs itself (see
# the launcher change in launcher/src/main.rs — bundle_mode()).
#
# Run on macOS (needs cargo, a python3.13 pyo3 can link, and the Sparkle release).
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"

VERSION="${DEIMOS_VERSION:-$(grep -oE 'v?[0-9]+\.[0-9]+\.[0-9]+' "$ROOT/Deimos.py" | head -1 | tr -d v)}"
SU_PUBLIC_ED_KEY="${SU_PUBLIC_ED_KEY:?set SU_PUBLIC_ED_KEY to the base64 EdDSA public key from Sparkle generate_keys}"
SPARKLE_DIR="${SPARKLE_DIR:?set SPARKLE_DIR to an unpacked Sparkle release (contains Sparkle.framework + bin/)}"
APP="target/Deimos.app"
C="$APP/Contents"

echo "==> Deimos $VERSION"
rm -rf "$APP"
mkdir -p "$C/MacOS" "$C/Resources/app" "$C/Resources/py" "$C/Frameworks"

# 1) launcher (build + sign happens in launcher/build.sh; here we just place it)
( cd launcher && PYO3_PYTHON="${PYO3_PYTHON:-python3.13}" cargo build --release )
cp launcher/target/release/deimos-launcher "$C/MacOS/deimos-launcher"

# 2) Info.plist
sed -e "s/@VERSION@/$VERSION/g" -e "s|@SU_PUBLIC_ED_KEY@|$SU_PUBLIC_ED_KEY|g" \
    Deimos-Info.plist.in > "$C/Info.plist"

# 3) Deimos app code
for p in Deimos.py src deimosgui assets locales libs/wizwalker libs/wizsprinter libs/wizlaunch; do
    [ -e "$ROOT/$p" ] && cp -R "$ROOT/$p" "$C/Resources/app/$(dirname "$p" | sed 's|^\.$||')" 2>/dev/null || \
        { mkdir -p "$C/Resources/app/$(dirname "$p")"; cp -R "$ROOT/$p" "$C/Resources/app/$p"; }
done

# 4) native backend extensions
cp "$ROOT"/../../.local/share/Deimos-linux/py/*.so "$C/Resources/py/" 2>/dev/null || \
    echo "NOTE: copy the macOS-built zhol.so/kinif.so/wizlaunch.so into $C/Resources/py/"

# 5) embedded Python + site-packages
#    TODO(macos): make this relocatable. Simplest correct route is to copy the
#    venv and rewrite dylib load paths, or use `python -m venv --copies` + a
#    relocatable Python.framework. The launcher sets PYTHONHOME to Resources/python.
echo "TODO(macos): embed a relocatable python + venv site-packages into $C/Resources/python/"
echo "            (PyQt6, pyobjc-framework-Quartz, pyobjc-framework-Cocoa, numpy, shapely, …)"

# 6) Sparkle
cp -R "$SPARKLE_DIR/Sparkle.framework" "$C/Frameworks/"

# 7) sign deep (ad-hoc today; a stable identity makes TCC grants persist)
codesign --force --deep --sign - --entitlements launcher/launcher.entitlements "$APP" || \
    echo "NOTE: sign Frameworks/Sparkle.framework and the app; XPC services inside Sparkle must be signed too"

echo "built: $(pwd)/$APP  (version $VERSION)"
echo "next: zip it, sign_update the zip, add an <item> to appcast.xml — see RELEASE_SPARKLE.md"
