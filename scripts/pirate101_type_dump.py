"""Dump the Pirate101 client's type registry (wiztype V2 JSON) from a running
Pirate.exe. Usage: python scripts/pirate101_type_dump.py [pid] [out.json]
Without a pid the first running Pirate101 client is used; the default output
is piratepacer's cache folder, where its memory objects pick the dump up."""
import os
import sys

# Run straight from a checkout, with or without piratepacer installed.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "libs", "piratepacer"))

from piratepacer.install import find_pirate_install  # noqa: E402
from piratepacer.instances import get_pirate_pids  # noqa: E402
from piratepacer.type_dumper import dump_process, dump_file_name  # noqa: E402
from piratepacer.utils import cache_folder  # noqa: E402


def main():
    args = [a for a in sys.argv[1:]]
    pid = int(args.pop(0)) if args and args[0].isdigit() else None
    if pid is None:
        pids = get_pirate_pids()
        if not pids:
            print("no running Pirate101 client")
            return 2
        pid = pids[0]
    out = args.pop(0) if args else None
    if out is None:
        install = find_pirate_install()
        out = cache_folder() / (dump_file_name(install) if install else "pirate101.json")
    data = dump_process(pid, out)
    print(f"wrote {len(data['classes'])} classes to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
