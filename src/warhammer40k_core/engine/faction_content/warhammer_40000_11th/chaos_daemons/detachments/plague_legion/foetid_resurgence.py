"""The Plague Legion repairs a Monster or returns destroyed non-Character models."""

from dataclasses import replace

from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.healing_geometry import (
    healing_opposing_player_id,
    healing_phase_start_model_ids,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.FOETID_RESURGENCE_SOURCE_ID
_HANDLER_ID = f"{_SOURCE_ID}:restoration"


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.PLAGUE_LEGION
        and row.definition.stratagem_id == source.FOETID_RESURGENCE_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.name != "FOETID RESURGENCE"
        or definition.timing.phase is not BattlePhase.COMMAND
        or definition.command_point_cost != 2
    ):
        raise GameLifecycleError("Foetid Resurgence source identity drifted.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
                required_keywords=("NURGLE",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            handler_id=_HANDLER_ID,
            effect_payload={"requires_own_turn": True},
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply, validator=_validate)


def _target(context: StratagemHandlerContext) -> RulesUnitView:
    if len(context.use_record.targeted_unit_instance_ids) != 1:
        raise GameLifecycleError("Foetid Resurgence requires one target.")
    (target_id,) = context.use_record.targeted_unit_instance_ids
    state = context.state
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    if (
        target.owner_player_id != context.use_record.player_id
        or "NURGLE" not in target.keywords
        or source.LEGIONES_DAEMONICA not in target.faction_keywords
        or not placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=target_id)
    ):
        raise GameLifecycleError(
            "Foetid Resurgence requires a friendly Nurgle unit on the battlefield."
        )
    return target


def _validate(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    try:
        _target(context)
    except GameLifecycleError as exc:
        return StratagemHandlerExecutionResult.invalid(handler_id=_HANDLER_ID, reason=str(exc))
    return StratagemHandlerExecutionResult.applied(handler_id=_HANDLER_ID)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    target = _target(context)
    state = context.state
    use = context.use_record
    monster = "MONSTER" in target.keywords
    roll: JsonValue = None
    amount = 1
    if monster or "BATTLELINE" in target.keywords:
        outcome = DiceRollManager(
            state.private_rng_seed, event_log=context.decisions.event_log
        ).roll_d3(
            reason="Foetid Resurgence",
            roll_type="foetid_resurgence_d3",
            actor_id=target.unit_instance_id,
        )
        roll = validate_json_value(outcome.to_payload())
        amount = outcome.value + int(monster)
    scope: dict[str, JsonValue]
    if monster:
        scope = {"single_model_heal": True, "heal_wounded_models_only": True}
    else:
        scope = {
            "revive_destroyed_models_only": True,
            "revive_model_full_health": True,
            "allow_revival_finish": True,
            "eligible_revival_model_ids": validate_json_value(
                sorted(
                    model.model_instance_id
                    for model in target.own_models
                    if not model.is_alive and "CHARACTER" not in model.keywords
                )
            ),
        }
    effect = HealingEffect(
        effect_id=f"{use.use_id}:foetid-resurgence",
        target_unit_instance_id=target.unit_instance_id,
        amount=amount,
        opposing_player_id=healing_opposing_player_id(state=state, player_id=use.player_id),
        selection_actor_player_id=use.player_id,
        source_rule_id=_SOURCE_ID,
        phase_start_model_ids=()
        if monster
        else healing_phase_start_model_ids(
            state=state, decisions=context.decisions, rules_unit=target
        ),
        source_context={
            "source_kind": "foetid_resurgence",
            "stratagem_use": validate_json_value(use.to_payload()),
            "d3_result": roll,
            **scope,
        },
    )
    updated, pending = resolve_healing_until_blocked(
        state=state,
        decisions=context.decisions,
        ruleset_descriptor=context.ruleset_descriptor,
        effect=effect,
    )
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID,
        replay_payload={
            "healing_effect": validate_json_value(updated.to_payload()),
            "pending_request_id": None if pending is None else pending.request_id,
        },
    )
