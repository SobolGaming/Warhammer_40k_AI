"""December Starweavers keep physical Troupe identities across muster, reserves and deployment."""

from collections.abc import Callable
from dataclasses import replace
from typing import cast

import pytest

from tests.deployment_submission_helpers import deployment_proposal_for_request
from tests.support.december_deployment import mirrored_support_config
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    DedicatedTransportCapacityProfile,
    DedicatedTransportManifest,
    muster_army,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementRequest,
    DeploymentPlacementViolationCode,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.engine.reserves import ReserveKind, ReserveUnitPointValue
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    aeldari_harlequins_v1008 as h,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)


def _at(pose: Pose) -> Callable[[int, str, str], Pose]:
    return lambda i, actor, mid: pose


def _config(*, include_foot_troupe: bool = False) -> GameConfig:
    r = current_tournament_muster("anvanth-11th", army_id="army-a", player_id="player-a").request
    c, g = prices.roster_catalog("anvanth-11th", detachment_id="twilight-flickers")
    assert r.warlord_selection is not None
    wid = r.warlord_selection.unit_selection_id
    lord = next(x for x in r.unit_selections if x.unit_selection_id == wid)
    troupes = tuple(
        UnitMusterSelection(
            f"troupe-{i}",
            h.TROUPE,
            (ModelProfileSelection(h.LEAD, 1), ModelProfileSelection(h.PLAYER, i + 4)),
        )
        for i in range(3 if include_foot_troupe else 2)
    )
    ships = tuple(
        UnitMusterSelection(f"ship-{i}", h.STARWEAVER, (ModelProfileSelection(h.HULL, 1),))
        for i in range(2)
    )
    cap = DedicatedTransportCapacityProfile(
        transport_datasheet_id=h.STARWEAVER,
        max_model_count=6,
        required_keywords=("HARLEQUINS", "INFANTRY"),
        source_id=h.STARWEAVER_URL,
    )
    manifests = tuple(
        DedicatedTransportManifest(
            transport_unit_selection_id=f"ship-{i}",
            embarked_unit_selection_ids=(f"troupe-{i}",),
            capacity_profile=cap,
            source_id=h.STARWEAVER_URL,
        )
        for i in range(2)
    )
    draft = replace(
        r,
        catalog_id=c.catalog_id,
        source_package_id=c.source_package_id,
        unit_selections=(lord, *troupes, *ships),
        unit_points=(),
        points_source_package_id=None,
        attachment_declarations=(),
        enhancement_assignments=(),
        enhancement_point_values=(),
        dedicated_transport_manifests=manifests,
        detachment_selection=DetachmentSelection(
            r.detachment_selection.faction_id, ("twilight-flickers",)
        ),
        force_disposition_id="take-and-hold",
    )
    quote = calculate_mfm_army_points(catalog=c, request=draft)
    q = replace(
        draft,
        unit_points=quote.roster_unit_point_values(),
        points_source_package_id=r.points_source_package_id,
    )
    return mirrored_support_config(q, c, g, "paired-starweavers")


def _assert_replay(saved: dict[str, JsonValue], *, decisions: int) -> None:
    result = ReplayRunner(
        ReplayArtifact.from_payload(cast(ReplayArtifactPayload, saved["replay_artifact"]))
    ).run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == decisions
    assert result.final_event_log_hash == saved["event_log_hash"]


