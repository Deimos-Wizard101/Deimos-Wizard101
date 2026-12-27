"""Exercise real embedded CPython finalization, including its resource tracker."""
import subprocess
import sys
import tempfile
from pathlib import Path


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    script = root / "shutdown.py"
    marker = root / "finished"
    script.write_text('''
import atexit
import multiprocessing
import sys
import threading
from pathlib import Path

assert sys._deimos_launcher
ctx = multiprocessing.get_context("spawn")
queue = ctx.Queue()
queue.put("ready")
assert queue.get(timeout=2) == "ready"
queue.close()
queue.join_thread()
worker = threading.Thread(target=lambda: None)
worker.start()
worker.join()
atexit.register(lambda: Path(sys.argv[1]).write_text("clean"))
''')
    result = subprocess.run([sys.argv[1], str(script), str(marker)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert marker.read_text() == "clean"
    assert "leaked semaphore" not in result.stderr, result.stderr
    print("Embedded Python shutdown passed")
