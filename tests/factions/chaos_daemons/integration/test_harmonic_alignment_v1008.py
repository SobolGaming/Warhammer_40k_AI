"""December owner Command abilities after actual shooting and casualty allocation."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import (
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config, events, exact_restore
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
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.healing import healing_effect_from_request
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

PROFILE = "000001589:infernal-enrapturess"
RULE = "000001589:harmonic-alignment"
ATTACHED = "attached-unit:army-alpha:claws"


def _unit(key: str, points: int, *profiles: tuple[str, int]) -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        declared_points=points,
        selection=UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=profiles[0][0].split(":")[0],
            model_profile_selections=tuple(ModelProfileSelection(p, n) for p, n in profiles),
        ),
    )


def _config(attached: bool, seed: str) -> GameConfig:
    base = december_config()
    original = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    cavalry = player_army_list_from_json_bytes(
        prices.roster_bytes("cavalcade-shadow-bloodthirster")
    )
    assert original.warlord_selection
    leader = _unit("harp", 60, (PROFILE, 1))
    guard = _unit("claws", 90, ("000001142:alluress", 1), ("000001142:daemonettes", 9))
    (monster,) = (u for u in cavalry.units if u.selection.unit_selection_id == "belakor")
    enemies = (monster,)
    ours = replace(
        original,
        units=(leader, guard),
        declared_total_points=150,
        detachment_selection=replace(original.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(AttachmentDeclaration("harp", "claws"),) if attached else (),
        warlord_selection=replace(
            original.warlord_selection, unit_selection_id="harp", model_profile_id=PROFILE
        ),
    )
    theirs = replace(
        cavalry,
        units=enemies,
        declared_total_points=sum(u.declared_points for u in enemies),
        detachment_selection=replace(cavalry.detachment_selection, enhancement_ids=()),
        enhancement_assignments=(),
        attachment_declarations=(),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=base.army_catalog, army_list=roster, army_id=aid, player_id=pid
        )
        for roster, aid, pid in (
            (ours, "army-alpha", "player-a"),
            (theirs, "army-beta", "player-b"),
        )
    )
    return replace(base, private_rng_seed=seed * 32, army_muster_requests=requests)


def _open(
    attached: bool = True, shoot: bool = True, *, seed: str = "01"
) -> tuple[LocalGameSession, dict[str, ModelPlacement]]:
    life, units = formation_model_scene(
        config=_config(attached, seed),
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


def _resume(s: LocalGameSession) -> LocalGameSession:
    checkpoint = s.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    assert begin(restored) == begin(s)
    return restored


def _replay(s: LocalGameSession) -> None:
    exact_restore(s.lifecycle)
    assert (
        ReplayRunner.from_payload(s.replay_artifact(artifact_id="harmonic"))
        .run()
        .reproduced_exactly
    )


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
    _replay(s)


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
    s = _resume(s)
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
    s = _resume(s)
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
            s = _resume(s)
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
            s = _resume(s)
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
    _replay(s)
