"""Historical engagement for rules that inspect the opening of the Movement phase."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import phase_start_window
from warhammer40k_core.engine.physical_engagement import geometry_models_are_physically_engaged
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
    rules_unit_views_for_state,
)
from warhammer40k_core.engine.stratagems_model import ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView
    from warhammer40k_core.geometry.pose import Pose
    from warhammer40k_core.geometry.volume import Model

REQUIRES_MOVEMENT_PHASE_START_ENGAGEMENT = "requires_movement_phase_start_engagement"
MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY = "movement_phase_start_event_id"
ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY = "engaged_at_movement_start_unit_ids"
ALLOW_EMPTY_PHASE_START_ENGAGEMENT = "allow_empty_phase_start_engagement"


def has_known_empty_movement_phase_start_engagement(trigger_payload: JsonValue) -> bool:
    """Check the opening evidence in the server-generated Fall Back context."""
    if not isinstance(trigger_payload, dict):
        return False
    event_id = trigger_payload.get(MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY)
    return (
        isinstance(event_id, str)
        and bool(event_id)
        and trigger_payload.get(ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY) == []
    )


def movement_phase_start_engagement(
    *,
    state: GameState,
    decisions: DecisionController,
    player_id: str,
    unit_instance_id: str,
    completion_event_id: str,
) -> tuple[str, tuple[str, ...]] | None:
    """Return the opening event and still-available enemies engaged at that boundary."""
    opening = _movement_opening(
        state=state,
        decisions=decisions,
        player_id=player_id,
        completion_event_id=completion_event_id,
    )
    if opening is None:
        return None
    event_id, poses = opening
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
    return event_id, enemies


def movement_end_engagement_context(
    *, state: GameState, decisions: DecisionController, player_id: str
) -> dict[str, JsonValue]:
    """Bind surviving targets to engagement at the opening, even if an enemy left play."""
    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    active = state.active_player_id
    if active is None or player_id == active or player_id not in state.player_ids:
        raise GameLifecycleError("Movement-end engagement requires the opposing player.")
    window = boundary_context(state, TimingTriggerKind.END_PHASE).timing_window
    expected = validate_json_value(
        {
            "timing_window": window.to_payload(),
            "resolution_order": ["non_mission_rules", "mission_rules"],
        }
    )
    end_ids = tuple(
        event.event_id
        for event in decisions.event_log.records
        if event.event_type == "timing_window_opened" and event.payload == expected
    )
    if len(end_ids) != 1:
        raise GameLifecycleError("Movement-end engagement requires its phase-end boundary.")
    opening = _movement_opening(
        state=state, decisions=decisions, player_id=active, completion_event_id=end_ids[0]
    )
    if opening is None:
        raise GameLifecycleError("Movement-end engagement requires its phase opening.")
    event_id, poses = opening
    ruleset = state.runtime_ruleset_descriptor()
    enemies = tuple(
        model
        for view in rules_unit_views_for_state(state=state)
        if view.owner_player_id != player_id
        for model in _models_at_opening(view, poses)
    )
    return {
        "trigger_event_id": end_ids[0],
        MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY: event_id,
        ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY: [
            view.unit_instance_id
            for view in placed_alive_rules_unit_views(state=state)
            if view.owner_player_id == player_id
            and geometry_models_are_physically_engaged(
                first_models=_models_at_opening(view, poses),
                second_models=enemies,
                ruleset_descriptor=ruleset,
            )
        ],
    }


def _movement_opening(
    *, state: GameState, decisions: DecisionController, player_id: str, completion_event_id: str
) -> tuple[str, dict[str, Pose]] | None:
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
    return events[opening].event_id, poses


def _models_at_opening(view: RulesUnitView, poses: dict[str, Pose]) -> tuple[Model, ...]:
    return tuple(
        geometry_model_at_pose(model=model, pose=poses[model.model_instance_id])
        for model in view.own_models
        if model.model_instance_id in poses
    )
