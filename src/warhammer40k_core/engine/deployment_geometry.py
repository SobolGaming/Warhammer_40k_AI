"""Deployment endpoint validation shared by every deployment submission."""

from __future__ import annotations

# pyright: reportPrivateUsage=false
from warhammer40k_core.core.deployment_zones import DeploymentZone
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.battlefield_state import BattlefieldScenario
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementViolation,
    DeploymentPlacementViolationCode,
    _require_mission_setup,
    _validate_identifier,
    model_owner_player_id_from_state,
    rules_unit_has_keyword,
    unit_for_model,
)
from warhammer40k_core.engine.deployment_ability_queries import (
    rules_unit_has_infiltrators as _rules_unit_has_infiltrators,
)
from warhammer40k_core.engine.deployment_ability_queries import (
    rules_unit_has_mixed_infiltrators as _rules_unit_has_mixed_infiltrators,
)
from warhammer40k_core.engine.endpoint_placement import (
    objective_marker_endpoint_placement_violation,
    terrain_endpoint_placement_violation,
)
from warhammer40k_core.engine.fitted_geometry import ordinary_stock_deployment
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.large_model_setup import (
    base_wholly_within_zone,
    deployment_body_containment,
    model_within_zone_distance,
    oversized_deployment_violation,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import GameLifecycleError, SetupStep
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.unit_coherency import UnitCoherencyResult
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.physical_model import models_overlap_physically
from warhammer40k_core.geometry.volume import Model

_EPSILON = 1e-9
_INFILTRATORS_DISTANCE_INCHES = 8.0


def append_formation_violations(
    *,
    violations: list[DeploymentPlacementViolation],
    coherency_result: UnitCoherencyResult,
    state: GameState,
    view: RulesUnitView,
    models: tuple[Model, ...],
) -> None:
    from warhammer40k_core.engine.first_placement import applicable, missing_neighbors

    if applicable(view, state.mission_setup, state.current_setup_step):
        for model_id in missing_neighbors(models):
            violations.append(
                DeploymentPlacementViolation(
                    violation_code=DeploymentPlacementViolationCode.UNIT_COHERENCY_BROKEN,
                    message=(
                        "First placement requires a distinct model "
                        "wholly within the source distance."
                    ),
                    field="model_placements",
                    model_instance_id=model_id,
                )
            )
    elif not coherency_result.is_coherent:
        for model_id in coherency_result.offending_model_instance_ids:
            violations.append(
                DeploymentPlacementViolation(
                    violation_code=DeploymentPlacementViolationCode.UNIT_COHERENCY_BROKEN,
                    message="Deployment placement breaks unit coherency.",
                    field="model_placements",
                    model_instance_id=model_id,
                )
            )


def append_geometry_violations(
    *,
    violations: list[DeploymentPlacementViolation],
    state: GameState,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    view: RulesUnitView,
    models: tuple[Model, ...],
    deployment_zones: tuple[DeploymentZone, ...],
) -> None:
    mission_setup = _require_mission_setup(state)
    battlefield_state = scenario.battlefield_state
    placed_models = scenario.placed_geometry_models()
    enemy_models = tuple(
        model
        for model in placed_models
        if _model_owner_player_id(scenario=scenario, model_instance_id=model.model_id)
        != view.owner_player_id
    )
    own_model_ids = {model.model_id for model in models}
    blockers = tuple(model for model in placed_models if model.model_id not in own_model_ids)
    markers = tuple(marker.to_objective_marker() for marker in mission_setup.objective_markers)
    all_infiltrators = _rules_unit_has_infiltrators(state=state, view=view)
    any_outside_zone = False
    for model in models:
        if not _model_is_within_battlefield(
            model,
            battlefield_width_inches=battlefield_state.battlefield_width_inches,
            battlefield_depth_inches=battlefield_state.battlefield_depth_inches,
        ):
            violations.append(
                DeploymentPlacementViolation(
                    violation_code=DeploymentPlacementViolationCode.BATTLEFIELD_EDGE_CROSSED,
                    message="Deployment placement crosses the battlefield edge.",
                    model_instance_id=model.model_id,
                )
            )
        in_deployment_zone = any(
            base_wholly_within_zone(model, zone.shape) for zone in deployment_zones
        )
        if model.body_parts and (in_deployment_zone or all_infiltrators):
            body_in_zone, body_in_field = deployment_body_containment(
                model=model,
                zones=deployment_zones,
                width=battlefield_state.battlefield_width_inches,
                depth=battlefield_state.battlefield_depth_inches,
                unrestricted_zone=all_infiltrators,
            )
            if not body_in_field:
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=DeploymentPlacementViolationCode.BATTLEFIELD_EDGE_CROSSED,
                        message="Avoidable model-body overhang crosses the battlefield edge.",
                        model_instance_id=model.model_id,
                    )
                )
            if not body_in_zone:
                any_outside_zone = True
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=DeploymentPlacementViolationCode.DEPLOYMENT_ZONE_VIOLATION,
                        message="The whole model can fit in the deployment zone without overhang.",
                        model_instance_id=model.model_id,
                    )
                )
        if not in_deployment_zone and not all_infiltrators:
            reason = oversized_deployment_violation(
                model=model,
                zones=deployment_zones,
                mission=mission_setup,
                player_id=view.owner_player_id,
            )
            if reason is not None:
                any_outside_zone = True
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=DeploymentPlacementViolationCode(reason),
                        message=(
                            "Deployment requires ordinary zone containment or proven "
                            "oversized edge setup."
                        ),
                        model_instance_id=model.model_id,
                    )
                )
        for blocker in blockers:
            if _models_overlap_with_volume(model, blocker):
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=DeploymentPlacementViolationCode.MODEL_OVERLAP,
                        message="Deployment placement overlaps another model.",
                        model_instance_id=model.model_id,
                        blocker_id=blocker.model_id,
                    )
                )
        for enemy_model in enemy_models:
            if model.is_within_engagement_range(
                enemy_model,
                horizontal_inches=ruleset_descriptor.engagement_policy.horizontal_inches,
                vertical_inches=ruleset_descriptor.engagement_policy.vertical_inches,
            ):
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=DeploymentPlacementViolationCode.ENEMY_ENGAGEMENT_RANGE,
                        message="Deployment placement is within enemy Engagement Range.",
                        model_instance_id=model.model_id,
                        blocker_id=enemy_model.model_id,
                    )
                )
            if all_infiltrators and model.is_within_horizontal_distance(
                enemy_model, _INFILTRATORS_DISTANCE_INCHES + _EPSILON
            ):
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=(
                            DeploymentPlacementViolationCode.INFILTRATORS_ENEMY_UNIT_DISTANCE
                        ),
                        message="INFILTRATORS deployment must be more than 8 inches from enemies.",
                        model_instance_id=model.model_id,
                        blocker_id=enemy_model.model_id,
                    )
                )
        terrain_violation = terrain_endpoint_placement_violation(
            model=model,
            unit=unit_for_model(view=view, model_instance_id=model.model_id),
            ruleset_descriptor=ruleset_descriptor,
            terrain_features=battlefield_state.terrain_features,
            violation_code=DeploymentPlacementViolationCode.TERRAIN_ENDPOINT_ILLEGAL.value,
            placement_label="Deployment placement",
        )
        if terrain_violation is not None:
            violations.append(
                DeploymentPlacementViolation(
                    violation_code=DeploymentPlacementViolationCode.TERRAIN_ENDPOINT_ILLEGAL,
                    message=terrain_violation.message,
                    model_instance_id=terrain_violation.model_instance_id,
                    blocker_id=terrain_violation.blocker_id,
                )
            )
        objective_violation = objective_marker_endpoint_placement_violation(
            model=model,
            objective_markers=markers,
            violation_code=(
                DeploymentPlacementViolationCode.OBJECTIVE_MARKER_ENDPOINT_OVERLAP.value
            ),
            placement_label="Deployment placement",
        )
        if objective_violation is not None:
            violations.append(
                DeploymentPlacementViolation(
                    violation_code=(
                        DeploymentPlacementViolationCode.OBJECTIVE_MARKER_ENDPOINT_OVERLAP
                    ),
                    message=objective_violation.message,
                    model_instance_id=objective_violation.model_instance_id,
                    blocker_id=objective_violation.blocker_id,
                )
            )
    overlap = _moving_models_overlap(models)
    if overlap is not None:
        first_id, second_id = overlap
        violations.append(
            DeploymentPlacementViolation(
                violation_code=DeploymentPlacementViolationCode.MODEL_OVERLAP,
                message="Deployment placement models overlap each other.",
                model_instance_id=first_id,
                blocker_id=second_id,
            )
        )
    if any_outside_zone and not all_infiltrators:
        violations.append(
            DeploymentPlacementViolation(
                violation_code=DeploymentPlacementViolationCode.DEPLOYMENT_ZONE_VIOLATION,
                message="Deployment placement must be wholly within the player's deployment zone.",
                field="model_placements",
            )
        )
        if _rules_unit_has_mixed_infiltrators(state=state, view=view):
            violations.append(
                DeploymentPlacementViolation(
                    violation_code=DeploymentPlacementViolationCode.INFILTRATORS_KEYWORD_REQUIRED,
                    message=(
                        "INFILTRATORS deployment requires every component unit to have the ability."
                    ),
                    field="unit_instance_id",
                )
            )
    if all_infiltrators:
        _append_infiltrator_enemy_zone_violations(
            violations=violations,
            state=state,
            models=models,
        )
    from warhammer40k_core.engine.first_placement import applicable

    # Event Companion 1.1 and 1.4, p. 2 step 8. Only reviewed singleton
    # configurations without a separate setup procedure use ordinary placement.
    if (
        rules_unit_has_keyword(view, "FORTIFICATION")
        and not all_infiltrators
        and not ordinary_fortification_setup(mission_setup, state.current_setup_step, view)
        and not applicable(view, mission_setup, state.current_setup_step)
    ):
        violations.append(
            DeploymentPlacementViolation(
                violation_code=(
                    DeploymentPlacementViolationCode.FORTIFICATION_DEPLOYMENT_UNSUPPORTED
                ),
                message="Fortification deployment restrictions are not yet source-backed.",
                field="unit_instance_id",
            )
        )


