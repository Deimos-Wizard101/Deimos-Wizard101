# Deimos macOS updates (Sparkle)

Deimos on macOS ships as `Deimos.app` with [Sparkle](https://sparkle-project.org)
embedded, and auto-updates from an EdDSA-signed appcast — the native-Mac analogue
of the Windows GitHub-exe updater (`src/updater.py`). This is wired on the Python
side already:

- `src/macos_sparkle.py` — loads `Sparkle.framework` from the running bundle and
  starts `SPUStandardUpdaterController` (on the main thread). No-ops in a dev run.
- `Deimos.py::_check_for_updates` — on `darwin`, delegates to Sparkle (startup =
  background check; the "Check for Updates" button = foreground check with UI).
- `scripts/macos/Deimos-Info.plist.in` — bundle metadata + `SUFeedURL` /
  `SUPublicEDKey` / check settings.
- `scripts/macos/build_app.sh` — assembles `Deimos.app`.

## One-time setup

1. **Keys** (Sparkle ships `generate_keys` in its release `bin/`):
   ```
   ./bin/generate_keys            # stores the PRIVATE key in the login Keychain
   ```
   It prints the base64 **public** key → put it in `Deimos-Info.plist.in`'s
   `SUPublicEDKey` (or pass `SU_PUBLIC_ED_KEY=` to `build_app.sh`). The private key
   never leaves the Keychain / CI secret; it signs every release.

2. **Appcast location**: `Deimos-Info.plist.in` points `SUFeedURL` at
   `raw.githubusercontent.com/.../main/appcast.xml`. Commit `appcast.xml` at the
   repo root (or change the URL to GitHub Pages / a release asset).

## The launcher must be bundle-aware

The `.app`'s `CFBundleExecutable` is `deimos-launcher`, launched by LaunchServices
with **no script arg and no `PYTHONPATH`**. Add a BUNDLE MODE to
`launcher/src/main.rs`: when invoked with no script argument, resolve the
executable's `../Resources/app/Deimos.py`, set `PYTHONHOME` to
`../Resources/python`, and build `PYTHONPATH` from `Resources/app`,
`Resources/app/src/linux_backend`, `Resources/app/libs/wiz*`, and `Resources/py`.
(Running with an explicit script arg keeps today's dev behaviour.)

## Cut a release

```
SU_PUBLIC_ED_KEY=<pubkey> SPARKLE_DIR=<unpacked-sparkle> ./build_app.sh
ditto -c -k --keepParent target/Deimos.app Deimos-<version>.zip
<sparkle>/bin/sign_update Deimos-<version>.zip        # prints sparkle:edSignature + length
```

Add an `<item>` to `appcast.xml`:

```xml
<item>
  <title>Deimos <version></title>
  <sparkle:version><version></sparkle:version>
  <sparkle:minimumSystemVersion>12.0</sparkle:minimumSystemVersion>
  <enclosure url="https://github.com/Deimos-Wizard101/Deimos-Wizard101/releases/download/v<version>/Deimos-<version>.zip"
             sparkle:edSignature="<edSignature>" length="<length>" type="application/octet-stream"/>
</item>
```

Upload the `.zip` to the GitHub release, commit the updated `appcast.xml`. Running
copies of Deimos then see the new version on their next scheduled/background check.
(Sparkle's `generate_appcast` tool can produce/update the appcast automatically if
you'd rather point it at a folder of signed `.zip`s.)

## Notes

- Updates are **EdDSA-signed**; Sparkle verifies them against `SUPublicEDKey`. The
  `.app` itself is ad-hoc signed today — fine for Sparkle, though a stable signing
  identity also makes the TCC grants (Input Monitoring / Accessibility) persist
  across rebuilds (see `launcher/README.md`).
- Sparkle 2's framework contains XPC services that must be signed when you sign the
  app; `codesign --deep` or signing each nested bundle handles that.
