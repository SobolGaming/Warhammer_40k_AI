from __future__ import annotations

from collections.abc import Callable
from copy import copy
from dataclasses import replace
from enum import StrEnum
from typing import Final, cast

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.core.dice import D3RollResult, DiceExpression, DiceRollSpec
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_shock_historical_authority import (
    HistoricalBattleShockAuthorityContext,
)
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockHookBinding,
    BattleShockModifierApplicationAuthorityContext,
    BattleShockModifierApplicationValidator,
    BattleShockModifierContext,
    BattleShockModifierHandler,
    BattleShockOutcomeContext,
    BattleShockOutcomeHandler,
    BattleShockPendingOutcomeAuthority,
    BattleShockPendingOutcomeAuthorityContext,
    BattleShockPendingOutcomeAuthorityValidator,
    HistoricalBattleShockContribution,
    battle_shock_modifier_applications_from_modifiers,
)
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplication,
    MortalWoundApplicationProgress,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import canonical_keyword as _canonical_keyword
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    battle_shock_territory_authority,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    datasheets as chaos_daemons_datasheets,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.healing_geometry import healing_phase_start_model_ids
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    resolve_mortal_wound_decision,
)
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlRecord,
    ObjectiveControlStatus,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.rule_aura_resolution import aura_affected_unit_ids
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionResult,
    RuleExecutionStatus,
    default_rule_execution_registry,
    execute_rule_ir,
)
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit,
    present_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.sticky_objective_control import (
    StickyObjectiveControlState,
    apply_sticky_objective_control,
)
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model as GeometryModel
from warhammer40k_core.rules.rule_ir import (
    RuleEffectKind,
    RuleEffectSpec,
    RuleEffectSpecPayload,
    RuleIR,
    RuleIRError,
    RuleIRPayload,
    RuleTargetKind,
    parameter_payload,
)

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:army_rule:scaffold"
HOOK_ID = "warhammer_40000_11th:chaos_daemons:army_rule:shadow_of_chaos"
SOURCE_RULE_ID = "phase17f:phase17e:chaos-daemons:army-rule"
JULY_HOOK_ID = "warhammer_40000_11th:chaos_daemons:army_rule:shadow_of_chaos:july_2026"
JULY_SOURCE_RULE_ID = (
    "gw-11e-faction-packs-2026-07:phase17f:army-rule:chaos-daemons:daemonic-manifestation"
)
DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND = "chaos_daemons_daemonic_terror"
DAEMONIC_TERROR_MORTAL_WOUND_HOOK_ID = (
    "warhammer_40000_11th:chaos_daemons:army_rule:daemonic-terror:mortal-wounds"
)
CHAOS_DAEMONS_FACTION_ID = "chaos-daemons"
LEGIONES_DAEMONICA = "LEGIONES DAEMONICA"
CORRUPTED_REALSPACE_STICKY_EFFECT_KIND = "chaos_daemons_corrupted_realspace_objective"
CORRUPTED_REALSPACE_SHADOW_AURA_INCHES = 6.0
GREATER_DAEMON_SHADOW_AURA_KEYWORDS_BY_ABILITY_ID = (
    (chaos_daemons_datasheets.BLOODTHIRSTER_GREATER_DAEMON_ABILITY_ID, "KHORNE"),
    (chaos_daemons_datasheets.SKARBRAND_GREATER_DAEMON_ABILITY_ID, "KHORNE"),
    (chaos_daemons_datasheets.LORD_OF_CHANGE_GREATER_DAEMON_ABILITY_ID, "TZEENTCH"),
    (chaos_daemons_datasheets.KAIROS_GREATER_DAEMON_ABILITY_ID, "TZEENTCH"),
    (chaos_daemons_datasheets.GREAT_UNCLEAN_ONE_GREATER_DAEMON_ABILITY_ID, "NURGLE"),
    (chaos_daemons_datasheets.ROTIGUS_GREATER_DAEMON_ABILITY_ID, "NURGLE"),
    (chaos_daemons_datasheets.KEEPER_GREATER_DAEMON_ABILITY_ID, "SLAANESH"),
    (chaos_daemons_datasheets.SHALAXI_GREATER_DAEMON_ABILITY_ID, "SLAANESH"),
)


class ShadowRegion(StrEnum):
    OWN_DEPLOYMENT_ZONE = "own_deployment_zone"
    NO_MANS_LAND = "no_mans_land"
    OPPONENT_DEPLOYMENT_ZONE = "opponent_deployment_zone"


def runtime_contribution() -> RuntimeContentContribution:
    return _runtime_contribution(
        contribution_id=CONTRIBUTION_ID,
        hook_id=HOOK_ID,
        source_rule_id=SOURCE_RULE_ID,
        modifier_handler=battle_shock_modifiers,
        modifier_application_validator=validate_battle_shock_modifier_application,
        outcome_handler=resolve_battle_shock_outcome,
        pending_outcome_authority_validator=(validate_daemonic_terror_pending_outcome),
        historical_handler=historical_battle_shock_contribution,
    )


def staged_july_runtime_contribution() -> RuntimeContentContribution:
    return _runtime_contribution(
        contribution_id=("warhammer_40000_11th:chaos_daemons:army_rule:july_2026_candidate"),
        hook_id=JULY_HOOK_ID,
        source_rule_id=JULY_SOURCE_RULE_ID,
        modifier_handler=july_battle_shock_modifiers,
        modifier_application_validator=validate_july_battle_shock_modifier_application,
        outcome_handler=resolve_july_battle_shock_outcome,
        pending_outcome_authority_validator=(validate_july_pending_outcome),
        historical_handler=historical_july_battle_shock_contribution,
    )


def _runtime_contribution(
    *,
    contribution_id: str,
    hook_id: str,
    source_rule_id: str,
    modifier_handler: BattleShockModifierHandler,
    modifier_application_validator: BattleShockModifierApplicationValidator,
    outcome_handler: BattleShockOutcomeHandler,
    historical_handler: Callable[
        [HistoricalBattleShockAuthorityContext], HistoricalBattleShockContribution
    ],
    pending_outcome_authority_validator: BattleShockPendingOutcomeAuthorityValidator,
) -> RuntimeContentContribution:
    from functools import partial

    from .outcome_sequencing import candidates

    return RuntimeContentContribution(
        contribution_id=contribution_id,
        battle_shock_hook_bindings=(
            BattleShockHookBinding(
                hook_id=hook_id,
                source_id=source_rule_id,
                modifier_handler=modifier_handler,
                modifier_application_validator=modifier_application_validator,
                outcome_handler=outcome_handler,
                outcome_candidate_handler=partial(
                    candidates,
                    hook_id=hook_id,
                    source_rule_id=source_rule_id,
                    battleline_revival_enabled=source_rule_id == JULY_SOURCE_RULE_ID,
                ),
                pending_outcome_authority_validator=pending_outcome_authority_validator,
                historical_contribution_handler=historical_handler,
            ),
        ),
        mortal_wound_feel_no_pain_hook_bindings=(
            MortalWoundFeelNoPainContinuationHookBinding(
                hook_id=DAEMONIC_TERROR_MORTAL_WOUND_HOOK_ID,
                source_id=source_rule_id,
                source_kind=DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND,
                handler=apply_daemonic_terror_mortal_wound_decision,
            ),
        ),
    )


def validate_july_daemonic_manifestation_pending_outcome(
    context: BattleShockPendingOutcomeAuthorityContext,
) -> BattleShockPendingOutcomeAuthority | None:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        battle_shock_outcome_authority,
    )

    return battle_shock_outcome_authority.validate_july_daemonic_manifestation_pending_outcome(
        context,
        hook_id=JULY_HOOK_ID,
        source_rule_id=JULY_SOURCE_RULE_ID,
    )


def validate_daemonic_terror_pending_outcome(
    context: BattleShockPendingOutcomeAuthorityContext,
) -> BattleShockPendingOutcomeAuthority | None:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        battle_shock_outcome_authority,
    )

    return battle_shock_outcome_authority.validate_daemonic_terror_pending_outcome(
        context,
        source_rule_id=SOURCE_RULE_ID,
    ) or battle_shock_outcome_authority.validate_july_daemonic_manifestation_pending_outcome(
        context,
        hook_id=HOOK_ID,
        source_rule_id=SOURCE_RULE_ID,
    )


def validate_july_pending_outcome(
    context: BattleShockPendingOutcomeAuthorityContext,
) -> BattleShockPendingOutcomeAuthority | None:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        battle_shock_outcome_authority,
    )

    terror = battle_shock_outcome_authority.validate_daemonic_terror_pending_outcome(
        context,
        source_rule_id=JULY_SOURCE_RULE_ID,
    )
    manifestation = (
        battle_shock_outcome_authority.validate_july_daemonic_manifestation_pending_outcome(
            context,
            hook_id=JULY_HOOK_ID,
            source_rule_id=JULY_SOURCE_RULE_ID,
        )
    )
    if terror is not None and manifestation is not None:
        raise GameLifecycleError("Chaos Daemons pending outcome authority is ambiguous.")
    return terror or manifestation


# Capture the native callable identities separately from hook registration.
NATIVE_PENDING_OUTCOME_VALIDATORS: Final = (
    validate_daemonic_terror_pending_outcome,
    validate_july_pending_outcome,
)


def battle_shock_modifiers(
    context: BattleShockModifierContext,
) -> tuple[RollModifier, ...]:
    return _battle_shock_modifiers(
        context,
        hook_id=HOOK_ID,
        source_rule_id=SOURCE_RULE_ID,
    )


def july_battle_shock_modifiers(
    context: BattleShockModifierContext,
) -> tuple[RollModifier, ...]:
    return _battle_shock_modifiers(
        context,
        hook_id=JULY_HOOK_ID,
        source_rule_id=JULY_SOURCE_RULE_ID,
    )