def test_paired_carriers_preserve_distinct_passengers_after_overlap_refusal() -> None:
    cfg = _config()
    game = LocalGameSession()
    game.start(cfg)
    hulls: dict[str, str] = {}
    placed: dict[str, Pose] = {}
    for _ in range(24):
        d = game.advance_until_decision_or_terminal().decision_request
        assert d is not None
        if d.decision_type == "submit_deployment_placement":
            ctx = DeploymentPlacementRequest.from_decision_request_payload(d.payload)
            uid = ctx.unit_instance_id
            second = uid.endswith(":ship-1")
            # Straddle the catalogued 65 mm base diameter by one millimetre.
            for mm in (64, 66) if second else (0,):
                x = 4 + mm / 25.4
                pose = (
                    Pose.at(x, 56)
                    if d.actor_id == "player-a"
                    else Pose.at(44 - x, 4, facing_degrees=180)
                )
                prop = deployment_proposal_for_request(
                    game.lifecycle, request=d, pose_factory=_at(pose)
                )
                assert game.lifecycle.state is not None
                trial = resolve_deployment_placement(
                    state=game.lifecycle.state,
                    ruleset_descriptor=cfg.ruleset_descriptor,
                    request=ctx,
                    proposal=prop,
                )

                if mm == 64:
                    assert not trial.is_valid
                    (violation,) = trial.violations
                    assert (
                        violation.violation_code == DeploymentPlacementViolationCode.MODEL_OVERLAP
                    )
                    assert violation.model_instance_id == ctx.model_instance_ids[0]
                    assert violation.blocker_id == hulls[uid.removesuffix("1") + "0"]
                    saved = game.to_persistence_payload()
                    game = LocalGameSession.from_persistence_payload(saved)
                    refused = game.submit_parameterized_payload(
                        request_id=d.request_id,
                        result_id="invalid-" + d.request_id,
                        payload=cast(JsonValue, prop.to_payload()),
                    )
                    assert refused.status_kind == LifecycleStatusKind.INVALID
                    assert game.to_persistence_payload() == saved
                    assert game.advance_until_decision_or_terminal().decision_request == d
                else:
                    assert trial.is_valid
                    status = game.submit_parameterized_payload(
                        request_id=d.request_id,
                        result_id=d.request_id,
                        payload=cast(JsonValue, prop.to_payload()),
                    )
                    (hulls[uid],) = ctx.model_instance_ids
                    placed[uid] = pose
                    assert status.status_kind != LifecycleStatusKind.INVALID
        else:
            opt = {
                "select_secondary_missions": "fixed:assassination:bring_it_down",
                "select_reserve_declaration": "complete_reserve_declarations",
            }.get(d.decision_type, d.options[0].option_id)
            if d.decision_type == "select_deployment_unit":
                assert not any("troupe-" in o.option_id for o in d.options)
                opt = next(
                    o.option_id
                    for suffix in (":ship-0", ":ship-1")
                    for o in d.options
                    if o.option_id.endswith(suffix)
                )
            status = game.submit_option(
                request_id=d.request_id, result_id=d.request_id, option_id=opt
            )
            assert status.status_kind != LifecycleStatusKind.INVALID
        if len(placed) == 4:
            break
    assert len(placed) == 4
    saved = game.to_persistence_payload()
    assert isinstance(saved, dict)
    state = LocalGameSession.from_persistence_payload(saved).lifecycle.state
    assert state is not None
    board = state.battlefield_state
    assert board is not None
    passengers: set[str] = set()
    for army in state.army_definitions:
        for i in range(2):
            ship = next(u for u in army.units if u.unit_instance_id.endswith(f":ship-{i}"))
            troupe = next(u for u in army.units if u.unit_instance_id.endswith(f":troupe-{i}"))
            cargo = state.transport_cargo_state_for_transport(ship.unit_instance_id)
            assert cargo is not None
            assert cargo.embarked_unit_instance_ids == (troupe.unit_instance_id,)
            assert len(troupe.own_models) == 5 + i
            passengers.update(m.model_instance_id for m in troupe.own_models)
            assert hulls[ship.unit_instance_id] == ship.own_models[0].model_instance_id
            assert (
                board.model_placement_by_id(ship.own_models[0].model_instance_id).pose
                == placed[ship.unit_instance_id]
            )
    assert len(passengers) == 22
    assert set(state.embarked_model_ids()) == passengers
    _assert_replay(saved, decisions=12)


def test_strategic_reserves_price_each_starweaver_with_its_own_troupe() -> None:
    config = _config()
    # Omit one passenger quote only from the reserve evidence. Both musters are fully priced.
    costs = tuple(
        ReserveUnitPointValue(f"{a.army_id}:{v.unit_selection_id}", v.points, v.source_id)
        for a in config.army_muster_requests
        for v in a.unit_points
        if (a.army_id, v.unit_selection_id) != ("army-b", "troupe-0")
    )
    session = LocalGameSession()
    session.start(replace(config, reserve_unit_points=costs))
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"fixed-{i}")
    prefix = "declare_strategic_reserves:"
    for i, (side, opponent) in enumerate((("a", "b"), ("b", "a"))):
        request = begin(session)
        assert request.decision_type == "select_reserve_declaration"
        assert request.actor_id == f"player-{side}"
        hidden = session.view(viewer_player_id=f"player-{opponent}")["pending_decision"]
        assert hidden is not None
        assert hidden["decision_type"] == "hidden_decision"
        assert hidden["options"] == []
        offered = {o.option_id: o.payload for o in request.options}
        assert not any("troupe-" in option for option in offered)
        for j in range(i, 2):
            data = payload_object(offered[f"{prefix}army-{side}:ship-{j}"])
            assert data["current_strategic_reserves_points"] == 0
            assert data["unit_points"] == 70
            assert data["embarked_unit_instance_ids"] == [f"army-{side}:troupe-{j}"]
            assert data["embarked_unit_points"] == (75, 90)[j]
            assert data["points_contribution"] == (145, 160)[j]
            assert data["points_after_declaration"] == (145, 160)[j]
        forbidden = "army-a:troupe-0" if i == 0 else "army-b:ship-0"
        before = session.to_persistence_payload()
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id,
                option_id=prefix + forbidden,
                result_id=f"invalid-{side}",
            )
        assert session.to_persistence_payload() == before
        selected = f"{prefix}army-{side}:ship-{i}"
        choose(session, selected, result_id=f"reserve-{side}")
        pending = begin(session)
        session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
        assert begin(session) == pending
        assert selected not in {o.option_id for o in pending.options}
        complete = next(
            o for o in pending.options if o.option_id == "complete_reserve_declarations"
        )
        assert (
            payload_object(complete.payload)["current_strategic_reserves_points"] == (145, 160)[i]
        )
        choose(session, complete.option_id, result_id=f"done-{side}")

    deploy = begin(session)
    assert deploy.decision_type == "select_deployment_unit"
    assert {o.option_id for o in deploy.options} == {
        "deploy:army-b:ship-0",
        "deploy:army-b:autarch-wayleaper",
    }
    state = session.lifecycle.state
    assert state is not None
    assert len(state.reserve_states) == 2
    waiting: set[str] = set()
    for army in state.army_definitions:
        slot = {"army-a": 0, "army-b": 1}[army.army_id]
        ship = f"{army.army_id}:ship-{slot}"
        troupe = f"{army.army_id}:troupe-{slot}"
        reserve = state.reserve_state_for_unit(ship)
        assert reserve is not None
        assert reserve.reserve_kind == ReserveKind.STRATEGIC_RESERVES
        assert reserve.points_contribution == (145, 160)[slot]
        assert reserve.embarked_unit_instance_ids == (troupe,)
        for uid in (ship, troupe):
            waiting.update(army.source_unit_by_id(uid).own_model_ids())
    assert len(waiting) == 13
    assert set(state.unarrived_reserve_model_ids()) == waiting
    assert len(waiting.intersection(state.embarked_model_ids())) == 11
    assert len(state.embarked_model_ids()) == 22
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    _assert_replay(saved, decisions=6)


