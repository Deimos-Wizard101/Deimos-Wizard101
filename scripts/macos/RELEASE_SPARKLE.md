# macOS bundles and local Sparkle tests

`nix run` remains a development launch. Sparkle runs in the self-contained
`Deimos.app` produced by these scripts, outside the read-only Nix store.

## Test an update without publishing anything

On an arm64 Mac with Nix and Apple's Command Line Tools installed, run from the
repository root:

```sh
nix develop .#macos-bundle --command python3 scripts/macos/test_updates.py
```

The script downloads a checksum-pinned Sparkle distribution, builds the app,
checks its signatures and portable library links, and smoke-tests its packaged
interpreter. It also checks real frozen spawn/resource-tracker processes before
any GUI launch. The first build can take several minutes. **By default it stops
after preparing the test; it does not open Deimos.** The interactive macOS flow
is not yet verified. To explicitly opt into opening the GUI and installing the
local update, add `--launch` to the command above.

It creates/reuses a **test-only** Keychain account named
`com.slackaduts.deimos.sparkletest.updates`. Allow Sparkle's key tools to access
that item when macOS asks. No production update key is used or exported.

With `--launch`, the script then:

1. Creates builds `1.0` and `1.1` from identical application code, under the
   separate bundle identifier `com.slackaduts.deimos.sparkletest`.
2. Signs the newer archive with Sparkle's tool and verifies the signature.
3. Serves just that archive and its appcast on a randomly allocated loopback port.
4. Opens the older app from a writable test directory.
5. Waits for you to click **Check for Updates**, then install build `1.1`.
6. Prints `PASS` only when the installed bundle is `1.1` and that bundle has
   relaunched and successfully started Sparkle at the same location.

Keep the terminal open until it reports success. It times out after 15 minutes;
`--timeout 1800` allows longer. Build output and test files stay under
`~/Library/Caches/Deimos/update-tests/run-*` for inspection. Close the test app
before removing that run's directory. The test app uses the normal Deimos data
files, so close your regular Deimos instance first. It does not launch game
clients automatically.

The test feed uses HTTP **only on localhost**, with an ATS exception present
only in the test bundle. No remote service, release upload, production feed
change, system certificate installation, or disabling of signature checks is
involved. This exercises full-archive updates, not delta updates or Apple's
notarization/Gatekeeper distribution checks. For Sparkle diagnostics, use
Console.app and filter for `Deimos`, `Sparkle`, or `Updater`.

## Build a distributable app

```sh
nix develop .#macos-bundle --command python3 scripts/macos/build_app.py \
  --public-key '<production Sparkle public key>' \
  --feed-url 'https://your-host/appcast.xml'
```

Output: `scripts/macos/target/dist/Deimos.app`. The build uses Python 3.13 from
the active environment and PyInstaller to bundle libpython, Qt, Python packages,
and native extensions. The signed PyInstaller bootloader is the interpreter
host and carries the debugger entitlement; the development Rust launcher is
not needed inside this app. Sparkle is embedded afterward and the outer bundle
is re-signed without rewriting Sparkle's nested helper signatures.

Use `--version` to override the build number without editing Deimos.py,
`--sparkle-dir` to use a previously unpacked Sparkle distribution, and
`--sign-identity 'Developer ID Application: ...'` for your signing identity.
Signing defaults to ad-hoc for local testing. Public distribution still requires
appropriate Developer ID signing/notarization and testing on a clean Mac.
The build fails if signatures, required imports, or portability checks fail.

A Python-only checkout can use its already configured `.venv-macos` instead:

```sh
.venv-macos/bin/python3 -m pip install 'pyinstaller>=6,<7'
.venv-macos/bin/python3 scripts/macos/test_updates.py
```

Set up that environment first with `python3.13 scripts/macos/run.py --setup`
(which starts Deimos when setup finishes; close it before testing).
`scripts/macos/build_app.sh` remains a wrapper around `build_app.py`; it accepts
`SU_PUBLIC_ED_KEY`, `SPARKLE_DIR`, `DEIMOS_VERSION`, and `PYO3_PYTHON` as before.

Releases are built by `.github/workflows/release.yml`. `package_release.py` zips
the app and writes an `appcast.xml` signed with the `SPARKLE_PRIVATE_KEY` repository
secret; both are attached to the GitHub release, where installed apps look for the
newest `appcast.xml`. Keep that key: apps only accept updates signed with the one
they shipped with. Never publish the local test app or feed. See [Sparkle's update documentation](https://sparkle-project.org/documentation/).
