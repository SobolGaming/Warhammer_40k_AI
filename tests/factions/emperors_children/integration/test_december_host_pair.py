"""December P09. Native Advance and Fight permissions for opposing detachments."""

from copy import deepcopy
from dataclasses import replace

import pytest

from tests.charge_target_selection_helpers import choose_charge_targets
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import (
    PLAYERS,
    submit_standard_smoke_decision,
)
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section12_fixtures import declare, submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import DetachmentDefinition
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, validate_roster_legality
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.movement_proposals import ProposalKind
from warhammer40k_core.engine.phase import (
    BattlePhase,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_mercurial_host_ir_support_2026_27 as host,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

MARTIAL = "000010015005"
A = "court-a:fulgrim"
B = "court-b:fulgrim"


def paired_session() -> LocalGameSession:
    catalog, geometry = mfm_2026_12.roster_catalog("court-of-slaughter")
    faction = mfm_2026_12.source_package().faction_by_id("emperors-children")
    pair = ("mercurial-host", "coterie-of-the-conceited")
    rules = tuple(next(d for d in faction.detachments if d.detachment_id == name) for name in pair)
    assert tuple(d.detachment_point_cost for d in rules) == (2, 3)
    catalog = replace(
        catalog,
        detachments=(
            *catalog.detachments,
            *(
                DetachmentDefinition(
                    detachment_id=d.detachment_id,
                    canonical_detachment_id=d.detachment_id,
                    name=d.name,
                    faction_id="emperors-children",
                    detachment_point_cost=d.detachment_point_cost,
                    force_disposition_ids=d.allowed_force_disposition_ids,
                    source_ids=(d.source_id,),
                )
                for d in rules
            ),
        ),
    )
    from warhammer40k_core.engine.missions import current_tournament_mission_pack

    LAYOUT = "reconnaissance-vs-priority-assets-layout-2"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id=f"mission-{LAYOUT}",
        terrain_layout_id=LAYOUT,
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="priority-assets",
    )
    base = player_army_list_from_json_bytes(mfm_2026_12.roster_bytes("court-of-slaughter"))
    (fulgrim,) = (u for u in base.units if u.selection.unit_selection_id == "fulgrim")
    assert fulgrim.declared_points == 315
    requests: list[ArmyMusterRequest] = []
    for player, name, disposition in zip(
        PLAYERS, pair, ("reconnaissance", "priority-assets"), strict=True
    ):
        roster = replace(
            base,
            army_list_id="december-" + name,
            units=(fulgrim,),
            declared_total_points=315,
            force_disposition_id=disposition,
            detachment_selection=replace(
                base.detachment_selection, detachment_ids=(name,), enhancement_ids=()
            ),
            attachment_declarations=(),
            enhancement_assignments=(),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        r = army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=roster,
            army_id=f"court-{player[-1]}",
            player_id=player,
            points_source_package=mfm_2026_12.source_package(),
        )
        assert r.roster_legality_required
        bill = calculate_mfm_army_points(catalog=catalog, request=r)
        assert bill.total_points == 315
        assert bill.matches_roster_points(r)
        assert validate_roster_legality(
            catalog=catalog, request=r, model_geometries=geometry
        ).is_legal
        (price,) = r.unit_points
        stale = replace(r, unit_points=(replace(price, points=314),))
        assert not validate_roster_legality(
            catalog=catalog, request=stale, model_geometries=geometry
        ).is_legal
        requests.append(r)
    config = GameConfig(
        game_id="december-host-pair",
        private_rng_seed="c7" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(requests),
        player_ids=PLAYERS,
        turn_order=PLAYERS,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=geometry,
        mission_setup=mission,
    )
    session = LocalGameSession()
    session.start(config)
    return session


def verify_views_and_replay(session: LocalGameSession, artifact_id: str) -> None:
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for player in PLAYERS:
        view = session.view(viewer_player_id=player)
        assert view["viewer_player_id"] == player
        assert restored.view(viewer_player_id=player) == view
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id=artifact_id)).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]


def live(s: LocalGameSession) -> GameState:
    state = s.lifecycle.state
    assert state is not None
    return state


