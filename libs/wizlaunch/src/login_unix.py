"""The same command dispatcher as login.rs, using Deimos' existing zhol backend.

Stay in the host process: a child Python would lose the macOS debugger entitlement.
Both platforms dispatch from the UI update site. On macOS, zhol applies the
temporary patch through a guest W^X write so Rosetta sees the updated code.

Wizard101 (x64) hands a command string straight to the game client's dispatcher.
Pirate101 (x86) has no such entry point: its login is an event the console
command handler raises, so the string goes to the console executor instead, which
parses it and invokes the registered handler with the object it was registered
with. zhol's rpc_via_hijack builds an x86-64 trampoline, so the 32-bit client
gets a guarded one-shot payload through install_hook instead.
"""
import os
import re
import struct
import sys
import time

LOGIN_PATTERN = "41 B1 01 45 33 C0 48 8D 55 CF 48 8B 0D"
DEFAULT_LOGIN_WAIT = "600" if sys.platform == "darwin" else "180"
# Reads an account flag off the game client, so it names the global holding it.
CLIENT_PATTERN = "48 8B ?? ?? ?? ?? ?? 48 8B ?? 80 B8 ?? ?? ?? ?? 00 74 ?? 4C 8B"
# GameClient.user_id, populated by MSG_USER_VALIDATE before character selection
# (not the character GID).
USER_ID_OFFSET = 0x21258
AUTHENTICATION_TIMEOUT = 45
# zhol caches the module list on first use, which must not happen while Wine is
# still loading libraries into the new client.
DEFAULT_MODULE_SETTLE = "6"
HOOK_PATTERN = "?? ?? ?? ?? ?? ?? ?? 48 8B 01 ?? ?? ?? ?? ?? ?? ?? FF 50 70 84"

PIRATE_EXE = "Pirate.exe"
# ConsoleCommands::Execute(const std::string *cmdline), __cdecl, AL=1 when the
# command was found. Its SEH handler address and the security-cookie global move
# every build, so both are wildcarded; everything else is frame setup that the
# compiler emits identically.
PIRATE_EXECUTOR_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 50 56 A1 ?? ?? ?? ?? 33 C4 50 "
    "8D 44 24 58 64 A3 00 00 00 00 6A 10 8D 4C 24 2C C7 44 24 0C 00 00 00 00 "
    "E8 ?? ?? ?? ?? 68 ?? ?? ?? ?? 8D 4C 24 10 C7 44 24 64 00 00 00 00 "
    "FF 15 ?? ?? ?? ?? 8B 74 24 68"
)
# The window-manager accessor piratepacer's RootWindowHook also matches: it runs
# on the UI thread from the login screen onward, and its first eight bytes
# (mov esi,ecx; mov ecx,[esi+disp32]) are whole and position-independent, so
# install_hook can displace them without relocating anything. Nothing else has
# hooked this client yet -- login happens before Deimos attaches.
PIRATE_UI_SITE_PATTERN = "8B F1 8B 8E ?? 00 00 00 85 C9 75 ?? 32 C0 E9 ?? ?? ?? ?? 8B 01"
PIRATE_UI_SITE_LEN = 8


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


def _user_id(process, client_global):
    client = struct.unpack("<Q", process.read_bytes(client_global, 8))[0]
    if not client:
        return 0
    return struct.unpack("<Q", process.read_bytes(client + USER_ID_OFFSET, 8))[0]


def _wait_for_login(process, client_global, timeout):
    deadline = time.monotonic() + timeout
    while not _user_id(process, client_global):
        if time.monotonic() >= deadline:
            raise RuntimeError("login command ran but the game did not confirm authentication; check the game for a login error")
        time.sleep(0.1)


# The client splits the command on whitespace, so a space would shift or add
# arguments.
_CREDENTIAL = re.compile(r"\A[^\s\x00-\x1f]+\Z")


def _pirate_command(username, password):
    for label, value in (("username", username), ("password", password)):
        if not _CREDENTIAL.match(value):
            raise RuntimeError(
                f"Pirate101 {label} cannot contain spaces or control characters: "
                "the client parses the login command by whitespace"
            )
    return "Login " + username + " " + password


def _pirate_string(address, text):
    """The client links MSVCP80, whose x86 std::string is 28 bytes: allocator @0,
    inline buffer or pointer @4, size @0x14, capacity @0x18 (>= 16: pointer)."""
    if len(text) < 16:
        return struct.pack("<I16sII", 0, text, len(text), 15)
    return struct.pack("<II12xII", 0, address, len(text), len(text))


