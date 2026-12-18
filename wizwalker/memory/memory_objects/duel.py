from typing import List, Optional

from wizwalker.errors import MemoryReadError
from wizwalker.utils import XYZ
from wizwalker.memory import HookHandler
from wizwalker.memory.memory_object import Primitive, PropertyClass, DynamicMemoryObject
from .combat_participant import DynamicCombatParticipant
from .enums import DuelExecutionOrder, DuelPhase, SigilInitiativeSwitchMode
from .combat_resolver import DynamicCombatResolver


# TODO: add m_gameEffectInfo and friends, and fix offsets
class Duel(PropertyClass):
    WIZ_TYPE = "Duel"
    async def read_base_address(self) -> int:
        raise NotImplementedError()

    async def participant_list(self,) -> List[DynamicCombatParticipant]:
        pointers = await self.read_shared_vector(80)

        participants = []
        for addr in pointers:
            participants.append(DynamicCombatParticipant(self.hook_handler, addr))

        return participants

    # TODO: need to add new type
    # async def dynamicTeams offset=104
        #"class SharedPointer<class DynamicSigilInstance>"
    async def dynamic_turn(self) -> int:
        return await self.read_value_from_member("m_dynamicTurn", Primitive.uint32)

    async def write_dynamic_turn(self, dynamic_turn: int):
        await self.write_value_to_member("m_dynamicTurn", dynamic_turn, Primitive.uint32)

    async def dynamic_turn_subcircles(self) -> int:
        return await self.read_value_from_member("m_dynamicTurnSubcircles", Primitive.uint32)

    async def write_dynamic_turn_subcircle(self, dynamic_turn_subcircle: int):
        await self.write_value_to_member("m_dynamicTurnSubcircles", dynamic_turn_subcircle, Primitive.uint32)

    async def dynamic_turn_counter(self) -> int:
        return await self.read_value_from_member("m_dynamicTurnCounter", Primitive.int32)

    async def write_dynamic_turn_counter(self, dynamic_turn_counter: int):
        await self.write_value_to_member("m_dynamicTurnCounter", dynamic_turn_counter, Primitive.int32)

    async def duel_id_full(self) -> int:
        return await self.read_value_from_member("m_duelID.m_full", Primitive.uint64)

    async def write_duel_id_full(self, duel_id_full: int):
        await self.write_value_to_member("m_duelID.m_full", duel_id_full, Primitive.uint64)

    async def planning_timer(self) -> float:
        return await self.read_value_from_member("m_planningTimer", Primitive.float32)

    async def write_planning_timer(self, planning_timer: float):
        await self.write_value_to_member("m_planningTimer", planning_timer, Primitive.float32)

    async def position(self) -> XYZ:
        return await self.read_xyz(148)

    async def write_position(self, position: XYZ):
        await self.write_xyz(148, position)

    async def yaw(self) -> float:
        return await self.read_value_from_member("m_yaw", Primitive.float32)

    async def write_yaw(self, yaw: float):
        await self.write_value_to_member("m_yaw", yaw, Primitive.float32)

    async def disable_timer(self) -> bool:
        return await self.read_value_from_member("m_disableTimer", Primitive.bool)

    async def write_disable_timer(self, disable_timer: bool):
        await self.write_value_to_member("m_disableTimer", disable_timer, Primitive.bool)

    async def tutorial_mode(self) -> bool:
        return await self.read_value_from_member("m_tutorialMode", Primitive.bool)

    async def write_tutorial_mode(self, tutorial_mode: bool):
        await self.write_value_to_member("m_tutorialMode", tutorial_mode, Primitive.bool)

    async def first_team_to_act(self) -> int:
        return await self.read_value_from_member("m_firstTeamToAct", Primitive.int32)

    async def write_first_team_to_act(self, first_team_to_act: int):
        await self.write_value_to_member("m_firstTeamToAct", first_team_to_act, Primitive.int32)

    async def combat_resolver(self) -> Optional[DynamicCombatResolver]:
        addr = await self.read_value_from_member("m_combatResolver", Primitive.int64)

        if addr == 0:
            return None

        return DynamicCombatResolver(self.hook_handler, addr)

    async def pvp(self) -> bool:
        return await self.read_value_from_member("m_bPVP", Primitive.bool)

    async def write_pvp(self, pvp: bool):
        await self.write_value_to_member("m_bPVP", pvp, Primitive.bool)

    async def battleground(self) -> bool:
        return await self.read_value_from_member("m_bBattleground", Primitive.bool)

    async def write_battleground(self, b_battleground: bool):
        await self.write_value_to_member("m_bBattleground", b_battleground, Primitive.bool)

    async def raid(self) -> bool:
        return await self.read_value_from_member("m_bRaid", Primitive.bool)

    async def write_raid(self, raid: bool):
        await self.write_value_to_member("m_bRaid", raid, Primitive.bool)

    async def round_num(self) -> int:
        return await self.read_value_from_member("m_roundNum", Primitive.int32)

    async def write_round_num(self, round_num: int):
        await self.write_value_to_member("m_roundNum", round_num, Primitive.int32)

    async def execution_phase_timer(self) -> float:
        return await self.read_value_from_member("m_executionPhaseTimer", Primitive.float32)

    async def write_execution_phase_timer(self, execution_phase_timer: float):
        await self.write_value_to_member("m_executionPhaseTimer", execution_phase_timer, Primitive.float32)

    # note: this seems to be unused
    # async def execution_phase_combat_actions(self) -> class CombatAction:
    #     return await self.read_value_from_member("m_executionPhaseCombatActions", "class CombatAction")

    # note: this also seems to be unused
    # async def sigil_actions(self) -> class CombatAction:
    #     return await self.read_value_from_member("m_sigilActions", "class CombatAction")

    # async def shadow_pip_rule(self) -> class SharedPointer<class ShadowPipRule>:
    #     return await self.read_value_from_member("m_shadowPipRule", "class SharedPointer<class ShadowPipRule>")

    # async def game_object_anim_state_tracker(self) -> class GameObjectAnimStateTracker:
    #     return await self.read_value_from_member("m_gameObjectAnimStateTracker", "class GameObjectAnimStateTracker")

    async def duel_phase(self) -> DuelPhase:
        return await self.read_enum(196, DuelPhase)

    async def write_duel_phase(self, duel_phase: DuelPhase):
        await self.write_enum(196, duel_phase)

    # async def duel_modifier(self) -> class SharedPointer<class DuelModifier>:
    #     return await self.read_value_from_member("m_duelModifier", "class SharedPointer<class DuelModifier>")

    async def initiative_switch_mode(self) -> SigilInitiativeSwitchMode:
        return await self.read_enum(384, SigilInitiativeSwitchMode)

    async def write_initiative_switch_mode(self, initiative_switch_mode: SigilInitiativeSwitchMode):
        await self.write_enum(384, initiative_switch_mode)

    async def initiative_switch_rounds(self) -> int:
        return await self.read_value_from_member("m_initiativeSwitchRounds", Primitive.int32)

    async def write_initiative_switch_rounds(self, initiative_switch_rounds: int):
        await self.write_value_to_member("m_initiativeSwitchRounds", initiative_switch_rounds, Primitive.int32)

    # async def combat_rules(self) -> class SharedPointer<class CombatRule>:
    #     return await self.read_value_from_member("m_combatRules", "class SharedPointer<class CombatRule>")

    # async def game_effect_info(self) -> class SharedPointer<class GameEffectInfo>:
    #     return await self.read_value_from_member("m_gameEffectInfo", "class SharedPointer<class GameEffectInfo>")

    # async def stat_effects(self) -> class SharedPointer<class GameEffectContainer>:
    #     return await self.read_value_from_member("m_pStatEffects", "class SharedPointer<class GameEffectContainer>")

    # async def alternate_turn_combat_rule(self) -> class SharedPointer<class AlternateTurnsCombatRule>:
    #     return await self.read_value_from_member("m_alternateTurnCombatRule", "class SharedPointer<class AlternateTurnsCombatRule>")

    async def alt_turn_counter(self) -> int:
        return await self.read_value_from_member("m_altTurnCounter", Primitive.int32)

    async def write_alt_turn_counter(self, alt_turn_counter: int):
        await self.write_value_to_member("m_altTurnCounter", alt_turn_counter, Primitive.int32)

    async def original_first_team_to_act(self) -> int:
        return await self.read_value_from_member("m_originalFirstTeamToAct", Primitive.int32)

    async def write_original_first_team_to_act(self, original_first_team_to_act: int):
        await self.write_value_to_member("m_originalFirstTeamToAct", original_first_team_to_act, Primitive.int32)

    async def execution_order(self) -> DuelExecutionOrder:
        return await self.read_enum(528, DuelExecutionOrder)

    async def write_execution_order(self, execution_order: DuelExecutionOrder):
        await self.write_enum(528, execution_order)

    async def no_henchmen(self) -> bool:
        return await self.read_value_from_member("m_noHenchmen", Primitive.bool)

    async def write_no_henchmen(self, no_henchmen: bool):
        await self.write_value_to_member("m_noHenchmen", no_henchmen, Primitive.bool)

    async def spell_truncation(self) -> bool:
        return await self.read_value_from_member("m_SpellTruncation", Primitive.bool)

    async def write_spell_truncation(self, spell_truncation: bool):
        await self.write_value_to_member("m_SpellTruncation", spell_truncation, Primitive.bool)

    async def shadow_threshold_factor(self) -> float:
        return await self.read_value_from_member("m_shadowThresholdFactor", Primitive.float32)

    async def write_shadow_threshold_factor(self, shadow_threshold_factor: float):
        await self.write_value_to_member("m_shadowThresholdFactor", shadow_threshold_factor, Primitive.float32)

    async def shadow_pip_rating_factor(self) -> float:
        return await self.read_value_from_member("m_shadowPipRatingFactor", Primitive.float32)

    async def write_shadow_pip_rating_factor(self, shadow_pip_rating_factor: float):
        await self.write_value_to_member("m_shadowPipRatingFactor", shadow_pip_rating_factor, Primitive.float32)

    async def default_shadow_pip_rating(self) -> float:
        return await self.read_value_from_member("m_defaultShadowPipRating", Primitive.float32)

    async def write_default_shadow_pip_rating(self, default_shadow_pip_rating: float):
        await self.write_value_to_member("m_defaultShadowPipRating", default_shadow_pip_rating, Primitive.float32)

    async def shadow_pip_threshold_team0(self) -> float:
        return await self.read_value_from_member("m_shadowPipThresholdTeam0", Primitive.float32)

    async def write_shadow_pip_threshold_team0(self, shadow_pip_threshold_team0: float):
        await self.write_value_to_member("m_shadowPipThresholdTeam0", shadow_pip_threshold_team0, Primitive.float32)

    async def shadow_pip_threshold_team1(self) -> float:
        return await self.read_value_from_member("m_shadowPipThresholdTeam1", Primitive.float32)

    async def write_shadow_pip_threshold_team1(self, shadow_pip_threshold_team1: float):
        await self.write_value_to_member("m_shadowPipThresholdTeam1", shadow_pip_threshold_team1, Primitive.float32)

    async def duel(self) -> bool:
        return await self.read_value_from_member("m_maxArchmasteryTeam0", Primitive.bool)

    async def write_duel(self, duel: bool):
        await self.write_value_to_member("m_maxArchmasteryTeam0", duel, Primitive.bool)

    #async def max_archmastery(self) -> float:
    #   return await self.read_value_from_member("m_maxArchmasteryTeam1", Primitive.float32)

    async def scalar_damage(self) -> float:
        return await self.read_value_from_member("m_scalarDamage", Primitive.float32)

    async def write_scalar_damage(self, scalar_damage: float):
        await self.write_value_to_member("m_scalarDamage", scalar_damage, Primitive.float32)

    async def scalar_resist(self) -> float:
        return await self.read_value_from_member("m_scalarResist", Primitive.float32)

    async def write_scalar_resist(self, scalar_resist: float):
        await self.write_value_to_member("m_scalarResist", scalar_resist, Primitive.float32)

    async def scalar_pierce(self) -> float:
        return await self.read_value_from_member("m_scalarPierce", Primitive.float32)

    async def write_scalar_pierce(self, scalar_pierce: float):
        await self.write_value_to_member("m_scalarPierce", scalar_pierce, Primitive.float32)

    async def damage_limit(self) -> float:
        return await self.read_value_from_member("m_damageLimit", Primitive.float32)

    async def write_damage_limit(self, damage_limit: float):
        await self.write_value_to_member("m_damageLimit", damage_limit, Primitive.float32)

    # TODO 2.0: this d_ shouldn't be here
    async def d_k0(self) -> float:
        return await self.read_value_from_member("m_dK0", Primitive.float32)

    async def write_d_k0(self, d_k0: float):
        await self.write_value_to_member("m_dK0", d_k0, Primitive.float32)

    async def d_n0(self) -> float:
        return await self.read_value_from_member("m_dN0", Primitive.float32)

    async def write_d_n0(self, d_n0: float):
        await self.write_value_to_member("m_dN0", d_n0, Primitive.float32)

    async def resist_limit(self) -> float:
        return await self.read_value_from_member("m_resistLimit", Primitive.float32)

    async def write_resist_limit(self, resist_limit: float):
        await self.write_value_to_member("m_resistLimit", resist_limit, Primitive.float32)

    async def r_k0(self) -> float:
        return await self.read_value_from_member("m_rK0", Primitive.float32)

    async def write_r_k0(self, r_k0: float):
        await self.write_value_to_member("m_rK0", r_k0, Primitive.float32)

    async def r_n0(self) -> float:
        return await self.read_value_from_member("m_rN0", Primitive.float32)

    async def write_r_n0(self, r_n0: float):
        await self.write_value_to_member("m_rN0", r_n0, Primitive.float32)

    async def full_party_group(self) -> bool:
        return await self.read_value_from_member("m_fullPartyGroup", Primitive.bool)

    async def write_full_party_group(self, full_party_group: bool):
        await self.write_value_to_member("m_fullPartyGroup", full_party_group, Primitive.bool)

    async def match_timer(self) -> float:
        return await self.read_value_from_member("m_matchTimer", Primitive.float32)

    async def write_match_timer(self, match_timer: float):
        await self.write_value_to_member("m_matchTimer", match_timer, Primitive.float32)

    async def bonus_time(self) -> int:
        return await self.read_value_from_member("m_bonusTime", Primitive.int32)

    async def write_bonus_time(self, bonus_time: int):
        await self.write_value_to_member("m_bonusTime", bonus_time, Primitive.int32)

    async def pass_penalty(self) -> int:
        return await self.read_value_from_member("m_passPenalty", Primitive.int32)

    async def write_pass_penalty(self, pass_penalty: int):
        await self.write_value_to_member("m_passPenalty", pass_penalty, Primitive.int32)

    async def yellow_time(self) -> int:
        return await self.read_value_from_member("m_yellowTime", Primitive.int32)

    async def write_yellow_time(self, yellow_time: int):
        await self.write_value_to_member("m_yellowTime", yellow_time, Primitive.int32)

    async def red_time(self) -> int:
        return await self.read_value_from_member("m_redTime", Primitive.int32)

    async def write_red_time(self, red_time: int):
        await self.write_value_to_member("m_redTime", red_time, Primitive.int32)

    async def min_turn_time(self) -> int:
        return await self.read_value_from_member("m_minTurnTime", Primitive.int32)

    async def write_min_turn_time(self, min_turn_time: int):
        await self.write_value_to_member("m_minTurnTime", min_turn_time, Primitive.int32)

    async def is_player_timed_duel(self) -> bool:
        return await self.read_value_from_member("m_bIsPlayerTimedDuel", Primitive.bool)

    async def write_is_player_timed_duel(self, is_player_timed_duel: bool):
        await self.write_value_to_member("m_bIsPlayerTimedDuel", is_player_timed_duel, Primitive.bool)

    async def hide_noncombatant_distance(self) -> float:
        return await self.read_value_from_member("m_hideNoncombatantDistance", Primitive.float32)

    async def write_hide_noncombatant_distance(self, hide_noncombatant_distance: float):
        await self.write_value_to_member("m_hideNoncombatantDistance", hide_noncombatant_distance, Primitive.float32)


