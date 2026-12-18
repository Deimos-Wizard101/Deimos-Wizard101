from typing import Optional

from wizwalker import XYZ, Orient
from wizwalker.memory.memory_object import Primitive, PropertyClass, DynamicMemoryObject
from .behavior_instance import DynamicBehaviorInstance
from .core_template import CoreTemplate


class CoreObject(DynamicMemoryObject, PropertyClass):
    WIZ_TYPE = "CoreObject"
    async def global_id_full(self) -> int:
        return await self.read_value_from_member("m_globalID.m_full", Primitive.uint64)

    async def write_global_id_full(self, val: int):
        await self.write_value_to_member("m_globalID.m_full", val, Primitive.uint64)

    async def perm_id(self) -> int:
        return await self.read_value_from_member("m_permID", Primitive.uint64)

    async def write_perm_id(self, val: int):
        await self.write_value_to_member("m_permID", val, Primitive.uint64)

    # note: not defined
    async def object_template(self) -> CoreTemplate:
        addr = await self.read_value_from_offset(88, Primitive.int64)
        if addr == 0:
            return None
        return CoreTemplate(self.hook_handler, addr)

    async def template_id_full(self) -> int:
        return await self.read_value_from_member("m_templateID.m_full", Primitive.uint64)

    async def write_template_id_full(self, val: int):
        await self.write_value_to_member("m_templateID.m_full", val, Primitive.uint64)

    async def debug_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_debugName"))

    async def display_key(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_displayKey"))

    async def location(self) -> XYZ:
        return await self.read_xyz(168)

    async def write_location(self, val: XYZ):
        await self.write_xyz(168, val)

    async def orientation(self) -> Orient:
        return await self.read_orient(180)

    async def write_orientation(self, val: Orient):
        await self.write_orient(180, val)

    async def speed_multiplier(self) -> int:
        return await self.read_value_from_member("m_speedMultiplier", Primitive.int16)

    async def write_speed_multiplier(self, val: int):
        await self.write_value_to_member("m_speedMultiplier", val, Primitive.int16)

    async def mobile_id(self) -> int:
        return await self.read_value_from_member("m_turnSpeedMultiplier", Primitive.uint16)

    async def write_mobile_id(self, val: int):
        await self.write_value_to_member("m_turnSpeedMultiplier", val, Primitive.uint16)

    async def scale(self) -> float:
        return await self.read_value_from_member("m_nMobileID", Primitive.float32)

    async def write_scale(self, val: float):
        await self.write_value_to_member("m_nMobileID", val, Primitive.float32)

    # note: not defined
    async def parent(self) -> Optional["CoreObject"]:
        addr = await self.read_value_from_offset(208, Primitive.int64)
        if addr == 0:
            return None
        return CoreObject(self.hook_handler, addr)

    async def inactive_behaviors(self) -> list[DynamicBehaviorInstance]:
        result = []
        for elem in await self.read_shared_vector(224):
            if elem != 0:
                result.append(DynamicBehaviorInstance(self.hook_handler, elem))
        return result

    async def zone_tag_id(self) -> int:
        return await self.read_value_from_member("m_zoneTagID", Primitive.uint32)

    async def write_zone_tag_id(self, val: int):
        await self.write_value_to_member("m_zoneTagID", val, Primitive.uint32)


    # utils
    async def search_behavior_by_name(self, name: str) -> DynamicBehaviorInstance | None:
        for behavior in await self.inactive_behaviors():
            if await behavior.behavior_name() == name:
                return behavior
        return None

