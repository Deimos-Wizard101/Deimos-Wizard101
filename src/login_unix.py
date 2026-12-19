"""The same command dispatcher as login.rs, using Deimos' existing zhol backend.

Stay in the host process: a child Python would lose the macOS debugger entitlement.
Both platforms dispatch from the UI update site. On macOS, zhol applies the
temporary patch through a guest W^X write so Rosetta sees the updated code.
"""
import os
import struct
import sys
import time

import zhol

LOGIN_PATTERN = "41 B1 01 45 33 C0 48 8D 55 CF 48 8B 0D"
DEFAULT_LOGIN_WAIT = "600" if sys.platform == "darwin" else "180"
HOOK_PATTERN = "?? ?? ?? ?? ?? ?? ?? 48 8B 01 ?? ?? ?? ?? ?? ?? ?? FF 50 70 84"


def _ui_login_trampoline(done, code, original, resume):
    # Claim before calling: the dispatcher can itself pump UI messages.
    # At this inline site RSP is explicitly aligned, unlike a called function's
    # entry RSP. Reserve 32 bytes of Win64 shadow space instead of 40.
    body = b"\x55\x48\x89\xe5\x48\x83\xe4\xf0"
    body += b"\x48\x83\xec\x20" + code[4:-5] + b"\x48\x83\xc4\x20"
    body += b"\x48\x89\xec\x5d"
    body += b"\x48\xb8" + struct.pack("<Q", done) + b"\xc6\x00\x01"
    save = b"\x50\x51\x52\x41\x50\x41\x51\x41\x52\x41\x53\x9c"
    claim = b"\x49\xbb" + struct.pack("<Q", done)
    claim += b"\x31\xc0\xb2\x02\xf0\x41\x0f\xb0\x13"
    restore = b"\x9d\x41\x5b\x41\x5a\x41\x59\x41\x58\x5a\x59\x58"
    return (save + claim + b"\x0f\x85" + struct.pack("<i", len(body)) + body
            + restore + original + b"\xff\x25\0\0\0\0" + struct.pack("<Q", resume))


def _dispatch_macos_ui(process, site, code, timeout):
    original = process.read_bytes(site, 7)
    done = process.allocate(8)
    process.write_bytes(done, bytes(8))
    trampoline = _ui_login_trampoline(done, code, original, site + 7)
    cave = process.allocate_near(len(trampoline), site)
    process.write_bytes(cave, trampoline)
    patch = b"\xe9" + struct.pack("<i", cave - site - 5) + b"\x90\x90"
    # The guest W^X write invalidates Rosetta's translated copy of the UI code.
    # Keep the executable page and guard allocated: an in-flight UI invocation
    # can still return through them after the patch is removed.
    try:
        process.write_code(site, patch)
        deadline = time.monotonic() + timeout
        while process.read_bytes(done, 1) != b"\x01":
            if time.monotonic() >= deadline:
                raise RuntimeError("timed out waiting for UI-thread login; close this client before retrying")
            time.sleep(0.1)
    finally:
        process.write_code(site, original)


def _wait_for_login(process, data, timeout):
    deadline = time.monotonic() + timeout
    while True:
        client = struct.unpack("<Q", process.read_bytes(data, 8))[0]
        # GameClient.user_id uses this account-level field, populated by
        # MSG_USER_VALIDATE before character selection (not the character GID).
        if client and any(process.read_bytes(client + 0x21258, 8)):
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("login command ran but the game did not confirm authentication; check the game for a login error")
        time.sleep(0.1)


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
    if sys.platform in ("linux", "darwin"):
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
    release_credentials = True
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
        timeout = int(os.environ.get("WIZLAUNCH_LOGIN_WAIT", DEFAULT_LOGIN_WAIT))
        if sys.platform == "darwin":
            # A generic timer import may execute on a startup/worker thread.
            # Use the same UI update site as Windows and Linux instead.
            release_credentials = False
            _dispatch_macos_ui(process, site, bytes(code), timeout)
            release_credentials = True
            _wait_for_login(process, data, timeout)
        elif not process.rpc_via_hijack(site, bytes(code), 7, 0, timeout * 1000):
            raise RuntimeError("timed out waiting for the login dispatcher")
    finally:
        # After authentication (or rejection), erase the temporary credentials.
        # If UI dispatch itself timed out, its code may still be executing; do
        # not reclaim buffers it can reference. Closing that client releases them.
        if allocations and release_credentials:
            process.write_bytes(allocations[0], b"\0" * (len(command) + 1))
        if release_credentials:
            for allocation in reversed(allocations):
                process.free(allocation)
