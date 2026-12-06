"""Native two-round game and opt-in replay for the pinned v995 Daemons rosters.

Run with python -m tests.support.daemons_v995_native_smoke --evidence-dir PATH.
"""

import argparse
import json
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import cast

from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.support.cavalcade_native_prefix import SHADOW_LORD_SOURCE_ID
from tests.support.monster_mash_v995 import (
    CAVALCADE_PLAYER,
    MISSION_LAYOUT,
    MONSTER_MASH_PLAYER,
    monster_mash_vs_cavalcade_config,
)

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementProposal,
    DeploymentPlacementRequest,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.cavalcade_of_chaos.stratagems import (  # noqa: E501
    WARP_RIDERS_STRATAGEM_ID,
)
from warhammer40k_core.engine.movement_proposals import (
    PLACEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalPayload,
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind, SetupStep
from warhammer40k_core.engine.replay import ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.engine.reserves import ReserveStatus
from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.tracked_targets import SELECT_TRACKED_TARGET_DECISION_TYPE
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_v995_catalog_correction_2026_12 as catalog_correction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_daemonic_incursion_ir_support_2026_27 import (  # noqa: E501
    DRAUGHT_OF_TERROR_STRATAGEM_ID,
)

_KAIROS = "monster-mash-a:kairos-fateweaver"
_RIDERS = "cavalcade-b:bloodcrushers-2"
_RESERVE = "cavalcade-b:bloodcrushers-3"

# Fixed poses on the October Take and Hold vs Purge the Foe layout. Entries
# follow the public placement request's model order within each rules unit.
_POSES = {
    _KAIROS: ((3, 3),),
    "monster-mash-a:belakor": ((3.8, 8),),
    "monster-mash-a:rotigus": ((3.5, 13.9),),
    "monster-mash-a:shalaxi-helbane": ((3.3, 21),),
    "monster-mash-a:skarbrand": ((3.1, 39),),
    "monster-mash-a:bloodletters": tuple(
        (1.2 + column * 1.45, 31.5 + row * 1.45)
        for row, column in (divmod(index, 3) for index in range(10))
    ),
    "monster-mash-a:flamers": ((1.4, 26), (1.4, 28), (1.4, 30)),
    "monster-mash-a:plaguebearers": tuple(
        (1.2 + column * 1.5, 56.8 + row * 1.6)
        for row, column in (divmod(index, 5) for index in range(10))
    ),
    "monster-mash-a:seekers": tuple((2, 45.5 + index * 2.2) for index in range(5)),
    "cavalcade-b:belakor": ((41.8, 57.1),),
    "cavalcade-b:bloodthirster": ((39.5, 20.5),),
    "cavalcade-b:lord-of-change-1": ((38, 28),),
    "cavalcade-b:bloodcrushers-1": (
        (38.2, 45.3),
        (42.0, 45.3),
        (38.2, 49.0),
        (42.0, 49.0),
        (38.2, 52.7),
        (42.0, 52.7),
    ),
    _RIDERS: (
        (34.1, 1.55),
        (37.9, 1.55),
        (41.7, 1.55),
        (34.1, 4.20),
        (37.9, 4.20),
        (41.7, 4.20),
    ),
    "cavalcade-b:nurglings": ((38.5, 11), (40.35, 11), (38.5, 12.85)),
    "cavalcade-b:seekers": tuple((42, 23.5 + index * 2.1) for index in range(5)),
    "cavalcade-b:plaguebearers": (
        (36.9, 55.25),
        (38.30, 55.25),
        (39.75, 54.9),
        (36.90, 56.6),
        (38.30, 56.6),
        (36.9, 57.95),
        (38.30, 57.95),
        (36.9, 59.3),
        (38.30, 59.3),
        (39.75, 59.3),
    ),
}


def _placements(request: DeploymentPlacementRequest) -> JsonValue:
    army_id, _ = request.unit_instance_id.split(":", 1)
    return validate_json_value(
        DeploymentPlacementProposal(
            proposal_request_id=request.request_id,
            proposal_kind=request.proposal_kind,
            game_id=request.game_id,
            ruleset_descriptor_hash=request.ruleset_descriptor_hash,
            setup_step=SetupStep.DEPLOY_ARMIES,
            player_id=request.player_id,
            unit_instance_id=request.unit_instance_id,
            placement_kind=request.placement_kind,
            model_placements=tuple(
                ModelPlacement(
                    army_id, request.player_id, request.unit_instance_id, model_id, Pose.at(x, y)
                )
                for model_id, (x, y) in zip(
                    request.model_instance_ids, _POSES[request.unit_instance_id], strict=True
                )
            ),
            context=request.context,
        ).to_payload()
    )


def _sequencing_option_id(eligible_option_ids: list[str]) -> str:
    # The viewer offer already applies priority, ownership, and eligibility.
    # Stable ID order breaks ties only within that offer.
    return min(eligible_option_ids)


def start_daemons_matchup() -> LocalGameSession:
    session = LocalGameSession()
    config = monster_mash_vs_cavalcade_config()
    catalog = catalog_correction.monster_mash_catalog_package().army_catalog
    session.start(
        replace(
            config,
            army_catalog=catalog,
            army_muster_requests=tuple(
                replace(
                    request,
                    catalog_id=catalog.catalog_id,
                    source_package_id=catalog.source_package_id,
                )
                for request in config.army_muster_requests
            ),
        )
    )
    return session


def _write_checkpoint(session: LocalGameSession, path: Path) -> float:
    started = perf_counter()
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(session.to_persistence_payload()), encoding="utf-8")
    pending.replace(path)
    seconds = perf_counter() - started
    print(f"save wall={seconds:.3f} checkpoint={path.name}", flush=True)
    return seconds


