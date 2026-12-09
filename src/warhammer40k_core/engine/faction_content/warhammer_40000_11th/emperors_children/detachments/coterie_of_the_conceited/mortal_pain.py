from __future__ import annotations

from dataclasses import replace
from functools import partial

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.core.modified_dice import ModifiedRollResult, UnmodifiedRollResult
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.battlefield_state import geometry_model_for_placement
from warhammer40k_core.engine.catalog_selected_target_test_modifiers import (
    LEADERSHIP_TEST_ROLL_TYPE,
    selected_target_test_roll_modifiers,
)
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    continue_rule_mortal_wound_application,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.nonattack_modifier_evaluation import evaluate_leadership_modifiers
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_is_battle_shocked,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartRequestContext,
    ShootingPhaseStartResultContext,
)
from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.shooting_terrain_visibility import shooting_terrain_areas_for_state
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate

from .stratagems import DETACHMENT_ID

ENHANCEMENT_ID = "000010014004"
SOURCE_ID = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:"
    f"enhancement:emperors-children:{DETACHMENT_ID}:{ENHANCEMENT_ID}"
)
HOOK_ID = f"{SOURCE_ID}:shooting-start"
TEST_EVENT = "emperors_children_pledge_of_mortal_pain_tested"
MORTAL_SOURCE_KIND = "emperors_children_pledge_of_mortal_pain"


def shooting_start_binding() -> ShootingPhaseStartHookBinding:
    return ShootingPhaseStartHookBinding(
        hook_id=HOOK_ID,
        source_id=SOURCE_ID,
        candidate_handler=_candidates,
        result_handler=_recognize_target_selection,
    )


def mortal_wound_binding() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=f"{SOURCE_ID}:mortal-wounds",
        source_id=SOURCE_ID,
        source_kind=MORTAL_SOURCE_KIND,
        handler=_continue_mortal_wounds,
    )


def _candidates(context: ShootingPhaseStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    player_id = state.active_player_id
    battlefield = state.battlefield_state
    if player_id is None or battlefield is None:
        return ()
    army = state.army_definition_for_player(player_id)
    if army is None or DETACHMENT_ID not in army.detachment_selection.detachment_ids:
        return ()
    assignments = tuple(
        entry for entry in army.enhancement_assignments if entry.enhancement_id == ENHANCEMENT_ID
    )
    if not assignments:
        return ()
    (assignment,) = assignments
    bearer = enhancement_bearer_model(army, assignment=assignment)
    bearer_id = bearer.model_instance_id
    placement = battlefield.model_placement_or_none(bearer_id)
    if not bearer.is_alive or placement is None:
        return ()
    occurrence = f"{HOOK_ID}:round-{state.battle_round}:{bearer_id}"
    if any(
        event.event_type == TEST_EVENT
        and isinstance(event.payload, dict)
        and event.payload.get("occurrence_id") == occurrence
        for event in context.decisions.event_log.records
    ):
        return ()
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.SHOOTING.value,
        "active_player_id": player_id,
        "hook_id": HOOK_ID,
        "source_rule_id": SOURCE_ID,
        "source_model_instance_id": bearer_id,
        "occurrence_id": occurrence,
    }
    participant = SequencingParticipant(
        participant_id=occurrence,
        player_id=player_id,
        source_rule_id=SOURCE_ID,
        requirement=SequencingRequirement.MANDATORY,
        label="Pledge of Mortal Pain",
        payload=payload,
    )
    source_unit = enhancement_bearer_unit(army, assignment=assignment)
    for record in context.decisions.records:
        if record.request.payload == payload and isinstance(record.result.payload, dict):
            target_id = record.result.payload.get("target_unit_instance_id")
            if not isinstance(target_id, str):
                raise GameLifecycleError("Pledge of Mortal Pain requires a selected enemy unit.")
            return (
                TimingRuleCandidate(
                    participant=participant,
                    activate=partial(
                        _resolve_test,
                        context,
                        payload,
                        source_unit.unit_instance_id,
                        bearer_id,
                        target_id,
                    ),
                ),
            )
    scenario = battlefield_scenario_for_state(state=state)
    source_geometry = geometry_model_for_placement(model=bearer, placement=placement)
    terrain_areas = shooting_terrain_areas_for_state(state)
    options = tuple(
        DecisionOption(
            option_id=f"target:{target.unit_instance_id}",
            label=f"Select {target.unit_instance_id}",
            payload={**payload, "target_unit_instance_id": target.unit_instance_id},
        )
        for target in placed_alive_rules_unit_views(state=state)
        if target.owner_player_id != player_id
        and target_in_range_model_ids(
            attacker_models=(source_geometry,),
            target_models=placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=target.unit_instance_id
            ),
            range_inches=12,
        )
        and unit_has_line_of_sight_to_target(
            state=state,
            scenario=scenario,
            ruleset_descriptor=context.ruleset_descriptor,
            observing_unit=source_unit,
            observer_model_instance_id=bearer_id,
            target_unit_id=target.unit_instance_id,
            terrain_features=battlefield.terrain_features,
            terrain_areas=terrain_areas,
            placed_alive_models_only=True,
        )
    )
    if not options:
        return ()
    template = DecisionRequest(
        request_id="timing-request-template",
        decision_type=SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload=payload,
        options=options,
    )
    return (
        TimingRuleCandidate(
            participant=participant,
            activate=lambda: replace(template, request_id=context.issue_request_id()),
            request_template=template,
        ),
    )