def ordinary_fortification_setup(
    mission_setup: MissionSetup, step: SetupStep | None, view: RulesUnitView
) -> bool:
    return (
        step is SetupStep.DEPLOY_ARMIES
        and (mission_setup.mission_pack_id, mission_setup.source_version, mission_setup.source_id)
        in {
            (
                "11e-warhammer-event-companion-2026-07",
                "1.1",
                "gw-11e-warhammer-event-companion-v1-1-2026-07",
            ),
            (
                "11e-warhammer-event-companion-2026-12",
                "1.4",
                "gw-11e-warhammer-event-companion-v1-4-2026-12",
            ),
        }
        and len(view.components) == 1
        and view.split_record is None
        and ordinary_stock_deployment(view.components[0].unit)
    )


def _append_infiltrator_enemy_zone_violations(
    *,
    violations: list[DeploymentPlacementViolation],
    state: GameState,
    models: tuple[Model, ...],
) -> None:
    mission_setup = _require_mission_setup(state)
    for model in models:
        for zone in mission_setup.enemy_deployment_zones_for_player(
            model_owner_player_id_from_state(state=state, model_instance_id=model.model_id)
        ):
            if model_within_zone_distance(
                model, zone.shape, _INFILTRATORS_DISTANCE_INCHES + _EPSILON
            ):
                violations.append(
                    DeploymentPlacementViolation(
                        violation_code=(
                            DeploymentPlacementViolationCode.INFILTRATORS_ENEMY_ZONE_DISTANCE
                        ),
                        message=(
                            "INFILTRATORS deployment must be more than 8 inches from the "
                            "enemy deployment zone."
                        ),
                        model_instance_id=model.model_id,
                        blocker_id=zone.deployment_zone_id,
                    )
                )


