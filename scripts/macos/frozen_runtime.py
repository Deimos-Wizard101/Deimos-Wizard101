"""Frozen app entry point, executed after PyInstaller's runtime hooks."""
import os
import sys
from frozen_bootstrap import bootstrap

bootstrap()

# The PyInstaller bootloader itself carries the debugger entitlement, so do not
# build/re-exec the development Rust host from inside the installed app.
sys._deimos_launcher = True
os.chdir(sys._MEIPASS)

if '--deimos-bundle-check' in sys.argv:
    import zhol
    import kinif
    import wizlaunch
    import wizwalker
    import wizwalker.extensions.wizsprinter.resolution_hook
    import katsuba.op
    import wiztype
    import keystone
    if keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_64).asm('nop')[0] != [0x90]:
        raise RuntimeError('Packaged Keystone assembler failed its smoke test')
    from PyQt6 import QtWidgets
    from Foundation import NSBundle
    from src import macos_sparkle
    if not macos_sparkle.available():
        raise RuntimeError('Sparkle framework is unavailable in the frozen app')
    framework = NSBundle.bundleWithPath_(str(macos_sparkle._framework_path(NSBundle)))
    if not framework.load():
        raise RuntimeError('Sparkle framework failed to load')
    print('Bundle interpreter, native modules, Qt, and Sparkle loaded successfully', flush=True)
    raise SystemExit(0)

# The test must record the relaunched updater even when the user's ordinary
# automatic-update preference is off. start() queues initialization for the
# main event loop; the test feed still requires a manual update check.
from Foundation import NSBundle
if NSBundle.mainBundle().bundleIdentifier() == 'com.slackaduts.deimos.sparkletest':
    import fcntl
    receipt = NSBundle.mainBundle().objectForInfoDictionaryKey_('DeimosSparkleTestReceipt')
    # Keep this descriptor alive until exit; duplicate test-app launches must
    # never reach GUI/keyring initialization, even with no helper arguments.
    _instance_lock = open(str(receipt) + '.lock', 'a')
    try:
        fcntl.flock(_instance_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('This update-test app is already running')
    from src import macos_sparkle
    macos_sparkle.start()

import runpy
runpy.run_module('Deimos', run_name='__main__')
