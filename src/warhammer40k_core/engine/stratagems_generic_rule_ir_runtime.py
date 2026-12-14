from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_hooks import (
    battle_shock_modifier_applications_from_modifiers,
)
from warhammer40k_core.engine.battle_shock_resolution import BattleShockPassedStatePolicy
from warhammer40k_core.engine.battle_shock_test_service import (
    STRATAGEM_BATTLE_SHOCK_SOURCE_KIND,
    BattleShockTestExecution,
    BattleShockTestRuntime,
    resolve_battle_shock_test,
)
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplication,
    MortalWoundApplicationProgress,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.healing_geometry import (
    healing_phase_start_model_ids,
)
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationContext,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    resolve_mortal_wound_decision,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.primary_historical_events import (
    primary_reserve_entry_source_terminal_bindings_payload,
    record_primary_reserve_entry_provider_terminal_event,
)
from warhammer40k_core.engine.primary_reserve_entry_provider import (
    GENERIC_STRATAGEM_RESERVE_REMOVAL_RESOLVED_EVENT,
    PrimaryReserveEntryProvider,
    primary_reserve_entry_provider_from_accepted_stratagem_use,
)
from warhammer40k_core.engine.reserves import ReserveOrigin, ReserveState
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.stratagems_generic_metadata import (
    generic_rule_ir_execution_target_unit_ids,
    unit_has_keyword,
)
from warhammer40k_core.engine.stratagems_generic_rule_ir_context import (
    effect_selection_unit_id,
    rule_effect_source_unit_id_for_context,
    rule_effect_target_unit_id_for_context,
)
from warhammer40k_core.engine.stratagems_model import (
    StratagemEligibilityContext,
    StratagemUseRecord,
)
from warhammer40k_core.engine.stratagems_targeting import (
    destroyed_target_unit_ids_from_context,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.healing import HealingEffect

GENERIC_RULE_IR_CHARGE_ROLL_MODIFIER_EFFECT_KIND = "generic_rule_ir_charge_roll_modifier"
GENERIC_RULE_IR_MORTAL_WOUNDS_SOURCE_KIND = "generic_rule_ir_stratagem_mortal_wounds"
GENERIC_RULE_IR_MORTAL_WOUNDS_HOOK_ID = (
    "core-v2:generic-rule-ir:stratagem-mortal-wounds:continuation"
)
GENERIC_RULE_IR_MORTAL_WOUNDS_HOOK_SOURCE_ID = "core-v2:generic-rule-ir:stratagem-mortal-wounds"

_validate_identifier = IdentifierValidator(GameLifecycleError)


def resolve_generic_rule_ir_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
) -> None:
    resolution_kind = _optional_rule_effect_string_parameter(effect_payload, "resolution_kind")
    if resolution_kind is None:
        _resolve_generic_roll_pool_mortal_wounds(
            state=state,
            decisions=decisions,
            context=context,
            use_record=use_record,
            effect_payload=effect_payload,
        )
        return
    if resolution_kind != "roll_per_engaged_enemy_unit":
        raise GameLifecycleError("Generic mortal-wound resolution kind is unsupported.")
    _resolve_generic_roll_per_context_target_mortal_wounds(
        state=state,
        decisions=decisions,
        context=context,
        use_record=use_record,
        effect_payload=effect_payload,
    )


def record_generic_rule_ir_charge_roll_modifier(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result_payload: JsonValue,
    effect_payload: dict[str, JsonValue],
    expiration: EffectExpiration,
) -> None:
    if _required_rule_effect_string_parameter(effect_payload, "roll_type") != "charge":
        raise GameLifecycleError("Generic charge modifier requires charge roll_type.")
    target_unit_id = rule_effect_target_unit_id_for_context(
        context=context,
        use_record=use_record,
        context_key=_required_rule_effect_string_parameter(
            effect_payload,
            "target_unit_context_key",
        ),
    )
    source_rule_id = _rule_effect_source_id(effect_payload)
    effect = PersistingEffect(
        effect_id=f"{use_record.use_id}:charge-roll-modifier:{target_unit_id}",
        source_rule_id=source_rule_id,
        owner_player_id=use_record.player_id,
        target_unit_instance_ids=(target_unit_id,),
        started_battle_round=use_record.battle_round,
        started_phase=use_record.phase,
        expiration=expiration,
        effect_payload={
            "effect_kind": GENERIC_RULE_IR_CHARGE_ROLL_MODIFIER_EFFECT_KIND,
            "source_rule_id": source_rule_id,
            "stratagem_id": use_record.stratagem_id,
            "stratagem_use_id": use_record.use_id,
            "target_unit_instance_id": target_unit_id,
            "roll_type": "charge",
            "delta": _required_rule_effect_int_parameter(effect_payload, "delta"),
            "generic_rule_execution_result": rule_result_payload,
            "generic_rule_effect": validate_json_value(effect_payload),
        },
    )
    state.record_persisting_effect(effect)
    decisions.event_log.append(
        "generic_stratagem_charge_roll_modifier_registered",
        _event_payload(state=state, context=context, use_record=use_record, effect=effect),
    )


