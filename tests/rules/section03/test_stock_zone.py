"""Exercise deployed stock front edges using each route's own catalog and layout."""

import json
from collections.abc import Iterator
from dataclasses import replace
from fractions import Fraction
from math import sqrt
from pathlib import Path
from typing import Any

import pytest

from tests.support.reactive_stock import config, stock_control
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import native_state, placement
from tests.support.section03_setup import deployment_case
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementProposal,
    DeploymentPlacementRequest,
    create_empty_deployment_battlefield_state,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.deployment_geometry import ordinary_fortification_setup
from warhammer40k_core.engine.fitted_geometry import apply_fit, ordinary_stock_deployment
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import GameLifecycleError, SetupStep
from warhammer40k_core.engine.reserves import StrategicReserveDeclaration
from warhammer40k_core.engine.rules_units import RulesUnitComponent, RulesUnitView
from warhammer40k_core.engine.unit_factory import UnitFactory, UnitFactoryError, UnitInstance
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.physical_visibility import physical_model_visibility_prisms
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.visibility_exact import CORRIDOR_RADIUS
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.necron_constructs_v1008 import (
    construct_geometry,
)

_DATA = Path(__file__).parents[2] / "data"


def _rows(family: str) -> Iterator[tuple[UnitInstance, float, float]]:
    if family == "reactive-move-stock-v1008":
        catalog, records, _ = stock_control()
        request = config("darkflight-pursuit", "darkflight-pursuit").army_muster_requests[0]
        (pick,) = request.unit_selections
        sheet = catalog.datasheet_by_id(pick.datasheet_id)
        assert sheet.source_ids == ("faction-app:dark-angels:datasheet:sammael:app-data-1008",)
        (rider,) = sheet.model_profiles
        assert rider.model_profile_id == "dark-angels:sammael:sammael"
        yield _unit(UnitFactory(catalog, records), pick), 67.0, 0.0
        return
    raw = (_DATA / f"{family}.json").read_bytes()
    if family in ("stock-fleet", "stock-klos", "stock-mounted", "stock-imperial"):
        payload = json.loads(raw)
        for row in [payload] if family == "stock-klos" else payload:
            record = ModelGeometryCatalogRecord.from_payload(row["record"])
            factory = UnitFactory(ArmyCatalog.from_payload(row["catalog"]), (record,))
            unit = _unit(factory, UnitMusterSelection.from_payload(row["selection"]))
            if family == "stock-fleet":
                parts = record.footprint.parts
                if record.support_base is not None:
                    parts += record.support_base.parts
                yield unit, 25.4 * max(p.offset_x_inches + p.radius_x_inches for p in parts), 0.0
            elif family == "stock-klos":
                yield unit, 95.5, 0.0
            elif family == "stock-imperial":
                yield unit, 85.0, 0.0
            else:
                yield unit, 75.0 if unit.datasheet_id.endswith("/impulsor") else 57.5, 0.0
        return
    if family == "stock-marine-hover":
        # The six default fits have no Lancer or Executioner gun extension.
        for row in json.loads(raw):
            record = ModelGeometryCatalogRecord.from_payload(row["record"])
            factory = UnitFactory(ArmyCatalog.from_payload(row["catalog"]), (record,))
            pick = UnitMusterSelection.from_payload(row["selection"])
            unit = _unit(factory, pick)
            yield unit, 87.5 if unit.datasheet_id.endswith("/repulsor") else 77.5, 0.0
        return
    if family == "stock-necron-constructs":
        rows: dict[str, Any] = json.loads(raw)
        factory = UnitFactory(
            ArmyCatalog.from_payload(rows["catalog"]),
            (
                ModelGeometryCatalogRecord.from_payload(rows["warden"]),
                *(construct_geometry(k) for k in rows["cases"]),
            ),
        )
        for name, (reach, yaw) in {
            "monolith": (75 * sqrt(2), 45.0),
            "obelisk": (92.5, 0.0),
            "tesseract-vault": (125.0, 0.0),
        }.items():
            pick = UnitMusterSelection.from_payload(
                rows["cases"][name]["request"]["unit_selections"][1]
            )
            yield _unit(factory, pick), reach, yaw
        return
    if family == "stock-hull-v1":
        cases: list[dict[str, Any]] = json.loads(raw)
        cases.append(json.loads((_DATA / "stock-hull-inferno-v1.json").read_bytes()))
    else:
        other: dict[str, Any] = json.loads(raw)
        cases = list(other.values())
    for row in cases:
        catalog = ArmyCatalog.from_payload(row["catalog"])
        (sheet,) = catalog.datasheets
        if family == "stock-vehicles":
            (fit,) = [v for k, v in row["fits"].items() if k != "paired"]
            record = ModelGeometryCatalogRecord.from_payload(fit["record"])
            # The gun extends beyond the tracks and the blade beyond the skiff hull.
            tank = "bare" in row["fits"]
            reach = 100.0 if tank else 95.0
            layout = record.stable_identity() if tank else None
        else:
            record = ModelGeometryCatalogRecord.from_payload(row["record"])
            wagon = sheet.datasheet_id.endswith(("/gunwagon", "/battlewagon"))
            reach = 85.0 if family == "land-raider-stock" or wagon else 57.5
            layout = record.stable_identity()
        if family == "stock-hull-v1":
            pick = UnitMusterSelection.from_payload(row["selection"])
        else:
            profile = ModelProfileSelection(record.model_profile_id, 1, layout)
            pick = UnitMusterSelection("stock", sheet.datasheet_id, (profile,))
        yield _unit(UnitFactory(catalog, (record,)), pick), reach, 0.0


