import sys
import asyncio
import ctypes
import ctypes.wintypes
import struct
from typing import Any, Tuple
from contextlib import suppress
import warnings

from loguru import logger

from .memory_reader import MemoryReader
from wizwalker.constants import kernel32


class MemoryHook(MemoryReader):
    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler.process)
        self.hook_handler = hook_handler
        self._hook_cache = hook_cache
        self.jump_original_bytecode = None

        self.hook_address = None
        self.jump_address = None

        self.jump_bytecode = None
        self.hook_bytecode = None

        # so we can dealloc it on unhook
        self._allocated_addresses = []

    def _get_my_cache(self):
        if self._hook_cache is None:
            self._hook_cache = {type(self): {}}
        if type(self) not in self._hook_cache:
            self._hook_cache[type(self)] = {}
        return self._hook_cache[type(self)]
    
    def _is_cached(self, name):
        return name in self._get_my_cache()

    def _cache(self, name, value):
        self._get_my_cache()[name] = value

    def _get_cached(self, name):
        return self._get_my_cache()[name]

    async def alloc(self, size: int) -> int:
        """
        Allocate <size> bytes
        """
        addr = await self.allocate(size)
        self._allocated_addresses.append(addr)
        return addr

    async def prehook(self):
        """
        Called after bytecode is prepared and before written
        """
        pass

    async def posthook(self):
        """
        Called after bytecode is written
        """
        pass

    async def get_jump_address(self, pattern: bytes, module: str = None) -> int:
        """
        gets the address to write jump at
        """
        jump_address = await self.pattern_scan(pattern, module=module)
        return jump_address

    async def get_hook_address(self, size: int) -> int:
        return await self.alloc(size)

    async def get_jump_bytecode(self) -> bytes:
        """
        Gets the bytecode to write to the jump address
        """
        raise NotImplemented()

    async def get_hook_bytecode(self) -> bytes:
        """
        Gets the bytecord to write to the hook address
        """
        raise NotImplemented()

    async def get_pattern(self) -> Tuple[bytes, str]:
        raise NotImplemented()

    async def hook(self):
        """
        Writes jump_bytecode to jump address and hook bytecode to hook address
        """
        pattern, module = await self.get_pattern()

        self.jump_address = await self.get_jump_address(pattern, module=module)
        self.hook_address = await self.get_hook_address(50)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        logger.debug(f"Got hook bytecode {self.hook_bytecode} in {type(self)}")
        logger.debug(f"Got jump bytecode {self.jump_bytecode} in {type(self)}")

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        logger.debug(
            f"Got jump original bytecode {self.jump_original_bytecode} in {type(self)}"
        )

        await self.prehook()

        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)

        await self.posthook()

    async def unhook(self):
        """
        Deallocates hook memory and rewrites jump addr to it's original code,
        also called when a client is closed
        """
        logger.debug(
            f"Writing original bytecode {self.jump_original_bytecode} to {self.jump_address}"
        )
        await self.write_code(self.jump_address, self.jump_original_bytecode)
        for addr in self._allocated_addresses:
            await self.free(addr)


class AutoBotBaseHook(MemoryHook):
    """
    Subclass of MemoryHook that uses an autobot function for bytes so addresses aren't huge
    """

    async def alloc(self, size: int) -> int:
        if sys.platform == "darwin":
            # No autobot on macOS. Give each hook its own fresh RWX page placed
            # within rel32 of its site so the 5-byte E9 jump reaches. Left leaked on
            # unhook on purpose: Rosetta caches translations by address, so freeing
            # and reusing an executed cave page would run a stale translation.
            return await self.allocate_near(size, self.jump_address)
        # noinspection PyProtectedMember
        return await self.hook_handler._allocate_autobot_bytes(size)

    # TODO: tell handler those bytes are free now?
    async def unhook(self):
        logger.debug(
            f"Writing original bytecode {self.jump_original_bytecode} to {self.jump_address}"
        )
        await self.write_code(self.jump_address, self.jump_original_bytecode)


class SimpleHook(AutoBotBaseHook):
    """
    Simple hook for writing hooks that are simple ofc
    """

    pattern = None
    module = "WizardGraphicalClient.exe"
    instruction_length = 5
    exports = None
    noops = 0

    async def get_pattern(self):
        return self.pattern, self.module

    async def get_jump_bytecode(self) -> bytes:
        distance = self.hook_address - self.jump_address

        relitive_jump = distance - 5
        packed_relitive_jump = struct.pack("<i", relitive_jump)

        return b"\xE9" + packed_relitive_jump + (b"\x90" * self.noops)

    async def bytecode_generator(self, packed_exports):
        raise NotImplemented()

    async def get_hook_bytecode(self) -> bytes:
        packed_exports = []
        for export in self.exports:
            # addr = self.alloc(export[1])
            addr = self.hook_handler.process.allocate(export[1])
            setattr(self, export[0], addr)
            packed_addr = struct.pack("<Q", addr)
            packed_exports.append((export[0], packed_addr))

        bytecode = await self.bytecode_generator(packed_exports)

        return_addr = self.jump_address + self.instruction_length

        relitive_return_jump = return_addr - (self.hook_address + len(bytecode)) - 5
        packed_relitive_return_jump = struct.pack("<i", relitive_return_jump)

        bytecode += b"\xE9" + packed_relitive_return_jump

        return bytecode

    async def unhook(self):
        await super().unhook()
        for export in self.exports:
            if getattr(self, export[0], None):
                await self.free(getattr(self, export[0]))


class PlayerHook(SimpleHook):
    pattern = rb"\xF2\x0F\x10\x40\x58\xF2"
    exports = [("player_struct", 8)]

    async def bytecode_generator(self, packed_exports):
        # We use ecx bc we want 4 bytes only
        bytecode = (
            b"\x51"  # push rcx
            b"\x8B\x88\x74\x04\x00\x00"  # mov ecx,[rax+474]
            # check if player
            b"\x83\xF9\x08"  # cmp ecx,08
            b"\x59"  # pop rcx
            b"\x0F\x85\x0A\x00\x00\x00"  # jne 10 down
            # mov(abs) [addr], rax
            b"\x48\xA3" + packed_exports[0][1] +
            # original code
            b"\xF2\x0F\x10\x40\x58"  # movsd xxmo,[rax+58]
        )
        return bytecode


class PlayerStatHook(SimpleHook):
    pattern = rb"\x2B\xD8\xB8....\x0F\x49\xC3\x48\x83\xC4\x20\x5B\xC3"
    instruction_length = 7
    exports = [("stat_addr", 8)]
    noops = 2

    async def bytecode_generator(self, packed_exports):
        # fmt: off
        bytecode = (
                b"\x50"  # push rax
                b"\x48\x89\xC8"  # mov rax, rcx
                b"\x48\xA3" + packed_exports[0][1] +  # mov qword ptr [stat_export], rax
                b"\x58"  # pop rax
                # original code
                b"\x2B\xD8"  # sub ebx, eax
                b"\xB8\x00\x00\x00\x00"  # mov eax, 0
        )
        # fmt: on
        return bytecode


class QuestHook(SimpleHook):
    pattern = rb"\xF3\x41\x0F\x10.\xFC\x0C\x00\x00\xF3\x0F\x11"
    exports = [("cord_struct", 8)]
    noops = 4

    async def bytecode_generator(self, packed_exports):
        # fmt: off
        bytecode = (
                b"\x50"  # push rax
                b"\x49\x8D\x87\xFC\x0C\x00\x00"  #lea rax,[r15+00000CFC]

                b"\x48\xA3" + packed_exports[0][1] +  # mov [export],rax
                b"\x58"  # pop rax
                b"\xF3\x41\x0F\x10\x87\xFC\x0C\x00\x00"  # original code 
        )
        # fmt: on
        return bytecode


class ClientHook(SimpleHook):
    pattern = rb"\x18\x48\x8B\x9B\xC0\x01\x00\x00\x48\x8B\x7C\x24.\x48\x85\xFF\x74\x29\x8B\xC6\xF0\x0F\xC1\x47\x08\x83\xF8\x01\x75\x1D\x48\x8B\x07\x48\x8B\xCF\xFF\x50\x08\xF0\x0F\xC1\x77\x0C"
    exports = [("current_client_addr", 8)]
    instruction_length = 7
    noops = 2

    # this is because the 18 byte at the start was tacked on
    async def get_jump_address(self, pattern: bytes, module: str = None) -> int:
        """
        gets the address to write jump at
        """
        jump_address = await self.pattern_scan(pattern, module=module)
        return jump_address + 1

    async def bytecode_generator(self, packed_exports):
        # fmt: off
        bytecode = (
                # We use rax bc we're using movabs
                b"\x50"  # push rax
                b"\x48\x8B\xC7"  # mov rax,rdi
                b"\x48\xA3" + packed_exports[0][1] +  # mov [current_client], rax
                b"\x58"  # pop rax
                b"\x48\x8B\x9B\xC0\x01\x00\x00"  # original instruction
        )
        # fmt: on

        return bytecode


