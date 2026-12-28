from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.charge_effects import (
    CHARGE_AFTER_ADVANCE_EFFECT_KIND,
    CHARGE_AFTER_DISEMBARK,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.sticky_objective_control import StickyObjectiveControlState
from warhammer40k_core.engine.stratagems_generic_metadata import objective_marker_id_or_none
from warhammer40k_core.engine.stratagems_model import (
    StratagemEligibilityContext,
    StratagemUseRecord,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rule_execution import RuleExecutionResult
    from warhammer40k_core.engine.stratagem_use_history_authority import (
        FiniteStratagemUseHistoryAuthority,
    )
    from warhammer40k_core.rules.rule_ir import RuleIR

_validate_identifier = IdentifierValidator(GameLifecycleError)


MORTAL_FEEL_NO_PAIN_REGISTERED_EVENT = "generic_stratagem_mortal_feel_no_pain_registered"


def validate_restored_stratagem_effects(
    *,
    state: GameState,
    decisions: DecisionController,
    bundle: RuntimeContentBundle | None,
) -> None:
    """Reconcile active grants with paid use history and the loaded RuleIR."""
    from warhammer40k_core.engine.battle_shock_stratagem_authority import (
        historical_stratagem_generic_rule_execution_result,
    )
    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.effects import (
        GENERIC_RULE_EFFECT_KIND,
        EffectError,
        PersistingEffectPayload,
    )
    from warhammer40k_core.engine.fight_model_authority_history import (
        battle_rules_unit_model_ids_before_event,
    )
    from warhammer40k_core.engine.mortal_wound_allocation_permissions import (
        MORTAL_WOUND_ALLOCATION_PERMISSION_KIND,
        validate_mortal_wound_allocation_permission,
    )
    from warhammer40k_core.engine.rule_execution import scoped_rule_ir_from_execution_payload
    from warhammer40k_core.engine.stratagem_use_history_authority import (
        validate_finite_stratagem_use_history,
        validate_loaded_stratagem_use_provider,
    )
    from warhammer40k_core.engine.stratagems_model import GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.rules.rule_ir import RuleEffectKind

    if bundle is None:
        return
    records = {
        (player_id, record.definition.stratagem_id): record
        for player_id, index in bundle.stratagem_indexes_by_player_id.items()
        for trigger in (
            TimingTriggerKind.UNIT_SUFFERS_MORTAL_WOUND,
            TimingTriggerKind.MORTAL_WOUND_ALLOCATED,
            TimingTriggerKind.ATTACK_ALLOCATED,
        )
        for record in index.records_for(trigger)
        if record.definition.handler_id == GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
    }

    reroll_rules: dict[tuple[str, str], RuleIR] = {}
    for player_id, index in bundle.stratagem_indexes_by_player_id.items():
        for candidate in index.records_for(TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET):
            definition = candidate.definition
            if candidate.disabled or definition.handler_id != GENERIC_RULE_IR_STRATAGEM_HANDLER_ID:
                continue
            rule = scoped_rule_ir_from_execution_payload(definition.effect_payload)
            if _phase_reroll_slots(rule):
                key = (player_id, definition.stratagem_id)
                records[key] = candidate
                reroll_rules[key] = rule
    if not records:
        return
    source_ids = {record.definition.source_id for record in records.values()}
    events = decisions.event_log.records
    phase = state.current_battle_phase
    resolved_phase_index = -1
    if phase is not None:
        window = boundary_context(state, TimingTriggerKind.END_PHASE).timing_window.to_payload()
        resolved_phase_index = max(
            (
                index
                for index, event in enumerate(events)
                if event.event_type == "timing_window_resolved"
                and isinstance(event.payload, dict)
                and event.payload.get("timing_window") == window
            ),
            default=-1,
        )
    active_journal_uses = {
        use_id: source_id
        for event in events[resolved_phase_index + 1 :]
        if event.event_type == "stratagem_used"
        and isinstance(payload := event.payload, dict)
        and type(use_id := payload.get("use_id")) is str
        and type(source_id := payload.get("source_id")) is str
        and source_id in source_ids
        and payload.get("effects_resolved") is True
        and payload.get("battle_round") == state.battle_round
        and payload.get("phase") == phase
        and payload.get("active_player_id") == state.active_player_id
    }
    reroll_sources = {rule.source_id for rule in reroll_rules.values()}
    expected_rerolls: list[PersistingEffect] = []
    expected: list[PersistingEffect] = []
    for use in state.stratagem_use_records:
        if (
            not use.effects_resolved
            or use.battle_round != state.battle_round
            or use.phase != phase
            or use.active_player_id != state.active_player_id
            or (use.player_id, use.stratagem_id) not in records
        ):
            continue
        history = validate_finite_stratagem_use_history(
            state=state,
            event_records=events,
            decision_records=decisions.records,
            use_record=use,
            mutation_index=len(events),
        )
        validate_loaded_stratagem_use_provider(
            authority=history,
            runtime_content_bundle=bundle,
            built_in_handler_ids=frozenset({GENERIC_RULE_IR_STRATAGEM_HANDLER_ID}),
        )
        if history.used_event_index < resolved_phase_index:
            continue
        active_journal_uses.pop(use.use_id, None)
        if (use.player_id, use.stratagem_id) in reroll_rules:
            expected_rerolls.extend(
                _expected_stratagem_rerolls(
                    state=state,
                    decisions=decisions,
                    history=history,
                    rule=reroll_rules[(use.player_id, use.stratagem_id)],
                )
            )
            continue
        grants = tuple(
            effect
            for effect in historical_stratagem_generic_rule_execution_result(
                state=state, history=history
            ).effect_payloads
            if _rule_effect_parameter(effect, "ability") == "mortal_feel_no_pain"
        )
        if not grants:
            continue
        registrations = tuple(
            event.payload
            for event in events[history.used_event_index + 1 :]
            if event.event_type == MORTAL_FEEL_NO_PAIN_REGISTERED_EVENT
            and isinstance(event.payload, dict)
            and event.payload.get("stratagem_use_id") == use.use_id
        )
        if len(grants) != 1 or len(registrations) != 1:
            raise GameLifecycleError("Mortal-wound Feel No Pain registration authority drift.")
        permission_payload = registrations[0].get("permission")
        if not isinstance(permission_payload, dict):
            raise GameLifecycleError("Mortal-wound Feel No Pain registration lacks a permission.")
        try:
            permission = PersistingEffect.from_payload(
                cast(PersistingEffectPayload, permission_payload)
            )
        except (KeyError, EffectError) as exc:
            raise GameLifecycleError("Mortal-wound Feel No Pain permission is invalid.") from exc
        parameters = validate_mortal_wound_allocation_permission(permission)
        unit_id = _single_target_unit_id(use)
        if (
            permission.effect_id != _mortal_feel_no_pain_effect_id(use, unit_id)
            or permission.source_rule_id != _rule_effect_source_id(grants[0])
            or permission.owner_player_id != use.player_id
            or permission.target_unit_instance_ids != (unit_id,)
            or permission.started_battle_round != use.battle_round
            or permission.started_phase != use.phase
            or permission.expiration
            != _expiration_for_rule_effect_payload(
                effect_payload=grants[0], context=history.context, use_record=use
            )
            or parameters["occasion_id"] != use.timing_window_id
            or parameters["threshold"] != _rule_effect_parameter(grants[0], "threshold")
            or parameters.get("attack_threshold")
            != _rule_effect_parameter(grants[0], "attack_threshold")
            or parameters["decline_allowed"] is not False
            or parameters["target_model_instance_ids"]
            != list(
                battle_rules_unit_model_ids_before_event(
                    state=state,
                    event_records=events,
                    unit_instance_id=unit_id,
                    event_index=history.used_event_index,
                )
            )
        ):
            raise GameLifecycleError("Mortal-wound Feel No Pain grant source authority drift.")
        expected.append(permission)
    if active_journal_uses:
        if any(
            records[key].definition.source_id in active_journal_uses.values()
            for key in reroll_rules
        ):
            raise GameLifecycleError("Stratagem reroll use history is missing.")
        raise GameLifecycleError("Active mortal-wound Feel No Pain use history is missing.")
    # Select by source and effect kind. A restored grant cannot establish
    # its own authority by supplying a clause or index outside the loaded rule.
    actual_rerolls = [
        effect
        for effect in state.persisting_effects
        if effect.source_rule_id in reroll_sources
        and isinstance(payload := effect.effect_payload, dict)
        and payload.get("effect_kind") == GENERIC_RULE_EFFECT_KIND
        and isinstance(descriptor := payload.get("effect"), dict)
        and descriptor.get("kind") == RuleEffectKind.REROLL_PERMISSION.value
    ]
    if sorted(actual_rerolls, key=lambda e: e.effect_id) != sorted(
        expected_rerolls, key=lambda e: e.effect_id
    ):
        raise GameLifecycleError("Stratagem reroll grants lack exact active use authority.")
    stored = tuple(
        effect
        for effect in state.persisting_effects
        if effect.source_rule_id in source_ids
        and isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == MORTAL_WOUND_ALLOCATION_PERMISSION_KIND
    )
    if sorted(stored, key=lambda effect: effect.effect_id) != sorted(
        expected, key=lambda effect: effect.effect_id
    ):
        raise GameLifecycleError("Active mortal-wound Feel No Pain grants drifted.")


def _phase_reroll_slots(rule: RuleIR) -> set[tuple[str, int]]:
    from warhammer40k_core.rules.rule_ir import RuleDurationKind, RuleEffectKind

    return {
        (clause.clause_id, index)
        for clause in rule.clauses
        if clause.duration is not None
        and clause.duration.kind == RuleDurationKind.UNTIL_TIMING_ENDPOINT
        and any(p.key == "endpoint" and p.value == "phase" for p in clause.duration.parameters)
        for index, effect in enumerate(clause.effects)
        if effect.kind == RuleEffectKind.REROLL_PERMISSION
    }


def _expected_stratagem_rerolls(
    *,
    state: GameState,
    decisions: DecisionController,
    history: FiniteStratagemUseHistoryAuthority,
    rule: RuleIR,
) -> list[PersistingEffect]:
    from warhammer40k_core.engine.battle_shock_stratagem_authority import (
        historical_stratagem_generic_rule_execution_result,
        historical_stratagem_rule_context,
    )
    from warhammer40k_core.engine.effects import generic_rule_persisting_effect
    from warhammer40k_core.engine.generic_rule_effect_identity import (
        generic_rule_persisting_effect_id,
    )

    slots = _phase_reroll_slots(rule)
    context = historical_stratagem_rule_context(state=state, history=history)
    produced = historical_stratagem_generic_rule_execution_result(state=state, history=history)
    expected: list[PersistingEffect] = []
    for grant in produced.effect_payloads:
        clause_id = grant["clause_id"]
        index = grant["effect_index"]
        if type(clause_id) is not str or type(index) is not int:
            raise GameLifecycleError("Stratagem reroll effect slot is invalid.")
        if (clause_id, index) not in slots:
            continue
        if (
            sum(
                event.event_type == "rule_execution_effect_applied" and event.payload == grant
                for event in decisions.event_log.records[history.used_event_index + 1 :]
            )
            != 1
        ):
            raise GameLifecycleError("Stratagem reroll activation event drifted.")
        clause = next(item for item in rule.clauses if item.clause_id == clause_id)
        targets = context.target_unit_instance_ids
        expected.append(
            generic_rule_persisting_effect(
                effect_id=generic_rule_persisting_effect_id(
                    rule_ir=rule,
                    clause=clause,
                    effect_index=index,
                    context=context,
                    target_unit_instance_ids=targets,
                ),
                source_rule_id=rule.source_id,
                owner_player_id=context.player_id,
                target_unit_instance_ids=targets,
                started_battle_round=context.battle_round,
                started_phase=context.phase,
                expiration=_expiration_for_rule_effect_payload(
                    effect_payload=grant, context=history.context, use_record=history.use_record
                ),
                effect_payload=grant,
            )
        )
    return expected


def _mortal_feel_no_pain_effect_id(use: StratagemUseRecord, unit_id: str) -> str:
    return f"{use.use_id}:mortal-feel-no-pain:{unit_id}"


def record_generic_mortal_feel_no_pain_effect(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    effect_payload: dict[str, JsonValue],
) -> None:
    from warhammer40k_core.engine.mortal_wound_allocation_permissions import (
        mortal_wound_allocation_permission_effect,
    )

    unit_id = _single_target_unit_id(use_record)
    threshold = _rule_effect_parameter(effect_payload, "threshold")
    if type(threshold) is not int or context.timing_window_id is None:
        raise GameLifecycleError(
            "Mortal-wound Feel No Pain requires a threshold and timing window."
        )
    attack_threshold = _rule_effect_parameter(effect_payload, "attack_threshold")
    if attack_threshold is not None and type(attack_threshold) is not int:
        raise GameLifecycleError("Attack Feel No Pain requires an integer threshold.")
    effect = mortal_wound_allocation_permission_effect(
        state=state,
        effect_id=_mortal_feel_no_pain_effect_id(use_record, unit_id),
        source_rule_id=_rule_effect_source_id(effect_payload),
        target_unit_instance_id=unit_id,
        occasion_id=context.timing_window_id,
        threshold=threshold,
        attack_threshold=attack_threshold,
    )
    if effect.expiration != _expiration_for_rule_effect_payload(
        effect_payload=effect_payload, context=context, use_record=use_record
    ):
        raise GameLifecycleError("Mortal-wound Feel No Pain must expire at phase end.")
    state.record_persisting_effect(effect)
    decisions.event_log.append(
        MORTAL_FEEL_NO_PAIN_REGISTERED_EVENT,
        {
            "stratagem_use_id": use_record.use_id,
            "permission": validate_json_value(effect.to_payload()),
        },
    )


def record_generic_charge_after_advance_effect(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result: RuleExecutionResult,
    effect_payload: dict[str, JsonValue],
) -> None:
    _record_generic_charge_permission(
        after_disembark=False,
        state=state,
        decisions=decisions,
        context=context,
        use_record=use_record,
        rule_result=rule_result,
        effect_payload=effect_payload,
    )


def record_generic_charge_after_disembark_effect(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result: RuleExecutionResult,
    effect_payload: dict[str, JsonValue],
) -> None:
    _record_generic_charge_permission(
        after_disembark=True,
        state=state,
        decisions=decisions,
        context=context,
        use_record=use_record,
        rule_result=rule_result,
        effect_payload=effect_payload,
    )


def _record_generic_charge_permission(
    *,
    after_disembark: bool,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result: RuleExecutionResult,
    effect_payload: dict[str, JsonValue],
) -> None:
    unit_id = _single_target_unit_id(use_record)
    source_effect_kind = _optional_rule_effect_string_parameter(
        effect_payload,
        "source_effect_kind",
    )
    subject = "disembark" if after_disembark else "advance"
    effect = PersistingEffect(
        effect_id=f"{use_record.use_id}:charge-after-{subject}:{unit_id}",
        source_rule_id=_rule_effect_source_id(effect_payload),
        owner_player_id=use_record.player_id,
        target_unit_instance_ids=(unit_id,),
        started_battle_round=use_record.battle_round,
        started_phase=use_record.phase,
        expiration=_expiration_for_rule_effect_payload(
            effect_payload=effect_payload,
            context=context,
            use_record=use_record,
        ),
        effect_payload={
            "effect_kind": CHARGE_AFTER_DISEMBARK
            if after_disembark
            else CHARGE_AFTER_ADVANCE_EFFECT_KIND,
            "source_effect_kind": source_effect_kind,
            "stratagem_id": use_record.stratagem_id,
            "stratagem_use_id": use_record.use_id,
            "generic_rule_execution_result": validate_json_value(rule_result.to_payload()),
            "generic_rule_effect": validate_json_value(effect_payload),
        },
    )
    state.record_persisting_effect(effect)
    decisions.event_log.append(
        f"generic_stratagem_charge_after_{subject}_registered",
        _runtime_effect_event_payload(
            state=state,
            context=context,
            use_record=use_record,
            effect=effect,
        ),
    )


def record_generic_sticky_objective_control_state(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
    rule_result: RuleExecutionResult,
    effect_payload: dict[str, JsonValue],
) -> None:
    if context.active_player_id is None:
        raise GameLifecycleError("Generic sticky objective control requires active player.")
    if (
        _required_rule_effect_string_parameter(effect_payload, "objective_selection")
        != "selected_controlled_objective_marker"
    ):
        raise GameLifecycleError("Generic sticky objective control requires objective selection.")
    objective_id = objective_marker_id_or_none(use_record.effect_selection)
    if objective_id is None:
        raise GameLifecycleError("Generic sticky objective control requires objective selection.")
    from warhammer40k_core.engine.destroyed_unit_objective_evidence import (
        DESTRUCTION_OBJECTIVE_EVIDENCE_KEY,
    )

    target_unit_id = _single_target_unit_id(use_record)
    effect_kind = _required_rule_effect_string_parameter(effect_payload, "sticky_effect_kind")
    source_payload: dict[str, JsonValue] = {}
    trigger = context.trigger_payload
    if isinstance(trigger, dict) and DESTRUCTION_OBJECTIVE_EVIDENCE_KEY in trigger:
        source_payload[DESTRUCTION_OBJECTIVE_EVIDENCE_KEY] = trigger[
            DESTRUCTION_OBJECTIVE_EVIDENCE_KEY
        ]
    elif effect_kind != "secured":
        source_payload["shadow_of_chaos_aura_inches"] = _required_rule_effect_number_parameter(
            effect_payload, "shadow_of_chaos_aura_inches"
        )
    sticky_state = StickyObjectiveControlState(
        state_id=f"{use_record.use_id}:sticky-objective:{objective_id}",
        game_id=state.game_id,
        player_id=use_record.player_id,
        objective_id=objective_id,
        source_rule_id=_rule_effect_source_id(effect_payload),
        source_event_id=use_record.use_id,
        battle_round=use_record.battle_round,
        phase=use_record.phase.value,
        active_player_id=context.active_player_id,
        originating_unit_instance_id=target_unit_id,
        destroyed_unit_instance_id=target_unit_id,
        replay_payload={
            "effect_kind": effect_kind,
            "stratagem_id": use_record.stratagem_id,
            "stratagem_use_id": use_record.use_id,
            "target_unit_instance_id": target_unit_id,
            "objective_id": objective_id,
            **source_payload,
            "generic_rule_execution_result": validate_json_value(rule_result.to_payload()),
            "generic_rule_effect": validate_json_value(effect_payload),
        },
    )
    state.record_sticky_objective_control_state(sticky_state)
    decisions.event_log.append(
        "generic_stratagem_sticky_objective_control_registered",
        {
            "game_id": state.game_id,
            "player_id": use_record.player_id,
            "battle_round": use_record.battle_round,
            "phase": use_record.phase.value,
            "active_player_id": context.active_player_id,
            "stratagem_use": validate_json_value(use_record.to_payload()),
            "sticky_objective_control_state": validate_json_value(sticky_state.to_payload()),
        },
    )


def _single_target_unit_id(use_record: StratagemUseRecord) -> str:
    if type(use_record) is not StratagemUseRecord:
        raise GameLifecycleError("Generic Stratagem source binding requires use record.")
    if len(use_record.targeted_unit_instance_ids) != 1:
        raise GameLifecycleError("Generic Stratagem effect requires one target unit.")
    return use_record.targeted_unit_instance_ids[0]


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


def _expiration_for_rule_effect_payload(
    *,
    effect_payload: dict[str, JsonValue],
    context: StratagemEligibilityContext,
    use_record: StratagemUseRecord,
) -> EffectExpiration:
    duration = effect_payload.get("duration")
    if not isinstance(duration, dict):
        raise GameLifecycleError("Generic persisted Stratagem effect requires duration.")
    kind = duration.get("kind")
    if kind == "permanent":
        return EffectExpiration.end_of_battle()
    if kind != "until_timing_endpoint":
        raise GameLifecycleError("Generic persisted Stratagem effect duration is unsupported.")
    endpoint = _duration_parameter(duration, "endpoint")
    if endpoint == "phase":
        return EffectExpiration.end_phase(
            battle_round=use_record.battle_round,
            phase=use_record.phase,
            player_id=context.active_player_id or use_record.player_id,
        )
    if endpoint == "turn":
        return EffectExpiration.end_turn(
            battle_round=use_record.battle_round,
            player_id=context.active_player_id or use_record.player_id,
        )
    if endpoint == "battle":
        return EffectExpiration.end_of_battle()
    raise GameLifecycleError("Generic persisted Stratagem effect endpoint is unsupported.")


def _duration_parameter(duration_payload: dict[str, JsonValue], key: str) -> str:
    requested_key = _validate_identifier("duration parameter", key)
    parameters = duration_payload.get("parameters")
    if not isinstance(parameters, list):
        raise GameLifecycleError("Generic effect duration parameters must be a list.")
    for parameter in parameters:
        if not isinstance(parameter, dict):
            raise GameLifecycleError("Generic effect duration parameter must be an object.")
        if parameter.get("key") != requested_key:
            continue
        value = parameter.get("value")
        if type(value) is not str:
            raise GameLifecycleError("Generic effect duration parameter must be a string.")
        return _validate_identifier(requested_key, value)
    raise GameLifecycleError("Generic effect duration parameter is missing.")


def _runtime_effect_event_payload(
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


def _required_rule_effect_number_parameter(
    effect_payload: dict[str, JsonValue],
    key: str,
) -> float:
    value = _rule_effect_parameter(effect_payload, key)
    if not isinstance(value, int | float) or type(value) is bool:
        raise GameLifecycleError(f"Generic Stratagem effect parameter {key} must be numeric.")
    return float(value)
