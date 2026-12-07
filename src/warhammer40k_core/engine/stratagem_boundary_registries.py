"""Compose shared Stratagem candidates at source-declared phase boundaries."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial

from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.command_phase_start_hooks import (
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
    CommandPhaseStartHookRegistry,
)
from warhammer40k_core.engine.command_phase_start_sequencing import command_start_timing_context
from warhammer40k_core.engine.faction_content.stratagem_record_merge import (
    combine_stratagem_indexes_with_runtime_overrides,
)
from warhammer40k_core.engine.fight_phase_start_hooks import (
    FightPhaseStartHookBinding,
    FightPhaseStartHookRegistry,
    FightPhaseStartRequestContext,
)
from warhammer40k_core.engine.geometric_phase_end_stratagems import (
    phase_end_edge_band_stratagem_candidates,
)
from warhammer40k_core.engine.movement_phase_end_sequencing import with_movement_end_rules
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartHookRegistry,
    ShootingPhaseStartRequestContext,
)
from warhammer40k_core.engine.stratagem_catalog import eleventh_edition_stratagem_index
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.stratagem_timing_candidates import (
    COMMAND_START_OBJECTIVE_STRATAGEMS_HOOK_ID,
    COMMAND_START_OBJECTIVE_STRATAGEMS_SOURCE_ID,
    FIGHT_START_STRATAGEM_KEY,
    is_command_start_objective_stratagem,
    stratagem_timing_candidates,
)
from warhammer40k_core.engine.stratagems import (
    StratagemCatalogIndex,
    StratagemCatalogRecord,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_generic_metadata import DECLARE_FIGHT_END_STRATAGEM_WINDOW
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionHookRegistry
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import (
    TurnEndHookBinding,
    TurnEndHookRegistry,
    TurnEndRequestContext,
)


def with_fight_start_stratagems(
    start: FightPhaseStartHookRegistry,
    *,
    stratagems: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> FightPhaseStartHookRegistry:
    indexes = {
        player: StratagemCatalogIndex.from_records(
            tuple(
                record
                for record in index.records_for(TimingTriggerKind.START_PHASE)
                if _is_fight_start_stratagem(record)
            )
        )
        for player, index in stratagems.items()
    }
    if not any(index.records_for(TimingTriggerKind.START_PHASE) for index in indexes.values()):
        return start
    return FightPhaseStartHookRegistry.from_bindings(
        (
            *start.bindings,
            FightPhaseStartHookBinding(
                hook_id="core-rules:fight-start-stratagems",
                source_id="core-rules-lifecycle-timing",
                candidate_handler=partial(_fight_start_candidates, indexes=indexes, costs=costs),
            ),
        )
    )


def _is_fight_start_stratagem(record: StratagemCatalogRecord) -> bool:
    definition = record.definition
    payload = definition.effect_payload
    return (
        not record.disabled
        and definition.timing.phase is BattlePhase.FIGHT
        and definition.target_spec.enumerable
        and isinstance(payload, dict)
        and payload.get(FIGHT_START_STRATAGEM_KEY) is True
    )


def _fight_start_candidates(
    context: FightPhaseStartRequestContext,
    *,
    indexes: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    window = phase_start_context(context.state).timing_window
    return tuple(
        candidate
        for player, index in indexes.items()
        for candidate in stratagem_timing_candidates(
            state=context.state,
            decisions=context.decisions,
            index=index,
            context=StratagemEligibilityContext.from_state(
                state=context.state,
                player_id=player,
                trigger_kind=TimingTriggerKind.START_PHASE,
                timing_window_id=window.window_id,
            ),
            cost_modifiers=costs,
            requested_event_type="phase_start_stratagem_requested",
        )
    )


def with_stratagem_boundary_rules(
    end: TurnEndHookRegistry,
    start: ShootingPhaseStartHookRegistry,
    *,
    abilities: Mapping[str, AbilityCatalogIndex],
    stratagems: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
    shooting_target_restriction_hooks: ShootingTargetRestrictionHookRegistry | None = None,
) -> tuple[TurnEndHookRegistry, ShootingPhaseStartHookRegistry]:
    indexes = {
        player: combine_stratagem_indexes_with_runtime_overrides(
            base_indexes=(eleventh_edition_stratagem_index(),),
            runtime_indexes=(index,),
        )
        for player, index in stratagems.items()
    }
    end = TurnEndHookRegistry.from_bindings(
        (
            *end.bindings,
            TurnEndHookBinding(
                hook_id="core-rules:phase-end-edge-band-stratagems",
                source_id="core-rules-lifecycle-timing",
                trigger_kind=TimingTriggerKind.END_PHASE,
                candidate_handler=partial(
                    phase_end_edge_band_stratagem_candidates,
                    indexes=stratagems,
                    costs=costs,
                ),
            ),
        )
    )
    movement_end = with_movement_end_rules(
        end,
        abilities=abilities,
        stratagems=stratagems,
        costs=costs,
        shooting_target_restriction_hooks=shooting_target_restriction_hooks,
    )
    fight_indexes = {
        player: StratagemCatalogIndex.from_records(
            tuple(
                record
                for record in index.records_for(TimingTriggerKind.END_PHASE)
                if not record.disabled
                and record.definition.timing.phase is BattlePhase.FIGHT
                and isinstance(payload := record.definition.effect_payload, dict)
                and payload.get(DECLARE_FIGHT_END_STRATAGEM_WINDOW) is True
            )
        )
        for player, index in indexes.items()
    }
    if any(index.all_records() for index in fight_indexes.values()):
        movement_end = TurnEndHookRegistry.from_bindings(
            (
                *movement_end.bindings,
                TurnEndHookBinding(
                    hook_id="core-rules:fight-end-stratagems",
                    source_id="core-rules-lifecycle-timing",
                    trigger_kind=TimingTriggerKind.END_PHASE,
                    candidate_handler=partial(
                        fight_end_candidates, indexes=fight_indexes, costs=costs
                    ),
                ),
            )
        )
    return (
        movement_end,
        ShootingPhaseStartHookRegistry.from_bindings(
            (
                *start.bindings,
                ShootingPhaseStartHookBinding(
                    hook_id="core-rules:shooting-start-stratagems",
                    source_id="core-rules-lifecycle-timing",
                    candidate_handler=partial(
                        shooting_start_candidates, indexes=indexes, costs=costs
                    ),
                ),
            )
        ),
    )


def fight_end_candidates(
    context: TurnEndRequestContext,
    *,
    indexes: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    if context.completed_phase is not BattlePhase.FIGHT:
        return ()
    state = context.state
    return tuple(
        candidate
        for player in state.player_ids
        for candidate in stratagem_timing_candidates(
            state=state,
            decisions=context.decisions,
            index=indexes[player],
            context=StratagemEligibilityContext.from_state(
                state=state,
                player_id=player,
                trigger_kind=TimingTriggerKind.END_PHASE,
                timing_window_id=f"end-fight:{state.battle_round}:{state.active_player_id}:{player}",
            ),
            cost_modifiers=costs,
            requested_event_type="end_fight_stratagem_requested",
        )
    )


def with_command_start_objective_stratagems(
    start: CommandPhaseStartHookRegistry,
    *,
    stratagems: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> CommandPhaseStartHookRegistry:
    indexes = {
        player: StratagemCatalogIndex.from_records(
            tuple(
                record
                for record in index.records_for(TimingTriggerKind.START_PHASE)
                if not record.disabled and is_command_start_objective_stratagem(record)
            )
        )
        for player, index in stratagems.items()
    }
    if not any(index.records_for(TimingTriggerKind.START_PHASE) for index in indexes.values()):
        return start
    return CommandPhaseStartHookRegistry.from_bindings(
        (
            *start.bindings,
            CommandPhaseStartHookBinding(
                hook_id=COMMAND_START_OBJECTIVE_STRATAGEMS_HOOK_ID,
                source_id=COMMAND_START_OBJECTIVE_STRATAGEMS_SOURCE_ID,
                candidate_handler=partial(
                    command_start_stratagem_candidates, indexes=indexes, costs=costs
                ),
            ),
        )
    )


def command_start_stratagem_candidates(
    context: CommandPhaseStartEffectContext,
    *,
    indexes: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    window = command_start_timing_context(
        context.state,
        battle_round=context.state.battle_round,
        active_player_id=context.active_player_id,
    ).timing_window
    return tuple(
        candidate
        for player in context.state.player_ids
        for candidate in stratagem_timing_candidates(
            state=context.state,
            decisions=context.decisions,
            index=indexes[player],
            context=StratagemEligibilityContext.from_state(
                state=context.state,
                player_id=player,
                trigger_kind=TimingTriggerKind.START_PHASE,
                timing_window_id=window.window_id,
            ),
            cost_modifiers=costs,
            requested_event_type="phase_start_stratagem_requested",
        )
    )


def shooting_start_candidates(
    context: ShootingPhaseStartRequestContext,
    *,
    indexes: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    window = phase_start_context(context.state).timing_window
    return tuple(
        candidate
        for player in context.state.player_ids
        for candidate in stratagem_timing_candidates(
            state=context.state,
            decisions=context.decisions,
            index=indexes[player],
            context=StratagemEligibilityContext.from_state(
                state=context.state,
                player_id=player,
                trigger_kind=TimingTriggerKind.START_PHASE,
                timing_window_id=window.window_id,
            ),
            cost_modifiers=costs,
            requested_event_type="phase_start_stratagem_requested",
        )
    )
