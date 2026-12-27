"""December Daemons use explicit provisional heights on the official bases."""

import json
from math import isclose
from pathlib import Path

import pytest

from warhammer40k_core.core.model_geometry_catalog import GeometryEvidenceKind, GeometryReviewStatus
from warhammer40k_core.engine.army_mustering import ArmyMusteringError, muster_army
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.unit_factory import UnitFactoryError
from warhammer40k_core.geometry.base import bases_overlap
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.pose import Pose

HEIGHTS = {"000001456:skullmaster": 68, "000001142:alluress": 40, "000001142:daemonettes": 40}


@pytest.mark.parametrize("name", ["monster-mash", "cavalcade-shadow-bloodthirster"])
def test_december_daemons_geometry(name: str) -> None:
    current = current_tournament_muster(name, army_id="daemons", player_id="player-a")
    profiles = {p.model_profile_id: p for d in current.catalog.datasheets for p in d.model_profiles}
    records = {g.model_profile_id: g for g in current.model_geometries}
    assert profiles.keys() == records.keys()
    for key, height in HEIGHTS.items():
        profile = profiles[key]
        assert profile.requires_geometry_record
        record = records[key]
        base, estimate = record.evidence
        assert base.evidence_kind is GeometryEvidenceKind.OFFICIAL_BASE_SIZE
        assert base.source_id in profile.source_ids
        expected = (
            {"length": 90, "width": 52.5} if key == "000001456:skullmaster" else {"diameter": 25}
        )
        assert dict(base.source_dimensions) == expected
        assert estimate.reviewer_status is GeometryReviewStatus.PROVISIONAL_ESTIMATE
        kind = (
            GeometryEvidenceKind.UNVERIFIED_ESTIMATE
            if key == "000001142:alluress"
            else GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE
        )
        assert estimate.evidence_kind is kind
        assert estimate.document_reference is not None
        evidence = json.loads(Path(estimate.document_reference).read_bytes())["profiles"][key]
        assert evidence["height_mm"] == height
        assert evidence["source_id"] == estimate.source_id
        assert evidence["evidence_kind"] == kind.value
        assert isclose(record.height.height_inches, height / 25.4)
    oval = ModelGeometry.from_catalog_record(records["000001456:skullmaster"]).base_shape()
    circle = ModelGeometry.from_catalog_record(records["000001142:alluress"]).base_shape()
    for gap, overlap in ((-0.1, True), (0.1, False)):
        assert (
            bases_overlap(oval, Pose.at(0, 0), circle, Pose.at((57.5 + gap) / 25.4, 0)) is overlap
        )
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid") as exc:
        muster_army(
            catalog=current.catalog,
            request=current.request,
            model_geometries=tuple(r for key, r in records.items() if key not in HEIGHTS),
        )
    assert isinstance(exc.value.__cause__, UnitFactoryError)
    assert "requires an explicit model geometry record" in str(exc.value.__cause__)


def test_tormentbringer_stock_estimate_stays_provisional() -> None:
    from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord

    path = Path("data/source_audits/tormentbringer_2026_12/geometry.json")
    data = json.loads(path.read_bytes())
    assert data["datasheet_id"] == "000004100"
    assert data["model_profile_name"] == "Tormentbringer"
    record = ModelGeometryCatalogRecord.from_payload(data["geometry"])
    assert record.model_geometry_id == record.model_profile_id == "000004100:tormentbringer"
    base, height = record.evidence
    assert base.evidence_kind is GeometryEvidenceKind.OFFICIAL_BASE_SIZE
    assert base.reviewer_status is GeometryReviewStatus.ACCEPTED
    assert dict(base.source_dimensions) == {"length": 120, "width": 92}
    assert base.source_id == (
        "gw-11e-warhammer-event-companion-2026-12:base-size:page-66-chaos-daemons-tormentbringer"
    )
    assert height.source_id == "estimate:2026-12:tormentbringer:exalted-seeker-chariot:stock"
    assert data["reviewer_status"] == height.reviewer_status.value
    assert data["evidence_kind"] == height.evidence_kind.value
    assert height.evidence_kind is GeometryEvidenceKind.UNVERIFIED_ESTIMATE
    assert height.reviewer_status is GeometryReviewStatus.PROVISIONAL_ESTIMATE
    assert height.document_reference == str(path)
    assert dict(height.source_dimensions) == {"height": 90}
    assert round((584 - 393) * 120 / 255) == data["height_mm"] == 90
    assert isclose(record.height.height_inches, 90 / 25.4)
    assert ModelGeometryCatalogRecord.from_payload(record.to_payload()) == record
    oval = ModelGeometry.from_catalog_record(record).base_shape()
    for axis, span in ((0, 120), (1, 92)):
        for gap, expected in ((-0.1, True), (0.1, False)):
            offset = [0.0, 0.0]
            offset[axis] = (span + gap) / 25.4
            assert bases_overlap(oval, Pose.at(0, 0), oval, Pose.at(*offset)) is expected


