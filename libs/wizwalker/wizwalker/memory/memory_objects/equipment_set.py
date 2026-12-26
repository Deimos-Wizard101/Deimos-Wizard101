from wizwalker.memory.memory_object import Primitive, PropertyClass, DynamicMemoryObject


class EquipmentSet(DynamicMemoryObject, PropertyClass):
    WIZ_TYPE = "EquipmentSet"
    async def equipment_set_name(self) -> int:
        return await self.read_value_from_member("m_equipmentSetName", Primitive.uint32)

    async def write_equipment_set_name(self, val: int):
        await self.write_value_to_member("m_equipmentSetName", val, Primitive.uint32)

    async def is_equipped(self) -> bool:
        return await self.read_value_from_member("m_isEquipped", Primitive.bool)

    async def write_is_equipped(self, val: bool):
        await self.write_value_to_member("m_isEquipped", val, Primitive.bool)
