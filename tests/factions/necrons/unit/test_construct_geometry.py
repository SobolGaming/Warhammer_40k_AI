"""December stock constructs, independently of roster and Stratagem admission."""

import json
import math
from dataclasses import replace

import pytest

from warhammer40k_core.core.model_geometry_catalog import (
    GeometryReviewStatus,
    ModelGeometryCatalogRecord,
)
from warhammer40k_core.engine.large_model_setup import deployment_body_containment
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.physical_model import models_overlap_physically, physical_top
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.necron_constructs_v1008 import (
    construct_geometry,
)


@pytest.mark.parametrize(
    ("slug", "base", "top", "bottom", "probe"),
    [
        ("monolith", (160, 160), 225, 25, (70, 70)),
        ("obelisk", (120, 92), 215, 45, (85, 85)),
        ("tesseract-vault", (120, 92), 255, 45, (115, 0)),
    ],
)
def test_raised_frame(
    slug: str, base: tuple[int, int], top: int, bottom: int, probe: tuple[int, int]
) -> None:
    record = construct_geometry(slug)
    assert record == ModelGeometryCatalogRecord.from_payload(
        json.loads(json.dumps(record.to_payload()))
    )
    assert record.support_base is not None
    assert {
        e.evidence_id for e in record.evidence if e.reviewer_status is GeometryReviewStatus.ACCEPTED
    } == {record.support_base.evidence_id}
    geom = ModelGeometry.from_catalog_record(record)
    assert geom == ModelGeometry.from_payload(json.loads(json.dumps(geom.to_payload())))
    p = geom.primary_part()
    assert math.isclose(p.radius_x_inches * 50.8, base[0])
    assert math.isclose(p.radius_y_inches * 50.8, base[1])
    body = Model(
        slug,
        Pose.at(0, 0),
        geom.base_shape(),
        ModelVolume(geom.height_inches),
        geom.body_parts,
        measures_every_part=True,
    )
    assert math.isclose(physical_top(body) * 25.4, top)

    def marker(x: int, y: int, z: int) -> Model:
        return Model(
            "probe",
            Pose.at(x / 25.4, y / 25.4, z / 25.4),
            CircularBase(1 / 25.4),
            ModelVolume(1 / 25.4),
        )

    inside = marker(*probe, bottom + 1)
    assert body.base_distance_to(inside) > 0
    assert body.range_to(inside) == 0
    assert models_overlap_physically(body, inside)
    assert not models_overlap_physically(body, marker(*probe, bottom - 2))
    if slug == "tesseract-vault":
        assert not models_overlap_physically(body, marker(100, 100, 100))
        assert models_overlap_physically(body, marker(0, 120, 100))
        # Crossed arms project 125 mm aligned and only 171/sqrt(2) mm diagonally.
        # The support clears in both poses. The provisional hull fits after rotation.
        for angle, clears in ((45, True), (0, False)):
            pose = Pose.at(122 / 25.4, 10, facing_degrees=angle)
            placed = replace(body, pose=pose)
            assert deployment_body_containment(
                model=placed, zones=(), width=20, depth=20, unrestricted_zone=True
            ) == (True, clears)
            assert placed.pose == pose


def test_unknown_construct_has_no_geometry_default() -> None:
    with pytest.raises(SourcePackageArtifactError, match="Unknown Necron construct"):
        construct_geometry("unknown")


@pytest.mark.parametrize(("slug", "reach_mm"), [("obelisk", 92.5), ("tesseract-vault", 125.0)])
def test_avoidable_body_overhang_on_oval_support(slug: str, reach_mm: float) -> None:
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-take-and-hold-vs-take-and-hold-layout-1",
        terrain_layout_id="take-and-hold-vs-take-and-hold-layout-1",
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id="take-and-hold",
        defender_force_disposition_id="take-and-hold",
    )
    (zone,) = (z for z in mission.deployment_zones if z.player_id == "player-b")
    geom = ModelGeometry.from_catalog_record(construct_geometry(slug))
    # Both supports fit. A legal interior pose disproves the size exception
    # but cannot replace the pose submitted at the right edge.
    for x, legal in (
        (39.0, True),
        (44 - (reach_mm + 0.01) / 25.4, True),
        (44 - (reach_mm - 0.01) / 25.4, False),
    ):
        pose = Pose.at(x, 7, facing_degrees=180)
        model = Model(
            slug,
            pose,
            geom.base_shape(),
            ModelVolume(geom.height_inches),
            geom.body_parts,
            measures_every_part=True,
        )
        assert x + 60 / 25.4 < 44
        assert deployment_body_containment(
            model=model, zones=(zone,), width=44, depth=60, unrestricted_zone=False
        ) == (legal, legal)
        assert model.pose == pose