def _pirate_payload(flag, string, executor):
    """Runs on every hit of the UI site, but only acts when the flag is armed.
    Flag states: 1 armed, 3 running (blocks re-entry -- the executor pumps UI),
    2 done, with the executor's own result in the byte after it."""
    body = (
        b"\xc6\x05" + struct.pack("<I", flag) + b"\x03"          # mov byte [flag],3
        + b"\x68" + struct.pack("<I", string)                     # push string
        + b"\xb8" + struct.pack("<I", executor) + b"\xff\xd0"     # mov eax,exec; call eax
        + b"\x83\xc4\x04"                                        # add esp,4
        + b"\xa2" + struct.pack("<I", flag + 1)                   # mov [flag+1],al
        + b"\xc6\x05" + struct.pack("<I", flag) + b"\x02"         # mov byte [flag],2
    )
    return (
        b"\x9c\x60"                                               # pushfd; pushad
        + b"\x80\x3d" + struct.pack("<I", flag) + b"\x01"         # cmp byte [flag],1
        + b"\x75" + bytes([len(body)])                            # jne over body
        + body
        + b"\x61\x9d"                                             # popad; popfd
    )


def _pirate_login(process, username, password, timeout):
    command = _pirate_command(username, password).encode("utf-8")
    module = process.module(PIRATE_EXE)
    if module is None:
        raise RuntimeError(f"{PIRATE_EXE} module not found")
    base, size = module
    hits = process.pattern_scan(PIRATE_EXECUTOR_PATTERN, base, size)
    if len(hits) != 1:
        raise RuntimeError("Pirate101 console executor pattern did not match exactly once")
    executor = base + hits[0]
    hits = process.pattern_scan(PIRATE_UI_SITE_PATTERN, base, size)
    if len(hits) != 1:
        raise RuntimeError("Pirate101 UI dispatch site pattern did not match exactly once")
    site = base + hits[0]

    allocations = []
    hook = None
    flag = None
    try:
        text = process.allocate(len(command) + 1)
        allocations.append((text, len(command) + 1))
        string = process.allocate(28)
        allocations.append((string, 28))
        # Unknown commands are written to Captains.log verbatim. Probe with a bare
        # "Login", which its handler ignores, so credentials are only sent once
        # the client has registered the command.
        process.write_bytes(string, _pirate_string(0, b"Login"))
        flag = process.allocate(8)
        allocations.append((flag, 8))
        process.write_bytes(flag, bytes(8))
        hook = process.install_hook(
            site, _pirate_payload(flag, string, executor), PIRATE_UI_SITE_LEN, True
        )
        deadline = time.monotonic() + timeout

        def run():
            process.write_bytes(flag, b"\x01\x00")
            while process.read_bytes(flag, 1) != b"\x02":
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        "timed out waiting for the Pirate101 UI thread to run the login command"
                    )
                time.sleep(0.05)
            return process.read_bytes(flag + 1, 1) != b"\x00"

        while not run():
            if time.monotonic() >= deadline:
                raise RuntimeError("the Pirate101 client never registered its Login command")
            time.sleep(0.25)
        process.write_bytes(text, command + b"\0")
        process.write_bytes(string, _pirate_string(text, command))
        if not run():
            raise RuntimeError("the Pirate101 client rejected the login command")
    finally:
        # A payload that never finished is still live on the UI thread: removing
        # the hook reclaims the cave it is executing from, and the string it
        # pushed is still on that stack. Leave both; closing the client frees them.
        running = flag is not None and process.read_bytes(flag, 1) == b"\x03"
        if hook is not None and not running:
            hook.unhook()
        if not running:
            # Erase the credentials before handing the pages back.
            for address, length in allocations:
                process.write_bytes(address, bytes(length))
            for address, _ in reversed(allocations):
                process.free(address)


def login(pid, username, password, game="wizard101"):
    # Imported here, not at module scope, so the offline signature test can load
    # this file for its patterns without a memory backend present.
    import zhol

    process = zhol.Process.open(pid)
    if game == "pirate101":
        timeout = float(os.environ.get("WIZLAUNCH_LOGIN_WAIT", DEFAULT_LOGIN_WAIT))
        return _pirate_login(process, username, password, timeout)
    if sys.platform == "darwin":
        time.sleep(float(os.environ.get("WIZLAUNCH_MODULE_SETTLE", DEFAULT_MODULE_SETTLE)))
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
    if sys.platform == "darwin":
        hits = process.pattern_scan(CLIENT_PATTERN, base, size)
        if len(hits) != 1:
            raise RuntimeError("game client pattern did not match exactly once")
        address = base + hits[0]
        client_global = address + 7 + struct.unpack("<i", process.read_bytes(address + 3, 4))[0]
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
            _wait_for_login(process, client_global, min(timeout, AUTHENTICATION_TIMEOUT))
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
