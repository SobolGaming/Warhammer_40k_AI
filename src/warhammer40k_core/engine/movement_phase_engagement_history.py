"""Historical engagement for rules that inspect the opening of the Movement phase."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import phase_start_window
from warhammer40k_core.engine.physical_engagement import geometry_models_are_physically_engaged
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView
    from warhammer40k_core.geometry.pose import Pose
    from warhammer40k_core.geometry.volume import Model

REQUIRES_MOVEMENT_PHASE_START_ENGAGEMENT = "requires_movement_phase_start_engagement"


def movement_phase_start_engagement(
    *,
    state: GameState,
    decisions: DecisionController,
    player_id: str,
    unit_instance_id: str,
    completion_event_id: str,
) -> tuple[str, tuple[str, ...]] | None:
    """Return the opening event and still-available enemies engaged at that boundary."""
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )

    if (
        state.current_battle_phase is not BattlePhase.MOVEMENT
        or state.active_player_id != player_id
    ):
        raise GameLifecycleError("Movement engagement history requires the current moving player.")
    window = phase_start_window(
        game_id=state.game_id,
        battle_round=state.battle_round,
        active_player_id=player_id,
        phase=BattlePhase.MOVEMENT,
    )
    expected = validate_json_value({"timing_window": window.to_payload(), "resolution_order": []})
    events = decisions.event_log.records
    opening: int | None = None
    for index, event in enumerate(events):
        if event.event_id == completion_event_id:
            break
        if event.event_type != "timing_window_opened" or not isinstance(event.payload, dict):
            continue
        recorded = event.payload.get("timing_window")
        if not isinstance(recorded, dict) or recorded.get("window_id") != window.window_id:
            continue
        if opening is not None or event.payload != expected:
            raise GameLifecycleError("Movement engagement phase opening drifted.")
        opening = index
    else:
        raise GameLifecycleError("Movement engagement requires the recorded Fall Back completion.")
    if opening is None:
        return None

    historical = physical_model_authority_before_event(
        state=state,
        event_records=events,
        decision_records=decisions.records,
        event_index=opening,
    )
    poses = {
        row.model_instance_id: row.pose
        for row in historical
        if row.pose is not None and row.presence in {"battlefield", "retained_destroyed"}
    }
    source = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if source.owner_player_id != player_id or source.unit_instance_id != unit_instance_id:
        raise GameLifecycleError("Movement engagement requires the canonical moving rules unit.")
    source_models = _models_at_opening(source, poses)
    ruleset = state.runtime_ruleset_descriptor()
    enemies = tuple(
        enemy.unit_instance_id
        for enemy in placed_alive_rules_unit_views(state=state)
        if enemy.owner_player_id != player_id
        and geometry_models_are_physically_engaged(
            first_models=source_models,
            second_models=_models_at_opening(enemy, poses),
            ruleset_descriptor=ruleset,
        )
    )
    return events[opening].event_id, enemies


def _models_at_opening(view: RulesUnitView, poses: dict[str, Pose]) -> tuple[Model, ...]:
    return tuple(
        geometry_model_at_pose(model=model, pose=poses[model.model_instance_id])
        for model in view.own_models
        if model.model_instance_id in poses
    )