def resolve_generic_rule_ir_context_battle_shock(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
    battle_shock_runtime: BattleShockTestRuntime | None,
) -> None:
    required_source_keyword = _optional_rule_effect_string_parameter(
        effect_payload,
        "required_source_keyword",
    )
    if required_source_keyword is not None:
        source_unit_id = _single_execution_target_unit_id(state=state, use_record=use_record)
        if not unit_has_keyword(
            rules_unit_view_by_id(state=state, unit_instance_id=source_unit_id),
            required_source_keyword,
        ):
            return
    target_unit_id = rule_effect_target_unit_id_for_context(
        context=context,
        use_record=use_record,
        context_key=_required_rule_effect_string_parameter(
            effect_payload,
            "target_unit_context_key",
        ),
    )
    resolve_generic_rule_ir_battle_shock_target(
        state=state,
        decisions=decisions,
        context=context,
        use_record=use_record,
        effect_payload=effect_payload,
        target_unit_id=target_unit_id,
        battle_shock_runtime=battle_shock_runtime,
    )


def resolve_generic_rule_ir_selected_battle_shock(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
    battle_shock_runtime: BattleShockTestRuntime | None,
) -> None:
    resolve_generic_rule_ir_battle_shock_target(
        state=state,
        decisions=decisions,
        context=context,
        use_record=use_record,
        effect_payload=effect_payload,
        target_unit_id=effect_selection_unit_id(
            use_record,
            expected_selection_kind=_required_rule_effect_string_parameter(
                effect_payload,
                "effect_selection_kind",
            ),
        ),
        battle_shock_runtime=battle_shock_runtime,
    )


def apply_generic_rule_ir_reserve_removal(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
) -> None:
    if _required_rule_effect_string_parameter(effect_payload, "placement_kind") != (
        "strategic_reserves"
    ):
        raise GameLifecycleError("Generic reserve removal requires Strategic Reserves.")
    if _required_rule_effect_string_parameter(effect_payload, "operation") != "remove_to_reserves":
        raise GameLifecycleError("Generic reserve removal requires remove_to_reserves.")
    if _required_rule_effect_string_parameter(effect_payload, "reserve_origin") != (
        ReserveOrigin.DURING_BATTLE_STRATAGEM.value
    ):
        raise GameLifecycleError("Generic reserve removal requires Stratagem origin.")
    from warhammer40k_core.engine.faction_resource_transfer import prepare_faction_resource_transfer
    from warhammer40k_core.engine.stratagem_effect_modes import selected_effect_mode

    source_rule_id = _rule_effect_source_id(effect_payload)
    mode = selected_effect_mode(use_record.effect_payload, use_record.effect_selection)
    transfer = (
        prepare_faction_resource_transfer(
            state=state,
            payer_id=use_record.player_id,
            resource_kind=mode.resource_kind,
            amount=mode.resource_cost,
            source_id=use_record.use_id,
        )
        if mode is not None and mode.resource_kind is not None
        else None
    )
    required_arrival_round_offset = _optional_rule_effect_int_parameter(
        effect_payload,
        "required_arrival_battle_round_offset",
    )
    required_arrival_timing = _optional_rule_effect_string_parameter(
        effect_payload,
        "required_arrival_timing",
    )
    if required_arrival_round_offset is not None and required_arrival_timing is not None:
        raise GameLifecycleError(
            "Generic reserve removal arrival timing must use one timing descriptor."
        )
    if required_arrival_timing is not None and (
        required_arrival_timing != "next_owner_movement_phase"
    ):
        raise GameLifecycleError("Generic reserve removal arrival timing is unsupported.")
    required_arrival_battle_round = None
    if required_arrival_round_offset is not None:
        required_arrival_battle_round = context.battle_round + required_arrival_round_offset
    elif required_arrival_timing is not None:
        active_player_index = state.turn_order.index(context.active_player_id)
        owner_player_index = state.turn_order.index(use_record.player_id)
        required_arrival_battle_round = (
            context.battle_round
            if owner_player_index > active_player_index
            else context.battle_round + 1
        )
    required_arrival_phase = _optional_rule_effect_string_parameter(
        effect_payload,
        "required_arrival_phase",
    )
    required_arrival_source_rule_id = _optional_rule_effect_string_parameter(
        effect_payload,
        "required_arrival_source_rule_id",
    )
    required_arrival_placement_kind = _optional_rule_effect_string_parameter(
        effect_payload,
        "required_arrival_placement_kind",
    )
    required_arrival_fields = (
        required_arrival_battle_round,
        required_arrival_phase,
        required_arrival_source_rule_id,
    )
    if any(value is not None for value in required_arrival_fields) and any(
        value is None for value in required_arrival_fields
    ):
        raise GameLifecycleError("Generic reserve removal required arrival is incomplete.")
    if required_arrival_round_offset is not None and required_arrival_round_offset <= 0:
        raise GameLifecycleError("Generic reserve removal arrival offset must be positive.")
    reserve_payloads: list[JsonValue] = []
    reserve_entries: list[tuple[PrimaryReserveEntryProvider, ReserveState]] = []
    for unit_id in generic_rule_ir_execution_target_unit_ids(state=state, use_record=use_record):
        target_rules_unit_id = rules_unit_view_by_id(
            state=state,
            unit_instance_id=unit_id,
        ).unit_instance_id
        provider = primary_reserve_entry_provider_from_accepted_stratagem_use(
            state=state,
            decisions=decisions,
            use_record=use_record,
            source_rule_id=source_rule_id,
            target_rules_unit_instance_id=target_rules_unit_id,
            executed_effect_payload=effect_payload,
        )
        reserve_state = state.reposition_unit_to_strategic_reserves(
            decisions=decisions,
            player_id=use_record.player_id,
            unit_instance_id=unit_id,
            provider=provider,
            reserve_origin=ReserveOrigin.DURING_BATTLE_STRATAGEM,
            source_rule_ids=(source_rule_id,),
            required_arrival_battle_round=required_arrival_battle_round,
            required_arrival_phase=required_arrival_phase,
            required_arrival_source_rule_id=required_arrival_source_rule_id,
            required_arrival_placement_kind=required_arrival_placement_kind,
        )
        reserve_payloads.append(validate_json_value(reserve_state.to_payload()))
        reserve_entries.append((provider, reserve_state))
    if transfer is not None:
        state.replace_faction_resource_ledgers(list(transfer.updated_ledgers))
        decisions.event_log.append(
            "stratagem_faction_resource_transferred",
            {
                "use_id": use_record.use_id,
                "source_rule_id": source_rule_id,
                "spend": validate_json_value(transfer.spend.to_payload()),
                "gain": validate_json_value(transfer.gain.to_payload()),
            },
        )
    source_terminal_event = decisions.event_log.append(
        GENERIC_STRATAGEM_RESERVE_REMOVAL_RESOLVED_EVENT,
        {
            "game_id": state.game_id,
            "player_id": use_record.player_id,
            "battle_round": use_record.battle_round,
            "phase": use_record.phase.value,
            "active_player_id": context.active_player_id,
            "stratagem_use": validate_json_value(use_record.to_payload()),
            "reserve_states": reserve_payloads,
            "generic_rule_effect": validate_json_value(effect_payload),
            "stratagem_effect_payload": validate_json_value(use_record.effect_payload),
            **primary_reserve_entry_source_terminal_bindings_payload(tuple(reserve_entries)),
        },
    )
    for provider, reserve_state in reserve_entries:
        record_primary_reserve_entry_provider_terminal_event(
            event_log=decisions.event_log,
            provider=provider,
            reserve_state=reserve_state,
            source_terminal_event=source_terminal_event,
        )