class RootWindowHook(SimpleHook):
    pattern = rb".......\x48\x8B\x01.......\xFF\x50\x70\x84"
    instruction_length = 7
    noops = 2
    exports = [("current_root_window_addr", 8)]

    async def bytecode_generator(self, packed_exports):
        if self.hook_handler._game_compiled_type == 1:
            # fmt: off
            bytecode = (
                b"\x50"  # push rax
                b"\x49\x8B\x87\xD8\x00\x00\x00"  # mov rax,[r15+D8]
                b"\x48\xA3" + packed_exports[0][1] +  # mov [current_root_window_addr], rax
                b"\x58"  # pop rax
                b"\x49\x8B\x8F\xD8\x00\x00\x00"  # original instruction
            )
            # fmt: on
        elif self.hook_handler._game_compiled_type == 2:
            # fmt: off
            bytecode = (
                b"\x50"  # push rax
                b"\x49\x8B\x85\xD8\x00\x00\x00"  # mov rax,[r13+D8]
                b"\x48\xA3" + packed_exports[0][1] +  # mov [current_root_window_addr], rax
                b"\x58"  # pop rax
                b"\x49\x8B\x8D\xD8\x00\x00\x00"  # original instruction
            )
            # fmt: on

        return bytecode


class RenderContextHook(SimpleHook):
    pattern = rb"..................\xF3\x41\x0F\x10\x28\xF3\x0F\x10\x56\x04\x48\x63\xC1"
    instruction_length = 9
    noops = 4
    exports = [("current_render_context_addr", 8)]

    async def bytecode_generator(self, packed_exports):
        # fmt: off
        bytecode = (
            b"\x50"  # push rax
            b"\x48\x89\xd8"  # mov rax,rbx
            b"\x48\xA3" + packed_exports[0][1] +  # mov [current_ui_scale_addr],rax
            b"\x58"  # pop rax
            b"\xF3\x44\x0F\x10\x8B\x98\x00\x00\x00"  # original instruction
        )
        # fmt: on

        return bytecode


class CalescentTrackerActiveHook(SimpleHook):
    exports = [("tracker_active_bool", 1)]

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        if hook_handler._game_compiled_type == 1:
            self.pattern = rb"\x89\x7C\x24\x34\x0F\xB6\x09\x84\xC9\x0F\x84....\x48\x8B\x05....\x48\x8B\x80...."
            self.instruction_length = 7
            self.noops = 2
        elif hook_handler._game_compiled_type == 2:
            self.pattern = rb"\x48\x89\x4C\x24\x68\x33\xF6\x89\x74\x24.\x40\x38\x31\x0F\x84....\x48\x8B\x05....\x48\x8B\x80...."
            self.instruction_length = 5
            self.noops = 0

    async def bytecode_generator(self, packed_exports):
        if self.hook_handler._game_compiled_type == 1:
            bytecode = (
                b"\x89\x7C\x24\x34" # mov [rsp+34],edi (original instruction)
                b"\x0F\xB6\x09" # movzx ecx,byte ptr [rcx] (original instruction)
                b"\x50" # push rax
                # b"\x48\x31\xC0" # xor rax,rax
                b"\x88\xC8" # mov al,cl
                b"\xA2" + packed_exports[0][1] + # mov [tracker_active_bool],al
                b"\x58" # pop rax
            )
        elif self.hook_handler._game_compiled_type == 2:
            bytecode = (
                b"\x48\x89\x4C\x24\x68" # mov [rsp+68],rcx (original instruction)
                b"\x50" # push rax
                # b"\x48\x31\xC0" # xor rax,rax
                b"\x8A\x01" # mov al,[rcx]
                b"\xA2" + packed_exports[0][1] + # mov [tracker_active_bool],al
                b"\x58" # pop rax
            )

        return bytecode


class CalescentTrackerPositionHook(SimpleHook):
    exports = [("tracker_position", 12)]

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        if hook_handler._game_compiled_type == 1:
            self.pattern = rb"\xF3\x41\x0F\x10\x44\x24\x08\xF3\x0F\x5C\x40.\xF3\x41\x0F\x10\x4C\x24."
            self.instruction_length = 7
            self.noops = 2
        elif hook_handler._game_compiled_type == 2:
            self.pattern = rb"\xF3\x41\x0F\x10\x46\x08\xF3\x0F\x5C\x40.\xF3\x41\x0F\x10\x4E."
            self.instruction_length = 6
            self.noops = 1

    async def bytecode_generator(self, packed_exports):
        packed_z = bytearray(packed_exports[0][1])
        packed_z[0] += 8

        if self.hook_handler._game_compiled_type == 1:
            bytecode = (
                b"\x50" # push rax
                b"\x48\x8B\x00" # mov rax,[rax]
                b"\x48\xA3" + packed_exports[0][1] + # mov [xy_pos],rax
                b"\x58" # pop rax
                b"\x50" # push rax
                b"\x8B\x40\x08" # mov eax,[rax+08]
                b"\xA3" + packed_z + # mov [z_pos],eax
                b"\x58" # pop rax
                b"\xF3\x41\x0F\x10\x44\x24\x08" # movss xmm0,[r12+08] (original instruction)
            )
        elif self.hook_handler._game_compiled_type == 2:
            bytecode = (
                b"\x50" # push rax
                b"\x48\x8B\x00" # mov rax,[rax]
                b"\x48\xA3" + packed_exports[0][1] + # mov [xy_pos],rax
                b"\x58" # pop rax
                b"\x50" # push rax
                b"\x8B\x40\x08" # mov eax,[rax+08]
                b"\xA3" + packed_z + # mov [z_pos],eax
                b"\x58" # pop rax
                b"\xF3\x41\x0F\x10\x46\x08" # movss xmm0,[r14+08] (original instruction)
            )

        return bytecode


