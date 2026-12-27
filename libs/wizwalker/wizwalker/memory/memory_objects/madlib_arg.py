from wizwalker.memory.memory_object import DynamicMemoryObject

class MadlibArg(DynamicMemoryObject):
    WIZ_TYPE = "MadlibArg"
    async def identifier(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_madlibToken"))

    async def maybe_data_str(self) -> str:
        return await self.read_string_from_offset(0x70)

