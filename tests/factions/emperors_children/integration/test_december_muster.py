"""Deployment, command grants and replay controls, independent of detachment effects."""

from functools import partial

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import submit_standard_smoke_decision
from tests.factions.emperors_children.december_muster import (
    LAYOUT,
    PEERLESS_LAYOUT,
    PLAYERS,
    RAPID_LAYOUT,
    muster_config,
    paired_config,
    rapid_transport_config,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pose import Pose

# First base of each formation on the attacker side of layout 1. Rotate for the defender.
_FORMATIONS = {
    "fulgrim": (3.4, 56.6, 1),
    "maulerfiend": (3.4, 51.0, 1),
    "daemon-prince-of-slaanesh": (2.0, 46.0, 1),
    "flawless-blades-lucius": (8.0, 57.0, 4),
    "noise-marines-1": (16.0, 57.0, 4),
    "noise-marines-2": (24.0, 57.0, 4),
    "infractors": (32.0, 57.0, 3),
    "tormentors": (38.0, 57.0, 3),
    "terminators-1": (22.0, 53.0, 3),
    "terminators-2": (28.0, 53.0, 3),
    "flawless-blades-2": (22.0, 53.0, 3),
    "infractors-2": (28.0, 53.0, 3),
    "flawless-blades-3": (34.0, 53.0, 3),
}


_SECOND_LAYOUT = "take-and-hold-vs-reconnaissance-layout-2"
_SECOND_FORMATIONS = {
    "fulgrim": (3.4, 56.6, 1),
    "maulerfiend": (2.5, 50.4, 1),
    "daemon-prince-of-slaanesh": (3.0, 32.2, 1),
    "flawless-blades-lucius": (7.4, 56.9, 4),
    "noise-marines-1": (15.0, 56.9, 4),
    "noise-marines-2": (14.8, 52.9, 4),
    "infractors": (15.0, 48.5, 3),
    "tormentors": (1.2, 42.4, 2),
    "terminators-1": (1.2, 36.5, 2),
    "terminators-2": (15.0, 39.7, 3),
    "flawless-blades-2": (1.2, 36.5, 2),
    "infractors-2": (15.0, 39.7, 3),
    "flawless-blades-3": (7.5, 54.5, 3),
}


_PAIRED_FORMATIONS = {
    "chaos-rhino": (32.5, 57.45, 1),
    "fulgrim": (40.6, 56.6, 1),
    "maulerfiend": (40.5, 50.8, 1),
    "daemon-prince-of-slaanesh": (2.2, 52.8, 1),
    "flawless-blades-lucius": (1.2, 56.7, 4),
    "noise-marines-1": (9.0, 56.7, 4),
    "noise-marines-2": (16.8, 56.7, 4),
    "infractors": (24.6, 56.7, 3),
    "tormentors": (30.6, 56.7, 3),
    "flawless-blades-2": (1.3, 41.3, 3),
    "flawless-blades-3": (1.3, 45.5, 1),
}


def _pose(layout: str, unit: str, index: int, player: str, _model: str) -> Pose:
    x, y, columns = {
        LAYOUT: _FORMATIONS,
        _SECOND_LAYOUT: _SECOND_FORMATIONS,
        PEERLESS_LAYOUT: _PAIRED_FORMATIONS,
        RAPID_LAYOUT: _PAIRED_FORMATIONS,
    }[layout][unit]
    x += 1.9 * (index % columns)
    y += 1.9 * (index // columns)
    if player == PLAYERS[0]:
        return Pose.at(x, y)
    return Pose.at(44 - x, 60 - y, facing_degrees=180)


def test_december_ec_muster_two_rounds_and_exact_replay() -> None:
    _play_two_rounds(LAYOUT)


def test_december_ec_second_layout_restore_and_replay() -> None:
    _play_two_rounds(_SECOND_LAYOUT)


def test_rapid_two_round_restore_and_replay() -> None:
    _play_two_rounds(RAPID_LAYOUT)


def test_peerless_two_round_restore_and_replay() -> None:
    _play_two_rounds(PEERLESS_LAYOUT)


def _play_two_rounds(layout: str) -> None:
    paired = layout in (RAPID_LAYOUT, PEERLESS_LAYOUT)
    config = (
        rapid_transport_config()
        if layout == RAPID_LAYOUT
        else paired_config(layout)
        if paired
        else muster_config(layout=layout)
    )
    assert config.mission_setup is not None
    assert config.mission_setup.source_version == "1.4"
    assert config.mission_setup.source_id == "gw-11e-warhammer-event-companion-v1-4-2026-12"
    assert config.mission_setup.terrain_layout_id == layout
    session = LocalGameSession()
    session.start(config)
    restored = False
    warp_windows: set[int] = set()
    for _ in range(800):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 3:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 2 and not restored:
            snapshot = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(snapshot)
            assert session.to_persistence_payload() == snapshot
            assert session.advance_until_decision_or_terminal().decision_request == request
            restored = True
        if any(opt.label == "WARP PLUNGE" for opt in request.options):
            assert request.decision_type == "use_stratagem"
            assert request.actor_id == PLAYERS[0]
            assert state.active_player_id == PLAYERS[1]
            warp_windows.add(state.battle_round)
        result_id = f"ec-control:{request.request_id}"
        if request.decision_type == "submit_deployment_placement":
            placement = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
            unit = placement.unit_instance_id.rsplit(":", 1)[-1]
            result = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=partial(_pose, layout, unit)
                ),
            )
        elif is_select_next_sequencing_participant_request(request):
            result = session.submit_option(
                request_id=request.request_id,
                result_id=result_id,
                option_id=request.options[0].option_id,
            )
        elif request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE:
            (decline,) = (
                opt
                for opt in request.options
                if isinstance(opt.payload, dict) and opt.payload.get("activate") is False
            )
            result = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=decline.option_id
            )
        else:
            result = submit_standard_smoke_decision(session, status, request)
        assert result.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, (request.decision_type, result.message, result.payload)
    else:
        raise AssertionError("Two-round control exceeded its decision budget.")

    assert restored
    assert warp_windows == (set() if paired else {1, 2})
    events = session.lifecycle.decision_controller.event_log.records
    # The general boundary event carries the next active player after Fight.
    completed = [
        (
            p["battle_round"],
            p["active_player_id"],
            p["phase"] if event.event_type == "fight_phase_completed" else p["completed_phase"],
        )
        for event in events
        if isinstance(p := event.payload, dict)
        and (
            event.event_type == "fight_phase_completed"
            or (
                event.event_type == "battle_phase_completed"
                and p["completed_phase"] != BattlePhase.FIGHT.value
            )
        )
    ]
    assert completed == [
        (number, player, phase.value)
        for number in (1, 2)
        for player in PLAYERS
        for phase in BattlePhase
    ]
    assert any(
        event.event_type == "movement_activation_completed"
        and isinstance(event.payload, dict)
        and event.payload.get("movement_phase_action") == "normal_move"
        for event in events
    )
    grants = [
        (p["player_id"], p["battle_round"], p["applied_amount"])
        for event in events
        if event.event_type in {"command_points_gained", "command_points_gain_capped"}
        and isinstance(p := event.payload, dict)
        and p.get("source_id") == "faction-app:emperors-children:army-rules"
        and p["battle_round"] in (1, 2)
    ]
    assert sorted(grants, key=str) == [(player, n, 1) for player in PLAYERS for n in (1, 2)]
    checkpoint = session.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="december-ec-control")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]


