"""Resolve the Sorcerer's Gift on the model's last attack, against its Psychic hits."""

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.core.modified_dice import ModifiedRollResult, UnmodifiedRollResult
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    SELECT_FIGHT_COMPLETION_OPTION_DECISION_TYPE,
    SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
    AttackSequenceCompletedContext,
    AttackSequenceCompletedHookBinding,
    successful_hit_target_unit_ids_for_sequence,
)
from warhammer40k_core.engine.battlefield_presence import (
    rules_unit_has_present_model,
)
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
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import validate_json_value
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
from warhammer40k_core.engine.rules_units import (
    current_rules_unit_views_for_identity,
    rules_unit_is_battle_shocked,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_thralls_2026_12 as thralls,
)

_ABILITY = thralls.SORCERER_ID + ":gift-of-chaos"
_HOOK = _ABILITY + ":completed"
SOURCE_ID = "40k-app:v1008:chaos-space-marines:sorcerer"
MORTAL_SOURCE_KIND = "shadow_legion_gift_of_chaos"
TEST_EVENT = MORTAL_SOURCE_KIND + "_tested"


def binding() -> AttackSequenceCompletedHookBinding:
    return AttackSequenceCompletedHookBinding(
        hook_id=_HOOK,
        source_id=SOURCE_ID,
        handler=lambda _context: None,
        candidate_handler=_candidates,
        supports_model_completion=True,
        result_handler=_resolve_test,
    )


def continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=_HOOK + ":damage",
        source_id=SOURCE_ID,
        source_kind=MORTAL_SOURCE_KIND,
        handler=_continue_mortal_wounds,
    )


def _candidates(context: AttackSequenceCompletedContext) -> tuple[TimingRuleCandidate, ...]:
    from .rule import army_uses_shadow_legion

    state = context.state
    sequence = context.attack_sequence
    event_id = context.attack_sequence_completed_event_id
    phase = context.source_phase
    # The selected model must have attacked. Other Sorcerers and bodyguard
    # weapons cannot supply a hit for the bearer.
    if (
        phase not in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
        or state.current_battle_phase is not phase
    ):
        return ()
    if phase is BattlePhase.SHOOTING and state.out_of_phase_shooting_state is not None:
        return ()
    if not any(
        pool.wargear_id.startswith(thralls.SORCERER_ID + ":") for pool in sequence.attack_pools
    ):
        return ()
    player = sequence.attacker_player_id
    if not army_uses_shadow_legion(state=state, player_id=player):
        return ()
    sheet, gear, _, _ = thralls.component()
    (ability,) = (
        a for a in sheet.abilities if a.ability_id == _ABILITY and a.source_id == SOURCE_ID
    )
    profiles = tuple(
        profile.profile_id
        for w in gear
        for profile in w.weapon_profiles
        if "Psychic" in profile.keywords
    )
    completed = context.completed_model_instance_ids
    attacks = {
        p.attacker_model_instance_id
        for p in sequence.attack_pools
        if p.weapon_profile_id in profiles
        and (completed is None or p.attacker_model_instance_id in completed)
    }
    if not attacks:
        return ()
    offers: list[TimingRuleCandidate] = []
    for view in current_rules_unit_views_for_identity(
        state=state, unit_instance_id=sequence.attacking_unit_instance_id
    ):
        if view.owner_player_id != player:
            continue
        for part in view.rules_present_components:
            unit = part.unit
            if unit.datasheet_id != sheet.datasheet_id or ability not in unit.datasheet_abilities:
                continue
            active = active_ability_model_ids_for_unit(state=state, unit=unit)
            for model in unit.alive_own_models():
                bearer = model.model_instance_id
                if bearer not in active or bearer not in attacks:
                    continue
                occurrence = f"{_HOOK}:{sequence.sequence_id}:{bearer}"
                if any(
                    e.event_type == TEST_EVENT
                    and isinstance(e.payload, dict)
                    and e.payload.get("occurrence_id") == occurrence
                    for e in context.decisions.event_log.records
                ):
                    continue
                hits = successful_hit_target_unit_ids_for_sequence(
                    decisions=context.decisions,
                    sequence=sequence,
                    attacker_model_instance_id=bearer,
                    weapon_profile_ids=profiles,
                )
                targets = sorted(
                    {
                        v.unit_instance_id
                        for hit in hits
                        for v in current_rules_unit_views_for_identity(
                            state=state, unit_instance_id=hit
                        )
                        if v.owner_player_id != player
                        and rules_unit_has_present_model(state=state, rules_unit=v)
                    }
                )
                if not targets:
                    continue
                request = DecisionRequest(
                    request_id=f"template:{_HOOK}",
                    decision_type=SELECT_FIGHT_COMPLETION_OPTION_DECISION_TYPE
                    if phase is BattlePhase.FIGHT
                    else SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
                    actor_id=player,
                    payload={
                        "hook_id": _HOOK,
                        "ability_id": _ABILITY,
                        "attack_sequence_completed_event_id": event_id,
                        "source_rule_id": SOURCE_ID,
                        "source_unit_instance_id": view.unit_instance_id,
                        "source_model_instance_id": bearer,
                        "occurrence_id": occurrence,
                        "phase": phase.value,
                    },
                    options=tuple(DecisionOption(t, "Gift of Chaos - " + t) for t in targets),
                )
                offers.append(
                    timing_candidate_for_request(
                        template=request,
                        participant_id=occurrence,
                        source_rule_id=SOURCE_ID,
                        requirement=SequencingRequirement.MANDATORY,
                        next_request_id=state.next_decision_request_id,
                    )
                )
    return tuple(offers)


def _resolve_test(
    context: AttackSequenceCompletedContext, choice: DecisionResult
) -> LifecycleStatus | None:
    payload = context.decisions.record_for_result(choice).request.payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Gift of Chaos requires a selected target.")
    source_unit_id = payload["source_unit_instance_id"]
    bearer_id = payload["source_model_instance_id"]
    target_id = choice.selected_option_id
    if not isinstance(source_unit_id, str) or not isinstance(bearer_id, str):
        raise GameLifecycleError("Missing Gift of Chaos source.")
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
            reason=f"Gift of Chaos Leadership test for {target_id}",
            roll_type="shadow_legion.gift_of_chaos.leadership",
            actor_id=target.owner_player_id,
        )
    )
    result = ModifiedRollResult.from_unmodified(
        UnmodifiedRollResult.from_state(roll), modifiers=evaluation.roll_modifiers
    )
    passed = result.final_value >= evaluation.leadership_target
    damage = (
        0
        if passed
        else manager.roll_d3(
            reason="Gift of Chaos mortal wounds",
            roll_type=MORTAL_SOURCE_KIND + "_d3",
            actor_id=choice.actor_id,
        ).value
    )
    context.decisions.event_log.append(
        TEST_EVENT,
        {
            **source_context,
            "leadership_target": evaluation.leadership_target,
            "roll": validate_json_value(result.to_payload()),
            "passed": passed,
            "mortal_wounds": damage,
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
        mortal_wounds=damage,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=source.owner_player_id,
            source_rules_unit_instance_id=source.unit_instance_id,
            source_model_instance_id=bearer_id,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=context.source_phase,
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
        payload={"source_rule_id": SOURCE_ID},
    )
