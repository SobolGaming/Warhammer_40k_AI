"""Core 1.7 18.01 with the v1008 Vehicle Zerkers catalog, before deployment."""

import json
from dataclasses import replace

import pytest
from tests.factions.emperors_children.december_muster import rapid_transport_config
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.vehicle_zerkers import config_for_vehicles
from tests.support.faction_batch01 import events
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    DedicatedTransportCapacityProfile,
    DedicatedTransportManifest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.deployment import deployment_unit_views_for_player
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.reserves import ReserveUnitPointValue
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


@pytest.mark.parametrize(
    "dedicated", [False, True], ids=["optional-land-raider", "dedicated-rhino"]
)
def test_formation_reveal_applies_empty_carrier_loss_only_to_dedicated_transports(
    *, dedicated: bool
) -> None:
    config = rapid_transport_config(focused=True) if dedicated else config_for_vehicles()
    loaded, empty = config.army_muster_requests
    if dedicated:
        (manifest,) = loaded.dedicated_transport_manifests
        empty = replace(
            empty,
            dedicated_transport_manifests=(replace(manifest, embarked_unit_selection_ids=()),),
        )
    else:
        manifest = MANIFEST
        loaded = replace(loaded, dedicated_transport_manifests=(manifest,))
    session = LocalGameSession()
    session.start(replace(config, army_muster_requests=(loaded, empty)))
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{i}")
    for roster in (loaded, empty):
        pending = begin(session)
        assert pending.decision_type == "select_reserve_declaration"
        assert pending.actor_id == roster.player_id
        assert not events(session, "empty_dedicated_transports_destroyed")
        if roster == empty:
            session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
            assert begin(session) == pending
        choose(session, "complete_reserve_declarations", result_id=f"done-{roster.player_id}")

    deploy = begin(session)
    assert deploy.decision_type == "select_deployment_unit"
    assert deploy.actor_id == empty.player_id
    state = session.lifecycle.state
    assert state is not None
    board = state.battlefield_state
    assert board is not None
    losses = events(session, "empty_dedicated_transports_destroyed")
    assert len(losses) == int(dedicated)
    for roster in (loaded, empty):
        owner = state.army_definition_for_player(roster.player_id)
        assert owner is not None
        transport = manifest.transport_unit_instance_id(army_id=owner.army_id)
        group = manifest.embarked_unit_instance_ids(army_id=owner.army_id)
        (hull,) = owner.source_unit_by_id(transport).own_models
        destroyed = dedicated and roster == empty
        assert hull.is_alive is not destroyed
        assert (hull.model_instance_id in board.removed_model_ids) == destroyed
        choices = deployment_unit_views_for_player(state=state, player_id=roster.player_id)
        available = {uid for view in choices for uid in view.component_unit_instance_ids}
        assert (transport in available) is not destroyed
        cargo = state.transport_cargo_state_for_transport(transport)
        if roster == loaded:
            assert cargo is not None
            assert cargo.embarked_unit_instance_ids == group
            assert available.isdisjoint(group)
            assert set(state.embarked_model_ids()) == {
                mid for uid in group for mid in owner.source_unit_by_id(uid).own_model_ids()
            }
        else:
            assert cargo is None
            assert set(group) <= available
            if dedicated:
                (loss,) = losses
                assert loss["destroyed_model_rules_triggered"] is False
                assert loss["destroyed_units"] == [
                    {
                        "transport_unit_instance_id": transport,
                        "player_id": roster.player_id,
                        "model_instance_ids": [hull.model_instance_id],
                    }
                ]
                before = session.to_persistence_payload()
                with pytest.raises(DecisionError, match="not in the finite action space"):
                    session.submit_option(
                        request_id=deploy.request_id,
                        option_id="deploy:" + transport,
                        result_id="removed",
                    )
                assert session.to_persistence_payload() == before
            else:
                assert "deploy:" + transport in {o.option_id for o in deploy.options}
                assert any(set(view.component_unit_instance_ids) == set(group) for view in choices)
    assert_exact_replay(session)