def historical_battle_shock_contribution(
    context: HistoricalBattleShockAuthorityContext,
) -> HistoricalBattleShockContribution:
    return _historical_battle_shock_contribution(
        context,
        hook_id=HOOK_ID,
        source_rule_id=SOURCE_RULE_ID,
    )


def historical_july_battle_shock_contribution(
    context: HistoricalBattleShockAuthorityContext,
) -> HistoricalBattleShockContribution:
    return _historical_battle_shock_contribution(
        context,
        hook_id=JULY_HOOK_ID,
        source_rule_id=JULY_SOURCE_RULE_ID,
    )


def _historical_battle_shock_contribution(
    context: HistoricalBattleShockAuthorityContext,
    *,
    hook_id: str,
    source_rule_id: str,
) -> HistoricalBattleShockContribution:
    if type(context) is not HistoricalBattleShockAuthorityContext:
        raise GameLifecycleError("Chaos Daemons historical authority requires context.")
    from warhammer40k_core.engine.fight_opening_objective_control import (
        opening_control_for_test,
    )

    opening_control_for_test(
        context.objective_control_records,
        phase=context.phase,
        battle_round=context.request.battle_round,
        active_player_id=context.active_player_id,
        request_id=context.request.request_id,
    )
    target = context.rules_unit(context.request.unit_instance_id)
    if target.owner_player_id != context.request.player_id:
        raise GameLifecycleError("Chaos Daemons historical target owner drifted.")
    modifiers: list[RollModifier] = []
    for army in context.armies:
        if army.detachment_selection.faction_id != CHAOS_DAEMONS_FACTION_ID:
            continue
        if army.player_id == target.owner_player_id:
            applies = historical_daemonic_manifestation_applies(
                context=context,
                daemon_army=army,
                target=target,
            )
            operand = 1
            kind = "daemonic-manifestation"
        else:
            applies = historical_daemonic_terror_applies(
                context=context,
                daemon_army=army,
                target=target,
            )
            operand = -1
            kind = "daemonic-terror"
        if applies:
            modifiers.append(
                RollModifier(
                    modifier_id=(f"{hook_id}:{kind}:{context.request.request_id}:{army.player_id}"),
                    source_id=source_rule_id,
                    operand=operand,
                )
            )
    return HistoricalBattleShockContribution(modifiers=tuple(modifiers))


def historical_daemonic_manifestation_applies(
    *,
    context: HistoricalBattleShockAuthorityContext,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
) -> bool:
    if not _rules_unit_has_faction_keyword(target, LEGIONES_DAEMONICA):
        return False
    territory = _historical_unit_within_shadow(
        context=context, daemon_army=daemon_army, target=target
    )
    if territory is None:
        raise GameLifecycleError("Historical Daemonic Manifestation territory is unresolved.")
    return territory


def historical_daemonic_terror_applies(
    *,
    context: HistoricalBattleShockAuthorityContext,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
) -> bool:
    from warhammer40k_core.engine.fight_opening_objective_control import opening_control_for_test

    if (
        opening_control_for_test(
            context.objective_control_records,
            phase=context.phase,
            battle_round=context.request.battle_round,
            active_player_id=context.active_player_id,
            request_id=context.request.request_id,
        )
        is not None
    ):
        if _historical_greater_daemon_terror(
            context=context, daemon_army=daemon_army, target=target, include_retained=True
        ):
            return True
        eligibility = _historical_unit_within_shadow(
            context=context, daemon_army=daemon_army, target=target
        )
        if eligibility is None:
            raise GameLifecycleError("Historical Daemonic Terror territory is unresolved.")
        return eligibility

    if _historical_unit_intersects_owner_deployment(
        context=context,
        player_id=daemon_army.player_id,
        target=target,
    ) or _historical_greater_daemon_terror(
        context=context,
        daemon_army=daemon_army,
        target=target,
    ):
        return True
    player_id = daemon_army.player_id
    restores_manifestation = _historical_manifestation_restored_by_wounds(
        context=context, target=target
    )
    if (
        restores_manifestation
        and target.retained_model_ids
        and (
            _historical_unit_intersects_owner_deployment(
                context=context, player_id=player_id, target=target, include_retained=True
            )
            or _historical_greater_daemon_terror(
                context=context, daemon_army=daemon_army, target=target, include_retained=True
            )
        )
    ):
        return True
    territory = _historical_unit_within_shadow(
        context=context, daemon_army=daemon_army, target=target
    )
    if territory is None and restores_manifestation:
        raise GameLifecycleError(
            "Historical Daemonic Terror eligibility cannot be established after a casualty."
        )
    return territory is True


def _historical_objective_shadow_control(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    models: tuple[GeometryModel, ...],
    sticky: tuple[StickyObjectiveControlState, ...],
) -> bool | None:
    """Derive the two controlled regions from past geometry and opening Battle-shock."""
    mission = context.mission_setup
    groups: list[tuple[str, ...]] = []
    if any(
        shapely_backend.base_footprint_intersects_deployment_zone(model.base, model.pose, zone)
        for zone in mission.deployment_zones
        if zone.player_id != player_id
        for model in models
    ):
        groups.append(_opponent_deployment_objective_ids_for_mission(mission, player_id=player_id))
    if any(
        shapely_backend.base_footprint_intersects_no_mans_land(
            model.base,
            model.pose,
            battlefield_bounds=(
                0.0,
                0.0,
                context.battlefield_width_inches,
                context.battlefield_depth_inches,
            ),
            deployment_zones=mission.deployment_zones,
        )
        for model in models
    ):
        groups.append(_no_mans_land_objective_ids_for_mission(mission))
    from warhammer40k_core.engine.fight_opening_objective_control import (
        opening_control_for_test,
    )

    opening_control = opening_control_for_test(
        context.objective_control_records,
        phase=context.phase,
        battle_round=context.request.battle_round,
        active_player_id=context.active_player_id,
        request_id=context.request.request_id,
    )
    if opening_control is not None:
        return any(
            _controls_at_least_half(
                objective_record=opening_control, objective_ids=ids, player_id=player_id
            )
            for ids in groups
        )
    return battle_shock_territory_authority.historical_territorial_control(
        context=context,
        player_id=player_id,
        objective_groups=tuple(groups),
        sticky_candidates=sticky,
    )


def _historical_manifestation_restored_by_wounds(
    *, context: HistoricalBattleShockAuthorityContext, target: RulesUnitView
) -> bool:
    # Narrow the check to the newly admitted cases. Reapply the old zero wounds
    # only for the target's keyword check, retaining test-boundary geometry.
    restored = context.later_destroyed_model_ids.intersection(
        model.model_instance_id for model in target.own_models
    )
    if not restored:
        return False
    own_army = context.army_for_player(target.owner_player_id)
    if own_army.detachment_selection.faction_id != CHAOS_DAEMONS_FACTION_ID:
        return False
    if not historical_daemonic_manifestation_applies(
        context=context, daemon_army=own_army, target=target
    ):
        return False
    before_fix = replace(
        target,
        components=tuple(
            replace(
                component,
                unit=replace(
                    component.unit,
                    own_models=tuple(
                        replace(model, wounds_remaining=0)
                        if model.model_instance_id in restored
                        else model
                        for model in component.unit.own_models
                    ),
                ),
            )
            for component in target.components
        ),
    )
    return not historical_daemonic_manifestation_applies(
        context=context, daemon_army=own_army, target=before_fix
    )


def _historical_corrupted_realspace_may_reach(
    mission: MissionSetup,
    models: tuple[GeometryModel, ...],
    sticky: tuple[StickyObjectiveControlState, ...],
) -> bool:
    markers = {
        marker.objective_marker_id: marker.to_objective_marker()
        for marker in mission.objective_markers
    }
    for state in sticky:
        payload = state.replay_payload
        if not isinstance(payload, dict):
            raise GameLifecycleError("Corrupted Realspace sticky payload must be an object.")
        if payload.get("effect_kind") != CORRUPTED_REALSPACE_STICKY_EFFECT_KIND:
            continue
        aura_inches = payload.get("shadow_of_chaos_aura_inches")
        if type(aura_inches) not in (float, int):
            raise GameLifecycleError("Corrupted Realspace aura payload must contain inches.")
        marker = markers[state.objective_id]
        if any(
            DistanceMeasurementContext.from_objective_marker_to_model(
                marker_id=marker.objective_marker_id,
                marker_pose=Pose.at(marker.x_inches, marker.y_inches, marker.z_inches),
                model=model,
                marker_diameter_inches=marker.marker_diameter_inches,
            ).horizontal_distance_inches()
            <= float(cast(float | int, aura_inches))
            for model in models
        ):
            return True
    return False


def _historical_semantic_aura_may_target_enemy(
    context: HistoricalBattleShockAuthorityContext, daemon_army: ArmyDefinition
) -> bool:
    # Authored Shadow auras are friendly. Keep an enemy-capable source unresolved
    # if a future package supplies one and its bearer was on the battlefield.
    for unit in daemon_army.units:
        placed = set(context.component_placed_alive_model_ids(unit.unit_instance_id))
        for ability in unit.datasheet_abilities:
            if not placed.intersection(
                _semantic_shadow_aura_source_model_ids(unit=unit, ability=ability)
            ):
                continue
            ir = _semantic_rule_ir_for_ability(ability)
            if _rule_ir_sets_shadow_of_chaos_status(ir) and any(
                clause.target is not None
                and clause.target.kind is RuleTargetKind.AURA_UNITS
                and parameter_payload(clause.target.parameters).get("allegiance") != "friendly"
                for clause in ir.clauses
            ):
                return True
    return False


