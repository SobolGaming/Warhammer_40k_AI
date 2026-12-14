"""Separate the catalog and transit regressions using a synthetic baseless FRAME model."""

import json
from dataclasses import replace
from typing import cast

import pytest

from tests.model_geometry_helpers import accepted_model_geometry
from tests.support.section02_fixtures import CHAOS_SPAWN, Section02Definitions
from tests.unit_keyword_helpers import with_unit_keywords
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryRulesFootprintPolicy,
    GeometrySourceUnits,
    ModelFootprintDefinition,
    ModelFootprintKind,
    ModelFootprintPartDefinition,
    ModelGeometryCatalogRecord,
    ModelGeometrySourceEvidence,
)
from warhammer40k_core.core.ruleset_descriptor import MovementMode, RulesetDescriptor
from warhammer40k_core.core.unit import Unit, UnitMember
from warhammer40k_core.core.unit_group import UnitGroup
from warhammer40k_core.core.visibility import TerrainVisibilityContext
from warhammer40k_core.engine.battlefield_state import ModelDisplacementKind, geometry_model_at_pose
from warhammer40k_core.engine.movement_legality import MovementLegalityContext
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.geometry.base import CircularBase, RectangularBase
from warhammer40k_core.geometry.collision import CollisionSet
from warhammer40k_core.geometry.model_body import ModelBodyPart, ModelBodyPartPayload
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.movement_envelope import MovementEnvelope
from warhammer40k_core.geometry.pathing import (
    PathFailureReason,
    PathQuery,
    PathValidationContext,
    PathWitness,
    TerrainPathLegalityContext,
)
from warhammer40k_core.geometry.physical_model import physical_prisms
from warhammer40k_core.geometry.pose import GeometryError, Point3, Pose
from warhammer40k_core.geometry.spatial_index import SpatialIndex
from warhammer40k_core.geometry.terrain import ObstacleVolume
from warhammer40k_core.geometry.volume import Model, ModelVolume


def _record() -> ModelGeometryCatalogRecord:
    original = accepted_model_geometry("compound")
    evidence: list[ModelGeometrySourceEvidence] = []
    parts: list[ModelFootprintPartDefinition] = []
    for name, length, width, y in (("chassis", 4.0, 2.0, 0.0), ("projection", 1.0, 1.0, 1.5)):
        source = ModelGeometrySourceEvidence.from_source_dimensions(
            evidence_id=name,
            evidence_kind=GeometryEvidenceKind.MANUAL_MEASUREMENT,
            measurement_kind=GeometryMeasurementKind.FOOTPRINT,
            source_id=name,
            source_units=GeometrySourceUnits.INCHES,
            source_dimensions=(("length", length), ("width", width)),
            document_reference="Synthetic compound hull fixture",
        )
        evidence.append(source)
        parts.append(
            ModelFootprintPartDefinition.from_evidence(
                part_id=name,
                footprint_kind=ModelFootprintKind.RECTANGULAR,
                evidence=source,
                offset_y_inches=y,
            )
        )
    fp = ModelFootprintDefinition.single_part(
        footprint_id="compound:hull", footprint_kind=ModelFootprintKind.RECTANGULAR, part=parts[0]
    )
    return replace(
        original,
        rules_footprint_policy=GeometryRulesFootprintPolicy.USE_HULL,
        footprint=replace(fp, parts=tuple(parts)),
        evidence=(*evidence, original.evidence[1]),
    )


def _moving() -> Model:
    # Construct the prisms directly to exercise movement even when catalog conversion fails.
    return Model(
        "compound",
        Pose.at(8, 10),
        RectangularBase(4, 2),
        ModelVolume(1.55),
        (
            ModelBodyPart(
                "projection",
                RectangularBase(1, 1),
                0,
                1.5,
                0,
                1.55,
                "projection",
                is_hull_projection=True,
            ),
        ),
        measures_every_part=True,
    )


def test_compound_hull_keeps_physical_projection() -> None:
    geometry = ModelGeometry.from_catalog_record(_record())
    assert len(geometry.parts) == 2
    assert geometry.base_shape() == _moving().base
    assert geometry.body_parts == _moving().body_parts