class MovementTeleportHook(SimpleHook):
    # position vector = 12 + 1 for update bool + 8 for target object address
    exports = [("teleport_helper", 21)]

    _old_jes_bytes = None
    _old_collision_jes_bytes = None
    _collision_je_addrs = None
    _old_je_page_protection = None

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        if hook_handler._game_compiled_type == 1:
            self.pattern = rb"\x40\x57\x48\x83\xEC\x30\x48\xC7\x44\x24\x20\xFE" \
                           rb"\xFF\xFF\xFF\x48\x89\x5C\x24\x40\x48\x8B\x99\xB8" \
                           rb"\x01\x00\x00\x48\x85\xDB\x74\x13\x4C\x8B\x43\x70" \
                           rb"\x48\x8B\x5B\x78\x48\x85\xDB\x74\x0C\xF0\xFF\x43" \
                           rb"\x08\xEB\x06\x45\x33\xC0\x41\x8B\xD8\x4D\x85\xC0\x74\x19"
            self.instruction_length = 6
            self.noops = 1
        elif hook_handler._game_compiled_type == 2:
            self.pattern = rb"\x57\x48\x83\xEC.\x48\x8B\x99...." \
                           rb"\x48\x85\xDB\x74.\x4C\x8B\x43.\x48\x8B\x5B"\
                           rb".\x48\x85\xDB\x74.\xF0\xFF\x43.\x4D\x85" \
                           rb"\xC0\x74.\xF2\x0F\x10\x02\xF2\x41\x0F\x11\x40" \
                           rb".\x8B\x42.\x41\x89\x40.\x41\xC6\x80."
            self.instruction_length = 5
            self.noops = 0

    def _set_page_protection(self, address: int, protections: int, size: int = 24) -> int:
        old_protection = ctypes.wintypes.DWORD()
        target_address_passable = ctypes.c_uint64(address)

        result = kernel32.VirtualProtectEx(
            self.hook_handler.process.process_handle,
            target_address_passable,
            size,
            protections,
            ctypes.byref(old_protection),
        )

        if result == 0:
            raise RuntimeError(f"Movement teleport virtual protect returned 0 result={result}")

        return old_protection.value

    async def _wait_for_update_bool_unset_with_timeout(self):
        async def _inner():
            while True:
                should_update = await self.hook_handler.client._teleport_helper.should_update()

                if should_update is False:
                    return

                await asyncio.sleep(0.2)

        with suppress(asyncio.TimeoutError):
            return await asyncio.wait_for(_inner(), 5)

    async def prehook(self):
        jes = await self.hook_handler.client._get_je_instruction_forward_backwards()

        target_address = jes[0]

        if self.hook_handler._game_compiled_type == 1:
            inside_event_je_addr = await self.pattern_scan(
                rb"\x74.\xF3\x0F\x10\x55\x90",
                module="WizardGraphicalClient.exe",
            )

            event_dispatch_je_addr = await self.pattern_scan(
                rb"\x74.\xF3\x0F\x10\x44\x24\x58\xF3\x0F",
                module="WizardGraphicalClient.exe",
            )
        elif self.hook_handler._game_compiled_type == 2:
            inside_event_je_addr = await self.pattern_scan(
                rb"\x74.\xF3\x0F\x10\x55\xA8",
                module="WizardGraphicalClient.exe",
            )

            event_dispatch_je_addr = await self.pattern_scan(
                rb"\x74.\xF3\x0F\x10\x44\x24\x54\xF3\x0F",
                module="WizardGraphicalClient.exe",
            )

        old_inside_event_je_bytes = await self.read_bytes(inside_event_je_addr, 2)
        old_event_dispatch_je_addr = await self.read_bytes(event_dispatch_je_addr, 2)

        self._collision_je_addrs = (inside_event_je_addr, event_dispatch_je_addr)
        self._old_collision_jes_bytes = (old_inside_event_je_bytes, old_event_dispatch_je_addr)

        for addr in self._collision_je_addrs:
            await self.write_code(addr, b"\x90\x90")

        # 0x40 is read, write, execute
        self._old_je_page_protection = self._set_page_protection(target_address, 0x40)

    async def bytecode_generator(self, packed_exports):
        packed_should_update = bytearray(packed_exports[0][1])
        packed_should_update[0] += 12

        packed_z = bytearray(packed_exports[0][1])
        packed_z[0] += 8

        packed_target_addr = bytearray(packed_exports[0][1])
        packed_target_addr[0] += 13

        jes = await self.hook_handler.client._get_je_instruction_forward_backwards()

        jes_and_bytes = await self.hook_handler.read_bytes(jes[0], 8)
        jes_cmp_bytes = await self.hook_handler.read_bytes(jes[1], 8)

        self._old_jes_bytes = (jes_and_bytes, jes_cmp_bytes)

        packed_jes_and = struct.pack("<Q", jes[0])
        packed_jes_cmp = struct.pack("<Q", jes[1])

        # Restoring the NOPed je's is done by the game writing back their original
        # bytes from here (self-modifying code). That needs the je's .text page to
        # be writable by the target itself. On Windows prehook raises it to RWX via
        # VirtualProtectEx; on Linux page protection cannot be changed in another
        # process, so the target's write to its own r-x code faults and crashes the
        # client. Replace the four restore instructions with NOPs of identical
        # length (so every relative offset in this block is unchanged) and let the
        # Python teleport path restore the je's instead (its /proc write to r-x is
        # fine). See Client._teleport_object.
        if sys.platform == "win32":
            je_restore = (
                b"\x48\xB8" + jes_and_bytes +   # mov rax, <orig je[0] bytes>
                b"\x48\xA3" + packed_jes_and +  # mov [je[0]], rax
                b"\x48\xB8" + jes_cmp_bytes +   # mov rax, <orig je[1] bytes>
                b"\x48\xA3" + packed_jes_cmp    # mov [je[1]], rax
            )
        else:
            je_restore = b"\x90" * 40

        # The trailing "original bytes" re-executed after the hook differ by build:
        # type 1 is `push rdi; sub rsp,30`, type 2 is `push rdi; sub rsp,20`.
        if self.hook_handler._game_compiled_type == 1:
            original_tail = (
                b"\x40\x57"          # push rdi (original bytes)
                b"\x48\x83\xEC\x30"  # sub rsp,30 (original bytes)
            )
        elif self.hook_handler._game_compiled_type == 2:
            original_tail = (
                b"\x57"              # push rdi (original bytes)
                b"\x48\x83\xEC\x20"  # sub rsp,20 (original bytes)
            )

        # fmt: off
        bytecode = (
            b"\x50"  # push rax
            # b"\x48\x8B\x81\xA0\x01\x00\x00"  # mov rax,[rcx+1A0]
            # b"\x48\x85\xC0"  # test rax,rax
            b"\x48\xa1" + packed_target_addr +  # mov rax,[target_object_addr]
            b"\x48\x39\xC1"  # cmp rcx,rax
            b"\x58"  # pop rax
            b"\x0F\x84\x05\x00\x00\x00"  # je down 5 (local client object)
            b"\xE9\x6E\x00\x00\x00"  # jmp ( not local client object)
            b"\x50"  # push rax
            b"\xA0" + packed_should_update +  # mov al,[should_update_bool]
            b"\x84\xC0"  # test al,al (test if should_update is True)
            b"\x58"  # pop rax
            b"\x0F\x85\x05\x00\x00\x00"  # jne 5 (should_update is True)
            b"\xE9\x56\x00\x00\x00"  # jmp (should_update is False)
            b"\x50"  # push rax
            b"\x48\xA1" + packed_exports[0][1] +  # mov rax, [new_pos]
            b"\x48\x89\x02"  # mov[rdx], rax
            b"\xA1" + packed_z +  # mov eax, [7FF7E5541010]
            b"\x89\x42\x08"  # mov[rdx+08], eax
            b"\x48\xB8\x00\x00\x00\x00\x00\x00\x00\x00"  # mov rax,0000000000000000
            b"\xA2" + packed_should_update +  # mov [should_update_bool],al
            je_restore +  # restore je's (Win) / NOPs on Linux, same length
            b"\x58" +  # pop rax
            original_tail
        )
        # fmt: on

        return bytecode

    async def hook(self):
        """
        Writes jump_bytecode to jump address and hook bytecode to hook address
        """
        pattern, module = await self.get_pattern()

        self.jump_address = await self.get_jump_address(pattern, module=module)
        self.hook_address = await self.get_hook_address(200)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        logger.debug(f"Got hook bytecode {self.hook_bytecode} in {type(self)}")
        logger.debug(f"Got jump bytecode {self.jump_bytecode} in {type(self)}")

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        logger.debug(
            f"Got jump original bytecode {self.jump_original_bytecode} in {type(self)}"
        )

        await self.prehook()

        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)

        await self.posthook()

    async def unhook(self):
        # with suppress(ExceptionalTimeout):
        #     await maybe_wait_for_value_with_timeout(
        #         self.hook_handler.client._teleport_helper.should_update,
        #         value=False,
        #         timeout=0.5,
        #     )

        # await wait_for_value(
        #     self.hook_handler.client._teleport_helper.should_update,
        #     False,
        #     ignore_errors=False,
        # )

        await self._wait_for_update_bool_unset_with_timeout()

        await super().unhook()

        if self._old_jes_bytes is None:
            return

        jes = await self.hook_handler.client._get_je_instruction_forward_backwards()

        for je, je_bytes in zip(jes, self._old_jes_bytes):
            await self.hook_handler.write_code(je, je_bytes)

        for addr, old_bytes in zip(self._collision_je_addrs, self._old_collision_jes_bytes):
            await self.write_code(addr, old_bytes)

        self._set_page_protection(jes[0], self._old_je_page_protection)


class ServerMoveSnapbackHook(SimpleHook):
    instruction_length = 6
    exports = [("server_move_snapback_bool", 1)]
    noops = 1

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        if hook_handler._game_compiled_type == 1:
            self.pattern = rb"\x4C\x8B\xC1\x48\x8B\x09\x80\x79.\x00\x74.\x4C\x3B\xC2" \
                           rb"\x74.\x66\x41\x3B\x40."
        elif hook_handler._game_compiled_type == 2:
            self.pattern = rb"\x4C\x8B\xC1\x48\x8B\x09\x80\x79.\x00\x74.\x45\x33\xF6" \
                           rb"\x45\x38\x70.\x75\x15"

    async def bytecode_generator(self, packed_exports):
        bytecode = (
            b"\x50" # push rax
            b"\x8B\x83\xA8\x13\x02\x00" # mov eax,[rbx+000213a8]
            b"\x3B\x41\x28" # cmp eax,[rcx+28]
            b"\x58" # pop rax
            b"\x0F\x85\x1C\x00\x00\x00" # jne 28
            b"\x66\x39\x41\x20" # cmp [rcx+20],ax
            b"\x0F\x85\x12\x00\x00\x00" # jne 18
            b"\x50" # push rax
            b"\xB0\x01" # mov al,0x1
            b"\xA2" + packed_exports[0][1] + # mov [server_move_snapback_bool],al
            b"\x58" # pop rax
            b"\xE9\x0B\x00\x00\x00" # jmp down 11 (needs to be +5 to account for extra return jump)
            b"\x4C\x8B\xC1" # mov r8,rcx (original bytes)
            b"\x48\x8B\x09" # mov rcx,[rcx] (original bytes)
        )

        return bytecode

    async def get_hook_bytecode(self) -> bytes:
        packed_exports = []
        for export in self.exports:
            # addr = self.alloc(export[1])
            addr = self.hook_handler.process.allocate(export[1])
            setattr(self, export[0], addr)
            packed_addr = struct.pack("<Q", addr)
            packed_exports.append((export[0], packed_addr))

        bytecode = await self.bytecode_generator(packed_exports)

        return_addr = self.jump_address + self.instruction_length

        relitive_return_jump = return_addr - (self.hook_address + len(bytecode)) - 5
        packed_relitive_return_jump = struct.pack("<i", relitive_return_jump)

        bytecode += b"\xE9" + packed_relitive_return_jump

        if self.hook_handler._game_compiled_type == 1:
            end_function_cleanup_offset = 4
            end_function_cleanup_addr = await self.pattern_scan(
                rb"\xFF\x50.\x90\x33\xC0\x4C\x8D\x5C\x24.\x49\x8B\x5B.\x49\x8B\x6B.\x49\x8B\x73." \
                rb"\x0F\x28\x74\x24.\x49\x8B\xE3\x41\x5F\x41\x5E\x5F\xC3",
                module="WizardGraphicalClient.exe",
            )
            end_function_cleanup_addr += end_function_cleanup_offset
        elif self.hook_handler._game_compiled_type == 2:
            end_function_cleanup_addr = await self.pattern_scan(
                rb"\x33\xC0\x48\x8B\x5C\x24.\x48\x8B\x6C\x24.\x48\x8B\x74\x24." \
                rb"\x0F\x28\x74\x24.\x48\x83\xC4.\x41\x5F\x41\x5E\x5F\xC3",
                module="WizardGraphicalClient.exe",
            )

        relitive_return_jump = end_function_cleanup_addr - (self.hook_address + len(bytecode)) - 5
        packed_relitive_return_jump = struct.pack("<i", relitive_return_jump)

        bytecode += b"\xE9" + packed_relitive_return_jump

        return bytecode

    async def hook(self):
        """
        Writes jump_bytecode to jump address and hook bytecode to hook address
        """
        pattern, module = await self.get_pattern()

        self.jump_address = await self.get_jump_address(pattern, module=module)
        self.hook_address = await self.get_hook_address(75)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        logger.debug(f"Got hook bytecode {self.hook_bytecode} in {type(self)}")
        logger.debug(f"Got jump bytecode {self.jump_bytecode} in {type(self)}")

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        logger.debug(
            f"Got jump original bytecode {self.jump_original_bytecode} in {type(self)}"
        )

        await self.prehook()

        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)

        await self.posthook()