def _historical_unit_within_shadow(
    *,
    context: HistoricalBattleShockAuthorityContext,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
) -> bool | None:
    player_id = daemon_army.player_id
    target_models = context.geometry_models(target.unit_instance_id, include_retained=True)
    if not target_models:
        return False
    if _historical_unit_intersects_owner_deployment(
        context=context, player_id=player_id, target=target, include_retained=True
    ) or _historical_greater_daemon_shadow_aura(
        context=context, daemon_army=daemon_army, target=target
    ):
        return True
    sticky = battle_shock_territory_authority.prior_sticky_candidates(context, player_id)
    territory = _historical_objective_shadow_control(
        context=context, player_id=player_id, models=target_models, sticky=sticky
    )
    if territory is True or _historical_semantic_shadow_aura(
        context=context, daemon_army=daemon_army, target=target
    ):
        return True
    aura = _historical_corrupted_realspace_shadow(
        context=context, player_id=player_id, models=target_models, sticky=sticky
    )
    return aura if aura is True or territory is False else None


def _historical_corrupted_realspace_shadow(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    models: tuple[GeometryModel, ...],
    sticky: tuple[StickyObjectiveControlState, ...],
) -> bool | None:
    from warhammer40k_core.engine.objective_control_record_authority import (
        sticky_objective_states_before_boundary,
        validate_historical_generic_sticky_state,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_daemonic_incursion_ir_support_2026_27 as source,
    )

    prior_events = context.event_records[: context.boundary_event_index]
    used = {
        event.payload.get("use_id")
        for event in prior_events
        if event.event_type == "stratagem_used"
        and isinstance(event.payload, dict)
        and event.payload.get("player_id") == player_id
        and event.payload.get("stratagem_id") == source.CORRUPT_REALSPACE_STRATAGEM_ID
        and isinstance(event.payload.get("use_id"), str)
    }
    registrations = tuple(
        state
        for state in sticky
        if _is_corrupted_realspace_state(state) or state.source_event_id in used
    )
    if not used and not registrations:
        return False
    if {state.source_event_id for state in registrations} != used:
        raise GameLifecycleError("Historical Corrupted Realspace lacks its registration or use.")
    for state in registrations:
        validate_historical_generic_sticky_state(
            prior_events=prior_events,
            decision_records=context.decision_records,
            stratagem_use_records=context.stratagem_use_records,
            witness=state,
        )
        _validate_corrupted_realspace_source(context, state)
    active = sticky_objective_states_before_boundary(
        prior_events=prior_events,
        records=context.objective_control_records,
        player_ids=context.player_ids,
    )
    groups = _corrupted_realspace_objectives_in_range(
        mission=context.mission_setup, models=models, states=active, player_id=player_id
    )
    return battle_shock_territory_authority.historical_territorial_control(
        context=context,
        player_id=player_id,
        objective_groups=groups,
        sticky_candidates=active,
        roll_time=True,
    )


def _validate_corrupted_realspace_source(
    context: HistoricalBattleShockAuthorityContext, state: StickyObjectiveControlState
) -> None:
    from warhammer40k_core.engine.rule_execution import scoped_rule_ir_from_execution_payload
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_daemonic_incursion_ir_support_2026_27 as source,
    )

    sources = context.historical_effect_sources
    index = None if sources is None else sources.stratagem_indexes_by_player_id.get(state.player_id)
    if index is None:
        raise GameLifecycleError("Historical Corrupted Realspace lacks its loaded Stratagem.")
    descriptors = tuple(
        row.definition
        for row in index.all_records()
        if not row.disabled and row.definition.stratagem_id == source.CORRUPT_REALSPACE_STRATAGEM_ID
    )
    if len(descriptors) != 1:
        raise GameLifecycleError("Historical Corrupted Realspace source is ambiguous.")
    (descriptor,) = descriptors
    rule = scoped_rule_ir_from_execution_payload(descriptor.effect_payload)
    payload = state.replay_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Corrupted Realspace sticky payload must be an object.")
    recorded = payload.get("generic_rule_effect")
    effects = tuple(
        effect
        for clause in rule.clauses
        for effect in clause.effects
        if parameter_payload(effect.parameters).get("sticky_effect_kind")
        == CORRUPTED_REALSPACE_STICKY_EFFECT_KIND
    )
    if len(effects) != 1 or not isinstance(recorded, dict):
        raise GameLifecycleError("Historical Corrupted Realspace effect source is ambiguous.")
    (effect,) = effects
    parameters = parameter_payload(effect.parameters)
    if (
        rule.source_id != state.source_rule_id
        or recorded.get("effect") != validate_json_value(effect.to_payload())
        or payload.get("effect_kind") != parameters["sticky_effect_kind"]
        or payload.get("shadow_of_chaos_aura_inches") != parameters["shadow_of_chaos_aura_inches"]
    ):
        raise GameLifecycleError("Historical Corrupted Realspace aura differs from its source.")


def _historical_semantic_shadow_aura(
    *,
    context: HistoricalBattleShockAuthorityContext,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
) -> bool:
    from warhammer40k_core.engine.rule_aura_resolution import aura_affected_unit_ids_from_facts

    def reaches(rule_ir: RuleIR, unit: UnitInstance, model_id: str) -> bool:
        source = context.rules_unit_containing_unit(unit.unit_instance_id)
        return any(
            aura_affected_unit_ids_from_facts(
                clause=clause,
                source_rules_unit=source,
                source_model_instance_id=model_id,
                target_rules_units=(target,),
                bound_target=True,
                presence=lambda view: context.ability_presence(view.unit_instance_id),
                geometries=lambda view: context.geometry_models(
                    view.unit_instance_id, include_retained=True
                ),
            )
            for clause in _semantic_shadow_aura_rule(rule_ir).clauses
        )

    return _semantic_shadow_aura_reaches(
        daemon_army=daemon_army,
        target=target,
        placed_model_ids=context.component_placed_alive_model_ids,
        reaches=reaches,
    )


def _historical_unit_intersects_owner_deployment(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    target: RulesUnitView,
    include_retained: bool = False,
) -> bool:
    zones = tuple(
        zone for zone in context.mission_setup.deployment_zones if zone.player_id == player_id
    )
    if not zones:
        raise GameLifecycleError("Chaos Daemons historical deployment zone is missing.")
    return any(
        shapely_backend.base_footprint_intersects_deployment_zone(
            model.base,
            model.pose,
            zone,
        )
        for model in context.geometry_models(
            target.unit_instance_id, include_retained=include_retained
        )
        for zone in zones
    )


def _historical_greater_daemon_shadow_aura(
    *,
    context: HistoricalBattleShockAuthorityContext,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
) -> bool:
    if target.owner_player_id != daemon_army.player_id or not _rules_unit_has_faction_keyword(
        target, LEGIONES_DAEMONICA
    ):
        return False
    target_models = context.geometry_models(target.unit_instance_id, include_retained=True)
    for source in daemon_army.units:
        if source.unit_instance_id in target.component_unit_instance_ids:
            continue
        keyword = _greater_daemon_shadow_aura_keyword(source)
        if keyword is None or not rules_unit_has_keyword(target, keyword):
            continue
        if any(
            _greater_daemon_aura_reaches(source_model, target_model)
            for source_model in context.component_geometry_models(source.unit_instance_id)
            for target_model in target_models
        ):
            return True
    return False


def _historical_greater_daemon_terror(
    *,
    context: HistoricalBattleShockAuthorityContext,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
    include_retained: bool = False,
) -> bool:
    target_models = context.geometry_models(
        target.unit_instance_id, include_retained=include_retained
    )
    return any(
        _greater_daemon_aura_reaches(source_model, target_model)
        for unit in daemon_army.units
        if _is_greater_daemon_terror_unit(unit)
        for source_model in context.component_geometry_models(unit.unit_instance_id)
        for target_model in target_models
    )


def validate_battle_shock_modifier_application(
    context: BattleShockModifierApplicationAuthorityContext,
) -> None:
    _validate_battle_shock_modifier_application(
        context,
        hook_id=HOOK_ID,
        source_rule_id=SOURCE_RULE_ID,
    )


def validate_july_battle_shock_modifier_application(
    context: BattleShockModifierApplicationAuthorityContext,
) -> None:
    _validate_battle_shock_modifier_application(
        context,
        hook_id=JULY_HOOK_ID,
        source_rule_id=JULY_SOURCE_RULE_ID,
    )


def _validate_battle_shock_modifier_application(
    context: BattleShockModifierApplicationAuthorityContext,
    *,
    hook_id: str,
    source_rule_id: str,
) -> None:
    if type(context) is not BattleShockModifierApplicationAuthorityContext:
        raise GameLifecycleError("Chaos Daemons modifier authority requires context.")
    application = context.application
    if application.hook_id != hook_id or application.source_id != source_rule_id:
        raise GameLifecycleError("Chaos Daemons Battle-shock modifier source drifted.")
    prefix_by_operand = {
        1: f"{hook_id}:daemonic-manifestation:{context.request.request_id}:",
        -1: f"{hook_id}:daemonic-terror:{context.request.request_id}:",
    }
    for modifier in application.modifiers:
        prefix = prefix_by_operand.get(modifier.operand)
        if prefix is None or not modifier.modifier_id.startswith(prefix):
            raise GameLifecycleError("Chaos Daemons Battle-shock modifier operand drifted.")
        if not modifier.modifier_id.removeprefix(prefix):
            raise GameLifecycleError("Chaos Daemons Battle-shock modifier identity drifted.")
    expected = battle_shock_modifier_applications_from_modifiers(
        provider_id=hook_id,
        modifiers=_battle_shock_modifiers(
            BattleShockModifierContext(
                state=context.state,
                request=context.request,
                active_player_id=context.active_player_id,
                phase=context.phase,
                phase_start_battle_shocked_unit_ids=(context.phase_start_battle_shocked_unit_ids),
            ),
            hook_id=hook_id,
            source_rule_id=source_rule_id,
        ),
    )
    if application not in expected:
        raise GameLifecycleError("Chaos Daemons Battle-shock modifier predicate drifted.")


