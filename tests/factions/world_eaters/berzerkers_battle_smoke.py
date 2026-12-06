"""Run, checkpoint, and exactly verify two or five native Berzerkers rounds."""

import argparse
import faulthandler
import json
from hashlib import sha256
from pathlib import Path

# Reuse the exact scenario policies from the existing opt-in smoke scripts.
from scripts.smoke_berzerkers_first_attack import (
    _Choices as FirstAttackChoices,  # pyright: ignore[reportPrivateUsage]
)
from scripts.smoke_berzerkers_opening import (
    _new_session,  # pyright: ignore[reportPrivateUsage]
    _opening_router,  # pyright: ignore[reportPrivateUsage]
    write_smoke_json,
)

from warhammer40k_core.adapters.headless import submit_headless_decision
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import GameViewPayload
from warhammer40k_core.ai.runner import BoundedPolicyRunner, RunBoundary, RunLimits
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    stratagem_decline_payload,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

_PLAYERS = ("player-a", "player-b")
_LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-1"
_ATTACKER = "berzerkers-a:forgefiend-1"
_EXPECTED_ATTACHMENTS = {
    "exalted-eightbound-1": "slaughterbound",
    "khorne-berzerkers-1": "kharn-the-betrayer",
    "khorne-berzerkers-2": "lord-invocatus",
}
_FIXED_OPTIONS = {
    "select_movement_action": "remain_stationary",
    "select_shooting_unit": "complete_shooting_phase",
    "select_charge_unit": "complete_charge_phase",
    "use_stratagem": DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    "resolve_reaction_window": "decline",
}


class ContinuationChoices:
    """Take the scenario's remaining legal stationary and decline choices."""

    def choose_option(
        self, *, request: DecisionRequest, view: GameViewPayload | None = None
    ) -> str:
        family = request.decision_type
        issued = tuple(option.option_id for option in request.options)
        if family == SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE:
            payload = request.payload
            assert isinstance(payload, dict)
            if payload.get("submission_kind") == "wrathful_presence_mode":
                selected = source.DRIVEN_BY_ULTIMATE_RAGE_MODE
            else:
                assert payload["effect_kind"] == "world_eaters_blessings_of_khorne"
                selected = "world_eaters:blessings:none"
        elif family == "select_movement_unit":
            selected = min(issued)
        elif family == "select_faction_rule_fight_phase_start_option":
            (selected,) = (option for option in issued if option.endswith(":decline"))
        else:
            assert family in _FIXED_OPTIONS, (family, request.actor_id, issued)
            selected = _FIXED_OPTIONS[family]
        assert selected in issued, (family, request.actor_id, issued)
        return selected

    def generate_payload(
        self, *, request: DecisionRequest, view: GameViewPayload | None = None
    ) -> JsonValue:
        payload = request.payload
        assert request.decision_type == "submit_stratagem_target_proposal"
        assert isinstance(payload, dict)
        assert payload["declinable"] is True
        return stratagem_decline_payload()


def _submit_native_continuation(
    session: LocalGameSession,
    request: DecisionRequest,
    choices: ContinuationChoices,
    result_id: str,
) -> LifecycleStatus:
    if request.is_parameterized_submission_request():
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            payload=choices.generate_payload(request=request),
            result_id=result_id,
        )
    return session.submit_option(
        request_id=request.request_id,
        option_id=choices.choose_option(request=request),
        result_id=result_id,
    )


def _receipt(stage: str, **fields: object) -> None:
    print(json.dumps({"stage": stage, **fields}, allow_nan=False), flush=True)


