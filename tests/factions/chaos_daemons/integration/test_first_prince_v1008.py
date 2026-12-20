"""December Thralls admission on the registered Tournament Companion layout."""

from __future__ import annotations

from dataclasses import replace
from math import isclose

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.december_game import december_config, events
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    SHADOW_LEGION_POINTS_CAP_BY_BATTLE_SIZE,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
    geometry_model_at_pose,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.army_rule import (
    ShadowRegion,
    shadow_regions_for_player,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_space_marines import (
    army_rule as dark_pacts,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    MusteringOptionSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.reserves import ReserveStatus
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.tracked_targets import SELECT_TRACKED_TARGET_DECISION_TYPE
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_thralls_2026_12 as pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

ALLY = "cav:thrall-sorcerer"
SCOUT = "mash:nurglings"


def _thralls_config(*, compact: bool) -> GameConfig:
    base = december_config()
    catalog = base.army_catalog
    assert catalog.datasheet_by_id(pack.SORCERER_ID) == pack.component()[0]
    cavalry = player_army_list_from_json_bytes(
        prices.roster_bytes("cavalcade-shadow-bloodthirster")
    )
    sorcerer = PlayerArmyListUnit(
        declared_points=65,
        selection=UnitMusterSelection(
            unit_selection_id="thrall-sorcerer",
            datasheet_id=pack.SORCERER_ID,
            model_profile_selections=(ModelProfileSelection("000000938:sorcerer", 1),),
        ),
    )
    assert cavalry.declared_total_points == 1995
    retain = tuple(
        u
        for u in cavalry.units
        if u.selection.unit_selection_id != "seekers"
        and (not compact or u.selection.unit_selection_id == "belakor")
    )
    enhancements = tuple(
        a
        for a in cavalry.enhancement_assignments
        if not compact and a.target_unit_selection_id != "seekers"
    )
    roster = replace(
        cavalry,
        army_list_id="first-prince-compact" if compact else "first-prince-1965",
        provenance=replace(cavalry.provenance, source_format="test-variant-of-december-cavalcade"),
        units=(*retain, sorcerer),
        declared_total_points=455 if compact else 1965,
        detachment_selection=replace(
            cavalry.detachment_selection,
            enhancement_ids=tuple(sorted({e.enhancement_id for e in enhancements})),
        ),
        attachment_declarations=() if compact else cavalry.attachment_declarations,
        enhancement_assignments=enhancements,
    )
    own = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=roster, army_id="cav", player_id="player-b"
    )
    other = base.army_muster_requests[0]
    if compact:
        mash = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
        units = tuple(
            u for u in mash.units if u.selection.unit_selection_id in {"belakor", "nurglings"}
        )
        opponent = replace(
            mash,
            army_list_id="first-prince-opponent",
            provenance=replace(
                mash.provenance, source_format="test-variant-of-december-monster-mash"
            ),
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            detachment_selection=replace(mash.detachment_selection, enhancement_ids=()),
            attachment_declarations=(),
            enhancement_assignments=(),
        )
        other = army_muster_request_from_player_army_list(
            catalog=catalog, army_list=opponent, army_id="mash", player_id="player-a"
        )
    return replace(base, game_id="december-thralls", army_muster_requests=(other, own))


def test_first_prince_ordinary_ally_and_roster() -> None:
    config = _thralls_config(compact=False)
    own = config.army_muster_requests[1]
    assert (
        sum(p.points for p in own.unit_points) + sum(p.points for p in own.enhancement_point_values)
        == 1965
    )
    army = muster_army(
        catalog=config.army_catalog, request=own, model_geometries=config.model_geometries
    )
    assert army.roster_legality_report.is_legal
    (ally,) = (u for u in army.units if u.unit_instance_id == ALLY)
    assert unit_has_deep_strike(ally)
    assert ally.faction_keywords == ("HERETIC ASTARTES",)
    assert {"SHADOW LEGION", "UNDIVIDED", "DEEP STRIKE"} <= set(ally.keywords)
    assert "LEGIONES DAEMONICA" not in ally.faction_keywords
    assert "DEEP STRIKE" not in pack.component()[0].keywords.keywords


def test_first_prince_price_requires_reviewed_ally_and_legal_detachment() -> None:
    config = _thralls_config(compact=True)
    request = config.army_muster_requests[1]
    catalog = config.army_catalog
    sheet, _, _, price = pack.component()
    (bracket,) = price.cost_brackets
    (row,) = bracket.rows
    (cost,) = (line for line in request.unit_points if line.unit_selection_id == "thrall-sorcerer")
    assert cost.points == 65
    assert cost.source_id.split(";") == [price.source_id, bracket.source_id, row.source_id]
    assert price.source_id == "gw-11e-mfm-2026-12:faction:chaos-space-marines:unit:units-sorcerer"
    assert calculate_mfm_army_points(catalog=catalog, request=request).total_points == 455

    no_legion = replace(
        request,
        detachment_selection=replace(
            request.detachment_selection, detachment_ids=("daemonic-incursion",)
        ),
    )
    message = "Shadow Legion ally lacks the reviewed CSM source or eligibility"
    with pytest.raises(ArmyPointsError, match=message):
        calculate_mfm_army_points(catalog=catalog, request=no_legion)
    # An equal package name does not authorize a substitute MFM.
    with pytest.raises(ArmyPointsError, match=message):
        calculate_mfm_army_points(
            catalog=catalog,
            request=request,
            source_package=replace(prices.source_package(), source_version="drift"),
        )
    wrong_sheet = replace(
        catalog,
        datasheets=tuple(
            replace(item, source_ids=("foreign-source",)) if item == sheet else item
            for item in catalog.datasheets
        ),
    )
    with pytest.raises(ArmyPointsError, match=message):
        calculate_mfm_army_points(catalog=wrong_sheet, request=request)
    missing_source = replace(
        catalog, source_ids=tuple(s for s in catalog.source_ids if s != pack.SOURCE_ID)
    )
    with pytest.raises(ArmyPointsError, match=message):
        calculate_mfm_army_points(catalog=missing_source, request=request)


def test_first_prince_forbids_foot_prince_and_other_epic_hero() -> None:
    config = _thralls_config(compact=True)
    own = config.army_muster_requests[1]
    catalog = config.army_catalog
    # Be'lakor is the one Epic Hero explicitly permitted. Both added models
    # are authentic December profiles with a resolved ordinary MFM price.
    (kairos,) = (
        u.selection
        for u in player_army_list_from_json_bytes(prices.roster_bytes("monster-mash")).units
        if u.selection.unit_selection_id == "kairos-fateweaver"
    )
    prince = UnitMusterSelection(
        unit_selection_id="prince",
        datasheet_id="000001149",
        model_profile_selections=(ModelProfileSelection("000001149:daemon-prince-of-chaos", 1),),
        mustering_option_selections=(
            MusteringOptionSelection("000001149:daemonic-allegiance:nurgle"),
        ),
    )
    request = replace(
        own,
        unit_selections=(*own.unit_selections, prince, kairos),
        points_source_package_id=None,
        unit_points=(),
    )
    points = calculate_mfm_army_points(catalog=catalog, request=request)
    assert points.total_points == 455 + 190 + 285
    report = validate_roster_legality(
        catalog=catalog,
        request=replace(
            request,
            points_source_package_id=own.points_source_package_id,
            unit_points=points.roster_unit_point_values(),
        ),
        model_geometries=config.model_geometries,
    )
    assert {(v.violation_code, v.unit_selection_id) for v in report.violations} == {
        ("shadow_legion_forbidden_daemon_prince_or_epic_hero", selection)
        for selection in ("prince", "kairos-fateweaver")
    }


def test_thralls_limits_and_detachment_entitlements() -> None:
    # Isolate the detachment cap from the general datasheet duplication cap.
    # Repeat the same Sorcerer. Every over-copy list must still fail.
    config = _thralls_config(compact=True)
    own = config.army_muster_requests[1]
    (ally,) = (s for s in own.unit_selections if s.datasheet_id == pack.SORCERER_ID)
    assert SHADOW_LEGION_POINTS_CAP_BY_BATTLE_SIZE == {
        BattleSize.INCURSION: 500,
        BattleSize.STRIKE_FORCE: 1000,
        BattleSize.ONSLAUGHT: 1500,
    }
    for size, cap in SHADOW_LEGION_POINTS_CAP_BY_BATTLE_SIZE.items():
        for count in (cap // 65, cap // 65 + 1):
            copies = tuple(
                replace(ally, unit_selection_id=f"extra-thrall-{i}") for i in range(1, count)
            )
            request = replace(
                own,
                battle_size=size,
                detachment_selection=replace(
                    own.detachment_selection, detachment_ids=("shadow-legion",)
                ),
                unit_selections=(*own.unit_selections, *copies),
                points_source_package_id=None,
                unit_points=(),
            )
            prices_for_army = calculate_mfm_army_points(
                catalog=config.army_catalog, request=request
            )
            assert prices_for_army.total_points == 390 + count * 65
            report = validate_roster_legality(
                catalog=config.army_catalog,
                request=replace(
                    request,
                    points_source_package_id=own.points_source_package_id,
                    unit_points=prices_for_army.roster_unit_point_values(),
                ),
                model_geometries=config.model_geometries,
            )
            codes = {v.violation_code for v in report.violations}
            expected = {"unit_limit_exceeded"}
            if count * 65 > cap:
                expected.add("shadow_legion_thralls_points_limit_exceeded")
            assert codes == expected


def _expected_blockers(session: LocalGameSession, model: ModelPlacement, *, near: bool) -> set[str]:
    # Both candidates are wholly in our rectangular deployment zone on layout 1.
    # Shadow covers this zone. The owner lacks Daemonic Incursion and the ally
    # lacks LEGIONES DAEMONICA. This checks the ordinary eight-inch limit.
    state = session.lifecycle.state
    assert state is not None
    assert state.mission_setup is not None
    board = state.battlefield_state
    assert board is not None
    (zone,) = (z for z in state.mission_setup.deployment_zones if z.player_id == "player-b")
    assert ShadowRegion.OWN_DEPLOYMENT_ZONE in shadow_regions_for_player(
        state=state, player_id="player-b"
    )
    y = 16.8 if near else 14.5
    assert model.pose == Pose.at(42.9, y)
    assert len(zone.shape.polygons) == 1
    assert not zone.shape.cutouts
    radius = 20 / 25.4
    assert zone.min_x + radius < 42.9 < zone.max_x - radius
    assert zone.min_y + radius < y < zone.max_y - radius
    units = {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    (owner,) = (a for a in state.army_definitions if a.player_id == "player-b")
    assert owner.detachment_selection is not None
    assert set(owner.detachment_selection.detachment_ids) == {"cavalcade-of-chaos", "shadow-legion"}
    ally = units[ALLY]
    assert ally in owner.units
    assert ally.datasheet_id == pack.SORCERER_ID
    assert unit_has_deep_strike(ally)
    assert ally.faction_keywords == ("HERETIC ASTARTES",)
    (sorcerer,) = ally.own_models
    assert model.model_instance_id == sorcerer.model_instance_id
    arriving = geometry_model_at_pose(model=sorcerer, pose=model.pose)
    distances = {
        swarm.model_instance_id: arriving.base_distance_to(
            geometry_model_at_pose(
                model=swarm, pose=board.model_placement_by_id(swarm.model_instance_id).pose
            )
        )
        for swarm in units[SCOUT].own_models
    }
    # Three Nurglings at 1.7-inch intervals, moved 3.5 inches from y=28.
    assert len(distances) == 3
    for index, gap in enumerate(sorted(distances.values())):
        assert isclose(gap, 24.5 + index * 1.7 - y - 2 * radius)
    blockers = {key for key, gap in distances.items() if gap <= 8}
    if near:
        assert 6 < min(distances.values()) < 8
        assert len(blockers) == 2
    else:
        assert not blockers
    return blockers


def test_first_prince_reserve_placement_and_replay() -> None:
    config = _thralls_config(compact=True)
    session = LocalGameSession()
    session.start(config)
    state = session.lifecycle.state
    assert state is not None

    def deploy(index: int, player: str, model: str) -> Pose:
        if model.startswith(SCOUT + ":"):
            return Pose.at(42.9, 28 + 1.7 * index)
        assert model.startswith(("cav:belakor:", "mash:belakor:"))
        return {"player-a": Pose.at(2.7, 57), "player-b": Pose.at(40.8, 2.4)}[player]

    declared = False
    stayed_in_reserve = False
    rejected = False
    moved = False
    for step in range(84):
        status = session.advance_until_decision_or_terminal()
        r = status.decision_request
        assert r is not None, status
        f = r.decision_type
        ids = [o.option_id for o in r.options]
        payload = r.payload
        result = f"thralls:{step}"
        expected_blockers: set[str] = set()
        data: JsonValue = None
        opt = {
            "select_secondary_missions": "fixed:assassination:bring_it_down",
            "select_prebattle_action": "complete_prebattle_actions",
            "select_shooting_unit": "complete_shooting_phase",
            "select_charging_unit": "complete_charge_phase",
            "resolve_reaction_window": "decline",
            "use_stratagem": "decline_stratagem_window",
        }.get(f)
        if f == "select_reserve_declaration":
            if r.actor_id == "player-a" or declared:
                assert "declare_deep_strike:" + ALLY not in ids
            opt = "complete_reserve_declarations"
            if r.actor_id == "player-b" and not declared:
                opt = "declare_deep_strike:" + ALLY
                assert opt in ids
                hidden = session.view_for_context(viewer=ViewerContext.for_player("player-a"))[
                    "pending_decision"
                ]
                assert hidden is not None
                assert hidden["decision_type"] == "hidden_decision"
                assert hidden["options"] == []
                declared = True
        elif f == "select_deployment_unit":
            opt = next(i for i in ids if i.startswith("deploy:"))
        elif f == "submit_deployment_placement":
            data = deployment_placement_payload_for_request(
                session.lifecycle, request=r, pose_factory=deploy
            )
        elif f in (
            SEQUENCING_DECISION_TYPE,
            SELECT_TRACKED_TARGET_DECISION_TYPE,
            "select_faction_rule_battle_round_option",
            "select_faction_rule_shooting_phase_start_option",
        ):
            opt = min(ids)
        elif f == "select_movement_unit":
            if r.actor_id != "player-b":
                assert ALLY not in ids
            opt = SCOUT if SCOUT in ids else ALLY if ALLY in ids else ids[0]
        elif f == "select_movement_action":
            assert isinstance(payload, dict)
            who = payload["unit_instance_id"]
            opt = "remain_stationary"
            if who == SCOUT and state.battle_round == 1:
                opt = "normal_move"
            if who == ALLY:
                reserve = state.reserve_state_for_unit(ALLY)
                assert reserve is not None
                assert reserve.status is ReserveStatus.IN_RESERVES
                assert r.actor_id == "player-b"
                if state.battle_round == 1:
                    # Elect to wait. This unit declared Deep Strike, not Strategic Reserves.
                    stayed_in_reserve = True
                else:
                    assert state.battle_round == 2
                    assert stayed_in_reserve
                    opt = "ingress"
        elif f == "submit_movement_proposal":
            move = MovementProposalRequest.from_decision_request_payload(payload)
            assert move.unit_instance_id == SCOUT
            path = straight_line_witness_for_unit(
                session.lifecycle, unit_instance_id=SCOUT, dx=0, dy=-3.5
            )
            data = validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=move.request_id,
                    proposal_kind=move.proposal_kind,
                    unit_instance_id=SCOUT,
                    movement_phase_action="normal_move",
                    movement_mode="normal",
                    witness=path,
                ).to_payload()
            )
            moved = True
        elif f == "submit_stratagem_target_proposal":
            assert isinstance(payload, dict)
            assert payload["declinable"] is True
            handler = payload["handler_payload"]
            assert isinstance(handler, dict)
            proposal = handler["proposal_request"]
            assert isinstance(proposal, dict)
            assert proposal["actor_id"] == r.actor_id
            record = proposal["catalog_record"]
            assert isinstance(record, dict)
            definition = record["definition"]
            assert isinstance(definition, dict)
            assert definition["handler_id"] == "core:fire-overwatch"
            data = stratagem_decline_payload()
        elif f == "submit_placement_proposal":
            assert state.battle_round == 2
            assert r.actor_id == "player-b"
            if not rejected:
                checkpoint = session.to_persistence_payload()
                session = LocalGameSession.from_persistence_payload(checkpoint)
                assert session.to_persistence_payload() == checkpoint
                assert session.lifecycle.pending_decision_request() == r
                state = session.lifecycle.state
                assert state is not None
            p = MovementProposalRequest.from_decision_request_payload(payload)
            assert p.unit_instance_id == ALLY
            assert declared
            assert moved
            assert BattlefieldPlacementKind.DEEP_STRIKE in p.placement_kinds
            assert p.context is not None
            models = p.context["model_instance_ids"]
            assert isinstance(models, list)
            assert len(models) == 1
            assert isinstance(models[0], str)
            y = 14.5 if rejected else 16.8
            model = ModelPlacement("cav", "player-b", ALLY, models[0], Pose.at(42.9, y))
            expected_blockers = _expected_blockers(session, model, near=not rejected)
            data = validate_json_value(
                PlacementProposalPayload(
                    r.request_id,
                    p.proposal_kind,
                    ALLY,
                    BattlefieldPlacementKind.DEEP_STRIKE,
                    attempted_placement=UnitPlacement("cav", "player-b", ALLY, (model,)),
                ).to_payload()
            )
        if data is not None:
            status = session.submit_parameterized_payload(
                request_id=r.request_id, result_id=result, payload=data
            )
        else:
            assert opt is not None, (f, ids)
            assert opt in ids, (f, ids)
            status = session.submit_option(request_id=r.request_id, result_id=result, option_id=opt)
        if f == "submit_placement_proposal":
            reserve = state.reserve_state_for_unit(ALLY)
            assert reserve is not None
            if not rejected:
                assert isinstance(status.payload, dict)
                violations = status.payload["violations"]
                assert isinstance(violations, list)
                assert len(violations) == len(expected_blockers)
                for violation in violations:
                    assert isinstance(violation, dict)
                    assert violation["violation_code"] == "reserve_enemy_distance"
                    blocker = violation["blocker_id"]
                    assert isinstance(blocker, str)
                    assert blocker in expected_blockers
                    expected_blockers.remove(blocker)
                assert not expected_blockers
                assert state.battlefield_state is not None
                assert state.battlefield_state.unit_placement_or_none(ALLY) is None
                assert status.status_kind is LifecycleStatusKind.INVALID
                assert reserve.status is ReserveStatus.IN_RESERVES
                # The historical failed-setup validator replays from the configured
                # origin. Restore before submitting the corrected placement.
                retry = session.lifecycle.pending_decision_request()
                assert retry is not None
                assert retry.request_id != r.request_id
                assert retry.actor_id == r.actor_id
                assert retry.decision_type == "select_movement_unit"
                assert ALLY in {o.option_id for o in retry.options}
                refused = session.to_persistence_payload()
                session = LocalGameSession.from_persistence_payload(refused)
                assert session.to_persistence_payload() == refused
                assert session.lifecycle.pending_decision_request() == retry
                state = session.lifecycle.state
                assert state is not None
                rejected = True
                continue
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
            assert reserve.status is ReserveStatus.ARRIVED, str(status)[:490]
            assert reserve.arrived_battle_round == 2
            assert state.battlefield_state is not None
            (placed,) = state.battlefield_state.unit_placement_by_id(ALLY).model_placements
            assert placed.pose == Pose.at(42.9, 14.5)
            break
        assert status.status_kind is not LifecycleStatusKind.INVALID, str(status)[:640]
    else:
        raise AssertionError("No arrival")
    saved = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="thralls")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count()