class DropsToggleHook(SimpleHook):
    exports = [("disable_drops_bool", 1)]

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        if hook_handler._game_compiled_type == 1:
            self.pattern = rb"\x48\x83\xEC\x68\x48\xC7\x44\x24\x30\xFE\xFF\xFF\xFF" \
                           rb"\x48\x8B\x05....\x48\x33\xC4\x48\x89\x44\x24." \
                           rb"\x48\x8D\x05....\x48\x89\x44\x24.\x48\x89\x54\x24." \
                           rb"\x66\x0F\x6F\x05....\xF3\x0F\x7F\x44\x24.\xC6\x44\x24.." \
                           rb"\x41\xB8\x04\x00\x00\x00"
            self.instruction_length = 13
            self.noops = 8
        elif hook_handler._game_compiled_type == 2:
            self.pattern = rb"\x4C\x8B\xDC\x48\x83\xEC\x68\x48\x8B\x05...." \
                           rb"\x48\x33\xC4\x48\x89\x44\x24.\x48\x8D\x05...."
            self.instruction_length = 7
            self.noops = 2

    async def bytecode_generator(self, packed_exports):
        if self.hook_handler._game_compiled_type == 1:
            bytecode = (
                b"\x50" # push rax
                b"\xA0" + packed_exports[0][1] + # mov al,[disable_drops_bool]
                b"\x84\xC0" # test al,al
                b"\x58" # pop rax
                b"\x0F\x84\x04\x00\x00\x00" # je down 4
                b"\x48\x31\xC0" # xor rax,rax
                b"\xC3" # ret
                b"\x48\x83\xEC\x68" # sub rsp,68 (original bytes)
                b"\x48\xC7\x44\x24\x30\xFE\xFF\xFF\xFF" # mov qword ptr [rsp+30],FFFFFFFFFFFFFFFE (original bytes)
            )
        elif self.hook_handler._game_compiled_type == 2:
            bytecode = (
                b"\x50" # push rax
                b"\xA0" + packed_exports[0][1] + # mov al,[disable_drops_bool]
                b"\x84\xC0" # test al,al
                b"\x58" # pop rax
                b"\x0F\x84\x04\x00\x00\x00" # je down 4
                b"\x48\x31\xC0" # xor rax,rax
                b"\xC3" # ret
                b"\x4C\x8B\xDC" # mov r11,rsp (original bytes)
                b"\x48\x83\xEC\x68" # sub rsp,68 (original bytes)
            )

        return bytecode


class AhmarraAutoPuzzleHook(SimpleHook):
    pattern = rb"\xE8....\x8B\xD3\x48\x8B\xC8\xE8....\x45\x33\xC0\x48\x8D\x55.\x48\x8B\x0D....\xE8....\x90\x48\x8D\x4D.\xE8....\x90\x48\x8D\x05....\x48\x89\x45."

    instruction_length = 5
    exports = [("auto_puzzle_bool", 1)]
    noops = 0

    async def bytecode_generator(self, packed_exports):
        return (
            b"\x50" # push rax
            b"\xA0" + packed_exports[0][1] + # mov al,[auto_puzzle_bool]
            b"\x84\xC0" # test al,al
            b"\x58" # pop rax
            b"\x0F\x84\x0A\x00\x00\x00" # je down 10
            b"\xBA\x01\x00\x00\x00" # mov edx,1
            b"\xE9\x02\x00\x00\x00" # jmp down 2
            b"\x8B\xD3" # mov edx,ebx (original bytes)
            b"\x48\x8B\xC8" # mov rcx,rax (original bytes)
        )

    async def hook(self):
        """
        Writes jump_bytecode to jump address and hook bytecode to hook address
        """
        pattern, module = await self.get_pattern()

        offset = 5

        self.jump_address = await self.get_jump_address(pattern, module=module) + offset
        self.hook_address = await self.get_hook_address(50)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        logger.debug(f"Got hook bytecode {self.hook_bytecode} in {type(self)}")
        logger.debug(f"Got jump bytecode {self.jump_bytecode} in {type(self)}")

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        logger.debug(
            f"Got jump original bytecode {self.jump_original_bytecode} in {type(self)}"
        )

        await self.prehook()

        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)

        await self.posthook()


class UpdateZoneCounterHook(SimpleHook):
    pattern = rb"\x48\x83\xEC\x20\x48\x8B\xC2\x48\x8B\xD9\x48\x8B\xC8\x48\x8D\x15....\xE8....\x48\x8B\xC8\xE8....\x88\x83....\x33\xC0\x48\x83\xC4.\x5B\xC3"
    
    instruction_length = 7
    exports = [("server_teleport_snapback_bool", 1)]
    noops = 2
    
    async def bytecode_generator(self, packed_exports):
        return (
            b"\x50" # push rax
            b"\xB8\x01\x00\x00\x00" # mov eax,0x1
            b"\xA3" + packed_exports[0][1] + # mov [packed_server_teleport_snapback_bool],eax
            b"\x58" # pop rax
            b"\x48\x83\xEC\x20" # sub rsp,20 (original bytes)
            b"\x48\x8B\xC2" # mov rax,rdx (original bytes)
        )


# TODO: fix this hacky class
class User32GetClassInfoBaseHook(AutoBotBaseHook):
    """
    Subclass of MemoryHook that uses the user32.GetClassInfoExA for bytes so addresses arent huge
    """

    AUTOBOT_PATTERN = (
        rb"\x48\x89\x5C\x24\x20\x55\x56\x57\x41\x54\x41\x55\x41\x56\x41\x57........"
        rb"\x48......\x48\x8B\x05.+\x48\x33\xC4.+\x48\x8B\xDA\x4C"
    )
    # rounded down
    AUTOBOT_SIZE = 1200
    
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._hooked_instances = 0
        # How far into the function we are
        self._autobot_bytes_offset = 0 
        self._autobot_addr = None
        self._autobot_original_bytes = None

    async def alloc(self, size: int) -> int:
        if self._autobot_addr is None:
            addr = await self.get_address_from_symbol("user32.dll", "GetClassInfoExA")
            # this is so all instances have the address
            self._autobot_addr = addr

        if self._autobot_bytes_offset + size > self.AUTOBOT_SIZE:
            raise RuntimeError(
                "Somehow used the entirety of the GetClassInfoExA function"
            )

        if self._autobot_original_bytes is None:
            self._autobot_original_bytes = await self.read_bytes(
                self._autobot_addr, self.AUTOBOT_SIZE
            )
            # this is so instructions don't collide
            await self.write_bytes(self._autobot_addr, b"\x00" * self.AUTOBOT_SIZE)

        addr = self._autobot_addr + self._autobot_bytes_offset
        self._autobot_bytes_offset += size

        return addr

    async def hook(self) -> Any:
        self._hooked_instances += 1
        return await super().hook()

    async def unhook(self):
        self._hooked_instances -= 1
        await self.write_code(self.jump_address, self.jump_original_bytecode)

        if self._hooked_instances == 0:
            await self.write_bytes(self._autobot_addr, self._autobot_original_bytes)
            self._autobot_bytes_offset = 0


