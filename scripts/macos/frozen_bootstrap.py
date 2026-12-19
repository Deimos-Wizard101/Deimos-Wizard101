"""Dispatch frozen Python helpers before any Deimos imports or side effects."""
import multiprocessing
import sys


def bootstrap():
    # This must run as the entry point, AFTER PyInstaller's runtime hooks have
    # replaced freeze_support. Custom runtime hooks run too early.
    multiprocessing.freeze_support()
    if any(arg in ('-c', '-m', '--multiprocessing-fork') for arg in sys.argv[1:]):
        raise SystemExit('Refusing to start Deimos for an unhandled Python helper invocation')
    if '--deimos-process-check' in sys.argv:
        import time
        ctx = multiprocessing.get_context('spawn')
        queue = ctx.Queue()
        try:
            queue.put('ready')
            assert queue.get(timeout=5) == 'ready'
        finally:
            queue.close()
            queue.join_thread()
        worker = ctx.Process(target=time.sleep, args=(0,))
        worker.start()
        worker.join(5)
        if worker.is_alive():
            worker.terminate()
            worker.join(5)
            raise SystemExit('Frozen process check timed out')
        if worker.exitcode != 0:
            raise SystemExit(f'Frozen worker failed: {worker.exitcode}')
        print('Frozen spawn and resource tracker check passed', flush=True)
        raise SystemExit(0)
