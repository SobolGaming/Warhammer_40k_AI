from copy import deepcopy

import pytest

from tests.charge_target_selection_helpers import choose_charge_targets
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import submit_standard_smoke_decision
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section12_fixtures import declare, submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.movement_proposals import ProposalKind
from warhammer40k_core.engine.phase import (
    BattlePhase,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose

from .december_permissions import (
    court_session,
    live,
    verify_views_and_replay,
)


def deployment_pose(_i: int, player: str, _model: str) -> Pose:
    return Pose.at(2.6, 51 if player == "player-a" else 9.3)


def fork_aura(session: LocalGameSession, q: DecisionRequest) -> None:
    # Reuse the deployment prefix for the two alternate Charge choices.
    start = deepcopy(session.lifecycle.to_payload())
    actor = "player-b"
    source = "court-b:fulgrim"
    assert q.actor_id == actor
    cp = live(session).command_point_total(actor)

    def options(r: DecisionRequest) -> list[str]:
        return [o.option_id for o in r.options]

    [opt] = [v for v in options(q) if "000010655006" in v]
    assert opt.endswith(source)

    def submit(g: LocalGameSession, r: DecisionRequest, v: str) -> None:
        status = g.submit_option(
            request_id=r.request_id, result_id="aura:" + r.request_id, option_id=v
        )
        assert status.status_kind not in (
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        )

    def request(g: LocalGameSession) -> DecisionRequest:
        r = g.advance_until_decision_or_terminal().decision_request
        assert r is not None
        return r

    g = LocalGameSession(GameLifecycle.from_payload(deepcopy(start)))
    assert request(g) == q
    with pytest.raises(DecisionError, match="finite action space"):
        submit(g, q, opt.replace("court-b", "court-a"))
    assert g.lifecycle.to_payload() == start
    submit(g, q, opt)
    assert live(g).command_point_total(actor) == cp - 1
    r = request(g)
    assert r.decision_type == "select_charging_unit"
    submit(g, r, source)
    roll = request(g)
    assert roll.decision_type == "select_dice_reroll"
    assert options(roll) == ["decline", "reroll:0,1"]
    payload = payload_object(roll.payload)
    assert payload["roll_type"] == "charge_roll"
    assert payload["allowed_selections"] == [[0, 1]]
    permission = payload_object(payload["permission"])
    assert permission["owning_player_id"] == actor
    assert permission["component_selection_policy"] == "whole_roll"
    assert permission["timing_window"] == "after_charge_roll"
    assert "court-of-the-phoenician:000010655006:" in payload_text(permission["source_id"])
    assert payload_object(payload["charge_context"])["unit_instance_id"] == source
    pending = g.lifecycle.to_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        submit(g, roll, "reroll:0")
    assert g.lifecycle.to_payload() == pending
    for choice in options(roll):
        branch = LocalGameSession(GameLifecycle.from_payload(deepcopy(pending)))
        assert request(branch) == roll
        submit(branch, roll, choice)
        nxt = request(branch)
        assert nxt.decision_type == "select_charge_targets", nxt.decision_type
        artifact = ReplayArtifact.capture(
            artifact_id="aura-" + choice,
            initial_lifecycle_payload=start,
            final_lifecycle=branch.lifecycle,
        )
        replay = ReplayRunner.from_payload(artifact.to_payload()).run()
        assert replay.reproduced_exactly, replay.diagnostics
        assert replay.reproduced_decision_count == 3
        print(
            "AURA",
            choice,
            replay.reproduced_decision_count,
            replay.final_event_log_hash,
            flush=True,
        )
    assert session.lifecycle.to_payload() == start


def test_court_charge_and_fight_permissions() -> None:
    cp: int | None = None
    aura = False
    s = court_session(warlords_only=True)
    for i in range(69):
        status = s.advance_until_decision_or_terminal()
        p = status.decision_request
        assert p is not None
        state = live(s)
        a = p.actor_id == "player-a"
        kind = p.decision_type
        opts = [o.option_id for o in p.options]

        def choose(
            value: str, s: LocalGameSession = s, p: DecisionRequest = p, i: int = i
        ) -> LifecycleStatus:
            return s.submit_option(request_id=p.request_id, result_id=f"court:{i}", option_id=value)

        if (
            kind == "use_stratagem"
            and not a
            and state.battle_round == 2
            and any("000010655006" in v for v in opts)
            and not aura
        ):
            fork_aura(s, p)
            aura = True
        if any("000010655003" in v for v in opts):
            assert aura
            assert state.current_battle_phase is BattlePhase.FIGHT
            assert p.actor_id == "player-b"
            only = [v for v in opts if "000010655003" in v]
            assert only == ["use-stratagem:000010655003:target:court-b:fulgrim"]
            cp = state.command_point_total("player-b")
            assert cp >= 2
            saved = s.to_persistence_payload()
            with pytest.raises(DecisionError, match="finite action space"):
                choose(only[0].replace("court-b", "court-a"))
            assert s.to_persistence_payload() == saved
            res = choose("decline_stratagem_window")
            assert res.status_kind not in (
                LifecycleStatusKind.INVALID,
                LifecycleStatusKind.UNSUPPORTED,
            )
            assert live(s).command_point_total("player-b") == cp
            assert not live(s).stratagem_use_records
            s = LocalGameSession.from_persistence_payload(saved)
            res = choose(only[0], s)
        elif kind == "select_stratagem_cost_modifier_option":
            assert cp is not None
            assert sorted(opts) == ["decline_discount", "use_discount"]
            saved = s.to_persistence_payload()
            for choice, spent in (("decline_discount", 2), ("use_discount", 1)):
                s = LocalGameSession.from_persistence_payload(saved)
                assert s.to_persistence_payload() == saved
                res = choose(choice, s)
                assert res.status_kind not in (
                    LifecycleStatusKind.INVALID,
                    LifecycleStatusKind.UNSUPPORTED,
                )
                (record,) = live(s).stratagem_use_records
                assert record.command_point_cost == spent
                assert bool(record.command_point_modifier_ids) == (spent == 1)
                assert live(s).command_point_total("player-b") == cp - spent
                print("CP", cp, spent, choice, flush=True)
            i = combat_rolls(s, i)
            verify_views_and_replay(s, "pride-rolls")
            print(
                "EXACT",
                i + 1,
                payload_object(s.to_persistence_payload())["event_log_hash"],
                flush=True,
            )
            return
        elif (
            kind == "submit_movement_proposal"
            and payload_object(payload_object(p.payload)["proposal_request"])["proposal_kind"]
            == "charge_move"
        ):
            res = charge(s, p)
        elif kind == "submit_deployment_placement":
            res = s.submit_parameterized_payload(
                request_id=p.request_id,
                result_id=f"court:{i}",
                payload=deployment_placement_payload_for_request(
                    s.lifecycle,
                    request=p,
                    pose_factory=deployment_pose,
                ),
            )
        elif kind == "select_movement_action":
            res = choose("normal_move")
        elif (
            kind == "submit_movement_proposal"
            and payload_object(payload_object(p.payload)["proposal_request"])["phase"] == "fight"
        ):
            res = submit_move(s)
        elif kind == "submit_melee_declaration":
            res = declare(s, attack=False)
        elif kind == "select_fight_activation" or kind == "select_fight_activation_ability":
            res = choose(opts[0])
        elif kind == "submit_movement_proposal":
            dy = {1: 12 if a else 0.2, 2: 8.2 if a else 13, 3: 0.2}[state.battle_round]
            res = submit_default_movement_proposal_if_pending(
                s.lifecycle, status, result_id=f"court:{i}", dx=0.0, dy=-dy if a else dy
            )
        elif kind == "select_charging_unit" and len(opts) > 1:
            res = choose(next(v for v in opts if v.endswith(":fulgrim")))
        elif kind == "select_charge_targets":
            res = choose_charge_targets(
                s.lifecycle,
                request=p,
                target_ids=("court-b:fulgrim" if a else "court-a:fulgrim",),
                result_id=f"court:{i}",
            )
        elif is_select_next_sequencing_participant_request(p):
            res = choose(opts[0])
        else:
            res = submit_standard_smoke_decision(s, status, p)
        if res.status_kind in (LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED):
            print(res.message, str(res.payload)[:450], flush=True)
            raise AssertionError(kind)
    raise AssertionError("unreached")


def charge(s: LocalGameSession, p: DecisionRequest) -> LifecycleStatus:
    state = live(s)
    source = "court-b:fulgrim"
    enemy = "court-a:fulgrim"
    assert state.battlefield_state is not None
    (m,) = state.battlefield_state.unit_placement_by_id(source).model_placements
    (target,) = state.battlefield_state.unit_placement_by_id(enemy).model_placements
    dy = target.pose.position.y - m.pose.position.y - 130 / 25.4
    move = ChargeMoveProposal(
        proposal_request_id=p.request_id,
        proposal_kind=ProposalKind.CHARGE_MOVE,
        unit_instance_id=source,
        movement_phase_action="charge_move",
        movement_mode=MovementMode.CHARGE,
        charge_target_unit_instance_ids=(enemy,),
        witness=PathWitness.for_paths(
            (
                (
                    m.model_instance_id,
                    (
                        m.pose,
                        Pose.at(2.6, m.pose.position.y + dy / 2),
                        Pose.at(2.6, m.pose.position.y + dy),
                    ),
                ),
            )
        ),
    )
    return s.submit_parameterized_payload(
        request_id=p.request_id,
        result_id="court-move",
        payload=validate_json_value(move.to_payload()),
    )


def combat_rolls(s: LocalGameSession, i: int) -> int:
    from tests.support.section12_fixtures import finite_default

    seen: set[str] = set()
    for n in range(i + 1, i + 120):
        status = s.advance_until_decision_or_terminal()
        p = status.decision_request
        assert p is not None
        kind = p.decision_type
        if kind == "select_dice_reroll":
            source = payload_text(payload_object(p.payload)["source_rule_id"])
            roll = payload_text(payload_object(p.payload)["roll_type"])
            print("PERMISSION", source, roll, flush=True)
            eligible = "000010655003" in source
            choice = "decline"
            if eligible:
                assert p.actor_id == "player-b"
                assert roll in {"attack_sequence.hit", "attack_sequence.wound"}
                if roll == "attack_sequence.hit" and roll not in seen:
                    choice = "reroll:0"
                seen.add(roll)
            result = s.submit_option(
                request_id=p.request_id, result_id=f"combat:{n}", option_id=choice
            )
            if len(seen) == 2:
                assert result.status_kind not in (
                    LifecycleStatusKind.INVALID,
                    LifecycleStatusKind.UNSUPPORTED,
                )
                return n
        elif kind == "use_stratagem":
            result = s.submit_option(
                request_id=p.request_id,
                result_id=f"combat:{n}",
                option_id="decline_stratagem_window",
            )
        elif kind == "submit_melee_declaration":
            from tests.support.section04_fixtures import weapon_rows
            from tests.support.section12_fixtures import melee_payload

            payload = payload_object(melee_payload(p, attack=False))
            declarations = payload["declarations"]
            assert isinstance(declarations, list)
            primary = False
            extra: set[str] = set()
            for r in weapon_rows(p):
                targets = r["engaged_target_unit_instance_ids"]
                assert isinstance(targets, list)
                if "court-a:fulgrim" not in targets:
                    continue
                if r["is_extra_attacks"]:
                    if payload_text(r["weapon_instance_id"]) in extra:
                        continue
                    extra.add(payload_text(r["weapon_instance_id"]))
                elif primary:
                    continue
                else:
                    primary = True
                declarations.append(
                    {
                        "attacker_model_instance_id": r["model_instance_id"],
                        "wargear_id": r["wargear_id"],
                        "weapon_profile_id": r["weapon_profile_id"],
                        "weapon_instance_id": payload_text(r["weapon_instance_id"]),
                        "selected_weapon_ability_ids": [],
                        "target_allocations": [{"target_unit_instance_id": "court-a:fulgrim"}],
                    }
                )
            assert primary
            assert extra
            print("MELEE", payload["declarations"], flush=True)
            result = s.submit_parameterized_payload(
                request_id=p.request_id, result_id=f"melee:{n}", payload=payload
            )
        elif kind == "submit_movement_proposal":
            result = submit_move(s)
        elif kind == "submit_stratagem_target_proposal":
            result = s.submit_parameterized_payload(
                request_id=p.request_id,
                result_id=f"combat:{n}",
                payload={"submission_kind": "decline_stratagem_window"},
            )
        else:
            finite_default(s)
            continue
        assert result.status_kind not in (
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        ), result.message
    raise AssertionError("Missing native Hit or Wound offer")
