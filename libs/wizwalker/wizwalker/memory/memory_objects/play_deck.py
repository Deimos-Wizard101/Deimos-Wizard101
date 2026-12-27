from typing import List

from wizwalker.memory.memory_object import Primitive, PropertyClass, DynamicMemoryObject


class PlayDeck(PropertyClass):
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def deck_to_save(self) -> List["DynamicPlaySpellData"]:
        spell_data = []
        for addr in await self.read_shared_vector(72):
            spell_data.append(DynamicPlaySpellData(self.hook_handler, addr))

        return spell_data

    async def graveyard_to_save(self) -> List["DynamicPlaySpellData"]:
        spell_data = []
        for addr in await self.read_shared_vector(96):
            spell_data.append(DynamicPlaySpellData(self.hook_handler, addr))

        return spell_data


class DynamicPlayDeck(DynamicMemoryObject, PlayDeck):
    pass


class PlaySpellData(PropertyClass):
    WIZ_TYPE = "PlaySpellData"
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def template_id(self) -> int:
        return await self.read_value_from_member("m_templateID", Primitive.uint32)

    async def enchantment(self) -> int:
        return await self.read_value_from_member("m_enchantment", Primitive.uint32)


class DynamicPlaySpellData(DynamicMemoryObject, PlaySpellData):
    pass
