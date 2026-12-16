"""December World Eaters profile heights and their physical visibility consequences."""

import json
from pathlib import Path

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import config_for_cult

from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.core.visibility import TerrainVisibilityContext
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Point3, Pose
from warhammer40k_core.geometry.terrain import ObstacleVolume
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

_EVIDENCE = Path("data/source_audits/world_eaters_2026_12/geometry.json")
_ESTIMATES = {
    "000002622:kharn-the-betrayer-epic-hero": 48,
    "000002623:lord-invocatus-epic-hero": 90,
    "000002624:daemon-prince-of-khorne": 80,
    "000002625:lord-on-juggernaut": 85,
    "000002627:khorne-berzerkers": 40,
    "000002628:dishonoured": 45,
    "000002628:jakhal-pack-leader": 32,
    "000002628:jakhals": 32,
    "000002630:eightbound": 52,
    "000002631:exalted-eightbound": 55,
    "000002640:chaos-rhino": 75,
    "000002757:daemon-prince-of-khorne-with-wings": 127,
    "000004076:blood-herald": 44,
    "000004076:goremongers": 38,
    "000004103:slaughterbound": 58,
    "000004207:defiler": 120,
}
_RETAINED = {
    "000002621:angron-epic-hero": 175,
    "000002638:forgefiend": 95,
    "000002627:khorne-berzerker-champion": 53,
    "000002630:eightbound-champion": 67,
    "000002631:exalted-eightbound-champion": 60,
}


def test_registered_berzerkers_heights_and_provenance() -> None:
    current = current_tournament_muster("berzerkers", army_id="we", player_id="player-a")
    source = json.loads(_EVIDENCE.read_bytes())
    profiles = {
        p.model_profile_id: p for sheet in current.catalog.datasheets for p in sheet.model_profiles
    }
    (world_eaters,) = (
        f for f in mfm_2026_12.source_package().factions if f.faction_id == "world-eaters"
    )
    prices = {u.unit_id: u.source_id for u in world_eaters.units}
    expected = _ESTIMATES | _RETAINED
    assert {g.model_profile_id for g in current.model_geometries} == expected.keys()
    for record in current.model_geometries:
        profile = record.model_profile_id
        (height,) = (
            e for e in record.evidence if e.measurement_kind is GeometryMeasurementKind.HEIGHT
        )
        assert height.reviewer_status is GeometryReviewStatus.PROVISIONAL_ESTIMATE
        assert height.source_units is GeometrySourceUnits.MILLIMETERS
        assert dict(height.source_dimensions) == {"height": float(expected[profile])}
        assert record.height.height_inches == expected[profile] / 25.4
        if profile in _ESTIMATES:
            assert height.evidence_kind is GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE
            assert height.document_reference == _EVIDENCE.as_posix()
            assert height.source_id == f"world-eaters:2026-12:height:{profile}"
            row = source["profiles"][profile]
            assert height.source_id == row["source_id"]
            assert height.source_id in record.source_ids
            assert prices[row["unit_id"]] in profiles[profile].source_ids
        elif profile.endswith("-champion"):
            assert height.evidence_kind is GeometryEvidenceKind.UNVERIFIED_ESTIMATE
        else:
            assert height.evidence_kind is GeometryEvidenceKind.CROWD_SOURCED_MEASUREMENT
        (footprint,) = (
            e for e in record.evidence if e.measurement_kind is GeometryMeasurementKind.FOOTPRINT
        )
        if profile == "000002640:chaos-rhino":
            assert dict(footprint.source_dimensions) == {"length": 115.0, "width": 75.0}
        else:
            assert footprint.evidence_kind is GeometryEvidenceKind.OFFICIAL_BASE_SIZE
            assert footprint.reviewer_status is GeometryReviewStatus.ACCEPTED