def resolve_generic_rule_ir_restore_lost_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result_payload: JsonValue,
    effect_payload: dict[str, JsonValue],
) -> None:
    target_unit_id = _single_execution_target_unit_id(state=state, use_record=use_record)
    amount = _required_rule_effect_int_parameter(effect_payload, "amount")
    if amount <= 0:
        raise GameLifecycleError("Generic wound restoration amount must be positive.")
    from warhammer40k_core.engine.healing import resolve_healing_until_blocked

    healing_effect = _healing_effect(
        state=state,
        decisions=decisions,
        use_record=use_record,
        effect_payload=effect_payload,
        effect_id=f"{use_record.use_id}:restore-lost-wounds:{target_unit_id}",
        target_unit_id=target_unit_id,
        amount=amount,
        source_context={
            "source_kind": "generic_rule_ir_stratagem",
            "stratagem_use": validate_json_value(use_record.to_payload()),
            "generic_rule_execution_result": rule_result_payload,
            "generic_rule_effect": validate_json_value(effect_payload),
            "single_model_heal": True,
            "heal_wounded_models_only": True,
        },
    )
    resolved, pending = resolve_healing_until_blocked(
        state=state,
        decisions=decisions,
        ruleset_descriptor=ruleset_descriptor,
        effect=healing_effect,
    )
    _emit_healing_runtime_event(
        decisions=decisions,
        event_type="generic_stratagem_restore_lost_wounds_resolved",
        context=context,
        use_record=use_record,
        healing_effect=resolved,
        pending_request_id=None if pending is None else pending.request_id,
    )


def resolve_generic_rule_ir_return_destroyed_target(
    *,
    state: GameState,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result_payload: JsonValue,
    effect_payload: dict[str, JsonValue],
) -> None:
    target_unit_id = _single_execution_target_unit_id(state=state, use_record=use_record)
    target_unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
    if not _unit_has_required_keyword_sequence(target_unit, effect_payload=effect_payload):
        return
    excluded_keyword = _optional_rule_effect_string_parameter(effect_payload, "excluded_keyword")
    if excluded_keyword is not None and unit_has_keyword(target_unit, excluded_keyword):
        return
    from warhammer40k_core.engine.healing import resolve_healing_until_blocked

    healing_effect = _healing_effect(
        state=state,
        decisions=decisions,
        use_record=use_record,
        effect_payload=effect_payload,
        effect_id=f"{use_record.use_id}:return-destroyed-target:{target_unit_id}",
        target_unit_id=target_unit_id,
        amount=1,
        source_context={
            "source_kind": "generic_rule_ir_stratagem",
            "stratagem_use": validate_json_value(use_record.to_payload()),
            "generic_rule_execution_result": rule_result_payload,
            "generic_rule_effect": validate_json_value(effect_payload),
            "revive_destroyed_models_only": True,
            "revive_model_full_health": _required_rule_effect_string_parameter(
                effect_payload,
                "restore_wounds_mode",
            )
            == "full_health",
        },
    )
    resolved, pending = resolve_healing_until_blocked(
        state=state,
        decisions=decisions,
        ruleset_descriptor=ruleset_descriptor,
        effect=healing_effect,
    )
    _emit_healing_runtime_event(
        decisions=decisions,
        event_type="generic_stratagem_return_destroyed_target_resolved",
        context=context,
        use_record=use_record,
        healing_effect=resolved,
        pending_request_id=None if pending is None else pending.request_id,
    )