@pytest.mark.parametrize("policy", [False, True], ids=["path", "terrain"])
def test_projection_blocked_in_transit_with_both_endpoints_clear(*, policy: bool) -> None:
    model = _moving()
    middle = Pose.at(12, 10)
    end = Pose.at(16, 10)
    wall = ObstacleVolume("wall", Point3(12, 11.5, 0), 0.25, 0.25, 4)
    collision = CollisionSet(terrain_blockers=(wall,))
    assert not collision.colliding_terrain_ids(model)
    assert not collision.colliding_terrain_ids(replace(model, pose=end))
    chassis, side = physical_prisms(replace(model, pose=middle))
    assert not collision.colliding_terrain_ids(chassis)
    assert collision.colliding_terrain_ids(side) == ("wall",)
    _check(model, (model.pose, middle, end), wall, clear=False, policy=policy)


def _check(
    model: Model, path: tuple[Pose, ...], wall: ObstacleVolume, *, clear: bool, policy: bool
) -> None:
    witness = PathWitness.for_paths(((model.model_id, path),))
    context = MovementLegalityContext.from_keywords(
        keywords=("FRAME", "VEHICLE"),
        take_to_the_skies=False,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        movement_mode=MovementMode.NORMAL,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
        displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
    )
    if policy:
        terrain = context.to_terrain_path_legality_context(
            moving_model=model, witness=witness, terrain=(wall,), sample_interval_inches=0.125
        )
        result = terrain.validate()
        assert result.is_valid is clear
        assert (
            TerrainPathLegalityContext.from_payload(
                json.loads(json.dumps(terrain.to_payload()))
            ).validate()
            == result
        )
        if not clear:
            assert result.violations[0].violation_code == "terrain_feature_transit_forbidden"
            assert result.violations[0].terrain_id == "wall"
    else:
        raw = context.to_path_validation_context(
            moving_model=model,
            witness=witness,
            battlefield_width_inches=44,
            battlefield_depth_inches=60,
            terrain=(wall,),
            friendly_models=(),
            enemy_models=(),
            sample_interval_inches=0.125,
        )
        observed = raw.validate()
        assert observed.is_valid is clear
        assert (
            PathValidationContext.from_payload(json.loads(json.dumps(raw.to_payload()))).validate()
            == observed
        )
        if not clear:
            assert observed.violations[0].violation_code == "terrain_collision"
            assert observed.violations[0].blocker_id == "wall"


@pytest.mark.parametrize("policy", [False, True], ids=["path", "terrain"])
def test_thin_projection_between_samples_and_legal_clearance(*, policy: bool) -> None:
    model = _moving()
    side = replace(model.body_parts[0], base=RectangularBase(0.02, 1))
    model = replace(model, body_parts=(side,))
    wall = ObstacleVolume("wall", Point3(10.0625, 11.5, 0), 0.02, 0.1, 4)
    path = (model.pose, Pose.at(16, 10))
    _check(model, path, wall, clear=False, policy=policy)
    _check(
        model,
        path,
        replace(wall, bottom_center=Point3(10.0625, 12.1, 0)),
        clear=True,
        policy=policy,
    )
    # A based FRAME body with identical shape still uses the base in transit.
    based = replace(model, body_parts=(replace(side, is_hull_projection=False),))
    assert "is_hull_projection" not in based.body_parts[0].to_payload()
    _check(based, path, wall, clear=True, policy=policy)
    if policy:
        _check(model, path, replace(wall, height=0.5), clear=True, policy=True)