def _unit(factory: UnitFactory, pick: UnitMusterSelection) -> UnitInstance:
    unit = factory.instantiate_unit(
        army_id="section02",
        selection=pick,
        datasheet=factory.catalog.datasheet_by_id(pick.datasheet_id),
    )
    restored = UnitInstance.from_payload(unit.to_payload())
    assert unit == apply_fit(factory, restored)
    return restored


def _paired_russ() -> Iterator[UnitInstance]:
    data: dict[str, Any] = json.loads((_DATA / "stock-vehicles.json").read_bytes())
    row = data["astra-militarum/units/leman-russ-battle-tank"]
    catalog = ArmyCatalog.from_payload(row["catalog"])
    (sheet,) = catalog.datasheets
    options = {o.option_id: o for o in sheet.wargear_options}
    bare = ModelGeometryCatalogRecord.from_payload(row["fits"]["bare"]["record"])
    paired = ModelGeometryCatalogRecord.from_payload(row["fits"]["paired"]["record"])
    factory = UnitFactory(catalog, (bare,))
    profile = ModelProfileSelection(paired.model_profile_id, 1, paired.stable_identity())
    # Only the four single-option sponson choices have a verified stock fit.
    for counts in row["fits"]["paired"]["options"]:
        if len(counts) == 1:
            ((key, n),) = counts.items()
            assert n == 1
            gear = options[key].allowed_wargear_ids
            choice = WargearSelection(key, profile.model_profile_id, gear, n)
            pick = UnitMusterSelection("stock", sheet.datasheet_id, (profile,), (choice,))
            yield _unit(factory, pick)