def test_scribes_estimates_match_the_same_non_frame_model_in_both_catalogs() -> None:
    from warhammer40k_core.core.model_geometry_catalog import (
        GeometryRulesFootprintPolicy,
        ModelGeometryCatalogRecord,
    )

    key = "000001119:the-blue-scribes"
    records: list[ModelGeometryCatalogRecord] = []
    for name in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        current = current_tournament_muster(name, army_id="daemons", player_id="player-a")
        (record,) = (r for r in current.model_geometries if r.model_profile_id == key)
        records.append(ModelGeometryCatalogRecord.from_payload(record.to_payload()))
        assert record == records[-1]
    record, other = records
    assert record == other
    assert record.rules_footprint_policy is GeometryRulesFootprintPolicy.USE_SUPPORT_BASE
    assert record.rules_footprint() == record.support_base
    base, core, outer, height, offset = record.evidence
    assert dict(core.source_dimensions) == {"length": 55, "width": 55, "body_top": 42}
    assert dict(outer.source_dimensions) == {"length": 65, "width": 62, "body_top": 72}
    assert dict(offset.source_dimensions) == {"z_offset": 30}
    assert dict(base.source_dimensions) == {"diameter": 60}
    assert dict(height.source_dimensions) == {"height": 72}
    assert record.height.height_inches == 72 / 25.4
    path = Path("data/source_audits/chaos_daemons_2026_12/blue-scribes-geometry-v2.json")
    evidence = json.loads(path.read_bytes())
    assert evidence["model_profile_id"] == key
    assert evidence["height_mm"] == 72
    assert evidence["base_diameter_mm"] == 60
    for row in record.evidence:
        assert row.evidence_kind is GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE
        assert row.reviewer_status is GeometryReviewStatus.PROVISIONAL_ESTIMATE
        assert row.document_reference == path.as_posix()
        assert row.source_id == evidence["source_id"]
        assert row.source_id in record.source_ids
    audit = json.loads(Path("data/source_audits/december_v1008/geometry.json").read_bytes())
    unit = audit["units"]["the-blue-scribes"]
    assert unit["kind"] == "flying_non_frame"
    assert unit["profiles"][evidence["profile_key"]]["printed_base_label"] == "Large Flying Base"
    estimate = audit["estimates"][unit["estimate"]]
    assert estimate["approx_height_mm"] == evidence["height_mm"]
    assert estimate["base"] == "Large Flying Base (60 mm)"
    assert audit["sources"]["flying"]["sha256"] == evidence["flying_source_sha256"]
    heights = json.loads(Path("data/source_audits/december_v1008/heights.json").read_bytes())
    assert (
        heights["sources"]["attachment-chaos-daemons"]["sha256"] == evidence["height_source_sha256"]
    )
    assert heights["profiles"][evidence["profile_key"]]["observations"] == [
        evidence["route"] + "#unit"
    ]
    assert heights["observations"][evidence["route"] + "#unit"]["approx_height_mm"] == 72

    assert estimate["approx_length_mm"] == evidence["envelope_mm"]["length"] == 65
    assert estimate["approx_width_mm"] == evidence["envelope_mm"]["width"] == 62
    assert evidence["envelope_mm"]["extents_from_stem"] == {
        "front": 34,
        "rear": 31,
        "left": 31,
        "right": 31,
    }
    assert evidence["owner_update"]["record"] == "Sentinel_1f04207ca3408191b59f3a3fe814e282"
    assert evidence["owner_update"]["received_utc"] == "2026-12-26T23:06:31Z"
    _check_flying_envelope(ModelGeometry.from_catalog_record(record))

    from dataclasses import replace

    from warhammer40k_core.geometry.pose import GeometryError

    single = replace(
        record,
        rules_footprint_policy=GeometryRulesFootprintPolicy.USE_FOOTPRINT,
        footprint=replace(
            record.footprint,
            evidence_id=core.evidence_id,
            parts=(record.footprint.parts[0],),
        ),
        evidence=(base, core, height, offset),
    )
    with pytest.raises(GeometryError, match="Raised body tops"):
        ModelGeometry.from_catalog_record(single)
    with pytest.raises(GeometryError, match="clearance"):
        ModelGeometry.from_catalog_record(replace(record, z_offset=None))
    for invalid_top in (None, 30.0, 73.0):
        dimensions = {"width": 55.0, "length": 55.0}
        if invalid_top is not None:
            dimensions["body_top"] = invalid_top
        invalid = replace(
            core,
            source_dimensions=tuple(dimensions.items()),
            canonical_dimensions=tuple((k, v / 25.4) for k, v in dimensions.items()),
        )
        with pytest.raises(GeometryError, match="Raised body tops"):
            ModelGeometry.from_catalog_record(
                replace(record, evidence=(base, invalid, outer, height, offset))
            )


