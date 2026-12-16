"""Core 1.7 18.01 with the v1008 Vehicle Zerkers catalog, before deployment."""

import json
from dataclasses import replace

import pytest
from tests.factions.emperors_children.december_muster import rapid_transport_config
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.vehicle_zerkers import config_for_vehicles

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    DedicatedTransportCapacityProfile,
    DedicatedTransportManifest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

SOURCE = "faction-app:world-eaters:datasheet:chaos-land-raider"
RAIDER = "chaos-land-raider"
PAIR = ("kharn-the-betrayer", "khorne-berzerkers-1")
PROFILE = DedicatedTransportCapacityProfile(
    transport_datasheet_id="000002634",
    max_model_count=14,
    required_keywords=("WORLD EATERS", "INFANTRY"),
    source_id=SOURCE,
)
MANIFEST = DedicatedTransportManifest(RAIDER, PAIR, PROFILE, SOURCE)


def test_optional_manifest_through_strict_vehicle_muster() -> None:
    (card,) = (row for row in prices.vehicle_audit().observations if row.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "c4105c4d299e7136137f65d4543c2d0a78a95e457dc04b70ae32a33861193b91"
    assert (
        "This model has a transport capacity of 14 WORLD EATERS INFANTRY models. "
        "Each POSSESSED and TERMINATOR model takes up the space of 2 models."
    ) in card.operative_text
    config = config_for_vehicles()
    catalog = config.army_catalog
    assert catalog is not None
    original = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    assert original.dedicated_transport_manifests == ()
    variant = replace(
        original,
        army_list_id="land-raider-optional-cargo",
        dedicated_transport_manifests=(MANIFEST,),
        provenance=replace(
            original.provenance, source_format="december-variant-test", game_result=None
        ),
    )
    loaded = player_army_list_from_json_bytes(json.dumps(variant.to_payload()).encode())
    own, empty = config.army_muster_requests
    request = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=loaded, army_id=own.army_id, player_id=own.player_id
    )
    assert request.roster_legality_required
    assert request == replace(own, dedicated_transport_manifests=(MANIFEST,))
    (attachment,) = request.attachment_declarations
    assert (attachment.source_unit_selection_id, attachment.bodyguard_unit_selection_id) == PAIR
    session = LocalGameSession()
    session.start(replace(config, army_muster_requests=(request, empty)))
    assert session.advance_until_decision_or_terminal().decision_request is not None
    state = session.lifecycle.state
    assert state is not None
    for selection in (request, empty):
        army = state.army_definition_for_player(selection.player_id)
        assert army is not None
        assert army.roster_legality_report.is_legal
        unit_points = sum(p.points for p in army.unit_points)
        assert unit_points + sum(p.points for p in army.enhancement_point_values) == 1990
        carrier_id = MANIFEST.transport_unit_instance_id(army_id=army.army_id)
        transport = army.source_unit_by_id(carrier_id)
        assert "TRANSPORT" in transport.keywords
        assert "DEDICATED TRANSPORT" not in transport.keywords
        assert state.dedicated_transport_setup_consequence_for_transport(carrier_id) is None
        cargo = state.transport_cargo_state_for_transport(carrier_id)
        if selection == empty:
            assert cargo is None
            continue
        assert cargo is not None
        group = MANIFEST.embarked_unit_instance_ids(army_id=army.army_id)
        assert cargo.embarked_unit_instance_ids == group
        models = [m for uid in group for m in army.source_unit_by_id(uid).own_models]
        assert len(models) == 11
        assert set(state.embarked_model_ids()) == {m.model_instance_id for m in models}
        for model in models:
            assert "WORLD EATERS" in model.keyword_assignment.effective_faction_keywords
            assert "INFANTRY" in model.keyword_assignment.effective_keywords
            assert {"POSSESSED", "TERMINATOR"}.isdisjoint(
                model.keyword_assignment.effective_keywords
            )
    assert_exact_replay(session)