def test_seven_players_deploy_on_foot_without_borrowing_an_embarked_bearer() -> None:
    config = _config(include_foot_troupe=True)
    assert config.army_catalog is not None
    roster = config.army_muster_requests[1]
    five, six = roster.dedicated_transport_manifests
    # Five plus seven fits the combined twelve places, but seats cannot be pooled.
    overloaded = replace(six, embarked_unit_selection_ids=("troupe-2",))
    with pytest.raises(ArmyMusteringError, match="transport_manifest_capacity_exceeded"):
        muster_army(
            catalog=config.army_catalog,
            request=replace(roster, dedicated_transport_manifests=(five, overloaded)),
            model_geometries=config.model_geometries,
        )
    session = LocalGameSession()
    session.start(config)
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"mission-{i}")
    for i in range(2):
        assert begin(session).decision_type == "select_reserve_declaration"
        choose(session, "complete_reserve_declarations", result_id=f"deploy-{i}")
    assert begin(session).actor_id == roster.player_id
    foot = roster.army_id + ":troupe-2"
    choose(session, "deploy:" + foot, result_id="on-foot")
    request = begin(session)
    before = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(before)
    assert begin(session) == request
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(roster.player_id)
    assert army is not None
    walkers = army.source_unit_by_id(foot)
    cargo = army.source_unit_by_id(roster.army_id + ":troupe-1")
    assert len(walkers.own_models) == 7
    assert len(cargo.own_models) == 6
    original_passengers = state.embarked_model_ids()
    assert len(original_passengers) == 22
    passenger = next(m for m in cargo.own_models if m.model_profile_id == h.LEAD)
    assert passenger.model_instance_id in state.embarked_model_ids()
    valid = deployment_proposal_for_request(
        session.lifecycle,
        request=request,
        pose_factory=lambda i, actor, mid: Pose.at(41 - 1.1 * (i % 4), 3 + 1.1 * (i // 4)),
    )
    lead = next(m for m in walkers.own_models if m.model_profile_id == h.LEAD)
    wrong = replace(
        valid,
        model_placements=tuple(
            replace(
                p,
                unit_instance_id=cargo.unit_instance_id,
                model_instance_id=passenger.model_instance_id,
            )
            if p.model_instance_id == lead.model_instance_id
            else p
            for p in valid.model_placements
        ),
    )
    trial = resolve_deployment_placement(
        state=state,
        ruleset_descriptor=config.ruleset_descriptor,
        request=DeploymentPlacementRequest.from_decision_request_payload(request.payload),
        proposal=wrong,
    )
    assert any(
        v.violation_code == DeploymentPlacementViolationCode.WRONG_UNIT_MODEL
        and v.model_instance_id == passenger.model_instance_id
        for v in trial.violations
    )
    refused = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="wrong-lead",
        payload=cast(JsonValue, wrong.to_payload()),
    )
    assert refused.status_kind == LifecycleStatusKind.INVALID
    assert session.to_persistence_payload() == before
    assert begin(session) == request
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="correct-lead",
        payload=cast(JsonValue, valid.to_payload()),
    )
    assert status.status_kind != LifecycleStatusKind.INVALID, status
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved).lifecycle.state
    assert restored is not None
    assert restored.battlefield_state is not None
    assert set(restored.battlefield_state.placed_model_ids()) == set(walkers.own_model_ids())
    assert restored.embarked_model_ids() == original_passengers
    assert passenger.model_instance_id in restored.embarked_model_ids()
    _assert_replay(saved, decisions=6)