class DynamicDuel(DynamicMemoryObject, Duel):
    pass


class CurrentDuel(Duel):
    def __init__(self, hook_handler: HookHandler):
        super().__init__(hook_handler)
        self._duel_manager_addr = None

    async def read_base_address(self) -> int:
        if not self._duel_manager_addr:
            mov_instruction_addr = await self.hook_handler.pattern_scan(
                rb".......\xE8....\x90.......\x48\x85\xC9\x74.\x0F\x28\x45",
                module="WizardGraphicalClient.exe"
            )
            rip_offset = await self.hook_handler.read_typed(
                mov_instruction_addr + 3, Primitive.int32
            )
            self._duel_manager_addr = mov_instruction_addr + 7 + rip_offset
        # avoid circular import
        from .client_duel_manager import DynamicClientDuelManager
        while True: # sometimes this can go wrong thanks to bad timing
            duel_manager = DynamicClientDuelManager(self.hook_handler, await self.read_typed(self._duel_manager_addr, Primitive.int64))
            try:
                for duel in (await duel_manager.duelmap()).values():
                    for part in await duel.participant_list():
                        if await part.owner_id_full() == await self.hook_handler.client.client_object.global_id_full():
                            return await duel.read_base_address()
                return 0 # we succeeded but aren't in a duel
            except (ValueError, MemoryReadError):
                pass # if something else happens we want it to fail

    async def duel_phase(self) -> DuelPhase:
        try:
            return await super().duel_phase()
        except MemoryReadError:
            return DuelPhase.ended