@pytest.mark.parametrize(
    ("family", "count"),
    [
        ("stock-hull-v1", 11),
        ("stock-marine-hover", 6),
        ("stock-mounted", 4),
        ("stock-klos", 1),
        ("stock-imperial", 6),
        ("stock-fleet", 78),
        ("land-raider-stock", 4),
        ("predator-bare", 8),
        ("stock-vehicles", 5),
        ("stock-necron-constructs", 3),
        ("reactive-move-stock-v1008", 1),
    ],
)
def test_stock_front_at_deployment_boundary(
    family: str,
    count: int,
    section03_definitions: Section02Definitions,
    section03_setup_mission: MissionSetup,
) -> None:
    from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose

    cases = list(_rows(family))
    assert len({unit.datasheet_id for unit, _, _ in cases}) == len(cases) == count
    if family == "stock-fleet":
        # Explicit reach from the chassis centre. Long weapons use the owner's
        # overall length along +X, with only a bounding envelope across the width.
        limits = {
            "caladius-annihilator-grav-tank": (87.5, 87.5, 57.5),
            "caladius-grav-tank": (112.5, 87.5, 57.5),
            "coronus-grav-carrier": (105.0, 105.0, 60.0),
            "pallas-grav-attack": (57.5, 57.5, 37.5),
            "invader-atvs": (45.0, 45.0, 37.5),
            "storm-speeder-hailstrike": (67.5, 67.5, 52.5),
            "storm-speeder-hammerstrike": (67.5, 67.5, 52.5),
            "storm-speeder-thunderstrike": (67.5, 67.5, 52.5),
            "gladiator-lancer": (117.5, 77.5, 50.0),
            "repulsor-executioner": (125.0, 90.0, 55.0),
            "baneblade": (152.5, 112.5, 87.5),
            "banesword": (152.5, 112.5, 87.5),
            "shadowsword": (162.5, 112.5, 87.5),
            "ravenwing-darkshroud": (77.5, 77.5, 57.5),
            "land-speeder-vengeance": (77.5, 77.5, 57.5),
        }
        checked = 0
        for unit, reach, _ in tuple(cases):
            key = unit.datasheet_id.rsplit("/", 1)[-1]
            if key in limits:
                front, rear, side = limits[key]
                assert abs(reach - front) < 1e-10
                cases.extend(((unit, rear, 180.0), (unit, side, 90.0), (unit, side, 270.0)))
                checked += 1
        assert checked == 17
    elif family == "stock-vehicles":
        paired = list(_paired_russ())
        assert len({unit.wargear_selections for unit in paired}) == len(paired) == 4
        # Hulls are measured from the placement origin. The Raider's +4 mm
        # offset is already included in the 86 mm stern and 95 mm blade.
        for unit, _, _ in tuple(cases):
            if unit.datasheet_id.endswith(("/raider", "/ynnari-raider", "/ravager")):
                cases.append((unit, 86.0, 180.0))
            half_width = 52.5 if unit.datasheet_id.endswith("/ravager") else 42.5
            cases.extend((unit, half_width, yaw) for yaw in (90.0, 270.0))
        cases.extend((unit, 52.5, yaw) for unit in paired for yaw in (90.0, 270.0))
    elif family == "stock-klos":
        (tank,) = cases
        cases.append((tank[0], 95.0, 180.0))
        cases.extend((tank[0], 63.5, yaw) for yaw in (90.0, 270.0))
    elif family == "stock-mounted":
        for unit, reach, _ in tuple(cases):
            # The Impulsor support extends 2.5 mm beyond each hull side.
            width = 50.0 if reach == 75.0 else 42.5
            cases.append((unit, reach, 180.0))
            cases.extend((unit, width, yaw) for yaw in (90.0, 270.0))
    elif family == "stock-marine-hover":
        for unit, reach, _ in tuple(cases):
            half_width = 55.0 if unit.datasheet_id.endswith("/repulsor") else 50.0
            cases.append((unit, reach, 180.0))
            cases.extend((unit, half_width, yaw) for yaw in (90.0, 270.0))
            cases.append((unit, (reach + half_width) / sqrt(2), 45.0))
    elif family in ("land-raider-stock", "stock-imperial"):
        for unit, _, _ in tuple(cases):
            if family == "stock-imperial":
                cases.append((unit, 85.0, 180.0))
            cases.extend((unit, 55.0, yaw) for yaw in (90.0, 270.0))
    for unit, reach, yaw in cases:
        for gap in (-0.01, 0.01):
            pose = Pose.at(18 - (reach + gap) / 25.4, 22, 0, yaw)
            # Probe the same edge as deployment, including raised parts. The
            # ray crosses the board parallel to the boundary at each part's mid-height.
            body = geometry_model_at_pose(model=unit.own_models[0], pose=pose)
            edge = 18 + CORRIDOR_RADIUS
            blocked = False
            for part in physical_model_visibility_prisms(body):
                z = (part.lower + part.upper) / 2
                if part.intersects_corridor((edge, Fraction(0), z), (edge, Fraction(44), z)):
                    blocked = True
                    break
            assert blocked == (gap < 0), (unit.datasheet_id, yaw, gap)
            state = native_state(section03_definitions, unit)
            request, proposal = deployment_case(state, unit, section03_setup_mission, (pose,))
            proposal = replace(proposal, ruleset_descriptor_hash=request.ruleset_descriptor_hash)
            field = create_empty_deployment_battlefield_state(state=state)
            state.battlefield_state = field
            descriptor = state.runtime_ruleset_descriptor()
            before = state.to_payload()
            result = resolve_deployment_placement(
                state=state, ruleset_descriptor=descriptor, request=request, proposal=proposal
            )
            assert state.to_payload() == before
            infiltrates = unit.datasheet_id.endswith("/skull-altar")
            requires_split = unit.datasheet_id.endswith("/convergence-of-dominion")
            assert result.is_valid == ((infiltrates or gap > 0) and not requires_split), (
                unit.datasheet_id,
                gap,
                result.violations,
            )
            assert (result.transition_batch is not None) == result.is_valid
            expected: set[str] = (
                {"deployment_zone_violation"} if gap < 0 and not infiltrates else set()
            )
            if requires_split:
                expected.add("fortification_deployment_unsupported")
            assert {v.violation_code.value for v in result.violations} == expected
            state.battlefield_state = BattlefieldRuntimeState.from_payload(field.to_payload())
            repeated = resolve_deployment_placement(
                state=state,
                ruleset_descriptor=descriptor,
                request=DeploymentPlacementRequest.from_payload(request.to_payload()),
                proposal=DeploymentPlacementProposal.from_payload(proposal.to_payload()),
            )
            assert result.to_payload() == repeated.to_payload()
            assert state.to_payload() == before


