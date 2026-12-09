"""Catalog-driven Stratagem occurrences after a unit completes a move."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext

if TYPE_CHECKING:
    from warhammer40k_core.engine.stratagems import StratagemCatalogIndex


def charge_move_stratagem_candidates(
    context: UnitMoveCompletedContext,
    *,
    stratagem_index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    from warhammer40k_core.engine.stratagem_timing_candidates import stratagem_timing_candidates
    from warhammer40k_core.engine.stratagems import (
        ENGAGED_ENEMY_UNIT_EFFECT_SELECTION_KIND,
        ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY,
        StratagemEligibilityContext,
    )

    if (
        context.completed_phase is not BattlePhase.CHARGE
        or context.movement_action != "charge_move"
    ):
        return ()
    decisions = context.decisions
    if decisions is None:
        raise GameLifecycleError("Charge completion Stratagems require decisions.")
    trigger_payload: dict[str, JsonValue] = {
        "triggering_unit_instance_id": context.triggering_unit_instance_id,
        "trigger_event_id": context.trigger_event_id,
    }
    if any(
        not record.disabled
        and isinstance(payload := record.definition.effect_payload, dict)
        and payload.get("effect_selection_kind") == ENGAGED_ENEMY_UNIT_EFFECT_SELECTION_KIND
        for record in stratagem_index.records_for(TimingTriggerKind.AFTER_UNIT_ENDS_CHARGE_MOVE)
    ):
        endpoint = context.trigger_event_payload.get("endpoint_witness")
        if not isinstance(endpoint, dict):
            raise GameLifecycleError("Charge completion lacks its endpoint witness.")
        engaged = endpoint.get("engaged_target_unit_instance_ids")
        if not isinstance(engaged, list) or any(
            type(target_id) is not str for target_id in engaged
        ):
            raise GameLifecycleError("Charge completion engagement inventory is invalid.")
        trigger_payload[ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY] = engaged
    return stratagem_timing_candidates(
        state=context.state,
        decisions=decisions,
        index=stratagem_index,
        context=StratagemEligibilityContext.from_state(
            state=context.state,
            player_id=context.triggering_player_id,
            trigger_kind=TimingTriggerKind.AFTER_UNIT_ENDS_CHARGE_MOVE,
            timing_window_id=f"charge-move-completed:{context.trigger_event_id}",
            trigger_payload=trigger_payload,
        ),
        cost_modifiers=cost_modifiers,
        requested_event_type="move_completed_stratagem_window_opened",
    )


def enemy_fall_back_move_stratagem_candidates(
    context: UnitMoveCompletedContext,
    *,
    stratagem_index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    from warhammer40k_core.engine.stratagem_timing_candidates import stratagem_timing_candidates
    from warhammer40k_core.engine.stratagems import StratagemEligibilityContext
    from warhammer40k_core.engine.stratagems_model import (
        CANONICAL_ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID,
        ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY,
        FALL_BACK_UNIT_CONTEXT_KEY,
        StratagemCatalogIndex,
    )

    state = context.state
    trigger = TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_MOVE
    if (
        context.completed_phase is not BattlePhase.MOVEMENT
        or context.movement_action != "fall_back"
        or context.triggering_player_id != state.active_player_id
    ):
        return ()
    records = tuple(
        record
        for record in stratagem_index.records_for(trigger)
        if record.definition.target_spec.target_policy_id
        == CANONICAL_ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID
    )
    if not records:
        return ()
    decisions = context.decisions
    if decisions is None:
        raise GameLifecycleError("Fall Back completion Stratagems require decisions.")
    engagement = context.trigger_event_payload.get("start_engaged_enemy_unit_instance_ids")
    if not isinstance(engagement, list) or any(
        not isinstance(unit_id, str) or not unit_id for unit_id in engagement
    ):
        raise GameLifecycleError("Fall Back completion lacks its starting engagement evidence.")
    if not engagement:
        return ()
    fall_back_index = StratagemCatalogIndex.from_records(records)
    return tuple(
        candidate
        for player_id in state.player_ids
        if player_id != context.triggering_player_id
        for candidate in stratagem_timing_candidates(
            state=state,
            decisions=decisions,
            index=fall_back_index,
            context=StratagemEligibilityContext.from_state(
                state=state,
                player_id=player_id,
                trigger_kind=trigger,
                timing_window_id=f"enemy-fall-back-completed:{context.trigger_event_id}",
                trigger_payload={
                    FALL_BACK_UNIT_CONTEXT_KEY: context.triggering_unit_instance_id,
                    ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY: engagement,
                    "fall_back_completion_event_id": context.trigger_event_id,
                },
            ),
            cost_modifiers=cost_modifiers,
            requested_event_type="move_completed_stratagem_window_opened",
        )
    )


def enemy_move_range_stratagem_candidates(
    context: UnitMoveCompletedContext,
    *,
    stratagem_index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
) -> tuple[TimingRuleCandidate, ...]:
    """Offer paid reactions whose targets are near the enemy after its move."""
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies
    from warhammer40k_core.engine.stratagem_timing_candidates import stratagem_timing_candidates
    from warhammer40k_core.engine.stratagems import (
        StratagemCatalogIndex,
        StratagemEligibilityContext,
    )
    from warhammer40k_core.engine.stratagems_generic_metadata import (
        ENEMY_MOVE_REACTION_RANGE_KEY,
        UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY,
    )

    state = context.state
    if (
        context.completed_phase is not BattlePhase.MOVEMENT
        or context.movement_action not in {"normal_move", "advance", "fall_back"}
        or context.triggering_player_id != state.active_player_id
    ):
        return ()
    trigger = TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_MOVE
    candidates: list[TimingRuleCandidate] = []
    enemies = None
    for record in stratagem_index.records_for(trigger):
        payload = record.definition.effect_payload
        if (
            record.disabled
            or not isinstance(payload, dict)
            or ENEMY_MOVE_REACTION_RANGE_KEY not in payload
        ):
            continue
        radius = payload[ENEMY_MOVE_REACTION_RANGE_KEY]
        if not isinstance(radius, int | float) or type(radius) is bool or radius <= 0:
            raise GameLifecycleError("Enemy move Stratagem radius must be positive.")
        decisions = context.decisions
        if decisions is None:
            raise GameLifecycleError("Enemy move Stratagem requires decisions.")
        for player_id in state.player_ids:
            if player_id == context.triggering_player_id:
                continue
            army = state.army_definition_for_player(player_id)
            if army is None or (
                record.detachment_id is not None
                and record.detachment_id not in army.detachment_selection.detachment_ids
            ):
                continue
            if enemies is None:
                enemies = placed_alive_geometry_models_for_rules_unit(
                    state=state, unit_instance_id=context.triggering_unit_instance_id
                )
            if not enemies:
                return ()
            targets: list[JsonValue] = [
                unit.unit_instance_id
                for unit in rules_unit_views_from_armies(armies=tuple(state.army_definitions))
                if unit.owner_player_id == player_id
                and any(
                    model.range_to(enemy) <= radius
                    for model in placed_alive_geometry_models_for_rules_unit(
                        state=state, unit_instance_id=unit.unit_instance_id
                    )
                    for enemy in enemies
                )
            ]
            if not targets:
                continue
            candidates.extend(
                stratagem_timing_candidates(
                    state=state,
                    decisions=decisions,
                    index=StratagemCatalogIndex.from_records((record,)),
                    context=StratagemEligibilityContext.from_state(
                        state=state,
                        player_id=player_id,
                        trigger_kind=trigger,
                        timing_window_id=f"enemy-move-completed:{context.trigger_event_id}",
                        trigger_payload={
                            "trigger_event_id": context.trigger_event_id,
                            "triggering_unit_instance_id": context.triggering_unit_instance_id,
                            UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY: targets,
                        },
                    ),
                    cost_modifiers=cost_modifiers,
                    requested_event_type="move_completed_stratagem_window_opened",
                )
            )
    return tuple(candidates)
