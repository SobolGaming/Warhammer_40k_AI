from __future__ import annotations

from warhammer40k_core.core.dice import DiceExpression
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.event_log import canonical_json
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlRecord,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.objective_geometry import measure_rules_unit_to_objective
from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.sticky_objective_control import (
    PhaseEndObjectiveControlContext,
    PhaseEndObjectiveControlHookBinding,
    StickyObjectiveControlState,
    apply_sticky_objective_control,
)
from warhammer40k_core.engine.unit_move_completed_hooks import (
    UnitMoveCompletedContext,
    UnitMoveCompletedMortalWoundEffect,
    UnitMoveCompletedMortalWoundHookBinding,
)

CONTRIBUTION_ID = "warhammer_40000_11th:aeldari:detachment:corsair_coterie:rule:scaffold"
SOURCE_RULE_ID = "phase17g:aeldari:corsair-coterie:relentless-raiders"
RELENTLESS_RAIDERS_HOOK_ID = (
    "warhammer_40000_11th:aeldari:detachment:corsair_coterie:relentless_raiders"
)
VOID_THIEVES_HOOK_ID = "warhammer_40000_11th:aeldari:detachment:corsair_coterie:void_thieves"
CORSAIR_COTERIE_DETACHMENT_ID = "corsair-coterie"
RELENTLESS_RAIDERS_EFFECT_KIND = "aeldari_corsair_coterie_relentless_raiders"
VOID_THIEVES_EFFECT_KIND = "aeldari_corsair_coterie_void_thieves"
ANHRATHE = "ANHRATHE"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        unit_move_completed_mortal_wound_hook_bindings=(
            UnitMoveCompletedMortalWoundHookBinding(
                hook_id=RELENTLESS_RAIDERS_HOOK_ID,
                source_id=SOURCE_RULE_ID,
                handler=relentless_raiders_mortal_wound_effects,
            ),
        ),
        phase_end_objective_control_hook_bindings=(
            PhaseEndObjectiveControlHookBinding(
                hook_id=VOID_THIEVES_HOOK_ID,
                source_id=SOURCE_RULE_ID,
                handler=void_thieves_sticky_states,
            ),
        ),
    )


def relentless_raiders_mortal_wound_effects(
    context: UnitMoveCompletedContext,
) -> tuple[UnitMoveCompletedMortalWoundEffect, ...]:
    if type(context) is not UnitMoveCompletedContext:
        raise GameLifecycleError("Relentless Raiders requires a movement completion context.")
    if context.movement_action not in {"normal_move", "advance", "fall_back", "charge_move"}:
        return ()
    state = context.state
    record = next(
        (
            row
            for row in reversed(state.objective_control_records)
            if row.timing in {ObjectiveControlTiming.PHASE_END, ObjectiveControlTiming.TURN_END}
        ),
        None,
    )
    if record is None:
        return ()
    corsair_players = {
        army.player_id
        for army in state.army_definitions
        if army.player_id != context.triggering_player_id and _army_has_corsair_coterie(army)
    }
    if not corsair_players:
        return ()
    objective_owners = {
        result.objective_id: result.controlled_by_player_id
        for result in record.results
        if result.controlled_by_player_id in corsair_players
    }
    if not objective_owners:
        return ()
    scenario = battlefield_scenario_for_state(state=state)
    moving_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=context.triggering_unit_instance_id,
    )
    effects: list[UnitMoveCompletedMortalWoundEffect] = []
    for objective in mission_objective_geometries(state):
        owner = objective_owners.get(objective.objective_id)
        if owner is None:
            continue
        if any(
            measurement.within_control_range
            for measurement in measure_rules_unit_to_objective(
                scenario=scenario, rules_unit=moving_unit, objective=objective
            )
        ):
            effects.append(
                UnitMoveCompletedMortalWoundEffect(
                    hook_id=RELENTLESS_RAIDERS_HOOK_ID,
                    source_id=SOURCE_RULE_ID,
                    source_rule_id=SOURCE_RULE_ID,
                    target_unit_instance_id=moving_unit.unit_instance_id,
                    target_player_id=context.triggering_player_id,
                    rolling_player_id=owner,
                    trigger_event_id=context.trigger_event_id,
                    roll_threshold=2,
                    mortal_wounds_expression=DiceExpression(quantity=1, sides=3),
                    replay_payload={
                        "effect_kind": RELENTLESS_RAIDERS_EFFECT_KIND,
                        "detachment_id": CORSAIR_COTERIE_DETACHMENT_ID,
                        "objective_id": objective.objective_id,
                        "controlling_player_id": owner,
                        "triggering_player_id": context.triggering_player_id,
                        "triggering_unit_instance_id": context.triggering_unit_instance_id,
                        "trigger_event_id": context.trigger_event_id,
                        "movement_action": context.movement_action,
                    },
                )
            )
    return tuple(
        sorted(
            effects,
            key=lambda effect: (
                effect.target_unit_instance_id,
                canonical_json(effect.replay_payload),
            ),
        )
    )