def charge_roll_modifiers_from_generic_rule_ir(
    *,
    state: GameState,
    unit_instance_id: str,
    current_roll_modifiers: tuple[RollModifier, ...],
) -> tuple[RollModifier, ...]:
    unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    modifiers = list(current_roll_modifiers)
    for effect in state.persisting_effects_for_unit(unit_id):
        payload = effect.effect_payload
        if not isinstance(payload, dict):
            continue
        if payload.get("effect_kind") != GENERIC_RULE_IR_CHARGE_ROLL_MODIFIER_EFFECT_KIND:
            continue
        if unit_id not in effect.target_unit_instance_ids:
            raise GameLifecycleError("Generic charge modifier target drift.")
        if payload.get("roll_type") != "charge":
            raise GameLifecycleError("Generic charge modifier roll_type drift.")
        delta = payload.get("delta")
        if type(delta) is not int:
            raise GameLifecycleError("Generic charge modifier delta must be an int.")
        source_id = payload.get("source_rule_id")
        if type(source_id) is not str:
            raise GameLifecycleError("Generic charge modifier source_rule_id is missing.")
        modifiers.append(
            RollModifier(
                modifier_id=effect.effect_id,
                source_id=_validate_identifier("source_rule_id", source_id),
                operand=delta,
            )
        )
    return tuple(sorted(modifiers, key=lambda modifier: modifier.modifier_id))


def _resolve_generic_roll_pool_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
) -> None:
    required_keyword = _optional_rule_effect_string_parameter(
        effect_payload,
        "required_target_keyword",
    )
    if required_keyword is not None:
        unit_id = _single_execution_target_unit_id(state=state, use_record=use_record)
        unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        if not unit_has_keyword(unit, required_keyword):
            return
    if use_record.effect_selection is None:
        from warhammer40k_core.engine.movement_phase_engagement_history import (
            ALLOW_EMPTY_PHASE_START_ENGAGEMENT,
            has_known_empty_movement_phase_start_engagement,
        )

        if _rule_effect_parameter(
            effect_payload, ALLOW_EMPTY_PHASE_START_ENGAGEMENT
        ) is True and has_known_empty_movement_phase_start_engagement(context.trigger_payload):
            return
    target_unit_id = effect_selection_unit_id(
        use_record,
        expected_selection_kind=_required_rule_effect_string_parameter(
            effect_payload,
            "effect_selection_kind",
        ),
    )
    quantity = _required_rule_effect_int_parameter(effect_payload, "roll_quantity")
    sides = _required_rule_effect_int_parameter(effect_payload, "roll_sides")
    threshold = _required_rule_effect_int_parameter(effect_payload, "success_threshold")
    wounds_per_success = _required_rule_effect_int_parameter(
        effect_payload,
        "mortal_wounds_per_success",
    )
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    rolls = tuple(
        manager.roll(
            DiceRollSpec(
                expression=DiceExpression(quantity=1, sides=sides),
                reason=f"{use_record.stratagem_id} mortal wound roll {index} for {target_unit_id}",
                roll_type=_required_rule_effect_string_parameter(effect_payload, "roll_type"),
                actor_id=use_record.player_id,
            )
        )
        for index in range(1, quantity + 1)
    )
    mortal_wounds = sum(wounds_per_success for roll in rolls if roll.current_total >= threshold)
    resolution_payload = validate_json_value(
        {
            "game_id": state.game_id,
            "player_id": use_record.player_id,
            "battle_round": use_record.battle_round,
            "phase": use_record.phase.value,
            "stratagem_use": use_record.to_payload(),
            "effect_kind": _required_rule_effect_string_parameter(
                effect_payload,
                "replay_effect_kind",
            ),
            "target_unit_instance_id": target_unit_id,
            "rolls": [roll.to_payload() for roll in rolls],
            "mortal_wounds": mortal_wounds,
            "generic_rule_effect": validate_json_value(effect_payload),
        }
    )
    if not mortal_wounds:
        _emit_generic_roll_pool_mortal_wounds_resolved(
            decisions=decisions,
            resolution_payload=_json_object(
                resolution_payload,
                "generic roll-pool resolution",
            ),
            application=None,
        )
        return
    source_unit_id = None
    if (
        _optional_rule_effect_string_parameter(effect_payload, "source_unit_context_key")
        is not None
    ):
        source_unit_id = rule_effect_source_unit_id_for_context(
            context=context, use_record=use_record, effect_payload=effect_payload
        )
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{use_record.use_id}:mortal-wounds:{target_unit_id}",
        source_rule_id=_rule_effect_source_id(effect_payload),
        source_context=validate_json_value(
            {
                "source_kind": GENERIC_RULE_IR_MORTAL_WOUNDS_SOURCE_KIND,
                "resolution_kind": "roll_pool",
                "phase": use_record.phase.value,
                "resolution_payload": resolution_payload,
            }
        ),
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=use_record.player_id,
            source_rules_unit_instance_id=source_unit_id,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase(use_record.phase.value),
            source_step="generic_stratagem_mortal_wounds",
        ),
        target_unit_instance_id=target_unit_id,
        mortal_wounds=mortal_wounds,
        spill_over=_required_rule_effect_bool_parameter(effect_payload, "spill_over"),
        defender_player_id=_unit_owner_player_id(state=state, unit_instance_id=target_unit_id),
    )
    routed = continue_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=manager,
    )
    _resolve_routed_generic_rule_ir_mortal_wounds(
        state=state,
        decisions=decisions,
        routed_request=routed.request,
        routed_application=routed.application,
        routed_progress=routed.progress,
    )