def _reserve_action(offers: list[str], *, arrival_permitted: bool) -> str | None:
    choices = ("ingress:deep_strike", "ingress") if arrival_permitted else ("remain_stationary",)
    return next((offer for offer in choices if offer in offers), None)


def _assert_completed_phases(session: LocalGameSession) -> None:
    completed = {
        (
            payload.get("battle_round"),
            payload.get("active_player_id"),
            payload.get(
                "phase" if event.event_type == "fight_phase_completed" else "completed_phase"
            ),
        )
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type in {"battle_phase_completed", "fight_phase_completed"}
        and isinstance(payload := event.payload, dict)
        and type(payload.get("battle_round")) is int
        and isinstance(payload.get("active_player_id"), str)
    }
    for battle_round in (1, 2):
        for player in (MONSTER_MASH_PLAYER, CAVALCADE_PLAYER):
            for phase in BattlePhase:
                assert (battle_round, player, phase.value) in completed, (
                    battle_round,
                    player,
                    phase,
                )


def _assert_reserve_history(session: LocalGameSession) -> None:
    (remain,) = (
        record
        for record in session.lifecycle.decision_controller.records
        if record.result.actor_id == CAVALCADE_PLAYER
        and record.result.decision_type == "select_movement_action"
        and record.result.selected_option_id == "remain_stationary"
        and isinstance(record.request.payload, dict)
        and record.request.payload.get("battle_round") == 1
        and record.request.payload.get("unit_instance_id") == _RESERVE
    )
    assert any(option.option_id == "ingress" for option in remain.request.options)
    state = session.lifecycle.state
    assert state is not None
    reserve = state.reserve_state_for_unit(_RESERVE)
    assert reserve is not None
    assert reserve.arrived_battle_round == 2
    assert reserve.status is ReserveStatus.ARRIVED


