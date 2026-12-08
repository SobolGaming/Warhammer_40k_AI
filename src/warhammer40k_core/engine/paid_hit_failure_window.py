"""Resolve a timed Hit-failure effect from its physical die and optional paid reroll."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollSpec,
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.hit_failure_faces import EXACT_HIT_FAILURE_STATUS
from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state
from warhammer40k_core.engine.paid_rerolls import (
    PaidReroll,
    apply_paid_reroll,
    build_paid_reroll_request,
    validate_pending_paid_reroll,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
)
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleIR, RuleIRPayload, RuleParameter

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems import StratagemUseRecord

PAID_HIT_FAILURE_RESOURCE_KEY = "paid_hit_failure_resource"
PAID_HIT_FAILURE_FACE_PARAMETER = "paid_roll_final_face"
_REQUEST_PREFIX = "paid-hit-failure:"
_ROLL_TYPE = "stratagem.exact_hit_failure"


def is_paid_hit_failure_request(request: DecisionRequest) -> bool:
    return request.request_id.startswith(_REQUEST_PREFIX)


def begin_paid_hit_failure(
    *, state: GameState, decisions: DecisionController, use: StratagemUseRecord
) -> None:
    """Run after the source Stratagem has spent its Command Points."""
    validate_paid_hit_failure_source(state=state, decisions=decisions, use=use)
    roll = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
        _roll_spec(use)
    )
    offer = _offer(use, roll)
    request = build_paid_reroll_request(state=state, decisions=decisions, offer=offer)
    if request is None:
        _finish(state, decisions, use, roll)
    else:
        decisions.request_decision(request)


def validate_pending_paid_hit_failure(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> None:
    _, offer = _authority(state, decisions, request)
    validate_pending_paid_reroll(state=state, decisions=decisions, offer=offer, result=result)


def apply_paid_hit_failure(
    *, state: GameState, decisions: DecisionController, record: DecisionRecord
) -> None:
    use, offer = _authority(state, decisions, record.request)
    roll = apply_paid_reroll(state=state, decisions=decisions, offer=offer, record=record)
    _finish(state, decisions, use, roll)


def validate_paid_hit_failure_source(
    *, state: GameState, decisions: DecisionController, use: StratagemUseRecord
) -> None:
    sequence = active_attack_sequence_for_state(state)
    if (
        sequence is None
        or sequence.source_phase is not use.phase
        or state.current_battle_phase is not use.phase
        or use.battle_round != state.battle_round
        or use.active_player_id != state.active_player_id
        or use.player_id == sequence.attacker_player_id
        or len(use.targeted_unit_instance_ids) != 1
        or use.targeted_unit_instance_ids[0]
        not in {pool.target_unit_instance_id for pool in sequence.attack_pools}
    ):
        raise GameLifecycleError("Paid Hit failure has no live opposing attack on its target.")
    origins = (
        event.payload
        for event in decisions.event_log.records
        if event.event_type == "unit_selected_as_target_stratagem_window_opened"
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == use.request_id
        and event.payload.get("attack_sequence_id") == sequence.sequence_id
    )
    contexts = tuple(payload.get("stratagem_context") for payload in origins)
    if (
        len(contexts) != 1
        or not isinstance(contexts[0], dict)
        or (contexts[0].get("timing_window_id") != use.timing_window_id)
    ):
        raise GameLifecycleError(
            "Paid Hit failure no longer matches the original attack declaration."
        )
    _rule_for_final_face(use, 1)


def _authority(
    state: GameState, decisions: DecisionController, request: DecisionRequest
) -> tuple[StratagemUseRecord, PaidReroll]:
    payload = request.payload
    roll_id = payload.get("roll_id") if isinstance(payload, dict) else None
    if not isinstance(roll_id, str):
        raise GameLifecycleError("Paid Hit failure has no physical roll identity.")
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    candidates = tuple(
        use
        for use in state.stratagem_use_records
        if use.effects_resolved
        and request.request_id.startswith(f"{_REQUEST_PREFIX}{use.use_id}:")
        and roll.original_result.spec == _roll_spec(use)
    )
    if len(candidates) != 1:
        raise GameLifecycleError("Paid Hit failure has no unique recorded Stratagem use.")
    use = candidates[0]
    if (
        sum(
            event.event_type == "stratagem_used"
            and event.payload == validate_json_value(use.to_payload())
            for event in decisions.event_log.records
        )
        != 1
    ):
        raise GameLifecycleError("Paid Hit failure lacks its original Stratagem use.")
    validate_paid_hit_failure_source(state=state, decisions=decisions, use=use)
    return use, _offer(use, roll)


def _roll_spec(use: StratagemUseRecord) -> DiceRollSpec:
    return DiceRollSpec(
        expression=DiceExpression(quantity=1, sides=6),
        reason=f"Resolve final missed Hit face for {use.use_id}",
        roll_type=_ROLL_TYPE,
        actor_id=use.player_id,
    )


def _offer(use: StratagemUseRecord, roll: DiceRollState) -> PaidReroll:
    effect_payload = use.effect_payload
    resource = (
        effect_payload.get(PAID_HIT_FAILURE_RESOURCE_KEY)
        if isinstance(effect_payload, dict)
        else None
    )
    if not isinstance(resource, str):
        raise GameLifecycleError("Paid Hit failure requires a source-backed resource.")
    return PaidReroll(
        permission=RerollPermission(
            source_id=use.source_id,
            timing_window=f"{_REQUEST_PREFIX}{use.use_id}",
            owning_player_id=use.player_id,
            eligible_roll_type=_ROLL_TYPE,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        roll_id=roll.original_result.roll_id,
        resource_kind=resource,
    )


def _rule_for_final_face(use: StratagemUseRecord, face: int) -> RuleIR:
    payload = use.effect_payload
    template = payload.get("rule_ir") if isinstance(payload, dict) else None
    if not isinstance(template, dict):
        raise GameLifecycleError("Paid Hit failure lacks its source RuleIR.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, template))
    effects = tuple((clause, effect) for clause in rule.clauses for effect in clause.effects)
    if len(effects) != 1 or rule.source_id != use.source_id:
        raise GameLifecycleError("Paid Hit failure source RuleIR drifted.")
    clause, effect = effects[0]
    params = {parameter.key: parameter.value for parameter in effect.parameters}
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS or params != {
        "status": EXACT_HIT_FAILURE_STATUS,
        "attack_role": "target",
        "roll_type": "hit",
        "source_phase": use.phase.value,
        "face": PAID_HIT_FAILURE_FACE_PARAMETER,
    }:
        raise GameLifecycleError("Paid Hit failure source parameters drifted.")
    resolved = replace(
        effect,
        parameters=tuple(
            RuleParameter("face", face) if parameter.key == "face" else parameter
            for parameter in effect.parameters
        ),
    )
    return replace(
        rule,
        clauses=tuple(
            replace(clause, effects=(resolved,)) if row == clause else row for row in rule.clauses
        ),
    )


def _finish(
    state: GameState, decisions: DecisionController, use: StratagemUseRecord, roll: DiceRollState
) -> None:
    rule = _rule_for_final_face(use, roll.current_values[0])
    execution = execute_rule_ir(
        rule_ir=rule,
        context=RuleExecutionContext(
            game_id=state.game_id,
            player_id=use.player_id,
            battle_round=state.battle_round,
            phase=use.phase,
            active_player_id=state.active_player_id,
            target_unit_instance_ids=use.targeted_unit_instance_ids,
            state=state,
            event_log=decisions.event_log,
        ),
    )
    if execution.status is not RuleExecutionStatus.APPLIED:
        raise GameLifecycleError("Paid Hit failure RuleIR could not be applied.")
