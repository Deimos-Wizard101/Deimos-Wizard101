"""macOS self-update via Sparkle (PyObjC).

On macOS, Deimos ships as a ``.app`` bundle with ``Sparkle.framework`` embedded in
``Contents/Frameworks`` and the feed URL + EdDSA public key declared in Info.plist
(``SUFeedURL`` / ``SUPublicEDKey``). This module loads that framework at runtime and
starts Sparkle's standard updater, so Deimos checks its appcast and installs
signed updates through Sparkle's own UI — the native-Mac equivalent of the
Windows GitHub-release updater in :mod:`src.updater`.

It is deliberately self-contained and fails soft: off macOS, without PyObjC, or
when the framework / bundle metadata isn't present (a dev run of ``Deimos.py``
rather than the built ``.app``), every entry point simply logs and returns False
instead of raising into startup.

Threading: Sparkle is Cocoa UI and must be touched only on the main (AppKit)
thread. Deimos runs its Qt GUI on the main thread and the async backend — from
which update checks are triggered — on a daemon thread, so every Cocoa call here
is marshalled onto the main thread via ``NSOperationQueue.mainQueue``.
"""
from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

# Strong references: Sparkle's controller/updater must outlive this call or ObjC
# deallocates them and background checks stop.
_controller = None
_started = False


def _on_main(fn):
    """Run ``fn`` on the main (AppKit) thread and don't wait for it."""
    from Foundation import NSOperationQueue

    NSOperationQueue.mainQueue().addOperationWithBlock_(fn)


def available() -> bool:
    """True when Sparkle can run here: macOS, PyObjC present, and the framework
    is embedded in the running bundle (i.e. the built ``.app``, not a dev run)."""
    if sys.platform != "darwin":
        return False
    try:
        import objc  # noqa: F401
        from Foundation import NSBundle
    except ImportError:
        return False
    return _framework_path(NSBundle) is not None


def _framework_path(NSBundle):
    """Path to the embedded ``Sparkle.framework`` or None."""
    main = NSBundle.mainBundle()
    priv = main.privateFrameworksPath() if main else None
    if not priv:
        return None
    fw = Path(priv) / "Sparkle.framework"
    return fw if fw.exists() else None


def started() -> bool:
    return _started


def start() -> bool:
    """Load Sparkle and start its standard updater (idempotent).

    Begins Sparkle's automatic/background checks per Info.plist
    (``SUEnableAutomaticChecks`` / ``SUScheduledCheckInterval``). Safe to call
    from any thread; the work is dispatched to the main thread.
    """
    global _started
    if _started:
        return True
    if sys.platform != "darwin":
        return False
    try:
        import objc
        from Foundation import NSBundle
    except ImportError:
        logger.debug("Sparkle: PyObjC not available; skipping macOS updater")
        return False

    fw = _framework_path(NSBundle)
    if fw is None:
        logger.debug("Sparkle: framework not embedded (dev run?); skipping updater")
        return False

    def _init():
        global _controller, _started
        if _started:
            return
        bundle = NSBundle.bundleWithPath_(str(fw))
        if bundle is None or not bundle.load():
            logger.warning(f"Sparkle: failed to load framework at {fw}")
            return
        try:
            SPUStandardUpdaterController = objc.lookUpClass("SPUStandardUpdaterController")
        except objc.error as exc:  # class missing -> framework too old / wrong
            logger.warning(f"Sparkle: SPUStandardUpdaterController unavailable: {exc}")
            return
        # startingUpdater=True reads the feed URL + public key from Info.plist and
        # begins scheduled checks; delegates are optional (standard UI).
        _controller = (
            SPUStandardUpdaterController.alloc()
            .initWithStartingUpdater_updaterDelegate_userDriverDelegate_(True, None, None)
        )
        _started = True
        logger.info("Sparkle updater started")
        # Record framework startup after relaunch, rather than mistaking an
        # on-disk replacement for a working app in the isolated update test.
        main = NSBundle.mainBundle()
        if main.bundleIdentifier() == "com.slackaduts.deimos.sparkletest":
            receipt = main.objectForInfoDictionaryKey_("DeimosSparkleTestReceipt")
            if receipt:
                import json
                try:
                    Path(receipt).write_text(json.dumps({
                        "version": str(main.objectForInfoDictionaryKey_("CFBundleVersion")),
                        "app": str(main.bundlePath()),
                    }))
                except OSError as exc:
                    logger.warning(f"Sparkle test receipt failed: {exc}")

    _on_main(_init)
    # _started is set on the main thread; report the attempt, not the result.
    return True


def check_for_updates() -> bool:
    """User-initiated check — shows Sparkle's UI even when already up to date.

    Starts the updater first if needed. Safe to call from any thread.
    """
    if sys.platform != "darwin":
        return False
    if not _started:
        start()

    def _check():
        if _controller is not None:
            _controller.checkForUpdates_(None)

    _on_main(_check)
    return True
