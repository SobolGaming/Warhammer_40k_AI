"""Measure the December formation span across physical leader and bodyguard bases."""

from collections.abc import Callable
from math import isclose
from typing import cast

import pytest

from tests.deployment_submission_helpers import deployment_proposal_for_request
from tests.factions.emperors_children.december_muster import muster_config
from tests.factions.world_eaters.vehicle_zerkers import config_for_vehicles
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.attached_unit_reconciliation import (
    validate_attached_rules_unit_identity_after_destruction,
)
from warhammer40k_core.engine.damage_allocation import (
    AttackAllocationConstraint,
    DamageKind,
    allocation_context_for_unit,
    apply_damage_to_model,
)
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementRequest,
    DeploymentPlacementViolationCode,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(
    ("factory", "leader", "guard", "count"),
    [
        pytest.param(
            config_for_vehicles, "kharn-the-betrayer", "khorne-berzerkers-1", 10, id="kharn"
        ),
        pytest.param(muster_config, "lord-exultant-2", "infractors-2", 5, id="lord-exultant"),
    ],
)
def test_attached_span_rejects_only_the_overextended_endpoints(
    factory: Callable[[], GameConfig], leader: str, guard: str, count: int
) -> None:
    config = factory()
    session = LocalGameSession()
    session.start(config)
    for i in range(2):
        assert begin(session).decision_type == "select_secondary_missions"
        choose(session, "fixed:assassination:bring_it_down", result_id=f"fixed-{i}")
    for i in range(2):
        assert begin(session).decision_type == "select_reserve_declaration"
        choose(session, "complete_reserve_declarations", result_id=f"deploy-{i}")
    actor = config.army_muster_requests[1]
    root = f"attached-unit:{actor.army_id}:{guard}"
    assert begin(session).actor_id == actor.player_id
    choose(session, "deploy:" + root, result_id="formation")
    request = begin(session)
    ctx = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
    assert ctx.unit_instance_id == root
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert begin(session) == request
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(actor.player_id)
    assert army is not None
    (officer,) = army.source_unit_by_id(f"{actor.army_id}:{leader}").own_models
    guards = army.source_unit_by_id(f"{actor.army_id}:{guard}").own_models
    assert len(guards) == count
    assert isclose(officer.base_size.diameter_mm or 0, 40)
    assert all(isclose(m.base_size.diameter_mm or 0, 32) for m in guards)
    ids = [m.model_instance_id for m in guards]
    lead = officer.model_instance_id
    assert set(ctx.model_instance_ids) == {lead, *ids}
    # Keep every bodyguard fixed. The second rank sits inside the two endpoints.
    poses = {
        mid: Pose.at(41 - 2.08 * (i % 5) - 0.9 * (i // 5), 1.35 + 1.5 * (i // 5))
        for i, mid in enumerate(ids)
    }

    def pose_for(span: float) -> Callable[[int, str, str], Pose]:
        end = Pose.at(41 - span - (20 + 16) / 25.4, 1.35)
        return lambda i, actor, mid: end if mid == lead else poses[mid]

    # Each rank has a pair and a trio. The nearest cross-group rims are
    # 3.7 - 32/25.4 inches apart, but even the farthest rims are within nine.
    columns = (41.0, 39.5, 35.8, 34.3, 32.8)
    separated = {mid: Pose.at(columns[i % 5], 1.35 + 1.5 * (i // 5)) for i, mid in enumerate(ids)}
    separated[lead] = Pose.at(31.3, 1.35)
    detached = {mid for i, mid in enumerate(ids) if i % 5 < 2}

    def disconnected(i: int, actor: str, mid: str) -> Pose:
        return separated[mid]

    for label, placement, violation, offenders in (
        ("disconnected", disconnected, "unit_coherency_not_single_group", detached),
        ("overextended", pose_for(9.001), "unit_span_exceeded", {lead, ids[0]}),
        ("connected", pose_for(8.999), "", set[str]()),
    ):
        proposal = deployment_proposal_for_request(
            session.lifecycle, request=request, pose_factory=placement
        )
        result = resolve_deployment_placement(
            state=state,
            ruleset_descriptor=config.ruleset_descriptor,
            request=ctx,
            proposal=proposal,
        )
        if violation:
            assert {v.violation_code for v in result.violations} == {
                DeploymentPlacementViolationCode.UNIT_COHERENCY_BROKEN
            }, result.violations
            assert {v.violation_code for v in result.coherency_result.violations} == {violation}
            assert set(result.coherency_result.offending_model_instance_ids) == offenders
        else:
            assert result.is_valid, result.violations
        status = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=f"span-{label}",
            payload=cast(JsonValue, proposal.to_payload()),
        )
        if violation:
            assert status.status_kind == LifecycleStatusKind.INVALID
            assert session.to_persistence_payload() == saved
            assert begin(session) == request
        else:
            assert status.status_kind != LifecycleStatusKind.INVALID
    checkpoint = session.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    restored = LocalGameSession.from_persistence_payload(checkpoint).lifecycle.state
    assert restored is not None
    restored_army = restored.army_definition_for_player(actor.player_id)
    assert restored_army is not None
    assert restored_army.attached_units == army.attached_units
    assert restored_army.enhancement_assignments == army.enhancement_assignments
    assert restored_army.source_unit_by_id(f"{actor.army_id}:{leader}").own_models == (officer,)
    assert restored_army.source_unit_by_id(f"{actor.army_id}:{guard}").own_models == guards
    board = restored.battlefield_state
    assert board is not None
    assert set(board.placed_model_ids()) == {lead, *ids}
    expected = {**poses, lead: Pose.at(41 - 8.999 - 36 / 25.4, 1.35)}
    for mid, pose in expected.items():
        assert board.model_placement_by_id(mid).pose == pose
    replay = ReplayRunner(
        ReplayArtifact.from_payload(cast(ReplayArtifactPayload, checkpoint["replay_artifact"]))
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 6
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]

    # Exercise damage on a detached copy of the deployment checkpoint. The
    # six-decision replay above contains only native deployment decisions.
    _check_bodyguard_loss(restored, root, lead, tuple(ids))


def _check_bodyguard_loss(state: GameState, root: str, lead: str, guards: tuple[str, ...]) -> None:
    state = GameState.from_payload(state.to_payload())
    before = state.to_payload()
    with pytest.raises(GameLifecycleError, match="allocation selection is not legal"):
        allocation_context_for_unit(
            state=state,
            target_unit_instance_id=root,
            attacker_constraint=AttackAllocationConstraint(attacker_selected_model_id=lead),
        ).legal_model_ids()
    assert state.to_payload() == before
    for index, mid in enumerate(guards):
        context = allocation_context_for_unit(state=state, target_unit_instance_id=root)
        assert set(context.legal_model_ids()) == set(guards[index:])
        hit = apply_damage_to_model(
            state=state,
            target_unit_instance_id=root,
            model_instance_id=mid,
            damage=1,
            damage_kind=DamageKind.NORMAL,
        )
        if not hit.destroyed:
            assert allocation_context_for_unit(
                state=state, target_unit_instance_id=root
            ).legal_model_ids() == (mid,)
            apply_damage_to_model(
                state=state,
                target_unit_instance_id=root,
                model_instance_id=mid,
                damage=hit.final_wounds_remaining,
                damage_kind=DamageKind.NORMAL,
            )
    restored = GameState.from_payload(state.to_payload())
    validate_attached_rules_unit_identity_after_destruction(
        state=restored, rules_unit_instance_id=root
    )
    assert restored.starting_strength_record_for_unit(root).starting_model_count == len(guards) + 1
    assert allocation_context_for_unit(
        state=restored, target_unit_instance_id=root
    ).legal_model_ids() == (lead,)
    board = restored.battlefield_state
    assert board is not None
    assert set(board.placed_model_ids()) == {lead}