# Thanks to peechez for this class
class CameraWheelHook(SimpleHook):
    """
    Replaces the game's scroll wheel zoom limits with our own for a single camera
    """
    instruction_length = 7
    noops = 2
    # camera address (uint64), min (float32), max (float32)
    exports = [("wheel_limits", 16)]

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        # The second build inlined 16 bytes of unrelated code between the clamp
        # and the range update.
        if hook_handler._game_compiled_type == 1:
            use_minimum, inlined = rb"\xEB\x07", b""
            skip_clamp, past_maximum = rb"\x75\x55", rb"\x76\x14"
            self._range_update = 0x31
        else:
            use_minimum = rb"\xEB\x17"
            inlined = rb"\x48\x8B\xAE\x08\x01\x00\x00\xF0\xFF\x43\x08\xE9...."
            skip_clamp, past_maximum = rb"\x75\x65", rb"\x76\x24"
            self._range_update = 0x41
        self._clamp_done = self._range_update + 0x54

        # Both clamp paths and the code they return to are matched, since the hook
        # jumps into the middle of it.
        self.pattern = (
            rb"\x80\xBE\xE8\x01\x00\x00\x00" + skip_clamp +
            rb"\xF3\x0F\x10\x05....\x0F\x2F\xC1" + past_maximum +
            rb"\x48\x8D\x05....\x0F\x2F\x0D....\x48\x0F\x47\xC1" + use_minimum + inlined +
            rb"\x48\x8D\x05....\xF3\x0F\x10\x10\xF3\x0F\x11\x11"
            rb"\xF3\x0F\x10\x8E\x44\x01\x00\x00\x0F\x28\xC1\xF3\x0F\x58\xC2"
            rb"\xF3\x0F\x11\x86\x48\x01\x00\x00\xF3\x0F\x5C\xD1"
            rb"\xF3\x0F\x11\x96\x4C\x01\x00\x00\xEB\x27"
            rb"\xF3\x0F\x10\x86\x48\x01\x00\x00\x0F\x2F\xC1\x76\x16"
            rb"\x48\x8D\x05....\x0F\x2F\x0D....\x48\x0F\x47\xC1"
            rb"\xF3\x0F\x10\x00\xF3\x0F\x11\x01"
        )

    async def get_hook_address(self, size: int) -> int:
        return await super().get_hook_address(100)

    async def bytecode_generator(self, packed_exports):
        # rsi is the camera, rcx points at its distance target, xmm1 is the new target
        original = b"\x80\xBE\xE8\x01\x00\x00\x00"  # cmp byte ptr [rsi+1E8],00
        clamp = (
            b"\xF3\x0F\x5F\x48\x08"  # maxss xmm1,[rax+08]
            b"\xF3\x0F\x5D\x48\x0C"  # minss xmm1,[rax+0C]
            b"\xF3\x0F\x11\x09"  # movss [rcx],xmm1
            b"\x58"  # pop rax
        ) + original
        start = (
            b"\x50"  # push rax
            b"\x48\xB8" + packed_exports[0][1] +  # mov rax,wheel_limits
            b"\x48\x3B\x30"  # cmp rsi,[rax]
        )

        def relative(position: int, target: int) -> bytes:
            return struct.pack("<i", self.jump_address + target - (self.hook_address + position))

        position = len(start) + 2 + len(clamp)
        clamp += b"\x0F\x85" + relative(position + 6, self._clamp_done)  # jne clamp done
        clamp += b"\x48\x89\xC8"  # mov rax,rcx
        clamp += b"\xE9" + relative(position + 14, self._range_update)  # jmp range update

        return (
            start
            + b"\x75" + bytes([len(clamp)])  # jne not our camera
            + clamp
            + b"\x58"  # pop rax
            + original
        )


class DanceGameMovesHook(SimpleHook):
    instruction_length = 7
    exports = [("dance_game_moves", 8)]
    noops = 2

    def __init__(self, hook_handler, hook_cache = {}):
        super().__init__(hook_handler, hook_cache)
        if hook_handler._game_compiled_type == 1:
            self.pattern = rb"\x48\x8B\xF8\x48\x39\x70\x10"
        elif hook_handler._game_compiled_type == 2:
            self.pattern = rb"\x48\x8B\xD8\x48\x39\x70\x10\x76.\x8B\xC6"

    async def bytecode_generator(self, packed_exports):
        if self.hook_handler._game_compiled_type == 1:
            bytecode = (
                    b"\x48\x8B\xF8"
                    b"\x48\x8B\x00"
                    b"\x48\xA3" + packed_exports[0][1] +
                    b"\x48\x8B\xC7"
                    b"\x48\x39\x70\x10"
            )
        elif self.hook_handler._game_compiled_type == 2:
            bytecode = (
                    b"\x48\x8B\xD8"
                    b"\x48\x8B\x00"
                    b"\x48\xA3" + packed_exports[0][1] +
                    b"\x48\x8B\xC3"
                    b"\x48\x39\x70\x10"
            )

        return bytecode


class MouselessCursorMoveHook(User32GetClassInfoBaseHook):
    def __init__(self, memory_handler, hook_cache = {}):
        super().__init__(memory_handler, hook_cache=hook_cache)
        self.mouse_pos_addr = None

        self.toggle_bool_addrs = ()
        self.set_cursor_pos = None

    async def hook(self):
        """
        Writes jump_bytecode to jump address and hook bytecode to hook address
        """
        self._hooked_instances += 1

        self.jump_address = await self.get_jump_address()
        self.hook_address = await self.get_hook_address(50)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        logger.debug(f"Got hook bytecode {self.hook_bytecode} in {type(self)}")
        logger.debug(f"Got jump bytecode {self.jump_bytecode} in {type(self)}")

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        logger.debug(
            f"Got jump original bytecode {self.jump_original_bytecode} in {type(self)}"
        )

        await self.prehook()

        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)

        await self.posthook()

    async def posthook(self):
        bool_one_address = None
        if not self._is_cached("bool_one_address"):
            if a := await self.pattern_scan(
                rb"\x00\xFF\x50\x18\x66\xC7", module="WizardGraphicalClient.exe"
            ):
                self._cache("bool_one_address", a)
                bool_one_address = a
        else:
            bool_one_address = self._get_cached("bool_one_address")

        bool_two_address = None
        if not self._is_cached("bool_two_address"):
            if a := await self.pattern_scan(
                rb"\xC6\x86...\x00\x00\x33\xF6\x89",
                module="WizardGraphicalClient.exe",
            ):
                self._cache("bool_two_address", a)
                bool_two_address = a
        else:
            bool_two_address = self._get_cached("bool_two_address")

        if bool_one_address is None or bool_two_address is None:
            raise RuntimeError("toogle bool address pattern failed")

        # bool is 6 away from pattern target
        bool_two_address += 6

        self.toggle_bool_addrs = (bool_one_address, bool_two_address)

        await self.write_bytes(bool_one_address, b"\x01")
        await self.write_bytes(bool_two_address, b"\x01")

        set_cursor_pos = None
        if not self._is_cached("SetCursorPos"):
            if a := await self.get_address_from_symbol("user32.dll", "SetCursorPos"):
                self._cache("SetCursorPos", a)
                set_cursor_pos = a
        else:
            set_cursor_pos = self._get_cached("SetCursorPos")
        self.set_cursor_pos = (set_cursor_pos, await self.read_bytes(set_cursor_pos, 6))

        # ret + 5 noops
        await self.replace_instructions([(set_cursor_pos, b"\xC3" + (b"\x90" * 5))])

    async def set_mouse_pos_addr(self):
        if not self._is_cached("mouse_pos_addr"):
            self.mouse_pos_addr = await self.allocate(8)
            self._cache("mouse_pos_addr", self.mouse_pos_addr)
        else:
            self.mouse_pos_addr = self._get_cached("mouse_pos_addr")

    async def get_jump_address(self) -> int:
        """
        gets the address to write jump at
        """
        if not self._is_cached("GetCursorPos"):
            if a := await self.get_address_from_symbol("user32.dll", "GetCursorPos"):
                self._cache("GetCursorPos", a)
                return a
        else:
            return self._get_cached("GetCursorPos")

    async def get_jump_bytecode(self) -> bytes:
        # distance = end - start
        distance = self.hook_address - self.jump_address
        relitive_jump = distance - 5  # size of this line
        packed_relitive_jump = struct.pack("<i", relitive_jump)
        return b"\xE9" + packed_relitive_jump

    async def get_hook_bytecode(self) -> bytes:
        await self.set_mouse_pos_addr()
        packed_mouse_pos_addr = struct.pack("<Q", self.mouse_pos_addr)

        # fmt: off
        bytecode = (
                b"\x50"  # push rax
                b"\x48\xA1" + packed_mouse_pos_addr +  # mov rax, mouse_pos
                b"\x48\x89\x01"  # mov [rcx], rax
                b"\x58"  # pop rax
                b"\xC3"  # ret
        )
        # fmt: on

        return bytecode

    async def unhook(self):
        await super().unhook()
        for bool_addr in self.toggle_bool_addrs:
            await self.write_bytes(bool_addr, b"\x00")

        if self.set_cursor_pos:
            set_cursor_pos, set_cursor_pos_bytes = self.set_cursor_pos
            await self.replace_instructions([(set_cursor_pos, set_cursor_pos_bytes)])


