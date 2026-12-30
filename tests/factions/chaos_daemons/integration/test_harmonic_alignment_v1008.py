"""December owner Command abilities after actual shooting and casualty allocation."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import (
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
from tests.order83_revival_helpers import revival_proposal
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine import command_bodyguard_revival as revival
from warhammer40k_core.engine.battlefield_state import ModelPlacement
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.healing import healing_effect_from_request
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.geometry.pose import Pose

RULE = "000001589:harmonic-alignment"
ATTACHED = "attached-unit:army-alpha:claws"


def _open(
    attached: bool = True, shoot: bool = True, *, seed: str = "01"
) -> tuple[LocalGameSession, dict[str, ModelPlacement]]:
    life, units = formation_model_scene(
        config=enrapturess_config(attached=attached, seed=seed),
        poses={
            "harp": (Pose.at(25, 55),),
            "claws": tuple(Pose.at(27 + i * 1.1, y) for y in (55, 56.06) for i in range(5)),
            "belakor": (Pose.at(41.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert life.state
    assert life.state.battlefield_state
    placements = {
        m: life.state.battlefield_state.model_placement_by_id(m)
        for m in units["claws"].own_model_ids()
    }
    s = formation_session(life)
    assert begin(s).decision_type == "select_shooting_unit"
    target = ATTACHED if attached else "army-alpha:claws"
    if shoot:
        choose(s, units["belakor"].unit_instance_id, result_id="d0")
        choose(s, "decline_shooting_unit_grant", result_id="decline")
        declaration = choose(s, "normal", result_id="d1")
        row = next(
            r
            for r in weapon_rows(declaration)
            if r["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
        )
        status = submit(s, [row], [target], "normal")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    for i in range(20):
        r = begin(s)
        k = r.decision_type

        if k in {"select_movement_unit", revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE}:
            return s, placements
        if k == "submit_stratagem_target_proposal":
            status = s.submit_parameterized_payload(
                request_id=r.request_id, result_id=f"stage-{i}", payload=stratagem_decline_payload()
            )
        else:
            assert k in {
                "select_damage_allocation_model",
                "select_mortal_wound_model",
                "select_charging_unit",
                "select_shooting_unit",
                "resolve_sequencing_order",
                "select_faction_rule_battle_round_option",
                "select_healing_model",
            }, k
            option = {
                "select_charging_unit": "complete_charge_phase",
                "select_shooting_unit": "complete_shooting_phase",
            }.get(k, r.options[0].option_id)
            status = s.submit_option(
                request_id=r.request_id, result_id=f"stage-{i}", option_id=option
            )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    raise AssertionError("Missing Command or Movement window")


def _removed(s: LocalGameSession) -> set[str]:
    state = s.lifecycle.state
    assert state
    assert state.battlefield_state
    return set(state.battlefield_state.removed_model_ids)


def _rolls(s: LocalGameSession) -> list[int]:
    values: list[int] = []
    for e in events(s.lifecycle, "dice_rolled"):
        die = payload_object(e.payload)
        if payload_object(die["spec"])["roll_type"] == revival.ROLL:
            raw = die["values"]
            assert isinstance(raw, list)
            assert len(raw) == 1
            assert isinstance(raw[0], int)
            values.append(raw[0])
    return values


def _offer(s: LocalGameSession, casualties: int = 4) -> DecisionRequest:
    request = begin(s)
    assert request.decision_type == revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE
    assert request.actor_id == "player-a"
    assert [o.option_id for o in request.options] == ["decline", "return"]
    data = payload_object(request.payload)
    assert data["source_rule_id"] == "40k-app:v1008:chaos-daemons:infernal-enrapturess:" + RULE
    assert data["target_unit_instance_id"] == ATTACHED
    assert len(_removed(s)) == casualties
    assert data["eligible_revival_model_ids"] == sorted(_removed(s))
    assert _rolls(s) == []
    return request


def _finish(s: LocalGameSession, choice: DecisionRequest) -> None:
    assert begin(s).decision_type == "select_movement_unit"
    state = s.lifecycle.state
    assert state
    assert state.active_player_id == "player-a"
    assert state.battle_round == 2
    records = s.lifecycle.decision_controller.records
    assert [
        r.request
        for r in records
        if r.request.decision_type == revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE
    ] == [choice]
    snapshot = s.lifecycle.to_payload()
    assert revival.current_offer(state, s.lifecycle.decision_controller, choice) is None
    with pytest.raises(GameLifecycleError, match="request_id does not match pending request"):
        s.submit_option(request_id=choice.request_id, result_id="expired", option_id="return")
    assert s.lifecycle.to_payload() == snapshot
    assert_replay(s)


def test_decline_preserves_all_losses_and_does_not_roll() -> None:
    s, _ = _open()
    choice = _offer(s)
    before = _removed(s)
    for viewer in ("player-a", "player-b"):
        visible = s.view(viewer_player_id=viewer)["pending_decision"]
        assert visible
        assert visible["decision_type"] == "select_command_bodyguard_revival"
        assert visible["actor_id"] == "player-a"
        assert [o["option_id"] for o in visible["options"]] == ["decline", "return"]
    snapshot = s.lifecycle.to_payload()
    valid = DecisionResult.for_request(
        request=choice, result_id="refuse-drift", selected_option_id="return"
    )
    for bad in (
        replace(valid, actor_id="player-b"),
        replace(valid, payload={"amount": 3}),
        replace(valid, selected_option_id="reroll"),
    ):
        assert s.lifecycle.submit_decision(bad).status_kind is LifecycleStatusKind.INVALID
        assert s.lifecycle.to_payload() == snapshot
    s = resume(s)
    choose(s, "decline", result_id="decline-alignment")
    assert _removed(s) == before
    assert _rolls(s) == []
    _finish(s, choice)


@pytest.mark.parametrize(
    ("seed", "casualties", "die", "returns"),
    [("01", 4, 1, 1), ("06", 5, 4, 2), ("03", 6, 6, 3), ("02", 2, 5, 2)],
    ids=["one", "two", "three", "excess"],
)
def test_return_bodyguards(seed: str, casualties: int, die: int, returns: int) -> None:
    s, placements = _open(seed=seed)
    choice = _offer(s, casualties)
    before = _removed(s)
    s = resume(s)
    r = choose(s, "return", result_id="use-alignment")
    assert r.decision_type == "select_healing_model"
    (d6,) = _rolls(s)
    expected = (d6 + 1) // 2
    assert d6 == die
    effect = healing_effect_from_request(request=r)
    assert effect.amount == expected
    assert effect.source_rule_id == payload_object(choice.payload)["source_rule_id"]
    assert effect.target_unit_instance_id == ATTACHED
    returned: set[str] = set()
    for i in range(returns):
        if i == 0:
            s = resume(s)
        r = begin(s)
        assert r.actor_id == "player-a"
        model = sorted(before - returned)[0]
        if len(before - returned) == 1:
            proposal = r
        else:
            assert r.decision_type == "select_healing_model"
            models = {
                payload_object(o.payload)["model_instance_id"]: o.option_id for o in r.options
            }
            assert set(models) == before - returned
            proposal = choose(s, models[model], result_id=f"model-{i}")
        assert proposal.decision_type == "submit_healing_revival_placement"
        if i == 0:
            s = resume(s)
        pose = placements[model]
        if i == 0 and seed == "03":
            unchanged = s.lifecycle.to_payload()
            bad = s.submit_parameterized_payload(
                request_id=proposal.request_id,
                result_id="outside",
                payload=revival_proposal(proposal, pose, Pose.at(1, 1)),
            )
            assert bad.status_kind is LifecycleStatusKind.INVALID
            assert s.lifecycle.to_payload() == unchanged
        status = s.submit_parameterized_payload(
            request_id=proposal.request_id,
            result_id=f"place-{i}",
            payload=revival_proposal(proposal, pose, pose.pose),
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
        if seed == "01" and i == 0:
            saved = s.lifecycle.to_payload()
            assert GameLifecycle.from_payload(saved).to_payload() == saved
            altered = s.lifecycle.to_payload()
            alternate = next(
                option
                for option in r.options
                if payload_object(option.payload)["model_instance_id"] != model
            )
            other = DecisionResult.for_request(
                request=r, result_id="model-0", selected_option_id=alternate.option_id
            )
            decisions = altered["decisions"]
            (original,) = [
                rec for rec in decisions["records"] if rec["result"]["result_id"] == "model-0"
            ]
            (event,) = [
                e
                for e in decisions["event_log"]
                if e["event_type"] == "decision_recorded" and e["payload"] == original
            ]
            original["result"] = other.to_payload()
            event["payload"] = validate_json_value(original)
            with pytest.raises(
                GameLifecycleError, match="Healing restoration selected a different model"
            ):
                GameLifecycle.from_payload(altered)
            assert s.lifecycle.to_payload() == saved
        returned.add(model)
        assert _removed(s) == before - returned
        assert _rolls(s) == [d6]
        state = s.lifecycle.state
        assert state
        assert state.battlefield_state
        assert state.battlefield_state.model_placement_by_id(model) == pose
    _finish(s, choice)


@pytest.mark.parametrize(
    ("attached", "shoot"), [(True, False), (False, True)], ids=["full", "not-leading"]
)
def test_unavailable(attached: bool, shoot: bool) -> None:
    s, placements = _open(attached, shoot)
    assert begin(s).decision_type == "select_movement_unit"
    assert bool(_removed(s)) is shoot
    assert _removed(s) <= set(placements)
    assert _rolls(s) == []
    assert all(
        d.request.decision_type != revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE
        for d in s.lifecycle.decision_controller.records
    )
    assert_replay(s)