def _resolve_generic_roll_per_context_target_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
) -> None:
    target_unit_ids = _trigger_payload_identifier_list(
        context,
        key=_required_rule_effect_string_parameter(effect_payload, "target_unit_context_key"),
    )
    source_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_single_execution_target_unit_id(state=state, use_record=use_record),
    )
    bonus = _source_keyword_bonus(source_unit=source_unit, effect_payload=effect_payload)
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    target_plans: list[JsonValue] = []
    for target_unit_id in target_unit_ids:
        roll = manager.roll(
            DiceRollSpec(
                expression=DiceExpression(
                    quantity=_required_rule_effect_int_parameter(effect_payload, "roll_quantity"),
                    sides=_required_rule_effect_int_parameter(effect_payload, "roll_sides"),
                    modifier=bonus,
                ),
                reason=f"{use_record.stratagem_id} mortal wound roll for {target_unit_id}",
                roll_type=_required_rule_effect_string_parameter(effect_payload, "roll_type"),
                actor_id=use_record.player_id,
            )
        )
        mortal_wounds = _context_target_mortal_wounds(
            manager=manager,
            use_record=use_record,
            target_unit_id=target_unit_id,
            modified_total=roll.current_total,
            effect_payload=effect_payload,
        )
        target_plans.append(
            {
                "target_unit_instance_id": target_unit_id,
                "roll": validate_json_value(roll.to_payload()),
                "mortal_wounds": mortal_wounds,
            }
        )
    batch_payload = validate_json_value(
        {
            "game_id": state.game_id,
            "player_id": use_record.player_id,
            "battle_round": use_record.battle_round,
            "phase": use_record.phase.value,
            "stratagem_use": validate_json_value(use_record.to_payload()),
            "effect_kind": _required_rule_effect_string_parameter(
                effect_payload,
                "replay_effect_kind",
            ),
            "generic_rule_effect": validate_json_value(effect_payload),
            "use_id": use_record.use_id,
        }
    )
    _continue_generic_rule_ir_per_target_mortal_wounds(
        state=state,
        decisions=decisions,
        manager=manager,
        batch_payload=_json_object(batch_payload, "generic mortal-wound batch"),
        remaining_plans=tuple(
            _json_object(plan, "generic mortal-wound target plan") for plan in target_plans
        ),
        completed_results=(),
    )


def apply_generic_rule_ir_mortal_wound_decision(
    context: MortalWoundFeelNoPainContinuationContext,
) -> LifecycleStatus | None:
    if type(context) is not MortalWoundFeelNoPainContinuationContext:
        raise GameLifecycleError("Generic RuleIR mortal wound continuation requires context.")
    routed = resolve_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _resolve_routed_generic_rule_ir_mortal_wounds(
        state=context.state,
        decisions=context.decisions,
        routed_request=routed.request,
        routed_application=routed.application,
        routed_progress=routed.progress,
    )


def _resolve_routed_generic_rule_ir_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    routed_request: DecisionRequest | None,
    routed_application: MortalWoundApplication | None,
    routed_progress: MortalWoundApplicationProgress,
) -> LifecycleStatus | None:
    source_context = _json_object(
        routed_progress.source_context,
        "generic RuleIR mortal-wound source context",
    )
    if source_context.get("source_kind") != GENERIC_RULE_IR_MORTAL_WOUNDS_SOURCE_KIND:
        raise GameLifecycleError("Generic RuleIR mortal-wound source kind drifted.")
    resolution_kind = _required_payload_string(source_context, "resolution_kind")
    if routed_request is not None:
        decisions.request_decision(routed_request)
        decisions.event_log.append(
            "generic_stratagem_mortal_wounds_pending",
            validate_json_value(
                {
                    "source_rule_id": routed_progress.source_rule_id,
                    "resolution_kind": resolution_kind,
                    "target_unit_instance_id": routed_progress.target_unit_instance_id,
                    "decision_request_id": routed_request.request_id,
                    "remaining_mortal_wounds": routed_progress.remaining_mortal_wounds,
                }
            ),
        )
        return LifecycleStatus.waiting_for_decision(
            stage=GameLifecycleStage.BATTLE,
            decision_request=routed_request,
            payload={
                "phase": _required_payload_string(source_context, "phase"),
                "decision_type": routed_request.decision_type,
                "source_rule_id": routed_progress.source_rule_id,
                "source_kind": GENERIC_RULE_IR_MORTAL_WOUNDS_SOURCE_KIND,
                "target_unit_instance_id": routed_progress.target_unit_instance_id,
                "remaining_mortal_wounds": routed_progress.remaining_mortal_wounds,
            },
        )
    if routed_application is None:
        raise GameLifecycleError("Generic RuleIR mortal-wound routing did not complete.")
    if resolution_kind == "roll_pool":
        _emit_generic_roll_pool_mortal_wounds_resolved(
            decisions=decisions,
            resolution_payload=_json_object(
                source_context.get("resolution_payload"),
                "generic roll-pool resolution",
            ),
            application=routed_application,
        )
        return None
    if resolution_kind != "roll_per_context_target":
        raise GameLifecycleError("Generic RuleIR mortal-wound resolution kind drifted.")
    current_plan = _json_object(
        source_context.get("current_plan"),
        "generic mortal-wound current target plan",
    )
    completed_results = tuple(
        _json_object(result, "generic mortal-wound completed result")
        for result in _json_array(
            source_context.get("completed_results"),
            "generic mortal-wound completed results",
        )
    )
    completed_results = (
        *completed_results,
        _completed_generic_target_result(
            plan=current_plan,
            application=routed_application,
        ),
    )
    return _continue_generic_rule_ir_per_target_mortal_wounds(
        state=state,
        decisions=decisions,
        manager=DiceRollManager(state.private_rng_seed, event_log=decisions.event_log),
        batch_payload=_json_object(
            source_context.get("batch_payload"),
            "generic mortal-wound batch",
        ),
        remaining_plans=tuple(
            _json_object(plan, "generic mortal-wound target plan")
            for plan in _json_array(
                source_context.get("remaining_plans"),
                "generic mortal-wound remaining plans",
            )
        ),
        completed_results=completed_results,
    )