@pytest.mark.parametrize("policy", [False, True], ids=["path", "terrain"])
def test_projection_rotates_about_chassis_without_filling_corners(*, policy: bool) -> None:
    model = _moving()
    end = Pose.at(8, 10, facing_degrees=90)
    path = (model.pose, end)
    # The side at local (0,1.8) crosses this wall during a pivot, even
    # though the side and chassis both clear it at 0 and 90 degrees.
    wall = ObstacleVolume("wall", Point3(6.73, 11.27, 0), 0.05, 0.05, 4)
    collision = CollisionSet(terrain_blockers=(wall,))
    for pose in path:
        assert not collision.colliding_terrain_ids(replace(model, pose=pose))
    _check(model, path, wall, clear=False, policy=policy)
    _check(
        model, path, replace(wall, bottom_center=Point3(6.1, 11.9, 0)), clear=True, policy=policy
    )
    # At 90 degrees the projection points towards -X.
    rotated = replace(model, pose=end)
    translation = (end, Pose.at(8, 16, facing_degrees=90))
    _check(
        rotated,
        translation,
        replace(wall, bottom_center=Point3(6.5, 13, 0)),
        clear=False,
        policy=policy,
    )
    _check(
        rotated,
        translation,
        replace(wall, bottom_center=Point3(9.5, 13, 0)),
        clear=True,
        policy=policy,
    )


def test_catalog_hull_separate_placement_and_sight_after_restore(
    section03_definitions: Section02Definitions,
) -> None:
    rec = _record()
    # An offset part can come first in the canonical catalog's lexical order.
    center, side = rec.footprint.parts
    rec = replace(
        rec, footprint=replace(rec.footprint, parts=(replace(side, part_id="arm"), center))
    )
    geometry = ModelGeometry.from_catalog_record(
        ModelGeometryCatalogRecord.from_payload(json.loads(json.dumps(rec.to_payload())))
    )
    restored = ModelGeometry.from_payload(json.loads(json.dumps(geometry.to_payload())))
    assert restored == geometry
    unit = section03_definitions.unit(CHAOS_SPAWN)
    template = with_unit_keywords(unit, keywords=(*unit.keywords, "FRAME")).own_models[0]
    model = geometry_model_at_pose(
        model=replace(template, geometry=restored),
        pose=Pose.at(10, 10),
    )
    assert model.measures_every_part
    assert model.base == RectangularBase(4, 2)
    assert len(physical_prisms(model)) == 2
    assert Model.from_payload(json.loads(json.dumps(model.to_payload()))) == model
    walls = tuple(
        ObstacleVolume(name, Point3(x, 11.5, 0), 0.1, 0.1, 4)
        for name, x in (("arm", 10), ("corner", 11.5))
    )
    assert CollisionSet(terrain_blockers=walls).colliding_terrain_ids(model) == ("arm",)
    for y, clear in ((11.5, False), (12.5, True)):
        observer = Model("observer", Pose.at(6, y), CircularBase(0.02), ModelVolume(0.1))
        target = Model("target", Pose.at(14, y), CircularBase(0.02), ModelVolume(0.1))
        ctx = TerrainVisibilityContext.from_ruleset_descriptor(
            ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
            los_cache_key=f"compound-{y}",
            observer_model=observer,
            target_models=(target,),
            target_model_keywords=(("target", ("INFANTRY",)),),
            dynamic_model_blockers=(model,),
        )
        assert ctx.has_line_of_sight() is clear


def test_collision_query_retains_projection_and_replays_blocker() -> None:
    model = _moving()
    unit = Unit(
        unit_id="movers",
        name="Movers",
        own_models=(UnitMember.ready(model_id=model.model_id, name="Compound"),),
    )
    witness = PathWitness.for_paths(((model.model_id, (model.pose, Pose.at(16, 10))),))
    wall = ObstacleVolume("wall", Point3(12, 11.5, 0), 0.25, 0.25, 4)
    query = PathQuery(
        unit_group=UnitGroup.single(unit),
        spatial_index=SpatialIndex.empty().with_model(model),
        witness=witness,
        movement_envelope=MovementEnvelope(
            max_distance_inches=10,
            coherency_horizontal_inches=2,
            coherency_vertical_inches=5,
            engagement_horizontal_inches=2,
            engagement_vertical_inches=5,
        ),
        collision_set=CollisionSet(terrain_blockers=(wall,)),
    )
    result = query.evaluate()
    assert result.failure is not None
    assert result.failure.reason is PathFailureReason.TERRAIN_COLLISION
    assert result.failure.blocker_id == "wall"
    assert PathQuery.from_payload(json.loads(json.dumps(query.to_payload()))).evaluate() == result
    assert replace(query, collision_set=CollisionSet.empty()).evaluate().failure is None

    # No regular one-inch sample reaches this thin model with the narrow projection.
    narrow = replace(
        model, body_parts=(replace(model.body_parts[0], base=RectangularBase(0.1, 1)),)
    )
    other = Model("other", Pose.at(12.5, 11.5), CircularBase(0.08), ModelVolume(1))
    crossing = replace(
        query,
        spatial_index=SpatialIndex.empty().with_model(narrow),
        collision_set=CollisionSet(model_blockers=(other,)),
    )
    blocked = crossing.evaluate()
    assert blocked.failure is not None
    assert blocked.failure.reason is PathFailureReason.MODEL_COLLISION
    assert blocked.failure.blocker_id == "other"
    assert (
        PathQuery.from_payload(json.loads(json.dumps(crossing.to_payload()))).evaluate() == blocked
    )


