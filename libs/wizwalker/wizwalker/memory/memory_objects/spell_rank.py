from wizwalker.memory.memory_object import Primitive, DynamicMemoryObject, PropertyClass

class SpellRank(PropertyClass):
    WIZ_TYPE = "SpellRank"
    async def read_base_address(self) -> int:
        raise NotImplementedError

    async def spell_rank(self) -> int:
        """
        The number of regular pips this spell costs
        """
        return await self.read_value_from_member("m_spellRank", Primitive.uint8)

    async def write_spell_rank(self, spell_rank: int):
        """
        Write the number of regular pips this spell costs

        Args:
            spell_rank: The regular pip cost to write
        """
        await self.write_value_to_member("m_spellRank", spell_rank, Primitive.uint8)

    async def balance_pips(self) -> int:
        """
        The number of balance pips this spell costs
        """
        return await self.read_value_from_member("m_balancePips", Primitive.uint8)

    async def write_balance_pips(self, balance_pips: int):
        """
        Write the number of death pips this spell costs

        Args:
            balance_pips: The balance pip cost to write
        """
        await self.write_value_to_member("m_balancePips", balance_pips, Primitive.uint8)

    async def death_pips(self) -> int:
        """
        The number of death pips this spell costs
        """
        return await self.read_value_from_member("m_deathPips", Primitive.uint8)

    async def write_death_pips(self, death_pips: int):
        """
        Write the number of death pips this spell costs

        Args:
            death_pips: The death pip cost to write
        """
        await self.write_value_to_member("m_deathPips", death_pips, Primitive.uint8)

    async def fire_pips(self) -> int:
        """
        The number of fire pips this spell costs
        """
        return await self.read_value_from_member("m_firePips", Primitive.uint8)

    async def write_fire_pips(self, fire_pips: int):
        """
        Write the number of fire pips this spell costs

        Args:
            fire_pips: The fire pip cost to write
        """
        await self.write_value_to_member("m_firePips", fire_pips, Primitive.uint8)


    async def ice_pips(self) -> int:
        """
        The number of ice pips this spell costs
        """
        return await self.read_value_from_member("m_icePips", Primitive.uint8)

    async def write_ice_pips(self, ice_pips: int):
        """
        Write the number of ice pips this spell costs

        Args:
            ice_pips: The ice pip cost to write
        """
        await self.write_value_to_member("m_icePips", ice_pips, Primitive.uint8)

    async def life_pips(self) -> int:
        """
        The number of life pips this spell costs
        """
        return await self.read_value_from_member("m_lifePips", Primitive.uint8)

    async def write_life_pips(self, life_pips: int):
        """
        Write the number of life pips this spell costs

        Args:
            life_pips: The life pip cost to write
        """
        await self.write_value_to_member("m_lifePips", life_pips, Primitive.uint8)

    async def myth_pips(self) -> int:
        """
        The number of myth pips this spell costs
        """
        return await self.read_value_from_member("m_mythPips", Primitive.uint8)

    async def write_myth_pips(self, myth_pips: int):
        """
        Write the number of myth pips this spell costs

        Args:
            myth_pips: The myth pip cost to write
        """
        await self.write_value_to_member("m_mythPips", myth_pips, Primitive.uint8)

    async def storm_pips(self) -> int:
        """
        The number of storm pips this spell costs
        """
        return await self.read_value_from_member("m_stormPips", Primitive.uint8)

    async def write_storm_pips(self, storm_pips: int):
        """
        Write the number of storm pips this spell costs

        Args:
            storm_pips: The storm pip cost to write
        """
        await self.write_value_to_member("m_stormPips", storm_pips, Primitive.uint8)

    async def shadow_pips(self) -> int:
        """
        The number of shadow pips this spell costs
        """
        return await self.read_value_from_member("m_shadowPips", Primitive.uint8)

    async def write_shadow_pips(self, shadow_pips: int):
        """
        Write the number of shadow pips this spell costs

        Args:
            shadow_pips: The shadow pip cost to write
        """
        await self.write_value_to_member("m_shadowPips", shadow_pips, Primitive.uint8)

    async def is_xpip_spell(self) -> bool:
        """
        If this spell is a x pip cost spell
        """
        return await self.read_value_from_member("m_xPipSpell", Primitive.bool)

    async def write_is_xpip_spell(self, is_xpip: bool):
        """
        Write if this spell is a x pip cost spell

        Args:
            shadow_pips: write if it is a x pip cost spell; True for it is.
        """
        await self.write_value_to_member("m_xPipSpell", is_xpip, Primitive.bool)

class DynamicSpellRank(DynamicMemoryObject, SpellRank):
    pass