def _continue_generic_rule_ir_per_target_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    manager: DiceRollManager,
    batch_payload: dict[str, JsonValue],
    remaining_plans: tuple[dict[str, JsonValue], ...],
    completed_results: tuple[dict[str, JsonValue], ...],
) -> LifecycleStatus | None:
    pending_plans = remaining_plans
    resolved_results = completed_results
    while pending_plans:
        current_plan = next(iter(pending_plans))
        pending_plans = pending_plans[1:]
        mortal_wounds = _required_payload_int(current_plan, "mortal_wounds")
        if mortal_wounds == 0:
            resolved_results = (
                *resolved_results,
                _completed_generic_target_result(plan=current_plan, application=None),
            )
            continue
        target_unit_id = _required_payload_string(current_plan, "target_unit_instance_id")
        phase = BattlePhase(_required_payload_string(batch_payload, "phase"))
        effect_payload = _json_object(
            batch_payload.get("generic_rule_effect"),
            "generic RuleIR mortal-wound effect",
        )
        progress = MortalWoundApplicationProgress.start(
            application_id=(
                f"{_required_payload_string(batch_payload, 'use_id')}:mortal-wounds:"
                f"{target_unit_id}"
            ),
            source_rule_id=_rule_effect_source_id(effect_payload),
            source_context=validate_json_value(
                {
                    "source_kind": GENERIC_RULE_IR_MORTAL_WOUNDS_SOURCE_KIND,
                    "resolution_kind": "roll_per_context_target",
                    "phase": phase.value,
                    "batch_payload": batch_payload,
                    "current_plan": current_plan,
                    "remaining_plans": list(pending_plans),
                    "completed_results": list(resolved_results),
                }
            ),
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id=_required_payload_string(batch_payload, "player_id"),
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=phase,
                source_step="generic_stratagem_mortal_wounds",
            ),
            target_unit_instance_id=target_unit_id,
            mortal_wounds=mortal_wounds,
            spill_over=_required_rule_effect_bool_parameter(effect_payload, "spill_over"),
            defender_player_id=_unit_owner_player_id(
                state=state,
                unit_instance_id=target_unit_id,
            ),
        )
        routed = continue_mortal_wound_application(
            state=state,
            decisions=decisions,
            request_id=state.next_decision_request_id(),
            progress=progress,
            dice_manager=manager,
        )
        status = _resolve_routed_generic_rule_ir_mortal_wounds(
            state=state,
            decisions=decisions,
            routed_request=routed.request,
            routed_application=routed.application,
            routed_progress=routed.progress,
        )
        if status is not None:
            return status
        return None
    decisions.event_log.append(
        "generic_stratagem_roll_per_target_mortal_wounds_resolved",
        validate_json_value(
            {
                **{key: value for key, value in batch_payload.items() if key != "use_id"},
                "target_results": list(resolved_results),
            }
        ),
    )
    return None


def _completed_generic_target_result(
    *,
    plan: dict[str, JsonValue],
    application: MortalWoundApplication | None,
) -> dict[str, JsonValue]:
    return {
        **plan,
        "mortal_wound_application": (
            validate_json_value(application.to_payload()) if application is not None else None
        ),
    }


def _emit_generic_roll_pool_mortal_wounds_resolved(
    *,
    decisions: DecisionController,
    resolution_payload: dict[str, JsonValue],
    application: MortalWoundApplication | None,
) -> None:
    decisions.event_log.append(
        "generic_stratagem_roll_pool_mortal_wounds_resolved",
        validate_json_value(
            {
                **resolution_payload,
                "mortal_wound_application": (
                    validate_json_value(application.to_payload())
                    if application is not None
                    else None
                ),
            }
        ),
    )


def _context_target_mortal_wounds(
    *,
    manager: DiceRollManager,
    use_record: StratagemUseRecord,
    target_unit_id: str,
    modified_total: int,
    effect_payload: dict[str, JsonValue],
) -> int:
    if 4 <= modified_total <= 5:
        value = _rule_effect_parameter(effect_payload, "mortal_wounds_on_4_5")
        if value != "D3":
            raise GameLifecycleError("Generic mortal wounds 4-5 value is unsupported.")
        return manager.roll_d3(
            reason=f"{use_record.stratagem_id} mortal wounds for {target_unit_id}",
            roll_type=f"{_required_rule_effect_string_parameter(effect_payload, 'roll_type')}_d3",
            actor_id=use_record.player_id,
        ).value
    if modified_total >= 6:
        return _required_rule_effect_int_parameter(effect_payload, "mortal_wounds_on_6_plus")
    return 0


