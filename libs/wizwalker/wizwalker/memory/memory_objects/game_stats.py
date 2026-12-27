from typing import List

from wizwalker.memory.memory_object import Primitive, DynamicMemoryObject, PropertyClass


class GameStats(PropertyClass):
    WIZ_TYPE = "WizGameStats"
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def max_hitpoints(self) -> int:
        """
        Client's max hitpoints; base + bonus
        """
        base = await self.base_hitpoints()
        bonus = await self.bonus_hitpoints()
        return base + bonus

    async def max_mana(self) -> int:
        """
        Clients's max mana; base + bonus
        """
        base = await self.base_mana()
        bonus = await self.bonus_mana()
        return base + bonus

    async def base_hitpoints(self) -> int:
        return await self.read_value_from_member("m_baseHitpoints", Primitive.int32)

    async def write_base_hitpoints(self, base_hitpoints: int):
        await self.write_value_to_member("m_baseHitpoints", base_hitpoints, Primitive.int32)

    async def base_mana(self) -> int:
        return await self.read_value_from_member("m_baseMana", Primitive.int32)

    async def write_base_mana(self, base_mana: int):
        await self.write_value_to_member("m_baseMana", base_mana, Primitive.int32)

    async def base_gold_pouch(self) -> int:
        return await self.read_value_from_member("m_baseGoldPouch", Primitive.int32)

    async def write_base_gold_pouch(self, base_gold_pouch: int):
        await self.write_value_to_member("m_baseGoldPouch", base_gold_pouch, Primitive.int32)

    async def base_event_currency1_pouch(self) -> int:
        return await self.read_value_from_member("m_baseEventCurrency1Pouch", Primitive.int32)

    async def write_base_event_currency1_pouch(self, base_event_currency1_pouch: int):
        await self.write_value_to_member("m_baseEventCurrency1Pouch", base_event_currency1_pouch, Primitive.int32)

    async def base_event_currency2_pouch(self) -> int:
        return await self.read_value_from_member("m_baseEventCurrency2Pouch", Primitive.int32)

    async def write_base_event_currency2_pouch(self, base_event_currency2_pouch: int):
        await self.write_value_to_member("m_baseEventCurrency2Pouch", base_event_currency2_pouch, Primitive.int32)

    async def base_pvp_currency_pouch(self) -> int:
        return await self.read_value_from_member("m_basePvPCurrencyPouch", Primitive.int32)

    async def write_base_pvp_currency_pouch(self, base_pvp_currency_pouch: int):
        await self.write_value_to_member("m_basePvPCurrencyPouch", base_pvp_currency_pouch, Primitive.int32)

    async def base_pvp_tourney_currency_pouch(self) -> int:
        return await self.read_value_from_member("m_basePvPTourneyCurrencyPouch", Primitive.int32)

    async def write_base_pvp_tourney_currency_pouch(self, base_pvp_tourney_currency_pouch: int):
        await self.write_value_to_member("m_basePvPTourneyCurrencyPouch", base_pvp_tourney_currency_pouch, Primitive.int32)
    
    async def energy_max(self) -> int:
        return await self.read_value_from_member("m_energyMax", Primitive.int32)

    async def write_energy_max(self, energy_max: int):
        await self.write_value_to_member("m_energyMax", energy_max, Primitive.int32)

    async def current_hitpoints(self) -> int:
        return await self.read_value_from_member("m_currentHitpoints", Primitive.int32)

    async def write_current_hitpoints(self, current_hitpoints: int):
        await self.write_value_to_member("m_currentHitpoints", current_hitpoints, Primitive.int32)

    async def current_gold(self) -> int:
        return await self.read_value_from_member("m_currentGold", Primitive.int32)

    async def write_current_gold(self, current_gold: int):
        await self.write_value_to_member("m_currentGold", current_gold, Primitive.int32)

    async def current_event_currency1(self) -> int:
        return await self.read_value_from_member("m_currentEventCurrency1", Primitive.int32)

    async def write_current_event_currency1(self, current_event_currency1: int):
        await self.write_value_to_member("m_currentEventCurrency1", current_event_currency1, Primitive.int32)

    async def current_event_currency2(self) -> int:
        return await self.read_value_from_member("m_currentEventCurrency2", Primitive.int32)

    async def write_current_event_currency2(self, current_event_currency2: int):
        await self.write_value_to_member("m_currentEventCurrency2", current_event_currency2, Primitive.int32)

    async def current_pvp_currency(self) -> int:
        return await self.read_value_from_member("m_currentPvPCurrency", Primitive.int32)

    async def write_current_pvp_currency(self, current_pvp_currency: int):
        await self.write_value_to_member("m_currentPvPCurrency", current_pvp_currency, Primitive.int32)

    async def current_pvp_tourney_currency(self) -> int:
        return await self.read_value_from_member("m_currentPvPTourneyCurrency", Primitive.int32)

    async def write_current_pvp_tourney_currency(self, current_pvp_currency: int):
        await self.write_value_to_member("m_currentPvPTourneyCurrency", current_pvp_currency, Primitive.int32)
    
    async def current_mana(self) -> int:
        return await self.read_value_from_member("m_currentMana", Primitive.int32)

    async def write_current_mana(self, current_mana: int):
        await self.write_value_to_member("m_currentMana", current_mana, Primitive.int32)

    async def current_arena_points(self) -> int:
        return await self.read_value_from_member("m_currentArenaPoints", Primitive.int32)

    async def write_current_arena_points(self, current_arena_points: int):
        await self.write_value_to_member("m_currentArenaPoints", current_arena_points, Primitive.int32)

    async def spell_charge_base(self) -> List[int]:
        return await self.read_dynamic_vector(144, Primitive.int32)

    # TODO: add write_dynamic_vector
    # async def write_spell_charge_base(self, spell_charge_base: int):
    #     await self.write_value_to_member("m_spellChargeBase", spell_charge_base, Primitive.int32)

    async def potion_max(self) -> float:
        return await self.read_value_from_member("m_potionMax", Primitive.float32)

    async def write_potion_max(self, potion_max: float):
        await self.write_value_to_member("m_potionMax", potion_max, Primitive.float32)

    async def potion_charge(self) -> float:
        return await self.read_value_from_member("m_potionCharge", Primitive.float32)

    async def write_potion_charge(self, potion_charge: float):
        await self.write_value_to_member("m_potionCharge", potion_charge, Primitive.float32)

    # async def arena_ladder(self) -> class SharedPointer<class Ladder>:
    #     return await self.read_value_from_member("m_pArenaLadder", "class SharedPointer<class Ladder>")

    # async def derby_ladder(self) -> class SharedPointer<class Ladder>:
    #     return await self.read_value_from_member("m_pDerbyLadder", "class SharedPointer<class Ladder>")

    # async def bracket_lader(self) -> class SharedPointer<class Ladder>:
    #     return await self.read_value_from_member("m_bracketLader", "class SharedPointer<class Ladder>")

    async def bonus_hitpoints(self) -> int:
        return await self.read_value_from_member("m_bonusHitpoints", Primitive.int32)

    async def write_bonus_hitpoints(self, bonus_hitpoints: int):
        await self.write_value_to_member("m_bonusHitpoints", bonus_hitpoints, Primitive.int32)

    async def bonus_mana(self) -> int:
        return await self.read_value_from_member("m_bonusMana", Primitive.int32)

    async def write_bonus_mana(self, bonus_mana: int):
        await self.write_value_to_member("m_bonusMana", bonus_mana, Primitive.int32)

    async def bonus_energy(self) -> int:
        return await self.read_value_from_member("m_bonusEnergy", Primitive.int32)

    async def write_bonus_energy(self, bonus_energy: int):
        await self.write_value_to_member("m_bonusEnergy", bonus_energy, Primitive.int32)

    async def critical_hit_percent_all(self) -> float:
        return await self.read_value_from_member("m_criticalHitPercentAll", Primitive.float32)

    async def write_critical_hit_percent_all(self, critical_hit_percent_all: float):
        await self.write_value_to_member("m_criticalHitPercentAll", critical_hit_percent_all, Primitive.float32)

    async def block_percent_all(self) -> float:
        return await self.read_value_from_member("m_blockPercentAll", Primitive.float32)

    async def write_block_percent_all(self, block_percent_all: float):
        await self.write_value_to_member("m_blockPercentAll", block_percent_all, Primitive.float32)

    async def critical_hit_rating_all(self) -> float:
        return await self.read_value_from_member("m_criticalHitRatingAll", Primitive.float32)

    async def write_critical_hit_rating_all(self, critical_hit_rating_all: float):
        await self.write_value_to_member("m_criticalHitRatingAll", critical_hit_rating_all, Primitive.float32)

    async def block_rating_all(self) -> float:
        return await self.read_value_from_member("m_blockRatingAll", Primitive.float32)

    async def write_block_rating_all(self, block_rating_all: float):
        await self.write_value_to_member("m_blockRatingAll", block_rating_all, Primitive.float32)

    async def reference_level(self) -> int:
        return await self.read_value_from_member("m_referenceLevel", Primitive.int32)

    async def write_reference_level(self, reference_level: int):
        await self.write_value_to_member("m_referenceLevel", reference_level, Primitive.int32)

    async def highest_character_level_on_account(self) -> int:
        return await self.read_value_from_member("m_highestCharacterLevelOnAccount", Primitive.int32)

    async def write_highest_character_level_on_account(self, highest_character_level_on_account: int):
        await self.write_value_to_member("m_highestCharacterLevelOnAccount", highest_character_level_on_account, Primitive.int32)

    async def pet_act_chance(self) -> int:
        return await self.read_value_from_member("m_petActChance", Primitive.int32)

    async def write_pet_act_chance(self, pet_act_chance: int):
        await self.write_value_to_member("m_petActChance", pet_act_chance, Primitive.int32)

    async def dmg_bonus_percent(self) -> List[float]:
        return await self.read_dynamic_vector(352, Primitive.float32)

    async def write_dmg_bonus_percent(self, dmg_bonus_percent: float):
        await self.write_value_to_member("m_dmgBonusPercent", dmg_bonus_percent, Primitive.float32)

    async def dmg_bonus_flat(self) -> List[float]:
        return await self.read_dynamic_vector(376, Primitive.float32)

    async def write_dmg_bonus_flat(self, dmg_bonus_flat: float):
        await self.write_value_to_member("m_dmgBonusFlat", dmg_bonus_flat, Primitive.float32)

    async def acc_bonus_percent(self) -> List[float]:
        return await self.read_dynamic_vector(400, Primitive.float32)

    async def write_acc_bonus_percent(self, acc_bonus_percent: float):
        await self.write_value_to_member("m_accBonusPercent", acc_bonus_percent, Primitive.float32)

    async def ap_bonus_percent(self) -> List[float]:
        return await self.read_dynamic_vector(424, Primitive.float32)

    async def write_ap_bonus_percent(self, ap_bonus_percent: float):
        await self.write_value_to_member("m_apBonusPercent", ap_bonus_percent, Primitive.float32)

    async def dmg_reduce_percent(self) -> List[float]:
        return await self.read_dynamic_vector(448, Primitive.float32)

    async def write_dmg_reduce_percent(self, dmg_reduce_percent: float):
        await self.write_value_to_member("m_dmgReducePercent", dmg_reduce_percent, Primitive.float32)

    async def dmg_reduce_flat(self) -> List[float]:
        return await self.read_dynamic_vector(472, Primitive.float32)

    async def write_dmg_reduce_flat(self, dmg_reduce_flat: float):
        await self.write_value_to_member("m_dmgReduceFlat", dmg_reduce_flat, Primitive.float32)

    async def acc_reduce_percent(self) -> List[float]:
        return await self.read_dynamic_vector(496, Primitive.float32)

    async def write_acc_reduce_percent(self, acc_reduce_percent: float):
        await self.write_value_to_member("m_accReducePercent", acc_reduce_percent, Primitive.float32)

    async def heal_bonus_percent(self) -> List[float]:
        return await self.read_dynamic_vector(520, Primitive.float32)

    async def write_heal_bonus_percent(self, heal_bonus_percent: float):
        await self.write_value_to_member("m_healBonusPercent", heal_bonus_percent, Primitive.float32)

    async def heal_inc_bonus_percent(self) -> List[float]:
        return await self.read_dynamic_vector(544, Primitive.float32)

    async def write_heal_inc_bonus_percent(self, heal_inc_bonus_percent: float):
        await self.write_value_to_member("m_healIncBonusPercent", heal_inc_bonus_percent, Primitive.float32)

    async def spell_charge_bonus(self) -> List[int]:
        return await self.read_dynamic_vector(592, Primitive.int32)

    async def write_spell_charge_bonus(self, spell_charge_bonus: int):
        await self.write_value_to_member("m_spellChargeBonus", spell_charge_bonus, Primitive.int32)

    async def dmg_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_dmgBonusPercentAll", Primitive.float32)

    async def write_dmg_bonus_percent_all(self, dmg_bonus_percent_all: float):
        await self.write_value_to_member("m_dmgBonusPercentAll", dmg_bonus_percent_all, Primitive.float32)

    async def dmg_bonus_flat_all(self) -> float:
        return await self.read_value_from_member("m_dmgBonusFlatAll", Primitive.float32)

    async def write_dmg_bonus_flat_all(self, dmg_bonus_flat_all: float):
        await self.write_value_to_member("m_dmgBonusFlatAll", dmg_bonus_flat_all, Primitive.float32)

    async def acc_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_accBonusPercentAll", Primitive.float32)

    async def write_acc_bonus_percent_all(self, acc_bonus_percent_all: float):
        await self.write_value_to_member("m_accBonusPercentAll", acc_bonus_percent_all, Primitive.float32)

    async def ap_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_apBonusPercentAll", Primitive.float32)

    async def write_ap_bonus_percent_all(self, ap_bonus_percent_all: float):
        await self.write_value_to_member("m_apBonusPercentAll", ap_bonus_percent_all, Primitive.float32)

    async def dmg_reduce_percent_all(self) -> float:
        return await self.read_value_from_member("m_dmgReducePercentAll", Primitive.float32)

    async def write_dmg_reduce_percent_all(self, dmg_reduce_percent_all: float):
        await self.write_value_to_member("m_dmgReducePercentAll", dmg_reduce_percent_all, Primitive.float32)

    async def dmg_reduce_flat_all(self) -> float:
        return await self.read_value_from_member("m_dmgReduceFlatAll", Primitive.float32)

    async def write_dmg_reduce_flat_all(self, dmg_reduce_flat_all: float):
        await self.write_value_to_member("m_dmgReduceFlatAll", dmg_reduce_flat_all, Primitive.float32)

    async def acc_reduce_percent_all(self) -> float:
        return await self.read_value_from_member("m_accReducePercentAll", Primitive.float32)

    async def write_acc_reduce_percent_all(self, acc_reduce_percent_all: float):
        await self.write_value_to_member("m_accReducePercentAll", acc_reduce_percent_all, Primitive.float32)

    async def heal_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_healBonusPercentAll", Primitive.float32)

    async def write_heal_bonus_percent_all(self, heal_bonus_percent_all: float):
        await self.write_value_to_member("m_healBonusPercentAll", heal_bonus_percent_all, Primitive.float32)

    async def heal_inc_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_healIncBonusPercentAll", Primitive.float32)

    async def write_heal_inc_bonus_percent_all(self, heal_inc_bonus_percent_all: float):
        await self.write_value_to_member("m_healIncBonusPercentAll", heal_inc_bonus_percent_all, Primitive.float32)

    async def spell_charge_bonus_all(self) -> int:
        return await self.read_value_from_member("m_spellChargeBonusAll", Primitive.int32)

    async def write_spell_charge_bonus_all(self, spell_charge_bonus_all: int):
        await self.write_value_to_member("m_spellChargeBonusAll", spell_charge_bonus_all, Primitive.int32)

    async def power_pip_base(self) -> float:
        return await self.read_value_from_member("m_powerPipBase", Primitive.float32)

    async def write_power_pip_base(self, power_pip_base: float):
        await self.write_value_to_member("m_powerPipBase", power_pip_base, Primitive.float32)

    async def power_pip_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_powerPipBonusPercentAll", Primitive.float32)

    async def write_power_pip_bonus_percent_all(self, power_pip_bonus_percent_all: float):
        await self.write_value_to_member("m_powerPipBonusPercentAll", power_pip_bonus_percent_all, Primitive.float32)

    async def xp_percent_increase(self) -> float:
        return await self.read_value_from_member("m_xpPercentIncrease", Primitive.float32)

    async def write_xp_percent_increase(self, xp_percent_increase: float):
        await self.write_value_to_member("m_xpPercentIncrease", xp_percent_increase, Primitive.float32)

    async def critical_hit_percent_by_school(self) -> List[float]:
        return await self.read_dynamic_vector(616, Primitive.float32)

    async def write_critical_hit_percent_by_school(self, critical_hit_percent_by_school: float):
        await self.write_value_to_member("m_criticalHitPercentBySchool", critical_hit_percent_by_school, Primitive.float32)

    async def block_percent_by_school(self) -> List[float]:
        return await self.read_dynamic_vector(640, Primitive.float32)

    async def write_block_percent_by_school(self, block_percent_by_school: float):
        await self.write_value_to_member("m_blockPercentBySchool", block_percent_by_school, Primitive.float32)

    async def critical_hit_rating_by_school(self) -> List[float]:
        return await self.read_dynamic_vector(664, Primitive.float32)

    async def write_critical_hit_rating_by_school(self, critical_hit_rating_by_school: float):
        await self.write_value_to_member("m_criticalHitRatingBySchool", critical_hit_rating_by_school, Primitive.float32)

    async def block_rating_by_school(self) -> List[float]:
        return await self.read_dynamic_vector(688, Primitive.float32)

    async def write_block_rating_by_school(self, block_rating_by_school: float):
        await self.write_value_to_member("m_blockRatingBySchool", block_rating_by_school, Primitive.float32)

    async def balance_mastery(self) -> int:
        return await self.read_value_from_member("m_balanceMastery", Primitive.int32)

    async def write_balance_mastery(self, balance_mastery: int):
        await self.write_value_to_member("m_balanceMastery", balance_mastery, Primitive.int32)

    async def death_mastery(self) -> int:
        return await self.read_value_from_member("m_deathMastery", Primitive.int32)

    async def write_death_mastery(self, death_mastery: int):
        await self.write_value_to_member("m_deathMastery", death_mastery, Primitive.int32)

    async def fire_mastery(self) -> int:
        return await self.read_value_from_member("m_fireMastery", Primitive.int32)

    async def write_fire_mastery(self, fire_mastery: int):
        await self.write_value_to_member("m_fireMastery", fire_mastery, Primitive.int32)

    async def ice_mastery(self) -> int:
        return await self.read_value_from_member("m_iceMastery", Primitive.int32)

    async def write_ice_mastery(self, ice_mastery: int):
        await self.write_value_to_member("m_iceMastery", ice_mastery, Primitive.int32)

    async def life_mastery(self) -> int:
        return await self.read_value_from_member("m_lifeMastery", Primitive.int32)

    async def write_life_mastery(self, life_mastery: int):
        await self.write_value_to_member("m_lifeMastery", life_mastery, Primitive.int32)

    async def myth_mastery(self) -> int:
        return await self.read_value_from_member("m_mythMastery", Primitive.int32)

    async def write_myth_mastery(self, myth_mastery: int):
        await self.write_value_to_member("m_mythMastery", myth_mastery, Primitive.int32)

    async def storm_mastery(self) -> int:
        return await self.read_value_from_member("m_stormMastery", Primitive.int32)

    async def write_storm_mastery(self, storm_mastery: int):
        await self.write_value_to_member("m_stormMastery", storm_mastery, Primitive.int32)

    async def maximum_number_of_islands(self) -> int:
        return await self.read_value_from_member("m_maximumNumberOfIslands", Primitive.int32)

    async def write_maximum_number_of_islands(self, maximum_number_of_islands: int):
        await self.write_value_to_member("m_maximumNumberOfIslands", maximum_number_of_islands, Primitive.int32)

    async def gardening_level(self) -> int:
        return await self.read_value_from_member("m_gardeningLevel", Primitive.uint8)

    async def write_gardening_level(self, gardening_level: int):
        await self.write_value_to_member("m_gardeningLevel", gardening_level, Primitive.uint8)

    async def gardening_xp(self) -> int:
        return await self.read_value_from_member("m_gardeningXP", Primitive.int32)

    async def write_gardening_xp(self, gardening_xp: int):
        await self.write_value_to_member("m_gardeningXP", gardening_xp, Primitive.int32)

    async def invisible_to_friends(self) -> bool:
        return await self.read_value_from_member("m_invisibleToFriends", Primitive.bool)

    async def write_invisible_to_friends(self, invisible_to_friends: bool):
        await self.write_value_to_member("m_invisibleToFriends", invisible_to_friends, Primitive.bool)

    async def show_item_lock(self) -> bool:
        return await self.read_value_from_member("m_showItemLock", Primitive.bool)

    async def write_show_item_lock(self, show_item_lock: bool):
        await self.write_value_to_member("m_showItemLock", show_item_lock, Primitive.bool)

    async def quest_finder_enabled(self) -> bool:
        return await self.read_value_from_member("m_questFinderEnabled", Primitive.bool)

    async def write_quest_finder_enabled(self, quest_finder_enabled: bool):
        await self.write_value_to_member("m_questFinderEnabled", quest_finder_enabled, Primitive.bool)

    async def buddy_list_limit(self) -> int:
        return await self.read_value_from_member("m_buddyListLimit", Primitive.int32)

    async def write_buddy_list_limit(self, buddy_list_limit: int):
        await self.write_value_to_member("m_buddyListLimit", buddy_list_limit, Primitive.int32)

    async def dont_allow_friend_finder_codes(self) -> bool:
        return await self.read_value_from_member("m_dontAllowFriendFinderCodes", Primitive.bool)

    async def write_dont_allow_friend_finder_codes(self, dont_allow_friend_finder_codes: bool):
        await self.write_value_to_member("m_dontAllowFriendFinderCodes", dont_allow_friend_finder_codes, Primitive.bool)

    async def stun_resistance_percent(self) -> float:
        return await self.read_value_from_member("m_stunResistancePercent", Primitive.float32)

    async def write_stun_resistance_percent(self, stun_resistance_percent: float):
        await self.write_value_to_member("m_stunResistancePercent", stun_resistance_percent, Primitive.float32)

    async def shadow_magic_unlocked(self) -> bool:
        return await self.read_value_from_member("m_shadowMagicUnlocked", Primitive.bool)

    async def write_shadow_magic_unlocked(self, shadow_magic_unlocked: bool):
        await self.write_value_to_member("m_shadowMagicUnlocked", shadow_magic_unlocked, Primitive.bool)

    async def shadow_pip_max(self) -> int:
        return await self.read_value_from_member("m_shadowPipMax", Primitive.int32)

    async def write_shadow_pip_max(self, shadow_pip_max: int):
        await self.write_value_to_member("m_shadowPipMax", shadow_pip_max, Primitive.int32)

    async def fishing_level(self) -> int:
        return await self.read_value_from_member("m_fishingLevel", Primitive.uint8)

    async def write_fishing_level(self, fishing_level: int):
        await self.write_value_to_member("m_fishingLevel", fishing_level, Primitive.uint8)

    async def fishing_xp(self) -> int:
        return await self.read_value_from_member("m_fishingXP", Primitive.int32)

    async def write_fishing_xp(self, fishing_xp: int):
        await self.write_value_to_member("m_fishingXP", fishing_xp, Primitive.int32)

    async def fishing_luck_bonus_percent(self) -> List[float]:
        return await self.read_dynamic_vector(568, Primitive.float32)

    async def write_fishing_luck_bonus_percent(self, fishing_luck_bonus_percent: float):
        await self.write_value_to_member("m_fishingLuckBonusPercent", fishing_luck_bonus_percent, Primitive.float32)

    async def fishing_luck_bonus_percent_all(self) -> float:
        return await self.read_value_from_member("m_fishingLuckBonusPercentAll", Primitive.float32)

    async def write_fishing_luck_bonus_percent_all(self, fishing_luck_bonus_percent_all: float):
        await self.write_value_to_member("m_fishingLuckBonusPercentAll", fishing_luck_bonus_percent_all, Primitive.float32)

    async def subscriber_benefit_flags(self) -> int:
        return await self.read_value_from_member("m_subscriberBenefitFlags", Primitive.uint32)

    async def write_subscriber_benefit_flags(self, subscriber_benefit_flags: int):
        await self.write_value_to_member("m_subscriberBenefitFlags", subscriber_benefit_flags, Primitive.uint32)

    async def elixir_benefit_flags(self) -> int:
        return await self.read_value_from_member("m_elixirBenefitFlags", Primitive.uint32)

    async def write_elixir_benefit_flags(self, elixir_benefit_flags: int):
        await self.write_value_to_member("m_elixirBenefitFlags", elixir_benefit_flags, Primitive.uint32)

    async def shadow_pip_bonus_percent(self) -> float:
        return await self.read_value_from_member("m_shadowPipBonusPercent", Primitive.float32)

    async def write_shadow_pip_bonus_percent(self, shadow_pip_bonus_percent: float):
        await self.write_value_to_member("m_shadowPipBonusPercent", shadow_pip_bonus_percent, Primitive.float32)

    async def wisp_bonus_percent(self) -> float:
        return await self.read_value_from_member("m_wispBonusPercent", Primitive.float32)

    async def write_wisp_bonus_percent(self, wisp_bonus_percent: float):
        await self.write_value_to_member("m_wispBonusPercent", wisp_bonus_percent, Primitive.float32)

    async def pip_conversion_rating_all(self) -> float:
        return await self.read_value_from_member("m_pipConversionRatingAll", Primitive.float32)

    async def write_pip_conversion_rating_all(self, pip_conversion_rating_all: float):
        await self.write_value_to_member("m_pipConversionRatingAll", pip_conversion_rating_all, Primitive.float32)

    async def pip_conversion_rating_per_school(self) -> List[float]:
        return await self.read_dynamic_vector(264, Primitive.float32)

    async def write_pip_conversion_rating_per_school(self, pip_conversion_rating_per_school: float):
        await self.write_value_to_member("m_pipConversionRatingPerSchool", pip_conversion_rating_per_school, Primitive.float32)

    async def pip_conversion_percent_all(self) -> float:
        return await self.read_value_from_member("m_pipConversionPercentAll", Primitive.float32)

    async def write_pip_conversion_percent_all(self, pip_conversion_percent_all: float):
        await self.write_value_to_member("m_pipConversionPercentAll", pip_conversion_percent_all, Primitive.float32)

    async def pip_conversion_percent_per_school(self) -> List[float]:
        return await self.read_dynamic_vector(296, Primitive.float32)

    async def write_pip_conversion_percent_per_school(self, pip_conversion_percent_per_school: float):
        await self.write_value_to_member("m_pipConversionPercentPerSchool", pip_conversion_percent_per_school, Primitive.float32)

    async def monster_magic_level(self) -> int:
        return await self.read_value_from_member("m_monsterMagicLevel", Primitive.uint8)

    async def write_monster_magic_level(self, monster_magic_level: int):
        await self.write_value_to_member("m_monsterMagicLevel", monster_magic_level, Primitive.uint8)

    async def monster_magic_xp(self) -> int:
        return await self.read_value_from_member("m_monsterMagicXP", Primitive.int32)

    async def write_monster_magic_xp(self, monster_magic_xp: int):
        await self.write_value_to_member("m_monsterMagicXP", monster_magic_xp, Primitive.int32)

    async def player_chat_channel_is_public(self) -> bool:
        return await self.read_value_from_member("m_playerChatChannelIsPublic", Primitive.bool)

    async def write_player_chat_channel_is_public(self, player_chat_channel_is_public: bool):
        await self.write_value_to_member("m_playerChatChannelIsPublic", player_chat_channel_is_public, Primitive.bool)

    async def extra_inventory_space(self) -> int:
        return await self.read_value_from_member("m_extraInventorySpace", Primitive.int32)

    async def write_extra_inventory_space(self, extra_inventory_space: int):
        await self.write_value_to_member("m_extraInventorySpace", extra_inventory_space, Primitive.int32)

    async def remember_last_realm(self) -> bool:
        return await self.read_value_from_member("m_rememberLastRealm", Primitive.bool)

    async def write_remember_last_realm(self, remember_last_realm: bool):
        await self.write_value_to_member("m_rememberLastRealm", remember_last_realm, Primitive.bool)

    async def new_spellbook_layout_warning(self) -> bool:
        return await self.read_value_from_member("m_newSpellbookLayoutWarning", Primitive.bool)

    async def write_new_spellbook_layout_warning(self, new_spellbook_layout_warning: bool):
        await self.write_value_to_member("m_newSpellbookLayoutWarning", new_spellbook_layout_warning, Primitive.bool)

    async def pip_conversion_base_all_schools(self) -> int:
        return await self.read_value_from_member("m_pipConversionBaseAllSchools", Primitive.int32)

    async def write_pip_conversion_base_all_schools(self, pip_conversion_base_all_schools: int):
        await self.write_value_to_member("m_pipConversionBaseAllSchools", pip_conversion_base_all_schools, Primitive.int32)

    async def pip_conversion_base_per_school(self) -> List[int]:
        return await self.read_dynamic_vector(768, Primitive.int32)

    async def write_pip_conversion_base_per_school(self, pip_conversion_base_per_school: int):
        await self.write_value_to_member("m_pipConversionBasePerSchool", pip_conversion_base_per_school, Primitive.int32)

    async def purchased_custom_emotes1(self) -> int:
        return await self.read_value_from_member("m_purchasedCustomEmotes1", Primitive.uint32)

    async def write_purchased_custom_emotes1(self, purchased_custom_emotes1: int):
        await self.write_value_to_member("m_purchasedCustomEmotes1", purchased_custom_emotes1, Primitive.uint32)

    async def purchased_custom_teleport_effects1(self) -> int:
        return await self.read_value_from_member("m_purchasedCustomTeleportEffects1", Primitive.uint32)

    async def write_purchased_custom_teleport_effects1(self, purchased_custom_teleport_effects1: int):
        await self.write_value_to_member("m_purchasedCustomTeleportEffects1", purchased_custom_teleport_effects1, Primitive.uint32)

    async def equipped_teleport_effect(self) -> int:
        return await self.read_value_from_member("m_equippedTeleportEffect", Primitive.uint32)

    async def write_equipped_teleport_effect(self, equipped_teleport_effect: int):
        await self.write_value_to_member("m_equippedTeleportEffect", equipped_teleport_effect, Primitive.uint32)

    async def highest_world1_id(self) -> int:
        return await self.read_value_from_member("m_highestWorld1ID", Primitive.uint32)

    async def write_highest_world1_id(self, highest_world1_id: int):
        await self.write_value_to_member("m_highestWorld1ID", highest_world1_id, Primitive.uint32)

    async def highest_world2_id(self) -> int:
        return await self.read_value_from_member("m_highestWorld2ID", Primitive.uint32)

    async def write_highest_world2_id(self, highest_world2_i_d: int):
        await self.write_value_to_member("m_highestWorld2ID", highest_world2_i_d, Primitive.uint32)

    async def active_class_projects_list(self) -> int:
        return await self.read_value_from_member("m_activeClassProjectsList", Primitive.uint32)

    async def write_active_class_projects_list(self, active_class_projects_list: int):
        await self.write_value_to_member("m_activeClassProjectsList", active_class_projects_list, Primitive.uint32)

    async def disabled_item_slot_ids(self) -> int:
        return await self.read_value_from_member("m_disabledItemSlotIDs", Primitive.uint32)

    async def write_disabled_item_slot_ids(self, disabled_item_slot_ids: int):
        await self.write_value_to_member("m_disabledItemSlotIDs", disabled_item_slot_ids, Primitive.uint32)

    async def adventure_power_cooldown_time(self) -> int:
        return await self.read_value_from_member("m_adventurePowerCooldownTime", Primitive.uint32)

    async def write_adventure_power_cooldown_time(self, adventure_power_cooldown_time: int):
        await self.write_value_to_member("m_adventurePowerCooldownTime", adventure_power_cooldown_time, Primitive.uint32)

    async def purchased_custom_emotes2(self) -> int:
        return await self.read_value_from_member("m_purchasedCustomEmotes2", Primitive.uint32)

    async def write_purchased_custom_emotes2(self, purchased_custom_emotes2: int):
        await self.write_value_to_member("m_purchasedCustomEmotes2", purchased_custom_emotes2, Primitive.uint32)

    async def purchased_custom_teleport_effects2(self) -> int:
        return await self.read_value_from_member("m_purchasedCustomTeleportEffects2", Primitive.uint32)

    async def write_purchased_custom_teleport_effects2(self, purchased_custom_teleport_effects2: int):
        await self.write_value_to_member("m_purchasedCustomTeleportEffects2", purchased_custom_teleport_effects2, Primitive.uint32)

    async def purchased_custom_emotes3(self) -> int:
        return await self.read_value_from_member("m_purchasedCustomEmotes3", Primitive.uint32)

    async def write_purchased_custom_emotes3(self, purchased_custom_emotes3: int):
        await self.write_value_to_member("m_purchasedCustomEmotes3", purchased_custom_emotes3, Primitive.uint32)

    async def purchased_custom_teleport_effects3(self) -> int:
        return await self.read_value_from_member("m_purchasedCustomTeleportEffects3", Primitive.uint32)

    async def write_purchased_custom_teleport_effects3(self, purchased_custom_teleport_effects3: int):
        await self.write_value_to_member("m_purchasedCustomTeleportEffects3", purchased_custom_teleport_effects3, Primitive.uint32)

    async def shadow_pip_rating(self) -> float:
        return await self.read_value_from_member("m_shadowPipRating", Primitive.float32)

    async def write_shadow_pip_rating(self, shadow_pip_rating: float):
        await self.write_value_to_member("m_shadowPipRating", shadow_pip_rating, Primitive.float32)

    async def bonus_shadow_pip_rating(self) -> float:
        return await self.read_value_from_member("m_bonusShadowPipRating", Primitive.float32)

    async def write_bonus_shadow_pip_rating(self, bonus_shadow_pip_rating: float):
        await self.write_value_to_member("m_bonusShadowPipRating", bonus_shadow_pip_rating, Primitive.float32)

    async def shadow_pip_rate_accumulated(self) -> float:
        return await self.read_value_from_member("m_shadowPipRateAccumulated", Primitive.float32)

    async def write_shadow_pip_rate_accumulated(self, shadow_pip_rate_accumulated: float):
        await self.write_value_to_member("m_shadowPipRateAccumulated", shadow_pip_rate_accumulated, Primitive.float32)

    async def shadow_pip_rate_threshold(self) -> float:
        return await self.read_value_from_member("m_shadowPipRateThreshold", Primitive.float32)

    async def write_shadow_pip_rate_threshold(self, shadow_pip_rate_threshold: float):
        await self.write_value_to_member("m_shadowPipRateThreshold", shadow_pip_rate_threshold, Primitive.float32)

    async def shadow_pip_rate_percentage(self) -> int:
        return await self.read_value_from_member("m_shadowPipRatePercentage", Primitive.int32)

    async def write_shadow_pip_rate_percentage(self, shadow_pip_rate_percentage: int):
        await self.write_value_to_member("m_shadowPipRatePercentage", shadow_pip_rate_percentage, Primitive.int32)

    async def friendly_player(self) -> bool:
        return await self.read_value_from_member("m_friendlyPlayer", Primitive.bool)

    async def write_friendly_player(self, friendly_player: bool):
        await self.write_value_to_member("m_friendlyPlayer", friendly_player, Primitive.bool)

    async def emoji_skin_tone(self) -> int:
        return await self.read_value_from_member("m_emojiSkinTone", Primitive.int32)

    async def write_emoji_skin_tone(self, emoji_skin_tone: int):
        await self.write_value_to_member("m_emojiSkinTone", emoji_skin_tone, Primitive.int32)

    async def show_pvp_option(self) -> int:
        return await self.read_value_from_member("m_showPVPOption", Primitive.uint32)

    async def write_show_pvp_option(self, show_pvp_option: int):
        await self.write_value_to_member("m_showPVPOption", show_pvp_option, Primitive.uint32)

    async def favorite_slot(self) -> int:
        return await self.read_value_from_member("m_favoriteSlot", Primitive.int32)

    async def write_favorite_slot(self, favorite_slot: int):
        await self.write_value_to_member("m_favoriteSlot", favorite_slot, Primitive.int32)

    async def cantrip_level(self) -> int:
        return await self.read_value_from_member("m_cantripLevel", Primitive.uint8)

    async def write_cantrip_level(self, cantrip_level: int):
        await self.write_value_to_member("m_cantripLevel", cantrip_level, Primitive.uint8)

    async def cantrip_xp(self) -> int:
        return await self.read_value_from_member("m_cantripXP", Primitive.int32)

    async def write_cantrip_xp(self, cantrip_xp: int):
        await self.write_value_to_member("m_cantripXP", cantrip_xp, Primitive.int32)

    async def archmastery_base(self) -> float:
        return await self.read_value_from_member("m_archmasteryBase", Primitive.float32)

    async def write_archmastery_base(self, archmastery_base: float):
        return await self.write_value_to_member("m_archmasteryBase", archmastery_base, Primitive.float32)

    async def archmastery_bonus_flat(self) -> float:
        return await self.read_value_from_member("m_archmasteryBonusFlat", Primitive.float32)

    async def write_archmastery_bonus_flat(self, archmastery_bonus_flat: float):
        return await self.write_value_to_member("m_archmasteryBonusFlat", archmastery_bonus_flat, Primitive.float32)

    async def archmastery_bonus_percentage(self) -> float:
        return await self.read_value_from_member("m_archmasteryBonusPercentage", Primitive.float32)

    async def write_archmastery_bonus_percentage(self, archmastery_bonus_percentage: float):
        return await self.write_value_to_member("m_archmasteryBonusPercentage", archmastery_bonus_percentage, Primitive.float32)

    async def highest_character_world_on_account(self) -> int:
        return await self.read_value_from_member("m_highestCharacterWorldOnAccount", Primitive.int32)

    async def write_highest_character_world_on_account(self, highest_character_world_on_account: int):
        return await self.write_value_to_member("m_highestCharacterWorldOnAccount", highest_character_world_on_account, Primitive.int32)

    async def school_id(self) -> int:
        return await self.read_value_from_member("m_schoolID", Primitive.uint32)

    async def write_school_id(self, school_id: int):
        return await self.write_value_to_member("m_schoolID", school_id, Primitive.uint32)

    async def level_scaled(self) -> int:
        return await self.read_value_from_member("m_levelScaled", Primitive.int32)

    async def write_level_scaled(self, level_scaled: int):
        return await self.write_value_to_member("m_levelScaled", level_scaled, Primitive.int32)

    async def current_zone_name(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_currentZoneName"))

    async def write_current_zone_name(self, current_zone_name: str):
        await self.write_string_to_offset(self._member_offset("m_currentZoneName"), current_zone_name)

    async def mail_sent_today(self) -> int:
        return await self.read_value_from_member("m_mailSentToday", Primitive.uint8)

    async def write_mail_sent_today(self, mail_sent_today: int):
        await self.write_value_to_member("m_mailSentToday", mail_sent_today, Primitive.uint8)

    async def secondary_school(self) -> int:
        return await self.read_value_from_member("m_secondarySchool", Primitive.int32)

    async def write_secondary_school(self, secondary_school: int):
        await self.write_value_to_member("m_secondarySchool", secondary_school, Primitive.int32)

    async def disable_cross_play(self) -> bool:
        return await self.read_value_from_member("m_disableCrossPlay", Primitive.bool)

    async def write_disable_cross_play(self, disable_cross_play: bool):
        await self.write_value_to_member("m_disableCrossPlay", disable_cross_play, Primitive.bool)

    async def photo_filters(self) -> int:
        return await self.read_value_from_member("m_photoFilters", Primitive.uint32)

    async def write_photo_filters(self, photo_filters: int):
        await self.write_value_to_member("m_photoFilters", photo_filters, Primitive.uint32)

class CurrentGameStats(GameStats):
    async def read_base_address(self) -> int:
        return await self.hook_handler.read_current_player_stat_base()


class DynamicGameStats(DynamicMemoryObject, GameStats):
    pass