def _battle_shock_modifiers(
    context: BattleShockModifierContext,
    *,
    hook_id: str,
    source_rule_id: str,
) -> tuple[RollModifier, ...]:
    if type(context) is not BattleShockModifierContext:
        raise GameLifecycleError("Chaos Daemons Battle-shock modifiers require a context.")
    target_rules_unit = rules_unit_view_by_id(
        state=context.state,
        unit_instance_id=context.request.unit_instance_id,
    )
    if target_rules_unit.owner_player_id != context.request.player_id:
        raise GameLifecycleError("Chaos Daemons Battle-shock target owner drift.")
    from warhammer40k_core.engine.fight_opening_objective_control import (
        opening_control_for_test,
    )

    opening_control_for_test(
        tuple(context.state.objective_control_records),
        phase=context.phase,
        battle_round=context.request.battle_round,
        active_player_id=context.active_player_id,
        request_id=context.request.request_id,
    )
    target_player_id = context.request.player_id
    modifiers: list[RollModifier] = []
    for daemon_army in _chaos_daemons_armies(context.state):
        if daemon_army.player_id == target_player_id:
            if _daemonic_manifestation_applies(
                state=context.state,
                daemon_player_id=daemon_army.player_id,
                rules_unit=target_rules_unit,
                battle_shocked_unit_ids=context.phase_start_battle_shocked_unit_ids,
            ):
                modifiers.append(
                    RollModifier(
                        modifier_id=(
                            f"{hook_id}:daemonic-manifestation:"
                            f"{context.request.request_id}:{daemon_army.player_id}"
                        ),
                        source_id=source_rule_id,
                        operand=1,
                    )
                )
            continue
        if _daemonic_terror_applies(
            state=context.state,
            daemon_army=daemon_army,
            target_rules_unit=target_rules_unit,
            battle_shocked_unit_ids=context.phase_start_battle_shocked_unit_ids,
        ):
            modifiers.append(
                RollModifier(
                    modifier_id=(
                        f"{hook_id}:daemonic-terror:"
                        f"{context.request.request_id}:{daemon_army.player_id}"
                    ),
                    source_id=source_rule_id,
                    operand=-1,
                )
            )
    return tuple(modifiers)


def resolve_battle_shock_outcome(
    context: BattleShockOutcomeContext,
) -> LifecycleStatus | None:
    return _resolve_battle_shock_outcome(
        context,
        hook_id=HOOK_ID,
        source_rule_id=SOURCE_RULE_ID,
        battleline_revival_enabled=False,
    )


def resolve_july_battle_shock_outcome(
    context: BattleShockOutcomeContext,
) -> LifecycleStatus | None:
    return _resolve_battle_shock_outcome(
        context,
        hook_id=JULY_HOOK_ID,
        source_rule_id=JULY_SOURCE_RULE_ID,
        battleline_revival_enabled=True,
    )


def _resolve_battle_shock_outcome(
    context: BattleShockOutcomeContext,
    *,
    hook_id: str,
    source_rule_id: str,
    battleline_revival_enabled: bool,
) -> LifecycleStatus | None:
    if type(context) is not BattleShockOutcomeContext:
        raise GameLifecycleError("Chaos Daemons Battle-shock outcomes require a context.")
    target_rules_unit = rules_unit_view_by_id(
        state=context.state,
        unit_instance_id=context.result.request.unit_instance_id,
    )
    if target_rules_unit.owner_player_id != context.result.request.player_id:
        raise GameLifecycleError("Chaos Daemons Battle-shock target owner drift.")
    target_player_id = context.result.request.player_id
    pending_status: LifecycleStatus | None = None
    for daemon_army in _chaos_daemons_armies(context.state):
        if daemon_army.player_id == target_player_id:
            status = _resolve_daemonic_manifestation(
                context=context,
                daemon_player_id=daemon_army.player_id,
                target_rules_unit=target_rules_unit,
                hook_id=hook_id,
                source_rule_id=source_rule_id,
                battleline_revival_enabled=battleline_revival_enabled,
            )
            if status is not None:
                if pending_status is not None:
                    raise GameLifecycleError(
                        "Chaos Daemons Battle-shock outcome queued multiple decisions."
                    )
                pending_status = status
            continue
        status = _resolve_daemonic_terror(
            context=context,
            daemon_army=daemon_army,
            target_rules_unit=target_rules_unit,
            source_rule_id=source_rule_id,
        )
        if status is not None:
            if pending_status is not None:
                raise GameLifecycleError(
                    "Chaos Daemons Battle-shock outcome queued multiple decisions."
                )
            pending_status = status
    return pending_status


def _daemonic_manifestation_outcome_applies(
    *,
    context: BattleShockOutcomeContext,
    daemon_player_id: str,
    target_rules_unit: RulesUnitView,
) -> bool:
    if not context.result.passed:
        return False
    tested = _fight_outcome_test_history(context)
    return (
        _daemonic_manifestation_applies(
            state=context.state,
            daemon_player_id=daemon_player_id,
            rules_unit=target_rules_unit,
            battle_shocked_unit_ids=context.phase_start_battle_shocked_unit_ids,
        )
        if tested is None
        else historical_daemonic_manifestation_applies(
            context=tested,
            daemon_army=tested.army_for_player(daemon_player_id),
            target=tested.rules_unit(context.result.request.unit_instance_id),
        )
    )


def _resolve_daemonic_manifestation(
    *,
    context: BattleShockOutcomeContext,
    daemon_player_id: str,
    target_rules_unit: RulesUnitView,
    hook_id: str,
    source_rule_id: str,
    battleline_revival_enabled: bool,
) -> LifecycleStatus | None:
    if not _daemonic_manifestation_outcome_applies(
        context=context,
        daemon_player_id=daemon_player_id,
        target_rules_unit=target_rules_unit,
    ):
        return None
    d3_result = _roll_d3(
        context=context,
        reason="Daemonic Manifestation",
        roll_type="chaos_daemons.daemonic_manifestation_d3",
        actor_id=target_rules_unit.unit_instance_id,
    )
    if rules_unit_has_keyword(target_rules_unit, "BATTLELINE"):
        destroyed_model_ids = _eligible_destroyed_non_character_model_ids(
            state=context.state,
            rules_unit=target_rules_unit,
        )
        if destroyed_model_ids:
            if not battleline_revival_enabled:
                _emit_daemonic_manifestation_unsupported(
                    context=context,
                    target_rules_unit=target_rules_unit,
                    d3_result=d3_result,
                    source_rule_id=source_rule_id,
                    unsupported_reason="battleline_model_return_requires_placement_decision",
                )
                return None
            return _resolve_july_battleline_daemonic_manifestation(
                context=context,
                daemon_player_id=daemon_player_id,
                target_rules_unit=target_rules_unit,
                destroyed_model_ids=destroyed_model_ids,
                d3_result=d3_result,
                hook_id=hook_id,
                source_rule_id=source_rule_id,
            )
        _emit_daemonic_manifestation_no_effect(
            context=context,
            target_rules_unit=target_rules_unit,
            d3_result=d3_result,
            source_rule_id=source_rule_id,
            no_effect_reason="battleline_unit_has_no_destroyed_models",
        )
        return None
    wounded_models: list[ModelInstance] = []
    for model in target_rules_unit.own_models:
        if model.is_alive and model.current_wounds < model.initial_wounds:
            wounded_models.append(model)
    if not wounded_models:
        _emit_daemonic_manifestation_no_effect(
            context=context,
            target_rules_unit=target_rules_unit,
            d3_result=d3_result,
            source_rule_id=source_rule_id,
            no_effect_reason="unit_has_no_wounded_models",
        )
        return None
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        manifestation_healing,
    )

    return manifestation_healing.resolve_manifestation_healing(
        context=context,
        daemon_player_id=daemon_player_id,
        target=target_rules_unit,
        hook_id=hook_id,
        source_rule_id=source_rule_id,
        d3_result=d3_result,
    )


