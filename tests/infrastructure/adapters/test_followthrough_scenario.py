from __future__ import annotations

import json
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest

from tests.support.cross_worker_fixture_cache import (
    load_or_build_json_fixture,
    rehydrate_payload_receipt,
)
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import GameViewPayload
from warhammer40k_core.ai.canonical_deployment import canonical_deployment_config
from warhammer40k_core.ai.followthrough_scenario import (
    FOLLOWTHROUGH_DEFINITION_HASH,
    FollowthroughPairAdmission,
    followthrough_definition,
    reproduce_followthrough_pair,
)
from warhammer40k_core.ai.player_policy import PlayerDecisionContext, payload_digest
from warhammer40k_core.ai.preserve_scenario import EXPLOITER_UNIT_ID, SCREEN_UNIT_ID
from warhammer40k_core.ai.training_admission import TrainingAdmissionError
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner


@dataclass(frozen=True, slots=True)
class _EndpointObservation:
    checkpoint: str
    record_count: int
    accepted_records: str
    views: tuple[str, str]


@dataclass(frozen=True, slots=True)
class _FollowthroughFixture:
    endpoints: tuple[_EndpointObservation, _EndpointObservation]
    admission: FollowthroughPairAdmission


def _accepted_records(session: LocalGameSession) -> str:
    return canonical_json(
        validate_json_value(
            [record.to_payload() for record in session.lifecycle.decision_controller.records]
        )
    )


def _player_views(session: LocalGameSession) -> tuple[str, str]:
    return (
        canonical_json(session.view(viewer_player_id="player-a")),
        canonical_json(session.view(viewer_player_id="player-b")),
    )


def _capture_endpoint(session: LocalGameSession) -> dict[str, JsonValue]:
    return {
        "checkpoint": canonical_json(session.to_persistence_payload()),
        "record_count": session.decision_record_count(),
        "accepted_records": _accepted_records(session),
        "views": list(_player_views(session)),
    }


def _load_endpoint(raw: JsonValue, *, branch: JsonValue, count: int) -> _EndpointObservation:
    assert isinstance(raw, dict)
    assert set(raw) == {"checkpoint", "record_count", "accepted_records", "views"}
    checkpoint = raw["checkpoint"]
    records = raw["accepted_records"]
    views = raw["views"]
    assert isinstance(checkpoint, str)
    assert isinstance(records, str)
    assert type(raw["record_count"]) is int
    assert raw["record_count"] == count
    assert isinstance(views, list)
    assert len(views) == 2
    first, second = views
    assert isinstance(first, str)
    assert isinstance(second, str)
    assert isinstance(branch, dict)
    origin = branch["origin"]
    assert isinstance(origin, dict)
    assert type(origin["prefix_record_count"]) is int
    assert origin["prefix_record_count"] == count
    expected_checkpoint = origin["origin_checkpoint_hash"]
    assert isinstance(expected_checkpoint, str)
    # The covered producer strictly verifies the origin before recording this hash.
    # Comparing fields within its receipt does not authenticate an untrusted cache.
    if sha256(checkpoint.encode("utf-8")).hexdigest() != expected_checkpoint:
        raise ValueError("Followthrough cached checkpoint differs from its admitted branch origin.")
    assert records == canonical_json(branch["accepted_records"])
    return _EndpointObservation(checkpoint, count, records, (first, second))


@pytest.fixture(scope="module")
def pair(
    tmp_path_factory: pytest.TempPathFactory,
    pytestconfig: pytest.Config,
) -> _FollowthroughFixture:
    def _build() -> JsonValue:
        stationary, moved = reproduce_followthrough_pair()
        left = stationary.lifecycle.decision_controller
        right = moved.lifecycle.decision_controller
        assert left is not right
        assert stationary.lifecycle.state is not moved.lifecycle.state
        assert (len(left.records), len(right.records)) == (22, 23)
        assert left.records[:15] == right.records[:15]
        assert left.records[15] != right.records[15]
        admission = FollowthroughPairAdmission.from_sessions(stationary, moved)
        return {
            "stationary": _capture_endpoint(stationary),
            "moved": _capture_endpoint(moved),
            "admission": admission.to_payload(),
        }

    def _restore(raw: JsonValue) -> _FollowthroughFixture:
        assert isinstance(raw, dict)
        assert set(raw) == {"stationary", "moved", "admission"}
        admission = raw["admission"]
        assert isinstance(admission, dict)
        assert admission["definition_hash"] == FOLLOWTHROUGH_DEFINITION_HASH
        branches = admission["branches"]
        assert isinstance(branches, dict)
        assert set(branches) == {"stationary", "normal_move"}
        return _FollowthroughFixture(
            (
                _load_endpoint(raw["stationary"], branch=branches["stationary"], count=22),
                _load_endpoint(raw["moved"], branch=branches["normal_move"], count=23),
            ),
            rehydrate_payload_receipt(FollowthroughPairAdmission, admission),
        )

    return load_or_build_json_fixture(
        key="followthrough-pair-observations-v3",
        source_files=(Path(__file__),),
        tmp_path_factory=tmp_path_factory,
        pytestconfig=pytestconfig,
        build_payload=_build,
        restore_value=_restore,
    )