def _pact_origin() -> LocalGameSession:
    session = LocalGameSession()
    config = _thralls_config(compact=True)
    session.start(config)

    def deploy(index: int, player: str, model: str) -> Pose:
        if model.startswith(SCOUT + ":"):
            return Pose.at(42.9, 28 + 1.7 * index)
        if model.startswith(ALLY + ":"):
            return Pose.at(42.9, 14.5)
        assert model.startswith(("mash:belakor:", "cav:belakor:"))
        return {"player-a": Pose.at(2.7, 57), "player-b": Pose.at(40.8, 10.3)}[player]

    for step in range(52):
        r = begin(session)
        if r.decision_type == "select_shooting_unit" and r.actor_id == "player-b":
            return session
        ids = [o.option_id for o in r.options]
        f = r.decision_type
        opt = {
            "select_secondary_missions": "fixed:assassination:bring_it_down",
            "select_reserve_declaration": "complete_reserve_declarations",
            "select_prebattle_action": "complete_prebattle_actions",
            "select_shooting_unit": "complete_shooting_phase",
            "select_charging_unit": "complete_charge_phase",
            "resolve_reaction_window": "decline",
            "use_stratagem": "decline_stratagem_window",
            "select_movement_action": "remain_stationary",
        }.get(f)
        data: JsonValue = None
        if f == "select_deployment_unit":
            opt = next(i for i in ids if i.startswith("deploy:"))
        elif f == "submit_deployment_placement":
            data = deployment_placement_payload_for_request(
                session.lifecycle, request=r, pose_factory=deploy
            )
        elif f in (
            SEQUENCING_DECISION_TYPE,
            SELECT_TRACKED_TARGET_DECISION_TYPE,
            "select_faction_rule_battle_round_option",
            "select_faction_rule_shooting_phase_start_option",
        ):
            opt = min(ids)
        elif f == "select_movement_unit":
            opt = ids[0]
        elif f == "submit_stratagem_target_proposal":
            proposal = payload_object(payload_object(r.payload)["proposal_request"])
            record = payload_object(proposal["catalog_record"])
            assert payload_object(record["definition"])["handler_id"] == "core:fire-overwatch"
            assert proposal["actor_id"] == r.actor_id
            assert payload_object(r.payload)["declinable"] is True
            data = stratagem_decline_payload()
        if data is not None:
            status = session.submit_parameterized_payload(
                request_id=r.request_id, result_id=f"pact:{step}", payload=data
            )
        else:
            assert opt is not None, (f, ids)
            assert opt in ids, (f, ids)
            status = session.submit_option(
                request_id=r.request_id, result_id=f"pact:{step}", option_id=opt
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, (
            step,
            f,
            str(status.payload)[:405],
        )
    raise AssertionError("No shooting selection for the Shadow Legion player.")


def _assert_dark_pact_test(session: LocalGameSession, who: str, request_id: str) -> None:
    (event,) = events(session.lifecycle, "chaos_space_marines_dark_pact_resolved")
    payload = payload_object(event.payload)
    assert payload["source_rule_id"] == dark_pacts.SHADOW_LEGION_SOURCE_RULE_ID
    assert payload["player_id"] == "player-b"
    assert payload["unit_instance_id"] == who
    assert payload["phase"] == "shooting"
    assert payload["commitment_request_id"] == request_id
    if who == "cav:belakor":
        assert payload["leadership_auto_pass"] is True
        assert payload["passed"] is True
        assert all(
            payload[key] is None
            for key in (
                "leadership_target",
                "leadership_roll",
                "leadership_modified_roll",
                "d3_result",
                "mortal_wound_application",
            )
        )
        return
    assert who == ALLY
    assert payload["leadership_auto_pass"] is False
    assert payload["leadership_target"] == 6
    roll = payload_object(payload["leadership_roll"])
    original = payload_object(roll["original_result"])
    spec = payload_object(original["spec"])
    assert spec["expression"] == {"quantity": 2, "sides": 6, "modifier": 0}
    assert spec["actor_id"] == who
    faces = original["values"]
    assert isinstance(faces, list)
    assert len(faces) == 2
    first, second = faces
    assert type(first) is int
    assert type(second) is int
    assert 1 <= first <= 6
    assert 1 <= second <= 6
    assert roll["current_total"] == first + second
    assert payload_object(payload["leadership_modified_roll"])["final_value"] == first + second
    passed = first + second >= 6
    assert payload["passed"] is passed
    assert (payload["d3_result"] is None) == passed
    assert (payload["mortal_wound_application"] is None) == passed


def test_first_prince_dark_pact_commitment_and_replay() -> None:
    session = _pact_origin()
    origin = session.to_persistence_payload()
    for who, label, benefit, other in (
        (ALLY, "Dark Pacts: Lethal Hits", dark_pacts.DarkPactKind.LETHAL_HITS, "cav:belakor"),
        (
            "cav:belakor",
            "Dark Pacts: Sustained Hits 1",
            dark_pacts.DarkPactKind.SUSTAINED_HITS_1,
            ALLY,
        ),
    ):
        current = LocalGameSession.from_persistence_payload(origin)
        commitment = choose(current, who, result_id="pact:select")
        assert commitment.decision_type == "select_shooting_unit_grant"
        assert commitment.actor_id == "player-b"
        assert {o.label for o in commitment.options} == {"Make a Dark Pact", "Decline Dark Pact"}
        assert not events(current.lifecycle, "chaos_space_marines_dark_pact_resolved")
        (accept,) = [o for o in commitment.options if o.label == "Make a Dark Pact"]
        grant = choose(current, accept.option_id, result_id="pact:commit")
        assert grant.decision_type == "select_shooting_unit_grant"
        assert grant.actor_id == "player-b"
        assert {o.label for o in grant.options} == {
            "Dark Pacts: Lethal Hits",
            "Dark Pacts: Sustained Hits 1",
        }
        _assert_dark_pact_test(current, who, commitment.request_id)
        (option,) = [o for o in grant.options if o.label == label]
        choose(current, option.option_id, result_id="pact:benefit")
        saved = current.to_persistence_payload()
        restored = LocalGameSession.from_persistence_payload(saved)
        assert restored.to_persistence_payload() == saved
        _assert_dark_pact_test(restored, who, commitment.request_id)
        state = restored.lifecycle.state
        assert state is not None
        for target, expected in ((who, benefit), (other, None), (SCOUT, None)):
            assert (
                dark_pacts.active_dark_pact_for_unit(
                    state, unit_instance_id=target, phase=BattlePhase.SHOOTING
                )
                is expected
            )
        replay = ReplayRunner.from_payload(current.replay_artifact(artifact_id="pact-" + who)).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == current.decision_record_count()


def test_shadow_legion_phase_boundaries() -> None:
    from tests.support.cavalcade_v995 import strict_mirror_session
    from warhammer40k_core.engine.faction_content.runtime import (
        build_runtime_content_bundle,
        build_runtime_content_bundle_for_armies,
    )
    from warhammer40k_core.engine.generic_rule_ability_registry_defaults import (
        DEFAULT_GENERIC_RULE_ABILITY_REGISTRY,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_shadow_legion_ir_support_2026_27 as legion,
    )

    config = _thralls_config(compact=True)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    assert all(a.roster_legality_report.is_legal for a in armies)
    bundle = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    indexes = bundle.stratagem_indexes_by_player_id
    entries = indexes["player-b"].records_for(TimingTriggerKind.DURING_PHASE)
    assert all(
        r.definition.stratagem_id != "000009979004"
        for r in indexes["player-a"].records_for(TimingTriggerKind.DURING_PHASE)
    )
    assert all(
        r.definition.stratagem_id != "000009979004"
        for r in indexes["player-b"].records_for(TimingTriggerKind.START_PHASE)
    )
    (denied,) = (row.definition for row in entries if row.definition.stratagem_id == "000009979004")
    assert denied.timing.trigger_kind is TimingTriggerKind.DURING_PHASE
    assert denied.timing.phase is not None
    assert denied.timing.phase.value == "command"
    assert payload_object(denied.effect_payload)["requires_own_turn"] is True

    # The earlier package does not offer the December in-phase Command choice.
    mirror = strict_mirror_session()
    previous = build_runtime_content_bundle(mirror.lifecycle.config)
    for index in previous.stratagem_indexes_by_player_id.values():
        (legacy,) = (
            r.definition
            for r in index.records_for(TimingTriggerKind.START_PHASE)
            if r.definition.stratagem_id == denied.stratagem_id
        )
        assert legacy.timing.phase == denied.timing.phase
        assert all(
            r.definition.stratagem_id != denied.stratagem_id
            for r in index.records_for(TimingTriggerKind.DURING_PHASE)
        )
    assert previous.to_summary_payload()["command_phase_start_hook_ids"] == []
    assert (
        "csm-v1008:dark-apostle:demagogue:start"
        in bundle.to_summary_payload()["command_phase_start_hook_ids"]
    )
    rules = DEFAULT_GENERIC_RULE_ABILITY_REGISTRY.turn_end_abilities
    (fade,) = (
        rule for rule in rules if rule.source_rule_id == legion.FADE_TO_DARKNESS_SOURCE_RULE_ID
    )
    assert fade.trigger_kind is TimingTriggerKind.END_PHASE
    assert all(rule.trigger_kind is TimingTriggerKind.END_TURN for rule in rules if rule != fade)
    with pytest.raises(GameLifecycleError, match="requires a phase-end or turn-end trigger"):
        replace(fade, trigger_kind=TimingTriggerKind.DURING_PHASE)


def test_shadow_legion_companion_uses_opposite_faction_and_detachment() -> None:
    from warhammer40k_core.engine import stratagems_generic_metadata as metadata
    from warhammer40k_core.engine.faction_content.runtime import (
        build_runtime_content_bundle_for_armies,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.rules_units import rules_unit_view_from_armies

    config = _thralls_config(compact=False)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    assert all(army.roster_legality_report.is_legal for army in armies)
    marine, daemon, peer = (
        rules_unit_view_from_armies(armies=armies, unit_instance_id=key)
        for key in (ALLY, "cav:belakor", "cav:bloodthirster")
    )
    assert marine.faction_keywords == ("HERETIC ASTARTES",)
    assert "LEGIONES DAEMONICA" in daemon.faction_keywords
    assert "LEGIONES DAEMONICA" in peer.faction_keywords
    bundle = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    records = bundle.stratagem_indexes_by_player_id["player-b"].all_records()
    key = metadata.COMPANION_FACTION_PAIR_KEY
    paired = {
        r.definition.stratagem_id: r.definition
        for r in records
        if isinstance(r.definition.effect_payload, dict) and key in r.definition.effect_payload
    }
    assert set(paired) == {"000009979005", "000009979007"}
    match = metadata.companion_keywords_match
    for definition in paired.values():
        spec = definition.target_spec
        assert "SHADOW LEGION" in spec.required_keywords
        assert not {"HERETIC ASTARTES", "LEGIONES DAEMONICA"}.intersection(
            spec.required_keywords_any
        )
        payload = payload_object(definition.effect_payload)
        assert payload[metadata.COMPANION_MATCHES_TARGET_POLICY_KEY] is True
        assert payload[metadata.COMPANION_OPTIONAL_KEY] is True
        assert payload[metadata.COMPANION_IS_STRATAGEM_TARGET_KEY] is True
        assert payload[metadata.COMPANION_CANONICAL_RULES_UNIT_KEY] is True
        if definition.stratagem_id == "000009979007":
            assert payload[metadata.DECLARE_FIGHT_END_STRATAGEM_WINDOW] is True
            assert payload["target_forbidden_if_within_engagement_range"] is True
            assert payload[metadata.COMPANION_FORBIDDEN_IF_WITHIN_ENGAGEMENT_RANGE_KEY] is True
        else:
            assert metadata.DECLARE_FIGHT_END_STRATAGEM_WINDOW not in payload
            assert payload[metadata.TARGET_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY] is True
            assert payload[metadata.COMPANION_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY] is True
        assert match(payload=payload, target_unit=marine, companion_unit=daemon)
        assert match(payload=payload, target_unit=daemon, companion_unit=marine)
        assert not match(payload=payload, target_unit=daemon, companion_unit=peer)
        with pytest.raises(GameLifecycleError, match="must be distinct"):
            match(
                payload={**payload, key: ["HERETIC ASTARTES", "heretic-astartes"]},
                target_unit=daemon,
                companion_unit=marine,
            )
