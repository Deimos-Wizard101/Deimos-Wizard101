#!/usr/bin/env bash
# Build Deimos.AppImage.
#
# RUN THIS ON OLD GLIBC, NOT ON NIXOS. An AppImage is only as portable as the
# glibc it links against; built on a current rolling distro it refuses to start
# on anything older. Use ubuntu-22.04 (glibc 2.35) -- the CI runner, a container,
# or a VM. See README.md in this directory.
#
# Inputs:
#   DEIMOS_NATIVE_DIR  directory holding zhol.so, kinif.so, wizlaunch.so
#                      (default: ~/.local/share/Deimos-linux/py). zhol builds
#                      from github.com/Slackaduts/zhol with the `python` feature.
#   ARCH               appimagetool arch (default: x86_64)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
HERE="$REPO/scripts/linux/appimage"
ARCH="${ARCH:-x86_64}"
APPDIR="$REPO/build/AppDir"
export DEIMOS_NATIVE_DIR="${DEIMOS_NATIVE_DIR:-$HOME/.local/share/Deimos-linux/py}"

VERSION="$(sed -n "s/^tool_version:[[:space:]]*str[[:space:]]*=[[:space:]]*['\"]\([^'\"]*\)['\"].*/\1/p" "$REPO/Deimos.py" | head -1)"
[ -n "$VERSION" ] || { echo "could not read tool_version from Deimos.py" >&2; exit 1; }
echo "==> Deimos $VERSION ($ARCH), native extensions from $DEIMOS_NATIVE_DIR"

for so in zhol.so kinif.so wizlaunch.so; do
    [ -f "$DEIMOS_NATIVE_DIR/$so" ] || {
        echo "missing $DEIMOS_NATIVE_DIR/$so -- build the native extensions first" >&2
        exit 1
    }
done

# xdotool is a hard runtime dependency of the Linux backend (window geometry and
# focus), so it ships inside rather than being assumed on the host.
XDOTOOL="$(command -v xdotool || true)"
[ -n "$XDOTOOL" ] || { echo "xdotool not found; install it so it can be bundled" >&2; exit 1; }

echo "==> PyInstaller"
cd "$REPO"
rm -rf build/AppDir dist/Deimos
python -m PyInstaller --noconfirm --clean Deimos-linux.spec

echo "==> assembling AppDir"
mkdir -p "$APPDIR/usr/bin/helpers" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a dist/Deimos/. "$APPDIR/usr/bin/"
install -m755 "$HERE/AppRun" "$APPDIR/AppRun"
install -m644 "$HERE/deimos.desktop" "$APPDIR/deimos.desktop"
install -m644 "$HERE/deimos.desktop" "$APPDIR/usr/share/applications/deimos.desktop"
install -m644 "$REPO/Deimos-logo.png" "$APPDIR/deimos.png"
install -m644 "$REPO/Deimos-logo.png" \
    "$APPDIR/usr/share/icons/hicolor/256x256/apps/deimos.png"

# Bundle xdotool with the shared libraries it needs; the host may have neither.
install -m755 "$XDOTOOL" "$APPDIR/usr/bin/helpers/xdotool"
ldd "$XDOTOOL" | awk '/=> \//{print $3}' | while read -r lib; do
    case "$(basename "$lib")" in
        libc.so.*|libm.so.*|libpthread.so.*|libdl.so.*|ld-linux*) continue ;;
    esac
    cp -n "$lib" "$APPDIR/usr/bin/" 2>/dev/null || true
done

echo "==> appimagetool"
TOOL="$REPO/build/appimagetool-$ARCH.AppImage"
if [ ! -x "$TOOL" ]; then
    curl -fsSL -o "$TOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
    chmod +x "$TOOL"
fi
# --appimage-extract-and-run: appimagetool is itself an AppImage and needs FUSE,
# which CI containers don't have.
OUT="$REPO/dist/Deimos-$VERSION-$ARCH.AppImage"
ARCH="$ARCH" "$TOOL" --appimage-extract-and-run "$APPDIR" "$OUT"

echo "==> $OUT"
ls -lh "$OUT"
