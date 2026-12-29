"""Receiver controls for the source-gated, four-lascannon physical variant."""

import json
from dataclasses import replace
from hashlib import sha256
from math import isclose
from pathlib import Path

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.deployment_zones import DeploymentZone
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.ruleset_descriptor import (
    MovementMode,
    RulesetDescriptor,
    TerrainFeatureKind,
)
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.engine.battlefield_state import (
    ModelDisplacementKind,
    ModelPlacement,
    geometry_model_at_pose,
    geometry_model_for_placement,
)
from warhammer40k_core.engine.endpoint_placement import terrain_endpoint_placement_violation
from warhammer40k_core.engine.large_model_setup import deployment_body_containment
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.movement_legality import MovementLegalityContext
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.unit_factory import (
    ModelInstance,
    UnitFactory,
    UnitFactoryError,
    UnitInstance,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.base import RectangularBase
from warhammer40k_core.geometry.collision import CollisionSet
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.pathing import PathWitness, TerrainPathLegalityContext
from warhammer40k_core.geometry.physical_model import physical_prisms, physical_top
from warhammer40k_core.geometry.physical_visibility import physical_model_visibility_prisms
from warhammer40k_core.geometry.pose import GeometryError, Point3, Pose
from warhammer40k_core.geometry.terrain import (
    ObstacleVolume,
    TerrainFeatureDefinition,
    TerrainWallDefinition,
)
from warhammer40k_core.geometry.visibility_shapes import rational_point

MM = 25.4


def _inputs(
    layout: str = "both",
) -> tuple[ArmyCatalog, tuple[WargearSelection, ...], ModelGeometryCatalogRecord]:
    raw = (Path(__file__).parents[2] / "data" / "registered_hull_v1.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "f25fa8f25f4b1d284b16189a20a8b375d486db4db2dbe59dd2eccbb32ab4a4e4"
    )
    data = json.loads(raw)
    return (
        ArmyCatalog.from_payload(data["catalog"]),
        tuple(WargearSelection.from_payload(item) for item in data["options"]),
        ModelGeometryCatalogRecord.from_payload(data["records"][layout]),
    )


def _issue(choices: tuple[int, ...], *, layout: str = "both", drift: bool = False) -> UnitInstance:
    catalog, options, record = _inputs(layout)
    (sheet,) = catalog.datasheets
    if drift:
        weapon, *rest = catalog.wargear
        catalog = replace(catalog, wargear=(replace(weapon, name=weapon.name + " drift"), *rest))
    selection = UnitMusterSelection(
        "source-one",
        sheet.datasheet_id,
        (
            ModelProfileSelection(
                record.model_profile_id, 1, geometry_variant_id=record.stable_identity()
            ),
        ),
        tuple(options[i] for i in choices),
    )
    return UnitFactory(
        catalog,
        (
            ModelGeometryCatalogRecord.from_payload(
                json.loads(json.dumps(_inputs()[2].to_payload()))
            ),
        ),
    ).instantiate_unit(
        army_id="diagnostic",
        datasheet=sheet,
        selection=UnitMusterSelection.from_payload(json.loads(json.dumps(selection.to_payload()))),
    )


@pytest.mark.parametrize("choices", [(1,), (2,), (0, 1), (0, 2)])
def test_registered(choices: tuple[int, ...]) -> None:
    unit = _issue(choices)
    assert (
        unit
        == UnitInstance.from_payload(json.loads(json.dumps(unit.to_payload())))
        == _issue(choices)
    )
    (m,) = unit.own_models
    assert isclose(m.geometry.height_inches * MM, 100, abs_tol=1e-9)
    # Millimetres relative to the chassis pivot. The last 8 mm of the casemate
    # are the supplied coarse sensor envelope, not a measured cupola footprint.
    expected = [
        (0, 0, 225, 140, 0, 58),
        (-20, 0, 150, 84, 58, 92),
        (-20, 0, 150, 84, 92, 100),
        (101.5, 0, 93, 28, 62, 86),
        *((x, y, 50, 16, 22, 68) for x in (-30, 30) for y in (-78, 78)),
    ]
    for angle in (0, 90):
        model = geometry_model_at_pose(model=m, pose=Pose.at(0, 0, facing_degrees=angle))
        assert not model.measures_every_part
        assert isclose(model.volume.height * MM, 58, abs_tol=1e-9)
        assert isclose(physical_top(model) * MM, 100, abs_tol=1e-9)
        actual = physical_prisms(model)
        assert len(actual) == len(expected)
        for x, y, length, width, low, high in expected:
            a, b = (x, y) if angle == 0 else (-y, x)
            (part,) = [
                v
                for v in actual
                if isclose(v.pose.position.x * MM, a, abs_tol=1e-9)
                and isclose(v.pose.position.y * MM, b, abs_tol=1e-9)
                and isclose(v.pose.position.z * MM, low, abs_tol=1e-9)
            ]
            assert isinstance(part.base, RectangularBase)
            assert isclose(part.base.length * MM, length)
            assert isclose(part.base.width * MM, width)
            assert isclose(part.volume.height * MM, high - low)
    assert ModelGeometry.from_payload(json.loads(json.dumps(m.geometry.to_payload()))) == m.geometry


def test_independent_restore() -> None:
    unit = _issue((1,))
    (m,) = unit.own_models
    for key, edit in [
        ("geometry_source_id", "forged"),
        ("height_inches", 1.0),
        ("height_source_id", "forged"),
    ]:
        x = json.loads(json.dumps(m.geometry.to_payload()))
        x[key] = edit
        with pytest.raises(GeometryError):
            ModelGeometry.from_payload(x)
    for prop in [
        "offset_y_inches",
        "height_inches",
        "bottom_inches",
        "evidence_id",
        "is_hull_projection",
    ]:
        x = json.loads(json.dumps(m.geometry.to_payload()))
        part = x["body_parts"][0]
        part[prop] = {"is_hull_projection": False, "evidence_id": "foreign"}.get(prop, 0.123)
        if prop == "offset_y_inches":
            x["parts"][1][prop] = part[prop]
        with pytest.raises(GeometryError):
            ModelGeometry.from_payload(x)
    x = json.loads(json.dumps(unit.to_payload()))
    x["own_models"][0]["wargear_ids"].pop()
    with pytest.raises(UnitFactoryError):
        UnitInstance.from_payload(x)

    x = json.loads(json.dumps(unit.to_payload()))
    x["wargear_selections"] = []
    with pytest.raises(UnitFactoryError):
        UnitInstance.from_payload(x)
    with pytest.raises(UnitFactoryError, match="source drift"):
        _issue((1,), drift=True)
    x = json.loads(json.dumps(unit.to_payload()))
    x["own_models"][0]["keyword_assignment"]["keywords"].insert(0, "FRAME")
    x["keywords"].insert(0, "FRAME")
    with pytest.raises(UnitFactoryError, match="identity"):
        UnitInstance.from_payload(x)
    x = json.loads(json.dumps(unit.to_payload()))
    x["own_models"][0]["source_ids"].pop()
    with pytest.raises(UnitFactoryError, match="identity"):
        UnitInstance.from_payload(x)


@pytest.mark.parametrize("choices", [(), (0,)])
def test_unmatched_mount(choices: tuple[int, ...]) -> None:
    with pytest.raises(UnitFactoryError, match="loadout"):
        _issue(choices)
    _, _, record = _inputs()
    shifted = replace(
        record.footprint,
        parts=tuple(
            replace(p, offset_x_inches=p.offset_x_inches + 0.1) if p.part_id == "barrel" else p
            for p in record.footprint.parts
        ),
    )
    with pytest.raises(GeometryError, match="catalog drift"):
        ModelGeometry.from_catalog_record(replace(record, footprint=shifted))


@pytest.mark.parametrize(
    ("x", "bottom", "top", "expected", "contacts"),
    [
        (130, 0, 61, True, False),
        (130, 0, 63, False, True),
        (130, 70, 78, True, True),
        (130, 87, 94, True, False),
        (85, 70, 78, True, True),
        (-107, 70, 78, True, False),
        (-40, 95, 102, True, True),
        (130, 70, 140, False, True),
        (130, 86, 156, True, False),
        (85, 70, 140, False, True),
        (-107, 70, 140, True, False),
        (-40, 95, 165, False, True),
        (30, 59, 129, False, True),
    ],
)
def test_lintel(x: int, bottom: int, top: int, expected: bool, contacts: bool) -> None:
    cat, _, _ = _inputs()
    (actor,) = _issue((1,)).own_models
    path = tuple(Pose.at(20, 22 + delta / MM) for delta in (-105, 0, 105))
    m = geometry_model_at_pose(model=actor, pose=path[0])
    context = MovementLegalityContext.from_keywords(
        keywords=cat.datasheets[0].keywords.keywords,
        take_to_the_skies=False,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        movement_mode=MovementMode.NORMAL,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
        displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
    )
    terrain = ObstacleVolume(
        "lintel-probe", Point3(20 + x / MM, 22, bottom / MM), 2 / MM, 2 / MM, (top - bottom) / MM
    )
    query = context.to_terrain_path_legality_context(
        moving_model=m,
        witness=PathWitness.for_paths(((m.model_id, path),)),
        terrain=(terrain,),
        sample_interval_inches=0.125,
    )
    actual = query.validate()
    assert (
        TerrainPathLegalityContext.from_payload(
            json.loads(json.dumps(query.to_payload()))
        ).validate()
        == actual
    )
    # Small obstacles still register a traversal even when the rules allow it.
    assert bool(actual.segments) == (contacts and expected)
    assert actual.is_valid == expected
    if not expected:
        assert actual.violations[0].violation_code == "terrain_feature_transit_forbidden"


@pytest.mark.parametrize("angle", [0, 90])
def test_registered_hull_placement_and_physical_corridor(angle: int) -> None:
    unit = UnitInstance.from_payload(json.loads(json.dumps(_issue((0, 2)).to_payload())))
    (m,) = unit.own_models
    pose = Pose.at(20, 22, facing_degrees=angle)
    location = ModelPlacement(
        "diagnostic", "player", unit.unit_instance_id, m.model_instance_id, pose
    )
    restored = ModelPlacement.from_payload(json.loads(json.dumps(location.to_payload())))
    actual = geometry_model_for_placement(model=m, placement=restored)
    assert actual == geometry_model_at_pose(model=m, pose=pose)
    prisms = physical_model_visibility_prisms(actual)
    assert len(prisms) == 8

    def local(x: int, y: int, z: float) -> Point3:
        a, b = (x, y) if angle == 0 else (-y, x)
        return Point3(20 + a / MM, 22 + b / MM, z / MM)

    for x, y, z, occupied in [
        (0, 80, 40, False),
        (30, 80, 40, True),
        (-30, -80, 40, True),
        (30, -80, 20, False),
        (30, 80, 70, False),
        (130, 0, 40, False),
        (130, 0, 74, True),
        (130, 0, 87, False),
        (-107, 0, 60, False),
        (-107, 0, 56, True),
    ]:
        wall = ObstacleVolume("probe", local(x, y, z - 0.5), 1 / MM, 1 / MM, 1 / MM)
        assert CollisionSet(terrain_blockers=(wall,)).colliding_terrain_ids(actual) == (
            ("probe",) if occupied else ()
        )
        start = rational_point(local(x - 2, y, z))
        end = rational_point(local(x + 2, y, z))
        assert any(p.intersects_corridor(start, end) for p in prisms) == occupied


@pytest.mark.parametrize("choices", [(), (0,)])
@pytest.mark.parametrize(("layout", "sign"), [("front", 1), ("rear", -1)])
def test_one_pair_has_explicit_location(choices: tuple[int, ...], layout: str, sign: int) -> None:
    unit = _issue(choices, layout=layout)
    opposite = "front" if sign < 0 else "rear"
    other = _issue(choices, layout=opposite)
    assert unit == UnitInstance.from_payload(json.loads(json.dumps(unit.to_payload())))
    (actor,) = unit.own_models
    (alternate,) = other.own_models
    assert actor.wargear_ids == alternate.wargear_ids
    assert actor.geometry.geometry_source_id != alternate.geometry.geometry_source_id
    x = json.loads(json.dumps(unit.to_payload()))
    x["own_models"][0]["geometry"] = alternate.geometry.to_payload()
    with pytest.raises(UnitFactoryError, match="identity"):
        UnitInstance.from_payload(x)
    for double in [(1,), (2,), (0, 1), (0, 2)]:
        with pytest.raises(UnitFactoryError, match="loadout"):
            _issue(double, layout=layout)
    assert len(actor.geometry.body_parts) == 5
    angle = 90
    zone = DeploymentZone.rectangle("owner-zone", "owner", min_x=0, min_y=20, max_x=60, max_y=40)
    for delta in (-0.1, 0.1):
        model = geometry_model_at_pose(
            model=actor, pose=Pose.at(20, 40 - (148 - delta) / MM, facing_degrees=angle)
        )
        assert model.pose.position.y + 112.5 / MM < 40
        assert deployment_body_containment(
            model=model, zones=(zone,), width=60, depth=44, unrestricted_zone=False
        ) == (delta < 0, True)
    m = geometry_model_at_pose(model=actor, pose=Pose.at(20, 22))
    for x_mm in [-30, 0, 30]:
        for y_mm in [-80, 80]:
            probe = ObstacleVolume(
                "probe", Point3(20 + x_mm / MM, 22 + y_mm / MM, 40 / MM), 1 / MM, 1 / MM, 1 / MM
            )
            assert CollisionSet(terrain_blockers=(probe,)).colliding_terrain_ids(m) == (
                ("probe",) if x_mm * sign > 0 else ()
            )


@pytest.mark.parametrize(
    ("x", "y", "z", "clear"),
    [
        (130, 0, 61, True),
        (130, 0, 62, True),
        (130, 0, 63, False),
        (0, 80, 50, True),
        (30, 80, 50, False),
        (30, -80, 50, False),
        (-30, 80, 21, True),
        (-30, 80, 23, False),
    ],
)
def test_setup_geometry_considers_raised_solids(x: int, y: int, z: int, clear: bool) -> None:
    unit = _issue((0, 1))
    model = geometry_model_at_pose(model=unit.own_models[0], pose=Pose.at(20, 22))
    u, v = 20 + x / MM, 22 + y / MM
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=u,
        center_y_inches=v,
        width_inches=1,
        depth_inches=1,
        display_template_id=None,
    )
    feature = TerrainFeatureDefinition(
        "structure",
        TerrainFeatureKind.BARRICADE_AND_FUEL_PIPES,
        u,
        v,
        1,
        1,
        display.footprint_polygon,
        display,
        walls=(TerrainWallDefinition("edge", u, v, 0, 2 / MM, 2 / MM, z / MM),),
    )
    result = terrain_endpoint_placement_violation(
        model=model,
        unit=unit,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        terrain_features=(feature,),
        violation_code="blocked",
        placement_label="Deployment",
    )
    assert (result is None) == clear
    if result:
        assert result.model_instance_id == model.model_id
        assert result.blocker_id == feature.wall_volumes()[0].terrain_id