def resolve_generic_rule_ir_battle_shock_target(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
    target_unit_id: str,
    battle_shock_runtime: BattleShockTestRuntime | None,
) -> BattleShockTestExecution:
    if type(battle_shock_runtime) is not BattleShockTestRuntime:
        raise GameLifecycleError("Generic Battle-shock requires loaded runtime authority.")
    target_rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
    canonical_target_id = target_rules_unit.unit_instance_id
    generic_modifiers = _generic_battle_shock_modifiers(
        context=context,
        use_record=use_record,
        effect_payload=effect_payload,
        target_unit_id=canonical_target_id,
        state=state,
    )
    active_player_id = state.active_player_id
    if active_player_id is None:
        raise GameLifecycleError("Generic Battle-shock requires an active player.")
    return resolve_battle_shock_test(
        runtime=battle_shock_runtime,
        state=state,
        decisions=decisions,
        request_id=f"{use_record.use_id}:battle-shock:{canonical_target_id}",
        target_unit_instance_id=canonical_target_id,
        reason=BattleShockTestReason.FORCED_BY_STRATAGEM,
        active_player_id=active_player_id,
        phase=BattlePhase(use_record.phase.value),
        phase_start_battle_shocked_unit_ids=tuple(sorted(state.battle_shocked_unit_ids)),
        passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
        source_kind=STRATAGEM_BATTLE_SHOCK_SOURCE_KIND,
        source_payload={
            "source_stratagem_use": validate_json_value(use_record.to_payload()),
            "generic_rule_effect": validate_json_value(effect_payload),
        },
        resolved_event_types=("battle_shock_test_resolved",),
        pending_phase_body_status="stratagem_battle_shock_reroll_pending",
        additional_modifier_applications=battle_shock_modifier_applications_from_modifiers(
            provider_id=use_record.handler_id,
            modifiers=generic_modifiers,
        ),
    )


def _generic_battle_shock_modifiers(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
    target_unit_id: str,
) -> tuple[RollModifier, ...]:
    from warhammer40k_core.engine.command_shock_radius import PENALTY
    from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext

    modifier = _optional_rule_effect_int_parameter(effect_payload, "battle_shock_delta")
    if (
        modifier is None
        and (penalty := _optional_rule_effect_int_parameter(effect_payload, PENALTY)) is not None
    ):
        unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
        strength = BelowHalfStrengthContext.from_rules_unit(
            rules_unit=unit,
            starting_strength=state.starting_strength_record_for_unit(target_unit_id),
            current_model_ids=tuple(sorted(m.model_instance_id for m in unit.alive_models())),
        )
        if not strength.is_below_half_strength:
            return ()
        modifier = penalty
    if modifier is None:
        modifier = _optional_rule_effect_int_parameter(
            effect_payload, "modifier_if_destroyed_target"
        )
        if modifier is None or target_unit_id not in destroyed_target_unit_ids_from_context(
            context
        ):
            return ()
    source_suffix = _optional_rule_effect_string_parameter(
        effect_payload,
        "modifier_source_suffix",
    )
    return (
        RollModifier(
            modifier_id=f"{use_record.use_id}:{source_suffix or 'battle-shock-modifier'}",
            source_id=_rule_effect_source_id(effect_payload),
            operand=modifier,
        ),
    )


def _healing_effect(
    *,
    state: GameState,
    decisions: DecisionController,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
    effect_id: str,
    target_unit_id: str,
    amount: int,
    source_context: dict[str, JsonValue],
) -> HealingEffect:
    from warhammer40k_core.engine.healing import HealingEffect

    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
    return HealingEffect(
        effect_id=effect_id,
        target_unit_instance_id=target_unit_id,
        amount=amount,
        opposing_player_id=_opposing_player_id(state=state, player_id=use_record.player_id),
        selection_actor_player_id=_selection_actor_player_id(
            use_record=use_record,
            effect_payload=effect_payload,
        ),
        source_rule_id=_rule_effect_source_id(effect_payload),
        source_context=validate_json_value(source_context),
        phase_start_model_ids=healing_phase_start_model_ids(
            state=state,
            decisions=decisions,
            rules_unit=rules_unit,
        ),
    )


def _emit_healing_runtime_event(
    *,
    decisions: DecisionController,
    event_type: str,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    healing_effect: HealingEffect,
    pending_request_id: str | None,
) -> None:
    decisions.event_log.append(
        event_type,
        {
            "game_id": context.game_id,
            "player_id": use_record.player_id,
            "battle_round": use_record.battle_round,
            "phase": use_record.phase.value,
            "active_player_id": context.active_player_id,
            "stratagem_use": validate_json_value(use_record.to_payload()),
            "healing_effect": validate_json_value(healing_effect.to_payload()),
            "pending_request_id": pending_request_id,
        },
    )


def _selection_actor_player_id(
    *,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
) -> str | None:
    actor = _optional_rule_effect_string_parameter(effect_payload, "selection_actor")
    if actor is None:
        return None
    if actor != "owner":
        raise GameLifecycleError("Generic healing selection actor is unsupported.")
    return use_record.player_id


def _unit_has_required_keyword_sequence(
    unit: RulesUnitView,
    *,
    effect_payload: dict[str, JsonValue],
) -> bool:
    required_keywords = _optional_rule_effect_string_tuple_parameter(
        effect_payload,
        "required_keyword_sequence",
    )
    if required_keywords is None:
        return True
    return all(unit_has_keyword(unit, keyword) for keyword in required_keywords)


def _single_execution_target_unit_id(*, state: GameState, use_record: StratagemUseRecord) -> str:
    target_ids = generic_rule_ir_execution_target_unit_ids(state=state, use_record=use_record)
    if len(target_ids) != 1:
        raise GameLifecycleError("Generic RuleIR effect requires one target unit.")
    return target_ids[0]


