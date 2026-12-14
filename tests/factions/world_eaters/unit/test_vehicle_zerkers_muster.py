"""Strict December Vehicle Zerkers admission and miniature geometry."""

import math
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.base import RectangularBase
from warhammer40k_core.geometry.collision import CollisionSet
from warhammer40k_core.geometry.physical_model import physical_prisms
from warhammer40k_core.geometry.pose import Point3, Pose
from warhammer40k_core.geometry.terrain import ObstacleVolume
from warhammer40k_core.rules.faction_source_governance import validate_faction_source_audit_bytes
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def test_vehicle_zerkers_exact_muster() -> None:
    m = current_tournament_muster("vehicle-zerkers", army_id="we", player_id="player-a")
    assert m.request.roster_legality_required
    assert {
        p.name: (p.strength.final, p.armor_penetration.final)
        for w in m.catalog.wargear
        for p in w.weapon_profiles
        if p.profile_id.startswith("000002634:combi-")
    } == {"Combi-bolter": (5, -1), "Combi-weapon": (5, -1)}
    assert m.request.force_disposition_id == "purge-the-foe"
    assert m.request.detachment_selection.detachment_ids == ("berzerker-warband", "brazen-engines")
    assert m.request.warlord_selection is not None
    assert m.request.warlord_selection.unit_selection_id == "angron"
    report = calculate_mfm_army_points(
        catalog=m.catalog, request=m.request, source_package=prices.source_package()
    )
    assert report.total_points == 1990
    assert {row.unit_selection_id: row.total_points for row in report.unit_lines} == {
        "angron": 350,
        "kharn-the-betrayer": 115,
        "khorne-berzerkers-1": 180,
        "chaos-land-raider": 200,
        "forgefiend-1": 165,
        "forgefiend-2": 165,
        "khorne-lord-of-skulls": 505,
        "maulerfiend-1": 140,
        "goremongers": 70,
        "jakhals": 65,
    }
    assert {
        (upgrade.enhancement_id, upgrade.target_unit_selection_id, upgrade.points)
        for upgrade in report.enhancement_lines
    } == {
        ("murder-forged-entity", "chaos-land-raider", 15),
        ("talons-of-butchery", "maulerfiend-1", 20),
    }
    army = muster_army(catalog=m.catalog, request=m.request, model_geometries=m.model_geometries)
    assert army.roster_legality_report.is_legal
    assert len(army.units) == 10
    assert len(army.attached_units) == 1
    assert not army.dedicated_transport_manifests
    assert sum(len(u.own_models) for u in army.units) == 35

    def gear(unit: str) -> Counter[str]:
        return Counter(
            g.split(":")[1]
            for model in army.unit_by_id("we:" + unit).own_models
            for g in model.wargear_ids
        )

    for num in (1, 2):
        assert gear(f"forgefiend-{num}") == {"ectoplasma-cannon": 3, "forgefiend-claws": 1}
    assert gear("chaos-land-raider") == {
        "armoured-tracks": 1,
        "soulshatter-lascannon": 2,
        "twin-heavy-bolter": 1,
    }
    assert gear("khorne-lord-of-skulls") == {
        "gorestorm-cannon": 1,
        "great-cleaver-of-khorne": 1,
        "skullhurler": 1,
    }
    assert gear("maulerfiend-1") == {"maulerfiend-fists": 1, "lasher-tendrils": 1}
    assert gear("goremongers") == {
        "autopistol": 9,
        "chainblade": 6,
        "close-combat-weapon": 8,
        "blood-harpoon": 1,
    }
    assert gear("jakhals") == {
        "autopistol": 9,
        "chainblades": 8,
        "icon-of-khorne": 1,
        "mauler-chainblade": 1,
        "paired-manglers": 1,
    }
    assert gear("khorne-berzerkers-1") == {
        "bolt-pistol": 8,
        "chainblade": 8,
        "icon-of-khorne": 1,
        "khornate-eviscerator": 2,
        "plasma-pistol": 2,
    }