def _staged_positions(initial: GameState) -> dict[str, tuple[tuple[float, float], ...]]:
    positions: dict[str, tuple[tuple[float, float], ...]] = {}
    offsets = {
        "lucius": ("flawless-blades-lucius", 6),
        "lord-exultant": ("infractors", 5),
        "lord-kakophonist-1": ("noise-marines-1", 6),
        "lord-kakophonist-2": ("noise-marines-2", 6),
    }
    for army in initial.army_definitions:
        for component in army.units:
            name = component.unit_instance_id.split(":")[-1]
            formation, start = offsets.get(name, (name, 0))
            shift = 0 if army.player_id == PLAYERS[0] else 72
            positions[component.unit_instance_id] = tuple(
                (pos.x + shift, pos.y)
                for i, model in enumerate(component.own_models, start)
                for pos in (
                    _pose(
                        PEERLESS_LAYOUT, formation, i, army.player_id, model.model_instance_id
                    ).position,
                )
            )
    return positions


def _check_rise_origin(session: LocalGameSession, bearer_id: str, impostor_id: str) -> None:
    import json

    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        ec_additional_v1008 as source,
    )

    # A late replay origin has no preceding replay to re-evaluate the offer.
    origin = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(origin).to_payload() == origin
    unknown = session.lifecycle.to_payload()
    decisions = json.dumps(unknown["decisions"])
    assert source.RISE_SOURCE_ID in decisions
    unknown["decisions"] = json.loads(
        decisions.replace(source.RISE_SOURCE_ID, "unregistered:additional-fight")
    )
    with pytest.raises(GameLifecycleError, match="Additional fight requires a registered source"):
        GameLifecycle.from_payload(unknown)

    def substitute_bearer(row: dict[str, object]) -> dict[str, object]:
        for key in ("source_model_instance_id", "additional_model_instance_id"):
            if row.get(key) == bearer_id:
                row[key] = impostor_id
        return row

    wrong = session.lifecycle.to_payload()
    wrong["decisions"] = json.loads(decisions, object_hook=substitute_bearer)
    fight = wrong["state"]["fight_phase_state"]
    assert fight is not None
    activation = fight["active_activation"]
    assert activation is not None
    assert activation.get("additional_model_instance_id") == bearer_id
    activation["additional_model_instance_id"] = impostor_id
    with pytest.raises(GameLifecycleError, match="Additional fight enhancement bearer drift"):
        GameLifecycle.from_payload(wrong)