class ChatHook(SimpleHook):
    """Captures incoming directed chat message data.

    Binary RE source: FUN_1416dbb30 (r794925) — MSG_DirectedChat handler.

    Hooks AFTER the handler has extracted all DML fields, at the point
    where GetWideString just returned the Message wstring pointer in RAX
    and SourceID is already stored at [RBP-0x80].

    Hook point: func+0x379 (LEA RCX,[RBP-0x8], 4 bytes)
    At this point:
      RAX = pointer to std::wstring (Message from GetWideString)
      [RBP-0x80] = SourceID (GID, 8 bytes)
      RSI = chat owner object (saved from RCX at func entry)

    The hook copies SourceID and Message text to persistent exports
    and increments a counter so Python can detect new messages.

    Pattern: uses the function prologue (same as before) to find the
    function, then hooks at func+0x379 instead of func+0x00.
    """
    pattern = (
        rb"\x48\x89\x5C\x24\x18"           # MOV [RSP+18h], RBX
        rb"\x48\x89\x74\x24\x20"           # MOV [RSP+20h], RSI
        rb"\x55\x57\x41\x56"               # PUSH RBP / PUSH RDI / PUSH R14
        rb"\x48\x8D\xAC\x24\x40\xFF\xFF\xFF"  # LEA RBP, [RSP-0C0h]
        rb"\x48\x81\xEC\xC0\x01\x00\x00"   # SUB RSP, 1C0h
        rb"\x48\x8B\x05...."               # MOV RAX, [rip+??] (cookie)
        rb"\x48\x33\xC4"                    # XOR RAX, RSP
        rb"\x48\x89\x85\xB0\x00\x00\x00"   # MOV [RBP+0B0h], RAX
        rb"\x48\x8B\xFA"                    # MOV RDI, RDX
        rb"\x48\x8B\xF1"                    # MOV RSI, RCX
        rb"\x45\x33\xF6"                    # XOR R14D, R14D
    )
    exports = [
        ("chat_owner_addr", 8),        # persistent: chat owner (RSI)
        ("recv_source_gid", 8),        # sender's GID
        ("recv_message_buf", 160),     # message text (UTF-16LE, 80 wchars max)
        ("recv_message_len", 8),       # wchar count
        ("recv_counter", 8),           # increments on each message
    ]
    # Hook at func+0x379: LEA RCX,[RBP-0x8] (4 bytes) + CMP RCX,RAX (3 bytes)
    # Both instructions must be replaced because a JMP is 5 bytes and
    # the LEA is only 4 — the 5th byte would corrupt the CMP.
    _HOOK_OFFSET = 0x379
    instruction_length = 7   # 4 (LEA) + 3 (CMP) = 7 bytes
    noops = 2                # 7 - 5 = 2 padding NOPs

    # The prologue pattern returns ~10 results from the pattern scan.
    # Of those ~10 results, only the DirectedChat handler has
    # MOV dword ptr [RBP-10h], 9 at func+0x7E. So we override
    # get_jump_address to probe each match and find the correct one.
    _DISAMBIG_OFFSET = 0x7E
    _DISAMBIG_BYTES = b"\xC7\x45\xF0\x09\x00\x00\x00"

    async def get_jump_address(self, pattern: bytes, module: str = None) -> int:
        candidates = await self.pattern_scan(
            pattern, module=module, return_multiple=True
        )
        if isinstance(candidates, int):
            candidates = [candidates]

        for addr in candidates:
            probe = await self.read_bytes(
                addr + self._DISAMBIG_OFFSET, len(self._DISAMBIG_BYTES)
            )
            if probe == self._DISAMBIG_BYTES:
                # Hook at func+0x379, not at the prologue
                return addr + self._HOOK_OFFSET

        from wizwalker import PatternFailed
        raise PatternFailed(
            f"ChatHook: pattern matched {len(candidates)} functions but none "
            f"had type=9 marker at offset +{self._DISAMBIG_OFFSET:#x}"
        )

    async def hook(self):
        """Override to allocate enough space for the extraction bytecode."""
        pattern, module = await self.get_pattern()

        self.jump_address = await self.get_jump_address(pattern, module=module)
        self.hook_address = await self.get_hook_address(200)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        await self.prehook()
        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)
        await self.posthook()

    async def bytecode_generator(self, packed_exports):
        chat_owner  = packed_exports[0][1]
        source_gid  = packed_exports[1][1]
        message_buf = packed_exports[2][1]
        message_len = packed_exports[3][1]
        counter     = packed_exports[4][1]

        # At hook point (func+0x379), register state:
        #   RAX = wstring pointer (Message from GetWideString)
        #   [RBP-0x80] = SourceID GID (8 bytes)
        #   RSI = chat owner (saved from param_1 at func entry)

        # fmt: off
        preamble = (
            # Save volatile registers
            b"\x51"                              # push rcx
            b"\x52"                              # push rdx
            b"\x41\x50"                          # push r8
            b"\x41\x51"                          # push r9

            # RAX = wstring ptr from GetWideString

            # Save chat owner (RSI → export)
            b"\x50"                              # push rax
            b"\x48\x89\xF0"                      # mov rax, rsi
            b"\x48\xA3" + chat_owner +           # mov [chat_owner], rax
            b"\x58"                              # pop rax

            # Copy SourceID ([RBP-0x80] → export)
            b"\x50"                              # push rax
            b"\x48\x8B\x45\x80"                 # mov rax, [rbp-0x80]
            b"\x48\xA3" + source_gid +           # mov [recv_source_gid], rax
            b"\x58"                              # pop rax

            # Save message length ([rax+0x10] → export)
            b"\x50"                              # push rax
            b"\x48\x8B\x40\x10"                 # mov rax, [rax+0x10]
            b"\x48\xA3" + message_len +          # mov [recv_message_len], rax
            b"\x58"                              # pop rax

            # Get wstring data pointer into RDX
            b"\x48\x8B\xD0"                      # mov rdx, rax (inline)
            b"\x48\x83\x78\x18\x08"             # cmp [rax+0x18], 8
            b"\x72\x03"                          # jb .copy
            b"\x48\x8B\x10"                      # mov rdx, [rax] (heap)
        )

        # Copy 160 bytes (20 x 8-byte chunks) from RDX to export
        # Use R8 as dest, R9 as counter, RCX as temp value
        copy_loop = (
            b"\x49\xB8" + message_buf +          # mov r8, &message_buf
            b"\x41\xB9\x14\x00\x00\x00"         # mov r9d, 20 (iterations)
            # .loop:
            b"\x48\x8B\x0A"                      # mov rcx, [rdx]
            b"\x49\x89\x08"                      # mov [r8], rcx
            b"\x48\x83\xC2\x08"                 # add rdx, 8
            b"\x49\x83\xC0\x08"                 # add r8, 8
            b"\x41\xFF\xC9"                      # dec r9d
            b"\x75\xED"                          # jnz .loop (-19 bytes back)
        )

        # Increment message counter
        inc_counter = (
            b"\x50"                              # push rax
            b"\x48\xA1" + counter +              # mov rax, [recv_counter]
            b"\x48\xFF\xC0"                      # inc rax
            b"\x48\xA3" + counter +              # mov [recv_counter], rax
            b"\x58"                              # pop rax
        )

        # Restore registers
        restore = (
            b"\x41\x59"                          # pop r9
            b"\x41\x58"                          # pop r8
            b"\x5A"                              # pop rdx
            b"\x59"                              # pop rcx
        )

        # Original instructions: LEA RCX,[RBP-0x8] (4) + CMP RCX,RAX (3) = 7 bytes
        original = await self.read_bytes(self.jump_address, 7)

        bytecode = preamble + copy_loop + inc_counter + restore + original
        # fmt: on

        return bytecode


