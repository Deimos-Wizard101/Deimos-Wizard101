"""The same command dispatcher as login.rs, using Deimos' existing zhol backend.

Stay in the host process: a child Python would lose the macOS debugger entitlement.
The zhol RPC uses a native executable cave on Linux and a Rosetta-safe import
pointer redirect on macOS, so neither platform needs Windows remote-thread APIs.
"""
import os
import struct
import sys
import time

import zhol

LOGIN_PATTERN = "41 B1 01 45 33 C0 48 8D 55 CF 48 8B 0D"
DEFAULT_LOGIN_WAIT = "600" if sys.platform == "darwin" else "180"
HOOK_PATTERN = "?? ?? ?? ?? ?? ?? ?? 48 8B 01 ?? ?? ?? ?? ?? ?? ?? FF 50 70 84"


def login(pid, username, password):
    process = zhol.Process.open(pid)
    module = process.module("WizardGraphicalClient.exe")
    if module is None:
        raise RuntimeError("WizardGraphicalClient.exe module not found")
    base, size = module
    hits = process.pattern_scan(LOGIN_PATTERN, base, size)
    if len(hits) != 1:
        raise RuntimeError("login dispatcher pattern did not match exactly once")
    address = base + hits[0]
    disp = process.read_bytes(address + 13, 9)
    data = address + 17 + struct.unpack_from("<i", disp)[0]
    function = address + 22 + struct.unpack_from("<i", disp, 5)[0]
    site = 0
    if sys.platform == "linux":
        hits = process.pattern_scan(HOOK_PATTERN, base, size)
        if len(hits) != 1:
            raise RuntimeError("login hook pattern did not match exactly once")
        site = base + hits[0]
        # RPC displaces seven bytes without relocation. This is the same mov
        # from a base register used by the Windows RootWindowHook, not RIP-relative.
        instruction = process.read_bytes(site, 7)
        if instruction[0] not in (0x48, 0x49) or instruction[1] != 0x8B or instruction[2] & 0xC0 != 0x80 or instruction[2] & 7 == 4:
            raise RuntimeError("login hook instruction is not the expected base+disp32 load")
    # A window exists well before Proton finishes constructing the game client.
    deadline = time.monotonic() + float(os.environ.get("WIZLAUNCH_CLIENT_WAIT", DEFAULT_LOGIN_WAIT))
    while not any(process.read_bytes(data, 8)):
        if time.monotonic() >= deadline:
            raise RuntimeError("timed out waiting for the game client to initialize")
        time.sleep(0.1)
    command = ("login " + username + " " + password).encode("utf-8")
    allocations = []
    try:
        text = process.allocate(len(command) + 1)
        allocations.append(text)
        string = process.allocate(32)
        allocations.append(string)
        process.write_bytes(text, command + b"\0")
        process.write_bytes(string, struct.pack("<QQQQ", text, 0, len(command), len(command)))
        # RPC calls this with Win64 entry alignment. Reserve shadow space, pass
        # (game client, string, 0, 1), then return to zhol's restoring trampoline.
        code = bytearray(b"\x48\x83\xec\x28\x41\xb1\x01\x45\x33\xc0\x48\xba")
        code += struct.pack("<Q", string)
        code += b"\x48\xb8" + struct.pack("<Q", data) + b"\x48\x8b\x08"
        code += b"\x48\xb8" + struct.pack("<Q", function) + b"\xff\xd0\x48\x83\xc4\x28\xc3"
        if not process.rpc_via_hijack(site, bytes(code), 7, 0, int(os.environ.get("WIZLAUNCH_LOGIN_WAIT", DEFAULT_LOGIN_WAIT)) * 1000):
            raise RuntimeError("timed out waiting for the login dispatcher")
    finally:
        # Credentials need not remain in the scratch arena after dispatch.
        if allocations:
            process.write_bytes(allocations[0], b"\0" * (len(command) + 1))
        for allocation in reversed(allocations):
            process.free(allocation)