@pytest.mark.parametrize(
    ("slug", "width", "maximum"),
    [("hippogriff-afv", 82, 2), ("invader-atvs", 75, 2), ("piranhas", 110, 3)],
)
def test_stock_formation(
    section03_definitions: Section02Definitions,
    section03_setup_mission: MissionSetup,
    slug: str,
    width: int,
    maximum: int,
) -> None:
    (row,) = (
        item
        for item in json.loads((_DATA / "stock-fleet.json").read_bytes())
        if item["selection"]["datasheet_id"].endswith("/" + slug)
    )
    record = ModelGeometryCatalogRecord.from_payload(row["record"])
    catalog = ArmyCatalog.from_payload(row["catalog"])
    (sheet,) = catalog.datasheets
    factory = UnitFactory(catalog, (record,))
    selection = UnitMusterSelection.from_payload(row["selection"])
    (profile,) = selection.model_profile_selections
    assert sheet.composition[0].max_models == maximum

    def pick(count: int) -> UnitMusterSelection:
        return replace(selection, model_profile_selections=(replace(profile, model_count=count),))

    with pytest.raises(UnitFactoryError, match="invalid"):
        factory.instantiate_unit(army_id="section02", selection=pick(maximum + 1), datasheet=sheet)
    changed = replace(sheet, name="altered")
    with pytest.raises(UnitFactoryError, match="source or count"):
        UnitFactory(replace(catalog, datasheets=(changed,)), (record,)).instantiate_unit(
            army_id="section02", selection=pick(2), datasheet=changed
        )
    for count in range(2, maximum + 1):
        unit = _unit(factory, pick(count))
        assert len({model.model_instance_id for model in unit.own_models}) == count
        for model in unit.own_models:
            assert sorted(model.wargear_ids) == sorted(row["gear"])
            assert model.geometry.geometry_source_id == record.stable_identity()
        damaged = unit.to_payload()
        damaged["own_models"][-1]["wargear_ids"].pop()
        with pytest.raises(UnitFactoryError, match="No approved hull"):
            apply_fit(factory, UnitInstance.from_payload(damaged))
        displaced = unit.to_payload()
        displaced["own_models"][-1]["geometry"]["height_source_id"] = "wrong:height"
        with pytest.raises(UnitFactoryError, match="geometry projection"):
            apply_fit(factory, UnitInstance.from_payload(displaced))
        for separation, expected in (
            (width - 0.01, "model_overlap"),
            (width + 0.01, ""),
            (width + 80, "unit_coherency_broken"),
        ):
            poses = tuple(Pose.at(9, 12 + i * separation / 25.4) for i in range(count))
            state = native_state(section03_definitions, unit, poses)
            req, proposal = deployment_case(state, unit, section03_setup_mission, poses)
            proposal = replace(proposal, ruleset_descriptor_hash=req.ruleset_descriptor_hash)
            field = create_empty_deployment_battlefield_state(state=state)
            state.battlefield_state = field
            before = state.to_payload()
            result = resolve_deployment_placement(
                state=state,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                request=req,
                proposal=proposal,
            )
            assert state.to_payload() == before
            assert {v.violation_code.value for v in result.violations} == (
                {expected} if expected else set()
            )
            assert result.is_valid == (not expected)
            state.battlefield_state = BattlefieldRuntimeState.from_payload(field.to_payload())
            restored = resolve_deployment_placement(
                state=state,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                request=DeploymentPlacementRequest.from_payload(req.to_payload()),
                proposal=DeploymentPlacementProposal.from_payload(proposal.to_payload()),
            )
            assert result.to_payload() == restored.to_payload()
            assert state.to_payload() == before


