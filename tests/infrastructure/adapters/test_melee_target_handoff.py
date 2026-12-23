"""Melee targets from the same actor offer can leave different units eligible to fight."""

import pytest

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.section02_consumers import payload_int, payload_object, payload_text
from tests.support.section12_fixtures import decline_moves, events, select_fight
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.player_policy import PlayerDecisionContext
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.fight_resolution import (
    MeleeDeclarationProposal,
    MeleeTargetAllocation,
    MeleeWeaponDeclaration,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.geometry.pose import Pose


def test_issued_melee_targets_preserve_damage_and_remaining_activations() -> None:
    lifecycle, _ = fight_lifecycle(
        game_id="two-eligible-blade-targets",
        alpha_unit_ids=("blade",),
        enemy_unit_ids=("left", "right"),
        origins={"blade": Pose.at(10, 10), "left": Pose.at(8, 10), "right": Pose.at(12, 10)},
        datasheet_id="core-character-leader",
        model_profile_id="core-character-leader",
        model_count=1,
        fights_first_unit_keys=("blade",),
    )
    session = LocalGameSession(lifecycle)
    assert decline_moves(session).decision_type == "select_fight_activation"
    select_fight(session, "army-alpha:blade")
    assert decline_moves(session).decision_type == "submit_melee_declaration"
    actor = PlayerDecisionContext.from_view(
        session.view(viewer_player_id="player-a"), choice_seed=1
    )
    request = actor.request
    offer = payload_object(payload_object(request["payload"])["proposal_request"])
    assert offer["phase"] == "fight"
    assert offer["actor_id"] == request["actor_id"] == "player-a"
    assert offer["unit_instance_id"] == "army-alpha:blade"
    assert offer["request_id"] == request["request_id"]
    weapons = offer["available_weapons"]
    assert isinstance(weapons, list)
    (weapon,) = map(payload_object, weapons)
    engaged = weapon["engaged_target_unit_instance_ids"]
    assert isinstance(engaged, list)
    targets = sorted(map(payload_text, engaged))
    assert targets == ["army-beta:left", "army-beta:right"]
    assert offer["target_unit_instance_ids"] == targets
    checkpoint = session.to_persistence_payload()
    branches: dict[bool, tuple[LocalGameSession, dict[str, str]]] = {}
    for target in targets:
        branch = LocalGameSession.from_persistence_payload(checkpoint)
        assert branch.to_persistence_payload() == checkpoint
        assert (
            PlayerDecisionContext.from_view(branch.view(viewer_player_id="player-a"), choice_seed=1)
            == actor
        )
        declaration = MeleeWeaponDeclaration(
            attacker_model_instance_id=payload_text(weapon["model_instance_id"]),
            wargear_id=payload_text(weapon["wargear_id"]),
            weapon_profile_id=payload_text(weapon["weapon_profile_id"]),
            weapon_instance_id=payload_text(weapon["weapon_instance_id"]),
            target_allocations=(MeleeTargetAllocation(target),),
        )
        proposal = MeleeDeclarationProposal(
            request["request_id"],
            payload_text(offer["proposal_kind"]),
            payload_text(offer["actor_id"]),
            payload_int(offer["battle_round"]),
            payload_text(offer["unit_instance_id"]),
            payload_text(offer["source_decision_request_id"]),
            payload_text(offer["source_decision_result_id"]),
            (declaration,),
        )
        payload = validate_json_value(proposal.to_payload())
        issued = branch.lifecycle.pending_decision_request()
        assert issued is not None
        status = branch.submit_viewer_parameterized_payload(
            viewer=ViewerContext.for_player("player-a"),
            request_id=request["request_id"],
            result_id="blade-target",
            payload=payload,
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
        (accepted,) = events(branch, "melee_declaration_accepted")
        (fought,) = events(branch, "unit_has_fought")
        (completed,) = events(branch, "fight_activation_completed")
        # The viewer submitted public aliases. The journal binds the three engine IDs.
        assert isinstance(payload, dict)
        assert accepted["proposal"] == {
            **payload,
            "proposal_request_id": issued.request_id,
            "source_decision_request_id": completed["request_id"],
            "source_decision_result_id": completed["result_id"],
        }
        assert fought["activation_selection"] == completed
        assert completed["unit_instance_id"] == offer["unit_instance_id"]
        assert completed["player_id"] == offer["actor_id"]
        assert len(events(branch, "attack_sequence_completed")) == 1
        remaining = 5
        for step in events(branch, "attack_sequence_step"):
            if step["step"] != "damage":
                continue
            raw = payload_object(step["payload"])["damage_application"]
            if raw is None:
                continue
            damage = payload_object(raw)
            assert damage["target_unit_instance_id"] == target
            assert damage["model_instance_id"] == f"{target}:core-character-leader:001"
            assert remaining > 0
            assert damage["starting_wounds_remaining"] == remaining
            assert damage["requested_damage"] == 2
            assert damage["wounds_lost"] == min(remaining, 2)
            assert damage["excess_damage_lost"] == max(0, 2 - remaining)
            remaining = max(0, remaining - 2)
            assert damage["final_wounds_remaining"] == remaining
            assert damage["destroyed"] is (remaining == 0)
        assert remaining < 5
        pending = branch.view(viewer_player_id="player-b")["pending_decision"]
        assert pending is not None
        assert pending["actor_id"] == "player-b"
        assert pending["decision_type"] == "select_fight_activation"
        eligible = [unit for unit in targets if unit != target or remaining > 0]
        options = {
            payload_text(payload_object(option["payload"])["unit_instance_id"]): option["option_id"]
            for option in pending["options"]
        }
        assert len(options) == len(pending["options"])
        assert sorted(options) == eligible
        branches[remaining == 0] = (branch, options)
        replay = ReplayRunner.from_payload(branch.replay_artifact(artifact_id="blade")).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == branch.decision_record_count() == 7
        assert replay.final_event_log_hash == replay_event_log_hash(branch.lifecycle)
        assert session.to_persistence_payload() == checkpoint
    assert set(branches) == {True, False}
    intact, full = branches[False]
    depleted, single = branches[True]
    (removed,) = full.keys() - single.keys()
    (survivor,) = single
    _activate_survivor(intact, removed, full[removed])
    _activate_survivor(depleted, survivor, single[survivor], absent=full[removed])


def _activate_survivor(
    session: LocalGameSession, unit: str, option_id: str, *, absent: str | None = None
) -> None:
    owner = ViewerContext.for_player("player-b")
    menu = session.view_for_context(viewer=owner)["pending_decision"]
    assert menu is not None
    checkpoint = session.to_persistence_payload()
    before = replay_event_log_hash(session.lifecycle)
    with pytest.raises(GameLifecycleError, match="does not own"):
        session.submit_viewer_option(
            viewer=ViewerContext.for_player("player-a"),
            request_id=menu["request_id"],
            option_id=option_id,
            result_id="counter-activation",
        )
    assert session.to_persistence_payload() == checkpoint
    assert replay_event_log_hash(session.lifecycle) == before
    assert session.view_for_context(viewer=owner)["pending_decision"] == menu
    if absent is not None:
        assert absent not in {row["option_id"] for row in menu["options"]}
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_viewer_option(
                viewer=owner,
                request_id=menu["request_id"],
                option_id=absent,
                result_id="counter-activation",
            )
        assert session.to_persistence_payload() == checkpoint
        assert replay_event_log_hash(session.lifecycle) == before
        assert session.view_for_context(viewer=owner)["pending_decision"] == menu
    status = session.submit_viewer_option(
        viewer=owner,
        request_id=menu["request_id"],
        option_id=option_id,
        result_id="counter-activation",
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    _, selected = events(session, "fight_activation_selected")
    activation = payload_object(selected["activation_selection"])
    assert activation["unit_instance_id"] == unit
    assert activation["player_id"] == "player-b"
    assert activation["result_id"] == "counter-activation"
    pending = session.view_for_context(viewer=owner)["pending_decision"]
    assert pending is not None
    assert pending["actor_id"] == "player-b"
    assert pending["decision_type"] == "submit_melee_declaration"
    offer = payload_object(payload_object(pending["payload"])["proposal_request"])
    assert offer["unit_instance_id"] == unit
    assert offer["target_unit_instance_ids"] == ["army-alpha:blade"]
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="handoff")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() == 8
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