def _check_rosters(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    mission = session.lifecycle.config.mission_setup
    assert mission is not None
    assert mission.terrain_layout_id == _LAYOUT
    assert not session.lifecycle.config.allow_legacy_non_strict_rosters
    assert tuple(army.player_id for army in state.army_definitions) == _PLAYERS

    passengers: set[str] = set()
    for army in state.army_definitions:
        army_id = army.army_id
        assert army.roster_legality_report.is_legal
        assert sum(row.points for row in army.unit_points) == 1985
        assert len(army.units) == 15
        assert sum(len(unit.own_models) for unit in army.units) == 57
        assert {
            record.bodyguard_unit_instance_id: record.leader_unit_instance_ids
            for record in state.starting_attached_unit_records
            if record.player_id == army.player_id
        } == {
            f"{army_id}:{bodyguard}": (f"{army_id}:{leader}",)
            for bodyguard, leader in _EXPECTED_ATTACHMENTS.items()
        }
        transport = state.transport_cargo_state_for_transport(f"{army_id}:chaos-rhino")
        assert transport is not None
        assert set(transport.embarked_unit_instance_ids) == {
            f"{army_id}:kharn-the-betrayer",
            f"{army_id}:khorne-berzerkers-1",
        }
        army_passengers = {
            model_id
            for component in transport.embarked_unit_instance_ids
            for model_id in army.unit_by_id(component).own_model_ids()
        }
        assert len(army_passengers) == 11
        passengers.update(army_passengers)
    assert 22 == len(passengers) == len(state.embarked_model_ids())
    assert passengers == set(state.embarked_model_ids())
    assert passengers.isdisjoint(state.battlefield_state.placed_model_ids())


def _completed_phases(events: tuple[EventRecord, ...]) -> list[tuple[JsonValue, ...]]:
    phases: list[tuple[JsonValue, ...]] = []
    for event in events:
        payload = event.payload
        if event.event_type == "fight_phase_completed":
            assert isinstance(payload, dict)
            phases.append((payload["battle_round"], payload["active_player_id"], payload["phase"]))
        elif event.event_type == "battle_phase_completed":
            assert isinstance(payload, dict)
            if payload["completed_phase"] != "fight":
                phases.append(
                    (
                        payload["battle_round"],
                        payload["active_player_id"],
                        payload["completed_phase"],
                    )
                )
    return phases


def _first_attack_completed(events: tuple[EventRecord, ...]) -> bool:
    return any(
        event.event_type == "attack_sequence_completed"
        and isinstance(event.payload, dict)
        and event.payload["attacking_unit_instance_id"] == _ATTACKER
        for event in events
    )


def _check_boundary(session: LocalGameSession, rounds: int) -> None:
    _check_rosters(session)
    events = session.lifecycle.decision_controller.event_log.records
    assert _completed_phases(events) == [
        (battle_round, player, phase.value)
        for battle_round in range(1, rounds + 1)
        for player in _PLAYERS
        for phase in BattlePhase
    ]
    assert _first_attack_completed(events)
    state = session.lifecycle.state
    assert state is not None
    if rounds == 5:
        assert state.stage is GameLifecycleStage.COMPLETE
        assert session.lifecycle.pending_decision_request() is None
        assert events[-1].event_type == "game_completed"
        assert events[-1].payload == state.game_result_payload()
    else:
        assert state.stage is GameLifecycleStage.BATTLE
        assert state.battle_round == rounds + 1
        assert state.current_battle_phase is BattlePhase.COMMAND


def _restore(checkpoint: Path) -> LocalGameSession:
    raw = checkpoint.read_bytes()
    _receipt("restoring", file=checkpoint.name, sha256=sha256(raw).hexdigest())
    payload = validate_json_value(json.loads(raw))
    session = LocalGameSession.from_persistence_payload(payload)
    assert session.to_persistence_payload() == payload
    return session


def _report_boundary(session: LocalGameSession, rounds: int, output: Path | None) -> None:
    _check_boundary(session, rounds)
    if output is None:
        return
    events = session.lifecycle.decision_controller.event_log.records
    path = output / f"round-{rounds}.json"
    digest = write_smoke_json(path, session.to_persistence_payload())
    _receipt(
        "checkpoint_saved",
        rounds=rounds,
        decisions=session.decision_record_count(),
        events=len(events),
        final_event=events[-1].event_id,
        file=path.name,
        sha256=digest,
    )


def play_berzerkers_battle(
    output: Path | None,
    rounds: int,
    *,
    resume: Path | None = None,
    resume_round: int | None = None,
) -> None:
    assert output is None or output.is_dir()
    if resume is None:
        assert resume_round is None
        session = _new_session()
        opening = BoundedPolicyRunner(
            session=session,
            router=_opening_router(),
            limits=RunLimits(policy_seed=0, max_decisions=54, max_seconds=180.0),
        ).run(stop_at=RunBoundary("battle", "movement"))
        assert opening.stop_reason == "requested_boundary"
        assert opening.final_record_count == 54
        assert all(
            choice.accepted and choice.recorded_decisions == 1 for choice in opening.decisions
        )
        saved_round = 0
    else:
        assert resume_round is not None
        assert 0 < resume_round < rounds
        session = _restore(resume)
        _check_boundary(session, resume_round)
        saved_round = resume_round
    _check_rosters(session)
    first_attack = FirstAttackChoices()
    continuation = ContinuationChoices()
    _receipt("battle_open", decisions=session.decision_record_count())
    status = session.advance_until_decision_or_terminal()
    while session.decision_record_count() < 500:
        events = session.lifecycle.decision_controller.event_log.records
        state = session.lifecycle.state
        assert state is not None
        if status.status_kind is LifecycleStatusKind.TERMINAL:
            assert rounds == 5
            _report_boundary(session, 5, output)
            return
        if state.battle_round > saved_round + 1:
            saved_round = state.battle_round - 1
            _report_boundary(session, saved_round, output)
            if saved_round == rounds:
                return
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        assert request.actor_id is not None
        count = session.decision_record_count()
        choices = continuation if _first_attack_completed(events) else first_attack
        _receipt(
            "submitting",
            accepted_decisions=count,
            request=request.request_id,
            decision_type=request.decision_type,
            actor=request.actor_id,
            battle_round=state.battle_round,
        )
        result_id = f"berzerkers-v995-battle:{count + 1}"
        if output is None and choices is continuation:
            # The stationary and decline policy only needs the issued local request.
            status = _submit_native_continuation(session, request, continuation, result_id)
        else:
            status = submit_headless_decision(
                session=session,
                status=status,
                viewer_player_id=request.actor_id,
                result_id=result_id,
                finite_option_ranker=choices,
                parameterized_payload_generator=choices,
            )
        assert status.status_kind in (
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.TERMINAL,
            LifecycleStatusKind.WAITING_FOR_DECISION,
        ), status
        (record,) = (
            record
            for record in session.lifecycle.decision_controller.records[count:]
            if record.result.result_id == result_id
        )
        assert record.request == request
        if status.status_kind is LifecycleStatusKind.ADVANCED:
            status = session.advance_until_decision_or_terminal()
    raise AssertionError("The native Berzerkers battle exceeded 500 decisions.")


def main() -> None:
    if not __debug__:
        raise RuntimeError("The Berzerkers battle smoke requires assertions.")
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest="stage", required=True)
    play = stages.add_parser("play")
    play.add_argument("output", type=Path)
    play.add_argument("--rounds", type=int, choices=(2, 5), required=True)
    play.add_argument("--resume", type=Path)
    play.add_argument("--resume-round", type=int)
    verify = stages.add_parser("verify")
    verify.add_argument("checkpoint", type=Path)
    verify.add_argument("--rounds", type=int, choices=range(1, 6), required=True)
    for stage in (play, verify):
        stage.add_argument("--seconds", type=int, required=True)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("--seconds must be positive.")
    if args.stage == "play" and (args.resume is None) != (args.resume_round is None):
        parser.error("--resume and --resume-round must be used together.")
    faulthandler.dump_traceback_later(args.seconds, exit=True)
    try:
        if args.stage == "play":
            play_berzerkers_battle(
                args.output, args.rounds, resume=args.resume, resume_round=args.resume_round
            )
        else:
            session = _restore(args.checkpoint)
            _check_boundary(session, args.rounds)
            _receipt(
                "replayed_exactly",
                rounds=args.rounds,
                decisions=session.decision_record_count(),
                events=len(session.lifecycle.decision_controller.event_log.records),
            )
    finally:
        faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    main()
