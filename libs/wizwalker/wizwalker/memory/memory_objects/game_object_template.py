from typing import List

from wizwalker.memory.memory_object import Primitive
from .enums import ObjectType
from .core_template import CoreTemplate


class WizGameObjectTemplate(CoreTemplate):
    WIZ_TYPE = "WizGameObjectTemplate"
    async def object_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_objectName"))

    async def write_object_name(self, object_name: str):
        await self.write_string_to_offset(self._member_offset("m_objectName"), object_name)

    async def template_id(self) -> int:
        return await self.read_value_from_member("m_templateID", Primitive.uint32)

    async def write_template_id(self, template_id: int):
        await self.write_value_to_member("m_templateID", template_id, Primitive.uint32)

    async def visual_id(self) -> int:
        return await self.read_value_from_member("m_visualID", Primitive.uint32)

    async def write_visual_id(self, visual_id: int):
        await self.write_value_to_member("m_visualID", visual_id, Primitive.uint32)

    async def adjective_list(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_adjectiveList"))

    async def write_adjective_list(self, adjective_list: str):
        await self.write_string_to_offset(self._member_offset("m_adjectiveList"), adjective_list)

    async def exempt_from_aoi(self) -> bool:
        return await self.read_value_from_member("m_exemptFromAOI", Primitive.bool)

    async def write_exempt_from_aoi(self, exempt_from_aoi: bool):
        await self.write_value_to_member("m_exemptFromAOI", exempt_from_aoi, Primitive.bool)

    async def display_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_displayName"))

    async def write_display_name(self, display_name: str):
        await self.write_string_to_offset(self._member_offset("m_displayName"), display_name)

    async def description(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_description"))

    async def write_description(self, description: str):
        await self.write_string_to_offset(self._member_offset("m_description"), description)

    async def object_type(self) -> ObjectType:
        return await self.read_enum(200, ObjectType)

    async def icon(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_sIcon"))

    async def write_icon(self, icon: str):
        await self.write_string_to_offset(self._member_offset("m_sIcon"), icon)

    async def object_property_hashset(self) -> list[int]:
        """
        Not defined in type dumps. Used to filter items to calculate a proper count in backpack
        """
        return await self.read_hashset_basic(264, Primitive.uint32)

    async def loot_table(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_lootTable"))

    async def write_loot_table(self, loot_table: str):
        await self.write_string_to_offset(self._member_offset("m_lootTable"), loot_table)

    async def death_particles(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_deathParticles"))

    async def write_death_particles(self, death_particles: str):
        await self.write_string_to_offset(self._member_offset("m_deathParticles"), death_particles)

    async def death_sound(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_deathSound"))

    async def write_death_sound(self, death_sound: str):
        await self.write_string_to_offset(self._member_offset("m_deathSound"), death_sound)

    async def hit_sound(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_hitSound"))

    async def write_hit_sound(self, hit_sound: str):
        await self.write_string_to_offset(self._member_offset("m_hitSound"), hit_sound)

    async def cast_sound(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_castSound"))

    async def write_cast_sound(self, cast_sound: str):
        await self.write_string_to_offset(self._member_offset("m_castSound"), cast_sound)

    async def aggro_sound(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_aggroSound"))

    async def write_aggro_sound(self, aggro_sound: str):
        await self.write_string_to_offset(self._member_offset("m_aggroSound"), aggro_sound)

    async def primary_school_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_primarySchoolName"))

    async def write_primary_school_name(self, primary_school_name: str):
        await self.write_string_to_offset(self._member_offset("m_primarySchoolName"), primary_school_name)

    async def location_preference(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_locationPreference"))

    async def write_location_preference(self, location_preference: str):
        await self.write_string_to_offset(self._member_offset("m_locationPreference"), location_preference)

    # async def leash_offset_override(self) -> class SharedPointer<class LeashOffsetOverride>:
    #     return await self.read_value_from_offset(528, "class SharedPointer<class LeashOffsetOverride>")


class DynamicWizGameObjectTemplate(WizGameObjectTemplate):
    pass