def test_berzerkers_muster_keeps_individual_icon_bearers_and_stock_heights() -> None:
    current = current_tournament_muster("berzerkers", army_id="we", player_id="player-a")
    army = muster_army(
        catalog=current.catalog, request=current.request, model_geometries=current.model_geometries
    )
    expected = _ESTIMATES | _RETAINED
    icons = {"000002627:icon-of-khorne", "000002628:icon-of-khorne"}
    bearers: set[str] = set()
    for unit in army.units:
        for model in unit.own_models:
            if icons.intersection(model.wargear_ids):
                bearers.add(model.model_instance_id)
            else:
                assert model.geometry.height_inches == expected[model.model_profile_id] / 25.4
    assert bearers == {
        "we:khorne-berzerkers-1:000002627:khorne-berzerkers:003",
        "we:khorne-berzerkers-2:000002627:khorne-berzerkers:003",
        "we:jakhals:000002628:jakhals:002",
    }


def test_estimates_cover_current_unit_ids_without_admitting_missing_geometry() -> None:
    data = json.loads(_EVIDENCE.read_bytes())
    units = {
        f.faction_id: {u.unit_id for u in f.units} for f in mfm_2026_12.source_package().factions
    }
    shared = data["blood_legions"]
    assert set(shared) <= units["chaos-daemons"]
    assert {row["geometry_owner"] for row in shared.values()} == {"chaos-daemons"}
    assert {unit: row["supplied_height_mm"] for unit, row in shared.items()} == {
        "bloodcrushers": 65,
        "bloodletters": 42,
        "bloodthirster": 210,
        "flesh-hounds": 40,
        "skarbrand": 145,
    }
    for row in data["retained_measurements"].values():
        assert _RETAINED[row["model_profile_id"]] == row["retained_height_mm"]
    active = data["profiles"]
    assert {profile: row["height_mm"] for profile, row in active.items()} == _ESTIMATES
    assert units["world-eaters"] == (
        {row["unit_id"] for row in active.values()}
        | set(data["height_only_mm"])
        | set(data["retained_measurements"])
        | set(shared)
    )
    assert data["height_only_mm"] == {
        "chaos-land-raider": 85,
        "chaos-predator-annihilator": 78,
        "chaos-predator-destructor": 78,
        "chaos-spawn": 60,
        "chaos-terminators": 48,
        "helbrute": 80,
        "heldrake": 130,
        "khorne-lord-of-skulls": 180,
        "master-of-executions": 48,
        "maulerfiend": 115,
    }


@pytest.mark.parametrize(
    ("unit", "profiles"),
    [
        (
            "jakhals",
            {"000002628:dishonoured": 1, "000002628:jakhal-pack-leader": 1, "000002628:jakhals": 8},
        ),
        ("goremongers", {"000004076:blood-herald": 1, "000004076:goremongers": 7}),
    ],
)
def test_mixed_units_see_over_a_40_mm_wall_only_with_the_taller_model(
    unit: str, profiles: dict[str, int]
) -> None:
    config = config_for_cult()
    catalog = config.army_catalog
    assert catalog is not None
    groups = [
        muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
        .unit_by_id(f"{request.army_id}:{unit}")
        .own_models
        for request in config.army_muster_requests
    ]
    for group in groups:
        assert len(group) == sum(profiles.values())
        for profile, count in profiles.items():
            assert sum(m.model_profile_id == profile for m in group) == count
    wall = ObstacleVolume("wall", Point3(5, 5, 0), 1, 6, 40 / 25.4)
    for profile in profiles:
        # Compare two identical stock sculpts across the same wall, one from each side.
        observer, target = (
            next(
                m
                for m in group
                if m.model_profile_id == profile and "000002628:icon-of-khorne" not in m.wargear_ids
            )
            for group in groups
        )
        assert target.geometry.height_inches == _ESTIMATES[profile] / 25.4
        context = TerrainVisibilityContext.from_ruleset_descriptor(
            ruleset_descriptor=config.ruleset_descriptor,
            los_cache_key=profile,
            observer_model=geometry_model_at_pose(model=observer, pose=Pose.at(2, 5)),
            target_models=(geometry_model_at_pose(model=target, pose=Pose.at(8, 5)),),
            target_model_keywords=((target.model_instance_id, target.keywords),),
            terrain_volumes=(wall,),
        )
        assert context.has_line_of_sight() is (_ESTIMATES[profile] > 40)
