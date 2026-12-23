"""An issued shooting offer authorizes only the acting player's current request."""

import json

import pytest

from tests.phase13b_shooting_declaration_helpers import _shooting_lifecycle
from warhammer40k_core.adapters.access_control import (
    DEV_COACH_A_TOKEN,
    DEV_PLAYER_A_TOKEN,
    DEV_PLAYER_B_TOKEN,
    ViewerContext,
    bearer_authorization,
    default_principal_registry,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.normal_shooting_policy import (
    generate_normal_shooting_candidates,
    normal_shooting_registration,
    rank_normal_shooting_candidates,
)
from warhammer40k_core.ai.player_policy import PlayerDecisionContext, PolicyError, PolicyRouter
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner, replay_event_log_hash
from warhammer40k_core.geometry.pose import Pose


def test_only_the_acting_player_can_commit_the_current_shooting_offer() -> None:
    registry = default_principal_registry()

    def viewer(token: str) -> ViewerContext:
        return registry.authenticate(bearer_authorization(token)).bind_to_session(
            player_ids=("player-a", "player-b"), authorization_epoch=registry.authorization_epoch
        )

    owner = viewer(DEV_PLAYER_A_TOKEN)
    opponent = viewer(DEV_PLAYER_B_TOKEN)
    coach = viewer(DEV_COACH_A_TOKEN)
    denied = ((opponent, "does not own"), (coach, "not permitted"))
    life, units = _shooting_lifecycle(
        alpha_unit_ids=("exploiter",),
        alpha_unit_specs=(("exploiter", "core-deep-strike-unit", "core-deep-strike-model", 3),),
        enemy_unit_specs=(("enemy", "core-intercessor-like-infantry", "core-intercessor-like", 5),),
        enemy_pose=Pose.at(23.0, 35.0),
    )
    # Let the engine bind the mustered content audit before taking the replay origin.
    source = life.to_payload()
    session = LocalGameSession(lifecycle=GameLifecycle.from_payload(source))
    rebuilt = session.lifecycle.to_payload()
    assert "runtime_content_audit" in rebuilt
    assert rebuilt == {**source, "runtime_content_audit": rebuilt["runtime_content_audit"]}
    assert GameLifecycle.from_payload(rebuilt).to_payload() == rebuilt
    session.advance_until_decision_or_terminal()
    initial = session.lifecycle.to_payload()

    def actor(game: LocalGameSession) -> PlayerDecisionContext:
        return PlayerDecisionContext.from_view(game.view_for_context(viewer=owner), choice_seed=1)

    def select(option_id: str, result_id: str) -> str:
        current = actor(session).request
        assert option_id in [item["option_id"] for item in current["options"]]
        request_id = current["request_id"]
        before = session.to_persistence_payload()
        for principal, reason in denied:
            with pytest.raises(GameLifecycleError, match=reason):
                session.submit_viewer_option(
                    viewer=principal,
                    request_id=request_id,
                    option_id=option_id,
                    result_id="must-not-record",
                )
            assert session.to_persistence_payload() == before
        result = session.submit_viewer_option(
            viewer=owner, request_id=request_id, option_id=option_id, result_id=result_id
        )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        return request_id

    unit_request = select(units["exploiter"].unit_instance_id, "select-unit")
    (normal,) = (
        o["option_id"]
        for o in actor(session).request["options"]
        if isinstance(o["payload"], dict) and o["payload"]["shooting_type"] == "normal"
    )
    type_request = select(normal, "select-type")
    checkpoint = session.to_persistence_payload()
    for principal, _ in denied:
        with pytest.raises(
            PolicyError,
            match=r"requires its own pending actor request|requires a player-scoped projection",
        ):
            PlayerDecisionContext.from_view(
                session.view_for_context(viewer=principal), choice_seed=1
            )
    context = actor(session)
    rows = rank_normal_shooting_candidates(generate_normal_shooting_candidates(context))
    assert [(r.target_unit_instance_id, r.declaration_count) for r in rows] == [
        ("army-beta:enemy", 3),
        (None, 0),
    ]
    router = PolicyRouter((normal_shooting_registration("player-a"),))
    assert router.resolve(context.route).policy.choose(context) == rows[0].action
    assert session.to_persistence_payload() == checkpoint
    for row in rows:
        branch = session.fork()
        assert branch.to_persistence_payload() == checkpoint
        assert actor(branch) == context
        action = row.action
        assert action.observation_hash == context.observation_hash
        assert action.request_id == context.request["request_id"] != type_request
        assert action.proposal_json is not None
        refusals = [(principal, action.request_id, reason) for principal, reason in denied]
        refusals.append((owner, type_request, "stale or unissued"))
        for principal, request_id, reason in refusals:
            with pytest.raises(GameLifecycleError, match=reason):
                branch.submit_viewer_parameterized_payload(
                    viewer=principal,
                    request_id=request_id,
                    result_id="must-not-record",
                    payload=json.loads(action.proposal_json),
                )
            assert branch.to_persistence_payload() == checkpoint
        # Both source IDs were issued to this actor. Only the unit choice
        # authorizes the declaration, even when no weapons are declared.
        payload = json.loads(action.proposal_json)
        assert payload["source_decision_request_id"] == unit_request != type_request
        refused = branch.submit_viewer_parameterized_payload(
            viewer=owner,
            request_id=action.request_id,
            result_id="declare",
            payload={**payload, "source_decision_request_id": type_request},
        )
        assert refused.status_kind is LifecycleStatusKind.INVALID
        assert isinstance(refused.payload, dict)
        validation = refused.payload["proposal_validation"]
        assert isinstance(validation, dict)
        violations = validation["violations"]
        assert isinstance(violations, list)
        (issue,) = violations
        assert isinstance(issue, dict)
        assert issue["violation_code"] == "source_decision_request_drift"
        assert issue["field"] == "source_decision_request_id"
        assert branch.to_persistence_payload() == checkpoint
        assert actor(branch) == context
        status = branch.submit_viewer_parameterized_payload(
            viewer=owner,
            request_id=action.request_id,
            result_id="declare",
            payload=json.loads(action.proposal_json),
        )
        assert status.status_kind in (
            LifecycleStatusKind.WAITING_FOR_DECISION,
            LifecycleStatusKind.ADVANCED,
        )
        records = branch.lifecycle.decision_controller.records
        assert records[:2] == session.lifecycle.decision_controller.records
        assert records[2].request.actor_id == "player-a"
        expected = [
            ("select_shooting_unit", "select-unit"),
            ("select_shooting_type", "select-type"),
            ("submit_shooting_declaration", "declare"),
        ]
        if row.declaration_count:
            expected.extend(
                [
                    ("select_resolve_target_unit", "decision-request-000004:auto-result"),
                    ("select_attack_weapon_group", "decision-request-000005:auto-result"),
                ]
            )
        assert [(r.request.decision_type, r.result.result_id) for r in records] == expected
        (accepted,) = (
            e
            for e in branch.lifecycle.decision_controller.event_log.records
            if e.event_type == "shooting_declaration_accepted"
        )
        assert isinstance(accepted.payload, dict)
        pools = accepted.payload["attack_pools"]
        assert isinstance(pools, list)
        assert len(pools) == row.declaration_count
        artifact = ReplayArtifact.capture(
            artifact_id="actor-shot",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        replay = ReplayRunner.from_payload(artifact.to_payload()).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == len(records)
        assert replay.final_event_log_hash == replay_event_log_hash(branch.lifecycle)
        assert session.to_persistence_payload() == checkpoint


def test_each_focused_volley_binds_the_issued_weapon_targets_and_next_actor() -> None:
    owner = ViewerContext.for_player("player-a")
    life, units = _shooting_lifecycle(
        alpha_unit_ids=("exploiter",),
        alpha_unit_specs=(("exploiter", "core-deep-strike-unit", "core-deep-strike-model", 3),),
        enemy_unit_specs=tuple(
            (name, "core-intercessor-like-infantry", "core-intercessor-like", 5)
            for name in ("target-z", "target-a")
        ),
        enemy_pose=Pose.at(23.0, 35.0),
    )
    source = life.to_payload()
    session = LocalGameSession(lifecycle=GameLifecycle.from_payload(source))
    rebuilt = session.lifecycle.to_payload()
    assert "runtime_content_audit" in rebuilt
    assert rebuilt == {**source, "runtime_content_audit": rebuilt["runtime_content_audit"]}
    session.advance_until_decision_or_terminal()
    initial = session.lifecycle.to_payload()

    def actor(game: LocalGameSession) -> PlayerDecisionContext:
        return PlayerDecisionContext.from_view(game.view_for_context(viewer=owner), choice_seed=1)

    for stage in ("select_shooting_unit", "select_shooting_type"):
        request = actor(session).request
        assert request["decision_type"] == stage
        if stage == "select_shooting_unit":
            option = units["exploiter"].unit_instance_id
        else:
            (option,) = (
                o["option_id"]
                for o in request["options"]
                if isinstance(o["payload"], dict) and o["payload"]["shooting_type"] == "normal"
            )
        assert option in [o["option_id"] for o in request["options"]]
        result = session.submit_viewer_option(
            viewer=owner, request_id=request["request_id"], option_id=option, result_id=stage
        )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION

    context = actor(session)
    payload = context.request["payload"]
    assert isinstance(payload, dict)
    offer = payload["proposal_request"]
    assert isinstance(offer, dict)
    assert offer["phase"] == "shooting"
    assert offer["request_id"] == context.request["request_id"]
    weapons = offer["available_weapons"]
    targets = offer["target_candidates"]
    assert isinstance(weapons, list)
    assert len(weapons) == 3
    assert isinstance(targets, list)
    assert len(targets) == 6
    rows = rank_normal_shooting_candidates(generate_normal_shooting_candidates(context))
    expected: tuple[tuple[str | None, list[int], str, str], ...] = (
        ("army-beta:target-a", [3, 4, 5], "player-a", "select_attack_weapon_group"),
        ("army-beta:target-z", [5, 5, 5], "player-b", "select_damage_allocation_model"),
        (None, [], "player-a", "select_charging_unit"),
    )
    checkpoint = session.to_persistence_payload()
    for row, (target, counts, player, decision) in zip(rows, expected, strict=True):
        assert row.target_unit_instance_id == target
        assert row.declaration_count == len(counts)
        branch = LocalGameSession.from_persistence_payload(checkpoint)
        assert branch.to_persistence_payload() == checkpoint
        assert actor(branch) == context
        action = row.action
        assert action.observation_hash == context.observation_hash
        assert action.request_id == context.request["request_id"]
        assert action.proposal_json is not None
        status = branch.submit_viewer_parameterized_payload(
            viewer=owner,
            request_id=action.request_id,
            result_id="shot",
            payload=json.loads(action.proposal_json),
        )
        assert status.status_kind in (
            LifecycleStatusKind.WAITING_FOR_DECISION,
            LifecycleStatusKind.ADVANCED,
        )
        (accepted,) = (
            e.payload
            for e in branch.lifecycle.decision_controller.event_log.records
            if e.event_type == "shooting_declaration_accepted"
        )
        assert isinstance(accepted, dict)
        assert accepted["phase"] == offer["phase"]
        records = branch.lifecycle.decision_controller.records
        assert accepted["request_id"] == records[2].request.request_id
        pools = accepted["attack_pools"]
        assert isinstance(pools, list)
        assert len(pools) == len(counts)
        for index, (pool, count) in enumerate(zip(pools, counts, strict=True)):
            weapon = weapons[index]
            assert isinstance(weapon, dict)
            assert isinstance(pool, dict)
            assert pool["weapon_instance_id"] == weapon["weapon_instance_id"]
            assert pool["target_unit_instance_id"] == target
            assert pool["attacks"] == 3
            (issued,) = (
                item
                for item in targets
                if isinstance(item, dict)
                and item["weapon_instance_id"] == weapon["weapon_instance_id"]
                and item["target_unit_instance_id"] == target
            )
            assert issued["is_legal"] is True
            for key, size in (
                ("target_visible_model_ids", 5),
                ("target_in_range_model_ids", count),
            ):
                ids = issued[key]
                assert isinstance(ids, list)
                assert len(ids) == size
                assert pool[key] == ids
        pending = branch.view(viewer_player_id=player)["pending_decision"]
        assert pending is not None
        assert pending["decision_type"] == decision
        assert pending["actor_id"] == player
        artifact = ReplayArtifact.capture(
            artifact_id="volley",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        replay = ReplayRunner.from_payload(artifact.to_payload()).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == branch.decision_record_count()
        assert replay.final_event_log_hash == replay_event_log_hash(branch.lifecycle)
        assert session.to_persistence_payload() == checkpoint
