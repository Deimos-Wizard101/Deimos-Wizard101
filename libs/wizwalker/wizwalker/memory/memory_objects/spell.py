import warnings
from dataclasses import dataclass
from typing import List, Optional

from wizwalker.memory.memory_object import Primitive, DynamicMemoryObject, PropertyClass
from .enums import DelayOrder, FusionState
from .spell_template import DynamicSpellTemplate
from .spell_effect import (
    DynamicSpellEffect,
    get_spell_effects
)
from .spell_rank import DynamicSpellRank


@dataclass
class RankStruct:
    regular_rank: int
    shadow_rank: int


class Spell(PropertyClass):
    WIZ_TYPE = "Spell"
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def template_id(self) -> int:
        return await self.read_value_from_member("m_templateID", Primitive.uint32)

    async def write_template_id(self, template_id: int):
        await self.write_value_to_member("m_templateID", template_id, Primitive.uint32)

    # note: not defined
    async def spell_template(self) -> Optional[DynamicSpellTemplate]:
        addr = await self.read_value_from_offset(120, Primitive.int64)

        if addr == 0:
            return None

        return DynamicSpellTemplate(self.hook_handler, addr)

    # write spell_template

    async def enchantment(self) -> int:
        return await self.read_value_from_member("m_enchantment", Primitive.uint32)

    async def write_enchantment(self, enchantment: int):
        await self.write_value_to_member("m_enchantment", enchantment, Primitive.uint32)

    # TODO: depreciate this method because it doesnt work
    # note: this struct is just within the Spell class; wild
    async def rank(self) -> RankStruct:
        warnings.warn("Spell.rank is garbage; use spell.pip_cost", DeprecationWarning)
        # further note: check RankStruct class for the 72 and 73 offsets
        regular_rank = await self.read_value_from_offset(176 + 72, Primitive.uint8)
        shadow_rank = await self.read_value_from_offset(176 + 73, Primitive.uint8)
        return RankStruct(regular_rank, shadow_rank)

    async def write_rank(self, rank: RankStruct):
        warnings.warn("Spell.rank is garbage; use spell.pip_cost", DeprecationWarning)
        # see above for offset info
        await self.write_value_to_offset(176 + 72, rank.regular_rank, Primitive.uint8)
        await self.write_value_to_offset(176 + 73, rank.shadow_rank, Primitive.uint8)

    async def pip_cost(self) -> DynamicSpellRank | None:
        addr = await self.read_value_from_member("m_pipCost", Primitive.int64)
        if addr == 0:
            return None

        return DynamicSpellRank(self.hook_handler, addr)

    async def regular_adjust(self) -> int:
        return await self.read_value_from_member("m_regularAdjust", Primitive.int32)

    async def write_regular_adjust(self, regular_adjust: int):
        await self.write_value_to_member("m_regularAdjust", regular_adjust, Primitive.int32)

    # TODO: Figure out what this offset is, as it does not exist in the type dump - slack
    # async def shadow_adjust(self) -> int:
    #     return await self.read_value_from_member("m_roundAddedTC", Primitive.int32)

    # async def write_shadow_adjust(self, shadow_adjust: int):
    #     await self.write_value_to_member("m_roundAddedTC", shadow_adjust, Primitive.int32)

    async def magic_school_id(self) -> int:
        return await self.read_value_from_member("m_magicSchoolID", Primitive.uint32)

    async def write_magic_school_id(self, magic_school_id: int):
        await self.write_value_to_member("m_magicSchoolID", magic_school_id, Primitive.uint32)

    async def accuracy(self) -> int:
        return await self.read_value_from_member("m_accuracy", Primitive.uint8)

    async def write_accuracy(self, accuracy: int):
        await self.write_value_to_member("m_accuracy", accuracy, Primitive.uint8)

    async def spell_effects(self) -> List[DynamicSpellEffect]:
        return await get_spell_effects(self, 88)

    async def treasure_card(self) -> bool:
        return await self.read_value_from_member("m_treasureCard", Primitive.bool)

    async def write_treasure_card(self, treasure_card: bool):
        await self.write_value_to_member("m_treasureCard", treasure_card, Primitive.bool)

    async def battle_card(self) -> bool:
        return await self.read_value_from_member("m_battleCard", Primitive.bool)

    async def write_battle_card(self, battle_card: bool):
        await self.write_value_to_member("m_battleCard", battle_card, Primitive.bool)

    async def item_card(self) -> bool:
        return await self.read_value_from_member("m_itemCard", Primitive.bool)

    async def write_item_card(self, item_card: bool):
        await self.write_value_to_member("m_itemCard", item_card, Primitive.bool)

    async def side_board(self) -> bool:
        return await self.read_value_from_member("m_sideBoard", Primitive.bool)

    async def write_side_board(self, side_board: bool):
        await self.write_value_to_member("m_sideBoard", side_board, Primitive.bool)

    async def spell_id(self) -> int:
        return await self.read_value_from_member("m_spellID", Primitive.uint32)

    async def write_spell_id(self, spell_id: int):
        await self.write_value_to_member("m_spellID", spell_id, Primitive.uint32)

    async def leaves_play_when_cast_override(self) -> bool:
        return await self.read_value_from_member("m_leavesPlayWhenCastOverride", Primitive.bool)

    async def write_leaves_play_when_cast_override(self, leaves_play_when_cast_override: bool):
        await self.write_value_to_member("m_leavesPlayWhenCastOverride", leaves_play_when_cast_override, Primitive.bool)

    async def cloaked(self) -> bool:
        return await self.read_value_from_member("m_cloaked", Primitive.bool)

    async def write_cloaked(self, cloaked: bool):
        await self.write_value_to_member("m_cloaked", cloaked, Primitive.bool)

    async def enchantment_spell_is_item_card(self) -> bool:
        return await self.read_value_from_member("m_enchantmentSpellIsItemCard", Primitive.bool)

    async def write_enchantment_spell_is_item_card(self, enchantment_spell_is_item_card: bool):
        await self.write_value_to_member("m_enchantmentSpellIsItemCard", enchantment_spell_is_item_card, Primitive.bool)

    async def premutation_spell_id(self) -> int:
        return await self.read_value_from_member("m_premutationSpellID", Primitive.uint32)

    async def write_premutation_spell_id(self, premutation_spell_id: int):
        await self.write_value_to_member("m_premutationSpellID", premutation_spell_id, Primitive.uint32)

    async def enchanted_this_combat(self) -> bool:
        return await self.read_value_from_member("m_enchantedThisCombat", Primitive.bool)

    async def write_enchanted_this_combat(self, enchanted_this_combat: bool):
        await self.write_value_to_member("m_enchantedThisCombat", enchanted_this_combat, Primitive.bool)

    # async def param_overrides(self) -> class SharedPointer<class SpellEffectParamOverride>:
    #     return await self.read_value_from_member("m_paramOverrides", "class SharedPointer<class SpellEffectParamOverride>")

    # async def sub_effect_meta(self) -> class SharedPointer<class SpellSubEffectMetadata>:
    #     return await self.read_value_from_member("m_subEffectMeta", "class SharedPointer<class SpellSubEffectMetadata>")

    async def delay_enchantment(self) -> bool:
        return await self.read_value_from_member("m_delayEnchantment", Primitive.bool)

    async def write_delay_enchantment(self, delay_enchantment: bool):
        await self.write_value_to_member("m_delayEnchantment", delay_enchantment, Primitive.bool)

    async def pve(self) -> bool:
        return await self.read_value_from_member("m_PvE", Primitive.bool)

    async def write_pve(self, pve: bool):
        await self.write_value_to_member("m_PvE", pve, Primitive.bool)

    async def delay_enchantment_order(self) -> DelayOrder:
        return await self.read_enum(72, DelayOrder)

    async def write_delay_enchantment_order(self, delay_enchantment_order: DelayOrder):
        await self.write_enum(72, delay_enchantment_order)

    async def round_added_tc(self) -> int:
        return await self.read_value_from_member("m_roundAddedTC", Primitive.int32)

    async def write_round_added_tc(self, round_added_t_c: int):
        await self.write_value_to_member("m_roundAddedTC", round_added_t_c, Primitive.int32)

    async def secondary_school_id(self) -> int:
        return await self.read_value_from_member("m_secondarySchoolID", Primitive.uint32)

    async def write_secondary_school_id(self, secondary_school_id: int):
        await self.write_value_to_member("m_secondarySchoolID", secondary_school_id, Primitive.uint32)

    async def fusion_state(self) -> FusionState:
        return await self.read_enum(308, FusionState)

    async def write_fusion_state(self, fusion_state: FusionState):
        await self.write_enum(308, fusion_state)


class GraphicalSpell(Spell):
    async def read_base_address(self) -> int:
        raise NotImplementedError()


class DynamicSpell(DynamicMemoryObject, Spell):
    pass


class DynamicGraphicalSpell(DynamicMemoryObject, GraphicalSpell):
    pass


class Hand(PropertyClass):
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def spell_list(self) -> List[DynamicSpell]:
        spells = []
        for addr in await self.read_shared_linked_list(72):
            spells.append(DynamicSpell(self.hook_handler, addr))

        return spells


class DynamicHand(DynamicMemoryObject, Hand):
    pass