def _resolve_july_battleline_daemonic_manifestation(
    *,
    context: BattleShockOutcomeContext,
    daemon_player_id: str,
    target_rules_unit: RulesUnitView,
    destroyed_model_ids: tuple[str, ...],
    d3_result: D3RollResult,
    hook_id: str,
    source_rule_id: str,
) -> LifecycleStatus:
    effect = HealingEffect(
        effect_id=(f"{hook_id}:daemonic-manifestation-battleline:{context.result.result_id}"),
        target_unit_instance_id=target_rules_unit.unit_instance_id,
        amount=d3_result.value,
        opposing_player_id=_opposing_player_id(
            state=context.state,
            player_id=daemon_player_id,
        ),
        selection_actor_player_id=daemon_player_id,
        source_rule_id=source_rule_id,
        source_context=validate_json_value(
            {
                "hook_id": hook_id,
                "effect_kind": "daemonic_manifestation_battleline_revival",
                "battle_shock_result_id": context.result.result_id,
                "player_id": daemon_player_id,
                "unit_instance_id": target_rules_unit.unit_instance_id,
                "eligible_revival_model_ids": list(destroyed_model_ids),
                "revive_destroyed_models_only": True,
                "revive_model_full_health": True,
                "allow_revival_finish": True,
                "d3_result": d3_result.to_payload(),
            }
        ),
        phase_start_model_ids=healing_phase_start_model_ids(
            state=context.state,
            decisions=context.decisions,
            rules_unit=target_rules_unit,
        ),
    )
    pending_effect, pending_request = resolve_healing_until_blocked(
        state=context.state,
        decisions=context.decisions,
        ruleset_descriptor=context.state.runtime_ruleset_descriptor(),
        effect=effect,
    )
    if pending_request is None:
        raise GameLifecycleError(
            "Daemonic Manifestation Battleline revival requires a placement decision."
        )
    context.decisions.event_log.append(
        "chaos_daemons_daemonic_manifestation_revival_pending",
        {
            "game_id": context.state.game_id,
            "battle_round": context.state.battle_round,
            "phase": context.phase.value,
            "source_rule_id": source_rule_id,
            "battle_shock_result_id": context.result.result_id,
            "player_id": daemon_player_id,
            "unit_instance_id": target_rules_unit.unit_instance_id,
            "rules_unit_instance_id": target_rules_unit.unit_instance_id,
            "eligible_destroyed_model_ids": list(destroyed_model_ids),
            "d3_result": validate_json_value(d3_result.to_payload()),
            "healing_effect": validate_json_value(pending_effect.to_payload()),
            "decision_request_id": pending_request.request_id,
        },
    )
    return LifecycleStatus.waiting_for_decision(
        stage=context.state.stage,
        decision_request=pending_request,
        payload={
            "phase": context.phase.value,
            "phase_body_status": "battle_shock_outcome_pending",
            "battle_round": context.state.battle_round,
            "active_player_id": context.active_player_id,
            "player_id": daemon_player_id,
            "unit_instance_id": target_rules_unit.unit_instance_id,
            "pending_request_id": pending_request.request_id,
        },
    )


def _daemonic_terror_outcome_applies(
    *,
    context: BattleShockOutcomeContext,
    daemon_army: ArmyDefinition,
    target_rules_unit: RulesUnitView,
) -> bool:
    if context.result.passed:
        return False
    tested = _fight_outcome_test_history(context)
    return (
        _daemonic_terror_applies(
            state=context.state,
            daemon_army=daemon_army,
            target_rules_unit=target_rules_unit,
            battle_shocked_unit_ids=context.phase_start_battle_shocked_unit_ids,
        )
        if tested is None
        else historical_daemonic_terror_applies(
            context=tested,
            daemon_army=tested.army_for_player(daemon_army.player_id),
            target=tested.rules_unit(context.result.request.unit_instance_id),
        )
    )


def _resolve_daemonic_terror(
    *,
    context: BattleShockOutcomeContext,
    daemon_army: ArmyDefinition,
    target_rules_unit: RulesUnitView,
    source_rule_id: str,
) -> LifecycleStatus | None:
    if not _daemonic_terror_outcome_applies(
        context=context,
        daemon_army=daemon_army,
        target_rules_unit=target_rules_unit,
    ):
        return None
    result = context.result
    d3_result = _roll_d3(
        context=context,
        reason="Daemonic Terror mortal wounds",
        roll_type="chaos_daemons.daemonic_terror_mortal_wounds_d3",
        actor_id=target_rules_unit.unit_instance_id,
    )
    resolution_payload = validate_json_value(
        {
            "game_id": context.state.game_id,
            "battle_round": context.state.battle_round,
            "phase": context.phase.value,
            "source_rule_id": source_rule_id,
            "battle_shock_result_id": result.result_id,
            "player_id": daemon_army.player_id,
            "target_unit_instance_id": target_rules_unit.unit_instance_id,
            "d3_result": d3_result.to_payload(),
        }
    )
    progress = MortalWoundApplicationProgress.start(
        application_id=(f"{result.result_id}:daemonic-terror:{target_rules_unit.unit_instance_id}"),
        source_rule_id=source_rule_id,
        source_context=validate_json_value(
            {
                "source_kind": DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND,
                "battle_shock_result": result.to_payload(),
                "resolution_payload": resolution_payload,
            }
        ),
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=context.state,
            destroying_player_id=daemon_army.player_id,
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=context.phase,
            source_step="daemonic_terror_mortal_wounds",
        ),
        target_unit_instance_id=target_rules_unit.unit_instance_id,
        mortal_wounds=d3_result.value,
        spill_over=True,
        defender_player_id=result.request.player_id,
    )
    routed = continue_mortal_wound_application(
        state=context.state,
        decisions=context.decisions,
        request_id=context.state.next_decision_request_id(),
        progress=progress,
        dice_manager=context.dice_manager,
    )
    return _resolve_routed_daemonic_terror_mortal_wounds(
        state=context.state,
        decisions=context.decisions,
        routed_request=routed.request,
        routed_application=routed.application,
        routed_progress=routed.progress,
        result_id=None,
    )


def apply_daemonic_terror_mortal_wound_decision(
    context: MortalWoundFeelNoPainContinuationContext,
) -> LifecycleStatus | None:
    if type(context) is not MortalWoundFeelNoPainContinuationContext:
        raise GameLifecycleError("Daemonic Terror mortal wound continuation requires context.")
    routed = resolve_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _resolve_routed_daemonic_terror_mortal_wounds(
        state=context.state,
        decisions=context.decisions,
        routed_request=routed.request,
        routed_application=routed.application,
        routed_progress=routed.progress,
        result_id=context.result.result_id,
    )


def _resolve_routed_daemonic_terror_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    routed_request: DecisionRequest | None,
    routed_application: MortalWoundApplication | None,
    routed_progress: MortalWoundApplicationProgress,
    result_id: str | None,
) -> LifecycleStatus | None:
    source_context = routed_progress.source_context
    if not isinstance(source_context, dict):
        raise GameLifecycleError("Daemonic Terror mortal wound source context is invalid.")
    if source_context.get("source_kind") != DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND:
        raise GameLifecycleError("Daemonic Terror mortal wound source kind drifted.")
    resolution_payload = source_context.get("resolution_payload")
    if not isinstance(resolution_payload, dict):
        raise GameLifecycleError("Daemonic Terror resolution payload is invalid.")
    phase = BattlePhase(cast(str, resolution_payload.get("phase")))
    if routed_request is not None:
        decisions.request_decision(routed_request)
        decisions.event_log.append(
            "chaos_daemons_daemonic_terror_mortal_wounds_pending",
            validate_json_value(
                {
                    **resolution_payload,
                    "decision_request_id": routed_request.request_id,
                    "remaining_mortal_wounds": routed_progress.remaining_mortal_wounds,
                }
            ),
        )
        return LifecycleStatus.waiting_for_decision(
            stage=GameLifecycleStage.BATTLE,
            decision_request=routed_request,
            payload={
                "phase": phase.value,
                "decision_type": routed_request.decision_type,
                "source_rule_id": routed_progress.source_rule_id,
                "source_kind": DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND,
                "target_unit_instance_id": routed_progress.target_unit_instance_id,
                "remaining_mortal_wounds": routed_progress.remaining_mortal_wounds,
            },
        )
    if routed_application is None:
        raise GameLifecycleError("Daemonic Terror mortal wound routing did not complete.")
    applied_payload: dict[str, JsonValue] = {
        **resolution_payload,
        "mortal_wound_application": validate_json_value(routed_application.to_payload()),
    }
    if result_id is not None:
        applied_payload["decision_result_id"] = result_id
    decisions.event_log.append(
        "chaos_daemons_daemonic_terror_mortal_wounds_applied",
        validate_json_value(applied_payload),
    )
    return None


def _fight_outcome_test_history(
    context: BattleShockOutcomeContext,
) -> HistoricalBattleShockAuthorityContext | None:
    from warhammer40k_core.engine.fight_opening_objective_control import (
        fight_battle_shock_test_history,
    )

    return fight_battle_shock_test_history(
        state=context.state,
        decisions=context.decisions,
        result=context.result,
        phase=context.phase,
        active_player_id=context.active_player_id,
        phase_start_battle_shocked_unit_ids=context.phase_start_battle_shocked_unit_ids,
        historical_effect_sources=context.historical_effect_sources,
    )


def shadow_regions_for_player(
    *,
    state: GameState,
    player_id: str,
    battle_shocked_unit_ids: tuple[str, ...] | None = None,
) -> tuple[ShadowRegion, ...]:
    if type(state) is not GameState:
        raise GameLifecycleError("Shadow of Chaos requires a GameState.")
    if state.mission_setup is None:
        raise GameLifecycleError("Shadow of Chaos requires MissionSetup.")
    if state.battlefield_state is None:
        raise GameLifecycleError("Shadow of Chaos requires battlefield_state.")
    requested_player_id = _validate_identifier("player_id", player_id)
    regions: list[ShadowRegion] = [ShadowRegion.OWN_DEPLOYMENT_ZONE]
    from warhammer40k_core.engine.fight_opening_objective_control import fight_opening_control

    active_player_id = state.effective_active_player_id()
    objective_record = (
        fight_opening_control(
            tuple(state.objective_control_records),
            battle_round=state.battle_round,
            active_player_id=active_player_id,
        )
        if state.current_battle_phase is BattlePhase.FIGHT and active_player_id is not None
        else None
    )
    if objective_record is None:
        objective_state = state
        if battle_shocked_unit_ids is not None:
            objective_state = copy(state)
            objective_state.battle_shocked_unit_ids = list(
                _validate_identifier_tuple("battle_shocked_unit_ids", battle_shocked_unit_ids)
            )
        objective_record = apply_sticky_objective_control(
            record=resolve_objective_control(
                ObjectiveControlContext.from_game_state(
                    objective_state,
                    timing=ObjectiveControlTiming.PHASE_END,
                    phase=state.current_battle_phase or BattlePhase.COMMAND,
                    ruleset_descriptor=state.runtime_ruleset_descriptor(),
                )
            ),
            states=tuple(state.sticky_objective_control_states),
        )
    no_mans_land_objective_ids = _no_mans_land_objective_ids(state)
    if _controls_at_least_half(
        objective_record=objective_record,
        objective_ids=no_mans_land_objective_ids,
        player_id=requested_player_id,
    ):
        regions.append(ShadowRegion.NO_MANS_LAND)
    opponent_deployment_objective_ids = _opponent_deployment_objective_ids(
        state,
        player_id=requested_player_id,
    )
    if _controls_at_least_half(
        objective_record=objective_record,
        objective_ids=opponent_deployment_objective_ids,
        player_id=requested_player_id,
    ):
        regions.append(ShadowRegion.OPPONENT_DEPLOYMENT_ZONE)
    return tuple(regions)