def deployment_pose(_i: int, player: str, _model: str) -> Pose:
    return Pose.at(2.6, 51 if player == "player-a" else 9.3)


def next_request(s: LocalGameSession) -> DecisionRequest:
    r = s.advance_until_decision_or_terminal().decision_request
    assert r is not None
    return r


def advance_branch(s: LocalGameSession, p: DecisionRequest) -> None:
    (effect,) = (
        e
        for e in live(s).persisting_effects
        if e.source_rule_id == host.QUICKSILVER_GRACE_SOURCE_RULE_ID
    )
    assert effect.owner_player_id == "player-a"
    assert effect.target_unit_instance_ids == (A,)
    start = deepcopy(s.lifecycle.to_payload())
    branch = LocalGameSession(GameLifecycle.from_payload(deepcopy(start)))
    assert next_request(branch) == p
    branch.submit_option(request_id=p.request_id, result_id="fork-advance", option_id="advance")
    r = next_request(branch)
    if p.actor_id == "player-b":
        assert r.decision_type == "submit_movement_proposal", r.decision_type
        assert s.lifecycle.to_payload() == start
        return
    assert r.actor_id == "player-a"
    assert r.decision_type == "select_dice_reroll"
    data = payload_object(r.payload)
    assert data["roll_type"] == "advance_roll"
    assert data["allowed_selections"] == [[0]]
    perm = payload_object(data["permission"])
    assert perm["owning_player_id"] == p.actor_id
    assert perm["timing_window"] == "after_advance_roll"
    assert host.QUICKSILVER_GRACE_SOURCE_RULE_ID in payload_text(perm["source_id"])
    assert [o.option_id for o in r.options] == ["decline", "reroll:0"]
    saved = branch.lifecycle.to_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        branch.submit_option(request_id=r.request_id, result_id="wrong-die", option_id="reroll:1")
    assert branch.lifecycle.to_payload() == saved
    for choice in ("decline", "reroll:0"):
        g = LocalGameSession(GameLifecycle.from_payload(deepcopy(saved)))
        assert next_request(g) == r
        g.submit_option(request_id=r.request_id, result_id="host-choice", option_id=choice)
        assert next_request(g).decision_type == "submit_movement_proposal"
        artifact = ReplayArtifact.capture(
            artifact_id="advance-" + choice,
            initial_lifecycle_payload=start,
            final_lifecycle=g.lifecycle,
        )
        replay = ReplayRunner.from_payload(artifact.to_payload()).run()
        assert replay.reproduced_exactly, replay.diagnostics
        assert replay.reproduced_decision_count == 2
        print(
            "ADVANCE",
            choice,
            replay.reproduced_decision_count,
            replay.final_event_log_hash,
            flush=True,
        )
    assert s.lifecycle.to_payload() == start


def use_martial(s: LocalGameSession, p: DecisionRequest) -> None:
    assert live(s).current_battle_phase == BattlePhase.FIGHT
    assert p.actor_id == "player-b"
    allowed = [o.option_id for o in p.options if MARTIAL in o.option_id]
    assert allowed == ["use-stratagem:" + MARTIAL + ":target:" + B]
    before = s.to_persistence_payload()
    cp = live(s).command_point_total("player-b")
    assert cp >= 1
    with pytest.raises(DecisionError, match="finite action space"):
        s.submit_option(
            request_id=p.request_id, result_id="wrong-target", option_id=allowed[0].replace(B, A)
        )
    assert s.to_persistence_payload() == before
    other = LocalGameSession(GameLifecycle.from_payload(deepcopy(s.lifecycle.to_payload())))
    assert next_request(other) == p
    decline = other.submit_option(
        request_id=p.request_id, result_id="skip", option_id="decline_stratagem_window"
    )
    assert decline.status_kind not in (LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED)
    assert live(other).command_point_total("player-b") == cp
    assert not any(MARTIAL in e.source_rule_id for e in live(other).persisting_effects)
    res = s.submit_option(request_id=p.request_id, result_id="martial", option_id=allowed[0])
    assert res.status_kind not in (LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED)
    current = next_request(s)
    if current.decision_type == "select_stratagem_cost_modifier_option":
        s.submit_option(
            request_id=current.request_id, result_id="full-cost", option_id="decline_discount"
        )
        current = next_request(s)
    assert live(s).command_point_total("player-b") == cp - 1
    assert not any(MARTIAL in o.option_id for o in current.options)
    (grant,) = (e for e in live(s).persisting_effects if MARTIAL in e.source_rule_id)
    assert grant.owner_player_id == "player-b"
    assert grant.target_unit_instance_ids == (B,)
    assert grant.expiration.expiration_kind == "end_phase"
    assert grant.expiration.phase == "fight"
    print("GRANT", grant.source_rule_id, grant.expiration, flush=True)


