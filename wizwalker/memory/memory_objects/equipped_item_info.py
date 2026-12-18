from wizwalker.memory.memory_object import Primitive, PropertyClass, DynamicMemoryObject


class EquippedItemInfo(DynamicMemoryObject, PropertyClass):
    WIZ_TYPE = "EquippedItemInfo"
    async def item_id(self) -> int:
        return await self.read_value_from_member("m_itemID", Primitive.uint32)

    async def write_item_id(self, val: int):
        await self.write_value_to_member("m_itemID", val, Primitive.uint32)