def test_matched_exploiter_movement_and_engine_rejected_opponent_shooter(
    pair: _FollowthroughFixture,
) -> None:
    stationary, moved = pair.endpoints
    assert payload_digest(followthrough_definition()) == FOLLOWTHROUGH_DEFINITION_HASH
    payload = pair.admission.to_payload()
    branches = cast(dict[str, dict[str, JsonValue]], payload["branches"])
    for name, endpoint, count, screen_action in (
        ("stationary", stationary, 22, "remain_stationary"),
        ("normal_move", moved, 23, "normal_move"),
    ):
        branch = branches[name]
        assert endpoint.record_count == count
        assert canonical_json(branch["accepted_records"]) == endpoint.accepted_records
        assert branch["unobserved_required_routes"] == []
        view = cast(GameViewPayload, json.loads(endpoint.views[1]))
        assert view["viewer_player_id"] == "player-b"
        context = PlayerDecisionContext.from_view(view, choice_seed=7)
        assert context.route.actor_id == "player-b"
        assert context.route.decision_type == "submit_stratagem_target_proposal"
        assert context.route.battle_phase == "movement"
        assert context.route.proposal_kind == "stratagem_target_binding"
        assert "useful_reference_status" not in canonical_json(context.observation)
        activations = cast(list[dict[str, JsonValue]], branch["movement_activations"])
        details = [cast(dict[str, JsonValue], event["payload"]) for event in activations]
        assert [item["unit_instance_id"] for item in details] == [
            SCREEN_UNIT_ID,
            EXPLOITER_UNIT_ID,
            "army-alpha:strategic-reserve-unit",
        ]
        assert [item["movement_phase_action"] for item in details] == [
            screen_action,
            "normal_move",
            "remain_stationary",
        ]
        witness = cast(dict[str, JsonValue], details[1]["witness"])
        paths = cast(list[dict[str, JsonValue]], witness["model_paths"])
        assert len(paths) == 3
        for path in paths:
            poses = cast(list[dict[str, JsonValue]], path["poses"])
            start = cast(dict[str, float], poses[0]["position"])
            assert poses[-1] == {
                "position": {"x": start["x"] - 1.0, "y": start["y"], "z": start["z"]},
                "facing": poses[0]["facing"],
            }
        probe = cast(dict[str, JsonValue], branch["opponent_probe"])
        assert probe["status"] == "invalid"
        assert probe["diagnostic"] == {
            "invalid_reason": "fire_overwatch_no_legal_shooting_declaration"
        }
        assert probe["checkpoint_unchanged"] is True
        assert probe["accepted_record_count_delta"] == 0
        assert probe["event_count_delta"] == 0
    assert (
        branches["stationary"]["common_prefix_records_hash"]
        == branches["normal_move"]["common_prefix_records_hash"]
    )
    assert payload["reference_target"] is None
    assert payload["eligible_for_learning"] is False
    assert payload["useful_reference_status"] == "scoped_gap"
    assert "opponent-attack-resolution" in cast(list[str], payload["remaining_tactical_gaps"])


def test_pair_json_replay_closed_receipt_and_declined_reaction_continuation(
    pair: _FollowthroughFixture,
) -> None:
    restored: list[LocalGameSession] = []
    for index, endpoint in enumerate(pair.endpoints):
        clone = LocalGameSession.from_persistence_payload(json.loads(endpoint.checkpoint))
        assert canonical_json(clone.to_persistence_payload()) == endpoint.checkpoint
        assert clone.decision_record_count() == endpoint.record_count
        assert _accepted_records(clone) == endpoint.accepted_records
        assert _player_views(clone) == endpoint.views
        assert (
            ReplayRunner.from_payload(clone.replay_artifact(artifact_id=f"followthrough:{index}"))
            .run()
            .reproduced_exactly
        )
        restored.append(clone)
    receipt = pair.admission
    assert (
        FollowthroughPairAdmission.from_payload(
            json.loads(canonical_json(receipt.to_payload())), restored[0], restored[1]
        ).content_hash
        == receipt.content_hash
    )
    tampered = receipt.to_payload()
    tampered["eligible_for_learning"] = True
    with pytest.raises(TrainingAdmissionError, match="payload drifted"):
        FollowthroughPairAdmission.from_payload(tampered, restored[0], restored[1])
    with pytest.raises(TrainingAdmissionError, match="ordinary sessions"):
        FollowthroughPairAdmission()
    # Declining an offered window is a separate real action, not an attack result.
    for clone in restored:
        context = PlayerDecisionContext.from_view(
            clone.view(viewer_player_id="player-b"), choice_seed=7
        )
        status = clone.submit_viewer_parameterized_payload(
            viewer=ViewerContext.for_player("player-b"),
            request_id=context.request["request_id"],
            payload={"submission_kind": "decline_stratagem_window"},
            result_id="followthrough-decline-control",
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        after = PlayerDecisionContext.from_view(
            clone.view(viewer_player_id="player-a"), choice_seed=7
        )
        assert after.route.decision_type == "select_shooting_unit"
        assert after.route.battle_phase == "shooting"
        assert (
            ReplayRunner.from_payload(clone.replay_artifact(artifact_id="declined-overwatch"))
            .run()
            .reproduced_exactly
        )
    with pytest.raises(TrainingAdmissionError, match="22 and 23 records"):
        FollowthroughPairAdmission.from_sessions(restored[0], restored[1])


def test_followthrough_rejects_wrong_configuration_and_unreached_endpoints() -> None:
    other = LocalGameSession()
    other.start(replace(canonical_deployment_config(), game_id="outside-followthrough"))
    fresh = LocalGameSession()
    fresh.start(canonical_deployment_config())
    with pytest.raises(TrainingAdmissionError, match="frozen followthrough configuration"):
        FollowthroughPairAdmission.from_sessions(other, fresh)
    with pytest.raises(TrainingAdmissionError, match="22 and 23 records"):
        FollowthroughPairAdmission.from_sessions(fresh, fresh)
