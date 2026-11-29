"""Optional enemy-unit selection from an accepted Normal Move's swept footprints."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import remainder
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battlefield_transition_history import (
    authoritative_battlefield_transition_batch_or_none,
)
from warhammer40k_core.engine.event_log import EventRecord
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_views_for_state
from warhammer40k_core.geometry.path_measurement import interpolate_pose
from warhammer40k_core.geometry.pathing import PathWitness, PathWitnessPayload
from warhammer40k_core.geometry.physical_model import physical_prisms, physical_top
from warhammer40k_core.geometry.physical_predicates import (
    moving_footprint_crosses,
    planar_motion_segments,
)
from warhammer40k_core.geometry.pose import Facing, Pose
from warhammer40k_core.geometry.volume import Model
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState


@dataclass(frozen=True, slots=True)
class MoveCrossingRule:
    own_movement_phase: bool
    this_model: bool
    excluded_keywords: tuple[str, ...]
    fixed_roll_count: int | None
    success_threshold: int

    def matches(
        self, *, action: str, phase: BattlePhase, mover: str, turn_player: str | None
    ) -> bool:
        return action == "normal_move" and (
            not self.own_movement_phase or (phase is BattlePhase.MOVEMENT and mover == turn_player)
        )

    def roll_models(self, model_ids: tuple[str, ...]) -> tuple[str | None, ...]:
        if self.fixed_roll_count is None:
            return model_ids
        return (None,) * self.fixed_roll_count


def move_crossing_rule(clause: RuleClause) -> MoveCrossingRule | None:
    """Admit only a complete, supported crossing clause with a typed mortal-wound effect."""
    trigger, target = clause.trigger, clause.target
    if (
        not clause.is_supported
        or trigger is None
        or trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or target is None
        or target.kind is not RuleTargetKind.ENEMY_UNIT
        or clause.conditions
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.INFLICT_MORTAL_WOUNDS
    ):
        return None
    timing = parameter_payload(trigger.parameters)
    phase = timing.get("phase")
    subject = timing.get("subject")
    if (
        phase not in ("movement", "any")
        or subject not in ("this_unit", "this_model")
        or timing.get("optional") is not True
        or timing
        != {
            "timing_window": "move_end",
            "edge": "after",
            "actions": ("normal_move",),
            "optional": True,
            "phase": phase,
            "subject": subject,
        }
    ):
        return None
    target_parameters = parameter_payload(target.parameters)
    excluded = target_parameters.get("excluded_keywords", ())
    if (
        target_parameters.get("predicate") != "moved_over"
        or target_parameters.keys() - {"predicate", "excluded_keywords"}
        or not isinstance(excluded, tuple)
        or not all(
            type(keyword) is str and keyword in {"MONSTER", "VEHICLE"} for keyword in excluded
        )
        or len(excluded) != len(set(excluded))
    ):
        return None
    effect = parameter_payload(clause.effects[0].parameters)
    count = effect.get("roll_count")
    scope = effect.get("roll_count_scope")
    threshold = effect.get("success_threshold")
    if (
        type(count) is not int
        or not (
            (subject == "this_unit" and scope == "each_model_in_this_unit" and count == 1)
            or (scope == "fixed" and count > 0)
        )
        or type(threshold) is not int
        or not 2 <= threshold <= 6
        or effect
        != {
            "damage_kind": "mortal_wounds",
            "mortal_wounds_expression": "1",
            "roll_count": count,
            "roll_count_scope": scope,
            "roll_expression": "D6",
            "success_threshold": threshold,
            "target_scope": "selected_enemy_unit",
        }
    ):
        return None
    return MoveCrossingRule(
        own_movement_phase=phase == "movement",
        this_model=subject == "this_model",
        excluded_keywords=excluded,
        fixed_roll_count=count if scope == "fixed" else None,
        success_threshold=threshold,
    )


def crossed_enemy_rules_units(
    *,
    state: GameState,
    decisions: DecisionController,
    source_rules_unit_id: str,
    source_player_id: str,
    trigger_event_id: str,
    path_model_ids: tuple[str, ...],
    excluded_keywords: tuple[str, ...],
) -> tuple[tuple[str, str], ...]:
    records = decisions.event_log.records
    matching = tuple(
        index for index, event in enumerate(records) if event.event_id == trigger_event_id
    )
    if len(matching) != 1:
        raise GameLifecycleError("Move crossing requires its recorded movement completion.")
    index = matching[0]
    source = records[index]
    witness = _completed_witness(source, decisions)
    witness_model_ids = set(dict(witness.model_paths))
    paths = tuple(
        (model, planar_motion_segments(witness.poses_for_model(model.model_id)))
        for model in placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=source_rules_unit_id
        )
        if model.model_id in path_model_ids and model.model_id in witness_model_ids
    )
    if not any(segments for _, segments in paths):
        return ()
    historical_poses = _poses_at_completion(records[index + 1 :])
    candidates: list[tuple[str, str]] = []
    for enemy in rules_unit_views_for_state(state=state):
        if enemy.owner_player_id == source_player_id:
            continue
        if any(keyword in enemy.keywords for keyword in excluded_keywords):
            continue
        enemies = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=enemy.unit_instance_id
        )
        if any(
            moving_model_crosses_on_or_above(mover, start, end, part)
            for enemy_model in enemies
            for part in _parts_at_completion(enemy_model, historical_poses)
            for mover, segments in paths
            for start, end in segments
        ):
            candidates.append((enemy.unit_instance_id, enemy.owner_player_id))
    return tuple(sorted(candidates))


def _completed_witness(event: EventRecord, decisions: DecisionController) -> PathWitness:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Move crossing completion requires an object payload.")
    if event.event_type == "movement_activation_completed":
        raw = event.payload.get("witness")
        if event.payload.get("movement_phase_action") != "normal_move" or not isinstance(raw, dict):
            raise GameLifecycleError("Move crossing requires its accepted Normal Move witness.")
        return PathWitness.from_payload(cast(PathWitnessPayload, raw))
    if event.event_type == "triggered_movement_resolved":
        from warhammer40k_core.engine.sequential_movement import complete_movement_witness

        return complete_movement_witness(
            event=event,
            payload=event.payload,
            resolution=event.payload,
            decisions=decisions.records,
        )
    raise GameLifecycleError("Move crossing requires a witnessed Normal Move completion.")


def _poses_at_completion(records: tuple[EventRecord, ...]) -> dict[str, Pose | None]:
    """Undo later placements and displacements for still-eligible targets."""
    poses: dict[str, Pose | None] = {}
    for event in reversed(records):
        batch = authoritative_battlefield_transition_batch_or_none(event=event)
        if batch is None:
            continue
        for displacement in batch.displacements:
            poses[displacement.model_instance_id] = displacement.start_pose
        for placement in batch.placements:
            poses[placement.model_instance_id] = None
    return poses


def _parts_at_completion(model: Model, poses: dict[str, Pose | None]) -> tuple[Model, ...]:
    pose = poses.get(model.model_id, model.pose)
    return () if pose is None else physical_prisms(replace(model, pose=pose))


def moving_model_crosses_on_or_above(mover: Model, start: Pose, end: Pose, target: Model) -> bool:
    """Test the footprint only on the portion of the segment not wholly underneath."""
    height = physical_top(mover) - mover.pose.position.z
    minimum_z = target.pose.position.z - height
    start_below = start.position.z < minimum_z
    end_below = end.position.z < minimum_z
    if start_below and end_below:
        return False
    if start_below != end_below:
        fraction = (minimum_z - start.position.z) / (end.position.z - start.position.z)
        turn = remainder(end.facing.degrees - start.facing.degrees, 360)
        boundary = replace(
            interpolate_pose(start, end, fraction),
            facing=Facing(start.facing.degrees + fraction * turn),
        )
        if start_below:
            start = boundary
        else:
            end = boundary
    return moving_footprint_crosses(mover.base, start, end, target.base, target.pose)
