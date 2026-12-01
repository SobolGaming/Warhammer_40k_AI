"""Actual mission discovery and commit at the turn boundary, with full source layout."""

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Protocol, cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from referencing import Resource
from referencing.jsonschema import DRAFT202012, EMPTY_REGISTRY, Schema

from tests import phase17n_primary_mission_helpers as action_fixtures
from tests.phase11c_command_phase_helpers import (
    battle_state,
    default_unit_selection,
    destroy_models_with_recorded_mortal_wounds,
    phase11c_config,
    with_model_offsets,
)
from tests.phase17n_step6g_secondary_certification_helpers import seed_completed_fight_phase
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section07_fixtures import boundary_state
from warhammer40k_core.core.descriptor_hash import canonical_payload_sha256
from warhammer40k_core.core.missions import ObjectiveMarkerDefinition, ObjectiveMarkerRole
from warhammer40k_core.engine.actions import MissionActionState, MissionActionStatus
from warhammer40k_core.engine.coherency_cleanup_decisions import (
    SELECT_COHERENCY_CASUALTY_DECISION_TYPE,
    apply_coherency_result,
    next_coherency_request,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.game_state import (
    GameState,
    SecondaryMissionChoice,
    SecondaryMissionMode,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_decisions import (
    DECLINE_MISSION_ACTION_START_OPTION_ID,
    apply_mission_decision,
    request_mission_action_opportunity,
    request_mission_action_start,
)
from warhammer40k_core.engine.mission_scoring_transaction import (
    score_selected_secondary_mission_at_boundary,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_turn_end_sequencing import (
    mission_turn_end_candidates,
    mission_turn_end_record,
    request_mission_turn_end_rules,
)
from warhammer40k_core.engine.missions import mission_scoring_policies_from_setup
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlRecord,
    ObjectiveControlTiming,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phases.shooting import ShootingPhaseState
from warhammer40k_core.engine.primary_mission_action_interruptions import (
    interrupt_mission_actions_for_battle_shock,
)
from warhammer40k_core.engine.primary_mission_action_resolution import (
    resolve_primary_mission_action_at_turn_end,
    resolve_primary_mission_actions_at_turn_end,
)
from warhammer40k_core.engine.primary_scoring_boundary import (
    score_primary_objective_control_boundary,
    score_primary_player_boundary,
)
from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
    PrimaryScoringBoundaryLifecyclePayload,
    PrimaryScoringBoundaryStatus,
)
from warhammer40k_core.engine.primary_scoring_state_evidence import PrimaryScoringBoundaryKind
from warhammer40k_core.engine.primary_victory_point_policy import (
    validate_victory_point_ledger_policy,
)
from warhammer40k_core.engine.replay import (
    ReplayArtifact,
    ReplayArtifactError,
    ReplayArtifactPayload,
    ReplayRunner,
    ReplayRunStatus,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.scoring import SecondaryMissionCardMode, SecondaryMissionCardState
from warhammer40k_core.engine.secondary_scoring_boundary import (
    score_or_record_secondary_card,
    score_turn_end_mission_scoring_boundary,
)
from warhammer40k_core.engine.sequencing import SequencingRuleOrigin


@pytest.mark.parametrize("active", ["owner", "opponent"])
def test_actual_eligible_mission_commits_and_achieved_condition_at_turn_end(
    section07_definitions: Section02Definitions, section07_mission: MissionSetup, active: str
) -> None:
    state = boundary_state(
        section07_definitions,
        phase=BattlePhase.FIGHT,
        active=active,
        battle_round=2,
        mission=section07_mission,
    )
    registry = RuntimeModifierRegistry.empty()
    decisions = DecisionController()
    record = state.prepare_current_turn_end_boundary(
        completed_phase=BattlePhase.FIGHT, runtime_modifier_registry=registry
    )
    candidates = mission_turn_end_candidates(
        state=state, decisions=decisions, runtime_modifier_registry=registry
    )
    assert candidates
    assert all(c.participant.origin is SequencingRuleOrigin.MISSION for c in candidates)
    assert any(c.participant.player_id == active for c in candidates)
    assert (
        request_mission_turn_end_rules(
            state=state, decisions=decisions, runtime_modifier_registry=registry
        )
        is None
    )
    assert any(
        evidence.scoring_player_id == active
        and evidence.objective_control_record_id == record.record_id
        for evidence in state.primary_scoring_state_evidence_records
    )
    # Reconnaissance's real no-enemy-operation-markers condition is achieved in
    # this minimal boundary scene. No scoring outcome is supplied to the engine.
    if active == "opponent":
        assert state.victory_point_ledger_for_player(active).victory_points > 0
    before = state.to_payload(), decisions.to_payload()
    assert (
        request_mission_turn_end_rules(
            state=state, decisions=decisions, runtime_modifier_registry=registry
        )
        is None
    )
    assert (state.to_payload(), decisions.to_payload()) == before


@pytest.mark.parametrize("action_first", [False, True])
@pytest.mark.parametrize(
    ("attacker_disposition", "action_id", "primary_awards"),
    [
        pytest.param(
            "take-and-hold", "secure-asset", [("primary-secure-asset", 4)], id="secure-asset"
        ),
        pytest.param(
            "purge-the-foe",
            "maintain-control",
            [("primary-vital-link", 2), ("primary-vital-link", 1)],
            id="vital-link",
        ),
    ],
)
def test_state_backed_secondary_can_commit_before_dependent_primary(
    monkeypatch: pytest.MonkeyPatch,
    action_first: bool,
    attacker_disposition: str,
    action_id: str,
    primary_awards: list[tuple[str, int]],
) -> None:
    monkeypatch.setattr(
        action_fixtures,
        "battle_state",
        partial(battle_state, player_b_secondary=SecondaryMissionMode.TACTICAL),
    )
    state, decisions, pending, objective_id = _restorable_started_action(
        attacker_disposition, action_id
    )
    assert not state.primary_mission_progress_state.markers
    registry = RuntimeModifierRegistry.empty()
    assert state.mission_setup is not None
    assert state.battlefield_state is not None
    home = next(
        marker
        for marker in state.mission_setup.objective_markers
        if marker.objective_role is ObjectiveMarkerRole.ATTACKER_HOME
    )
    enemy = next(
        unit
        for army in state.army_definitions
        if army.player_id == "player-a"
        for unit in army.units
    )
    placement = state.battlefield_state.unit_placement_by_id(enemy.unit_instance_id)
    state.battlefield_state = state.battlefield_state.with_unit_placement(
        with_model_offsets(
            placement,
            home,
            offsets=((0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (0.0, 1.0), (1.0, 1.0)),
        )
    )
    state.record_secondary_mission_card_state(
        SecondaryMissionCardState.active_tactical(
            player_id="player-b",
            secondary_mission_id="display-of-might",
            battle_round=state.battle_round,
            source_result_id="dependent-primary-secondary-order-test",
        )
    )
    record = state.prepare_current_turn_end_boundary(
        completed_phase=BattlePhase.FIGHT, runtime_modifier_registry=registry
    )
    assert record.result_by_objective_id(objective_id).controlled_by_player_id == "player-b"
    ledger = state.victory_point_ledger_for_player("player-b")
    initial = len(ledger.transactions)

    def resolve_action() -> None:
        (completed,) = resolve_primary_mission_actions_at_turn_end(
            state=state,
            decisions=decisions,
            completed_phase=BattlePhase.FIGHT,
            turn_end_record=record,
            runtime_modifier_registry=registry,
        )
        assert completed.action_id == pending.action_id
        assert completed.status is MissionActionStatus.COMPLETED

    def score_display_of_might() -> SecondaryMissionCardState:
        return state.score_secondary_mission_from_state(
            player_id="player-b",
            secondary_mission_id="display-of-might",
            mode=SecondaryMissionCardMode.TACTICAL,
            phase=BattlePhase.FIGHT,
            event_log=decisions.event_log,
            runtime_modifier_registry=registry,
        )

    if action_first:
        resolve_action()
    scored = score_display_of_might()
    assert score_display_of_might() == scored
    if not action_first:
        assert not state.primary_scoring_state_evidence_records
        (deferred,) = state.primary_scoring_boundary_lifecycles
        assert deferred.status is PrimaryScoringBoundaryStatus.ACTION_DEFERRED
        assert deferred.pending_action_ids == (pending.action_id,)
        (secondary_evidence,) = state.secondary_scoring_state_evidence_records
        assert secondary_evidence.deferred_primary_action_ids == deferred.pending_action_ids
        assert not any(
            event.event_type == "primary_scoring_commit_checkpoint_recorded"
            for event in decisions.event_log.records
        )
        assert [
            (tx.source_id, tx.amount)
            for tx in state.victory_point_ledger_for_player("player-b").transactions[initial:]
        ] == [("display-of-might", 2)]
        saved = state.to_payload()
        state = GameState.from_payload(saved)
        assert state.to_payload() == saved
        tampered = state.to_payload()
        (row,) = tampered["primary_scoring_boundary_lifecycles"]
        row["pending_action_ids"] = ["another-checkpoint-action"]
        _rehash_primary_lifecycle(row)
        with pytest.raises(GameLifecycleError, match="requires exact checkpoint Actions"):
            GameState.from_payload(tampered)
        resolve_action()
        saved = state.to_payload()
        state = GameState.from_payload(saved)
        assert state.to_payload() == saved
        before_retry = decisions.to_payload()
        assert score_display_of_might() == scored
        assert state.to_payload() == saved
        assert decisions.to_payload() == before_retry
        with pytest.raises(GameLifecycleError, match="requires its active mission sequence"):
            score_primary_player_boundary(
                state=state,
                record=record,
                scoring_player_id="player-b",
                end_of_battle=False,
                runtime_modifier_registry=registry,
            )
        assert state.to_payload() == saved
        assert decisions.to_payload() == before_retry
        assert (
            request_mission_turn_end_rules(
                state=state, decisions=decisions, runtime_modifier_registry=registry
            )
            is None
        )

    score_primary_player_boundary(
        state=state,
        record=record,
        scoring_player_id="player-b",
        end_of_battle=False,
        event_log=decisions.event_log,
        runtime_modifier_registry=registry,
    )
    saved = state.to_payload()
    state = GameState.from_payload(saved)
    assert state.to_payload() == saved
    assert score_display_of_might() == scored
    assert state.to_payload() == saved
    transactions = state.victory_point_ledger_for_player("player-b").transactions[initial:]
    secondary_award = [("display-of-might", 2)]
    assert [(tx.source_id, tx.amount) for tx in transactions] == (
        primary_awards + secondary_award if action_first else secondary_award + primary_awards
    )
    if action_first:
        forged = state.to_payload()
        forged["primary_scoring_state_evidence_records"] = []
        for ledger_payload in forged["victory_point_ledgers"]:
            ledger_payload["transactions"] = [
                tx for tx in ledger_payload["transactions"] if tx["source_kind"] != "primary"
            ]
            ledger_payload["victory_points"] = sum(
                tx["amount"] for tx in ledger_payload["transactions"]
            )
        retained_ledger = next(
            ledger
            for ledger in forged["victory_point_ledgers"]
            if ledger["player_id"] == "player-b"
        )
        (retained_tx,) = retained_ledger["transactions"]
        tx_id = f"victory-point:player-b:round-{retained_tx['battle_round']:02d}:000001"
        retained_tx["transaction_id"] = tx_id
        retained_card = next(
            card
            for card in forged["secondary_mission_card_states"]
            if card["player_id"] == "player-b"
            and card["secondary_mission_id"] == "display-of-might"
        )
        retained_card["scored_transaction_id"] = tx_id
        (row,) = forged["primary_scoring_boundary_lifecycles"]
        row["status"] = PrimaryScoringBoundaryStatus.ACTION_DEFERRED.value
        row["pending_action_ids"] = [pending.action_id]
        row["evidence_id"] = None
        row["scoring_commit_checkpoint_id"] = None
        row["scoring_commit_checkpoint_hash"] = None
        row["primary_transaction_ids"] = []
        _rehash_primary_lifecycle(row)
        with pytest.raises(
            GameLifecycleError, match="Secondary commit bound to these pending Actions"
        ):
            GameState.from_payload(forged)

    if action_id == "maintain-control":
        (marker,) = state.primary_mission_progress_state.markers
        assert marker.source_action_id == pending.action_id
        assert marker.objective_marker_id == objective_id
        (bonus,) = [
            tx for tx in transactions if tx.source_id == "primary-vital-link" and tx.amount == 1
        ]
        assert isinstance(bonus.metadata, dict)
        assert bonus.metadata["operation_marker_ids"] == [marker.marker_id]


def _rehash_primary_lifecycle(row: PrimaryScoringBoundaryLifecyclePayload) -> None:
    digest = canonical_payload_sha256(
        {key: value for key, value in row.items() if key not in {"lifecycle_id", "lifecycle_hash"}}
    )
    row["lifecycle_id"] = f"primary-scoring-boundary-lifecycle:{digest}"
    row["lifecycle_hash"] = digest


def _restorable_started_action(
    attacker_disposition: str, action_id: str
) -> tuple[GameState, DecisionController, MissionActionState, str]:
    state, decisions, action, objective_id = (
        action_fixtures.phase17n_started_primary_action_fixture(
            layout_id=f"{attacker_disposition}-vs-priority-assets-layout-1",
            attacker_force_disposition_id=attacker_disposition,
            defender_force_disposition_id="priority-assets",
            player_id="player-b",
            mission_action_id=action_id,
            current_phase=BattlePhase.FIGHT,
        )
    )
    mission = state.mission_setup
    assert mission is not None
    state.army_definitions = [
        replace(
            army,
            force_disposition_id=mission.primary_mission_assignment_for_player(
                army.player_id
            ).force_disposition_id,
        )
        for army in state.army_definitions
    ]
    return state, decisions, action, objective_id


@pytest.mark.parametrize(
    ("attacker_disposition", "action_id", "awards"),
    [
        pytest.param("take-and-hold", "secure-asset", [4], id="secure-asset"),
        pytest.param("purge-the-foe", "maintain-control", [2, 1], id="vital-link"),
    ],
)
def test_direct_phase_advance_requires_dependent_turn_end_action(
    attacker_disposition: str, action_id: str, awards: list[int]
) -> None:
    state, decisions, action, _ = _restorable_started_action(attacker_disposition, action_id)
    registry = RuntimeModifierRegistry.empty()
    initial = state.to_payload(), decisions.to_payload()
    assert GameState.from_payload(initial[0]).to_payload() == initial[0]
    with pytest.raises(GameLifecycleError, match="pending Primary Mission Action"):
        state.advance_to_next_battle_phase(
            decisions=decisions, event_log=decisions.event_log, runtime_modifier_registry=registry
        )
    assert (state.to_payload(), decisions.to_payload()) == initial
    record = state.prepare_current_turn_end_boundary(
        completed_phase=BattlePhase.FIGHT, runtime_modifier_registry=registry
    )
    (completed,) = resolve_primary_mission_actions_at_turn_end(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.FIGHT,
        turn_end_record=record,
        runtime_modifier_registry=registry,
    )
    assert completed.action_id == action.action_id
    assert completed.status is MissionActionStatus.COMPLETED
    assert (
        state.advance_to_next_battle_phase(
            decisions=decisions, event_log=decisions.event_log, runtime_modifier_registry=registry
        )
        is BattlePhase.FIGHT
    )
    assert state.active_player_id == "player-a"
    assert state.current_battle_phase is BattlePhase.COMMAND
    assert [
        tx.amount for tx in state.victory_point_ledger_for_player("player-b").transactions
    ] == awards
    saved = state.to_payload()
    assert GameState.from_payload(saved).to_payload() == saved


@pytest.mark.parametrize(
    ("battle_round", "last_player"),
    [
        pytest.param(2, False, id="earlier-first"),
        pytest.param(2, True, id="earlier-last"),
        pytest.param(5, False, id="final-first"),
        pytest.param(5, True, id="final-last"),
    ],
)
@pytest.mark.parametrize(
    ("attacker_disposition", "action_id", "end_award"),
    [
        pytest.param("take-and-hold", "secure-asset", ("player-a", 5), id="secure-asset"),
        pytest.param("purge-the-foe", "maintain-control", ("player-b", 10), id="vital-link"),
    ],
)
def test_secondary_and_primary_checkpoints_survive_full_lifecycle_reload(
    monkeypatch: pytest.MonkeyPatch,
    battle_round: int,
    last_player: bool,
    attacker_disposition: str,
    action_id: str,
    end_award: tuple[str, int],
) -> None:
    registry = RuntimeModifierRegistry.empty()
    setup = _round_checkpoint_lifecycle(
        monkeypatch, battle_round, last_player, attacker_disposition, action_id, registry
    )
    terminal = battle_round == 5 and last_player
    replay_schema = _checkpoint_replay_validator() if terminal else None
    original = setup.to_payload()
    if replay_schema is not None:
        _assert_checkpoint_replay_contract(setup, original, replay_schema)

    def resume(*, save_each_stage: bool) -> GameLifecycle:
        game = GameLifecycle.from_payload(deepcopy(original))
        assert game.to_payload() == original
        state = game.state
        assert state is not None
        scored = _score_checkpoint_secondary(game, registry)
        record = state.objective_control_records[-1]

        def check_stage(*, primary_committed: bool) -> None:
            nonlocal game
            state = game.state
            assert state is not None
            before = game.to_payload()
            assert _score_checkpoint_secondary(game, registry) == scored
            assert game.to_payload() == before
            assert not _checkpoint_end_awards(game)
            ordinary = next(
                row
                for row in state.primary_scoring_boundary_lifecycles
                if row.scoring_boundary_kind is PrimaryScoringBoundaryKind.ORDINARY
            )
            assert ordinary.status is (
                PrimaryScoringBoundaryStatus.RESOLVED
                if primary_committed
                else PrimaryScoringBoundaryStatus.ACTION_DEFERRED
            )
            final_rows = tuple(
                row
                for row in state.primary_scoring_boundary_lifecycles
                if row.scoring_boundary_kind is PrimaryScoringBoundaryKind.END_OF_BATTLE
            )
            assert bool(final_rows) is terminal
            assert all(
                row.status is PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED for row in final_rows
            )
            if terminal and not primary_committed:
                with pytest.raises(
                    GameLifecycleError, match="requires ordinary Primary settlement"
                ):
                    _score_checkpoint_primary(game, record, registry, end_of_battle=True)
                assert game.to_payload() == before
            if save_each_stage:
                if replay_schema is not None:
                    _assert_checkpoint_replay_contract(game, before, replay_schema)
                game = GameLifecycle.from_payload(deepcopy(before))
                assert game.to_payload() == before

        check_stage(primary_committed=False)
        _complete_checkpoint_action(game, record, registry)
        check_stage(primary_committed=False)
        _score_checkpoint_primary(game, record, registry, end_of_battle=False)
        check_stage(primary_committed=True)
        if terminal:
            if save_each_stage:
                incomplete = game.to_payload()
                incomplete["state"]["primary_scoring_boundary_lifecycles"] = [
                    row
                    for row in incomplete["state"]["primary_scoring_boundary_lifecycles"]
                    if row["scoring_boundary_kind"]
                    != PrimaryScoringBoundaryKind.END_OF_BATTLE.value
                ]
                with pytest.raises(GameLifecycleError, match="lifecycle registry is incomplete"):
                    GameLifecycle.from_payload(incomplete)
            _score_checkpoint_primary(game, record, registry, end_of_battle=True)
            assert _checkpoint_end_awards(game) == (end_award,)
            if save_each_stage:
                saved = game.to_payload()
                assert replay_schema is not None
                _assert_checkpoint_replay_contract(game, saved, replay_schema)
                game = GameLifecycle.from_payload(deepcopy(saved))
                assert game.to_payload() == saved
        return game

    restored = resume(save_each_stage=True)
    uninterrupted = resume(save_each_stage=False)
    assert restored.to_payload() == uninterrupted.to_payload()
    state = restored.state
    assert state is not None
    transactions = state.victory_point_ledger_for_player("player-b").transactions
    assert [
        (tx.source_id, tx.amount) for tx in transactions if tx.source_id == "display-of-might"
    ] == [("display-of-might", 2)]
    ordinary = tuple(
        tx
        for tx in transactions
        if tx.source_id.startswith("primary-") and tx.scoring_timing != "end_of_battle"
    )
    assert sorted(tx.amount for tx in ordinary) == (
        ([4, 4] if battle_round == 5 else [4])
        if action_id == "secure-asset"
        else ([1, 2, 4, 4] if battle_round == 5 else [1, 2])
    )

    if terminal:
        # The other direct route can already have ordinary Primary settled when Secondary commits.
        action_first = GameLifecycle.from_payload(deepcopy(original))
        first_state = action_first.state
        assert first_state is not None
        (action,) = first_state.mission_action_states
        record = action_fixtures.phase17n_action_turn_end_record(
            state=first_state,
            decisions=action_first.decision_controller,
            controlled_target_id=action.target_id,
            action=action,
        )
        _complete_checkpoint_action(action_first, record, registry)
        _score_checkpoint_secondary(action_first, registry)
        saved = action_first.to_payload()
        action_first = GameLifecycle.from_payload(deepcopy(saved))
        assert action_first.to_payload() == saved
        assert not _checkpoint_end_awards(action_first)
        _score_checkpoint_primary(action_first, record, registry, end_of_battle=True)
        assert _checkpoint_end_awards(action_first) == (end_award,)


@pytest.mark.parametrize(
    ("battle_round", "decline_action"),
    [(2, False), (5, False), (5, True)],
    ids=["earlier", "final", "final-declined"],
)
@pytest.mark.parametrize(
    ("attacker_disposition", "action_id", "end_award"),
    [
        pytest.param("take-and-hold", "secure-asset", ("player-a", 5), id="secure-asset"),
        pytest.param("purge-the-foe", "maintain-control", ("player-b", 10), id="vital-link"),
    ],
)
def test_secondary_preserves_native_coherency_wait_authority(
    monkeypatch: pytest.MonkeyPatch,
    attacker_disposition: str,
    action_id: str,
    end_award: tuple[str, int],
    battle_round: int,
    decline_action: bool,
) -> None:
    registry = RuntimeModifierRegistry.empty()
    setup = _round_checkpoint_lifecycle(
        monkeypatch,
        battle_round,
        True,
        attacker_disposition,
        action_id,
        registry,
        with_fight_casualty=True,
        decline_action=decline_action,
    )
    assert GameLifecycle.from_payload(setup.to_payload()).to_payload() == setup.to_payload()
    request = setup.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.decision_type == SELECT_COHERENCY_CASUALTY_DECISION_TYPE
    assert request.actor_id == "player-a"
    live_wait = setup.to_payload()
    replay_schema = _checkpoint_replay_validator()
    _assert_checkpoint_replay_contract(setup, live_wait, replay_schema)
    final_round = battle_round == 5

    def run(*, reload_each_stage: bool) -> GameLifecycle:
        game = GameLifecycle.from_payload(deepcopy(live_wait))
        state = game.state
        assert state is not None
        assert game.to_payload() == live_wait
        assert game.pending_decision_request() == request
        record = next(
            row
            for row in state.objective_control_records
            if row.timing is ObjectiveControlTiming.TURN_END
        )

        def refuse_early_battle_end() -> None:
            if final_round:
                before = game.to_payload()
                with pytest.raises(
                    GameLifecycleError, match="requires ordinary Primary settlement"
                ):
                    _score_checkpoint_primary(game, record, registry, end_of_battle=True)
                assert game.to_payload() == before
                assert not _checkpoint_end_awards(game)

        def require_no_mission_mutation(reason: str) -> None:
            _assert_turn_end_calls_blocked(game, record, registry, reason)
            refuse_early_battle_end()

        def checkpoint() -> None:
            nonlocal game, state
            if reload_each_stage:
                saved = game.to_payload()
                if final_round:
                    _assert_checkpoint_replay_contract(game, saved, replay_schema)
                game = GameLifecycle.from_payload(deepcopy(saved))
                assert game.to_payload() == saved
                state = game.state
                assert state is not None

        def apply_choice(wanted: DecisionRequest, option_id: str) -> None:
            assert state is not None
            decisions = game.decision_controller
            decision = decisions.submit_result(
                DecisionResult.for_request(
                    result_id=f"coherency-{option_id}",
                    request=wanted,
                    selected_option_id=option_id,
                )
            )
            require_no_mission_mutation("pending coherency casualty to apply")
            apply_coherency_result(state=state, decisions=decisions, record=decision)
            assert not decisions.queue.pending_requests

        require_no_mission_mutation("pending boundary decision to resolve")
        apply_choice(request, request.options[0].option_id)
        next_request = next_coherency_request(state=state)
        assert next_request is not None
        assert next_request != request
        require_no_mission_mutation("coherency cleanup to finish")
        checkpoint()
        continued = game.advance_until_decision_or_terminal().decision_request
        assert continued == next_request
        require_no_mission_mutation("pending boundary decision to resolve")
        checkpoint()
        assert state is not None
        last_model = state.army_definitions[0].units[0].own_model_ids()[-1]
        apply_choice(next_request, last_model)
        assert next_coherency_request(state=state) is None
        assert bool(state.mission_action_states) is not decline_action
        checkpoint()
        if decline_action and reload_each_stage:
            settled = game.to_payload()
            advanced_payloads: list[GameLifecyclePayload] = []
            exported: list[ReplayArtifactPayload] = []
            for implicit in (False, True):
                branch = GameLifecycle.from_payload(deepcopy(settled))
                branch_state = branch.state
                assert branch_state is not None
                controller = branch.decision_controller
                assert (
                    branch_state.advance_to_next_battle_phase(
                        decisions=controller,
                        runtime_modifier_registry=registry,
                        event_log=None if implicit else controller.event_log,
                    )
                    is BattlePhase.FIGHT
                )
                advanced = branch.to_payload()
                assert GameLifecycle.from_payload(deepcopy(advanced)).to_payload() == advanced
                advanced_payloads.append(advanced)
                artifact = ReplayArtifact.capture(
                    artifact_id="settled-coherency-journal",
                    initial_lifecycle_payload=advanced,
                    final_lifecycle=branch,
                ).to_payload()
                replay_schema.validate(artifact)
                assert (
                    ReplayRunner.from_payload(artifact).run().status is ReplayRunStatus.REPRODUCED
                )
                exported.append(artifact)
            assert advanced_payloads[0] == advanced_payloads[1]
            assert exported[0] == exported[1]
        secondary = _score_checkpoint_secondary(game, registry)
        expected_status = (
            PrimaryScoringBoundaryStatus.RESOLVED
            if decline_action
            else PrimaryScoringBoundaryStatus.ACTION_DEFERRED
        )
        expected_statuses = {expected_status}
        if final_round:
            expected_statuses.add(PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED)
        assert {
            row.status for row in state.primary_scoring_boundary_lifecycles
        } == expected_statuses
        assert all(
            row.pending_decision_request_id is None
            for row in state.primary_scoring_boundary_lifecycles
        )
        checkpoint()
        if not decline_action:
            _complete_checkpoint_action(game, record, registry)
            refuse_early_battle_end()
            checkpoint()
        _score_checkpoint_primary(game, record, registry, end_of_battle=False)
        assert not _checkpoint_end_awards(game)
        checkpoint()
        if final_round:
            _score_checkpoint_primary(game, record, registry, end_of_battle=True)
            assert _checkpoint_end_awards(game) == (end_award,)
            checkpoint()
        before_retry = game.to_payload()
        assert _score_checkpoint_secondary(game, registry) == secondary
        assert game.to_payload() == before_retry
        return game

    resumed = run(reload_each_stage=True)
    uninterrupted = run(reload_each_stage=False)
    assert resumed.to_payload() == uninterrupted.to_payload()
    assert resumed.state is not None
    ledger = resumed.state.victory_point_ledger_for_player("player-b")
    assert [tx.amount for tx in ledger.transactions if tx.source_id == "display-of-might"] == [2]
    if final_round and action_id == "maintain-control":
        state = resumed.state
        assert state.mission_setup is not None
        policies = mission_scoring_policies_from_setup(state.mission_setup)
        policy = policies.policy_for_player("player-b")
        assert policy.primary_max_vp_per_turn == 15
        buckets = validate_victory_point_ledger_policy(
            policy=policy,
            ledger=ledger,
            objective_control_records=state.objective_control_records,
            primary_scoring_state_evidence_records=state.primary_scoring_state_evidence_records,
            turn_order=state.turn_order,
        )
        primary = tuple(tx for tx in ledger.transactions if tx.source_id == "primary-vital-link")
        (final,) = tuple(tx for tx in primary if tx.scoring_timing == "end_of_battle")
        ordinary = tuple(tx for tx in primary if tx.scoring_timing == "turn_end")
        assert all(tx.battle_round == 5 for tx in ordinary)
        assert sum(tx.amount for tx in ordinary) == (10 if decline_action else 11)
        assert {tx.transaction_id for tx in ordinary} == (
            {tx.transaction_id for tx in primary} - buckets.end_of_battle_transaction_ids
        )
        assert buckets.end_of_battle_transaction_ids == {final.transaction_id}
        assert final.amount == 10
        assert isinstance(final.metadata, dict)
        assert final.metadata["scoring_rule_id"] == "vital-link-opponent-home-end-battle"


def _assert_turn_end_calls_blocked(
    game: GameLifecycle,
    record: ObjectiveControlRecord,
    registry: RuntimeModifierRegistry,
    reason: str,
) -> None:
    state = game.state
    assert state is not None
    saved = game.to_payload()
    operations = (
        partial(_score_checkpoint_secondary, game, registry),
        partial(_complete_checkpoint_action, game, record, registry),
        partial(_score_checkpoint_primary, game, record, registry, end_of_battle=False),
        partial(
            request_mission_turn_end_rules,
            state=state,
            decisions=game.decision_controller,
            runtime_modifier_registry=registry,
        ),
        partial(state.advance_to_next_battle_phase, decisions=game.decision_controller),
    )
    for operation in operations:
        with pytest.raises(GameLifecycleError, match=reason):
            operation()
        assert game.to_payload() == saved


@pytest.mark.parametrize(
    ("attacker_disposition", "action_id"),
    [("take-and-hold", "secure-asset"), ("purge-the-foe", "maintain-control")],
    ids=["secure-asset", "vital-link"],
)
def test_fixed_secondary_keeps_native_menu_ownership(
    monkeypatch: pytest.MonkeyPatch, attacker_disposition: str, action_id: str
) -> None:
    registry = RuntimeModifierRegistry.empty()
    game = _round_checkpoint_lifecycle(
        monkeypatch, 4, True, attacker_disposition, action_id, registry, fixed_engage=True
    )
    request = game.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.decision_type == "resolve_sequencing_order"
    assert any("primary-action:" in item.option_id for item in request.options)
    assert any("engage-on-all-fronts" in item.option_id for item in request.options)
    saved = game.to_payload()
    assert GameLifecycle.from_payload(deepcopy(saved)).to_payload() == saved

    def reject_direct_calls(lifecycle: GameLifecycle, *, action_started: bool) -> None:
        state = lifecycle.state
        assert state is not None
        record = mission_turn_end_record(state)
        controller = lifecycle.decision_controller
        journal = controller.event_log
        snapshot = lifecycle.to_payload()
        card = next(
            card
            for card in state.secondary_mission_card_states
            if card.player_id == "player-b" and card.secondary_mission_id == "engage-on-all-fronts"
        )
        operations: list[Callable[[], object]] = [
            partial(
                state.score_secondary_mission_from_state,
                player_id="player-b",
                secondary_mission_id="engage-on-all-fronts",
                mode=SecondaryMissionCardMode.FIXED,
                phase=BattlePhase.FIGHT,
                event_log=journal,
                runtime_modifier_registry=registry,
            ),
            partial(
                score_or_record_secondary_card,
                state=state,
                record=record,
                card=card,
                event_log=journal,
            ),
            partial(
                score_selected_secondary_mission_at_boundary,
                state=state,
                record=record,
                card_state=card,
                event_log=journal,
            ),
            partial(
                score_primary_player_boundary,
                state=state,
                record=record,
                scoring_player_id="player-b",
                end_of_battle=False,
                event_log=journal,
            ),
            partial(_score_checkpoint_primary, lifecycle, record, registry, end_of_battle=False),
            partial(
                score_turn_end_mission_scoring_boundary,
                state=state,
                record=record,
                end_of_battle=False,
                event_log=journal,
            ),
            partial(state.advance_to_next_battle_phase, decisions=controller),
            partial(state.advance_to_next_battle_phase, decisions=controller, event_log=journal),
        ]
        if action_started:
            operations.extend(
                (
                    partial(_complete_checkpoint_action, lifecycle, record, registry),
                    partial(
                        resolve_primary_mission_action_at_turn_end,
                        state=state,
                        decisions=controller,
                        action_id=state.mission_action_states[0].action_id,
                        completed_phase=BattlePhase.FIGHT,
                        turn_end_record=record,
                        runtime_modifier_registry=registry,
                    ),
                )
            )
        for operation in operations:
            with pytest.raises(GameLifecycleError, match="owned by its active mission sequence"):
                operation()
            assert lifecycle.to_payload() == snapshot
        with pytest.raises(GameLifecycleError, match="requires its active mission sequence"):
            score_primary_player_boundary(
                state=state,
                record=record,
                scoring_player_id="player-b",
                end_of_battle=False,
            )
        assert lifecycle.to_payload() == snapshot
        disjoint = next(
            card
            for card in state.secondary_mission_card_states
            if card.player_id == "player-b" and card.secondary_mission_id == "assassination"
        )
        score_or_record_secondary_card(state=state, record=record, card=disjoint, event_log=journal)
        assert lifecycle.to_payload() == snapshot
        assert GameLifecycle.from_payload(deepcopy(snapshot)).to_payload() == snapshot

    after_action_menu: GameLifecyclePayload | None = None

    def run(order: tuple[str, ...], *, reload_each_stage: bool) -> GameLifecycle:
        nonlocal after_action_menu
        branch = GameLifecycle.from_payload(deepcopy(saved))
        for index, candidate in enumerate(order):
            current = branch.pending_decision_request()
            assert current is not None
            assert current.decision_type == "resolve_sequencing_order"
            selected = next(option for option in current.options if candidate in option.option_id)
            branch.submit_decision(
                DecisionResult.for_request(
                    result_id=f"round-four-native-mission-{index}",
                    request=current,
                    selected_option_id=selected.option_id,
                )
            )
            if candidate == "primary-action:" and reload_each_stage:
                checkpoint = branch.to_payload()
                if after_action_menu is None:
                    reject_direct_calls(branch, action_started=False)
                    after_action_menu = checkpoint
                else:
                    assert checkpoint == after_action_menu
            if reload_each_stage:
                checkpoint = branch.to_payload()
                branch = GameLifecycle.from_payload(deepcopy(checkpoint))
                assert branch.to_payload() == checkpoint
        return branch

    reject_direct_calls(GameLifecycle.from_payload(deepcopy(saved)), action_started=True)
    native_outcomes: set[tuple[tuple[str, int], ...]] = set()
    for order in (
        ("engage-on-all-fronts",),
        ("primary-action:", "primary-scoring:"),
        ("primary-action:", "engage-on-all-fronts"),
    ):
        uninterrupted = run(order, reload_each_stage=False)
        resumed = run(order, reload_each_stage=True)
        assert resumed.to_payload() == uninterrupted.to_payload()
        state = resumed.state
        assert state is not None
        assert state.active_player_id == "player-a"
        assert state.mission_action_states[0].status is MissionActionStatus.COMPLETED
        awards = state.victory_point_ledger_for_player("player-b").transactions
        assert [tx.amount for tx in awards if tx.source_id == "engage-on-all-fronts"] == [2]
        native_outcomes.add(tuple(sorted((tx.source_id, tx.amount) for tx in awards)))
        replay = ReplayArtifact.capture(
            artifact_id="round-four-native-menu",
            initial_lifecycle_payload=saved,
            final_lifecycle=resumed,
        ).to_payload()
        _checkpoint_replay_validator().validate(replay)
        replay_result = ReplayRunner.from_payload(replay).run()
        assert replay_result.status is ReplayRunStatus.REPRODUCED, replay_result
    assert len(native_outcomes) == 1


def _round_checkpoint_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
    battle_round: int,
    last_player: bool,
    attacker_disposition: str,
    action_id: str,
    registry: RuntimeModifierRegistry,
    *,
    with_fight_casualty: bool = False,
    decline_action: bool = False,
    fixed_engage: bool = False,
) -> GameLifecycle:
    player_b_units: tuple[UnitMusterSelection, ...] = (
        default_unit_selection("intercessor-unit-3"),
        default_unit_selection("intercessor-unit-4"),
    )
    if fixed_engage:
        player_b_units += (
            default_unit_selection("intercessor-unit-5"),
            default_unit_selection("intercessor-unit-6"),
        )
    with monkeypatch.context() as fixture:
        fixture.setattr(
            action_fixtures,
            "battle_state",
            partial(battle_state, player_b_secondary=SecondaryMissionMode.TACTICAL),
        )
        mission = action_fixtures.phase17n_event_setup(
            layout_id=f"{attacker_disposition}-vs-priority-assets-layout-1",
            attacker_force_disposition_id=attacker_disposition,
            defender_force_disposition_id="priority-assets",
        )
        state = action_fixtures.phase17n_state_with_setup(
            setup=mission,
            active_player_id="player-b",
            phase=BattlePhase.SHOOTING,
            battle_round=battle_round,
            player_b_units=player_b_units,
        )
    if not last_player:
        state.turn_order = ("player-b", "player-a")
        cursor = state.prebattle_alternation_cursor
        assert cursor is not None
        assert cursor.resolved_action_count == 0
        state.prebattle_alternation_cursor = replace(cursor, ordered_player_ids=state.turn_order)
    board = state.battlefield_state
    assert board is not None
    central = next(
        marker
        for marker in mission.objective_markers
        if marker.objective_role is ObjectiveMarkerRole.CENTRAL
    )
    a_home = next(
        marker
        for marker in mission.objective_markers
        if marker.objective_role is ObjectiveMarkerRole.ATTACKER_HOME
    )
    b_home = next(
        marker
        for marker in mission.objective_markers
        if marker.objective_role is ObjectiveMarkerRole.DEFENDER_HOME
    )
    army_a, army_b = state.army_definitions
    positions: tuple[ObjectiveMarkerDefinition, ...] = (b_home, central, a_home)
    if fixed_engage:
        width, depth = board.battlefield_width_inches, board.battlefield_depth_inches
        positions = (
            b_home,
            central,
            *(
                replace(central, x_inches=width * x, y_inches=depth * y)
                for x, y in ((0.2, 0.2), (0.8, 0.2), (0.2, 0.8))
            ),
        )
    for unit, marker in zip((army_a.units[0], *army_b.units), positions, strict=True):
        offsets = ((0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (0.0, 1.0), (1.0, 1.0))
        if with_fight_casualty and unit == army_a.units[0]:
            offsets = ((-4.0, 0.0), (-2.0, 0.0), (0.0, 0.0), (2.0, 0.0), (4.0, 0.0))
        board = board.with_unit_placement(
            with_model_offsets(
                board.unit_placement_by_id(unit.unit_instance_id), marker, offsets=offsets
            )
        )
    state.battlefield_state = board
    if fixed_engage:
        state.secondary_mission_choices = [
            choice for choice in state.secondary_mission_choices if choice.player_id != "player-b"
        ]
        state.record_secondary_mission_choice(
            SecondaryMissionChoice(
                player_id="player-b",
                mode=SecondaryMissionMode.FIXED,
                fixed_mission_ids=("assassination", "engage-on-all-fronts"),
            )
        )
    else:
        state.record_secondary_mission_card_state(
            SecondaryMissionCardState.active_tactical(
                player_id="player-b",
                secondary_mission_id="display-of-might",
                battle_round=battle_round,
                source_result_id="final-scoring-display-of-might-fixture",
            )
        )
    decisions = DecisionController()
    if with_fight_casualty:
        record_current_battlefield_placements_for_fixture(state, decisions=decisions)
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    game = GameLifecycle(state=state, decision_controller=decisions)
    if decline_action:
        state.replace_shooting_phase_state(
            ShootingPhaseState(battle_round=battle_round, active_player_id="player-b")
        )
        status = request_mission_action_opportunity(
            state=state,
            decisions=decisions,
            player_id="player-b",
            runtime_modifier_registry=registry,
        )
        assert status is not None
    else:
        status = request_mission_action_start(
            state=state,
            decisions=decisions,
            player_id="player-b",
            mission_action_id=action_id,
            runtime_modifier_registry=registry,
        )
    request = status.decision_request
    assert request is not None
    option = next(
        option
        for option in request.options
        if (
            option.option_id == DECLINE_MISSION_ACTION_START_OPTION_ID
            if decline_action
            else isinstance(option.payload, dict)
            and option.payload.get("unit_instance_id") == army_b.units[0].unit_instance_id
            and option.payload.get("target_id") == central.objective_marker_id
        )
    )
    result = DecisionResult.for_request(
        result_id="checkpoint-action-choice", request=request, selected_option_id=option.option_id
    )
    if decline_action:
        accepted = decisions.submit_result(result)
        apply_mission_decision(
            state=state,
            request=accepted.request,
            result=result,
            decisions=decisions,
            runtime_modifier_registry=registry,
        )
        assert state.shooting_phase_state is not None
        assert state.shooting_phase_state.mission_action_opportunity_declined
        assert not state.mission_action_states
        state.replace_shooting_phase_state(None)
    else:
        game.submit_decision(result)
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    if with_fight_casualty:
        enemy = army_a.units[0]
        destroy_models_with_recorded_mortal_wounds(
            state=state,
            decisions=decisions,
            unit_instance_id=enemy.unit_instance_id,
            model_instance_ids=(enemy.own_model_ids()[3],),
            application_id="final-turn-coherency-bridge",
            destroying_player_id="player-b",
        )
    if with_fight_casualty or fixed_engage:
        seed_completed_fight_phase(state)
    if (battle_round == 5 and last_player) or with_fight_casualty or fixed_engage:
        config = phase11c_config(game_id=state.game_id, player_b_units=player_b_units)
        requests = tuple(
            replace(
                request,
                force_disposition_id=mission.primary_mission_assignment_for_player(
                    request.player_id
                ).force_disposition_id,
            )
            for request in config.army_muster_requests
        )
        (detachment,) = config.army_catalog.detachments
        detachment = replace(
            detachment,
            force_disposition_ids=(*detachment.force_disposition_ids, "priority-assets"),
        )
        game._config = replace(  # pyright: ignore[reportPrivateUsage]
            config,
            army_catalog=replace(config.army_catalog, detachments=(detachment,)),
            army_muster_requests=requests,
            mission_setup=mission,
        )
        return GameLifecycle.from_payload(game.to_payload())
    return game


class _CheckpointSchemaValidator(Protocol):
    def validate(self, instance: object) -> None: ...


def _checkpoint_replay_validator() -> _CheckpointSchemaValidator:
    directory = Path(__file__).resolve().parents[3] / "contracts" / "schemas"
    registry = EMPTY_REGISTRY
    for path in sorted(directory.glob("*.schema.json")):
        schema = cast(dict[str, object], json.loads(path.read_bytes()))
        schema_id = schema["$id"]
        assert isinstance(schema_id, str)
        registry = registry.with_resource(
            schema_id,
            Resource.from_contents(schema, default_specification=DRAFT202012),
        )
    replay_schema = cast(
        Schema, json.loads((directory / "replay-metadata.schema.json").read_bytes())
    )
    return cast(_CheckpointSchemaValidator, Draft202012Validator(replay_schema, registry=registry))


def _assert_checkpoint_replay_contract(
    game: GameLifecycle, saved: GameLifecyclePayload, validator: _CheckpointSchemaValidator
) -> None:
    artifact = ReplayArtifact.capture(
        artifact_id="final-primary-checkpoint",
        initial_lifecycle_payload=saved,
        final_lifecycle=game,
    ).to_payload()
    validator.validate(artifact)
    assert ReplayArtifact.from_payload(artifact).to_payload() == artifact

    rows = artifact["initial_lifecycle"]["state"]["primary_scoring_boundary_lifecycles"]
    for index, row in enumerate(rows):
        status = row["status"]
        if status not in {"action_deferred", "battle_end_deferred"}:
            continue
        tampered = deepcopy(artifact)
        altered = tampered["initial_lifecycle"]["state"]["primary_scoring_boundary_lifecycles"][
            index
        ]
        altered["scoring_commit_checkpoint_id"] = "invented-checkpoint"
        with pytest.raises(ValidationError):
            validator.validate(tampered)
        altered["scoring_commit_checkpoint_id"] = None
        if status == "action_deferred":
            altered["pending_action_ids"] = []
        else:
            altered["pending_action_ids"] = ["invented-action"]
        with pytest.raises(ValidationError):
            validator.validate(tampered)
        if status == "action_deferred":
            altered["pending_action_ids"] = ["another-checkpoint-action"]
        else:
            del altered["pending_action_ids"]
            altered["scoring_player_id"] = "some-other-player"
        _rehash_primary_lifecycle(altered)
        validator.validate(tampered)
        with pytest.raises(ReplayArtifactError, match="lifecycle payload is invalid"):
            ReplayArtifact.from_payload(tampered)


def _score_checkpoint_secondary(
    game: GameLifecycle, registry: RuntimeModifierRegistry
) -> SecondaryMissionCardState:
    state = game.state
    assert state is not None
    return state.score_secondary_mission_from_state(
        player_id="player-b",
        secondary_mission_id="display-of-might",
        mode=SecondaryMissionCardMode.TACTICAL,
        phase=BattlePhase.FIGHT,
        event_log=game.decision_controller.event_log,
        runtime_modifier_registry=registry,
    )


def _complete_checkpoint_action(
    game: GameLifecycle, record: ObjectiveControlRecord, registry: RuntimeModifierRegistry
) -> None:
    state = game.state
    assert state is not None
    (completed,) = resolve_primary_mission_actions_at_turn_end(
        state=state,
        decisions=game.decision_controller,
        completed_phase=BattlePhase.FIGHT,
        turn_end_record=record,
        runtime_modifier_registry=registry,
    )
    assert completed.status is MissionActionStatus.COMPLETED


def _score_checkpoint_primary(
    game: GameLifecycle,
    record: ObjectiveControlRecord,
    registry: RuntimeModifierRegistry,
    *,
    end_of_battle: bool,
) -> None:
    state = game.state
    assert state is not None
    score_primary_objective_control_boundary(
        state=state,
        record=record,
        end_of_battle=end_of_battle,
        event_log=game.decision_controller.event_log,
        runtime_modifier_registry=registry,
    )


def _checkpoint_end_awards(game: GameLifecycle) -> tuple[tuple[str, int], ...]:
    state = game.state
    assert state is not None
    return tuple(
        (ledger.player_id, transaction.amount)
        for ledger in state.victory_point_ledgers
        for transaction in ledger.transactions
        if transaction.scoring_timing == "end_of_battle"
    )


def test_declined_maintain_control_preserves_vital_link_objective_score() -> None:
    state, decisions, _, _ = action_fixtures.phase17n_accepted_action_opportunity_decline_fixture()
    state.shooting_phase_state = None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    registry = RuntimeModifierRegistry.empty()
    state.prepare_current_turn_end_boundary(
        completed_phase=BattlePhase.FIGHT, runtime_modifier_registry=registry
    )
    for _ in range(2):
        assert (
            request_mission_turn_end_rules(
                state=state, decisions=decisions, runtime_modifier_registry=registry
            )
            is None
        )
    assert not state.mission_action_states
    assert not state.primary_mission_progress_state.markers
    (control,) = state.victory_point_ledger_for_player("player-b").transactions
    assert control.amount == 2
    assert isinstance(control.metadata, dict)
    assert control.metadata["scoring_rule_id"] == "vital-link-central-objective-turn-end"


@pytest.mark.parametrize("interrupted", [False, True])
def test_turn_end_settles_zero_after_unsuccessful_secure_asset(interrupted: bool) -> None:
    state, decisions, action, objective_id = (
        action_fixtures.phase17n_started_primary_action_fixture(
            layout_id="take-and-hold-vs-priority-assets-layout-1",
            attacker_force_disposition_id="take-and-hold",
            defender_force_disposition_id="priority-assets",
            player_id="player-b",
            mission_action_id="secure-asset",
            current_phase=BattlePhase.FIGHT,
        )
    )
    registry = RuntimeModifierRegistry.empty()
    assert state.mission_setup is not None
    assert state.battlefield_state is not None
    if interrupted:
        (cancelled,) = interrupt_mission_actions_for_battle_shock(
            state=state,
            decisions=decisions,
            shocked_unit_ids=(action.unit_instance_id,),
            source_result_id="secure-asset-interruption-test",
        )
        assert cancelled.status is MissionActionStatus.INTERRUPTED
    else:
        objective = next(
            marker
            for marker in state.mission_setup.objective_markers
            if marker.objective_marker_id == objective_id
        )
        enemy = next(
            unit
            for army in state.army_definitions
            if army.player_id == "player-a"
            for unit in army.units
        )
        placement = state.battlefield_state.unit_placement_by_id(enemy.unit_instance_id)
        state.battlefield_state = state.battlefield_state.with_unit_placement(
            with_model_offsets(
                placement,
                objective,
                offsets=((-1.5, 0.0), (-2.95, 0.0), (-1.5, -1.45), (-2.95, -1.45), (-0.05, -1.45)),
            )
        )
    record = state.prepare_current_turn_end_boundary(
        completed_phase=BattlePhase.FIGHT, runtime_modifier_registry=registry
    )
    assert (
        request_mission_turn_end_rules(
            state=state, decisions=decisions, runtime_modifier_registry=registry
        )
        is None
    )
    (finished,) = state.mission_action_states
    assert finished.status is MissionActionStatus.INTERRUPTED
    assert any(
        event.event_type
        == ("mission_action_interrupted" if interrupted else "mission_action_completion_failed")
        for event in decisions.event_log.records
    )
    assert any(
        evidence.scoring_player_id == "player-b"
        and evidence.objective_control_record_id == record.record_id
        for evidence in state.primary_scoring_state_evidence_records
    )
    assert not state.victory_point_ledger_for_player("player-b").transactions
