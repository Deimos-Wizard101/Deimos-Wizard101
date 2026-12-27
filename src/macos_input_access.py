"""The macOS Accessibility permission, which Deimos needs to press keys in the games.

macOS ties the permission to the exact build it was given to. After an update the
old entry stays in System Settings, switched on but without effect, and switching
it off and on does not renew it. It has to be removed before macOS asks again.
"""
import subprocess
import sys


def _bundle_id():
    """The app's identifier, or None when Deimos does not run as an app of its own:
    the permission then belongs to the terminal it was started from."""
    if sys.platform != 'darwin' or not getattr(sys, 'frozen', False):
        return None
    from Foundation import NSBundle
    return NSBundle.mainBundle().bundleIdentifier()


def is_missing() -> bool:
    if _bundle_id() is None:
        return False
    from ApplicationServices import AXIsProcessTrusted
    return not AXIsProcessTrusted()


def needs_restart() -> bool:
    """Whether this process still cannot press keys although it has been allowed to."""
    from Quartz import CGPreflightPostEventAccess
    return not CGPreflightPostEventAccess()


def request():
    """Remove the entry of an earlier build and have macOS ask for this one."""
    from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
    for service in ('Accessibility', 'PostEvent'):
        subprocess.run(['/usr/bin/tccutil', 'reset', service, _bundle_id()], check=True, capture_output=True)
    AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
