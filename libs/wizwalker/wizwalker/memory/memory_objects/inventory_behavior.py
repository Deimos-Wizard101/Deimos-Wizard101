from wizwalker import Primitive

from .behavior_instance import DynamicBehaviorInstance
from .core_object import CoreObject


class InventoryBehaviorBase(DynamicBehaviorInstance):
    async def item_list(self) -> list[CoreObject]:
        result = []
        for elem in await self.read_shared_linked_list(112):
            if elem != 0:
                result.append(CoreObject(self.hook_handler, elem))
        return result

class ClientInventoryBehavior(InventoryBehaviorBase):
    pass

class ClientWizInventoryBehavior(ClientInventoryBehavior):
    WIZ_TYPE = "ClientWizInventoryBehavior"
    async def num_items_allowed(self) -> int:
        return await self.read_value_from_member("m_numItemsAllowed", Primitive.int32)

    async def write_num_items_allowed(self, val: int):
        await self.write_value_to_member("m_numItemsAllowed", val, Primitive.int32)

    async def num_jewels_allowed(self) -> int:
        return await self.read_value_from_member("m_numJewelsAllowed", Primitive.int32)

    async def write_num_jewels_allowed(self, val: int):
        await self.write_value_to_member("m_numJewelsAllowed", val, Primitive.int32)

    async def num_ce_emotes_allowed(self) -> int:
        return await self.read_value_from_member("m_numCEEmotesAllowed", Primitive.int32)

    async def write_num_ce_emotes_allowed(self, val: int):
        await self.write_value_to_member("m_numCEEmotesAllowed", val, Primitive.int32)

    async def num_ce_teleports_allowed(self) -> int:
        return await self.read_value_from_member("m_numCETeleportsAllowed", Primitive.int32)

    async def write_num_ce_teleports_allowed(self, val: int):
        await self.write_value_to_member("m_numCETeleportsAllowed", val, Primitive.int32)
