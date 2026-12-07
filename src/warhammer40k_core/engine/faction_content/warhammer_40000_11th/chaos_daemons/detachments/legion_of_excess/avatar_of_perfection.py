"""Capture the isolated bearer and grant its printed options for the phase."""

from warhammer40k_core.engine.effects import EffectExpiration, generic_rule_persisting_effect
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    generic_rule_effect_payload,
)
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_event_candidates import runtime_event_candidate
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.AVATAR_OF_PERFECTION_SOURCE_ID
_HOOK_ID = f"{_SOURCE_ID}:start-phase"
SUBSCRIPTION = RuntimeContentEventSubscription(
    subscription_id=_HOOK_ID,
    source_rule_id=_SOURCE_ID,
    trigger_kind=TimingTriggerKind.START_PHASE,
    handler_id=_HOOK_ID,
)


def binding() -> RuntimeContentEventHandlerBinding:
    return RuntimeContentEventHandlerBinding(
        handler_id=_HOOK_ID,
        handler=_grant,
        candidate_handler=_candidates,
    )


def _isolated_bearer(context: RuntimeContentEventContext) -> tuple[str, str] | None:
    state = context.state
    army = state.army_definition_for_player(context.event.player_id)
    if (
        army is None
        or state.battlefield_state is None
        or source.LEGION_OF_EXCESS not in army.detachment_selection.detachment_ids
    ):
        return None
    assignment = next(
        (
            row
            for row in army.enhancement_assignments
            if row.enhancement_id == source.AVATAR_OF_PERFECTION_ENHANCEMENT_ID
        ),
        None,
    )
    if assignment is None:
        return None
    model = enhancement_bearer_model(army, assignment=assignment)
    if (
        not model.is_alive
        or not {"SLAANESH", "MONSTER"}.issubset(model.keywords)
        or source.LEGIONES_DAEMONICA not in model.faction_keywords
    ):
        return None
    unit = enhancement_bearer_unit(army, assignment=assignment)
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id)
    unit_id = view.unit_instance_id
    geometry_models = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=unit_id
    )
    bearer = next((row for row in geometry_models if row.model_id == model.model_instance_id), None)
    if bearer is None:
        return None
    if any(
        shapely_backend.base_footprint_distance(bearer.base, bearer.pose, member.base, member.pose)
        <= source.AVATAR_OF_PERFECTION_ISOLATION_RANGE
        for friendly in placed_alive_rules_unit_views(state=state)
        if friendly.owner_player_id == view.owner_player_id and friendly.unit_instance_id != unit_id
        for member in placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=friendly.unit_instance_id
        )
    ):
        return None
    return unit_id, model.model_instance_id


def _candidates(context: RuntimeContentEventContext) -> tuple[TimingRuleCandidate, ...]:
    bearer = _isolated_bearer(context)
    if bearer is None:
        return ()
    unit_id, model_id = bearer
    candidate = runtime_event_candidate(
        context,
        SUBSCRIPTION,
        occurrence_id=model_id,
        requirement=SequencingRequirement.MANDATORY,
        handler=_grant,
        source_payload={"unit_instance_id": unit_id, "model_instance_id": model_id},
    )
    return () if candidate is None else (candidate,)


def _grant(context: RuntimeContentEventContext) -> RuntimeContentEventResult:
    state, event = context.state, context.event
    bearer = _isolated_bearer(context)
    phase, active = state.current_battle_phase, state.active_player_id
    if (
        bearer is None
        or phase is None
        or active is None
        or event.trigger_kind is not TimingTriggerKind.START_PHASE
        or event.game_id != state.game_id
        or event.battle_round != state.battle_round
        or event.phase is not phase
        or event.active_player_id != active
    ):
        raise GameLifecycleError("Avatar of Perfection requires its phase-start bearer.")
    unit_id, model_id = bearer
    execution = RuleExecutionContext(
        game_id=state.game_id,
        player_id=event.player_id,
        battle_round=state.battle_round,
        phase=phase,
        active_player_id=active,
        timing_window_id=event.event_id,
        source_unit_instance_id=unit_id,
        source_model_instance_id=model_id,
        target_unit_instance_ids=(unit_id,),
    )
    rule = source.avatar_of_perfection_rule_ir()
    effects: list[JsonValue] = []
    for clause in rule.clauses:
        for index, effect in enumerate(clause.effects):
            grant = generic_rule_persisting_effect(
                effect_id=f"{event.event_id}:{model_id}:{clause.clause_id}:{index}",
                source_rule_id=_SOURCE_ID,
                owner_player_id=event.player_id,
                target_unit_instance_ids=(unit_id,),
                started_battle_round=event.battle_round,
                started_phase=phase,
                expiration=EffectExpiration.end_phase(
                    battle_round=event.battle_round,
                    phase=phase,
                    player_id=active,
                ),
                effect_payload=generic_rule_effect_payload(
                    rule_ir=rule,
                    clause=clause,
                    effect=effect,
                    context=execution,
                    target_unit_instance_ids=(unit_id,),
                    effect_index=index,
                ),
            )
            state.record_persisting_effect(grant)
            effects.append(validate_json_value(grant.to_payload()))
    return RuntimeContentEventResult.applied(SUBSCRIPTION, replay_payload={"effects": effects})