def unit_within_shadow_of_chaos(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
) -> bool:
    if type(state) is not GameState:
        raise GameLifecycleError("Shadow of Chaos unit lookup requires a GameState.")
    return _unit_within_shadow(
        state=state,
        player_id=_validate_identifier("player_id", player_id),
        unit_instance_id=_validate_identifier("unit_instance_id", unit_instance_id),
        battle_shocked_unit_ids=tuple(state.battle_shocked_unit_ids),
    )


def _daemonic_manifestation_applies(
    *,
    state: GameState,
    daemon_player_id: str,
    rules_unit: RulesUnitView,
    battle_shocked_unit_ids: tuple[str, ...],
) -> bool:
    return _rules_unit_has_faction_keyword(
        rules_unit,
        LEGIONES_DAEMONICA,
    ) and _unit_within_shadow(
        state=state,
        player_id=daemon_player_id,
        unit_instance_id=rules_unit.unit_instance_id,
        battle_shocked_unit_ids=battle_shocked_unit_ids,
    )


def _daemonic_terror_applies(
    *,
    state: GameState,
    daemon_army: ArmyDefinition,
    target_rules_unit: RulesUnitView,
    battle_shocked_unit_ids: tuple[str, ...],
) -> bool:
    return _unit_within_shadow(
        state=state,
        player_id=daemon_army.player_id,
        unit_instance_id=target_rules_unit.unit_instance_id,
        battle_shocked_unit_ids=battle_shocked_unit_ids,
    ) or _unit_within_greater_daemon_terror(
        state=state,
        daemon_army=daemon_army,
        target_rules_unit=target_rules_unit,
    )


def _unit_within_shadow(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
    battle_shocked_unit_ids: tuple[str, ...],
) -> bool:
    regions = shadow_regions_for_player(
        state=state,
        player_id=player_id,
        battle_shocked_unit_ids=battle_shocked_unit_ids,
    )
    if ShadowRegion.OWN_DEPLOYMENT_ZONE in regions and _unit_intersects_deployment_zones(
        state=state,
        unit_instance_id=unit_instance_id,
        player_id=player_id,
        owner_zone=True,
    ):
        return True
    if ShadowRegion.OPPONENT_DEPLOYMENT_ZONE in regions and _unit_intersects_deployment_zones(
        state=state,
        unit_instance_id=unit_instance_id,
        player_id=player_id,
        owner_zone=False,
    ):
        return True
    if ShadowRegion.NO_MANS_LAND in regions and _unit_intersects_no_mans_land(
        state=state,
        unit_instance_id=unit_instance_id,
    ):
        return True
    return (
        _unit_within_greater_daemon_shadow_aura(
            state=state,
            player_id=player_id,
            unit_instance_id=unit_instance_id,
        )
        or _unit_within_semantic_shadow_aura(
            state=state,
            player_id=player_id,
            unit_instance_id=unit_instance_id,
        )
        or _unit_within_corrupted_realspace_shadow(
            state=state,
            player_id=player_id,
            unit_instance_id=unit_instance_id,
        )
    )


def _unit_within_corrupted_realspace_shadow(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
) -> bool:
    if state.mission_setup is None:
        raise GameLifecycleError("Corrupted Realspace Shadow check requires MissionSetup.")
    target_models = _unit_geometry_models(state=state, unit_instance_id=unit_instance_id)
    if not target_models:
        return False
    return any(
        _objective_controlled_by_player(state=state, objective_id=objective_id, player_id=player_id)
        for (objective_id,) in _corrupted_realspace_objectives_in_range(
            mission=state.mission_setup,
            models=target_models,
            states=tuple(state.sticky_objective_control_states),
            player_id=player_id,
        )
    )


def _is_corrupted_realspace_state(state: StickyObjectiveControlState) -> bool:
    if not isinstance(state.replay_payload, dict):
        raise GameLifecycleError("Corrupted Realspace sticky payload must be an object.")
    return state.replay_payload.get("effect_kind") == CORRUPTED_REALSPACE_STICKY_EFFECT_KIND


def _corrupted_realspace_objectives_in_range(
    *,
    mission: MissionSetup,
    models: tuple[GeometryModel, ...],
    states: tuple[StickyObjectiveControlState, ...],
    player_id: str,
) -> tuple[tuple[str], ...]:
    markers = {
        marker.objective_marker_id: marker.to_objective_marker()
        for marker in mission.objective_markers
    }
    in_range: set[str] = set()
    for sticky in states:
        if sticky.player_id != player_id or not _is_corrupted_realspace_state(sticky):
            continue
        assert isinstance(sticky.replay_payload, dict)
        raw_aura_inches = sticky.replay_payload.get("shadow_of_chaos_aura_inches")
        if type(raw_aura_inches) not in (float, int):
            raise GameLifecycleError("Corrupted Realspace aura payload must contain inches.")
        aura_inches = float(cast(float | int, raw_aura_inches))
        if aura_inches <= 0:
            raise GameLifecycleError("Corrupted Realspace aura inches must be positive.")
        marker = markers.get(sticky.objective_id)
        if marker is None:
            raise GameLifecycleError("Corrupted Realspace objective marker is unknown.")
        marker_pose = Pose.at(marker.x_inches, marker.y_inches, marker.z_inches)
        if any(
            DistanceMeasurementContext.from_objective_marker_to_model(
                marker_id=marker.objective_marker_id,
                marker_pose=marker_pose,
                model=model,
                marker_diameter_inches=marker.marker_diameter_inches,
            ).horizontal_distance_inches()
            <= aura_inches
            for model in models
        ):
            in_range.add(sticky.objective_id)
    return tuple((objective_id,) for objective_id in sorted(in_range))


def _objective_controlled_by_player(
    *,
    state: GameState,
    objective_id: str,
    player_id: str,
) -> bool:
    if state.mission_setup is None:
        raise GameLifecycleError("Objective control lookup requires MissionSetup.")
    objective_context = ObjectiveControlContext.from_game_state(
        state,
        timing=ObjectiveControlTiming.PHASE_END,
        phase=state.current_battle_phase or BattlePhase.COMMAND,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
    )
    objective_record = apply_sticky_objective_control(
        record=resolve_objective_control(objective_context),
        states=tuple(state.sticky_objective_control_states),
    )
    result = objective_record.result_by_objective_id(
        _validate_identifier("objective_id", objective_id)
    )
    if result.status is ObjectiveControlStatus.UNSUPPORTED:
        raise GameLifecycleError("Shadow of Chaos cannot use unsupported objective control.")
    return (
        result.status is ObjectiveControlStatus.CONTROLLED
        and result.controlled_by_player_id == player_id
    )


def _unit_within_greater_daemon_shadow_aura(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
) -> bool:
    target_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=unit_instance_id,
    )
    daemon_army = _army_for_player(state=state, player_id=player_id)
    if target_rules_unit.owner_player_id != daemon_army.player_id:
        return False
    if not _rules_unit_has_faction_keyword(target_rules_unit, LEGIONES_DAEMONICA):
        return False
    target_models = _unit_geometry_models(
        state=state,
        unit_instance_id=target_rules_unit.unit_instance_id,
    )
    if not target_models:
        return False
    for source_unit in daemon_army.units:
        if source_unit.unit_instance_id in target_rules_unit.component_unit_instance_ids:
            continue
        aura_keyword = _greater_daemon_shadow_aura_keyword(source_unit)
        if aura_keyword is None:
            continue
        if not rules_unit_has_keyword(target_rules_unit, aura_keyword):
            continue
        for source_model in placed_alive_geometry_models_for_component_unit(
            state=state,
            component_unit_instance_id=source_unit.unit_instance_id,
        ):
            if any(
                _greater_daemon_aura_reaches(source_model, target_model)
                for target_model in target_models
            ):
                return True
    return False


def _greater_daemon_shadow_aura_keyword(unit: UnitInstance) -> str | None:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Greater Daemon Shadow aura lookup requires UnitInstance.")
    for ability in unit.datasheet_abilities:
        if ability.source_kind is not CatalogAbilitySourceKind.DATASHEET:
            continue
        for ability_id, keyword in GREATER_DAEMON_SHADOW_AURA_KEYWORDS_BY_ABILITY_ID:
            if ability.ability_id == ability_id:
                return keyword
    return None