def _model_is_within_battlefield(
    model: Model,
    *,
    battlefield_width_inches: float,
    battlefield_depth_inches: float,
) -> bool:
    min_x, min_y, max_x, max_y = shapely_backend.footprint_for_base(model.base, model.pose).bounds
    return (
        min_x >= -_EPSILON
        and min_y >= -_EPSILON
        and max_x <= battlefield_width_inches + _EPSILON
        and max_y <= battlefield_depth_inches + _EPSILON
    )


def _models_overlap_with_volume(first: Model, second: Model) -> bool:
    return models_overlap_physically(first, second)


def _moving_models_overlap(models: tuple[Model, ...]) -> tuple[str, str] | None:
    for first_index, first in enumerate(models):
        for second in models[first_index + 1 :]:
            if _models_overlap_with_volume(first, second):
                return first.model_id, second.model_id
    return None


def _model_owner_player_id(*, scenario: BattlefieldScenario, model_instance_id: str) -> str:
    requested_model_id = _validate_identifier("model_instance_id", model_instance_id)
    for placed_army in scenario.battlefield_state.placed_armies:
        for unit_placement in placed_army.unit_placements:
            for model_placement in unit_placement.model_placements:
                if model_placement.model_instance_id == requested_model_id:
                    return placed_army.player_id
    raise GameLifecycleError("model_instance_id is not placed.")