def test_compound_hull_rejects_ambiguous_pivot_and_malformed_restore() -> None:
    rec = _record()
    center, side = rec.footprint.parts
    ambiguous = replace(
        rec, footprint=replace(rec.footprint, parts=(center, replace(side, offset_y_inches=0)))
    )
    with pytest.raises(GeometryError, match="centred"):
        ModelGeometry.from_catalog_record(ambiguous)
    payload = json.loads(json.dumps(_moving().body_parts[0].to_payload()))
    with pytest.raises(GeometryError, match="closed schema"):
        ModelBodyPart.from_payload(cast(ModelBodyPartPayload, {**payload, "other": True}))
    with pytest.raises(GeometryError, match="boolean"):
        ModelBodyPart.from_payload(cast(ModelBodyPartPayload, {**payload, "is_hull_projection": 1}))


def test_restore_rejects_lost_or_displaced_hull_projection() -> None:
    geometry = ModelGeometry.from_catalog_record(_record())
    payload = geometry.to_payload()
    del payload["body_parts"]
    with pytest.raises(GeometryError, match="every projection"):
        ModelGeometry.from_payload(payload)
    payload = geometry.to_payload()
    assert "body_parts" in payload
    payload["body_parts"][0]["is_hull_projection"] = False
    with pytest.raises(GeometryError, match="projection disagrees"):
        ModelGeometry.from_payload(payload)
    payload = geometry.to_payload()
    assert "body_parts" in payload
    payload["body_parts"][0]["offset_y_inches"] += 0.5
    with pytest.raises(GeometryError, match="projection disagrees"):
        ModelGeometry.from_payload(payload)


def test_hull_projection_contributes_to_crossing_and_board_edges() -> None:
    from warhammer40k_core.engine.move_crossing_rule import moving_model_crosses_on_or_above
    from warhammer40k_core.geometry.pathing import model_is_within_battlefield_footprint
    from warhammer40k_core.geometry.physical_model import base_crosses_physical_model_footprint

    mover = _moving()
    target = Model("other", Pose.at(12, 11.5), CircularBase(0.1), ModelVolume(1))
    end = Pose.at(16, 10)
    assert moving_model_crosses_on_or_above(mover, mover.pose, end, target)
    assert base_crosses_physical_model_footprint(replace(mover, pose=Pose.at(12, 10)), target)
    assert not model_is_within_battlefield_footprint(
        mover, battlefield_width_inches=44, battlefield_depth_inches=11.5
    )
    (part,) = mover.body_parts
    based = replace(mover, body_parts=(replace(part, is_hull_projection=False),))
    assert not moving_model_crosses_on_or_above(based, based.pose, end, target)
    assert not base_crosses_physical_model_footprint(replace(based, pose=Pose.at(12, 10)), target)
    assert model_is_within_battlefield_footprint(
        based, battlefield_width_inches=44, battlefield_depth_inches=11.5
    )