def _check_flying_envelope(geometry: ModelGeometry) -> None:
    from dataclasses import replace

    from warhammer40k_core.geometry.base import CircularBase, OvalBase
    from warhammer40k_core.geometry.physical_model import (
        body_intersects_terrain_endpoint,
        physical_top,
        transit_model,
    )
    from warhammer40k_core.geometry.physical_visibility import (
        physical_model_visibility_prisms,
        resolve_physical_any_visibility,
    )
    from warhammer40k_core.geometry.pose import Point3
    from warhammer40k_core.geometry.terrain import TerrainVolume
    from warhammer40k_core.geometry.volume import Model, ModelVolume

    assert ModelGeometry.from_payload(geometry.to_payload()) == geometry
    assert geometry.base_shape() == CircularBase(30 / 25.4)
    core, outer = geometry.body_parts
    assert core.base == OvalBase(55 / 25.4, 55 / 25.4)
    assert outer.base == OvalBase(65 / 25.4, 62 / 25.4)
    assert core.offset_x_inches == core.offset_y_inches == outer.offset_y_inches == 0
    assert outer.offset_x_inches == 1.5 / 25.4
    assert core.bottom_inches == outer.bottom_inches == 30 / 25.4
    assert isclose(core.bottom_inches + core.height_inches, 42 / 25.4)
    model = Model(
        "scribes",
        Pose.at(10, 10),
        geometry.base_shape(),
        ModelVolume(geometry.height_inches),
        geometry.body_parts,
    )
    assert physical_top(model) == geometry.height_inches == 72 / 25.4
    assert not transit_model(model).body_parts
    assert Model.from_payload(model.to_payload()) == model
    # With bases 8.01 inches apart, the physical rim projects inside 8 inches.
    other = replace(model, model_id="other", pose=Pose.at(10 + 60 / 25.4 + 8.01, 10))
    assert model.rules_distance_subjects() == (model,)
    assert not model.is_within_range(other, 8)
    assert isclose(model.range_to(other), 8.01)
    assert replace(model, measures_every_part=True).is_within_range(other, 8)
    # Probe the excess in front of the rim, rotating around the stem.
    probe = TerrainVolume("probe", Point3(10 + 33 / 25.4, 10, 0), 1 / 25.4, 1 / 25.4, 30 / 25.4)
    assert body_intersects_terrain_endpoint(model, (probe,)) is None
    higher = replace(probe, height=31 / 25.4)
    for degrees, hit in ((0, "probe"), (90, None), (180, None), (270, None)):
        posed = replace(model, pose=Pose.at(10, 10, facing_degrees=degrees))
        assert body_intersects_terrain_endpoint(posed, (higher,)) == hit
    from warhammer40k_core.geometry.visibility_shapes import terrain_visibility_prism

    # At the wall edge (32 mm), facing forward exposes the 34 mm tips.
    # The bases (30 mm) and the rear projections (31 mm) remain fully hidden.
    wall = TerrainVolume(
        "screen", Point3(10 + 32 / 25.4 - 3, 15, 0), 6, 0.2, 6, blocks_line_of_sight=True
    )
    blockers = (terrain_visibility_prism(wall),)
    for facing, visible in ((0, True), (180, False)):
        origins = physical_model_visibility_prisms(
            replace(model, pose=Pose.at(10, 10, facing_degrees=facing))
        )
        targets = physical_model_visibility_prisms(
            replace(other, pose=Pose.at(10, 20, facing_degrees=facing))
        )
        result = resolve_physical_any_visibility(origins, targets, blockers, blockers, None)
        assert result.model_visible is visible