def test_rise_native_bearer_melee_restore() -> None:
    from tests.factions.world_eaters.berzerkers_v995_fixtures import (
        staged_mirror_fight,
    )
    from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
    from tests.psychic_modifier_helpers import pending_request
    from warhammer40k_core.core.ruleset_descriptor import FightPhaseStepKind
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.fight_order import FightPhaseState
    from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
    from warhammer40k_core.engine.fights_first import FightsFirstRegistry

    config = paired_config(PEERLESS_LAYOUT, peerless_enhancement="rise-to-the-challenge")
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    initial = opening.lifecycle.state
    assert initial is not None
    enemy = "ec-a:tormentors"
    leader = "ec-b:lord-exultant"
    squad = "ec-b:infractors"
    (bearer,) = initial.army_definitions[1].unit_by_id(leader).own_models
    n = len(initial.army_definitions[0].unit_by_id(enemy).own_models)
    size = len(initial.army_definitions[1].unit_by_id(squad).own_models)
    positions = _staged_positions(initial)
    session = staged_mirror_fight(
        opening,
        fixture_id="december-rise",
        command_points={},
        positions={
            **positions,
            leader: ((52.0, 30.0),),
            squad: tuple((50.3 - 1.5 * (i // 3), 28.5 + 1.5 * (i % 3)) for i in range(size)),
            enemy: (
                (52.0, 31.8),
                (53.8, 30.0),
                (52.0, 28.2),
                *((53.8 + 1.5 * (i // 2), 28.3 + 3.4 * (i % 2)) for i in range(n - 3)),
            ),
        },
    )
    state = session.lifecycle.state
    assert state is not None
    policy = config.ruleset_descriptor.fight_policy
    fight = FightPhaseState.start(
        battle_round=1,
        active_player_id=PLAYERS[0],
        policy=policy,
        engaged_at_fight_step_start_unit_ids=(),
        fights_first_registry=FightsFirstRegistry(),
    ).with_current_step(current_step=FightPhaseStepKind.END, policy=policy)
    state.replace_fight_phase_state(fight)
    choices = 0
    declarations = 0
    for _ in range(90):
        request = pending_request(session)
        current = session.lifecycle.state
        assert current is not None
        if (
            current.current_battle_phase is not BattlePhase.FIGHT
            or current.active_player_id != PLAYERS[0]
        ):
            break
        wanted = next(
            (
                o
                for o in request.options
                if o.label in ("Use Rise to the Challenge", "Sustained Hits 1")
            ),
            None,
        )
        if wanted is not None:
            choices += 1
            status = session.submit_option(
                request_id=request.request_id,
                result_id=request.request_id + ":choose",
                option_id=wanted.option_id,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
            if wanted.label == "Use Rise to the Challenge":
                _check_rise_origin(
                    session,
                    bearer.model_instance_id,
                    initial.army_definitions[1].unit_by_id(squad).own_model_ids()[0],
                )
        elif request.decision_type == "submit_melee_declaration":
            declarations += 1
            saved = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(saved)
            assert pending_request(session) == request
            proposal = MeleeDeclarationProposalRequest.from_decision_request(request)
            assert proposal.available_weapons
            attacks: list[JsonValue] = []
            primary = False
            for row in proposal.available_weapons:
                assert isinstance(row, dict)
                assert row["model_instance_id"] == bearer.model_instance_id
                targets = row["engaged_target_unit_instance_ids"]
                assert isinstance(targets, list)
                if not targets or (primary and not row["is_extra_attacks"]):
                    continue
                if not row["is_extra_attacks"]:
                    primary = True
                attacks.append(
                    {
                        "attacker_model_instance_id": row["model_instance_id"],
                        "weapon_instance_id": row["weapon_instance_id"],
                        "wargear_id": row["wargear_id"],
                        "weapon_profile_id": row["weapon_profile_id"],
                        "target_allocations": [{"target_unit_instance_id": targets[0]}],
                    }
                )
            payload: dict[str, JsonValue] = {
                "proposal_request_id": proposal.request_id,
                "proposal_kind": proposal.proposal_kind,
                "player_id": proposal.actor_id,
                "battle_round": proposal.battle_round,
                "unit_instance_id": proposal.unit_instance_id,
                "source_decision_request_id": proposal.source_decision_request_id,
                "source_decision_result_id": proposal.source_decision_result_id,
                "declarations": attacks,
            }
            assert primary
            assert isinstance(attacks[0], dict)
            impostor = initial.army_definitions[1].unit_by_id(squad).own_model_ids()[0]
            denied = session.fork().submit_parameterized_payload(
                request_id=request.request_id,
                result_id="rise-forged",
                payload={
                    **payload,
                    "declarations": [
                        {**attacks[0], "attacker_model_instance_id": impostor},
                        *attacks[1:],
                    ],
                },
            )
            assert denied.status_kind is LifecycleStatusKind.INVALID
            assert "additional_fight_attacker_drift" in str(denied.payload), denied
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id="rise-melee",
                payload=payload,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
        else:
            submit_gameplay_request(session, request)
        events = session.lifecycle.decision_controller.event_log.records
        if any(e.event_type == "fight_activation_completed" for e in events):
            break
    assert choices == 2
    assert declarations == 1
    events = session.lifecycle.decision_controller.event_log.records
    assert sum(e.event_type == "additional_model_fight_selected" for e in events) == 1
    assert sum(e.event_type == "fight_activation_completed" for e in events) == 1
    assert len([e for e in events if e.event_type == "unit_has_fought"]) == 1
    assert not any(e.event_type == "fight_activation_selected" for e in events)
    assert (
        LocalGameSession.from_persistence_payload(
            session.to_persistence_payload()
        ).to_persistence_payload()
        == session.to_persistence_payload()
    )


@pytest.mark.parametrize("advance", [False, True])
def test_native_rapid_transport(advance: bool) -> None:
    from tests.factions.world_eaters.berzerkers_v995_fixtures import staged_mirror_fight
    from tests.psychic_modifier_helpers import pending_request

    opening = LocalGameSession()
    opening.start(rapid_transport_config(focused=True))
    pending_request(opening)
    initial = opening.lifecycle.state
    assert initial is not None
    rhino = "ec-a:chaos-rhino"
    passenger = "ec-a:tormentors"
    assert len(initial.embarked_model_ids()) == 10
    session = staged_mirror_fight(
        opening,
        fixture_id="rapid-advance" if advance else "rapid-normal",
        positions={
            **_staged_positions(initial),
            rhino: ((38.0, 27.0),),
            "ec-a:fulgrim": ((5.0, 5.0),),
            "ec-a:maulerfiend": ((6.0, 53.0),),
            "ec-b:chaos-rhino": ((106.0, 6.0),),
            "ec-b:fulgrim": ((105.0, 52.0),),
            "ec-b:maulerfiend": ((38.0, 37.0),),
        },
        command_points={PLAYERS[0]: 1},
        phase=BattlePhase.MOVEMENT,
    )
    for _ in range(20):
        status = session.advance_until_decision_or_terminal()
        req = status.decision_request
        assert req is not None, status
        choice = None
        if req.decision_type == "select_movement_unit":
            choice = next(
                uid for uid in (rhino, passenger) if any(o.option_id == uid for o in req.options)
            )
        elif req.decision_type == "select_movement_action":
            choice = next(
                o.option_id
                for o in req.options
                if o.option_id == ("advance" if advance else "normal_move")
                or o.option_id.startswith("disembark")
            )
        elif req.decision_type == "submit_placement_proposal":
            _complete_rapid_disembark(session, req, passenger, rhino, advance)
            break
        if choice is not None:
            result = session.submit_option(
                request_id=req.request_id, result_id=f"rapid:{req.request_id}", option_id=choice
            )
        else:
            result = submit_standard_smoke_decision(session, status, req)
        assert result.status_kind is not LifecycleStatusKind.INVALID, result
    else:
        raise AssertionError("No disembark decision.")


def _complete_rapid_disembark(
    session: LocalGameSession, req: DecisionRequest, passenger: str, rhino: str, advance: bool
) -> None:
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldPlacementKind,
        ModelPlacement,
        UnitPlacement,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalRequest,
        PlacementProposalPayload,
        ProposalKind,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_from_armies
    from warhammer40k_core.engine.transport_disembark_state import (
        DisembarkModeKind,
        TransportMovementStatus,
        TransportRestrictionOverride,
        TransportRestrictionOverrideKind,
    )
    from warhammer40k_core.engine.transport_reaction_policy import transport_rapid_movement_grant
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import ec_rhino_v1008

    restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    assert restored.advance_until_decision_or_terminal().decision_request == req
    state = restored.lifecycle.state
    assert state is not None
    army = state.army_definitions[0]
    transport = rules_unit_view_from_armies(
        armies=tuple(state.army_definitions), unit_instance_id=rhino
    )
    cargo_view = rules_unit_view_from_armies(
        armies=tuple(state.army_definitions), unit_instance_id=passenger
    )
    grant = transport_rapid_movement_grant(transport, TransportMovementStatus.ADVANCE)
    assert grant is not None
    assert grant.source_id == ec_rhino_v1008.SOURCE
    assert transport_rapid_movement_grant(transport, TransportMovementStatus.FALL_BACK) is None
    assert transport_rapid_movement_grant(cargo_view, TransportMovementStatus.ADVANCE) is None
    offer = MovementProposalRequest.from_decision_request_payload(req.payload)
    assert offer.context is not None
    permit = TransportRestrictionOverride(
        override_kind=TransportRestrictionOverrideKind.RAPID_MOVEMENT_GRANT,
        source_rule_id=ec_rhino_v1008.SOURCE,
    )
    assert offer.context.get("restriction_overrides", []) == (
        [permit.to_payload()] if advance else []
    )
    assert offer.context["transport_movement_status"] == ("advance" if advance else "normal_move")
    placements = UnitPlacement(
        army.army_id,
        army.player_id,
        passenger,
        tuple(
            ModelPlacement(
                army.army_id,
                army.player_id,
                passenger,
                m.model_instance_id,
                Pose.at(34.6, 23.95 + i * 1.4),
            )
            for i, m in enumerate(army.unit_by_id(passenger).own_models)
        ),
    )
    proposal = PlacementProposalPayload(
        proposal_request_id=req.request_id,
        proposal_kind=ProposalKind.DISEMBARK,
        unit_instance_id=passenger,
        placement_kind=BattlefieldPlacementKind.DISEMBARK,
        attempted_placement=placements,
        transport_unit_instance_id=rhino,
        disembark_mode=DisembarkModeKind.RAPID_DISEMBARK,
        transport_movement_status=TransportMovementStatus.ADVANCE
        if advance
        else TransportMovementStatus.NORMAL_MOVE,
        restriction_overrides=(permit,) if advance else (),
    )
    status = restored.submit_parameterized_payload(
        request_id=req.request_id,
        result_id="advance-disembark",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind not in {
        LifecycleStatusKind.INVALID,
        LifecycleStatusKind.UNSUPPORTED,
    }, status
    state = restored.lifecycle.state
    assert state is not None
    cargo = state.disembarked_unit_state_for_unit(
        player_id=army.player_id, battle_round=1, unit_instance_id=passenger
    )
    assert cargo is not None
    assert not cargo.can_declare_charge
    assert not cargo.can_move_further
    assert len(state.embarked_model_ids()) == 5
    counted = state.normal_move_states_for_unit_phase(
        player_id=army.player_id,
        battle_round=1,
        phase=BattlePhase.MOVEMENT,
        unit_instance_id=passenger,
    )
    assert [m.source_rule_id for m in counted] == ([ec_rhino_v1008.SOURCE] if advance else [])
    checkpoint = restored.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )

    used = False
    for _ in range(80):
        status = restored.advance_until_decision_or_terminal()
        choice = status.decision_request
        assert choice is not None, status
        if choice.decision_type == "select_charging_unit":
            assert used is not advance
            assert any(o.option_id == passenger for o in choice.options) is not advance
            resume = LocalGameSession.from_persistence_payload(restored.to_persistence_payload())
            assert resume.advance_until_decision_or_terminal().decision_request == choice
            break
        if choice.decision_type == "use_stratagem" and any(
            o.label == "CEASELESS ONSLAUGHT" for o in choice.options
        ):
            assert not advance
            assert not used
            used = True
            (card,) = (o for o in choice.options if o.label == "CEASELESS ONSLAUGHT")
            assert passenger in str(card.payload)
            declined = restored.fork()
            declined.submit_option(
                request_id=choice.request_id,
                result_id="decline-ceaseless",
                option_id="decline_stratagem_window",
            )
            no_grant = declined.advance_until_decision_or_terminal().decision_request
            assert no_grant is not None
            assert no_grant.decision_type == "select_charging_unit"
            assert all(o.option_id != passenger for o in no_grant.options)
            outcome = restored.submit_option(
                request_id=choice.request_id, result_id="use-ceaseless", option_id=card.option_id
            )
        else:
            outcome = submit_standard_smoke_decision(restored, status, choice)
        assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome
    else:
        raise AssertionError("No Charge selection")