def test_mercurial_advance_and_coterie_fight() -> None:
    observers: set[str] = set()
    s = paired_session()
    for i in range(140):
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

        if kind == "select_movement_action" and state.battle_round == 1:
            advance_branch(s, p)
            assert p.actor_id is not None
            observers.add(p.actor_id)
            res = choose("normal_move")
        elif any(MARTIAL in v for v in opts):
            assert observers == {"player-a", "player-b"}
            use_martial(s, p)
            combat_rolls(s, i)
            verify_views_and_replay(s, "host-and-coterie")
            print(
                "FINAL",
                len(s.lifecycle.decision_controller.records),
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
            # Four measured moves leave a legal charge lane beside the western ruins.
            dy = {1: 9 if a else 0.2, 2: 11.2 if a else 14, 3: 0.2}[state.battle_round]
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
        elif kind == "submit_faction_rule_battle_round_quantity":
            res = s.submit_parameterized_payload(
                request_id=p.request_id,
                result_id="pledge:" + p.request_id,
                payload={"submission_kind": kind, "quantity": 1},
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
    # The ruin blocks base contact. Leave a 0.95 inch gap within Engagement Range.
    dy = target.pose.position.y - m.pose.position.y - 130 / 25.4 - 0.95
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


def combat_rolls(s: LocalGameSession, i: int) -> None:
    from tests.support.section12_fixtures import finite_default

    fighters: set[str] = set()
    seen: list[str] = []
    for n in range(i + 1, i + 120):
        status = s.advance_until_decision_or_terminal()
        p = status.decision_request
        assert p is not None
        kind = p.decision_type
        if live(s).current_battle_phase != BattlePhase.FIGHT:
            assert not any(MARTIAL in e.source_rule_id for e in live(s).persisting_effects)
            assert fighters == {"player-a", "player-b"}
            assert seen[:2] == ["reroll:0", "decline"]
            assert any(
                e.source_rule_id == host.QUICKSILVER_GRACE_SOURCE_RULE_ID
                for e in live(s).persisting_effects
            )
            print("EXPIRED", kind, len(seen), flush=True)
            return
        assert not any(MARTIAL in o.option_id for o in p.options)
        if kind == "select_dice_reroll":
            source = payload_text(payload_object(p.payload)["source_rule_id"])
            roll = payload_text(payload_object(p.payload)["roll_type"])
            eligible = MARTIAL in source
            choice = "decline"
            if eligible:
                assert p.actor_id == "player-b"
                assert roll == "attack_sequence.hit"
                if not seen:
                    choice = "reroll:0"
                seen.append(choice)
            result = s.submit_option(
                request_id=p.request_id, result_id=f"combat:{n}", option_id=choice
            )
        elif kind == "use_stratagem":
            result = s.submit_option(
                request_id=p.request_id,
                result_id=f"combat:{n}",
                option_id="decline_stratagem_window",
            )
        elif kind == "submit_melee_declaration":
            assert p.actor_id in ("player-a", "player-b")
            fighters.add(p.actor_id)
            target = B if p.actor_id == "player-a" else A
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
                if target not in targets:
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
                        "target_allocations": [{"target_unit_instance_id": target}],
                    }
                )
            assert primary
            assert extra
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
    raise AssertionError("Fight phase did not expire")