class ChatSendHook(SimpleHook):
    """Main-thread action hook for social operations.

    Hooks the game's main loop at the shutdown_signal check:
      CMP [RDI+0x211B8], BL  (RDI = GameClient)

    This runs every frame on the main game thread. Each iteration
    the hook checks trigger flags. When Python sets a trigger, the
    hook calls the corresponding game function on the main thread
    where UI updates and game state access are safe.

    Supported actions:
      send_trigger=1  -> call send_directed_chat(GameClient, &send_struct)
      buddy_trigger=1 -> call buddy_request_add(&buddy_obj)

    Python writes data to the export buffer, sets the trigger to 1,
    then polls until the hook clears it back to 0 (action complete).

    Current chat limitation: messages must be <=7 wchars (SSO inline).
    """
    # Pattern: shutdown_signal CMP in the main game loop, followed
    # by JZ (loop back), CALL, and CMP EAX,0x64 (return check).
    # The displacement in the CMP and the JZ offset are wildcarded
    # for patch survivability.
    pattern = rb"\x38\x9F....\x74.\xE8....\x83\xF8\x64\x0F\x8F"
    instruction_length = 6  # CMP [RDI+offset], BL = 6 bytes
    noops = 0
    exports = [
        ("send_trigger", 1),      # chat: 1 = send requested, 0 = idle
        ("send_struct", 0x28),    # chat: DirectedChatRequest (40 bytes)
        ("buddy_trigger", 1),     # buddy: 1 = add requested, 0 = idle
        ("buddy_obj", 0xE8),      # buddy: fake object, GID at +0xE0
    ]

    # --- Send directed chat function ---
    _SEND_PATTERN = (
        rb"\x48\x89\x5C\x24\x18"
        rb"\x55\x56\x57"
        rb"\x48\x8D\xAC\x24\x30\xFF\xFF\xFF"
        rb"\x48\x81\xEC\xD0\x01\x00\x00"
        rb"\x48\x8B\x05...."
        rb"\x48\x33\xC4"
        rb"\x48\x89\x85\xC0\x00\x00\x00"
        rb"\x48\x8B\xDA"
        rb"\x48\x8B\xF9"
    )
    _SEND_DISAMBIG_OFFSET = 0x33
    _SEND_DISAMBIG_BYTES = b"\x48\x83\xC2\x20"

    # --- Buddy add function: FUN_141710e10 ---
    # This is the clean buddy add that takes (BuddyListManager, target_gid).
    # The key differentiator from FUN_1412536b0 (dialog callback) is
    # MOV [RSP+20h], RDX at func+0x1E — it saves param_2 (the GID).
    # FUN_1412536b0 doesn't have this instruction because it only
    # takes one parameter.
    _BUDDY_PATTERN = (
        rb"\x48\x81\xEC\xA0\x00\x00\x00"       # SUB RSP, 0xA0
        rb"\x48\x8B\x05...."                   # MOV RAX, [cookie]
        rb"\x48\x33\xC4"                        # XOR RAX, RSP
        rb"\x48\x89\x84\x24\x90\x00\x00\x00"  # MOV [RSP+90h], RAX
        rb"\x48\x8B\xD9"                        # MOV RBX, RCX
        rb"\x48\x89\x54\x24\x20"               # MOV [RSP+20h], RDX (saves param_2)
        rb"\xBA\x10\x00\x00\x00"               # MOV EDX, 0x10
        rb"\x48\x8D\x4C\x24\x30"               # LEA RCX, [RSP+30h]
    )
    # MOVUPS at func+0x72 loads "MSG_BUDDYREQUESTADD". Pattern starts
    # at func+2 (skips PUSH RBX), so disambig offset is 0x72 - 2.
    _BUDDY_DISAMBIG_OFFSET = 0x70
    _BUDDY_DISAMBIG_BYTES = b"\x0F\x10\x05"

    async def _resolve_send_func(self) -> int:
        """Resolve FUN_1416e5ac0 via pattern scan + disambiguation."""
        candidates = await self.pattern_scan(
            self._SEND_PATTERN,
            module="WizardGraphicalClient.exe",
            return_multiple=True,
        )
        if isinstance(candidates, int):
            candidates = [candidates]

        for addr in candidates:
            probe = await self.read_bytes(
                addr + self._SEND_DISAMBIG_OFFSET,
                len(self._SEND_DISAMBIG_BYTES),
            )
            if probe == self._SEND_DISAMBIG_BYTES:
                return addr

        from wizwalker import PatternFailed
        raise PatternFailed(
            f"ChatSendHook: send function pattern matched "
            f"{len(candidates)} but none had ADD RDX,0x20"
        )

    async def _resolve_buddy_add_func(self) -> int:
        """Resolve FUN_141710e10 via pattern scan + string verification.

        Multiple buddy functions (Add, Drop, etc.) share the same prologue
        and all have MOVUPS at the same offset. We disambiguate by reading
        the RIP-relative target of the MOVUPS and verifying it points to
        the "MSG_BUDDYREQUESTADD" string (starts with 'M','S','G','_','B',
        'U','D','D','Y','R','E','Q','U','E','S','T','A','D','D').
        """
        candidates = await self.pattern_scan(
            self._BUDDY_PATTERN,
            module="WizardGraphicalClient.exe",
            return_multiple=True,
        )
        if isinstance(candidates, int):
            candidates = [candidates]

        for addr in candidates:
            probe = await self.read_bytes(
                addr + self._BUDDY_DISAMBIG_OFFSET,
                len(self._BUDDY_DISAMBIG_BYTES),
            )
            if probe != self._BUDDY_DISAMBIG_BYTES:
                continue

            # Read the RIP-relative offset from the MOVUPS instruction.
            # MOVUPS XMM0,[rip+disp32] = 0F 10 05 <disp32> (7 bytes)
            movups_addr = addr + self._BUDDY_DISAMBIG_OFFSET
            disp32_bytes = await self.read_bytes(movups_addr + 3, 4)
            disp32 = struct.unpack("<i", disp32_bytes)[0]
            string_addr = (movups_addr + 7) + disp32

            # Verify it's "MSG_BUDDYREQUESTADD" (not DROP, ACCEPT, etc.)
            string_bytes = await self.read_bytes(string_addr, 19)
            if string_bytes == b"MSG_BUDDYREQUESTADD":
                return addr - 2  # pattern starts at func+2

        from wizwalker import PatternFailed
        raise PatternFailed(
            f"ChatSendHook: buddy add pattern matched "
            f"{len(candidates)} but none loaded MSG_BUDDYREQUESTADD"
        )

    async def hook(self):
        """Override to allocate enough space for the larger bytecode."""
        pattern, module = await self.get_pattern()

        self.jump_address = await self.get_jump_address(pattern, module=module)
        self.hook_address = await self.get_hook_address(300)

        logger.debug(f"Got hook address {self.hook_address} in {type(self)}")
        logger.debug(f"Got jump address {self.jump_address} in {type(self)}")

        self.hook_bytecode = await self.get_hook_bytecode()
        self.jump_bytecode = await self.get_jump_bytecode()

        self.jump_original_bytecode = await self.read_bytes(
            self.jump_address, len(self.jump_bytecode)
        )

        await self.prehook()
        await self.write_bytes(self.hook_address, self.hook_bytecode)
        await self.write_code(self.jump_address, self.jump_bytecode)
        await self.posthook()

    def _build_action_block(self, trigger_addr, save_restore, call_setup, clear_trigger):
        """Build a check-trigger + call + clear block with jz skip."""
        # Check trigger
        check = (
            b"\x50"                              # push rax
            b"\xA0" + trigger_addr +             # movabs al, [trigger]
            b"\x84\xC0"                          # test al, al
            b"\x58"                              # pop rax
            b"\x0F\x84" + b"\x00\x00\x00\x00"   # jz skip (patch below)
        )
        body = save_restore + call_setup + clear_trigger
        # Patch jz: skip over body
        jz_offset = 13  # position of 0F 84 in check block
        rel32 = len(body)
        patched = bytearray(check)
        struct.pack_into("<i", patched, jz_offset + 2, rel32)
        return bytes(patched) + body

    def _save_restore_regs(self, call_bytes, trigger_addr):
        """Wrap a call with register save/restore and trigger clear."""
        save = (
            b"\x50"                              # push rax
            b"\x51"                              # push rcx
            b"\x52"                              # push rdx
            b"\x41\x50"                          # push r8
            b"\x41\x51"                          # push r9
            b"\x41\x52"                          # push r10
            b"\x41\x53"                          # push r11
            b"\x48\x81\xEC\x28\x00\x00\x00"     # sub rsp, 0x28
        )
        restore = (
            b"\x48\x81\xC4\x28\x00\x00\x00"     # add rsp, 0x28
            b"\x41\x5B"                          # pop r11
            b"\x41\x5A"                          # pop r10
            b"\x41\x59"                          # pop r9
            b"\x41\x58"                          # pop r8
            b"\x5A"                              # pop rdx
            b"\x59"                              # pop rcx
            b"\x58"                              # pop rax
        )
        clear = (
            b"\x50"                              # push rax
            b"\x30\xC0"                          # xor al, al
            b"\xA2" + trigger_addr +             # movabs [trigger], al
            b"\x58"                              # pop rax
        )
        return save + call_bytes + restore, clear

    async def bytecode_generator(self, packed_exports):
        send_func = await self._resolve_send_func()
        buddy_func = await self._resolve_buddy_add_func()

        send_trigger = packed_exports[0][1]
        send_struct  = packed_exports[1][1]
        buddy_trigger = packed_exports[2][1]
        buddy_obj    = packed_exports[3][1]

        original_cmp = await self.read_bytes(self.jump_address, 6)

        q = lambda v: struct.pack("<Q", v)

        # --- Action 1: send directed chat ---
        chat_call = (
            b"\x48\x89\xF9" +                   # mov rcx, rdi (GameClient)
            b"\x48\xBA" + send_struct +          # movabs rdx, &send_struct
            b"\x48\xB8" + q(send_func) +         # movabs rax, send_func
            b"\xFF\xD0"                          # call rax
        )
        chat_body, chat_clear = self._save_restore_regs(chat_call, send_trigger)
        chat_block = self._build_action_block(
            send_trigger, chat_body, b"", chat_clear
        )

        # --- Action 2: buddy add ---
        # FUN_141710e10(BuddyListManager, target_gid_value)
        #   param_1 needs [+0x18] = GameClient pointer
        #   param_2 = raw GID value (not a pointer)
        # We use buddy_obj as a fake BuddyListManager, writing RDI
        # (GameClient from the game loop) into [buddy_obj+0x18] at
        # call time. The target GID was written by Python at +0xE0.
        buddy_call = (
            b"\x48\xB9" + buddy_obj +           # movabs rcx, &buddy_obj
            b"\x48\x89\x79\x18" +               # mov [rcx+0x18], rdi  (GameClient)
            b"\x48\x8B\x91\xE0\x00\x00\x00" +   # mov rdx, [rcx+0xE0]  (target GID)
            b"\x48\xB8" + q(buddy_func) +        # movabs rax, buddy_func
            b"\xFF\xD0"                          # call rax
        )
        buddy_body, buddy_clear = self._save_restore_regs(buddy_call, buddy_trigger)
        buddy_block = self._build_action_block(
            buddy_trigger, buddy_body, b"", buddy_clear
        )

        bytecode = chat_block + buddy_block + original_cmp
        return bytecode


# ---------------------------------------------------------------------------------------
# Linux (Wine) hooks installed through zhol's managed code cave. These don't use the
# autobot: zhol places the stub in the client's own section padding and reverts it on
# unhook (or when the controlling process dies).
# ---------------------------------------------------------------------------------------


def _asm(prog) -> bytes:
    """Two-pass assembler for the stubs below. Items are raw bytes, ("label", name) or
    (jcc|jmp, name); every jump is emitted as a near (rel32) jump."""
    size = {"jmp": 5}
    enc = {"jb": b"\x0f\x82", "jne": b"\x0f\x85", "je": b"\x0f\x84", "jmp": b"\xe9"}
    labels = {}
    pos = 0
    for x in prog:
        if isinstance(x, tuple):
            if x[0] == "label":
                labels[x[1]] = pos
            else:
                pos += size.get(x[0], 6)
        else:
            pos += len(x)
    out = b""
    pos = 0
    for x in prog:
        if isinstance(x, tuple):
            if x[0] == "label":
                continue
            n = size.get(x[0], 6)
            out += enc[x[0]] + struct.pack("<i", labels[x[1]] - (pos + n))
            pos += n
        else:
            out += x
            pos += len(x)
    return out


WAD_RETRY_TABLE_SIZE = 0x90


