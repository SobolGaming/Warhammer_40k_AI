"""The v1008 Court export stops before selection of Dedicated Transport passengers."""

import json
from collections import Counter
from dataclasses import replace
from math import isclose
from pathlib import Path

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    DedicatedTransportCapacityProfile,
    DedicatedTransportManifest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_rhino_v1008 as rhino,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as december,
)

_ROOT = Path(__file__).resolve().parents[4]
_EXPORT = _ROOT / "data/army_lists/court-of-slaughter.json"
_EVIDENCE = _ROOT / "data/source_audits/emperors_children_2026_12/chaos-rhino-geometry.json"
_NOISE_PAIR = ("lord-kakophonist-1", "noise-marines-1")


def _inputs() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], ArmyMusterRequest]:
    roster = load_player_army_list(_EXPORT)
    catalog, models = december.roster_catalog(roster.army_list_id)
    request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=december.source_package(),
        army_id="court",
        player_id="player-a",
    )
    return catalog, models, request


def _test_manifest(cargo: tuple[str, ...]) -> DedicatedTransportManifest:
    """Synthetic setup only. The exported list has no declared cargo."""
    return DedicatedTransportManifest(
        transport_unit_selection_id="chaos-rhino",
        embarked_unit_selection_ids=cargo,
        capacity_profile=DedicatedTransportCapacityProfile(
            transport_datasheet_id=rhino.RHINO,
            max_model_count=12,
            required_keywords=("INFANTRY", "EMPEROR'S CHILDREN"),
            excluded_keywords=("TERMINATOR", "FLAWLESS BLADE", "FLAWLESS BLADES"),
            source_id=rhino.SOURCE,
        ),
        source_id="fixture:court:starting-transport",
    )


def test_export_prices_each_assignment_and_requires_a_starting_manifest() -> None:
    roster = load_player_army_list(_EXPORT)
    assert roster.provenance.data_version == "v1008"
    assert roster.force_disposition_id == "disruption"
    assert roster.detachment_selection.detachment_ids == (
        "court-of-the-phoenician",
        "spectacle-of-slaughter",
    )
    assert roster.warlord_selection is not None
    assert roster.warlord_selection.unit_selection_id == "fulgrim"
    assert len(roster.units) == 14
    assert [
        (a.source_unit_selection_id, a.bodyguard_unit_selection_id)
        for a in roster.attachment_declarations
    ] == [
        ("lucius", "flawless-blades-lucius"),
        ("lord-exultant", "infractors"),
        _NOISE_PAIR,
        ("lord-kakophonist-2", "noise-marines-2"),
    ]
    catalog, models, request = _inputs()
    prices = calculate_mfm_army_points(catalog=catalog, request=request)
    assert prices.total_points == roster.declared_total_points == 1980
    assert len(prices.enhancement_lines) == 4
    assert {(a.enhancement_id, a.target_unit_selection_id) for a in prices.enhancement_lines} == {
        ("000010900003", "flawless-blades-lucius"),
        ("000010900003", "flawless-blades-2"),
        ("000010654002", "lord-exultant"),
        ("000010654005", "daemon-prince-of-slaanesh"),
    }
    assert not roster.dedicated_transport_manifests
    assert not request.dedicated_transport_manifests
    report = validate_roster_legality(catalog=catalog, request=request, model_geometries=models)
    assert [v.violation_code for v in report.violations] == [
        "dedicated_transport_missing_starting_cargo"
    ]


def test_fixture_at_capacity_retains_exact_equipment_and_geometry_evidence() -> None:
    catalog, models, request = _inputs()
    cargo = (*_NOISE_PAIR, "tormentors")
    army = muster_army(
        catalog=catalog,
        model_geometries=models,
        request=replace(request, dedicated_transport_manifests=(_test_manifest(cargo),)),
    )
    army.roster_legality_report.assert_legal()
    assert len(army.attached_units) == 4
    assert sum(len(army.unit_by_id(f"court:{uid}").own_models) for uid in cargo) == 12
    (vehicle,) = army.unit_by_id("court:chaos-rhino").own_models
    assert Counter(vehicle.wargear_ids) == Counter(
        {
            "000004093:armoured-tracks": 1,
            "000004093:combi-bolter": 2,
            "000004093:havoc-launcher": 1,
        }
    )
    (hull,) = (m for m in models if m.model_profile_id == rhino.MODEL)
    (height,) = (e for e in hull.evidence if e.evidence_id == hull.height.evidence_id)
    assert height.document_reference == _EVIDENCE.relative_to(_ROOT).as_posix()
    assert height.source_id == "emperors-children:2026-12:height:000004093:chaos-rhino"
    evidence = json.loads(_EVIDENCE.read_bytes())
    assert evidence["model_profile_id"] == hull.model_profile_id
    assert evidence["reviewer_status"] == "provisional_estimate"
    assert {e.evidence_id: e.source_id for e in hull.evidence} == {
        e["evidence_id"]: e["source_id"] for e in evidence["ec_evidence"]
    }
    (chassis,) = hull.footprint.parts
    assert isclose(2 * chassis.radius_x_inches * 25.4, evidence["length_mm"])
    assert isclose(2 * chassis.radius_y_inches * 25.4, evidence["width_mm"])
    assert isclose(hull.height.height_inches * 25.4, evidence["height_mm"])


@pytest.mark.parametrize(
    ("cargo", "code"),
    [
        (
            (*_NOISE_PAIR, "lord-exultant", "infractors"),
            "transport_manifest_capacity_exceeded",
        ),
        (
            (*_NOISE_PAIR, "lord-kakophonist-2", "noise-marines-2"),
            "transport_manifest_capacity_exceeded",
        ),
        (("flawless-blades-2",), "transport_manifest_cargo_ineligible"),
        (("noise-marines-1",), "transport_manifest_attached_unit_incomplete"),
    ],
)
def test_invalid_test_manifests(cargo: tuple[str, ...], code: str) -> None:
    catalog, models, request = _inputs()
    report = validate_roster_legality(
        catalog=catalog,
        model_geometries=models,
        request=replace(request, dedicated_transport_manifests=(_test_manifest(cargo),)),
    )
    assert code in {v.violation_code for v in report.violations}


def test_court_import_cannot_rewrite_the_rhino_capacity() -> None:
    catalog, models, _ = _inputs()
    roster = load_player_army_list(_EXPORT)
    manifest = _test_manifest((*_NOISE_PAIR, "lord-exultant", "infractors"))
    profile = manifest.capacity_profile
    for altered in (
        replace(profile, max_model_count=13),
        replace(profile, required_keywords=("INFANTRY",)),
        replace(profile, excluded_keywords=()),
        replace(profile, source_id="fixture:foreign-card"),
    ):
        submitted = replace(
            roster,
            dedicated_transport_manifests=(replace(manifest, capacity_profile=altered),),
        )
        request = army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=type(roster).from_payload(submitted.to_payload()),
            points_source_package=december.source_package(),
            army_id="court",
            player_id="player-a",
        )
        report = validate_roster_legality(catalog=catalog, request=request, model_geometries=models)
        assert "transport_manifest_capacity_profile_drift" in {
            v.violation_code for v in report.violations
        }
