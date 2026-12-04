"""Opt-in native Berzerkers mirror through the first resolved Forgefiend attack."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import cast

from scripts.smoke_berzerkers_opening import write_smoke_json
from warhammer40k_core.adapters.headless import submit_headless_decision
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import GameViewPayload
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.phases.shooting_model import ShootingDeclarationProposalRequestPayload
from warhammer40k_core.engine.replay import (
    ReplayArtifact,
    ReplayArtifactPayload,
    ReplayProjectionCheckpoint,
    ReplayProjectionSnapshot,
    ReplayRunner,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.weapon_declaration import (
    ShootingDeclarationProposal,
    WeaponDeclaration,
)

_CASE = "berzerkers-v995-first-forgefiend-attack-v1"
_ATTACKER = "berzerkers-a:forgefiend-1"
_ATTACKER_MODEL = f"{_ATTACKER}:000002638:forgefiend:001"
_TARGET = "berzerkers-b:forgefiend-1"
_ECTOPLASMA = "000002638:ectoplasma-cannon"
_PROFILE = f"{_ECTOPLASMA}:standard"
_HADES = "000002638:hades-autocannon"
_MOVEMENT_ORDER = (
    "attached-unit:berzerkers-a:khorne-berzerkers-1",
    "attached-unit:berzerkers-a:exalted-eightbound-1",
    "attached-unit:berzerkers-a:khorne-berzerkers-2",
    "berzerkers-a:angron",
    "berzerkers-a:chaos-rhino",
    "berzerkers-a:eightbound-1",
    "berzerkers-a:eightbound-2",
    "berzerkers-a:exalted-eightbound-2",
    _ATTACKER,
    "berzerkers-a:forgefiend-2",
    "berzerkers-a:goremongers",
    "berzerkers-a:jakhals",
)
_DECLINES = {
    "use_stratagem": "decline_stratagem_window",
    "resolve_reaction_window": "decline",
    "select_dice_reroll": "decline",
}


def _object(payload: JsonValue) -> dict[str, JsonValue]:
    assert isinstance(payload, dict), payload
    return payload


def _receipt(stage: str, **fields: object) -> None:
    print(json.dumps({"stage": stage, **fields}, allow_nan=False), flush=True)


class _Choices:
    """Only the named Movement, Shooting, and optional-decline routes are legal here."""

    def __init__(self) -> None:
        self.movement_count = 0
        self.ectoplasma_id: str | None = None
        self.hades_ids: tuple[str, ...] = ()

    def choose_option(self, *, request: DecisionRequest, view: GameViewPayload) -> str:
        family = request.decision_type
        issued = {option.option_id for option in request.options}
        assert view["battle_round"] == 1
        assert view["active_player_id"] == "player-a"
        if family == "select_movement_unit":
            remaining = _MOVEMENT_ORDER[self.movement_count :]
            assert request.actor_id == "player-a"
            assert remaining
            assert issued == set(remaining)
            selected = remaining[0]
            self.movement_count += 1
        elif family == "select_movement_action":
            assert request.actor_id == "player-a"
            assert self.movement_count > 0
            assert (
                _object(request.payload)["unit_instance_id"]
                == (_MOVEMENT_ORDER[self.movement_count - 1])
            )
            selected = "remain_stationary"
        elif family == "select_shooting_unit":
            assert request.actor_id == "player-a"
            assert self.movement_count == len(_MOVEMENT_ORDER)
            assert self.ectoplasma_id is None, "The Forgefiend already declared its attack."
            selected = _ATTACKER
        elif family == "select_shooting_type":
            assert request.actor_id == "player-a"
            assert _object(request.payload)["unit_instance_id"] == _ATTACKER
            selected = ShootingType.NORMAL.value
        elif family in _DECLINES:
            selected = _DECLINES[family]
        else:
            raise AssertionError(f"Unexpected finite offer {family}: {sorted(issued)}")
        assert selected in issued, (family, selected, sorted(issued))
        _receipt("choice", decision_type=family, actor=request.actor_id, choice=selected)
        return selected

    def generate_payload(self, *, request: DecisionRequest, view: GameViewPayload) -> JsonValue:
        family = request.decision_type
        assert view["battle_round"] == 1
        assert view["active_player_id"] == "player-a"
        payload = _object(request.payload)
        if family == "submit_stratagem_target_proposal":
            assert payload["declinable"] is True, "Expected an optional stratagem proposal."
            _receipt("choice", decision_type=family, actor=request.actor_id, choice="decline")
            return stratagem_decline_payload()
        if family != "submit_shooting_declaration":
            raise AssertionError(f"Unexpected parameterized offer {family}.")
        offer = cast(ShootingDeclarationProposalRequestPayload, payload["proposal_request"])
        assert request.actor_id == offer["actor_id"] == offer["active_player_id"] == "player-a"
        assert offer["unit_instance_id"] == _ATTACKER
        assert offer["selected_shooting_type"] == ShootingType.NORMAL.value
        assert offer["firing_deck_value"] is None
        assert not offer["shooting_weapon_selection_limits"]
        assert self.ectoplasma_id is None

        weapons = offer["available_weapons"]
        assert Counter(weapon["wargear_id"] for weapon in weapons) == {_ECTOPLASMA: 1, _HADES: 2}
        assert {weapon["model_instance_id"] for weapon in weapons} == {_ATTACKER_MODEL}
        assert len({weapon["weapon_instance_id"] for weapon in weapons}) == 3
        (cannon,) = (weapon for weapon in weapons if weapon["wargear_id"] == _ECTOPLASMA)
        assert cannon["weapon_profile_id"] == _PROFILE
        self.ectoplasma_id = cannon["weapon_instance_id"]
        self.hades_ids = tuple(
            weapon["weapon_instance_id"] for weapon in weapons if weapon["wargear_id"] == _HADES
        )
        rows = tuple(_object(row) for row in offer["target_candidates"])
        (target,) = (
            row
            for row in rows
            if row["weapon_instance_id"] == self.ectoplasma_id
            and row["target_unit_instance_id"] == _TARGET
        )
        assert target["is_legal"] is True, target
        assert ShootingType.NORMAL.value in cast(list[str], target["shooting_types"]), target
        assert target["observer_model_id"] == _ATTACKER_MODEL
        assert target["weapon_profile_id"] == _PROFILE
        assert target["required_weapon_ability_selections"] == []
        proposal = ShootingDeclarationProposal(
            proposal_request_id=offer["request_id"],
            proposal_kind=offer["proposal_kind"],
            player_id=offer["actor_id"],
            battle_round=offer["battle_round"],
            unit_instance_id=offer["unit_instance_id"],
            source_decision_request_id=offer["source_decision_request_id"],
            source_decision_result_id=offer["source_decision_result_id"],
            declarations=(
                WeaponDeclaration(
                    weapon_instance_id=self.ectoplasma_id,
                    attacker_model_instance_id=cannon["model_instance_id"],
                    wargear_id=cannon["wargear_id"],
                    weapon_profile_id=cannon["weapon_profile_id"],
                    target_unit_instance_id=_TARGET,
                    shooting_type=ShootingType.NORMAL,
                ),
            ),
            visibility_cache_key=offer["visibility_cache_key"],
        )
        _receipt(
            "choice",
            decision_type=family,
            actor=request.actor_id,
            weapon_instance_id=self.ectoplasma_id,
            target=_TARGET,
            hades_instances=self.hades_ids,
        )
        return validate_json_value(proposal.to_payload())


def _cargo(session: LocalGameSession) -> frozenset[str]:
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert tuple(army.army_id for army in state.army_definitions) == (
        "berzerkers-a",
        "berzerkers-b",
    )
    models: set[str] = set()
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        assert sum(row.points for row in army.unit_points) == 1985
        kharn = f"{army.army_id}:kharn-the-betrayer"
        berzerkers = f"{army.army_id}:khorne-berzerkers-1"
        cargo = state.transport_cargo_state_for_transport(f"{army.army_id}:chaos-rhino")
        assert cargo is not None
        assert set(cargo.embarked_unit_instance_ids) == {kharn, berzerkers}
        assert len(army.unit_by_id(kharn).own_model_ids()) == 1
        assert len(army.unit_by_id(berzerkers).own_model_ids()) == 10
        models.update(army.unit_by_id(kharn).own_model_ids())
        models.update(army.unit_by_id(berzerkers).own_model_ids())
    assert len(models) == 22
    assert models == set(state.embarked_model_ids())
    assert models.isdisjoint(state.battlefield_state.placed_model_ids())
    return frozenset(models)


def _projection(
    lifecycle: GameLifecycle, boundary: ReplayProjectionCheckpoint
) -> ReplayProjectionSnapshot:
    session = LocalGameSession(lifecycle=lifecycle)
    _cargo(session)
    view = session.view(viewer_player_id=boundary.viewer_player_id)
    return ReplayProjectionSnapshot(
        boundary.viewer_player_id, view["projection_schema"], view["projection_state_hash"]
    )


def _boundary(
    session: LocalGameSession, checkpoint_id: str, suffix_length: int
) -> ReplayProjectionCheckpoint:
    view = session.view(viewer_player_id="player-a")
    return ReplayProjectionCheckpoint.from_lifecycle(
        lifecycle=session.lifecycle,
        checkpoint_id=checkpoint_id,
        decision_record_index=suffix_length,
        viewer_player_id="player-a",
        projection_schema=view["projection_schema"],
        projection_state_hash=view["projection_state_hash"],
    )


def _attack_outcome(events: tuple[EventRecord, ...]) -> dict[str, JsonValue]:
    (completion,) = (event for event in events if event.event_type == "attack_sequence_completed")
    sequence_id = _object(completion.payload)["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(event_records=events, sequence_id=sequence_id)
    assert sequence.attacking_unit_instance_id == _ATTACKER
    assert sequence.attacker_player_id == "player-a"
    assert sequence.source_phase is BattlePhase.SHOOTING
    assert sequence.used_pool_indices == (0,)
    (pool,) = sequence.attack_pools
    assert pool.attacker_model_instance_id == _ATTACKER_MODEL
    assert pool.target_unit_instance_id == _TARGET
    assert pool.wargear_id == _ECTOPLASMA
    assert pool.weapon_profile_id == _PROFILE
    assert pool.shooting_type is ShootingType.NORMAL
    steps: Counter[str] = Counter()
    hit_rolls = 0
    for event in events:
        if event.event_type != "attack_sequence_step":
            continue
        entry = _object(event.payload)
        assert entry["sequence_id"] == sequence_id
        step = entry["step"]
        assert isinstance(step, str)
        hit_rolls += int(step == "hit")
        if step in ("hit", "wound") and _object(entry["payload"])["successful"] is True:
            steps[step] += 1
    assert pool.attacks > 0
    assert hit_rolls == pool.attacks
    return {
        "completion_event": completion.event_id,
        "sequence_id": sequence_id,
        "weapon_instance_id": pool.weapon_instance_id,
        "profile": pool.weapon_profile_id,
        "target": pool.target_unit_instance_id,
        "attacks": pool.attacks,
        "hits": steps["hit"],
        "successful_wound_rolls": steps["wound"],
    }


def _target_wounds(session: LocalGameSession) -> int:
    state = session.lifecycle.state
    assert state is not None
    return sum(
        model.current_wounds
        for model in rules_unit_view_by_id(state=state, unit_instance_id=_TARGET).alive_models()
    )


def _play(opening: Path, before_normal: Path, output: Path) -> None:
    started = perf_counter()
    raw = opening.read_bytes()
    _receipt("restoring_opening", opening_sha256=sha256(raw).hexdigest())
    payload = validate_json_value(json.loads(raw))
    session = LocalGameSession.from_persistence_payload(payload)
    assert session.to_persistence_payload() == payload
    state = session.lifecycle.state
    mission = session.lifecycle.config.mission_setup
    assert state is not None
    assert state.battlefield_state is not None
    assert mission is not None
    assert state.game_id == "berzerkers-development-purge-the-foe"
    assert mission.terrain_layout_id == "purge-the-foe-vs-purge-the-foe-layout-1"
    assert not session.lifecycle.config.allow_legacy_non_strict_rosters
    assert len(state.battlefield_state.placed_model_ids()) == 92
    assert state.battle_round == 1
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    assert state.active_player_id == "player-a"
    assert session.decision_record_count() == 54
    status = session.advance_until_decision_or_terminal()
    request = status.decision_request
    assert request is not None
    assert request.decision_type == "select_movement_unit"
    initial_lifecycle = session.lifecycle.to_payload()
    origin = _boundary(session, "first-movement-offer", 0)
    cargo = _cargo(session)
    initial_wounds = _target_wounds(session)
    _receipt("opening_restored", accepted_decisions=54, seconds=perf_counter() - started)

    choices = _Choices()
    saved_before_normal = False
    for step in range(49):
        events = session.lifecycle.decision_controller.event_log.records[origin.event_count :]
        if status.status_kind is LifecycleStatusKind.ADVANCED and not any(
            event.event_type == "attack_sequence_completed" for event in events
        ):
            status = session.advance_until_decision_or_terminal()
            events = session.lifecycle.decision_controller.event_log.records[origin.event_count :]
        if any(event.event_type == "attack_sequence_completed" for event in events):
            break
        assert step < 48, "Reached the continuation's 48-choice bound."
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        assert request.actor_id in ("player-a", "player-b")
        if request.decision_type == "select_shooting_type":
            assert not saved_before_normal
            assert _object(request.payload)["unit_instance_id"] == _ATTACKER
            assert any(option.option_id == ShootingType.NORMAL.value for option in request.options)
            digest = write_smoke_json(before_normal, session.to_persistence_payload())
            saved_before_normal = True
            _receipt(
                "before_normal_saved",
                request=request.request_id,
                sha256=digest,
                accepted_decisions=session.decision_record_count(),
                seconds=perf_counter() - started,
            )
        result_id = f"{_CASE}:{step}"
        count = session.decision_record_count()
        _receipt("submitting", request=request.request_id, decision_type=request.decision_type)
        status = submit_headless_decision(
            session=session,
            status=status,
            viewer_player_id=request.actor_id,
            result_id=result_id,
            finite_option_ranker=choices,
            parameterized_payload_generator=choices,
        )
        assert status.status_kind in (
            LifecycleStatusKind.WAITING_FOR_DECISION,
            LifecycleStatusKind.ADVANCED,
        ), status
        (record,) = (
            record
            for record in session.lifecycle.decision_controller.records[count:]
            if record.result.result_id == result_id
        )
        assert record.request == request
    else:
        raise AssertionError("Forgefiend attack did not complete.")

    assert saved_before_normal
    assert _cargo(session) == cargo
    outcome = _attack_outcome(events)
    assert outcome["weapon_instance_id"] == choices.ectoplasma_id
    suffix_length = session.decision_record_count() - 54
    final = _boundary(session, "first-forgefiend-attack", suffix_length)
    artifact = ReplayArtifact.capture(
        artifact_id=_CASE,
        initial_lifecycle_payload=initial_lifecycle,
        final_lifecycle=session.lifecycle,
        projection_checkpoints=(origin, final),
    )
    digest = write_smoke_json(output, validate_json_value(artifact.to_payload()))
    _receipt(
        "attack_resolved",
        **outcome,
        damage=initial_wounds - _target_wounds(session),
        embarked_models=len(cargo),
        hades_instances=choices.hades_ids,
        suffix_decisions=suffix_length,
        suffix_events=len(events),
        replay_sha256=digest,
        seconds=perf_counter() - started,
    )


def _replay(path: Path) -> None:
    started = perf_counter()
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    _receipt("replay_started", replay_sha256=digest)
    runner = ReplayRunner.from_payload(
        cast(ReplayArtifactPayload, json.loads(raw)), projection_provider=_projection
    )
    artifact = runner.artifact
    assert artifact.artifact_id == _CASE
    origin, final = artifact.projection_checkpoints
    assert origin.checkpoint_id == "first-movement-offer"
    assert origin.decision_record_index == 0
    assert final.checkpoint_id == "first-forgefiend-attack"
    assert final.decision_record_index == len(artifact.decision_records)
    outcome = _attack_outcome(artifact.event_records)
    result = runner.run()
    assert result.reproduced_exactly, result.diagnostics
    assert result.reproduced_decision_count == len(artifact.decision_records)
    assert result.reproduced_event_count == final.event_count
    assert result.final_event_log_hash == final.event_log_hash
    _receipt(
        "replayed_exactly",
        **outcome,
        replay_sha256=digest,
        suffix_decisions=result.reproduced_decision_count,
        suffix_events=result.reproduced_event_count - origin.event_count,
        seconds=perf_counter() - started,
    )


def main() -> None:
    if not __debug__:
        raise RuntimeError("The Berzerkers attack smoke requires assertions.")
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest="stage", required=True)
    live = stages.add_parser("live")
    live.add_argument("opening", type=Path)
    live.add_argument("before_normal", type=Path)
    live.add_argument("replay_artifact", type=Path)
    replay = stages.add_parser("replay")
    replay.add_argument("replay_artifact", type=Path)
    args = parser.parse_args()
    if args.stage == "live":
        _play(args.opening, args.before_normal, args.replay_artifact)
    else:
        _replay(args.replay_artifact)


if __name__ == "__main__":
    main()