def test_turn_cannot_swing_projection_outside_battlefield_between_legal_endpoints() -> None:
    mover = _moving()
    end = Pose.at(8, 10, facing_degrees=28)
    context = PathValidationContext(
        moving_model=mover,
        witness=PathWitness.for_paths(((mover.model_id, (mover.pose, end)),)),
        battlefield_width_inches=44,
        battlefield_depth_inches=12.03,
        enemy_engagement_horizontal_inches=2,
        enemy_engagement_vertical_inches=5,
        sample_interval_inches=0.125,
    )
    result = context.validate()
    assert not result.is_valid
    assert result.violations[0].violation_code == "battlefield_edge_crossed"
    assert replace(context, battlefield_depth_inches=12.07).validate().is_valid


def test_ordinary_mover_cannot_swing_through_parked_projection() -> None:
    parked = _moving()
    mover = Model("single", Pose.at(8, 13.85), RectangularBase(4, 1), ModelVolume(1))
    end = Pose.at(8, 13.85, facing_degrees=180)
    context = PathValidationContext(
        moving_model=mover,
        witness=PathWitness.for_paths(((mover.model_id, (mover.pose, end)),)),
        battlefield_width_inches=44,
        battlefield_depth_inches=60,
        enemy_engagement_horizontal_inches=2,
        enemy_engagement_vertical_inches=5,
        friendly_models=(parked,),
        friendly_vehicle_monster_model_ids=(parked.model_id,),
        sample_interval_inches=0.125,
    )
    result = context.validate()
    assert not result.is_valid
    assert result.violations[0].violation_code == "friendly_vehicle_monster_transit_forbidden"
    assert replace(context, friendly_models=(replace(parked, body_parts=()),)).validate().is_valid


def test_projection_enters_engagement_range_between_clear_endpoints() -> None:
    mover = _moving()
    enemy = Model("enemy", Pose.at(8, 14.54), CircularBase(0.5), ModelVolume(1.5))
    context = PathValidationContext(
        moving_model=mover,
        witness=PathWitness.for_paths(
            ((mover.model_id, (mover.pose, Pose.at(8, 10, facing_degrees=28))),),
        ),
        battlefield_width_inches=44,
        battlefield_depth_inches=60,
        enemy_engagement_horizontal_inches=2,
        enemy_engagement_vertical_inches=5,
        enemy_models=(enemy,),
        enemy_vehicle_monster_model_ids=(enemy.model_id,),
        sample_interval_inches=0.125,
    )
    result = context.validate()
    assert not result.is_valid
    assert result.violations[0].violation_code == "enemy_engagement_range_transit_forbidden"
    assert replace(context, may_transit_enemy_engagement=True).validate().is_valid


def test_hull_is_not_a_removable_overhang_for_deemed_base_contact() -> None:
    from warhammer40k_core.geometry.base_contact import establish_deemed_base_contact
    from warhammer40k_core.geometry.movement_reachability import (
        MovementGoal,
        MovementReachabilityQuery,
    )

    hull = _moving()
    mover = Model("single", Pose.at(8, 14), CircularBase(0.5), ModelVolume(1))
    end = Pose.at(8, 13)
    witness = PathWitness.for_paths(((mover.model_id, (mover.pose, end)),))
    context = PathValidationContext(
        moving_model=mover,
        witness=witness,
        battlefield_width_inches=44,
        battlefield_depth_inches=60,
        enemy_engagement_horizontal_inches=2,
        enemy_engagement_vertical_inches=5,
        enemy_models=(hull,),
        enemy_vehicle_monster_model_ids=(hull.model_id,),
        may_end_in_enemy_engagement=True,
        may_transit_enemy_engagement=True,
        movement_distance_budget_inches=3,
    )
    rules = MovementLegalityContext.from_keywords(
        keywords=("INFANTRY",),
        take_to_the_skies=False,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        movement_mode=MovementMode.NORMAL,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
        displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
    )
    query = MovementReachabilityQuery(
        path_context=context,
        terrain_context=rules.to_terrain_path_legality_context(
            moving_model=mover, witness=witness, terrain=(), sample_interval_inches=0.125
        ),
        goal=MovementGoal(models=(hull,), range_inches=1),
    )
    assert 0 < replace(mover, pose=end).range_to(hull) < 1
    assert context.validate().is_valid
    assert (
        establish_deemed_base_contact(
            query=query, enemy_model_id=hull.model_id, source_rule_id="contact"
        )
        is None
    )