def test_altar_infiltration(
    section03_definitions: Section02Definitions, section03_setup_mission: MissionSetup
) -> None:
    (row,) = (
        r
        for r in json.loads((_DATA / "stock-fleet.json").read_bytes())
        if r["selection"]["datasheet_id"].endswith("/skull-altar")
    )
    catalog = ArmyCatalog.from_payload(row["catalog"])
    (sheet,) = catalog.datasheets
    factory = UnitFactory(catalog, (ModelGeometryCatalogRecord.from_payload(row["record"]),))
    pick = UnitMusterSelection.from_payload(row["selection"])
    unit = _unit(factory, pick)
    enemy = factory.instantiate_unit(army_id="enemy", selection=pick, datasheet=sheet)
    (marker,) = unit.datasheet_abilities
    assert marker.source_id == "43525ce5286c52fa5ca450d4589d6bc19085e10f88c9b487fd3baa75c662a590"
    for gap in (7.99, 8.0, 8.01):
        # The opposing hull starts exactly at the near edge of its deployment zone.
        poses = (Pose.at(42 - gap - 2.5, 12),)
        opposing = (Pose.at(44.5, 12),)
        state = native_state(section03_definitions, unit, poses, enemy=enemy, enemy_poses=opposing)
        req, prop = deployment_case(state, unit, section03_setup_mission, poses)
        assert state.battlefield_state is not None
        state.battlefield_state = state.battlefield_state.with_added_unit_placement(
            placement(enemy, opposing, enemy=True)
        )
        before = state.to_payload()
        result = resolve_deployment_placement(
            state=state,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            request=req,
            proposal=prop,
        )
        codes = {v.violation_code.value for v in result.violations}
        assert result.is_valid == (gap > 8)
        if gap <= 8:
            assert codes == {"infiltrators_enemy_zone_distance", "infiltrators_enemy_unit_distance"}
        else:
            assert not codes
        assert state.to_payload() == before
        state.battlefield_state = BattlefieldRuntimeState.from_payload(
            state.battlefield_state.to_payload()
        )
        repeated = resolve_deployment_placement(
            state=state,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            request=DeploymentPlacementRequest.from_payload(req.to_payload()),
            proposal=DeploymentPlacementProposal.from_payload(prop.to_payload()),
        )
        assert result.to_payload() == repeated.to_payload()
        assert state.to_payload() == before