def _source_keyword_bonus(
    *,
    source_unit: RulesUnitView,
    effect_payload: dict[str, JsonValue],
) -> int:
    keyword = _optional_rule_effect_string_parameter(effect_payload, "bonus_if_source_has_keyword")
    if keyword is None or not unit_has_keyword(source_unit, keyword):
        return 0
    return _required_rule_effect_int_parameter(effect_payload, "bonus")


def _trigger_payload_identifier_list(
    context: StratagemEligibilityContext,
    *,
    key: str,
) -> tuple[str, ...]:
    requested_key = _validate_identifier("trigger_payload key", key)
    payload = context.trigger_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Generic Stratagem requires structured trigger payload.")
    context_value = payload.get(requested_key)
    if not isinstance(context_value, list):
        raise GameLifecycleError("Generic Stratagem trigger payload list is missing.")
    identifiers = tuple(
        _validate_identifier(requested_key, value) for value in context_value if type(value) is str
    )
    if len(identifiers) != len(context_value):
        raise GameLifecycleError("Generic Stratagem trigger payload list must contain IDs.")
    if not identifiers:
        raise GameLifecycleError("Generic Stratagem trigger payload list must not be empty.")
    return tuple(sorted(identifiers))


def _opposing_player_id(*, state: GameState, player_id: str) -> str:
    opponents = tuple(candidate for candidate in state.player_ids if candidate != player_id)
    if len(opponents) != 1:
        raise GameLifecycleError("Generic healing requires exactly one opposing player.")
    return opponents[0]


def _unit_owner_player_id(*, state: GameState, unit_instance_id: str) -> str:
    return rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id).owner_player_id


def _json_object(value: JsonValue, label: str) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise GameLifecycleError(f"{label} must be an object.")
    return value


def _json_array(value: JsonValue, label: str) -> list[JsonValue]:
    if not isinstance(value, list):
        raise GameLifecycleError(f"{label} must be an array.")
    return value


def _required_payload_string(payload: dict[str, JsonValue], key: str) -> str:
    value = payload.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Generic mortal-wound payload {key} must be a string.")
    return _validate_identifier(key, value)


def _required_payload_int(payload: dict[str, JsonValue], key: str) -> int:
    value = payload.get(key)
    if type(value) is not int or value < 0:
        raise GameLifecycleError(f"Generic mortal-wound payload {key} must be a non-negative int.")
    return value


def _event_payload(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect: PersistingEffect,
) -> dict[str, JsonValue]:
    return {
        "game_id": state.game_id,
        "player_id": use_record.player_id,
        "battle_round": use_record.battle_round,
        "phase": use_record.phase.value,
        "active_player_id": context.active_player_id,
        "stratagem_use": validate_json_value(use_record.to_payload()),
        "persisting_effect": validate_json_value(effect.to_payload()),
    }


def _rule_effect_parameter(effect_payload: dict[str, JsonValue], key: str) -> JsonValue:
    requested_key = _validate_identifier("generic Stratagem effect parameter", key)
    effect = effect_payload.get("effect")
    if not isinstance(effect, dict):
        raise GameLifecycleError("Generic Stratagem effect payload requires effect object.")
    parameters = effect.get("parameters")
    if not isinstance(parameters, list):
        raise GameLifecycleError("Generic Stratagem effect parameters must be a list.")
    for parameter in parameters:
        if not isinstance(parameter, dict):
            raise GameLifecycleError("Generic Stratagem effect parameter must be an object.")
        if parameter.get("key") == requested_key:
            return validate_json_value(parameter.get("value"))
    return None


def _rule_effect_source_id(effect_payload: dict[str, JsonValue]) -> str:
    value = effect_payload.get("source_id")
    if type(value) is not str:
        raise GameLifecycleError("Generic Stratagem effect payload requires source_id.")
    return _validate_identifier("generic Stratagem source_id", value)


def _required_rule_effect_string_parameter(
    effect_payload: dict[str, JsonValue],
    key: str,
) -> str:
    value = _rule_effect_parameter(effect_payload, key)
    if type(value) is not str:
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be a string.")
    return _validate_identifier(key, value)


def _optional_rule_effect_string_parameter(
    effect_payload: dict[str, JsonValue],
    key: str,
) -> str | None:
    value = _rule_effect_parameter(effect_payload, key)
    if value is None:
        return None
    if type(value) is not str:
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be a string.")
    return _validate_identifier(key, value)


def _required_rule_effect_int_parameter(effect_payload: dict[str, JsonValue], key: str) -> int:
    value = _rule_effect_parameter(effect_payload, key)
    if type(value) is not int:
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be an int.")
    return value


def _optional_rule_effect_int_parameter(
    effect_payload: dict[str, JsonValue],
    key: str,
) -> int | None:
    value = _rule_effect_parameter(effect_payload, key)
    if value is None:
        return None
    if type(value) is not int:
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be an int.")
    return value


def _required_rule_effect_bool_parameter(effect_payload: dict[str, JsonValue], key: str) -> bool:
    value = _rule_effect_parameter(effect_payload, key)
    if type(value) is not bool:
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be a bool.")
    return value


def _optional_rule_effect_string_tuple_parameter(
    effect_payload: dict[str, JsonValue],
    key: str,
) -> tuple[str, ...] | None:
    value = _rule_effect_parameter(effect_payload, key)
    if value is None:
        return None
    if not isinstance(value, list | tuple):
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be a list.")
    values: list[str] = []
    for item in value:
        if type(item) is not str:
            raise GameLifecycleError(
                f"Generic Stratagem effect parameter {key} must contain strings."
            )
        values.append(_validate_identifier(key, item))
    return tuple(values)