def test_same_profile_distinct_fittings() -> None:
    catalog, _, anchor = _inputs()
    factory = UnitFactory(catalog, (anchor,))
    (sheet,) = catalog.datasheets
    saved: list[ModelInstance] = []
    for layout in ["front", "rear"]:
        key = _inputs(layout)[2].stable_identity()
        role = ModelProfileSelection(anchor.model_profile_id, 1, geometry_variant_id=key)
        selection = UnitMusterSelection(layout, sheet.datasheet_id, (role,))
        assert selection == UnitMusterSelection.from_payload(
            json.loads(json.dumps(selection.to_payload()))
        )
        unit = factory.instantiate_unit(army_id="pair", selection=selection, datasheet=sheet)
        (actor,) = unit.own_models
        assert actor.geometry.geometry_source_id == key
        assert key in actor.source_ids
        saved.append(actor)
        without = replace(
            selection, model_profile_selections=(ModelProfileSelection(anchor.model_profile_id, 1),)
        )
        with pytest.raises(UnitFactoryError):
            factory.instantiate_unit(army_id="pair", selection=without, datasheet=sheet)
        for anchors in [(), (_inputs("rear")[2],)]:
            with pytest.raises(UnitFactoryError):
                UnitFactory(catalog, anchors).instantiate_unit(
                    army_id="pair", selection=selection, datasheet=sheet
                )
    a, b = saved
    assert a.model_instance_id != b.model_instance_id
    assert a.wargear_ids == b.wargear_ids
    assert a.geometry != b.geometry


def test_pre_session_shape_is_optional_only_for_ordinary_profiles() -> None:
    _, _, anchor = _inputs()
    ordinary = ModelProfileSelection("unrelated", 1)
    assert ordinary.to_payload() == {"model_profile_id": "unrelated", "model_count": 1}
    assert ModelProfileSelection.from_payload(ordinary.to_payload()) == ordinary
    key = anchor.stable_identity()
    invalid: list[object] = [None, True, 0, [], {}, "", key + "drift"]
    for value in invalid:
        bad = json.loads(json.dumps(ordinary.to_payload()))
        bad["model_profile_id"] = anchor.model_profile_id
        bad["geometry_variant_id"] = value
        with pytest.raises(ListValidationError):
            ModelProfileSelection.from_payload(bad)
    with pytest.raises(ListValidationError):
        ModelProfileSelection("unrelated", 1, geometry_variant_id=key)
    with pytest.raises(ListValidationError):
        ModelProfileSelection(anchor.model_profile_id, 2, geometry_variant_id=key)