def test_stock_fortification_authority(section03_setup_mission: MissionSetup) -> None:
    ordinary = {"noctilith-crown", "biged-bossbunka", "tidewall-droneport", "tidewall-gunrig"}
    checked: set[str] = set()
    for row in json.loads((_DATA / "stock-fleet.json").read_bytes()):
        catalog = ArmyCatalog.from_payload(row["catalog"])
        record = ModelGeometryCatalogRecord.from_payload(row["record"])
        factory = UnitFactory(catalog, (record,))
        unit = _unit(factory, UnitMusterSelection.from_payload(row["selection"]))
        slug = unit.datasheet_id.split("/")[-1]
        if "FORTIFICATION" not in unit.keywords:
            assert not ordinary_stock_deployment(unit)
            continue
        checked.add(slug)
        with pytest.raises(GameLifecycleError, match="cannot include FORTIFICATIONS"):
            StrategicReserveDeclaration.for_unit(
                unit=unit,
                player_id="owner",
                unit_points=100,
                embarked_unit_points=0,
                points_limit=1000,
            )
        assert ordinary_stock_deployment(unit) == (slug in ordinary)
        if slug in ordinary:
            view = RulesUnitView(
                unit.unit_instance_id, "owner", (RulesUnitComponent(unit, "unit"),)
            )
            mission = section03_setup_mission
            assert ordinary_fortification_setup(mission, SetupStep.DEPLOY_ARMIES, view)
            assert not ordinary_fortification_setup(mission, SetupStep.REDEPLOY_UNITS, view)
            for altered in (
                replace(mission, source_id="wrong:source"),
                replace(mission, source_version="0"),
                replace(mission, mission_pack_id="wrong:pack"),
            ):
                assert not ordinary_fortification_setup(altered, SetupStep.DEPLOY_ARMIES, view)
            assert not ordinary_stock_deployment(
                replace(unit, datasheet_source_ids=("wrong:source",))
            )
            saved = unit.to_payload()
            saved["own_models"][0]["geometry"]["height_source_id"] = "wrong:height"
            assert not ordinary_stock_deployment(UnitInstance.from_payload(saved))
    assert checked == ordinary | {"skull-altar", "convergence-of-dominion"}


def test_stock_fortification_fits_both_stepped_zones() -> None:
    from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
    from warhammer40k_core.geometry.setup_fit import base_fits_region

    # The box centre is too close to the inward corner. The outer ends fit.
    zone = ((44.0, 0.0), (0.0, 0.0), (0.0, 12.0), (22.0, 12.0), (22.0, 20.0), (44.0, 20.0))
    units = [
        unit
        for unit, _, _ in _rows("stock-fleet")
        if unit.datasheet_id.endswith(
            ("/noctilith-crown", "/tidewall-droneport", "/tidewall-gunrig")
        )
    ]
    assert len(units) == 3
    for unit in units:
        base = geometry_model_at_pose(model=unit.own_models[0], pose=Pose.at(22, 10)).base
        for ring in (zone, tuple((44.0 - x, 60.0 - y) for x, y in zone)):
            assert base_fits_region(base, (ring,))


