from typing import List, Optional

from wizwalker.memory.memory_object import Primitive, DynamicMemoryObject, PropertyClass

from .enums import PipAquiredByEnum
from .game_stats import DynamicGameStats
from .pip_count import DynamicPipCount
from .play_deck import DynamicPlayDeck
from .spell import DynamicHand
from .spell_effect import DynamicSpellEffect
from .behavior_template import NPCBehaviorTemplate, NpcBehaviorTemplateTitleType
from .client_object import DynamicClientObject


class CombatParticipant(PropertyClass):
    """
    Base class for CombatParticipants
    """
    WIZ_TYPE = "CombatParticipant"

    def read_base_address(self) -> int:
        raise NotImplementedError()

    async def fetch_entity(self) -> DynamicClientObject | None:
        client = self.hook_handler.client
        for ent in await client.get_base_entity_list():
            if await ent.global_id_full() == await self.owner_id_full():
                return ent
        return None

    async def fetch_npc_behavior_template(self) -> NPCBehaviorTemplate | None:
        ent = await self.fetch_entity()
        if ent is None:
            return None
        return await ent.fetch_npc_behavior_template()


    async def owner_id_full(self) -> int:
        """
        This combat participant's owner id
        """
        return await self.read_value_from_member("m_ownerID.m_full", Primitive.uint64)

    async def write_owner_id_full(self, owner_id_full: int):
        """
        Write this combat participant's owner id

        Args:
            owner_id_full: The owner id to write
        """
        await self.write_value_to_member("m_ownerID.m_full", owner_id_full, Primitive.uint64)

    async def template_id_full(self) -> int:
        """
        This combat participant's template id
        """
        return await self.read_value_from_member("m_templateID.m_full", Primitive.uint64)

    async def write_template_id_full(self, template_id_full: int):
        """
        Write this combat participant's template id

        Args:
            template_id_full: The template id to write
        """
        await self.write_value_to_member("m_templateID.m_full", template_id_full, Primitive.uint64)

    async def is_player(self) -> bool:
        """
        If this combat participant is a player
        """
        return await self.read_value_from_member("m_isPlayer", Primitive.bool)

    async def write_is_player(self, is_player: bool):
        """
        Write if this combat participant is a player

        Args:
            is_player: The bool to write
        """
        await self.write_value_to_member("m_isPlayer", is_player, Primitive.bool)

    async def zone_id_full(self) -> int:
        """
        This combat participant's zone id
        """
        return await self.read_value_from_member("m_zoneID.m_full", Primitive.uint64)

    async def write_zone_id_full(self, zone_id_full: int):
        """
        Write this combat participant's zone id

        Args:
            zone_id_full: The zone id to write
        """
        await self.write_value_to_member("m_zoneID.m_full", zone_id_full, Primitive.uint64)

    # TODO: look into what a team id is; i.e is it always the two ids
    async def team_id(self) -> int:
        """
        This combat participant's team id
        """
        return await self.read_value_from_member("m_teamID", Primitive.int32)

    async def write_team_id(self, team_id: int):
        """
        Write this combat participant's team id

        Args:
            team_id: The team id to write
        """
        await self.write_value_to_member("m_teamID", team_id, Primitive.int32)

    # TODO: turn this into an enum?
    async def primary_magic_school_id(self) -> int:
        """
        This combat participant's primary school id

        Notes:
            This is a template id
        """
        return await self.read_value_from_member("m_primaryMagicSchoolID", Primitive.int32)

    async def write_primary_magic_school_id(self, primary_magic_school_id: int):
        """
        Write this combat participant's primate school id

        Args:
            primary_magic_school_id: The school id to write

        Notes:
            this is a template id
        """
        await self.write_value_to_member("m_primaryMagicSchoolID", primary_magic_school_id, Primitive.int32)

    async def pip_count(self) -> Optional[DynamicPipCount]:
        addr = await self.read_value_from_member("m_pipCount", Primitive.int64)

        if addr == 0:
            return None

        return DynamicPipCount(self.hook_handler, addr)

    async def num_pips(self) -> int:
        """
        The number of pips this combat participant has
        """
        pipcount = await self.pip_count()
        return await pipcount.generic_pips()

    async def write_num_pips(self, num_pips: int):
        """
        Write this participant's pip number

        Args:
            num_pips: The pip number to write
        """
        pipcount = await self.pip_count()
        return await pipcount.write_generic_pips(num_pips)

    async def num_power_pips(self) -> int:
        """
        The number of power pips this combat participant has
        """
        pipcount = await self.pip_count()
        return await pipcount.power_pips()

    async def write_num_power_pips(self, num_power_pips: int):
        """
        Write the number of power pips this combat participant has

        Args:
            num_power_pips: The power pip number to write
        """
        pipcount = await self.pip_count()
        return await pipcount.write_power_pips(num_power_pips)

    async def num_shadow_pips(self) -> int:
        """
        The number of shadow pips this combat participant has
        """
        pipcount = await self.pip_count()
        return await pipcount.shadow_pips()

    async def write_num_shadow_pips(self, num_shadow_pips: int):
        """
        Write the number of shadow pips this combat participant has

        Args:
            num_shadow_pips: The power pip number to write
        """
        pipcount = await self.pip_count()
        return await pipcount.write_shadow_pips(num_shadow_pips)

    async def pips_suspended(self) -> bool:
        """
        If this participant's pips are suspended
        """
        return await self.read_value_from_member("m_PipsSuspended", Primitive.bool)

    async def write_pips_suspended(self, pips_suspended: bool):
        """
        Write if this participant's pips are suspended

        Args:
            pips_suspended: bool if pips are suspended
        """
        await self.write_value_to_member("m_PipsSuspended", pips_suspended, Primitive.bool)

    # TODO: finish docs
    async def stunned(self) -> int:
        return await self.read_value_from_member("m_stunned", Primitive.int32)

    async def write_stunned(self, stunned: int):
        await self.write_value_to_member("m_stunned", stunned, Primitive.int32)

    async def mindcontrolled(self) -> int:
        return await self.read_value_from_member("m_mindcontrolled", Primitive.int32)

    async def write_mindcontrolled(self, mindcontrolled: int):
        await self.write_value_to_member("m_mindcontrolled", mindcontrolled, Primitive.int32)

    async def original_team(self) -> int:
        return await self.read_value_from_member("m_originalTeam", Primitive.int32)

    async def write_original_team(self, original_team: int):
        await self.write_value_to_member("m_originalTeam", original_team, Primitive.int32)

    async def aura_turn_length(self) -> int:
        return await self.read_value_from_member("m_nAuraTurnLength", Primitive.int32)

    async def write_aura_turn_length(self, n_aura_turn_length: int):
        await self.write_value_to_member("m_nAuraTurnLength", n_aura_turn_length, Primitive.int32)

    async def clue(self) -> int:
        return await self.read_value_from_member("m_clue", Primitive.int32)

    async def write_clue(self, clue: int):
        await self.write_value_to_member("m_clue", clue, Primitive.int32)

    async def rounds_dead(self) -> int:
        return await self.read_value_from_member("m_roundsDead", Primitive.int32)

    async def write_rounds_dead(self, rounds_dead: int):
        await self.write_value_to_member("m_roundsDead", rounds_dead, Primitive.int32)

    async def polymorph_turn_length(self) -> int:
        return await self.read_value_from_member("m_nPolymorphTurnLength", Primitive.int32)

    async def write_polymorph_turn_length(self, n_polymorph_turn_length: int):
        await self.write_value_to_member("m_nPolymorphTurnLength", n_polymorph_turn_length, Primitive.int32)

    async def player_health(self) -> int:
        return await self.read_value_from_member("m_playerHealth", Primitive.int32)

    async def write_player_health(self, player_health: int):
        await self.write_value_to_member("m_playerHealth", player_health, Primitive.int32)

    async def max_player_health(self) -> int:
        return await self.read_value_from_member("m_maxPlayerHealth", Primitive.int32)

    async def write_max_player_health(self, max_player_health: int):
        await self.write_value_to_member("m_maxPlayerHealth", max_player_health, Primitive.int32)

    async def hide_current_hp(self) -> bool:
        return await self.read_value_from_member("m_HideCurrentHP", Primitive.bool)

    async def write_hide_current_hp(self, _hide_current_h_p: bool):
        await self.write_value_to_member("m_HideCurrentHP", _hide_current_h_p, Primitive.bool)

    async def cur_max_hp(self) -> int:
        return await self.read_value_from_member("m_curMaxHP", Primitive.int32)

    async def write_cur_max_hp(self, cur_max_hp: int):
        await self.write_value_to_member("m_curMaxHP", cur_max_hp, Primitive.int32)

    async def minion_starting_health(self):
        return await self.read_value_from_member("m_minionStartingHealth", Primitive.int32)

    async def write_minion_starting_health(self, minion_starting_health: int):
        await self.write_value_to_member("m_minionStartingHealth", minion_starting_health, Primitive.int32)

    async def max_hand_size(self) -> int:
        return await self.read_value_from_member("m_maxHandSize", Primitive.int32)

    async def write_max_hand_size(self, max_hand_size: int):
        await self.write_value_to_member("m_maxHandSize", max_hand_size, Primitive.int32)

    async def hand(self) -> Optional[DynamicHand]:
        addr = await self.read_value_from_member("m_pHand", Primitive.int64)

        if addr == 0:
            return None

        return DynamicHand(self.hook_handler, addr)

    async def saved_hand(self) -> Optional[DynamicHand]:
        addr = await self.read_value_from_member("m_pSavedHand", Primitive.int64)

        if addr == 0:
            return None

        return DynamicHand(self.hook_handler, addr)

    async def play_deck(self) -> Optional[DynamicPlayDeck]:
        addr = await self.read_value_from_member("m_pPlayDeck", Primitive.int64)

        if addr == 0:
            return None

        return DynamicPlayDeck(self.hook_handler, addr)

    async def saved_play_deck(self) -> Optional[DynamicPlayDeck]:
        addr = await self.read_value_from_member("m_pSavedPlayDeck", Primitive.int64)

        if addr == 0:
            return None

        return DynamicPlayDeck(self.hook_handler, addr)

    async def saved_game_stats(self) -> Optional[DynamicGameStats]:
        addr = await self.read_value_from_member("m_pSavedGameStats", Primitive.int64)

        if addr == 0:
            return None

        return DynamicGameStats(self.hook_handler, addr)

    async def saved_primary_magic_school_id(self) -> int:
        return await self.read_value_from_member("m_savedPrimaryMagicSchoolID", Primitive.int32)

    async def write_saved_primary_magic_school_id(self, saved_primary_magic_school_id: int):
        await self.write_value_to_member("m_savedPrimaryMagicSchoolID", saved_primary_magic_school_id, Primitive.int32)

    async def game_stats(self) -> Optional[DynamicGameStats]:
        addr = await self.read_value_from_member("m_pGameStats", Primitive.int64)

        if addr == 0:
            return None

        return DynamicGameStats(self.hook_handler, addr)

    # TODO: figure out what color is
    # async def color(self) -> class Color:
    #     return await self.read_value_from_member("m_color", "class Color")
    #
    # async def write_color(self, color: class Color):
    #     await self.write_value_to_member("m_color", color, "class Color")

    async def rotation(self) -> float:
        return await self.read_value_from_member("m_rotation", Primitive.float32)

    async def write_rotation(self, rotation: float):
        await self.write_value_to_member("m_rotation", rotation, Primitive.float32)

    async def radius(self) -> float:
        return await self.read_value_from_member("m_radius", Primitive.float32)

    async def write_radius(self, radius: float):
        await self.write_value_to_member("m_radius", radius, Primitive.float32)

    async def subcircle(self) -> int:
        return await self.read_value_from_member("m_subcircle", Primitive.int32)

    async def write_subcircle(self, subcircle: int):
        await self.write_value_to_member("m_subcircle", subcircle, Primitive.int32)

    async def pvp(self) -> bool:
        return await self.read_value_from_member("m_pvp", Primitive.bool)

    async def write_pvp(self, pvp: bool):
        await self.write_value_to_member("m_pvp", pvp, Primitive.bool)

    async def raid(self) -> bool:
        return await self.read_value_from_member("m_raid", Primitive.bool)

    async def write_raid(self, raid: int):
        await self.write_value_to_member("m_raid", raid, Primitive.bool)

    # TODO: add class for this
    # async def dynamic_symbol(self):
    #   return await self.read_value_from_member("m_dynamicSymbol", "enum DynamicSigilSymbol"")

    async def accuracy_bonus(self) -> float:
        return await self.read_value_from_member("m_accuracyBonus", Primitive.float32)

    async def write_accuracy_bonus(self, accuracy_bonus: float):
        await self.write_value_to_member("m_accuracyBonus", accuracy_bonus, Primitive.float32)

    async def minion_sub_circle(self) -> int:
        return await self.read_value_from_member("m_minionSubCircle", Primitive.int32)

    async def write_minion_sub_circle(self, minion_sub_circle: int):
        await self.write_value_to_member("m_minionSubCircle", minion_sub_circle, Primitive.int32)

    async def is_minion(self) -> bool:
        return await self.read_value_from_member("m_isMinion", Primitive.bool)

    async def write_is_minion(self, is_minion: bool):
        await self.write_value_to_member("m_isMinion", is_minion, Primitive.bool)

    async def minion_level(self) -> int:
        return await self.read_value_from_member("m_minionLevel", Primitive.int32)

    async def write_minion_level(self, minion_level: int):
        await self.write_minion_level(900, minion_level, Primitive.int32)

    async def is_accompany_npc(self) -> bool:
        return await self.read_value_from_member("m_isAccompanyNPC", Primitive.bool)

    async def write_is_accompany_npc(self, is_accompany_npc:bool) -> bool:
        await self.write_value_to_member("m_isAccompanyNPC", is_accompany_npc, Primitive.bool)

    async def hanging_effects(self) -> List[DynamicSpellEffect]:
        hanging_effects = []
        for addr in await self.read_linked_list(440):
            hanging_effects.append(DynamicSpellEffect(self.hook_handler, addr))

        return hanging_effects

    async def public_hanging_effects(self) -> List[DynamicSpellEffect]:
        hanging_effects = []
        for addr in await self.read_linked_list(456):
            hanging_effects.append(DynamicSpellEffect(self.hook_handler, addr))

        return hanging_effects

    async def aura_effects(self) -> List[DynamicSpellEffect]:
        aura_effects = []
        for addr in await self.read_linked_list(472):
            aura_effects.append(DynamicSpellEffect(self.hook_handler, addr))

        return aura_effects

    # TODO: add this class
    # async def shadow_effects(self) -> class SharedPointer<class ShadowSpellTrackingData>:
    #     return await self.read_value_from_member("m_shadowEffects", "class SharedPointer<class ShadowSpellTrackingData>")

    async def shadow_spell_effects(self) -> List[DynamicSpellEffect]:
        shadow_spell_effects = []
        for addr in await self.read_linked_list(504):
            shadow_spell_effects.append(DynamicSpellEffect(self.hook_handler, addr))

        return shadow_spell_effects

    async def death_activated_effects(self) -> List[DynamicSpellEffect]:
        death_activated_effects = []
        for addr in await self.read_shared_linked_list(520):
            death_activated_effects.append(DynamicSpellEffect(self.hook_handler, addr))

        return death_activated_effects

    # note: these are actually DelaySpellEffects
    async def delay_cast_effects(self) -> List[DynamicSpellEffect]:
        delay_cast_effects = []
        for addr in await self.read_linked_list(536):
            delay_cast_effects.append(DynamicSpellEffect(self.hook_handler, addr))

        return delay_cast_effects

    async def polymorph_spell_template_id(self) -> int:
        return await self.read_value_from_member("m_polymorphSpellTemplateID", Primitive.uint32)

    async def write_polymorph_spell_template_id(self, polymorph_spell_template_id: int):
        await self.write_value_to_member("m_polymorphSpellTemplateID", polymorph_spell_template_id, Primitive.uint32)

    async def side(self) -> str:
        return await self.read_string_from_offset(self._member_offset("m_side"))

    async def write_side(self, side: str):
        await self.write_string_to_offset(self._member_offset("m_side"), side)

    async def shadow_spells_disabled(self) -> bool:
        return await self.read_value_from_member("m_shadowSpellsDisabled", Primitive.bool)

    async def write_shadow_spells_disabled(self, shadow_spells_disabled: bool):
        await self.write_value_to_member("m_shadowSpellsDisabled", shadow_spells_disabled, Primitive.bool)

    async def ignore_spells_pvp_only_flag(self) -> bool:
        return await self.read_value_from_member("m_ignoreSpellsPvPOnlyFlag", Primitive.bool)

    async def write_ignore_spells_pvp_only_flag(self, ignore_spells_pvp_only_flag: bool):
        await self.write_value_to_member("m_ignoreSpellsPvPOnlyFlag", ignore_spells_pvp_only_flag, Primitive.bool)

    async def ignore_spells_pve_only_flag(self) -> bool:
        return await self.read_value_from_member("m_ignoreSpellsPvEOnlyFlag", Primitive.bool)

    async def write_ignore_spells_pve_only_flag(self, ignore_spells_pvp_only_flag: bool):
        await self.write_value_to_member("m_ignoreSpellsPvEOnlyFlag", ignore_spells_pvp_only_flag, Primitive.bool)

    async def boss_mob(self) -> bool:
        # we use the npc template instead if possible
        templ = await self.fetch_npc_behavior_template()
        if templ is None:
            # The offset isn't accurate enough for our purposes, but we can fall back to it
            return await self.read_value_from_member("m_bossMob", Primitive.bool)
        return await templ.mob_title() == NpcBehaviorTemplateTitleType.boss

    async def hide_pvp_enemy_chat(self) -> bool:
        return await self.read_value_from_member("m_hidePVPEnemyChat", Primitive.bool)

    async def write_hide_pvp_enemy_chat(self, hide_pvp_enemy_chat: bool):
        await self.write_value_to_member("m_hidePVPEnemyChat", hide_pvp_enemy_chat, Primitive.bool)

    async def combat_trigger_ids(self) -> int:
        return await self.read_value_from_member("m_combatTriggerIDs", Primitive.int32)

    async def write_combat_trigger_ids(self, combat_trigger_ids: int):
        await self.write_value_to_member("m_combatTriggerIDs", combat_trigger_ids, Primitive.int32)

    async def backlash(self) -> int:
        return await self.read_value_from_member("m_backlash", Primitive.int32)

    async def write_backlash(self, backlash: int):
        await self.write_value_to_member("m_backlash", backlash, Primitive.int32)

    async def past_backlash(self) -> int:
        return await self.read_value_from_member("m_pastBacklash", Primitive.int32)

    async def write_past_backlash(self, past_backlash: int):
        await self.write_value_to_member("m_pastBacklash", past_backlash, Primitive.int32)

    async def shadow_creature_level(self) -> int:
        return await self.read_value_from_member("m_shadowCreatureLevel", Primitive.int32)

    async def write_shadow_creature_level(self, shadow_creature_level: int):
        await self.write_value_to_member("m_shadowCreatureLevel", shadow_creature_level, Primitive.int32)

    async def past_shadow_creature_level(self) -> int:
        return await self.read_value_from_member("m_pastShadowCreatureLevel", Primitive.int32)

    async def write_past_shadow_creature_level(self, past_shadow_creature_level: int):
        await self.write_value_to_member("m_pastShadowCreatureLevel", past_shadow_creature_level, Primitive.int32)

    async def shadow_creature_level_count(self) -> int:
        return await self.read_value_from_offset(760, Primitive.int32)

    async def write_shadow_creature_level_count(self, shadow_creature_level_count: int):
        await self.write_value_to_member("m_shadowCreatureLevelCount", shadow_creature_level_count, Primitive.int32)

    async def intercept_effect(self) -> Optional[DynamicSpellEffect]:
        addr = await self.read_value_from_member("m_interceptEffect", Primitive.int64)

        if addr == 0:
            return None

        return DynamicSpellEffect(self.hook_handler, addr)

    async def rounds_since_shadow_pip(self) -> int:
        return await self.read_value_from_member("m_roundsSinceShadowPip", Primitive.int32)

    async def write_rounds_since_shadow_pip(self, rounds_since_shadow_pip: int):
        await self.write_value_to_member("m_roundsSinceShadowPip", rounds_since_shadow_pip, Primitive.int32)

    async def polymorph_effect(self) -> Optional[DynamicSpellEffect]:
        addr = await self.read_value_from_member("m_polymorphEffect", Primitive.int64)

        if addr == 0:
            return None

        return DynamicSpellEffect(self.hook_handler, addr)

    async def confused(self) -> int:
        return await self.read_value_from_member("m_confused", Primitive.int32)

    async def write_confused(self, confused: int):
        await self.write_value_to_member("m_confused", confused, Primitive.int32)

    async def confusion_trigger(self) -> int:
        return await self.read_value_from_member("m_confusionTrigger", Primitive.int32)

    async def write_confusion_trigger(self, confusion_trigger: int):
        await self.write_value_to_member("m_confusionTrigger", confusion_trigger, Primitive.int32)

    async def confusion_display(self) -> bool:
        return await self.read_value_from_member("m_confusionDisplay", Primitive.bool)

    async def write_confusion_display(self, confusion_display: bool):
        await self.write_value_to_member("m_confusionDisplay", confusion_display, Primitive.bool)

    async def confused_target(self) -> bool:
        return await self.read_value_from_member("m_confusedTarget", Primitive.bool)

    async def write_confused_target(self, confused_target: bool):
        await self.write_value_to_member("m_confusedTarget", confused_target, Primitive.bool)

    async def untargetable(self) -> bool:
        return await self.read_value_from_member("m_untargetable", Primitive.bool)

    async def write_untargetable(self, untargetable: bool):
        await self.write_value_to_member("m_untargetable", untargetable, Primitive.bool)

    async def untargetable_rounds(self) -> int:
        return await self.read_value_from_member("m_untargetableRounds", Primitive.int32)

    async def write_untargetable_rounds(self, untargetable_rounds: int):
        await self.write_value_to_member("m_untargetableRounds", untargetable_rounds, Primitive.int32)

    async def restricted_target(self) -> bool:
        return await self.read_value_from_member("m_restrictedTarget", Primitive.bool)

    async def write_restricted_target(self, restricted_target: bool):
        await self.write_value_to_member("m_restrictedTarget", restricted_target, Primitive.bool)

    async def exit_combat(self) -> bool:
        return await self.read_value_from_member("m_exitCombat", Primitive.bool)

    async def write_exit_combat(self, exit_combat: bool):
        await self.write_value_to_member("m_exitCombat", exit_combat, Primitive.bool)

    async def stunned_display(self) -> bool:
        return await self.read_value_from_member("m_stunnedDisplay", Primitive.bool)

    async def write_stunned_display(self, stunned_display: bool):
        await self.write_value_to_member("m_stunnedDisplay", stunned_display, Primitive.bool)

    async def mindcontrolled_display(self) -> bool:
        return await self.read_value_from_member("m_mindcontrolledDisplay", Primitive.bool)

    async def write_mindcontrolled_display(self, mindcontrolled_display: bool):
        await self.write_value_to_member("m_mindcontrolledDisplay", mindcontrolled_display, Primitive.bool)

    async def auto_pass(self) -> bool:
        return await self.read_value_from_member("m_autoPass", Primitive.bool)

    async def write_auto_pass(self, auto_pass: bool):
        await self.write_value_to_member("m_autoPass", auto_pass, Primitive.bool)

    async def vanish(self) -> bool:
        return await self.read_value_from_member("m_vanish", Primitive.bool)

    async def write_vanish(self, vanish: bool):
        await self.write_value_to_member("m_vanish", vanish, Primitive.bool)

    async def my_team_turn(self) -> bool:
        return await self.read_value_from_member("m_myTeamTurn", Primitive.bool)

    async def write_my_team_turn(self, my_team_turn: bool):
        await self.write_value_to_member("m_myTeamTurn", my_team_turn, Primitive.bool)

    async def need_to_clean_auras(self) -> bool:
        return await self.read_value_from_member("m_needToCleanAuras", Primitive.bool)

    async def write_need_to_clean_auras(self, need_to_clean_auras: bool):
        await self.write_value_to_member("m_needToCleanAuras", need_to_clean_auras, Primitive.bool)

    async def planning_phase_pip_aquired_type(self) -> PipAquiredByEnum:
        return await self.read_enum(824, PipAquiredByEnum)

    async def write_planning_phase_pip_aquired_type(self, planning_phase_pip_aquired_type: PipAquiredByEnum):
        await self.write_enum(824, planning_phase_pip_aquired_type)

    # async def cheat_settings(self) -> class SharedPointer<class CombatCheatSettings>:
    #     return await self.read_value_from_member("m_cheatSettings", "class SharedPointer<class CombatCheatSettings>")

    async def is_monster(self) -> int:
        return await self.read_value_from_member("m_minionSubCircle", Primitive.uint32)

    async def write_is_monster(self, is_monster: int):
        await self.write_value_to_member("m_isMonster", is_monster, Primitive.uint32)

    # async def weapon_nif_sound_list(self) -> class SharedPointer<class SpellNifSoundOverride>:
    #     return await self.read_value_from_member("m_weaponNifSoundList", "class SharedPointer<class SpellNifSoundOverride>")

    async def pet_combat_trigger(self) -> int:
        return await self.read_value_from_member("m_petCombatTrigger", Primitive.int32)

    async def write_pet_combat_trigger(self, pet_combat_trigger: int):
        await self.write_value_to_member("m_petCombatTrigger", pet_combat_trigger, Primitive.int32)

    async def pet_combat_trigger_target(self) -> int:
        return await self.read_value_from_member("m_petCombatTriggerTarget", Primitive.int32)

    async def write_pet_combat_trigger_target(self, pet_combat_trigger_target: int):
        await self.write_value_to_member("m_petCombatTriggerTarget", pet_combat_trigger_target, Primitive.int32)

    async def shadow_pip_rate_threshold(self) -> float:
        return await self.read_value_from_member("m_shadowPipRateThreshold", Primitive.float32)

    async def write_shadow_pip_rate_threshold(self, shadow_pip_rate_threshold: float):
        await self.write_value_to_member("m_shadowPipRateThreshold", shadow_pip_rate_threshold, Primitive.float32)

    async def base_spell_damage(self) -> int:
        return await self.read_value_from_member("m_baseSpellDamage", Primitive.int32)

    async def write_base_spell_damage(self, base_spell_damage: int):
        await self.write_value_to_member("m_baseSpellDamage", base_spell_damage, Primitive.int32)

    async def stat_damage(self) -> float:
        return await self.read_value_from_member("m_statDamage", Primitive.float32)

    async def write_stat_damage(self, stat_damage: float):
        await self.write_value_to_member("m_statDamage", stat_damage, Primitive.float32)

    async def stat_resist(self) -> float:
        return await self.read_value_from_member("m_statResist", Primitive.float32)

    async def write_stat_resist(self, stat_resist: float):
        await self.write_value_to_member("m_statResist", stat_resist, Primitive.float32)

    async def stat_pierce(self) -> float:
        return await self.read_value_from_member("m_statPierce", Primitive.float32)

    async def write_stat_pierce(self, stat_pierce: float):
        await self.write_value_to_member("m_statPierce", stat_pierce, Primitive.float32)

    async def mob_level(self) -> int:
        return await self.read_value_from_member("m_mobLevel", Primitive.int32)

    async def write_mob_level(self, mob_level: int):
        await self.write_value_to_member("m_mobLevel", mob_level, Primitive.int32)

    async def player_time_updated(self) -> bool:
        return await self.read_value_from_member("m_bPlayerTimeUpdated", Primitive.bool)

    async def write_player_time_updated(self, player_time_updated: bool):
        await self.write_value_to_member("m_bPlayerTimeUpdated", player_time_updated, Primitive.bool)

    async def player_time_eliminated(self) -> bool:
        return await self.read_value_from_member("m_bPlayerTimeEliminated", Primitive.bool)

    async def write_player_time_eliminated(self, player_time_eliminated: bool):
        await self.write_value_to_member("m_bPlayerTimeEliminated", player_time_eliminated, Primitive.bool)

    async def player_time_warning(self) -> bool:
        return await self.read_value_from_member("m_bPlayerTimeWarning", Primitive.bool)

    async def write_player_time_warning(self, player_time_warning: bool):
        await self.write_value_to_member("m_bPlayerTimeWarning", player_time_warning, Primitive.bool)

    async def deck_fullness(self) -> float:
        return await self.read_value_from_member("m_deckFullness", Primitive.float32)

    async def write_deck_fullness(self, deck_fullness: float):
        await self.write_value_to_member("m_deckFullness", deck_fullness, Primitive.float32)

    async def archmastery_points(self) -> float:
        return await self.read_value_from_member("m_archmasteryPoints", Primitive.float32)

    async def write_archmastery_points(self, archmastery_points: float):
        await self.write_value_to_member("m_archmasteryPoints", archmastery_points, Primitive.float32)

    async def max_archmastery_points(self) -> float:
        return await self.read_value_from_member("m_maxArchmasteryPoints", Primitive.float32)

    async def write_max_archmastery_points(self, max_archmastery_points: float):
        await self.write_value_to_member("m_maxArchmasteryPoints", max_archmastery_points, Primitive.float32)

    async def archmastery_school(self) -> int:
        return await self.read_value_from_member("m_archmasterySchool", Primitive.uint32)

    async def write_archmastery_school(self, archmastery_school: int):
        await self.write_value_to_member("m_archmasterySchool", archmastery_school, Primitive.uint32)

    async def archmastery_flags(self) -> int:
        return await self.read_value_from_member("m_archmasteryFlags", Primitive.uint32)

    async def write_archmastery_flags(self, archmastery_flags: int):
        await self.write_value_to_member("m_archmasteryFlags", archmastery_flags, Primitive.uint32)
        
    async def shadow_pact_target(self) -> int:
        return await self.read_value_from_member("m_shadowPactTarget", Primitive.int32)
    
    async def write_shadow_pact_target(self, shadow_pact_target: int):
        await self.write_value_to_member("m_shadowPactTarget", shadow_pact_target, Primitive.int32)

    async def aura_caster_sc(self) -> int:
        return await self.read_value_from_member("m_auraCasterSC", Primitive.int32)

    async def write_aura_caster_sc(self, aura_caster_sc: int):
        await self.write_value_to_member("m_auraCasterSC", aura_caster_sc, Primitive.int32)

    async def aura_round(self) -> int:
        return await self.read_value_from_member("m_auraRound", Primitive.int32)

    async def write_aura_round(self, aura_round: int):
        await self.write_value_to_member("m_auraRound", aura_round, Primitive.int32)

class DynamicCombatParticipant(DynamicMemoryObject, CombatParticipant):
    pass