def _unit_within_semantic_shadow_aura(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
) -> bool:
    target = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if not _unit_geometry_models(state=state, unit_instance_id=target.unit_instance_id):
        return False

    def placed(unit_id: str) -> tuple[str, ...]:
        return tuple(
            model.model_id
            for model in placed_alive_geometry_models_for_component_unit(
                state=state, component_unit_instance_id=unit_id
            )
        )

    def reaches(rule_ir: RuleIR, unit: UnitInstance, model_id: str) -> bool:
        unit_id = unit.unit_instance_id
        target_unit_ids = _semantic_shadow_aura_targets(
            rule_ir=rule_ir,
            state=state,
            source_unit_instance_id=unit_id,
            source_model_instance_id=model_id,
            target_unit_instance_id=target.unit_instance_id,
        )
        if target_unit_ids is None:
            return False
        result = execute_rule_ir(
            rule_ir=rule_ir,
            context=RuleExecutionContext(
                game_id=state.game_id,
                player_id=player_id,
                battle_round=max(1, state.battle_round),
                phase=BattlePhaseKind.COMMAND,
                active_player_id=state.active_player_id,
                timing_window_id="chaos-daemons-shadow-of-chaos-semantic-aura",
                source_unit_instance_id=unit_id,
                source_model_instance_id=model_id,
                target_unit_instance_ids=target_unit_ids,
                source_keywords=(*unit.keywords, *unit.faction_keywords),
                trigger_payload={
                    "source": "chaos_daemons_shadow_of_chaos_semantic_aura",
                    "target_unit_instance_id": target.unit_instance_id,
                },
                state=state,
                record_persisting_effects=False,
            ),
            registry=default_rule_execution_registry(),
        )
        if result.status is not RuleExecutionStatus.APPLIED:
            if result.reason is None:
                raise GameLifecycleError(
                    "Shadow of Chaos semantic aura returned a non-applied result."
                )
            raise GameLifecycleError(
                f"Shadow of Chaos semantic aura execution failed: {result.reason}."
            )
        return _execution_result_sets_shadow_status_for_unit(
            result, unit_instance_id=target.unit_instance_id
        )

    return _semantic_shadow_aura_reaches(
        daemon_army=_army_for_player(state=state, player_id=player_id),
        target=target,
        placed_model_ids=placed,
        reaches=reaches,
    )


def _semantic_shadow_aura_reaches(
    *,
    daemon_army: ArmyDefinition,
    target: RulesUnitView,
    placed_model_ids: Callable[[str], tuple[str, ...]],
    reaches: Callable[[RuleIR, UnitInstance, str], bool],
) -> bool:
    for source in daemon_army.units:
        if source.unit_instance_id in target.component_unit_instance_ids:
            continue
        placed = set(placed_model_ids(source.unit_instance_id))
        if not placed:
            continue
        for ability in source.datasheet_abilities:
            bearers = _semantic_shadow_aura_source_model_ids(unit=source, ability=ability)
            if not placed.intersection(bearers):
                continue
            rule_ir = _semantic_rule_ir_for_ability(ability)
            if _rule_ir_sets_shadow_of_chaos_status(rule_ir) and any(
                reaches(rule_ir, source, model_id) for model_id in bearers if model_id in placed
            ):
                return True
    return False


def _semantic_shadow_aura_targets(
    *,
    rule_ir: RuleIR,
    state: GameState,
    source_unit_instance_id: str,
    source_model_instance_id: str,
    target_unit_instance_id: str,
) -> tuple[str, ...] | None:
    clauses = _semantic_shadow_aura_rule(rule_ir).clauses
    if not clauses or clauses[0].target is None:
        raise GameLifecycleError("Shadow of Chaos semantic aura has no applicable clause.")
    if clauses[0].target.kind is RuleTargetKind.AURA_UNITS:
        return ()  # Bulk aura execution derives its own targets.
    affected = aura_affected_unit_ids(
        clause=clauses[0],
        state=state,
        source_unit_instance_id=source_unit_instance_id,
        source_model_instance_id=source_model_instance_id,
        target_unit_instance_id=target_unit_instance_id,
    )
    return affected if affected else None


def _semantic_shadow_aura_rule(rule_ir: RuleIR) -> RuleIR:
    from warhammer40k_core.rules.rule_ir import RuleConditionKind

    if not rule_ir.is_supported:
        raise GameLifecycleError("Shadow of Chaos semantic aura RuleIR is unsupported.")
    if all(
        clause.target is not None and clause.target.kind is RuleTargetKind.AURA_UNITS
        for clause in rule_ir.clauses
    ):
        shadow_clauses = tuple(
            clause
            for clause in rule_ir.clauses
            if any(_effect_sets_shadow_of_chaos_status(effect) for effect in clause.effects)
        )
        for clause in shadow_clauses:
            if (
                clause.trigger is not None
                or clause.duration is not None
                or not any(
                    condition.kind is RuleConditionKind.AURA for condition in clause.conditions
                )
                or any(
                    condition.kind
                    not in {
                        RuleConditionKind.AURA,
                        RuleConditionKind.KEYWORD_GATE,
                        RuleConditionKind.DISTANCE_PREDICATE,
                    }
                    for condition in clause.conditions
                )
            ):
                raise GameLifecycleError(
                    "Shadow of Chaos semantic aura has unsupported conditions."
                )
        return replace(rule_ir, clauses=shadow_clauses)
    clause = rule_ir.clauses[0]
    if (
        len(rule_ir.clauses) != 1
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.FRIENDLY_UNIT
    ):
        raise GameLifecycleError("Shadow of Chaos contextual aura has unsupported targeting.")
    if (
        len(clause.effects) != 1
        or not _effect_sets_shadow_of_chaos_status(clause.effects[0])
        or {parameter.key for parameter in clause.effects[0].parameters}
        != {"owner", "rules_context", "status"}
    ):
        raise GameLifecycleError("Shadow of Chaos contextual aura has an unsupported effect.")
    return rule_ir


def _semantic_shadow_aura_source_model_ids(
    *,
    unit: UnitInstance,
    ability: DatasheetAbilityDescriptor,
) -> tuple[str, ...]:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Shadow of Chaos semantic aura requires a UnitInstance.")
    if type(ability) is not DatasheetAbilityDescriptor:
        raise GameLifecycleError(
            "Shadow of Chaos semantic aura requires DatasheetAbilityDescriptor values."
        )
    if ability.support is not CatalogAbilitySupport.GENERIC_RULE_IR:
        return ()
    if ability.rule_ir_payload is None:
        raise GameLifecycleError("Shadow of Chaos semantic aura ability is missing RuleIR.")
    if ability.source_kind is CatalogAbilitySourceKind.DATASHEET:
        return tuple(model.model_instance_id for model in unit.own_models if model.is_alive)
    if ability.source_kind is CatalogAbilitySourceKind.WARGEAR:
        source_wargear_id = ability.source_wargear_id
        if source_wargear_id is None:
            raise GameLifecycleError(
                "Shadow of Chaos semantic aura wargear ability is missing source_wargear_id."
            )
        return tuple(
            model.model_instance_id
            for model in unit.own_models
            if model.is_alive and source_wargear_id in model.wargear_ids
        )
    return ()


def _semantic_rule_ir_for_ability(ability: DatasheetAbilityDescriptor) -> RuleIR:
    if type(ability) is not DatasheetAbilityDescriptor:
        raise GameLifecycleError("Shadow of Chaos semantic aura requires ability descriptors.")
    if ability.rule_ir_payload is None:
        raise GameLifecycleError("Shadow of Chaos semantic aura ability is missing RuleIR.")
    try:
        return RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload))
    except RuleIRError as exc:
        raise GameLifecycleError("Shadow of Chaos semantic aura RuleIR is invalid.") from exc


def _rule_ir_sets_shadow_of_chaos_status(rule_ir: RuleIR) -> bool:
    if type(rule_ir) is not RuleIR:
        raise GameLifecycleError("Shadow of Chaos semantic aura requires RuleIR.")
    return any(
        _effect_sets_shadow_of_chaos_status(effect)
        for clause in rule_ir.clauses
        for effect in clause.effects
    )


def _effect_sets_shadow_of_chaos_status(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Shadow of Chaos semantic aura requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("status") == "within_shadow_of_chaos"
        and parameters.get("rules_context") == "shadow_of_chaos"
        and parameters.get("owner") == "your_army"
    )


def _execution_result_sets_shadow_status_for_unit(
    result: RuleExecutionResult,
    *,
    unit_instance_id: str,
) -> bool:
    if type(result) is not RuleExecutionResult:
        raise GameLifecycleError("Shadow of Chaos semantic aura requires execution results.")
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for payload in result.effect_payloads:
        target_ids = _payload_identifier_list(
            payload,
            key="target_unit_instance_ids",
        )
        if requested_unit_id not in target_ids:
            continue
        effect_payload = payload.get("effect")
        if not isinstance(effect_payload, dict):
            raise GameLifecycleError("Shadow of Chaos semantic aura payload is missing effect.")
        try:
            effect = RuleEffectSpec.from_payload(cast(RuleEffectSpecPayload, effect_payload))
        except RuleIRError as exc:
            raise GameLifecycleError(
                "Shadow of Chaos semantic aura effect payload is invalid."
            ) from exc
        if _effect_sets_shadow_of_chaos_status(effect):
            return True
    return False


def _payload_identifier_list(payload: dict[str, JsonValue], *, key: str) -> tuple[str, ...]:
    values = payload.get(key)
    if not isinstance(values, list):
        raise GameLifecycleError(f"Shadow of Chaos semantic aura payload requires {key}.")
    identifiers: list[str] = []
    for value in values:
        identifiers.append(_validate_identifier(key, value))
    return tuple(identifiers)


def _unit_intersects_deployment_zones(
    *,
    state: GameState,
    unit_instance_id: str,
    player_id: str,
    owner_zone: bool,
) -> bool:
    if state.mission_setup is None or state.battlefield_state is None:
        raise GameLifecycleError("Deployment-zone Shadow check requires battle setup.")
    zones = tuple(
        zone
        for zone in state.mission_setup.deployment_zones
        if (zone.player_id == player_id) is owner_zone
    )
    if not zones:
        raise GameLifecycleError("Deployment-zone Shadow check requires matching zones.")
    for geometry_model in _unit_geometry_models(state=state, unit_instance_id=unit_instance_id):
        if any(
            shapely_backend.base_footprint_intersects_deployment_zone(
                geometry_model.base,
                geometry_model.pose,
                zone,
            )
            for zone in zones
        ):
            return True
    return False