def void_thieves_sticky_states(
    context: PhaseEndObjectiveControlContext,
) -> tuple[StickyObjectiveControlState, ...]:
    if type(context) is not PhaseEndObjectiveControlContext:
        raise GameLifecycleError("Void Thieves requires a phase-end objective context.")
    record = _objective_control_record_for_state(
        state_context=context.state,
        completed_phase=context.completed_phase,
        ruleset_descriptor=context.state.runtime_ruleset_descriptor(),
        runtime_modifier_registry=context.runtime_modifier_registry,
    )
    if record is None:
        return ()
    states: list[StickyObjectiveControlState] = []
    for army in context.state.army_definitions:
        if not _army_has_corsair_coterie(army):
            continue
        states.extend(_void_thieves_states_for_army(context=context, army=army, record=record))
    return tuple(sorted(states, key=lambda state: state.state_id))


def _void_thieves_states_for_army(
    *,
    context: PhaseEndObjectiveControlContext,
    army: ArmyDefinition,
    record: ObjectiveControlRecord,
) -> tuple[StickyObjectiveControlState, ...]:
    anhrathe_units = tuple(
        unit
        for unit in placed_alive_rules_unit_views(state=context.state)
        if unit.owner_player_id == army.player_id and ANHRATHE in unit.keywords
    )
    states: list[StickyObjectiveControlState] = []
    for result in record.results:
        if result.controlled_by_player_id != army.player_id:
            continue
        contributors = {contribution.unit_instance_id for contribution in result.contributors}
        for unit in anhrathe_units:
            contributing_components = contributors.intersection(unit.component_unit_instance_ids)
            if not contributing_components:
                continue
            # Sticky state identifies its physical witness, while one rules unit triggers it.
            witness_unit_id = min(contributing_components)
            unit_instance_id = unit.unit_instance_id
            states.append(
                StickyObjectiveControlState(
                    state_id=(
                        f"void-thieves:{context.state.game_id}:"
                        f"round-{context.state.battle_round:02d}:"
                        f"{_active_player_id(context)}:{context.completed_phase.value}:"
                        f"{result.objective_id}:{unit_instance_id}"
                    ),
                    game_id=context.state.game_id,
                    player_id=army.player_id,
                    objective_id=result.objective_id,
                    source_rule_id=SOURCE_RULE_ID,
                    source_event_id=(
                        f"void-thieves-phase-end:{context.state.game_id}:"
                        f"round-{context.state.battle_round:02d}:"
                        f"{_active_player_id(context)}:{context.completed_phase.value}"
                    ),
                    battle_round=context.state.battle_round,
                    phase=context.completed_phase.value,
                    active_player_id=_active_player_id(context),
                    originating_unit_instance_id=witness_unit_id,
                    destroyed_unit_instance_id=witness_unit_id,
                    replay_payload={
                        "effect_kind": VOID_THIEVES_EFFECT_KIND,
                        "detachment_id": CORSAIR_COTERIE_DETACHMENT_ID,
                        "objective_id": result.objective_id,
                        "originating_unit_instance_id": witness_unit_id,
                        "rules_unit_instance_id": unit_instance_id,
                        "controlling_player_id": army.player_id,
                        "required_keyword": ANHRATHE,
                    },
                )
            )
    return tuple(sorted(states, key=lambda state: state.state_id))


def _objective_control_record_for_state(
    *,
    state_context: object,
    completed_phase: BattlePhase,
    ruleset_descriptor: RulesetDescriptor,
    runtime_modifier_registry: RuntimeModifierRegistry,
) -> ObjectiveControlRecord | None:
    from warhammer40k_core.engine.game_state import GameState

    if type(state_context) is not GameState:
        raise GameLifecycleError("Corsair Coterie objective control requires GameState.")
    if type(completed_phase) is not BattlePhase:
        raise GameLifecycleError("Corsair Coterie objective control requires BattlePhase.")
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Corsair Coterie objective control requires RulesetDescriptor.")
    if type(runtime_modifier_registry) is not RuntimeModifierRegistry:
        raise GameLifecycleError(
            "Corsair Coterie objective control requires RuntimeModifierRegistry."
        )
    if state_context.mission_setup is None or state_context.battlefield_state is None:
        return None
    record = resolve_objective_control(
        ObjectiveControlContext.from_game_state(
            state_context,
            timing=ObjectiveControlTiming.PHASE_END,
            phase=completed_phase,
            ruleset_descriptor=ruleset_descriptor,
            runtime_modifier_registry=runtime_modifier_registry,
        )
    )
    return apply_sticky_objective_control(
        record=record,
        states=tuple(state_context.sticky_objective_control_states),
    )


def _army_has_corsair_coterie(army: ArmyDefinition) -> bool:
    if type(army) is not ArmyDefinition:
        raise GameLifecycleError("Corsair Coterie requires ArmyDefinition.")
    return CORSAIR_COTERIE_DETACHMENT_ID in army.detachment_selection.detachment_ids


def _active_player_id(context: PhaseEndObjectiveControlContext) -> str:
    active_player_id = context.state.active_player_id
    if active_player_id is None:
        raise GameLifecycleError("Corsair Coterie requires an active player.")
    return active_player_id
