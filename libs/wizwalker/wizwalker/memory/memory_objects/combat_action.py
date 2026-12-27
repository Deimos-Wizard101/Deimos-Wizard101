from typing import Optional

from wizwalker.memory.memory_object import Primitive, MemoryObject, DynamicMemoryObject, Primitive
from .spell import DynamicSpell


# TODO: document
class CombatAction(MemoryObject):
    WIZ_TYPE = "CombatAction"
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def spell_caster(self) -> int:
        return await self.read_value_from_member("m_spellCaster", Primitive.int32)

    async def write_spell_caster(self, spell_caster: int):
        await self.write_value_to_member("m_spellCaster", spell_caster, Primitive.int32)

    async def spell(self) -> Optional[DynamicSpell]:
        addr = await self.read_value_from_member("m_spell", Primitive.int64)

        if addr == 0:
            return None

        return DynamicSpell(self.hook_handler, addr)

    async def spell_hits(self) -> int:
        return await self.read_value_from_member("m_spellHits", Primitive.char)

    async def write_spell_hits(self, spell_hits: int):
        await self.write_value_to_member("m_spellHits", spell_hits, Primitive.char)

    async def interrupt(self) -> bool:
        return await self.read_value_from_member("m_interrupt", Primitive.bool)

    async def write_interrupt(self, interrupt: bool):
        await self.write_value_to_member("m_interrupt", interrupt, Primitive.bool)

    async def sigil_spell(self) -> bool:
        return await self.read_value_from_member("m_sigilSpell", Primitive.bool)

    async def write_sigil_spell(self, sigil_spell: bool):
        await self.write_value_to_member("m_sigilSpell", sigil_spell, Primitive.bool)

    async def show_cast(self) -> bool:
        return await self.read_value_from_member("m_showCast", Primitive.bool)

    async def write_show_cast(self, show_cast: bool):
        await self.write_value_to_member("m_showCast", show_cast, Primitive.bool)

    async def critical_hit_roll(self) -> int:
        return await self.read_value_from_member("m_criticalHitRoll", Primitive.uint8)

    async def write_critical_hit_roll(self, critical_hit_roll: int):
        await self.write_value_to_member("m_criticalHitRoll", critical_hit_roll, Primitive.uint8)

    async def stun_resist_roll(self) -> int:
        return await self.read_value_from_member("m_stunResistRoll", Primitive.uint8)

    async def write_stun_resist_roll(self, stun_resist_roll: int):
        await self.write_value_to_member("m_stunResistRoll", stun_resist_roll, Primitive.uint8)

    async def blocks_calculated(self) -> bool:
        return await self.read_value_from_member("m_blocksCalculated", Primitive.bool)

    async def write_blocks_calculated(self, blocks_calculated: bool):
        await self.write_value_to_member("m_blocksCalculated", blocks_calculated, Primitive.bool)

    async def serialized_blocks(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_serializedBlocks"))

    async def write_serialized_blocks(self, serialized_blocks: str):
        await self.write_string_to_offset(self._member_offset("m_serializedBlocks"), serialized_blocks)
    
    async def effect_chosen(self) -> int:
        return await self.read_value_from_member("m_effectChosen", Primitive.uint32)

    async def write_effect_chosen(self, effect_chosen: int):
        await self.write_value_to_member("m_effectChosen", effect_chosen, Primitive.uint32)

    async def string_key_message(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_stringKeyMessage"))

    async def write_string_key_message(self, string_key_message: str):
        await self.write_string_to_offset(self._member_offset("m_stringKeyMessage"), string_key_message)

    async def sound_file_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_soundFileName"))

    async def write_sound_file_name(self, sound_file_name: str):
        await self.write_string_to_offset(self._member_offset("m_soundFileName"), sound_file_name)

    async def duration_modifier(self) -> float:
        return await self.read_value_from_member("m_durationModifier", Primitive.float32)

    async def write_duration_modifier(self, duration_modifier: float):
        await self.write_value_to_member("m_durationModifier", duration_modifier, Primitive.float32)

    async def serialized_targets_affected(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_serializedTargetsAffected"))

    async def write_serialized_targets_affected(self, serialized_targets_affected: str):
        await self.write_string_to_offset(self._member_offset("m_serializedTargetsAffected"), serialized_targets_affected)

    async def target_subcircle_list(self) -> int:
        return await self.read_value_from_member("m_targetSubcircleList", Primitive.int32)

    async def write_target_subcircle_list(self, target_subcircle_list: int):
        await self.write_value_to_member("m_targetSubcircleList", target_subcircle_list, Primitive.int32)

    async def pip_conversion_roll(self) -> int:
        return await self.read_value_from_member("m_pipConversionRoll", Primitive.int32)

    async def write_pip_conversion_roll(self, pip_conversion_roll: int):
        await self.write_value_to_member("m_pipConversionRoll", pip_conversion_roll, Primitive.int32)

    async def random_spell_effect_per_target_rolls(self) -> int:
        return await self.read_value_from_member("m_randomSpellEffectPerTargetRolls", Primitive.int32)

    async def write_random_spell_effect_per_target_rolls(self, random_spell_effect_per_target_rolls: int):
        await self.write_value_to_member("m_randomSpellEffectPerTargetRolls", random_spell_effect_per_target_rolls, Primitive.int32)

    async def handled_random_spell_per_target(self) -> bool:
        return await self.read_value_from_member("m_handledRandomSpellPerTarget", Primitive.bool)

    async def write_handled_random_spell_per_target(self, handled_random_spell_per_target: bool):
        await self.write_value_to_member("m_handledRandomSpellPerTarget", handled_random_spell_per_target, Primitive.bool)

    async def confused_target(self) -> bool:
        return await self.read_value_from_member("m_confusedTarget", Primitive.bool)

    async def write_confused_target(self, confused_target: bool):
        await self.write_value_to_member("m_confusedTarget", confused_target, Primitive.bool)

    async def force_spell(self) -> bool:
        return await self.read_value_from_member("m_forceSpell", Primitive.bool)

    async def write_force_spell(self, force_spell: bool):
        await self.write_value_to_member("m_forceSpell", force_spell, Primitive.bool)

    async def after_died(self) -> bool:
        return await self.read_value_from_member("m_afterDied", Primitive.bool)

    async def write_after_died(self, after_died: bool):
        await self.write_value_to_member("m_afterDied", after_died, Primitive.bool)

    async def delayed(self) -> bool:
        return await self.read_value_from_member("m_delayed", Primitive.bool)

    async def write_delayed(self, delayed: bool):
        await self.write_value_to_member("m_delayed", delayed, Primitive.bool)

    async def delayed_enchanted(self) -> bool:
        return await self.read_value_from_member("m_delayedEnchanted", Primitive.bool)

    async def write_delayed_enchanted(self, delayed_enchanted: bool):
        await self.write_value_to_member("m_delayedEnchanted", delayed_enchanted, Primitive.bool)

    async def pet_cast(self) -> bool:
        return await self.read_value_from_member("m_petCast", Primitive.bool)

    async def write_pet_cast(self, pet_cast: bool):
        await self.write_value_to_member("m_petCast", pet_cast, Primitive.bool)

    async def pet_casted(self) -> bool:
        return await self.read_value_from_member("m_petCasted", Primitive.bool)

    async def write_pet_casted(self, pet_casted: bool):
        await self.write_value_to_member("m_petCasted", pet_casted, Primitive.bool)

    async def pet_cast_target(self) -> int:
        return await self.read_value_from_member("m_petCastTarget", Primitive.int32)

    async def write_pet_cast_target(self, pet_cast_target: int):
        await self.write_value_to_member("m_petCastTarget", pet_cast_target, Primitive.int32)
        
    # async def x_pip_cost(self) -> class TargetCritHit:
    #     return await self.read_value_from_offset(356, Primitive.uint8)

    # async def crit_hit_list(self) -> class TargetCritHit:
    #     return await self.read_value_from_offset(376, "class TargetCritHit")


class DynamicCombatAction(DynamicMemoryObject, CombatAction):
    pass