@pytest.mark.parametrize(
    ("kit", "dimensions", "support"),
    [
        ("fire-prism", (185, 135, 75), 60),
        ("deathstrike", (150, 85, 105), None),
    ],
)
def test_frame_envelope_without_weapon_admission(
    kit: str, dimensions: tuple[int, int, int], support: int | None
) -> None:
    """Check owner envelopes without substituting or removing mandatory weapons."""
    from warhammer40k_core.engine.fitted_geometry import digest
    from warhammer40k_core.engine.large_model_setup import battlefield_region
    from warhammer40k_core.geometry.base import CircularBase, RectangularBase
    from warhammer40k_core.geometry.model_body import ModelBodyPart
    from warhammer40k_core.geometry.setup_fit import model_wholly_within_regions
    from warhammer40k_core.geometry.volume import Model, ModelVolume

    root = _DATA.parents[1] / "data/source_audits/december_v1008"
    source = json.loads((root / "geometry.json").read_bytes())
    estimate = source["estimates"][kit]
    (model_id,) = [
        key
        for key, row in source["units"][kit]["profiles"].items()
        if row["route"].endswith("/" + kit) and row["printed_frame"]
    ]
    profile = json.loads((root / "models.json").read_bytes())[model_id]
    route = profile["route"]
    assert route == source["units"][kit]["profiles"][model_id]["route"]
    assert profile["printed_FRAME_marker_on_datasheet"] is True
    card = json.loads((root / "routes.json").read_bytes())[route]["raw_main_sha256"]
    source_digest = {
        "fire-prism": "846f8e67da6f4a0551b27f7e3a3d3e3fa96777ca4a2766c13c51a694867cc16a",
        "deathstrike": "ec74a30b4136cddf7fe801036bb45ee5172fa183677fa65e9849427c00ae99de",
    }[kit]
    assert digest([card, model_id, profile, source["units"][kit], estimate]) == source_digest
    assert (
        tuple(estimate[f"approx_{axis}_mm"] for axis in ("length", "width", "height")) == dimensions
    )
    assert estimate["base"] == ("Use model" if support is None else f"{support} mm flying base")
    length, width, height = (n / 25.4 for n in dimensions)
    hull = RectangularBase(length, width)
    parts = (
        ()
        if support is None
        else (
            ModelBodyPart(
                "envelope",
                hull,
                0.0,
                0.0,
                0.0,
                height,
                "estimate:" + digest(estimate),
                is_hull_projection=True,
            ),
        )
    )
    zone = (battlefield_region(18.0, 44.0),)
    for yaw, extent in ((0.0, length), (90.0, width), (180.0, length), (270.0, width)):
        for gap in (-0.01, 0.01):
            model = Model(
                "draft-model:" + model_id,
                Pose.at(18.0 - extent / 2 - gap / 25.4, 22.0, 0.0, yaw),
                hull if support is None else CircularBase(support / 50.8),
                ModelVolume(height),
                parts,
                True,
            )
            saved = Model.from_payload(json.loads(json.dumps(model.to_payload())))
            assert saved == model
            assert model_wholly_within_regions(saved, zone) == (gap > 0)
            # Probe the same restored envelope as a physical sight blocker. The
            # corridor has horizontal width, but no vertical clearance allowance.
            prisms = physical_model_visibility_prisms(saved)
            x = Fraction(saved.pose.position.x)
            y = Fraction(saved.pose.position.y)
            front = x + Fraction(extent / 2) + CORRIDOR_RADIUS
            offset = Fraction(gap / 25.4)
            for line_x, z in (
                (front + offset, Fraction(height / 2)),
                (x, Fraction(height) + offset),
            ):
                start = (line_x, y - 6, z)
                end = (line_x, y + 6, z)
                assert any(part.intersects_corridor(start, end) for part in prisms) == (gap < 0)
            if support is not None:
                assert model_wholly_within_regions(replace(saved, body_parts=()), zone)


def test_starstele_neighbor_distance_before_separation() -> None:
    """Each pylon needs a neighbor. This does not execute the subsequent split."""
    from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
    from warhammer40k_core.geometry.measurement import DistanceMeasurementContext

    (unit,) = [
        unit
        for unit, _, _ in _rows("stock-fleet")
        if unit.datasheet_id.endswith("/convergence-of-dominion")
    ]
    (pylon,) = unit.own_models
    for centers, expected in (
        ((5.0,), (False,)),
        ((5.0, 16.99998), (True, True)),
        ((5.0, 17.0), (True, True)),
        ((5.0, 17.00002), (False, False)),
        ((5.0, 16.0, 27.0), (True, True, True)),
        ((5.0, 16.0, 28.00002), (True, True, False)),
    ):
        models = tuple(
            geometry_model_at_pose(
                model=replace(pylon, model_instance_id=f"member-{index}"), pose=Pose.at(x, 11.0)
            )
            for index, x in enumerate(centers)
        )
        covered: list[bool] = []
        for target in models:
            neighbors: list[bool] = []
            for source in models:
                if source.model_id == target.model_id:
                    continue
                pair = DistanceMeasurementContext.from_models(source, target)
                restored = DistanceMeasurementContext.from_payload(pair.to_payload())
                within = pair.target_wholly_within_distance(12)
                assert restored.target_wholly_within_distance(12) == within
                neighbors.append(within)
            covered.append(any(neighbors))
        assert tuple(covered) == expected