def play_daemons_two_rounds(
    session: LocalGameSession, *, evidence_dir: Path | None = None, first_step: int = 0
) -> None:
    state = session.lifecycle.state
    assert state is not None
    taken_stratagems = {use.stratagem_id for use in state.stratagem_use_records}
    assert first_step == len(session.lifecycle.decision_controller.records)
    restored = first_step > 0 and state.battle_round == 2
    clock_started = perf_counter()
    paused_seconds = 0.0
    turn_started = 0.0
    last_boundary: tuple[int, str | None, BattlePhase | None] | None = None
    for step in range(first_step, 260):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        phase = state.current_battle_phase
        active = state.active_player_id
        boundary = (state.battle_round, active, phase)
        if boundary != last_boundary:
            play_elapsed = perf_counter() - clock_started - paused_seconds
            if last_boundary is not None and boundary[:2] != last_boundary[:2]:
                previous_round, previous_player, _ = last_boundary
                print(
                    f"turn play={play_elapsed - turn_started:.3f} "
                    f"round={previous_round} player={previous_player}",
                    flush=True,
                )
                turn_started = play_elapsed
            print(
                f"boundary play={play_elapsed:.3f} "
                f"step={step} round={state.battle_round} active={active} phase={phase}",
                flush=True,
            )
            if (
                evidence_dir is not None
                and last_boundary is not None
                and state.battle_round == 2
                and active == CAVALCADE_PLAYER
                and last_boundary[1] == MONSTER_MASH_PLAYER
            ):
                paused_seconds += _write_checkpoint(
                    session, evidence_dir / "round-2-cavalcade-checkpoint.json"
                )
            last_boundary = boundary
        if state.battle_round == 3:
            break
        if evidence_dir is not None and state.battle_round == 2 and not restored:
            checkpoint = evidence_dir / "round-2-checkpoint.json"
            paused_seconds += _write_checkpoint(session, checkpoint)
            restore_started = perf_counter()
            saved = validate_json_value(json.loads(checkpoint.read_text(encoding="utf-8")))
            session = LocalGameSession.from_persistence_payload(saved)
            assert session.to_persistence_payload() == saved
            assert session.lifecycle.pending_decision_request() == status.decision_request
            restore_seconds = perf_counter() - restore_started
            paused_seconds += restore_seconds
            print(f"restore wall={restore_seconds:.3f} checkpoint={checkpoint.name}", flush=True)
            restored = True

        request = status.decision_request
        assert request is not None, status
        assert request.actor_id is not None, status
        actor = request.actor_id
        scripted_move = _KAIROS if actor == MONSTER_MASH_PLAYER else _RIDERS
        viewer = ViewerContext.for_player(actor)
        native_stationary = (
            evidence_dir is None
            and request.decision_type == "select_movement_action"
            and isinstance(request.payload, dict)
            and request.payload["unit_instance_id"] not in (scripted_move, _RESERVE)
        )
        pending = (
            request.to_payload()
            if native_stationary
            else session.view_for_context(viewer=viewer)["pending_decision"]
        )
        assert pending is not None
        options = [option["option_id"] for option in pending["options"]]
        family = pending["decision_type"]
        payload = pending["payload"]
        proposal: JsonValue | None = None
        option_id = {
            "select_secondary_missions": "fixed:assassination:bring_it_down",
            "select_prebattle_action": "complete_prebattle_actions",
            "select_shooting_unit": "complete_shooting_phase",
            "select_charging_unit": "complete_charge_phase",
            "resolve_reaction_window": "decline",
        }.get(family)
        if family == "select_reserve_declaration":
            option_id = "complete_reserve_declarations"
            if actor == CAVALCADE_PLAYER and state.reserve_state_for_unit(_RESERVE) is None:
                option_id = f"declare_deep_strike:{_RESERVE}"
        elif family == "select_deployment_unit":
            option_id = next(option for option in options if option.startswith("deploy:"))
        elif family == "submit_deployment_placement":
            proposal = _placements(
                DeploymentPlacementRequest.from_decision_request_payload(payload)
            )
        elif family == SEQUENCING_DECISION_TYPE:
            option_id = _sequencing_option_id(options)
        elif family == SELECT_TRACKED_TARGET_DECISION_TYPE:
            # The tracked-target request lists only legal current targets.
            option_id = min(options)
        elif family == "select_faction_rule_battle_round_option":
            (option_id,) = (
                option["option_id"]
                for option in pending["options"]
                if isinstance(option["payload"], dict)
                and option["payload"].get("selected_shadow_form_source_id") == SHADOW_LORD_SOURCE_ID
            )
        elif family == "select_faction_rule_shooting_phase_start_option":
            (option_id,) = (
                option["option_id"]
                for option in pending["options"]
                if isinstance(option["payload"], dict)
                and isinstance(
                    selected := option["payload"].get("selected_named_weapon_ability_choice"), dict
                )
                and selected.get("keyword") == "Ignores Cover"
            )
        elif family == "select_movement_unit":
            battlefield_options = [
                option["option_id"]
                for option in pending["options"]
                if isinstance(option["payload"], dict)
                and option["payload"].get("unit_location") == "battlefield"
            ]
            if scripted_move in battlefield_options:
                option_id = scripted_move
            elif battlefield_options:
                option_id = min(battlefield_options)
            elif actor == CAVALCADE_PLAYER and any(
                option["option_id"] == _RESERVE
                and isinstance(option["payload"], dict)
                and option["payload"].get("unit_location") == "strategic_reserves"
                for option in pending["options"]
            ):
                option_id = _RESERVE
        elif family == "select_movement_action":
            assert isinstance(payload, dict)
            option_id = (
                "normal_move"
                if state.battle_round == 1 and payload["unit_instance_id"] == scripted_move
                else "remain_stationary"
            )
            if (
                actor == CAVALCADE_PLAYER
                and payload["unit_instance_id"] == _RESERVE
                and (reserve := state.reserve_state_for_unit(_RESERVE)) is not None
                and reserve.status is ReserveStatus.IN_RESERVES
            ):
                mission = session.lifecycle.config.ruleset_descriptor.mission_policy
                # This unit started in Reserves during Declare Battle Formations.
                option_id = _reserve_action(
                    options,
                    arrival_permitted=(
                        state.battle_round not in mission.reserves_arrival_blocked_battle_rounds
                    ),
                )
                print(
                    f"reserve action round={state.battle_round} unit={_RESERVE} "
                    f"offered={options} chosen={option_id}",
                    flush=True,
                )
        elif family == PLACEMENT_PROPOSAL_DECISION_TYPE:
            placement = MovementProposalRequest.from_decision_request_payload(payload)
            if placement.unit_instance_id == _RESERVE and actor == CAVALCADE_PLAYER:
                assert BattlefieldPlacementKind.DEEP_STRIKE in placement.placement_kinds
                context = placement.context
                assert context is not None
                assert context["component_unit_instance_ids"] == [_RESERVE]
                model_ids = context["model_instance_ids"]
                assert isinstance(model_ids, list)
                assert len(model_ids) == 6
                models: list[ModelPlacement] = []
                army_id, _ = _RESERVE.split(":", 1)
                for index, model_id in enumerate(model_ids):
                    assert isinstance(model_id, str)
                    row, column = divmod(index, 3)
                    models.append(
                        ModelPlacement(
                            army_id,
                            actor,
                            _RESERVE,
                            model_id,
                            Pose.at(20 + column * 3.8, 1.65 + row * 2.65),
                        )
                    )
                proposal = validate_json_value(
                    PlacementProposalPayload(
                        proposal_request_id=placement.request_id,
                        proposal_kind=placement.proposal_kind,
                        unit_instance_id=_RESERVE,
                        placement_kind=BattlefieldPlacementKind.DEEP_STRIKE,
                        attempted_placement=UnitPlacement(army_id, actor, _RESERVE, tuple(models)),
                    ).to_payload()
                )
        elif family == "submit_movement_proposal":
            movement = MovementProposalRequest.from_decision_request_payload(payload)
            assert movement.unit_instance_id == scripted_move
            witness = straight_line_witness_for_unit(
                session.lifecycle,
                unit_instance_id=scripted_move,
                dx=1 if actor == MONSTER_MASH_PLAYER else 0,
                dy=0.25 if actor == CAVALCADE_PLAYER else 0,
            )
            proposal = validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=movement.request_id,
                    proposal_kind=movement.proposal_kind,
                    unit_instance_id=scripted_move,
                    movement_phase_action="normal_move",
                    movement_mode="normal",
                    witness=witness,
                ).to_payload()
            )
        elif family == "use_stratagem":
            option_id = "decline_stratagem_window"
            stratagem = (
                DRAUGHT_OF_TERROR_STRATAGEM_ID
                if actor == MONSTER_MASH_PLAYER
                else WARP_RIDERS_STRATAGEM_ID
            )
            for candidate in options:
                if (
                    candidate.startswith(f"use-stratagem:{stratagem}:")
                    and scripted_move in candidate
                    and stratagem not in taken_stratagems
                ):
                    option_id = candidate
                    taken_stratagems.add(stratagem)
                    break
        elif family == "submit_stratagem_target_proposal":
            proposal = stratagem_decline_payload()
        result_id = f"daemons-v995-battle:{request.request_id}"
        if proposal is None:
            if option_id is None or option_id not in options:
                if evidence_dir is not None:
                    _write_checkpoint(session, evidence_dir / "unhandled-decision-checkpoint.json")
                raise AssertionError((family, actor, option_id, options))
            if native_stationary:
                status = session.submit_option(
                    request_id=request.request_id, option_id=option_id, result_id=result_id
                )
            else:
                status = session.submit_viewer_option(
                    viewer=viewer,
                    request_id=pending["request_id"],
                    option_id=option_id,
                    result_id=result_id,
                )
        else:
            status = session.submit_viewer_parameterized_payload(
                viewer=viewer,
                request_id=pending["request_id"],
                payload=proposal,
                result_id=result_id,
            )
        print(
            f"decision play={perf_counter() - clock_started - paused_seconds:.3f} "
            f"step={step} round={state.battle_round} actor={actor} "
            f"family={family} option={option_id} status={status.status_kind}",
            flush=True,
        )
        if status.status_kind in {LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED}:
            if evidence_dir is not None:
                _write_checkpoint(session, evidence_dir / "rejected-decision-checkpoint.json")
            raise AssertionError(json.dumps(status.to_payload()))
    else:
        raise AssertionError("The two-round Daemons smoke exceeded its predeclared request budget.")

    _assert_completed_phases(session)
    _assert_reserve_history(session)
    assert evidence_dir is None or restored
    state = session.lifecycle.state
    assert state is not None
    assert state.mission_setup is not None
    assert state.mission_setup.battlefield_layout_id == MISSION_LAYOUT
    assert [
        (army.detachment_selection.detachment_ids, army.force_disposition_id)
        for army in state.army_definitions
    ] == [
        (("daemonic-incursion",), "take-and-hold"),
        (("cavalcade-of-chaos", "shadow-legion"), "purge-the-foe"),
    ]
    assert [
        sum(row.points for row in army.unit_points)
        + sum(row.points for row in army.enhancement_point_values)
        for army in state.army_definitions
    ] == [1995, 2000]
    assert taken_stratagems == {DRAUGHT_OF_TERROR_STRATAGEM_ID, WARP_RIDERS_STRATAGEM_ID}
    assert {(use.player_id, use.stratagem_id) for use in state.stratagem_use_records} == {
        (MONSTER_MASH_PLAYER, DRAUGHT_OF_TERROR_STRATAGEM_ID),
        (CAVALCADE_PLAYER, WARP_RIDERS_STRATAGEM_ID),
    }
    if evidence_dir is not None:
        _write_checkpoint(session, evidence_dir / "round-3-checkpoint.json")
    print("Two rounds completed", flush=True)


def _verify_replay(checkpoint: Path, output: Path) -> None:
    started = perf_counter()
    payload = validate_json_value(json.loads(checkpoint.read_bytes()))
    assert isinstance(payload, dict)
    lifecycle = payload["lifecycle"]
    assert isinstance(lifecycle, dict)
    state = lifecycle["state"]
    assert isinstance(state, dict)
    assert state["battle_round"] == 3
    artifact = cast(ReplayArtifactPayload, payload["replay_artifact"])
    replay = ReplayRunner.from_payload(artifact).run()
    output.write_text(json.dumps(replay.to_payload()), encoding="utf-8")
    print(
        f"replay wall={perf_counter() - started:.3f} exact={replay.reproduced_exactly}", flush=True
    )
    assert replay.reproduced_exactly, replay.to_payload()
    assert replay.final_event_log_hash == payload["event_log_hash"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    output = parser.parse_args().evidence_dir
    output.mkdir(parents=True, exist_ok=False)
    play_daemons_two_rounds(start_daemons_matchup(), evidence_dir=output)
    _verify_replay(output / "round-3-checkpoint.json", output / "replay-result.json")


if __name__ == "__main__":
    main()
