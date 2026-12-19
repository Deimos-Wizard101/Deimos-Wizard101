# Linux packaging

## AppImage — viable, and the recommended format

AppImages are not sandboxed. Deimos reads the game client's `/proc/<pid>/mem`
while the client runs on the host under Steam/Proton, so an unsandboxed format
is a hard requirement.

`AppRun` pins `QT_QPA_PLATFORM=xcb` and bundles `xdotool`. Those two are what
make the Hyprland-verified behaviour carry to other desktops; see
`scripts/linux/de_check.py` to confirm a given desktop before shipping to it.

Build inputs still needed:

* **Python 3.13 + the wheels from `pyproject.toml`** (PyQt6, numpy, shapely,
  katsuba, keystone-engine, wiztype...).
* **The native extensions: `zhol.so`, `kinif.so`, `wizlaunch.so`**, placed in
  `usr/lib/deimos/native/`. `kinif` and `wizlaunch` build from `libs/` in this
  repo; **`zhol` does not live here or in the Deimos org** and has to be built
  from its own checkout.
* **Build on the oldest glibc you intend to support** — an AppImage is only as
  portable as the glibc it links. Build it on `ubuntu-22.04` (glibc 2.35), not
  on NixOS, or it will refuse to start on most distros.

## Flatpak — not possible without re-architecting

Flatpak always runs the app in its own PID namespace (`bwrap --unshare-pid`) and
offers no way to opt out: `--share` accepts only `network` and `ipc`
(`flatpak 1.18.1`). Host processes therefore do not exist in the sandbox's
`/proc`, so `/proc/<game-pid>/mem` cannot be opened at all. Verified directly:

    $ bwrap --dev-bind / / --proc /proc            ... /proc/<hostpid> -> mem READABLE
    $ bwrap --dev-bind / / --unshare-pid --proc /proc ... No such file or directory

`--filesystem=host` does not help — the sandbox gets its own procfs, not the
host's. Shipping Flatpak would mean splitting the whole memory layer into a
host-side daemon reached over `flatpak-spawn --host`, which is a re-architecture
of zhol rather than a packaging change.