def _recognize_target_selection(context: ShootingPhaseStartResultContext) -> bool:
    payload = context.request.payload
    return isinstance(payload, dict) and payload.get("hook_id") == HOOK_ID


def _resolve_test(
    context: ShootingPhaseStartRequestContext,
    payload: dict[str, JsonValue],
    source_unit_id: str,
    bearer_id: str,
    target_id: str,
) -> LifecycleStatus | None:
    state = context.state
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    occurrence = str(payload["occurrence_id"])
    modifiers = selected_target_test_roll_modifiers(
        state=state, unit_instance_id=target_id, roll_type=LEADERSHIP_TEST_ROLL_TYPE
    )
    if rules_unit_is_battle_shocked(state=state, unit_instance_id=target_id):
        modifiers = (
            *modifiers,
            RollModifier(modifier_id=f"{occurrence}:battle-shock", source_id=SOURCE_ID, operand=-2),
        )
    source_context = {
        **payload,
        "continuation": "phase",
        "source_kind": MORTAL_SOURCE_KIND,
        "target_unit_instance_id": target_id,
    }
    evaluation = evaluate_leadership_modifiers(
        state=state,
        decisions=context.decisions,
        unit_instance_id=target_id,
        occurrence_id=occurrence,
        ability_index=context.runtime_modifier_registry.modifier_permission_index(
            target.owner_player_id
        ),
        runtime_modifier_registry=context.runtime_modifier_registry,
        roll_modifiers=modifiers,
        source_context=source_context,
    )
    if evaluation.pending_status is not None:
        return evaluation.pending_status
    manager = DiceRollManager(state.private_rng_seed, event_log=context.decisions.event_log)
    roll = manager.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=2, sides=6),
            reason=f"Pledge of Mortal Pain Leadership test for {target_id}",
            roll_type="emperors_children.pledge_of_mortal_pain_leadership",
            actor_id=target.owner_player_id,
        )
    )
    result = ModifiedRollResult.from_unmodified(
        UnmodifiedRollResult.from_state(roll), modifiers=evaluation.roll_modifiers
    )
    passed = result.final_value >= evaluation.leadership_target
    context.decisions.event_log.append(
        TEST_EVENT,
        {
            **source_context,
            "leadership_target": evaluation.leadership_target,
            "roll": validate_json_value(result.to_payload()),
            "passed": passed,
        },
    )
    if passed:
        return None
    source = rules_unit_view_by_id(state=state, unit_instance_id=source_unit_id)
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{occurrence}:mortal-wounds",
        source_rule_id=SOURCE_ID,
        source_context=source_context,
        target_unit_instance_id=target_id,
        defender_player_id=target.owner_player_id,
        mortal_wounds=3,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=source.owner_player_id,
            source_rules_unit_instance_id=source.unit_instance_id,
            source_model_instance_id=bearer_id,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
            source_step=MORTAL_SOURCE_KIND,
        ),
    )
    routed = continue_rule_mortal_wound_application(
        state=state,
        decisions=context.decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=manager,
    )
    return _waiting_status(state, context.decisions, routed)


def _continue_mortal_wounds(
    context: MortalWoundFeelNoPainContinuationContext,
) -> LifecycleStatus | None:
    routed = resolve_rule_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _waiting_status(context.state, context.decisions, routed)


def _waiting_status(
    state: GameState,
    decisions: DecisionController,
    routed: MortalWoundRoutingResult,
) -> LifecycleStatus | None:
    if routed.request is None:
        return None
    queue_rule_mortal_wound_request(decisions, routed.request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage,
        decision_request=routed.request,
        payload={"phase": BattlePhase.SHOOTING.value, "source_rule_id": SOURCE_ID},
    )