def test_attached_cargo_at_strategic_reserve_limit_and_unembarked_overflow() -> None:
    config = config_for_vehicles()
    first, second = config.army_muster_requests
    first = replace(first, dedicated_transport_manifests=(MANIFEST,))
    costs = tuple(
        ReserveUnitPointValue(
            f"{a.army_id}:{v.unit_selection_id}",
            v.points
            + sum(
                item.points
                for item in a.enhancement_point_values
                if item.target_unit_selection_id == v.unit_selection_id
            ),
            v.source_id,
        )
        for a in (first, second)
        for v in a.unit_points
    )
    original = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    assert {c.unit_instance_id: c.points for c in costs} == {
        f"{a.army_id}:{entry.selection.unit_selection_id}": entry.declared_points
        for a in (first, second)
        for entry in original.units
    }
    session = LocalGameSession()
    session.start(replace(config, army_muster_requests=(first, second), reserve_unit_points=costs))
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"fixed-{i}")
    prefix = "declare_strategic_reserves:"
    # Two Forgefiends and a Maulerfiend cost 490. The loaded carrier uses the last 510.
    for slug in ("forgefiend-1", "forgefiend-2", "maulerfiend-1"):
        choose(session, prefix + first.army_id + ":" + slug, result_id=slug)
    pending = begin(session)
    session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    assert begin(session) == pending
    loaded = MANIFEST.transport_unit_instance_id(army_id=first.army_id)
    cargo = MANIFEST.embarked_unit_instance_ids(army_id=first.army_id)
    offer = payload_object(pending.option_by_id(prefix + loaded).payload)
    assert offer["current_strategic_reserves_points"] == 490
    assert offer["unit_points"] == 215
    assert offer["embarked_unit_points"] == 295
    assert offer["embarked_unit_instance_ids"] == list(cargo)
    assert offer["points_after_declaration"] == offer["strategic_reserves_points_limit"] == 1000
    choose(session, prefix + loaded, result_id="filled")
    full = begin(session)
    assert not any(o.option_id.startswith(prefix) for o in full.options)
    choose(session, "complete_reserve_declarations", result_id="done-a")

    # The other player has the same formation on foot. Keep the last legal offer
    # and try to reuse it after reserving the empty carrier takes the total to 720.
    choose(session, prefix + second.army_id + ":khorne-lord-of-skulls", result_id="skulls")
    group = f"attached-unit:{second.army_id}:{PAIR[1]}"
    earlier = payload_object(begin(session).option_by_id(prefix + group).payload)
    assert earlier["unit_points"] == 295
    assert earlier["points_after_declaration"] == 800
    empty = MANIFEST.transport_unit_instance_id(army_id=second.army_id)
    choose(session, prefix + empty, result_id="empty")
    limited = begin(session)
    receipt = payload_object(limited.option_by_id("complete_reserve_declarations").payload)
    assert receipt["current_strategic_reserves_points"] == 720
    before = session.to_persistence_payload()
    for uid in (group, *MANIFEST.embarked_unit_instance_ids(army_id=second.army_id)):
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=limited.request_id, result_id="denied-" + uid, option_id=prefix + uid
            )
        assert session.to_persistence_payload() == before
    choose(session, "complete_reserve_declarations", result_id="done-b")
    deployment = begin(session)
    assert deployment.decision_type == "select_deployment_unit"
    assert "deploy:" + group in {o.option_id for o in deployment.options}
    state = session.lifecycle.state
    assert state is not None
    assert state.reserve_state_for_unit(group) is None
    for uid, points, passengers in ((loaded, 510, cargo), (empty, 215, ())):
        route = state.reserve_state_for_unit(uid)
        assert route is not None
        assert route.points_contribution == points
        assert route.embarked_unit_instance_ids == passengers
    assert len(state.embarked_model_ids()) == 11
    assert len(state.unarrived_reserve_model_ids()) == 17
    assert_exact_replay(session)
