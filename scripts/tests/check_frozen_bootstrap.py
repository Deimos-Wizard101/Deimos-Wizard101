"""Build a tiny frozen executable and exercise real multiprocessing dispatch.

Run with a Python environment containing PyInstaller; no Deimos GUI or keyring
modules are imported by this test.
"""
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    bootstrap_dir = Path(__file__).resolve().parents[1] / 'macos'
    with tempfile.TemporaryDirectory(prefix='deimos-frozen-check-') as directory:
        work = Path(directory)
        entry = work / 'probe.py'
        entry.write_text('from frozen_bootstrap import bootstrap\nbootstrap()\n'
                         'print("APPLICATION_ENTRY_REACHED", flush=True)\n')
        subprocess.run([
            sys.executable, '-m', 'PyInstaller', '--noconfirm', '--log-level', 'WARN',
            '--paths', str(bootstrap_dir), '--distpath', str(work / 'dist'),
            '--workpath', str(work / 'build'), '--specpath', str(work), str(entry),
        ], check=True, timeout=180)
        executable = work / 'dist/probe/probe'
        result = subprocess.run([executable, '--deimos-process-check'],
                                capture_output=True, text=True, timeout=20)
        assert result.returncode == 0, result.stderr
        assert 'Frozen spawn and resource tracker check passed' in result.stdout, result.stdout
        assert 'APPLICATION_ENTRY_REACHED' not in result.stdout, result.stdout
        assert 'resource_tracker:' not in result.stderr, result.stderr
        for args in (['-c', 'print("unexpected")'], ['-m', 'unhandled_helper']):
            result = subprocess.run([executable, *args], capture_output=True, text=True, timeout=5)
            assert result.returncode != 0
            assert 'APPLICATION_ENTRY_REACHED' not in result.stdout
            assert 'Refusing to start Deimos' in result.stderr, result.stderr
        print('PASS: frozen helpers exit without reaching application startup')


if __name__ == '__main__':
    main()