def test_vehicle_geometry_and_clearance_uncertainty() -> None:
    m = current_tournament_muster("vehicle-zerkers", army_id="we", player_id="player-a")
    army = muster_army(catalog=m.catalog, request=m.request, model_geometries=m.model_geometries)
    profiles = {p.model_profile_id: p for s in m.catalog.datasheets for p in s.model_profiles}
    for name, diameter in (
        ("000002621:angron-epic-hero", 100),
        ("000002622:kharn-the-betrayer-epic-hero", 40),
        ("000002628:jakhal-pack-leader", 28.5),
        ("000002628:jakhals", 28.5),
        ("000002628:dishonoured", 40),
        ("000004076:blood-herald", 32),
        ("000004076:goremongers", 32),
        ("000002627:khorne-berzerker-champion", 32),
        ("000002627:khorne-berzerkers", 32),
    ):
        record = next(g for g in m.model_geometries if g.model_profile_id == name)
        (footprint,) = (e for e in record.evidence if e.measurement_kind.value == "footprint")
        assert dict(footprint.source_dimensions) == {"diameter": diameter}
        observed = profiles[name].base_size.diameter_mm
        assert observed is not None
        assert math.isclose(observed, diameter, rel_tol=0, abs_tol=1e-12)
    for key in ("000002639:maulerfiend", "000002638:forgefiend"):
        size = profiles[key].base_size
        assert (size.length_mm, size.width_mm) == (120, 92)
    for key, height in (
        ("chaos-land-raider", 85),
        ("maulerfiend-1", 115),
        ("khorne-lord-of-skulls", 180),
    ):
        assert army.unit_by_id("we:" + key).own_models[0].geometry.height_inches == height / 25.4
    (raider,) = army.unit_by_id("we:chaos-land-raider").own_models
    model = geometry_model_at_pose(model=raider, pose=Pose.at(12, 10))
    assert model.measures_every_part
    assert len(physical_prisms(model)) == 5
    assert model.base == RectangularBase(170 / 25.4, 100 / 25.4)
    # The alternate assembly changes only the outer edge of each housing.
    # The two estimates disagree at six inches, so this cannot certify a fit.
    expanded = replace(
        model,
        body_parts=tuple(
            replace(
                p,
                base=RectangularBase(40 / 25.4, 28 / 25.4),
                offset_y_inches=(64 if p.offset_y_inches > 0 else -64) / 25.4,
            )
            if p.part_id.endswith("-housing")
            else p
            for p in model.body_parts
        ),
    )

    def gate(gap: float) -> CollisionSet:
        return CollisionSet(
            terrain_blockers=tuple(
                ObstacleVolume(
                    side, Point3(12, 10 + sign * (gap / 2 + 10) / 25.4, 0), 4 / 25.4, 20 / 25.4, 4
                )
                for side, sign in (("left", 1), ("right", -1))
            )
        )

    assert len(gate(120).colliding_terrain_ids(model)) == 2
    assert not gate(152.4).colliding_terrain_ids(model)
    assert len(gate(152.4).colliding_terrain_ids(expanded)) == 2
    assert not gate(165).colliding_terrain_ids(expanded)


def test_brazen_source_and_vehicle_pages() -> None:
    raw = Path("data/source_audits/world_eaters_2026_12/brazen-engines.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "2939ab6caf1d4701fc8c2261263097fe3cf89727d1d841079956231b738f6543"
    )
    (page,) = validate_faction_source_audit_bytes(raw).observations
    assert page.source_id == "faction-app:world-eaters:detachment:brazen-engines"
    assert "WORLD EATERS VEHICLE unit only. This unit has DAEMON." in page.operative_text
    assert (
        "MAULERFIEND unit only. This unit\u2019s Maulerfiend Fists have [CLEAVE 2]."
        in page.operative_text
    )
    assert "cannot be taken with another ONSLAUGHT detachment" in page.operative_text
    assert len(prices.vehicle_package().source_catalog.documents) == 3
    for row in prices.vehicle_audit().observations:
        assert row.app_version == "1008"
        assert row.geometry[0].base_statement is not None
        assert row.geometry[0].base_statement in row.operative_text
