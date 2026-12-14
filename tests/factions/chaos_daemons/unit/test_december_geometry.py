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