def test_optional_transport_rejects_invalid_cargo_and_untrusted_capacity() -> None:
    cfg = config_for_vehicles()
    catalog = cfg.army_catalog
    assert catalog is not None
    base = cfg.army_muster_requests[0]
    denied = "transport_manifest_dedicated_transport_required"
    for manifest, code in (
        (
            replace(MANIFEST, transport_unit_selection_id="maulerfiend-1"),
            "transport_manifest_transport_required",
        ),
        (replace(MANIFEST, embarked_unit_selection_ids=()), denied),
        (
            replace(MANIFEST, embarked_unit_selection_ids=(*PAIR, "jakhals")),
            "transport_manifest_capacity_exceeded",
        ),
        (
            replace(MANIFEST, embarked_unit_selection_ids=PAIR[1:]),
            "transport_manifest_attached_unit_incomplete",
        ),
        (
            replace(MANIFEST, embarked_unit_selection_ids=PAIR[:1]),
            "transport_manifest_attached_unit_incomplete",
        ),
        (
            replace(MANIFEST, embarked_unit_selection_ids=("angron",)),
            "transport_manifest_cargo_ineligible",
        ),
        (
            replace(MANIFEST, embarked_unit_selection_ids=("maulerfiend-1",)),
            "transport_manifest_cargo_ineligible",
        ),
        (
            replace(MANIFEST, embarked_unit_selection_ids=("foreign:kharn",)),
            "transport_manifest_unknown_cargo",
        ),
        (replace(MANIFEST, source_id="untrusted"), denied),
        (
            replace(
                MANIFEST,
                capacity_profile=replace(PROFILE, source_id="untrusted"),
                source_id="untrusted",
            ),
            denied,
        ),
        (
            replace(
                MANIFEST,
                capacity_profile=replace(PROFILE, max_model_count=21),
                embarked_unit_selection_ids=(*PAIR, "jakhals"),
            ),
            denied,
        ),
        (
            replace(
                MANIFEST,
                capacity_profile=replace(PROFILE, required_keywords=()),
                embarked_unit_selection_ids=("angron",),
            ),
            denied,
        ),
    ):
        req = replace(base, dedicated_transport_manifests=(manifest,))
        report = validate_roster_legality(
            catalog=catalog, request=req, model_geometries=cfg.model_geometries
        )
        assert code in {v.violation_code for v in report.violations}
        with pytest.raises(ArmyMusteringError, match="RosterLegalityReport"):
            muster_army(catalog=catalog, request=req, model_geometries=cfg.model_geometries)
    with pytest.raises(ArmyMusteringError, match="cannot embark itself"):
        replace(MANIFEST, embarked_unit_selection_ids=(RAIDER,))
    with pytest.raises(ArmyMusteringError, match="unique by Transport"):
        replace(base, dedicated_transport_manifests=(MANIFEST, MANIFEST))
    altered = replace(catalog, source_package_id="other-package")
    same_name = replace(
        base, source_package_id=altered.source_package_id, dedicated_transport_manifests=(MANIFEST,)
    )
    report = validate_roster_legality(
        catalog=altered, request=same_name, model_geometries=cfg.model_geometries
    )
    assert denied in {v.violation_code for v in report.violations}


def test_dedicated_rhino_still_requires_a_manifest_even_when_declared_empty() -> None:
    cfg = rapid_transport_config(focused=True)
    catalog = cfg.army_catalog
    assert catalog is not None
    request = cfg.army_muster_requests[0]
    (loaded,) = request.dedicated_transport_manifests
    assert request.roster_legality_required
    for choice in (loaded, replace(loaded, embarked_unit_selection_ids=())):
        variant = replace(request, dedicated_transport_manifests=(choice,))
        army = muster_army(catalog=catalog, request=variant, model_geometries=cfg.model_geometries)
        assert army.roster_legality_report.is_legal
        assert army.dedicated_transport_manifests == (choice,)
    with pytest.raises(ArmyMusteringError, match="dedicated_transport_missing_starting_cargo"):
        muster_army(
            catalog=catalog,
            request=replace(request, dedicated_transport_manifests=()),
            model_geometries=cfg.model_geometries,
        )
