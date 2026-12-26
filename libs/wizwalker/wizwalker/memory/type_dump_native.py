"""Use wiztype's parser with wizwalker's native process access."""
from memobj import Process
import pymem
import pymem.process

from .memory_reader import MemoryReader


class NativeTypeProcess(Process):
    process_64_bit = True

    def __init__(self, process):
        self._process = process
        self._modules = {}

    def read_memory(self, address, size):
        return self._process.read_bytes(address, size)

    def scan_memory(self, pattern, *, module=None):
        if module is None:
            raise ValueError("Type registry scans require a module")
        if module not in self._modules:
            handle = self._process.process_handle
            image = pymem.process.module_from_name(handle, module)
            if image is None:
                raise ValueError(f"{module} module not found")
            self._modules[module] = MemoryReader._read_module_regions(handle, image)
        return MemoryReader._scan_cached_regions(self._modules[module], pattern, True)


def get_native_type_tree(process=None):
    from wiztype.type_tree import get_hash_nodes

    if process is None:
        from wizwalker.utils import get_all_wizard_handles, get_pid_from_handle
        handles = get_all_wizard_handles()
        if not handles:
            raise RuntimeError("No running Wizard101 client for type registry lookup")
        process = pymem.Pymem()
        process.open_process_from_id(get_pid_from_handle(handles[0]))

    # Passing a reader avoids wiztype's WindowsProcess.from_name call and binds
    # the registry to the client being hooked when multiple clients are running.
    nodes = get_hash_nodes(NativeTypeProcess(process))
    return {node.node_data.name: node for node in nodes if not node.is_leaf}
