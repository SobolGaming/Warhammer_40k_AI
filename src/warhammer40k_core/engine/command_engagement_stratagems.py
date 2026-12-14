"""Command-phase Stratagem windows and their serial proximity tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battle_shock_stratagem_authority import (
    historical_stratagem_generic_rule_execution_result,
)
from warhammer40k_core.engine.command_shock_radius import (
    RADIUS,
    SOURCES,
    previous_turn_sources,
    radius_targets,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.rule_trigger_state import rule_trigger_history
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.engine.stratagem_use_history_authority import (
    FiniteStratagemUseHistoryAuthority,
    validate_stratagem_use_history,
)
from warhammer40k_core.engine.stratagems import (
    StratagemEligibilityContext,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
    stratagem_use_options_from_index,
    stratagem_window_declined_for_context,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    COMMAND_ENGAGEMENT_TARGETS_CONTEXT_KEY,
    FORCES_ENGAGED_ENEMY_BATTLE_SHOCK_KEY,
    command_engagement_stratagem,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_test_service import BattleShockTestRuntime
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
    from warhammer40k_core.engine.stratagems import StratagemCatalogIndex, StratagemUseRecord


def advance_command_engagement_stratagems(
    *,
    state: GameState,
    decisions: DecisionController,
    index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
    battle_shock_runtime: BattleShockTestRuntime,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.stratagems import StratagemCatalogIndex

    records = tuple(
        record
        for record in index.records_for(TimingTriggerKind.DURING_PHASE)
        if record.definition.timing.phase is BattlePhase.COMMAND
        and not record.disabled
        and command_engagement_stratagem(record.definition.effect_payload)
    )
    if not records:
        return None
    active = state.active_player_id
    if active is None:
        raise GameLifecycleError("Command engagement Stratagem requires a turn owner.")
    uses = tuple(
        use
        for use in state.stratagem_use_records
        if use.battle_round == state.battle_round
        and use.active_player_id == active
        and use.phase is BattlePhase.COMMAND
        and use.effects_resolved
        and command_engagement_stratagem(use.effect_payload)
    )
    for use in uses:
        status = _resume_engagement_tests(
            state=state, decisions=decisions, use=use, battle_shock_runtime=battle_shock_runtime
        )
        if status is not None:
            return status

    for player_id in state.player_ids:
        if player_id == active:
            continue
        # The phase handler combines the catalogs of both players. Only attach
        # source evidence to a window for the army that can actually use it.
        army = state.army_definition_for_player(player_id)
        own = tuple(
            record
            for record in records
            if record.detachment_id is None
            or (
                army is not None
                and record.detachment_id in army.detachment_selection.detachment_ids
            )
        )
        if not own:
            continue
        radii = {
            radius
            for record in own
            if isinstance(payload := record.definition.effect_payload, dict)
            and type(radius := payload.get(RADIUS)) is int
        }
        if len(radii) > 1:
            raise GameLifecycleError("Command windows require a single radius per target snapshot.")
        scoped_index = StratagemCatalogIndex.from_records(own)
        context = StratagemEligibilityContext.from_state(
            state=state,
            player_id=player_id,
            trigger_kind=TimingTriggerKind.DURING_PHASE,
            timing_window_id=(
                f"command:{state.game_id}:{state.battle_round}:{active}:"
                f"{player_id}:engagement-stratagems"
            ),
        )
        if any(use.player_id == player_id for use in uses) or stratagem_window_declined_for_context(
            decisions=decisions, context=context
        ):
            continue
        extra: dict[str, JsonValue] = {}
        if radii:
            sources = previous_turn_sources(
                state, player_id, decisions.event_log.records, decisions.records
            )
            if not sources and len(own) == 1:
                continue
            extra[SOURCES] = list(sources)
            extra[RADIUS] = {
                uid: list(radius_targets(state, uid, next(iter(radii)))) for uid in sources
            }
        snapshot: dict[str, JsonValue] = {
            unit.unit_instance_id: list(
                current_physically_engaged_enemy_rules_unit_ids(
                    state=state, unit_instance_id=unit.unit_instance_id
                )
            )
            for unit in placed_alive_rules_unit_views(state=state)
            if unit.owner_player_id == player_id
        }
        context = StratagemEligibilityContext.from_state(
            state=state,
            player_id=player_id,
            trigger_kind=TimingTriggerKind.DURING_PHASE,
            timing_window_id=context.timing_window_id,
            trigger_payload={COMMAND_ENGAGEMENT_TARGETS_CONTEXT_KEY: snapshot, **extra},
        )
        options = stratagem_use_options_from_index(
            state=state,
            index=scoped_index,
            context=context,
            stratagem_cost_modifier_registry=cost_modifiers,
        )
        if not options:
            continue
        request = create_stratagem_use_decision_request(
            state=state, context=context, options=(*options, stratagem_decline_option())
        )
        decisions.request_decision(request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage,
            decision_request=request,
            payload={"phase": BattlePhase.COMMAND.value, "phase_body_status": "stratagem_pending"},
        )
    return None


def _resume_engagement_tests(
    *,
    state: GameState,
    decisions: DecisionController,
    use: StratagemUseRecord,
    battle_shock_runtime: BattleShockTestRuntime,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.stratagems_generic_rule_ir_runtime import (
        resolve_generic_rule_ir_battle_shock_target,
    )

    source_use = validate_json_value(use.to_payload())
    completed = {
        request_id
        for event in decisions.event_log.records
        if event.event_type == "battle_shock_test_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("source_stratagem_use") == source_use
        and isinstance(result := event.payload.get("battle_shock_result"), dict)
        and isinstance(request := result.get("request"), dict)
        and type(request_id := request.get("request_id")) is str
    }
    remaining = tuple(
        unit_id
        for unit_id in use.affected_unit_instance_ids
        if unit_id not in use.targeted_unit_instance_ids
        and f"{use.use_id}:battle-shock:{unit_id}" not in completed
    )
    if not remaining:
        return None
    history = validate_stratagem_use_history(
        state=state,
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
        use_record=use,
        mutation_index=len(decisions.event_log.records),
    )
    if not isinstance(history, FiniteStratagemUseHistoryAuthority):
        raise GameLifecycleError("Command engagement Stratagem requires a recorded finite target.")
    (effect,) = (
        effect
        for effect in historical_stratagem_generic_rule_execution_result(
            state=state, history=history
        ).effect_payloads
        if isinstance(produced := effect.get("effect"), dict)
        and isinstance(parameters := produced.get("parameters"), list)
        and (
            {"key": FORCES_ENGAGED_ENEMY_BATTLE_SHOCK_KEY, "value": True} in parameters
            or any(isinstance(p, dict) and p.get("key") == RADIUS for p in parameters)
        )
    )
    for unit_id in remaining:
        execution = resolve_generic_rule_ir_battle_shock_target(
            state=state,
            decisions=decisions,
            context=history.context,
            use_record=use,
            effect_payload=effect,
            target_unit_id=unit_id,
            battle_shock_runtime=battle_shock_runtime,
        )
        if execution.resolution.pending_status is not None:
            return execution.resolution.pending_status
        if rule_trigger_history(decisions).ready():
            return LifecycleStatus.advanced(
                stage=state.stage,
                payload={"phase": BattlePhase.COMMAND.value, "deferred_rules_ready": True},
            )
    return None