def _unit_intersects_no_mans_land(
    *,
    state: GameState,
    unit_instance_id: str,
) -> bool:
    if state.mission_setup is None:
        raise GameLifecycleError("No Man's Land Shadow check requires MissionSetup.")
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("No Man's Land Shadow check requires battlefield_state.")
    for geometry_model in _unit_geometry_models(state=state, unit_instance_id=unit_instance_id):
        if shapely_backend.base_footprint_intersects_no_mans_land(
            geometry_model.base,
            geometry_model.pose,
            battlefield_bounds=(
                0.0,
                0.0,
                battlefield_state.battlefield_width_inches,
                battlefield_state.battlefield_depth_inches,
            ),
            deployment_zones=state.mission_setup.deployment_zones,
        ):
            return True
    return False


def _unit_within_greater_daemon_terror(
    *,
    state: GameState,
    daemon_army: ArmyDefinition,
    target_rules_unit: RulesUnitView,
) -> bool:
    target_models = _unit_geometry_models(
        state=state,
        unit_instance_id=target_rules_unit.unit_instance_id,
    )
    if not target_models:
        return False
    greater_daemon_units = tuple(
        unit for unit in daemon_army.units if _is_greater_daemon_terror_unit(unit)
    )
    for source_unit in greater_daemon_units:
        for source_model in placed_alive_geometry_models_for_component_unit(
            state=state,
            component_unit_instance_id=source_unit.unit_instance_id,
        ):
            if any(
                _greater_daemon_aura_reaches(source_model, target_model)
                for target_model in target_models
            ):
                return True
    return False


def _greater_daemon_aura_reaches(source: GeometryModel, target: GeometryModel) -> bool:
    return (
        shapely_backend.base_footprint_distance(source.base, source.pose, target.base, target.pose)
        <= 6.0
    )


def _unit_geometry_models(
    *,
    state: GameState,
    unit_instance_id: str,
) -> tuple[GeometryModel, ...]:
    return present_geometry_models_for_rules_unit(
        state=state,
        unit_instance_id=unit_instance_id,
    )


def _no_mans_land_objective_ids(state: GameState) -> tuple[str, ...]:
    if state.mission_setup is None:
        raise GameLifecycleError("No Man's Land objective lookup requires MissionSetup.")
    return _no_mans_land_objective_ids_for_mission(state.mission_setup)


def _no_mans_land_objective_ids_for_mission(mission: MissionSetup) -> tuple[str, ...]:
    return tuple(
        sorted(
            marker.objective_marker_id
            for marker in mission.objective_markers
            if not any(
                zone.contains_point(marker.x_inches, marker.y_inches)
                for zone in mission.deployment_zones
            )
        )
    )


def _opponent_deployment_objective_ids(
    state: GameState,
    *,
    player_id: str,
) -> tuple[str, ...]:
    if state.mission_setup is None:
        raise GameLifecycleError("Opponent deployment objective lookup requires MissionSetup.")
    return _opponent_deployment_objective_ids_for_mission(state.mission_setup, player_id=player_id)


def _opponent_deployment_objective_ids_for_mission(
    mission: MissionSetup,
    *,
    player_id: str,
) -> tuple[str, ...]:
    requested_player_id = _validate_identifier("player_id", player_id)
    opponent_zones = tuple(
        zone for zone in mission.deployment_zones if zone.player_id != requested_player_id
    )
    return tuple(
        sorted(
            marker.objective_marker_id
            for marker in mission.objective_markers
            if any(zone.contains_point(marker.x_inches, marker.y_inches) for zone in opponent_zones)
        )
    )


def _controls_at_least_half(
    *,
    objective_record: ObjectiveControlRecord,
    objective_ids: tuple[str, ...],
    player_id: str,
) -> bool:
    if not objective_ids:
        return False
    controlled = 0
    for objective_id in objective_ids:
        result = objective_record.result_by_objective_id(objective_id)
        if result.status is ObjectiveControlStatus.UNSUPPORTED:
            raise GameLifecycleError("Shadow of Chaos cannot use unsupported objective control.")
        if (
            result.status is ObjectiveControlStatus.CONTROLLED
            and result.controlled_by_player_id == player_id
        ):
            controlled += 1
    return controlled * 2 >= len(objective_ids)


def _roll_d3(
    *,
    context: BattleShockOutcomeContext,
    reason: str,
    roll_type: str,
    actor_id: str,
) -> D3RollResult:
    roll_state = context.dice_manager.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=reason,
            roll_type=roll_type,
            actor_id=actor_id,
        )
    )
    return D3RollResult.from_source_d6_result(roll_state.original_result)


def _opposing_player_id(*, state: GameState, player_id: str) -> str:
    opponent_ids = tuple(sorted(player for player in state.player_ids if player != player_id))
    if len(opponent_ids) != 1:
        raise GameLifecycleError("Daemonic Manifestation healing requires one opposing player.")
    return opponent_ids[0]


def _emit_daemonic_manifestation_unsupported(
    *,
    context: BattleShockOutcomeContext,
    target_rules_unit: RulesUnitView,
    d3_result: D3RollResult,
    source_rule_id: str,
    unsupported_reason: str,
) -> None:
    context.decisions.event_log.append(
        "chaos_daemons_daemonic_manifestation_unsupported",
        {
            "game_id": context.state.game_id,
            "battle_round": context.state.battle_round,
            "phase": context.phase.value,
            "source_rule_id": source_rule_id,
            "battle_shock_result_id": context.result.result_id,
            "unit_instance_id": target_rules_unit.unit_instance_id,
            "unsupported_reason": _validate_identifier(
                "unsupported_reason",
                unsupported_reason,
            ),
            "d3_result": validate_json_value(d3_result.to_payload()),
        },
    )


def _emit_daemonic_manifestation_no_effect(
    *,
    context: BattleShockOutcomeContext,
    target_rules_unit: RulesUnitView,
    d3_result: D3RollResult,
    source_rule_id: str,
    no_effect_reason: str,
) -> None:
    context.decisions.event_log.append(
        "chaos_daemons_daemonic_manifestation_no_effect",
        {
            "game_id": context.state.game_id,
            "battle_round": context.state.battle_round,
            "phase": context.phase.value,
            "source_rule_id": source_rule_id,
            "battle_shock_result_id": context.result.result_id,
            "unit_instance_id": target_rules_unit.unit_instance_id,
            "no_effect_reason": _validate_identifier("no_effect_reason", no_effect_reason),
            "d3_result": validate_json_value(d3_result.to_payload()),
        },
    )


def _eligible_destroyed_non_character_model_ids(
    *,
    state: GameState,
    rules_unit: RulesUnitView,
) -> tuple[str, ...]:
    if state.battlefield_state is None:
        raise GameLifecycleError("Destroyed model lookup requires battlefield_state.")
    removed_ids = set(state.battlefield_state.removed_model_ids)
    character_model_ids = set(rules_unit.character_model_ids(rules_unit.own_models))
    for component in rules_unit.components:
        if unit_has_keyword(component.unit, "CHARACTER"):
            character_model_ids.update(
                model.model_instance_id for model in component.unit.own_models
            )
    return tuple(
        sorted(
            model.model_instance_id
            for model in rules_unit.own_models
            if not model.is_alive
            and model.model_instance_id in removed_ids
            and model.model_instance_id not in character_model_ids
        )
    )


def _is_greater_daemon_terror_unit(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Greater Daemon terror lookup requires UnitInstance.")
    return any(
        ability.source_kind is CatalogAbilitySourceKind.DATASHEET
        and ability.ability_id in chaos_daemons_datasheets.GREATER_DAEMON_SHADOW_AURA_ABILITY_IDS
        for ability in unit.datasheet_abilities
    )


def unit_has_keyword(unit: UnitInstance, keyword: str) -> bool:
    canonical = _canonical_keyword(keyword)
    return any(_canonical_keyword(stored) == canonical for stored in unit.keywords)


def rules_unit_has_keyword(rules_unit: RulesUnitView, keyword: str) -> bool:
    canonical = _canonical_keyword(keyword)
    return any(_canonical_keyword(stored) == canonical for stored in rules_unit.keywords)


def _rules_unit_has_faction_keyword(rules_unit: RulesUnitView, keyword: str) -> bool:
    canonical = _canonical_keyword(keyword)
    return any(_canonical_keyword(stored) == canonical for stored in rules_unit.faction_keywords)


def _army_for_player(*, state: GameState, player_id: str) -> ArmyDefinition:
    requested_player_id = _validate_identifier("player_id", player_id)
    for army in state.army_definitions:
        if army.player_id == requested_player_id:
            return army
    raise GameLifecycleError("Chaos Daemons army rule player army is unknown.")


def _chaos_daemons_armies(state: GameState) -> tuple[ArmyDefinition, ...]:
    return tuple(
        army
        for army in state.army_definitions
        if army.detachment_selection.faction_id == CHAOS_DAEMONS_FACTION_ID
    )


def _validate_identifier_tuple(field_name: str, value: object) -> tuple[str, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    identifiers: list[str] = []
    seen: set[str] = set()
    for item in cast(tuple[object, ...], value):
        identifier = _validate_identifier(f"{field_name} value", item)
        if identifier in seen:
            raise GameLifecycleError(f"{field_name} must not contain duplicates.")
        seen.add(identifier)
        identifiers.append(identifier)
    return tuple(identifiers)


_validate_identifier = IdentifierValidator(GameLifecycleError)
