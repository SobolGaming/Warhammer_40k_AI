from __future__ import annotations

from collections.abc import Mapping

from warhammer40k_core.engine.boundary_sequencing import boundary_context
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.reserves import BattlefieldEdge, model_wholly_within_any_edge_band
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.stratagem_timing_candidates import stratagem_timing_candidates
from warhammer40k_core.engine.stratagems import StratagemCatalogIndex, StratagemEligibilityContext
from warhammer40k_core.engine.stratagems_generic_metadata import (
    PHASE_END_EDGE_BAND_KEY,
    PHASE_END_EDGE_BAND_UNIT_IDS_KEY,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext


def phase_end_edge_band_stratagem_candidates(
    context: TurnEndRequestContext,
    *,
    indexes: Mapping[str, StratagemCatalogIndex],
    costs: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    trigger = TimingTriggerKind.END_PHASE
    candidates: list[TimingRuleCandidate] = []
    for player_id, index in indexes.items():
        for record in index.records_for(trigger):
            payload = record.definition.effect_payload
            if (
                record.disabled
                or record.definition.timing.phase is not context.completed_phase
                or not isinstance(payload, dict)
                or PHASE_END_EDGE_BAND_KEY not in payload
            ):
                continue
            if (
                payload.get("requires_opponent_turn") is True
                and player_id == state.active_player_id
            ):
                continue
            band = payload[PHASE_END_EDGE_BAND_KEY]
            if not isinstance(band, dict):
                raise GameLifecycleError("Phase-end edge band requires geometry distances.")
            edge = band.get("edge_distance_inches")
            enemy = band.get("enemy_exclusion_inches")
            if type(edge) is not int or type(enemy) is not int or min(edge, enemy) < 1:
                raise GameLifecycleError("Phase-end edge band distances must be positive integers.")
            targets = _edge_band_target_ids(
                context, player_id=player_id, edge_distance=edge, enemy_distance=enemy
            )
            if not targets:
                continue
            candidates.extend(
                stratagem_timing_candidates(
                    state=state,
                    decisions=context.decisions,
                    index=StratagemCatalogIndex.from_records((record,)),
                    context=StratagemEligibilityContext.from_state(
                        state=state,
                        player_id=player_id,
                        trigger_kind=trigger,
                        timing_window_id=boundary_context(state, trigger).timing_window.window_id,
                        trigger_payload={PHASE_END_EDGE_BAND_UNIT_IDS_KEY: targets},
                    ),
                    cost_modifiers=costs,
                    requested_event_type="phase_end_stratagem_requested",
                )
            )
    return tuple(candidates)


def _edge_band_target_ids(
    context: TurnEndRequestContext,
    *,
    player_id: str,
    edge_distance: float,
    enemy_distance: float,
) -> list[JsonValue]:
    state = context.state
    battlefield = state.battlefield_state
    if battlefield is None:
        return []
    units = tuple(
        (
            view,
            placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=view.unit_instance_id
            ),
        )
        for view in rules_unit_views_from_armies(armies=tuple(state.army_definitions))
        if view.alive_models()
    )
    enemies = tuple(
        model for view, models in units if view.owner_player_id != player_id for model in models
    )
    return [
        view.unit_instance_id
        for view, models in units
        if view.owner_player_id == player_id
        and models
        and all(
            model_wholly_within_any_edge_band(
                model,
                edges=tuple(BattlefieldEdge),
                distance_inches=edge_distance,
                battlefield_width_inches=battlefield.battlefield_width_inches,
                battlefield_depth_inches=battlefield.battlefield_depth_inches,
            )
            and not any(
                model.rules_horizontal_distance_to(enemy) <= enemy_distance for enemy in enemies
            )
            for model in models
        )
    ]
