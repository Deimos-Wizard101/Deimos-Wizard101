from typing import List, Optional

from wizwalker.memory.memory_object import Primitive, DynamicMemoryObject, PropertyClass
from .enums import DelayOrder, SpellSourceType

from .spell_effect import DynamicSpellEffect, get_spell_effects
from .spell_rank import DynamicSpellRank
from .core_template import CoreTemplate


class SpellTemplate(CoreTemplate):
    WIZ_TYPE = "SpellTemplate"
    async def name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_name"))

    async def write_name(self, name: str):
        await self.write_string_to_offset(self._member_offset("m_name"), name)

    async def description(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_description"))

    async def write_description(self, description: str):
        await self.write_string_to_offset(self._member_offset("m_description"), description)

    async def advanced_description(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_advancedDescription"))

    async def write_advanced_description(self, advanced_description: str):
        await self.write_string_to_offset(self._member_offset("m_advancedDescription"), advanced_description)

    async def display_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_displayName"))

    async def write_display_name(self, display_name: str):
        await self.write_string_to_offset(self._member_offset("m_displayName"), display_name)

    async def spell_base(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_spellBase"))

    async def write_spell_base(self, spell_base: str):
        await self.write_string_to_offset(self._member_offset("m_spellBase"), spell_base)

    async def effects(self) -> List[DynamicSpellEffect]:
        return await get_spell_effects(self, 280)

    async def magic_school_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_sMagicSchoolName"))

    async def write_magic_school_name(self, magic_school_name: str):
        await self.write_string_to_offset(self._member_offset("m_sMagicSchoolName"), magic_school_name)

    async def type_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_sTypeName"))

    async def write_type_name(self, type_name: str):
        await self.write_string_to_offset(self._member_offset("m_sTypeName"), type_name)

    async def training_cost(self) -> int:
        return await self.read_value_from_member("m_trainingCost", Primitive.int32)

    async def write_training_cost(self, training_cost: int):
        await self.write_value_to_member("m_trainingCost", training_cost, Primitive.int32)

    async def accuracy(self) -> int:
        return await self.read_value_from_member("m_accuracy", Primitive.int32)

    async def write_accuracy(self, accuracy: int):
        await self.write_value_to_member("m_accuracy", accuracy, Primitive.int32)

    async def base_cost(self) -> int:
        return await self.read_value_from_member("m_baseCost", Primitive.int32)

    async def write_base_cost(self, base_cost: int):
        await self.write_value_to_member("m_baseCost", base_cost, Primitive.int32)

    async def credits_cost(self) -> int:
        return await self.read_value_from_member("m_creditsCost", Primitive.int32)

    async def write_credits_cost(self, credits_cost: int):
        await self.write_value_to_member("m_creditsCost", credits_cost, Primitive.int32)

    async def pvp_currency_cost(self) -> int:
        return await self.read_value_from_member("m_pvpCurrencyCost", Primitive.int32)

    async def write_pvp_currency_cost(self, cost: int):
        await self.write_value_to_member("m_pvpCurrencyCost", cost, Primitive.int32)

    async def pvp_tourney_currency_cost(self) -> int:
        return await self.read_value_from_member("m_pvpCurrencyCost", Primitive.int32)

    async def write_pvp_tourney_currency_cost(self, cost: int):
        await self.write_value_to_member("m_pvpCurrencyCost", cost, Primitive.int32)

    async def booster_pack_icon(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_boosterPackIcon"))

    async def write_booster_pack_icon(self, booster_pack_icon: str):
        await self.write_string_to_offset(self._member_offset("m_boosterPackIcon"), booster_pack_icon)

    async def valid_target_spells(self) -> int:
        return await self.read_value_from_member("m_validTargetSpells", Primitive.uint32)

    async def write_valid_target_spells(self, valid_target_spells: int):
        await self.write_value_to_member("m_validTargetSpells", valid_target_spells, Primitive.uint32)

    async def pvp(self) -> bool:
        return await self.read_value_from_member("m_PvP", Primitive.bool)

    async def write_pvp(self, pvp: bool):
        await self.write_value_to_member("m_PvP", pvp, Primitive.bool)

    async def pve(self) -> bool:
        return await self.read_value_from_member("m_PvE", Primitive.bool)

    async def write_pve(self, pve: bool):
        await self.write_value_to_member("m_PvE", pve, Primitive.bool)

    async def no_pvp_enchant(self) -> bool:
        return await self.read_value_from_member("m_noPvPEnchant", Primitive.bool)

    async def write_no_pvp_enchant(self, no_pvp_enchant: bool):
        await self.write_value_to_member("m_noPvPEnchant", no_pvp_enchant, Primitive.bool)

    async def no_pve_enchant(self) -> bool:
        return await self.read_value_from_member("m_noPvEEnchant", Primitive.bool)

    async def write_no_pve_enchant(self, no_pve_enchant: bool):
        await self.write_value_to_member("m_noPvEEnchant", no_pve_enchant, Primitive.bool)

    async def battlegrounds_only(self) -> bool:
        return await self.read_value_from_member("m_battlegroundsOnly", Primitive.bool)

    async def write_battlegrounds_only(self, battlegrounds_only: bool):
        await self.write_value_to_member("m_battlegroundsOnly", battlegrounds_only, Primitive.bool)

    async def treasure(self) -> bool:
        return await self.read_value_from_member("m_Treasure", Primitive.bool)

    async def write_treasure(self, treasure: bool):
        await self.write_value_to_member("m_Treasure", treasure, Primitive.bool)

    async def no_discard(self) -> bool:
        return await self.read_value_from_member("m_noDiscard", Primitive.bool)

    async def write_no_discard(self, no_discard: bool):
        await self.write_value_to_member("m_noDiscard", no_discard, Primitive.bool)

    async def leaves_play_when_cast(self) -> bool:
        return await self.read_value_from_member("m_leavesPlayWhenCast", Primitive.bool)

    async def write_leaves_play_when_cast(self, leaves_play_when_cast: bool):
        await self.write_value_to_member("m_leavesPlayWhenCast", leaves_play_when_cast, Primitive.bool)

    async def image_index(self) -> int:
        return await self.read_value_from_member("m_imageIndex", Primitive.int32)

    async def write_image_index(self, image_index: int):
        await self.write_value_to_member("m_imageIndex", image_index, Primitive.int32)

    async def image_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_imageName"))

    async def write_image_name(self, image_name: str):
        await self.write_string_to_offset(self._member_offset("m_imageName"), image_name)

    async def cloaked(self) -> bool:
        return await self.read_value_from_member("m_cloaked", Primitive.bool)

    async def write_cloaked(self, cloaked: bool):
        await self.write_value_to_member("m_cloaked", cloaked, Primitive.bool)

    async def caster_invisible(self) -> bool:
        return await self.read_value_from_member("m_casterInvisible", Primitive.bool)

    async def write_caster_invisible(self, caster_invisible: bool):
        await self.write_value_to_member("m_casterInvisible", caster_invisible, Primitive.bool)

    async def adjectives(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_adjectives"))

    async def write_adjectives(self, adjectives: str):
        await self.write_string_to_offset(self._member_offset("m_adjectives"), adjectives)

    async def spell_source_type(self) -> SpellSourceType:
        return await self.read_enum(528, SpellSourceType)

    async def write_spell_source_type(self, spell_source_type: SpellSourceType):
        await self.write_enum(528, spell_source_type)

    async def cloaked_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_cloakedName"))

    async def write_cloaked_name(self, cloaked_name: str):
        await self.write_string_to_offset(self._member_offset("m_cloakedName"), cloaked_name)

    # async def purchase_requirements(self) -> class RequirementList*:
    #     return await self.read_value_from_member("m_purchaseRequirements", "class RequirementList*")

    async def description_trainer(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_descriptionTrainer"))

    async def write_description_trainer(self, description_trainer: str):
        await self.write_string_to_offset(self._member_offset("m_descriptionTrainer"), description_trainer)

    async def description_combat_hud(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_descriptionCombatHUD"))

    async def write_description_combat_hud(self, description_combat_hud: str):
        await self.write_string_to_offset(self._member_offset("m_descriptionCombatHUD"), description_combat_hud)

    async def display_index(self) -> int:
        return await self.read_value_from_member("m_displayIndex", Primitive.int32)

    async def write_display_index(self, display_index: int):
        await self.write_value_to_member("m_displayIndex", display_index, Primitive.int32)

    async def hidden_from_effects_window(self) -> bool:
        return await self.read_value_from_member("m_hiddenFromEffectsWindow", Primitive.bool)

    async def write_hidden_from_effects_window(self, hidden_from_effects_window: bool):
        await self.write_value_to_member("m_hiddenFromEffectsWindow", hidden_from_effects_window, Primitive.bool)

    async def ignore_charms(self) -> bool:
        return await self.read_value_from_member("m_ignoreCharms", Primitive.bool)

    async def write_ignore_charms(self, ignore_charms: bool):
        await self.write_value_to_member("m_ignoreCharms", ignore_charms, Primitive.bool)

    async def always_fizzle(self) -> bool:
        return await self.read_value_from_member("m_alwaysFizzle", Primitive.bool)

    async def write_always_fizzle(self, always_fizzle: bool):
        await self.write_value_to_member("m_alwaysFizzle", always_fizzle, Primitive.bool)

    async def spell_category(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_spellCategory"))

    async def write_spell_category(self, spell_category: str):
        await self.write_string_to_offset(self._member_offset("m_spellCategory"), spell_category)

    async def show_polymorphed_name(self) -> bool:
        return await self.read_value_from_member("m_showPolymorphedName", Primitive.bool)

    async def write_show_polymorphed_name(self, show_polymorphed_name: bool):
        await self.write_value_to_member("m_showPolymorphedName", show_polymorphed_name, Primitive.bool)

    async def skip_truncation(self) -> bool:
        return await self.read_value_from_member("m_skipTruncation", Primitive.bool)

    async def write_skip_truncation(self, skip_truncation: bool):
        await self.write_value_to_member("m_skipTruncation", skip_truncation, Primitive.bool)

    async def max_copies(self) -> int:
        return await self.read_value_from_member("m_maxCopies", Primitive.uint32)

    async def write_max_copies(self, max_copies: int):
        await self.write_value_to_member("m_maxCopies", max_copies, Primitive.uint32)

    async def level_restriction(self) -> int:
        return await self.read_value_from_member("m_levelRestriction", Primitive.int32)

    async def write_level_restriction(self, level_restriction: int):
        await self.write_value_to_member("m_levelRestriction", level_restriction, Primitive.int32)

    async def delay_enchantment(self) -> bool:
        return await self.read_value_from_member("m_delayEnchantment", Primitive.bool)

    async def write_delay_enchantment(self, delay_enchantment: bool):
        await self.write_value_to_member("m_delayEnchantment", delay_enchantment, Primitive.bool)

    async def delay_enchantment_order(self) -> DelayOrder:
        return await self.read_enum(736, DelayOrder)

    async def write_delay_enchantment_order(self, delay_enchantment_order: DelayOrder):
        await self.write_enum(736, delay_enchantment_order)

    async def previous_spell_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_previousSpellName"))

    async def write_previous_spell_name(self, previous_spell_name: str):
        await self.write_string_to_offset(self._member_offset("m_previousSpellName"), previous_spell_name)

    async def card_front(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_cardFront"))

    async def write_card_front(self, card_front: str):
        await self.write_string_to_offset(self._member_offset("m_cardFront"), card_front)

    async def use_gloss(self) -> bool:
        return await self.read_value_from_member("m_useGloss", Primitive.bool)

    async def write_use_gloss(self, use_gloss: bool):
        await self.write_value_to_member("m_useGloss", use_gloss, Primitive.bool)

    async def ignore_dispel(self) -> bool:
        return await self.read_value_from_member("m_ignoreDispel", Primitive.bool)

    async def write_ignore_dispel(self, ignore_dispel: bool):
        await self.write_value_to_member("m_ignoreDispel", ignore_dispel, Primitive.bool)

    async def backrow_friendly(self) -> bool:
        return await self.read_value_from_member("m_backRowFriendly", Primitive.bool)

    async def write_backrow_friendly(self, backrow_friendly: bool):
        await self.write_value_to_member("m_backRowFriendly", backrow_friendly, Primitive.bool)

    async def spell_rank(self) -> Optional[DynamicSpellRank]:
        addr = await self.read_value_from_member("m_spellRank", Primitive.int64)
        if addr == 0:
            return None

        return DynamicSpellRank(self.hook_handler, addr)

    async def secondary_school_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_secondarySchoolName"))

    async def write_secondary_school_name(self, secondary_school_name: str):
        await self.write_string_to_offset(self._member_offset("m_secondarySchoolName"), secondary_school_name)

    async def spell_fusion(self) -> int:
        return await self.read_value_from_member("m_spellFusion", Primitive.uint32)

    async def write_spell_fusion(self, spell_fusion: int):
        await self.write_value_to_member("m_spellFusion", spell_fusion, Primitive.uint32)

    async def required_school_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_requiredSchoolName"))

    async def write_required_school_name(self, required_school_name: str):
        await self.write_string_to_offset(self._member_offset("m_requiredSchoolName"), required_school_name)

class DynamicSpellTemplate(SpellTemplate):
    pass
