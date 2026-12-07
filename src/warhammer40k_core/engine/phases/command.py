from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine import command_battle_shock_candidates as _cbsc
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockForcedTestContext,
    BattleShockHookRegistry,
)
from warhammer40k_core.engine.battle_shock_resolution import (
    BattleShockPassedStatePolicy,
    apply_battle_shock_reroll_resolution_decision,
    is_battle_shock_reroll_request,
    record_battle_shock_result_and_outcome_events,
    resolve_battle_shock_test_with_optional_reroll,
)
from warhammer40k_core.engine.battle_shock_test_service import (
    BattleShockTestRuntime,
    materialize_battle_shock_test_request,
)
from warhammer40k_core.engine.command_abilities import resolve_command_abilities
from warhammer40k_core.engine.command_battle_shock_history import (
    COMMAND_BATTLE_SHOCK_REROLL_SOURCE_KIND,
    ordered_completed_command_battle_shock_results,
    record_command_battle_shock_snapshot,
    validate_command_battle_shock_completion_authority,
    validate_command_battle_shock_snapshot_authority,
)
from warhammer40k_core.engine.command_battle_shock_phase_authority import (
    battle_shock_result_base_payload,
    resolve_candidate_order,
    unsupported_candidate_status,
)
from warhammer40k_core.engine.command_phase_start_authority import (
    resolve_command_phase_start_boundary,
)
from warhammer40k_core.engine.command_phase_start_hooks import (
    COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND,
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    CommandPhaseStartHookRegistry,
    CommandPhaseStartNestedResultContext,
    CommandPhaseStartResultContext,
)
from warhammer40k_core.engine.command_points import (
    CommandPhaseStep,
    CommandPointGainStatus,
    CommandPointSourceKind,
    CommandPointSpendStatus,
)
from warhammer40k_core.engine.command_step_authority import (
    command_step_state as _command_step_state,
)
from warhammer40k_core.engine.command_step_authority import (
    ensure_command_step_state as _ensure_command_step_state,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DICE_REROLL_DECISION_TYPE, DiceRollManager
from warhammer40k_core.engine.effects import PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.events import RuntimeContentEventIndex
from warhammer40k_core.engine.game_state import (
    GameState,
    SecondaryMissionMode,
    TacticalSecondaryDraw,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.phases.command_battle_shock_rerolls import (
    apply_battle_shock_reroll_decision,
    invalid_command_battle_shock_reroll_status,
)
from warhammer40k_core.engine.reaction_queue import ReactionQueue
from warhammer40k_core.engine.rules_units import (
    rules_unit_is_battle_shocked,
    rules_unit_views_from_armies,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.scoring import (
    SecondaryMissionCardMode,
    SecondaryMissionCardState,
    SecondaryMissionCardStatus,
)
from warhammer40k_core.engine.stratagem_catalog import eleventh_edition_stratagem_index
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.stratagems import (
    CORE_INSANE_BRAVERY_HANDLER_ID,
    CORE_NEW_ORDERS_HANDLER_ID,
    StratagemCatalogIndex,
    StratagemEligibilityContext,
    create_stratagem_use_decision_request,
    is_command_reroll_decision_request,
    request_stratagem_target_proposal,
    stratagem_decline_option,
    stratagem_target_proposal_from_index,
    stratagem_use_options_for_handler_from_index,
    stratagem_window_declined_for_context,
)
from warhammer40k_core.engine.stratagems_requests import request_phase_preselection_stratagem
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
)
from warhammer40k_core.engine.turn_start_engagement import (
    record_turn_start_engagement_snapshot,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_command_phase_2026_08,
)

_battle_shock_result_base_payload = battle_shock_result_base_payload
_resolve_command_battle_shock_candidate_order = resolve_candidate_order
_unsupported_command_battle_shock_candidate_status = unsupported_candidate_status

TACTICAL_SECONDARY_DRAW_DECISION_TYPE = "draw_tactical_secondary_missions"
TACTICAL_SECONDARY_REPLACEMENT_DECISION_TYPE = "replace_tactical_secondary_mission"
TACTICAL_SECONDARY_REPLACEMENT_DECLINE_OPTION_ID = "decline_tactical_secondary_replacement"
EVENT_COMPANION_MISSION_PACK_ID = "11e-warhammer-event-companion-2026-07"


def _empty_ability_indexes() -> Mapping[str, AbilityCatalogIndex]:
    return MappingProxyType({})


@dataclass(frozen=True, slots=True)
class CommandPhaseHandler:
    ruleset_descriptor: RulesetDescriptor | None = None
    army_catalog: ArmyCatalog | None = None
    stratagem_index: StratagemCatalogIndex = field(default_factory=eleventh_edition_stratagem_index)
    stratagem_cost_modifier_registry: StratagemCostModifierRegistry = field(
        default_factory=StratagemCostModifierRegistry.empty
    )
    battle_shock_hooks: BattleShockHookRegistry = field(
        default_factory=BattleShockHookRegistry.empty
    )
    command_phase_start_hooks: CommandPhaseStartHookRegistry = field(
        default_factory=CommandPhaseStartHookRegistry.empty
    )
    runtime_modifier_registry: RuntimeModifierRegistry = field(
        default_factory=RuntimeModifierRegistry.empty
    )
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex] = field(
        default_factory=_empty_ability_indexes
    )
    runtime_event_index: RuntimeContentEventIndex = field(
        default_factory=RuntimeContentEventIndex.empty
    )

    def __post_init__(self) -> None:
        if type(self.runtime_event_index) is not RuntimeContentEventIndex:
            raise GameLifecycleError("CommandPhaseHandler runtime_event_index must be an index.")
        if type(self.stratagem_index) is not StratagemCatalogIndex:
            raise GameLifecycleError("CommandPhaseHandler stratagem_index must be an index.")
        if type(self.stratagem_cost_modifier_registry) is not StratagemCostModifierRegistry:
            raise GameLifecycleError(
                "CommandPhaseHandler stratagem_cost_modifier_registry must be a registry."
            )
        if type(self.battle_shock_hooks) is not BattleShockHookRegistry:
            raise GameLifecycleError("CommandPhaseHandler battle_shock_hooks must be a registry.")
        if type(self.command_phase_start_hooks) is not CommandPhaseStartHookRegistry:
            raise GameLifecycleError(
                "CommandPhaseHandler command_phase_start_hooks must be a registry."
            )
        if type(self.runtime_modifier_registry) is not RuntimeModifierRegistry:
            raise GameLifecycleError(
                "CommandPhaseHandler runtime_modifier_registry must be a registry."
            )
        object.__setattr__(
            self,
            "ability_indexes_by_player_id",
            _validate_ability_index_mapping(self.ability_indexes_by_player_id),
        )

    @property
    def phase(self) -> BattlePhase:
        return BattlePhase.COMMAND

    def begin_phase(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
        reaction_queue: ReactionQueue | None = None,
    ) -> LifecycleStatus:
        if state.stage is not GameLifecycleStage.BATTLE:
            raise GameLifecycleError("CommandPhaseHandler can run only during battle.")
        if state.current_battle_phase is not BattlePhase.COMMAND:
            raise GameLifecycleError("CommandPhaseHandler can run only in the COMMAND phase.")
        active_player_id = _active_player_id(state)
        record_turn_start_engagement_snapshot(
            state=state,
            player_id=active_player_id,
        )
        choice = state.secondary_mission_choice_for_player(active_player_id)
        if choice is None:
            raise GameLifecycleError("Command phase requires secondary mission choices.")

        if state.command_step_state is None:
            from warhammer40k_core.engine.stratagems_requests import (
                request_before_command_start_rules_stratagem,
            )

            before_start = request_before_command_start_rules_stratagem(
                state=state,
                decisions=decisions,
                stratagem_index=self.stratagem_index,
                cost_modifiers=self.stratagem_cost_modifier_registry,
            )
            if before_start is not None:
                return before_start
        command_state = _ensure_command_step_state(state, active_player_id=active_player_id)
        if not command_state.command_points_granted:
            command_start_status = resolve_command_phase_start_boundary(
                state=state,
                decisions=decisions,
                command_phase_start_hooks=self.command_phase_start_hooks,
                runtime_modifier_registry=self.runtime_modifier_registry,
                ruleset_descriptor=self.ruleset_descriptor,
                army_catalog=self.army_catalog,
            )
            if command_start_status is not None:
                return command_start_status
            _resolve_gain_core_command_points_step(state=state, decisions=decisions)
            command_state = _command_step_state(state)
        if not command_state.scoring_hooks_resolved:
            _resolve_command_phase_scoring_hooks(state=state, decisions=decisions)
            command_state = _command_step_state(state)

        if (
            not command_state.tactical_secondary_resolved
            and choice.mode is SecondaryMissionMode.TACTICAL
            and not state.has_tactical_secondary_draw(
                player_id=active_player_id,
                battle_round=state.battle_round,
            )
        ):
            return _request_tactical_secondary_draw(
                state=state,
                decisions=decisions,
                active_player_id=active_player_id,
            )

        if (
            not command_state.tactical_secondary_resolved
            and choice.mode is SecondaryMissionMode.TACTICAL
        ):
            from warhammer40k_core.engine.secondary_when_drawn import (
                next_tactical_secondary_when_drawn_request,
            )

            when_drawn_status = next_tactical_secondary_when_drawn_request(
                state=state,
                decisions=decisions,
            )
            if when_drawn_status is not None:
                return when_drawn_status
            from warhammer40k_core.engine.secondary_mission_choices import (
                next_secondary_mission_choice_request,
            )

            choice_status = next_secondary_mission_choice_request(
                state=state,
                decisions=decisions,
            )
            if choice_status is not None:
                return choice_status

        if not command_state.tactical_secondary_resolved:
            state.replace_command_step_state(command_state.with_tactical_secondary_resolved())
            command_state = _command_step_state(state)

        if not command_state.battle_shock_step_resolved:
            stratagem_status = _request_command_start_stratagem_if_available(
                state=state,
                decisions=decisions,
                stratagem_index=self.stratagem_index,
                stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
            )
            if stratagem_status is not None:
                return stratagem_status

        if not command_state.battle_shock_step_resolved:
            phase_stratagem = self._during_command_stratagem(
                state=state, decisions=decisions, boundary="before_battle_shock"
            )
            if phase_stratagem is not None:
                return phase_stratagem
            battle_shock_status = _resolve_battle_shock_step(
                state=state,
                decisions=decisions,
                battle_shock_hooks=self.battle_shock_hooks,
                runtime_modifier_registry=self.runtime_modifier_registry,
                ability_index=_ability_index_for_player(
                    self.ability_indexes_by_player_id,
                    player_id=active_player_id,
                ),
            )
            if battle_shock_status is not None:
                return battle_shock_status
            command_state = _command_step_state(state)

        validate_command_battle_shock_completion_authority(
            state=state,
            event_records=decisions.event_log.records,
            decision_records=decisions.records,
        )
        from warhammer40k_core.engine.rule_trigger_state import rule_trigger_history

        if rule_trigger_history(decisions).ready():
            return LifecycleStatus.advanced(
                stage=GameLifecycleStage.BATTLE,
                payload={"phase": BattlePhase.COMMAND.value, "deferred_rules_ready": True},
            )

        abilities_status = resolve_command_abilities(
            state=state,
            decisions=decisions,
            index=self.runtime_event_index,
            runtime_modifier_registry=self.runtime_modifier_registry,
            ruleset_descriptor=self.ruleset_descriptor,
            army_catalog=self.army_catalog,
        )
        if abilities_status is not None:
            return abilities_status

        phase_stratagem = self._during_command_stratagem(
            state=state, decisions=decisions, boundary="after_command_abilities"
        )
        if phase_stratagem is not None:
            return phase_stratagem

        if not command_state.tactical_secondary_replacement_resolved:
            replacement_status = _request_tactical_secondary_replacement_if_available(
                state=state,
                decisions=decisions,
                active_player_id=active_player_id,
            )
            if replacement_status is not None:
                return replacement_status
            state.replace_command_step_state(
                command_state.with_tactical_secondary_replacement_resolved()
            )

        return LifecycleStatus.advanced(
            stage=GameLifecycleStage.BATTLE,
            payload={
                "phase": BattlePhase.COMMAND.value,
                "active_player_id": active_player_id,
                "phase_body_status": "command_phase_complete",
                "command_step": "complete",
                "battle_shock_step": "complete",
            },
        )

    def _during_command_stratagem(
        self, *, state: GameState, decisions: DecisionController, boundary: str
    ) -> LifecycleStatus | None:
        from warhammer40k_core.engine.stratagems_requests import (
            request_any_phase_stratagem_opportunity,
        )

        any_phase = request_any_phase_stratagem_opportunity(
            state=state,
            decisions=decisions,
            stratagem_index=self.stratagem_index,
            cost_modifiers=self.stratagem_cost_modifier_registry,
            boundary_id=f"command:{boundary}",
        )
        if any_phase is not None:
            return any_phase
        return request_phase_preselection_stratagem(
            state=state,
            decisions=decisions,
            stratagem_index=self.stratagem_index,
            cost_modifiers=self.stratagem_cost_modifier_registry,
            context=StratagemEligibilityContext.from_state(
                state=state,
                player_id=_active_player_id(state),
                trigger_kind=TimingTriggerKind.DURING_PHASE,
                timing_window_id=f"command-phase:{boundary}",
            ),
        )

    def apply_decision(
        self,
        *,
        state: GameState,
        result: DecisionResult,
        decisions: DecisionController,
    ) -> None:
        if result.decision_type == TACTICAL_SECONDARY_DRAW_DECISION_TYPE:
            _apply_tactical_secondary_draw(state=state, result=result, decisions=decisions)
            return
        if result.decision_type == TACTICAL_SECONDARY_REPLACEMENT_DECISION_TYPE:
            _apply_tactical_secondary_replacement(
                state=state,
                result=result,
                decisions=decisions,
            )
            return
        if result.decision_type == SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE:
            active_player_id = _active_player_id(state)
            record = decisions.record_for_result(result)
            handled = self.command_phase_start_hooks.apply_result(
                CommandPhaseStartResultContext(
                    state=state,
                    decisions=decisions,
                    request=record.request,
                    result=result,
                    active_player_id=active_player_id,
                    battle_shock_hooks=self.battle_shock_hooks,
                    runtime_modifier_registry=self.runtime_modifier_registry,
                    ability_indexes_by_player_id=self.ability_indexes_by_player_id,
                )
            )
            if not handled:
                raise GameLifecycleError("Command-phase start faction rule result was not handled.")
            return
        if result.decision_type == DICE_REROLL_DECISION_TYPE:
            record = decisions.record_for_result(result)
            if is_battle_shock_reroll_request(
                record.request,
                source_kind=COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND,
            ):
                apply_battle_shock_reroll_resolution_decision(
                    state=state,
                    decisions=decisions,
                    result=result,
                    battle_shock_hooks=self.battle_shock_hooks,
                    expected_source_kind=COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND,
                    expected_passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
                )
                handled = self.command_phase_start_hooks.apply_nested_result(
                    CommandPhaseStartNestedResultContext(
                        state=state,
                        decisions=decisions,
                        request=record.request,
                        result=result,
                        active_player_id=_active_player_id(state),
                        battle_shock_hooks=self.battle_shock_hooks,
                        runtime_modifier_registry=self.runtime_modifier_registry,
                        ability_indexes_by_player_id=self.ability_indexes_by_player_id,
                    )
                )
                if not handled:
                    raise GameLifecycleError(
                        "Command-start Battle-shock continuation was not handled."
                    )
                return
            apply_battle_shock_reroll_decision(
                state=state,
                result=result,
                decisions=decisions,
                battle_shock_hooks=self.battle_shock_hooks,
            )
            return
        raise GameLifecycleError("CommandPhaseHandler received an unsupported decision_type.")

    def apply_command_phase_start_nested_result(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> bool:
        command_state = state.command_step_state
        if (
            state.current_battle_phase is not BattlePhase.COMMAND
            or command_state is None
            or command_state.command_phase_start_boundary_resolved
        ):
            return False
        return self.command_phase_start_hooks.apply_nested_result(
            CommandPhaseStartNestedResultContext(
                state=state,
                decisions=decisions,
                request=request,
                result=result,
                active_player_id=_active_player_id(state),
                battle_shock_hooks=self.battle_shock_hooks,
                runtime_modifier_registry=self.runtime_modifier_registry,
                ability_indexes_by_player_id=self.ability_indexes_by_player_id,
            )
        )


def invalid_command_phase_decision_status(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
    battle_shock_hooks: BattleShockHookRegistry,
) -> LifecycleStatus | None:
    if request.decision_type == TACTICAL_SECONDARY_DRAW_DECISION_TYPE:
        return None
    if request.decision_type == DICE_REROLL_DECISION_TYPE:
        if is_command_reroll_decision_request(request):
            return None
        if is_battle_shock_reroll_request(
            request,
            source_kind=COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND,
        ):
            return None
        return invalid_command_battle_shock_reroll_status(
            state=state,
            decisions=decisions,
            request=request,
            result=result,
            battle_shock_hooks=battle_shock_hooks,
        )
    if request.decision_type == SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE:
        from warhammer40k_core.engine.command_phase_start_selection import require_selected_request

        invalid = _invalid_command_phase_start_faction_rule_status(
            state=state,
            request=request,
            result=result,
        )
        if invalid is not None:
            return invalid
        require_selected_request(state=state, decisions=decisions, request=request)
        return None
    if request.decision_type != TACTICAL_SECONDARY_REPLACEMENT_DECISION_TYPE:
        raise GameLifecycleError("Command phase validator received unsupported decision_type.")
    payload = _decision_payload_object(result.payload)
    player_id = _payload_string(payload, key="player_id")
    secondary_mission_id = (
        None
        if result.selected_option_id == TACTICAL_SECONDARY_REPLACEMENT_DECLINE_OPTION_ID
        else _payload_string(payload, key="secondary_mission_id")
    )
    drift_reason = _tactical_secondary_replacement_drift_reason(
        state=state,
        payload=payload,
        player_id=player_id,
        secondary_mission_id=secondary_mission_id,
        result=result,
    )
    if drift_reason is None:
        return None
    return LifecycleStatus.invalid(
        stage=state.stage,
        message="Tactical secondary replacement option drifted.",
        payload={
            "game_id": state.game_id,
            "player_id": player_id,
            "secondary_mission_id": secondary_mission_id,
            "invalid_reason": drift_reason,
        },
    )


def _apply_tactical_secondary_draw(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
) -> None:
    if state.stage is not GameLifecycleStage.BATTLE:
        raise GameLifecycleError("Tactical secondary draws can be applied only during battle.")
    if state.current_battle_phase is not BattlePhase.COMMAND:
        raise GameLifecycleError("Tactical secondary draws can be applied only in command.")
    active_player_id = _active_player_id(state)
    if result.actor_id != active_player_id:
        raise GameLifecycleError("Tactical secondary draw actor must be the active player.")
    payload = _decision_payload_object(result.payload)
    battle_round = _payload_int(payload, key="battle_round")
    draw_count = _payload_int(payload, key="draw_count")
    if battle_round != state.battle_round:
        raise GameLifecycleError("Tactical secondary draw battle_round does not match state.")
    if draw_count != state.tactical_secondary_draw_count:
        raise GameLifecycleError("Tactical secondary draw_count does not match state.")
    state.record_tactical_secondary_draw(
        TacticalSecondaryDraw(
            player_id=active_player_id,
            battle_round=battle_round,
            request_id=result.request_id,
            result_id=result.result_id,
            draw_count=draw_count,
        )
    )
    card_states = state.draw_tactical_secondary_cards(
        player_id=active_player_id,
        source_result_id=result.result_id,
    )
    decisions.event_log.append(
        "tactical_secondary_missions_drawn",
        {
            "game_id": state.game_id,
            "player_id": active_player_id,
            "battle_round": battle_round,
            "draw_count": draw_count,
            "phase": BattlePhase.COMMAND.value,
            "secondary_mission_card_states": [
                validate_json_value(card_state.to_payload()) for card_state in card_states
            ],
        },
    )


def _apply_tactical_secondary_replacement(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
) -> None:
    if state.stage is not GameLifecycleStage.BATTLE:
        raise GameLifecycleError("Tactical secondary replacement can be applied only in battle.")
    if state.current_battle_phase is not BattlePhase.COMMAND:
        raise GameLifecycleError("Tactical secondary replacement can be applied only in command.")
    active_player_id = _active_player_id(state)
    payload = _decision_payload_object(result.payload)
    player_id = _payload_string(payload, key="player_id")
    if player_id != active_player_id:
        raise GameLifecycleError("Tactical secondary replacement player must be active player.")
    if result.selected_option_id == TACTICAL_SECONDARY_REPLACEMENT_DECLINE_OPTION_ID:
        _validate_tactical_secondary_replacement_context(
            state=state,
            payload=payload,
            player_id=player_id,
            secondary_mission_id=None,
            result=result,
        )
        state.replace_command_step_state(
            _command_step_state(state).with_tactical_secondary_replacement_resolved()
        )
        decisions.event_log.append(
            "tactical_secondary_replacement_declined",
            {
                "game_id": state.game_id,
                "player_id": player_id,
                "active_player_id": active_player_id,
                "battle_round": state.battle_round,
                "phase": BattlePhase.COMMAND.value,
                "timing": "end_of_command_phase",
                "source_id": _tactical_secondary_procedure_source_id(state),
            },
        )
        return

    secondary_mission_id = _payload_string(payload, key="secondary_mission_id")
    _validate_tactical_secondary_replacement_context(
        state=state,
        payload=payload,
        player_id=player_id,
        secondary_mission_id=secondary_mission_id,
        result=result,
    )
    spend = state.spend_command_points(
        player_id=player_id,
        amount=1,
        source_id=(
            f"{_tactical_secondary_procedure_source_id(state)}:replacement:"
            f"{result.result_id}:cp-spend"
        ),
    )
    if spend.status is not CommandPointSpendStatus.APPLIED:
        raise GameLifecycleError("Tactical secondary replacement CP spend failed.")
    spend_payload = validate_json_value(spend.to_payload())
    decisions.event_log.append("command_points_spent", spend_payload)
    state.record_tactical_secondary_replacement_use(player_id)
    discarded = state.discard_tactical_secondary(
        player_id=player_id,
        secondary_mission_id=secondary_mission_id,
        result_id=result.result_id,
    )
    drawn = state.draw_tactical_secondary_cards(
        player_id=player_id,
        source_result_id=result.result_id,
        draw_count=1,
    )
    state.replace_command_step_state(
        _command_step_state(state).with_tactical_secondary_replacement_resolved()
    )
    decisions.event_log.append(
        "tactical_secondary_mission_replaced",
        {
            "game_id": state.game_id,
            "player_id": player_id,
            "active_player_id": active_player_id,
            "battle_round": state.battle_round,
            "phase": BattlePhase.COMMAND.value,
            "timing": "end_of_command_phase",
            "replacement_cost_cp": 1,
            "discarded_secondary_mission_id": secondary_mission_id,
            "discarded_secondary_mission_card_state": validate_json_value(discarded.to_payload()),
            "drawn_secondary_mission_card_states": [
                validate_json_value(card.to_payload()) for card in drawn
            ],
            "command_point_spend": spend_payload,
            "source_id": _tactical_secondary_procedure_source_id(state),
        },
    )


def _active_player_id(state: GameState) -> str:
    if state.active_player_id is None:
        raise GameLifecycleError("Battle state requires an active player.")
    return state.active_player_id


def _validate_player_id(field_name: str, value: object) -> str:
    if type(field_name) is not str or not field_name:
        raise GameLifecycleError("Player identifier validation requires a field name.")
    if type(value) is not str or not value.strip():
        raise GameLifecycleError(f"{field_name} must be a non-empty string.")
    return value


def _validate_ability_index_mapping(indexes: object) -> Mapping[str, AbilityCatalogIndex]:
    if not isinstance(indexes, Mapping):
        raise GameLifecycleError("ability_indexes_by_player_id must be a mapping.")
    mapped_indexes = cast(Mapping[object, object], indexes)
    validated: dict[str, AbilityCatalogIndex] = {}
    for raw_player_id, raw_index in mapped_indexes.items():
        player_id = _validate_player_id("ability_indexes_by_player_id key", raw_player_id)
        if type(raw_index) is not AbilityCatalogIndex:
            raise GameLifecycleError(
                "ability_indexes_by_player_id values must be AbilityCatalogIndex."
            )
        validated[player_id] = raw_index
    return MappingProxyType(validated)


def _ability_index_for_player(
    indexes: object,
    *,
    player_id: str,
) -> AbilityCatalogIndex:
    player = _validate_player_id("player_id", player_id)
    if not isinstance(indexes, Mapping):
        raise GameLifecycleError("ability_indexes_by_player_id must be a mapping.")
    mapped_indexes = cast(Mapping[str, AbilityCatalogIndex], indexes)
    index = mapped_indexes.get(player)
    if index is None:
        return AbilityCatalogIndex.from_records(())
    if type(index) is not AbilityCatalogIndex:
        raise GameLifecycleError("ability index mapping contained an invalid value.")
    return index


def _decision_payload_object(payload: JsonValue) -> dict[str, JsonValue]:
    if not isinstance(payload, dict):
        raise GameLifecycleError("Decision payload must be an object.")
    return payload


def _payload_int(payload: dict[str, JsonValue], *, key: str) -> int:
    if key not in payload:
        raise GameLifecycleError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if type(value) is not int:
        raise GameLifecycleError(f"Decision payload key must be an integer: {key}.")
    return value


def _payload_optional_bool(payload: dict[str, JsonValue], *, key: str) -> bool:
    value = payload.get(key)
    if value is None:
        return False
    if type(value) is not bool:
        raise GameLifecycleError(f"Decision payload key must be a boolean: {key}.")
    return value


def _payload_string(payload: dict[str, JsonValue], *, key: str) -> str:
    if key not in payload:
        raise GameLifecycleError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if type(value) is not str:
        raise GameLifecycleError(f"Decision payload key must be a string: {key}.")
    stripped = value.strip()
    if not stripped:
        raise GameLifecycleError(f"Decision payload key must not be empty: {key}.")
    return stripped


def _active_tactical_secondary_cards(
    *,
    state: GameState,
    player_id: str,
) -> tuple[SecondaryMissionCardState, ...]:
    return tuple(
        sorted(
            (
                card
                for card in state.secondary_mission_card_states
                if card.player_id == player_id
                and card.mode is SecondaryMissionCardMode.TACTICAL
                and card.status is SecondaryMissionCardStatus.ACTIVE
            ),
            key=lambda card: card.secondary_mission_id,
        )
    )


def _event_companion_tactical_replacement_enabled(state: GameState) -> bool:
    mission_setup = state.mission_setup
    return (
        mission_setup is not None
        and mission_setup.mission_pack_id == EVENT_COMPANION_MISSION_PACK_ID
    )


def _tactical_secondary_procedure_source_id(state: GameState) -> str:
    mission_setup = state.mission_setup
    if mission_setup is None:
        raise GameLifecycleError("Tactical secondary procedure requires MissionSetup.")
    return f"{mission_setup.source_id}:secondary:tactical-procedure"


def _validate_tactical_secondary_replacement_context(
    *,
    state: GameState,
    payload: dict[str, JsonValue],
    player_id: str,
    secondary_mission_id: str | None,
    result: DecisionResult,
) -> None:
    drift_reason = _tactical_secondary_replacement_drift_reason(
        state=state,
        payload=payload,
        player_id=player_id,
        secondary_mission_id=secondary_mission_id,
        result=result,
    )
    if drift_reason is not None:
        raise GameLifecycleError(f"Tactical secondary replacement drift: {drift_reason}.")


def _tactical_secondary_replacement_drift_reason(
    *,
    state: GameState,
    payload: dict[str, JsonValue],
    player_id: str,
    secondary_mission_id: str | None,
    result: DecisionResult,
) -> str | None:
    if result.actor_id != player_id:
        return "actor_player_drift"
    if _payload_string(payload, key="game_id") != state.game_id:
        return "game_id_drift"
    if _payload_string(payload, key="active_player_id") != _active_player_id(state):
        return "active_player_id_drift"
    if _payload_int(payload, key="battle_round") != state.battle_round:
        return "battle_round_drift"
    if _payload_string(payload, key="phase") != BattlePhase.COMMAND.value:
        return "payload_phase_drift"
    if state.current_battle_phase is not BattlePhase.COMMAND:
        return "phase_drift"
    if player_id != _active_player_id(state):
        return "player_not_active"
    if not _event_companion_tactical_replacement_enabled(state):
        return "tactical_replacement_not_enabled"
    choice = state.secondary_mission_choice_for_player(player_id)
    if choice is None or choice.mode is not SecondaryMissionMode.TACTICAL:
        return "player_not_using_tactical_secondaries"
    command_state = state.command_step_state
    if command_state is None:
        return "command_step_state_missing"
    if command_state.active_player_id != player_id:
        return "command_step_active_player_drift"
    if command_state.battle_round != state.battle_round:
        return "command_step_battle_round_drift"
    if not command_state.battle_shock_step_resolved:
        return "battle_shock_not_resolved"
    if command_state.tactical_secondary_replacement_resolved:
        return "replacement_already_resolved_this_phase"
    if state.has_tactical_secondary_replacement_use(player_id):
        return "replacement_already_used"
    if _payload_string(
        payload, key="replacement_source_id"
    ) != _tactical_secondary_procedure_source_id(state):
        return "replacement_source_id_drift"
    if _payload_int(payload, key="replacement_cost_cp") != 1:
        return "replacement_cost_cp_drift"
    if _payload_int(payload, key="replacement_discard_count") != 1:
        return "replacement_discard_count_drift"
    if _payload_int(payload, key="replacement_draw_count") != 1:
        return "replacement_draw_count_drift"
    if secondary_mission_id is None:
        return None
    if result.selected_option_id != f"replace:{secondary_mission_id}":
        return "selected_option_id_drift"
    if state.command_point_total(player_id) < 1:
        return "insufficient_command_points"
    active_ids = {
        card.secondary_mission_id
        for card in _active_tactical_secondary_cards(state=state, player_id=player_id)
    }
    if secondary_mission_id not in active_ids:
        return "card_not_active"
    return None


def _invalid_command_phase_start_faction_rule_status(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    payload = _decision_payload_object(result.payload)
    drift_reason = _command_phase_start_faction_rule_drift_reason(
        state=state,
        request=request,
        result=result,
        payload=payload,
    )
    if drift_reason is None:
        return None
    return LifecycleStatus.invalid(
        stage=state.stage,
        message="Command phase start faction rule option drifted.",
        payload={
            "game_id": state.game_id,
            "player_id": result.actor_id,
            "battle_round": state.battle_round,
            "phase": (
                None if state.current_battle_phase is None else state.current_battle_phase.value
            ),
            "invalid_reason": drift_reason,
        },
    )


def _command_phase_start_faction_rule_drift_reason(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
    payload: dict[str, JsonValue],
) -> str | None:
    if result.actor_id is None:
        return "actor_missing"
    if request.actor_id != result.actor_id:
        return "actor_player_drift"
    if _payload_string(payload, key="game_id") != state.game_id:
        return "game_id_drift"
    if _payload_int(payload, key="battle_round") != state.battle_round:
        return "battle_round_drift"
    if _payload_string(payload, key="phase") != BattlePhase.COMMAND.value:
        return "payload_phase_drift"
    if state.current_battle_phase is not BattlePhase.COMMAND:
        return "phase_drift"
    active_player_id = _active_player_id(state)
    request_payload = _decision_payload_object(request.payload)
    actor_may_be_non_active = _payload_optional_bool(
        request_payload,
        key="actor_may_be_non_active",
    )
    if result.actor_id != active_player_id and not actor_may_be_non_active:
        return "player_not_active"
    payload_active_player_id = payload.get("active_player_id")
    if payload_active_player_id is not None:
        if type(payload_active_player_id) is not str or not payload_active_player_id.strip():
            return "active_player_id_invalid"
        if payload_active_player_id != active_player_id:
            return "active_player_id_drift"
    if _payload_string(request_payload, key="game_id") != state.game_id:
        return "request_game_id_drift"
    if _payload_int(request_payload, key="battle_round") != state.battle_round:
        return "request_battle_round_drift"
    if _payload_string(request_payload, key="phase") != BattlePhase.COMMAND.value:
        return "request_phase_drift"
    if _payload_string(request_payload, key="active_player_id") != active_player_id:
        return "request_active_player_drift"
    command_state = state.command_step_state
    if command_state is None:
        return "command_step_state_missing"
    if command_state.active_player_id != active_player_id:
        return "command_step_active_player_drift"
    if command_state.battle_round != state.battle_round:
        return "command_step_battle_round_drift"
    if (
        command_state.command_phase_start_boundary_resolved
        or command_state.command_points_granted
        or command_state.scoring_hooks_resolved
    ):
        return "command_phase_start_window_closed"
    return None


def _resolve_gain_core_command_points_step(
    *,
    state: GameState,
    decisions: DecisionController,
) -> None:
    active_player_id = _active_player_id(state)
    command_state = _command_step_state(state)
    if not command_state.command_phase_start_boundary_resolved:
        raise GameLifecycleError("Core CP gain requires the resolved Command-start boundary.")
    gain_payloads: list[JsonValue] = []
    for player_id in state.player_ids:
        gain = state.gain_command_points(
            player_id=player_id,
            amount=1,
            source_id=(
                f"{core_command_phase_2026_08.GAIN_CORE_CP_SOURCE_ID}:"
                f"round-{state.battle_round:02d}:active-{active_player_id}"
            ),
            source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        )
        if gain.status is not CommandPointGainStatus.APPLIED:
            raise GameLifecycleError("Command phase CP gain must not be capped.")
        gain_payload = validate_json_value(gain.to_payload())
        gain_payloads.append(gain_payload)
        decisions.event_log.append("command_points_gained", gain_payload)
    state.replace_command_step_state(_command_step_state(state).with_command_points_granted())
    decisions.event_log.append(
        "command_step_started",
        {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": active_player_id,
            "phase": BattlePhase.COMMAND.value,
            "command_point_gains": gain_payloads,
        },
    )


def _resolve_command_phase_scoring_hooks(
    *,
    state: GameState,
    decisions: DecisionController,
) -> None:
    active_player_id = _active_player_id(state)
    decisions.event_log.append(
        "command_phase_scoring_hooks_resolved",
        {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": active_player_id,
            "phase": BattlePhase.COMMAND.value,
            "timing": "command_step_after_cp_before_battle_shock",
        },
    )
    state.replace_command_step_state(_command_step_state(state).with_scoring_hooks_resolved())


def _request_tactical_secondary_draw(
    *,
    state: GameState,
    decisions: DecisionController,
    active_player_id: str,
) -> LifecycleStatus:
    request = DecisionRequest(
        request_id=state.next_decision_request_id(),
        decision_type=TACTICAL_SECONDARY_DRAW_DECISION_TYPE,
        actor_id=active_player_id,
        payload={
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "phase": BattlePhase.COMMAND.value,
            "draw_count": state.tactical_secondary_draw_count,
        },
        options=(
            DecisionOption(
                option_id="draw",
                label="Draw tactical secondary missions",
                payload={
                    "battle_round": state.battle_round,
                    "draw_count": state.tactical_secondary_draw_count,
                },
            ),
        ),
    )
    decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(
        stage=GameLifecycleStage.BATTLE,
        decision_request=request,
        payload={
            "phase": BattlePhase.COMMAND.value,
            "active_player_id": active_player_id,
            "phase_body_status": "tactical_secondary_draw_pending",
        },
    )


def _request_tactical_secondary_replacement_if_available(
    *,
    state: GameState,
    decisions: DecisionController,
    active_player_id: str,
) -> LifecycleStatus | None:
    if not _event_companion_tactical_replacement_enabled(state):
        return None
    choice = state.secondary_mission_choice_for_player(active_player_id)
    if choice is None or choice.mode is not SecondaryMissionMode.TACTICAL:
        return None
    if state.has_tactical_secondary_replacement_use(active_player_id):
        return None
    if state.command_point_total(active_player_id) < 1:
        return None
    active_cards = _active_tactical_secondary_cards(state=state, player_id=active_player_id)
    if not active_cards:
        return None
    source_id = _tactical_secondary_procedure_source_id(state)
    common_payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "player_id": active_player_id,
        "active_player_id": active_player_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.COMMAND.value,
        "timing": "end_of_command_phase",
        "replacement_source_id": source_id,
        "replacement_cost_cp": 1,
        "replacement_discard_count": 1,
        "replacement_draw_count": 1,
    }
    legal_secondary_ids = tuple(card.secondary_mission_id for card in active_cards)
    request = DecisionRequest(
        request_id=state.next_decision_request_id(),
        decision_type=TACTICAL_SECONDARY_REPLACEMENT_DECISION_TYPE,
        actor_id=active_player_id,
        payload={
            **common_payload,
            "legal_secondary_mission_ids": list(legal_secondary_ids),
            "replacement_used": False,
        },
        options=(
            *(
                DecisionOption(
                    option_id=f"replace:{card.secondary_mission_id}",
                    label=f"Replace {card.secondary_mission_id}",
                    payload={
                        **common_payload,
                        "secondary_mission_id": card.secondary_mission_id,
                    },
                )
                for card in active_cards
            ),
            DecisionOption(
                option_id=TACTICAL_SECONDARY_REPLACEMENT_DECLINE_OPTION_ID,
                label="Decline tactical secondary replacement",
                payload=common_payload,
            ),
        ),
    )
    decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(
        stage=GameLifecycleStage.BATTLE,
        decision_request=request,
        payload={
            "phase": BattlePhase.COMMAND.value,
            "active_player_id": active_player_id,
            "phase_body_status": "tactical_secondary_replacement_pending",
        },
    )


def _request_command_start_stratagem_if_available(
    *,
    state: GameState,
    decisions: DecisionController,
    stratagem_index: StratagemCatalogIndex,
    stratagem_cost_modifier_registry: StratagemCostModifierRegistry,
) -> LifecycleStatus | None:
    active_player_id = _active_player_id(state)
    new_orders_context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=active_player_id,
        trigger_kind=TimingTriggerKind.START_PHASE,
        timing_window_id=_new_orders_timing_window_id(
            state=state,
            active_player_id=active_player_id,
        ),
    )
    if not stratagem_window_declined_for_context(decisions=decisions, context=new_orders_context):
        finite_options = stratagem_use_options_for_handler_from_index(
            state=state,
            index=stratagem_index,
            context=new_orders_context,
            handler_id=CORE_NEW_ORDERS_HANDLER_ID,
        )
        if finite_options:
            request = create_stratagem_use_decision_request(
                state=state,
                context=new_orders_context,
                options=(*finite_options, stratagem_decline_option()),
            )
            decisions.request_decision(request)
            return LifecycleStatus.waiting_for_decision(
                stage=state.stage,
                decision_request=request,
                payload={"pending_request_id": request.request_id},
            )

    insane_bravery_context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=active_player_id,
        trigger_kind=TimingTriggerKind.START_PHASE,
        timing_window_id=_insane_bravery_timing_window_id(
            state=state,
            active_player_id=active_player_id,
        ),
    )
    if stratagem_window_declined_for_context(
        decisions=decisions,
        context=insane_bravery_context,
    ):
        return None
    proposal = stratagem_target_proposal_from_index(
        state=state,
        index=stratagem_index,
        context=insane_bravery_context,
        handler_id=CORE_INSANE_BRAVERY_HANDLER_ID,
        stratagem_cost_modifier_registry=stratagem_cost_modifier_registry,
        require_legal_affordable_target=True,
    )
    if proposal is None:
        return None
    return request_stratagem_target_proposal(
        state=state,
        decisions=decisions,
        proposal_request=proposal,
        allow_decline=True,
        stratagem_cost_modifier_registry=stratagem_cost_modifier_registry,
    )