def build_wad_retry_stub(table: int, open_addr: int, back_addr: int) -> bytes:
    """Negative cache for ResourceManager::GetWad's open-retry.

    The client keeps WadFile objects for archives that don't exist (CSR.wad, the en-US
    locale root) and re-runs WadFile::Open on every resource lookup; under Wine each
    miss is a case-insensitive scan of the 3,700-entry Data/GameData directory, which
    was most of a zone load. The stub replaces the `call WadFile::Open` (rcx = WadFile*,
    edx = 0, caller tests al): a (this, last 8 bytes of the path string at this+8) key
    seen failing less than 2^32 TSC cycles (~1 s) ago returns al = 0 without opening;
    otherwise Open runs and a failure is recorded round-robin in the 4-entry table. The
    expiry keeps archives that get downloaded on demand retried.
    Table layout: 4 x {this, key, tsc, pad} then an index byte at +0x80.
    """
    q = lambda v: struct.pack("<Q", v)

    def key(sfx):  # rcx = WadFile*  ->  r9 = last 8 bytes of its path; jb skip<sfx> if shorter than 8
        return [
            b"\x4c\x8b\x41\x18", b"\x49\x83\xf8\x08", ("jb", "skip" + sfx),          # r8 = size
            b"\x48\x8b\x41\x20", b"\x48\x83\xf8\x10", ("jb", "inl" + sfx),           # capacity >= 16 -> heap buffer
            b"\x48\x8b\x41\x08", ("jmp", "got" + sfx), ("label", "inl" + sfx),
            b"\x48\x8d\x41\x08", ("label", "got" + sfx), b"\x4e\x8b\x4c\x00\xf8",   # r9 = [buf + size - 8]
        ]

    prog = key("1")
    prog += [
        b"\x49\xba" + q(table), b"\x45\x31\xdb", ("label", "loop"),                # r10 = table, r11 = entry offset
        b"\x4b\x39\x0c\x1a", ("jne", "next"),                                      # entry.this == rcx ?
        b"\x4f\x39\x4c\x1a\x08", ("jne", "next"),                                  # entry.key == r9 ?
        b"\x4f\x8b\x44\x1a\x10", b"\x0f\x31", b"\x48\xc1\xe2\x20", b"\x48\x09\xd0",  # r8 = entry.tsc, rax = rdtsc
        b"\x4c\x29\xc0", b"\x48\xc1\xe8\x20", ("je", "hit"),                        # (now - then) >> 32 == 0 -> fresh
        ("label", "next"), b"\x41\x83\xc3\x20", b"\x41\x81\xfb\x80\x00\x00\x00", ("jb", "loop"),
        ("label", "skip1"),
        b"\x31\xd2", b"\x48\xb8" + q(open_addr), b"\xff\xd0",                      # edx = 0; call WadFile::Open
        b"\x84\xc0", ("jne", "back"),                                              # opened -> leave al = 1
        b"\x48\x8b\x0f",                                                           # rcx = this (rdi = GetWad's out-param)
    ]
    prog += key("2")
    prog += [
        b"\x49\xba" + q(table), b"\x45\x0f\xb6\x9a\x80\x00\x00\x00",               # r11d = index byte
        b"\x41\x83\xe3\x03", b"\x41\x8d\x53\x01", b"\x41\x88\x92\x80\x00\x00\x00",  # index = (index & 3) + 1
        b"\x41\xc1\xe3\x05",                                                       # r11d <<= 5
        b"\x4b\x89\x0c\x1a", b"\x4f\x89\x4c\x1a\x08",                              # entry.this, entry.key
        b"\x0f\x31", b"\x48\xc1\xe2\x20", b"\x48\x09\xd0", b"\x4b\x89\x44\x1a\x10",  # entry.tsc
        ("label", "skip2"), ("label", "hit"), b"\x31\xc0",                         # al = 0: not open
        ("label", "back"), b"\xff\x25\x00\x00\x00\x00" + q(back_addr),
    ]
    return _asm(prog)


class ZholHook(MemoryHook):
    """A hook written by zhol into the client's section padding (Linux).

    Subclasses set `pattern` (+ `site_offset` into the match), `replaced_len` whole
    instruction bytes at the site, whether zhol should re-run those bytes after the
    stub (`relocate_original`), zero-filled data `exports`, and `bytecode()`.
    """

    pattern = None
    module = "WizardGraphicalClient.exe"
    site_offset = 0
    replaced_len = 5
    relocate_original = True
    exports: tuple = ()

    def __init__(self, hook_handler, hook_cache={}):
        super().__init__(hook_handler, hook_cache)
        self._handle = None

    async def bytecode(self, site: int, original: bytes) -> bytes:
        raise NotImplementedError()

    async def hook(self):
        self.jump_address = await self.pattern_scan(self.pattern, module=self.module) + self.site_offset
        self.jump_original_bytecode = await self.read_bytes(self.jump_address, self.replaced_len)
        for name, size in self.exports:
            addr = await self.allocate(size)
            self._allocated_addresses.append(addr)
            await self.write_bytes(addr, b"\x00" * size)
            setattr(self, name, addr)
        code = await self.bytecode(self.jump_address, self.jump_original_bytecode)
        self._handle = self.process.process_handle.install_hook(
            self.jump_address, code, self.replaced_len, self.relocate_original
        )
        self.hook_address = self._handle.cave_addr
        logger.debug(f"{type(self).__name__}: site {self.jump_address:#x} cave {self.hook_address:#x}")

    async def unhook(self):
        if self._handle is not None:
            self._handle.unhook()
            self._handle = None
        for addr in self._allocated_addresses:
            await self.free(addr)
        self._allocated_addresses = []


class WadOpenRetryCacheHook(ZholHook):
    """See build_wad_retry_stub. Site: the `call WadFile::Open` in GetWad's retry tail."""

    pattern = (
        rb"\x48\x8B\x0F\x83\xB9\xC8\x00\x00\x00\x00\x75\x13\x33\xD2\xE8...."
        rb"\x84\xC0\x75\x08\x48\x8B\x44\x24\x58\xC6\x00\x01"
    )
    site_offset = 14
    replaced_len = 5
    relocate_original = False  # the stub performs (or skips) the call itself and jumps back
    exports = (("wad_retry_table", WAD_RETRY_TABLE_SIZE),)

    async def bytecode(self, site, original):
        if original[0] != 0xE8:
            raise RuntimeError(f"WadOpenRetryCacheHook: expected a call at {site:#x}, got {original.hex()}")
        open_addr = site + 5 + struct.unpack("<i", original[1:5])[0]
        return build_wad_retry_stub(self.wad_retry_table, open_addr, site + 5)


class TransitionSkipHook(ZholHook):
    """Skip the zone-transition loading screen and keep a 'loading' flag instead.

    Only the TransitionWindow creation inside WizardGraphicalClient::OnStartTransition is
    skipped (the rest of the handler, and OnEndTransition, run as usual); the stub sets the
    flag where the window would have been created and OnEndTransition's entry clears it.
    `Client.is_loading` reads the flag because it can no longer find the window.
    """

    # OnStartTransition: ...call [guimgr->vtbl+0x48]; rcx = guimgr; call CreateTransitionWindow; mov dl,1 ...
    pattern = (
        rb"\x48\x8B\x0D....\x48\x8B\x01\xFF\x50\x48\x48\x8B\x0D....\xE8....\xB2\x01"
        rb"\x48\x8B\x0D....\xE8....\x80\xBB\xD0\x2B\x02\x00\x00"
    )
    site_offset = 0x14  # the CreateTransitionWindow call
    end_pattern = (
        rb"\x48\x89\x5C\x24\x10\x48\x89\x74\x24\x18\x48\x89\x7C\x24\x20\x55\x41\x56\x41\x57"
        rb"\x48\x8D\xAC\x24\x10\xFF\xFF\xFF\x48\x81\xEC\xF0\x01\x00\x00\x48\x8B\x05....\x48\x33\xC4"
        rb"\x48\x89\x85\xE0\x00\x00\x00\x48\x8B\xD9\xC7\x81\x70\x34\x02\x00\x00\x00\xA0\x40"
    )
    replaced_len = 5
    relocate_original = False  # the displaced call is the one being skipped
    exports = (("transition_loading_flag", 1),)

    def __init__(self, hook_handler, hook_cache={}):
        super().__init__(hook_handler, hook_cache)
        self._end_handle = None

    async def bytecode(self, site, original):
        if original[0] != 0xE8:
            raise RuntimeError(f"TransitionSkipHook: expected a call at {site:#x}, got {original.hex()}")
        # mov rax, &flag ; mov byte [rax], 1 ; jmp back   (rax is dead at a call site)
        return (b"\x48\xB8" + struct.pack("<Q", self.transition_loading_flag) + b"\xC6\x00\x01"
                + b"\xFF\x25\x00\x00\x00\x00" + struct.pack("<Q", site + 5))

    async def hook(self):
        await super().hook()
        end_site = await self.pattern_scan(self.end_pattern, module=self.module)
        # push rax ; mov rax, &flag ; mov byte [rax], 0 ; pop rax  (+ zhol re-runs the displaced prologue)
        code = b"\x50\x48\xB8" + struct.pack("<Q", self.transition_loading_flag) + b"\xC6\x00\x00\x58"
        self._end_handle = self.process.process_handle.install_hook(end_site, code, 5, True)

    async def unhook(self):
        if self._end_handle is not None:
            self._end_handle.unhook()
            self._end_handle = None
        await super().unhook()
