"""Actual mission discovery and commit at the turn boundary, with full source layout."""

from dataclasses import replace
from functools import partial

import pytest

from tests import phase17n_primary_mission_helpers as action_fixtures
from tests.phase11c_command_phase_helpers import battle_state, with_model_offsets
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section07_fixtures import boundary_state
from warhammer40k_core.core.descriptor_hash import canonical_payload_sha256
from warhammer40k_core.core.missions import ObjectiveMarkerRole
from warhammer40k_core.engine.actions import MissionActionState, MissionActionStatus
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.game_state import GameState, SecondaryMissionMode
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_turn_end_sequencing import (
    mission_turn_end_candidates,
    request_mission_turn_end_rules,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.primary_mission_action_interruptions import (
    interrupt_mission_actions_for_battle_shock,
)
from warhammer40k_core.engine.primary_mission_action_resolution import (
    resolve_primary_mission_actions_at_turn_end,
)
from warhammer40k_core.engine.primary_scoring_boundary import score_primary_player_boundary
from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
    PrimaryScoringBoundaryLifecyclePayload,
    PrimaryScoringBoundaryStatus,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.scoring import SecondaryMissionCardMode, SecondaryMissionCardState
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