def _new_orders_timing_window_id(
    *,
    state: GameState,
    active_player_id: str,
) -> str:
    return f"new-orders-command-round-{state.battle_round}-player-{active_player_id}"


def _insane_bravery_timing_window_id(
    *,
    state: GameState,
    active_player_id: str,
) -> str:
    return f"insane-bravery-battle-shock-round-{state.battle_round}-player-{active_player_id}"


def _battle_shock_auto_pass_effect(
    *,
    state: GameState,
    unit_instance_id: str,
) -> PersistingEffect | None:
    matched_effect: PersistingEffect | None = None
    for effect in state.persisting_effects_for_unit(unit_instance_id):
        if not isinstance(effect.effect_payload, dict):
            continue
        if effect.effect_payload.get("effect_kind") != "battle_shock_auto_pass":
            continue
        if matched_effect is not None:
            raise GameLifecycleError("Multiple Battle-shock auto-pass effects matched.")
        matched_effect = effect
    return matched_effect


def _resolve_battle_shock_step(
    *,
    state: GameState,
    decisions: DecisionController,
    battle_shock_hooks: BattleShockHookRegistry,
    runtime_modifier_registry: RuntimeModifierRegistry,
    ability_index: AbilityCatalogIndex,
) -> LifecycleStatus | None:
    active_player_id = _active_player_id(state)
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Battle-shock step requires battlefield_state.")
    army = state.army_definition_for_player(active_player_id)
    if army is None:
        raise GameLifecycleError("Battle-shock step requires active player's army.")

    command_state = _command_step_state(state)
    if command_state.current_step is not CommandPhaseStep.BATTLE_SHOCK:
        phase_start_battle_shocked_unit_ids = tuple(
            rules_unit.unit_instance_id
            for rules_unit in rules_unit_views_from_armies(armies=(army,))
            if rules_unit.owner_player_id == active_player_id
            and rules_unit.alive_models()
            and rules_unit_is_battle_shocked(
                state=state,
                unit_instance_id=rules_unit.unit_instance_id,
            )
        )
        forced_test_applications = battle_shock_hooks.forced_test_applications_for(
            BattleShockForcedTestContext(
                state=state,
                active_player_id=active_player_id,
                phase=BattlePhase.COMMAND,
                phase_start_battle_shocked_unit_ids=(phase_start_battle_shocked_unit_ids),
            )
        )
        candidate_inventory = _cbsc.command_battle_shock_candidate_inventory(
            state, active_player_id, forced_test_applications
        )
        command_state = command_state.enter_battle_shock_step(
            phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
            candidate_inventory=candidate_inventory,
        )
        state.replace_command_step_state(command_state)
        record_command_battle_shock_snapshot(
            state=state,
            event_log=decisions.event_log,
        )
    validate_command_battle_shock_snapshot_authority(
        state=state,
        event_records=decisions.event_log.records,
    )
    command_state = _command_step_state(state)
    phase_start_battle_shocked_unit_ids = command_state.battle_shock_phase_start_unit_ids
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    runtime = BattleShockTestRuntime(
        ability_indexes_by_player_id={active_player_id: ability_index},
        runtime_modifier_registry=runtime_modifier_registry,
        battle_shock_hook_registry=battle_shock_hooks,
    )
    candidates_by_id = {
        candidate.unit_instance_id: candidate
        for candidate in command_state.battle_shock_candidate_inventory
        if candidate.test_reason is not None
    }
    while len(command_state.completed_battle_shock_test_request_ids) < len(candidates_by_id):
        unsupported = _unsupported_command_battle_shock_candidate_status(state=state)
        if unsupported is not None:
            return unsupported
        sequencing_status = _resolve_command_battle_shock_candidate_order(
            state=state,
            decisions=decisions,
        )
        if sequencing_status is not None:
            return sequencing_status
        command_state = _command_step_state(state)
        if len(command_state.completed_battle_shock_test_request_ids) >= len(
            command_state.battle_shock_candidate_order_unit_ids
        ):
            raise GameLifecycleError("Battle-shock next candidate was not selected.")
        candidate_unit_id = command_state.battle_shock_candidate_order_unit_ids[
            len(command_state.completed_battle_shock_test_request_ids)
        ]
        candidate = candidates_by_id[candidate_unit_id]
        reason = candidate.test_reason
        if reason is None:
            raise GameLifecycleError("Battle-shock ordered candidate is not eligible.")
        request = command_state.battle_shock_in_flight_test_request
        if request is None:
            request = materialize_battle_shock_test_request(
                decisions=decisions,
                dice_manager=manager,
                runtime=runtime,
                state=state,
                request_id=_cbsc.command_battle_shock_request_id(
                    battle_round=state.battle_round,
                    active_player_id=active_player_id,
                    unit_instance_id=candidate_unit_id,
                    reason=reason,
                ),
                target_unit_instance_id=candidate_unit_id,
                reason=reason,
                active_player_id=active_player_id,
                phase=BattlePhase.COMMAND,
                phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
            )
            from warhammer40k_core.engine.battle_shock_modifier_evaluation import (
                prepare_battle_shock_modifiers,
            )

            prepared = prepare_battle_shock_modifiers(
                state=state,
                decisions=decisions,
                request=request,
                ability_index=ability_index,
                runtime_modifier_registry=runtime_modifier_registry,
                battle_shock_hooks=battle_shock_hooks,
                active_player_id=active_player_id,
                phase=BattlePhase.COMMAND,
                phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
            )
            if prepared.pending_status is not None:
                return prepared.pending_status
            request = prepared.request
            command_state = command_state.with_in_flight_battle_shock_test_request(request)
            state.replace_command_step_state(command_state)
        else:
            if request.unit_instance_id != candidate_unit_id or request.reason is not reason:
                raise GameLifecycleError("Battle-shock in-flight candidate authority drifted.")
        decisions.event_log.append(
            "battle_shock_test_requested",
            {
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "active_player_id": active_player_id,
                "phase": BattlePhase.COMMAND.value,
                "source_kind": COMMAND_BATTLE_SHOCK_REROLL_SOURCE_KIND,
                "battle_shock_test_request": validate_json_value(request.to_payload()),
            },
        )
        auto_pass_effect = _battle_shock_auto_pass_effect(
            state=state,
            unit_instance_id=request.unit_instance_id,
        )
        base_payload = _battle_shock_result_base_payload(
            state=state,
            active_player_id=active_player_id,
        )
        outcome_pending_status: LifecycleStatus | None = None
        if auto_pass_effect is None:
            roll_state = manager.roll(request.spec)
            resolution = resolve_battle_shock_test_with_optional_reroll(
                state=state,
                decisions=decisions,
                manager=manager,
                battle_shock_hooks=battle_shock_hooks,
                request=request,
                roll_state=roll_state,
                active_player_id=active_player_id,
                phase=BattlePhase.COMMAND,
                phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
                passed_state_policy=(BattleShockPassedStatePolicy.CLEAR_IF_STEP_START_SHOCKED),
                source_kind=COMMAND_BATTLE_SHOCK_REROLL_SOURCE_KIND,
                base_payload=base_payload,
                resolved_event_types=("battle_shock_test_resolved",),
                pending_phase_body_status="battle_shock_reroll_pending",
            )
            if resolution.resolved_payload is None:
                if resolution.pending_status is not None:
                    return resolution.pending_status
                raise GameLifecycleError("Battle-shock resolution did not return a result.")
            outcome_pending_status = resolution.pending_status
        else:
            roll_state = manager.roll_fixed(
                request.spec,
                [6] * request.spec.expression.quantity,
            )
            decisions.event_log.append(
                "battle_shock_test_auto_passed",
                {
                    "game_id": state.game_id,
                    "battle_round": state.battle_round,
                    "active_player_id": active_player_id,
                    "phase": BattlePhase.COMMAND.value,
                    "unit_instance_id": request.unit_instance_id,
                    "persisting_effect": validate_json_value(auto_pass_effect.to_payload()),
                },
            )
            resolution = record_battle_shock_result_and_outcome_events(
                state=state,
                decisions=decisions,
                manager=manager,
                battle_shock_hooks=battle_shock_hooks,
                request=request,
                roll_state=roll_state,
                active_player_id=active_player_id,
                phase=BattlePhase.COMMAND,
                auto_passed=True,
                phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
                passed_state_policy=(BattleShockPassedStatePolicy.CLEAR_IF_STEP_START_SHOCKED),
                base_payload=base_payload,
                resolved_event_types=("battle_shock_test_resolved",),
            )
            if resolution.resolved_payload is None:
                raise GameLifecycleError(
                    "Auto-pass Battle-shock resolution did not return a result."
                )
            outcome_pending_status = resolution.pending_status
        command_state = _command_step_state(state).with_completed_battle_shock_test_request(
            request.request_id
        )
        state.replace_command_step_state(command_state)
        if outcome_pending_status is not None:
            return outcome_pending_status
        pending_requests = decisions.queue.pending_requests
        if pending_requests:
            pending_request = pending_requests[0]
            return LifecycleStatus.waiting_for_decision(
                stage=GameLifecycleStage.BATTLE,
                decision_request=pending_request,
                payload={
                    "phase": BattlePhase.COMMAND.value,
                    "phase_body_status": "battle_shock_outcome_decision_pending",
                    "pending_request_id": pending_request.request_id,
                },
            )
    command_state = _command_step_state(state)
    completion_status = _resolve_command_battle_shock_candidate_order(
        state=state,
        decisions=decisions,
    )
    if completion_status is not None:
        raise GameLifecycleError("Completed Battle-shock tests retain an ordering request.")
    completed_results = ordered_completed_command_battle_shock_results(
        state=state,
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
    )
    state.replace_command_step_state(_command_step_state(state).with_battle_shock_step_resolved())
    decisions.event_log.append(
        "battle_shock_step_completed",
        {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": active_player_id,
            "phase": BattlePhase.COMMAND.value,
            "battle_shock_test_count": len(command_state.battle_shock_candidate_order_unit_ids),
            "battle_shock_results": [
                validate_json_value(result.to_payload()) for result in completed_results
            ],
            "completed_battle_shock_test_request_ids": list(
                _command_step_state(state).completed_battle_shock_test_request_ids
            ),
        },
    )
    return None
