"""A pending reactive disembark can itself be a replay origin with no tail."""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from typing import cast

import pytest

from tests.core_stratagem_helpers import _config
from tests.disembark_eligibility_helpers import PASSENGER_ID, TRANSPORT_ID, disembark_session
from tests.order132_disembark_helpers import move_unit, select_options
from tests.psychic_modifier_helpers import pending_request
from warhammer40k_core.adapters.local_session import (
    LocalGameSession,
    LocalGameSessionPersistenceError,
    LocalGameSessionPersistencePayload,
)
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.phases.movement_rules_unit_disembark import (
    REACTIVE_DISEMBARK_AUTHORITY_KEY,
)
from warhammer40k_core.engine.reactive_transport_disembark import SELECT_REACTIVE_DISEMBARK
from warhammer40k_core.engine.replay import (
    ReplayArtifact,
    ReplayArtifactError,
    ReplayRunner,
    ReplayRunStatus,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.transport_reaction_policy import transport_reaction
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)

_ENEMY = "army-beta:enemy-unit"


def _loaded_transport(grant: DatasheetAbilityDescriptor) -> LocalGameSession:
    base = ArmyCatalog.phase9a_canonical_content_pack()
    catalog = replace(
        base,
        datasheets=tuple(
            replace(sheet, abilities=(*sheet.abilities, grant))
            if sheet.datasheet_id == "core-transport"
            else sheet
            for sheet in base.datasheets
        ),
    )
    return disembark_session(
        config=replace(_config(catalog=catalog), turn_order=("player-b", "player-a")),
        record_deployment=True,
        unit_poses={
            _ENEMY: tuple(Pose.at(10 + i * 1.5, 16) for i in range(5)),
            "army-alpha:remaining-unit": tuple(Pose.at(30 + i * 1.5, 10) for i in range(5)),
        },
    )


def test_reactive_rapid_requires_the_complete_source_descriptor() -> None:
    grant = december.MEET_ANY_CHALLENGE
    changed = replace(grant, effect_description=grant.effect_description.replace('8"', '9"'))
    assert grant != changed
    state = _loaded_transport(changed).lifecycle.state
    assert state is not None
    transport = rules_unit_view_by_id(state=state, unit_instance_id=TRANSPORT_ID)
    assert transport_reaction(transport) is None


def _digest(value: object) -> str:
    return sha256(canonical_json(cast(JsonValue, value)).encode()).hexdigest()


def _seal(checkpoint: LocalGameSessionPersistencePayload) -> JsonValue:
    checkpoint["content_hash"] = _digest(
        {key: value for key, value in checkpoint.items() if key != "content_hash"}
    )
    return cast(JsonValue, checkpoint)


def _origin(session: LocalGameSession) -> LocalGameSessionPersistencePayload:
    lifecycle = session.lifecycle
    initial = lifecycle.to_payload()
    artifact = ReplayArtifact.capture(
        artifact_id=f"session-persistence:{lifecycle.config.game_id}",
        initial_lifecycle_payload=deepcopy(initial),
        final_lifecycle=lifecycle,
    )
    assert not artifact.decision_records
    assert not artifact.event_records
    checkpoint = cast(LocalGameSessionPersistencePayload, session.to_persistence_payload())
    checkpoint["initial_replay_lifecycle"] = initial
    checkpoint["replay_artifact"] = artifact.to_payload()
    payload = _seal(checkpoint)
    restored = LocalGameSession.from_persistence_payload(deepcopy(payload))
    assert restored.to_persistence_payload() == payload
    assert restored.lifecycle.to_payload() == initial
    replay = ReplayRunner.from_payload(checkpoint["replay_artifact"]).run()
    assert replay.status is ReplayRunStatus.REPRODUCED
    return checkpoint


def _alter_link(lifecycle: GameLifecyclePayload) -> None:
    decisions = lifecycle["decisions"]
    (request,) = decisions["queue"]["pending_requests"]
    events = decisions["event_log"]
    (opening,) = (e for e in events if e["event_type"] == "reactive_transport_disembark_opened")
    (receipt,) = (
        e for e in events if e["event_type"] == "decision_requested" and e["payload"] == request
    )
    payload = request["payload"]
    assert isinstance(payload, dict)
    if request["decision_type"] == SELECT_REACTIVE_DISEMBARK:
        authority: JsonValue = payload
    else:
        proposal = payload["proposal_request"]
        assert isinstance(proposal, dict)
        context = proposal["context"]
        assert isinstance(context, dict)
        assert context["allowed_disembark_modes"] == ["rapid_disembark"]
        authority = context[REACTIVE_DISEMBARK_AUTHORITY_KEY]
    assert isinstance(authority, dict)
    assert authority["trigger_event_id"] != opening["event_id"]
    authority["trigger_event_id"] = opening["event_id"]
    # Keep the generic request receipt consistent. Only the opening now disagrees.
    receipt["payload"] = cast(JsonValue, deepcopy(request))


@pytest.mark.parametrize("placement", [False, True], ids=["passenger-choice", "rapid-placement"])
def test_pending_reaction_origin_authenticates_its_opening(placement: bool) -> None:
    session = _loaded_transport(december.MEET_ANY_CHALLENGE)
    select_options(session, (_ENEMY, "normal_move"), prefix="move")
    move_unit(session, unit_id=_ENEMY, prefix="move", dy=-1)
    assert pending_request(session).decision_type == SELECT_REACTIVE_DISEMBARK
    if placement:
        select_options(session, (PASSENGER_ID,), prefix="passenger")
        assert pending_request(session).decision_type == "submit_placement_proposal"
    checkpoint = _origin(session)
    initial = deepcopy(checkpoint["lifecycle"])
    _alter_link(initial)
    checkpoint["lifecycle"] = deepcopy(initial)
    checkpoint["initial_replay_lifecycle"] = deepcopy(initial)
    checkpoint["replay_artifact"]["initial_lifecycle"] = deepcopy(initial)
    checkpoint["lifecycle_hash"] = _digest(initial)
    checkpoint["event_log_hash"] = _digest(initial["decisions"]["event_log"])
    payload = _seal(checkpoint)
    with pytest.raises(GameLifecycleError, match="one recorded opening"):
        GameLifecycle.from_payload(initial)
    with pytest.raises(ReplayArtifactError) as artifact:
        ReplayRunner.from_payload(checkpoint["replay_artifact"])
    with pytest.raises(LocalGameSessionPersistenceError) as restore:
        LocalGameSession.from_persistence_payload(payload)
    for error in (artifact.value, restore.value):
        assert isinstance(error.__cause__, GameLifecycleError)
        assert "one recorded opening" in str(error.__cause__)
