from wizwalker.memory.memory_object import Primitive, DynamicMemoryObject


class FishTemplate(DynamicMemoryObject):
    WIZ_TYPE = "FishBehaviorTemplate"
    async def school_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_schoolName"))

    async def rank(self) -> int:
        return await self.read_value_from_member("m_rank", Primitive.int32)

    async def size_min(self) -> float:
        return await self.read_value_from_member("m_minimumSize", Primitive.float32)

    async def size_max(self) -> float:
        return await self.read_value_from_member("m_maximumSize", Primitive.float32)

    async def is_sentinel(self) -> bool:
        return await self.read_value_from_member("m_isPredator", Primitive.bool)

    async def bobber_submerge_ease(self) -> float:
        return await self.read_value_from_member("m_incrementalBiteChance", Primitive.float32)

    async def write_bobber_submerge_ease(self, val: float):
        ## At 1.0 the bobber is guaranteed to go down
        await self.write_value_to_member("m_incrementalBiteChance", val, Primitive.float32)
