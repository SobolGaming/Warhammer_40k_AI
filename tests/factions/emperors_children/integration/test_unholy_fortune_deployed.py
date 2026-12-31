"""Group 350 on a legally deployed December Coterie and Peerless roster pair."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from tests import movement_submission_helpers as m
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import submit_standard_smoke_decision
from tests.factions.emperors_children.december_muster import unholy_fortune_config
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending
from tests.sequential_translation_helpers import leading_first_translation_paths
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import declare_shooting
from tests.support.section04_fixtures import weapon_rows as shooting_rows
from tests.support.section11_fixtures import events
from tests.support.sorcerer_native import native_choice
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import validate_roster_legality
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.phase import (
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose

from .december_permissions import (
    live,
    verify_views_and_replay,
)

OWNER = "3418756fc9e1ada7fbea01b9689997ec9f21de915375f90cb85be5ecad902148"
SOURCE = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:"
    "enhancement:emperors-children:coterie-of-the-conceited:000010014005"
)


def pose(i: int, player: str, model: str) -> Pose:
    if player == "player-b":
        return Pose.at(1.6, 10.6)
    return Pose.at(1.1 + 1.65 * (i % 3), 41 + 1.65 * (i // 3))


def corrupt(value: JsonValue, shooter: str) -> None:
    if isinstance(value, dict):
        if value.get("source_rule_id") == SOURCE and "bearer_model_id" in value:
            value["bearer_model_id"] = shooter
        for x in value.values():
            corrupt(x, shooter)
    elif isinstance(value, list):
        for x in value:
            corrupt(x, shooter)


def reject_bearer(session: LocalGameSession, shooter: str) -> None:
    original = session.lifecycle.to_payload()
    changed = validate_json_value(deepcopy(original))
    corrupt(changed, shooter)
    assert changed != original
    with pytest.raises(GameLifecycleError, match="no enhancement entitlement"):
        GameLifecycle.from_payload(cast(GameLifecyclePayload, changed))
    assert session.lifecycle.to_payload() == original


@pytest.mark.parametrize("spend", ["hit", "wound"])
def test_deploy(spend: str) -> None:
    offers: list[str] = []
    shooter = None
    cfg = unholy_fortune_config()
    own, opponent = cfg.army_muster_requests
    assert own.player_id == "player-a"
    assert opponent.player_id == "player-b"
    (pair,) = own.attachment_declarations
    (enemy,) = opponent.unit_selections
    assert pair.source_unit_selection_id == "lord-kakophonist-1"
    assert pair.bodyguard_unit_selection_id == "noise-marines-1"
    assert enemy.unit_selection_id == "daemon-prince-of-slaanesh"
    lord = f"{own.army_id}:{pair.source_unit_selection_id}"
    guard = f"{own.army_id}:{pair.bodyguard_unit_selection_id}"
    group = f"attached-unit:{guard}"
    prince = f"{opponent.army_id}:{enemy.unit_selection_id}"
    for r in cfg.army_muster_requests:
        bill = calculate_mfm_army_points(catalog=cfg.army_catalog, request=r)
        assert bill.matches_roster_points(r)
        assert r.roster_legality_required
        assert bill.total_points == (250 if r.player_id == "player-a" else 165)
        if r.player_id == "player-a":
            (assignment,) = r.enhancement_assignments
            assert assignment.target_unit_selection_id == "lord-kakophonist-1"
            assert assignment.enhancement_id == "000010014005"
            (price,) = r.enhancement_point_values
            assert price.points == 30
            stale = replace(r, enhancement_point_values=(replace(price, points=29),))
            assert not validate_roster_legality(
                catalog=cfg.army_catalog, request=stale, model_geometries=cfg.model_geometries
            ).is_legal
    s = LocalGameSession()
    s.start(cfg)
    fired: set[str] = set()
    for _ in range(155):
        status = s.advance_until_decision_or_terminal()
        q = status.decision_request
        assert q is not None, status.message
        typ = q.decision_type

        assert live(s).battle_round <= 2
        opts = [o.option_id for o in q.options]
        a = q.actor_id == "player-a"
        if spend == "wound" and typ == "select_catalog_post_shoot_hit_target_effect":
            assert offers == ["hit", "hit", "hit", "wound"]
            assert len(events(s, "dice_result_override_declined")) == 3
            assert len(events(s, "dice_result_overridden")) == 1
            assert shooter is not None
            finish(s, spend, shooter)
            return

        def choose(v: str, s: LocalGameSession = s, q: DecisionRequest = q) -> LifecycleStatus:
            return s.submit_option(
                request_id=q.request_id, result_id="native:" + q.request_id, option_id=v
            )

        if typ == "submit_deployment_placement":
            res = s.submit_parameterized_payload(
                request_id=q.request_id,
                result_id="native:" + q.request_id,
                payload=deployment_placement_payload_for_request(
                    s.lifecycle, request=q, pose_factory=pose
                ),
            )
        elif typ == "submit_faction_rule_battle_round_quantity":
            res = s.submit_parameterized_payload(
                request_id=q.request_id,
                result_id="native:" + q.request_id,
                payload={"submission_kind": typ, "quantity": 1},
            )
        elif typ == "select_movement_unit":
            res = choose(group if a else prince)
        elif typ == "select_movement_action":
            res = choose("normal_move" if live(s).battle_round == 1 else "remain_stationary")
        elif typ == "submit_movement_proposal" and a:
            board = live(s).battlefield_state
            assert board is not None
            paths: list[tuple[str, tuple[Pose, ...]]] = []
            for uid in (lord, guard):
                for obj in board.unit_placement_by_id(uid).model_placements:
                    origin = obj.pose
                    paths.append(
                        (
                            obj.model_instance_id,
                            (
                                origin,
                                Pose.at(origin.position.x, origin.position.y - 2.9),
                                Pose.at(origin.position.x, origin.position.y - 5.8),
                            ),
                        )
                    )
            witness = PathWitness.for_paths(
                leading_first_translation_paths(tuple(paths), dx=0.0, dy=-5.8)
            )
            res = m.submit_movement_proposal(
                s.lifecycle,
                request=q,
                result_id="native:" + q.request_id,
                unit_instance_id=group,
                movement_phase_action=MovementPhaseActionKind("normal_move"),
                movement_mode=MovementMode.NORMAL,
                witness=witness,
            )
        elif typ == "submit_movement_proposal":
            res = submit_default_movement_proposal_if_pending(
                s.lifecycle,
                status,
                result_id="native:" + q.request_id,
                dx=0.0,
                dy=7.0,
            )
        elif (
            typ == "select_shooting_unit" and live(s).battle_round == 2 and q.actor_id not in fired
        ):
            assert q.actor_id is not None
            fired.add(q.actor_id)
            res = choose(group if a else prince)
        elif typ == "select_shooting_type":
            res = choose("normal")
        elif typ == "submit_shooting_declaration":
            rows = shooting_rows(q)

            row = next(
                v
                for v in rows
                if v["weapon_profile_id"]
                == (
                    "000004088:sonic-blaster:standard"
                    if a
                    else "000004086:infernal-cannon:standard"
                )
            )
            declare_shooting(s, q, [row], [prince if a else group])
            shooter = payload_text(row["model_instance_id"]) if a else shooter
            continue
        elif typ == "select_dice_result_override":
            data = payload_object(q.payload)
            assert q.actor_id == "player-a"
            assert data["unit_id"] == group
            assert data["model_id"] == shooter
            assert opts == ["decline", "use"]
            owner = payload_object(data["enhancement_override"])
            state = live(s)
            army = state.army_definition_for_player("player-a")
            assert army is not None
            assert shooter is not None
            (bearer,) = army.unit_by_id(lord).own_model_ids()
            assert shooter in army.unit_by_id(guard).own_model_ids()
            assert bearer != shooter
            assert owner["bearer_model_id"] == bearer
            assert owner["enhancement_id"] == "000010014005"
            assert owner["source_rule_id"] == SOURCE
            roll = payload_text(data["roll_type"])
            assert owner["battle_round"] == state.battle_round == 2
            assert (
                owner["turn_player_id"]
                == state.active_player_id
                == ("player-b" if roll == "save" else "player-a")
            )
            assert payload_object(data["roll_state"])["current_total"] != 6
            if not offers:
                before = s.lifecycle.to_payload()
                with pytest.raises(GameLifecycleError, match="does not own"):
                    s.submit_viewer_option(
                        viewer=ViewerContext.for_player("player-b"),
                        request_id=q.request_id,
                        option_id="use",
                        result_id="foreign",
                    )
                assert s.lifecycle.to_payload() == before
            offers.append(roll)
            use = roll in (spend, "save")
            print("OFFER", spend, roll, data["roll_id"], owner["turn_player_id"], use, flush=True)
            res = choose("use" if use else "decline")
            assert res.status_kind not in (
                LifecycleStatusKind.INVALID,
                LifecycleStatusKind.UNSUPPORTED,
            )
            if use:
                receipt = events(s, "dice_result_overridden")[-1]
                assert receipt["enhancement_override"] == owner
                updated = payload_object(receipt["updated_roll_state"])
                assert (
                    updated["original_result"]
                    == payload_object(data["roll_state"])["original_result"]
                )
                assert updated["current_total"] == 6
            if roll == "save":
                assert offers == ["hit", "save"]
                assert len(events(s, "dice_result_overridden")) == 2
                finish(s, spend, shooter)
                return
            if len(offers) == 1:
                saved = s.to_persistence_payload()
                s = LocalGameSession.from_persistence_payload(saved)
                assert s.to_persistence_payload() == saved
        elif typ == "select_damage_allocation_model":
            res = choose(shooter if shooter in opts else opts[0])
        elif is_select_next_sequencing_participant_request(q):
            res = choose(opts[0])
        elif live(s).stage == GameLifecycleStage.BATTLE:
            native_choice(s)
            continue
        else:
            res = submit_standard_smoke_decision(s, status, q)
        if res.status_kind in (LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED):
            print(res.message, str(res.payload)[:460], flush=True)
            raise AssertionError(typ)
    raise AssertionError("Expected a completed enhancement branch")


def finish(s: LocalGameSession, spend: str, shooter: str) -> None:
    reject_bearer(s, shooter)
    verify_views_and_replay(s, "g350-" + spend)
    print(
        "EXACT",
        OWNER,
        spend,
        len(s.lifecycle.decision_controller.records),
        payload_object(s.to_persistence_payload())["event_log_hash"],
        flush=True,
    )


def test_current_identity() -> None:
    pins = json.loads(Path(__file__).with_name("unholy_fortune_pins.json").read_bytes())
    assert pins["owner"] == OWNER
    assert pins["consumer"] == SOURCE
    assert pins["roadmap"]["package_or_reason"] == "P09"
    assert pins["roadmap"]["rank"] == 350
    assert pins["group"]["records"] == 1
    assert pins["price"]["points"] == 30
    assert pins["same_view"]["capture"]["raw_main_sha256"] == pins["capture"]["raw_main_sha256"]
    assert pins["same_view"]["section"]["raw_span_sha256"] == pins["section"]["raw_span_sha256"]
    for key, expected in pins["inputs"].items():
        assert hashlib.sha256(Path(key).read_bytes()).hexdigest() == expected, key
    root = Path("data/source_audits/december_v1008")
    manifest = json.loads((root / "manifest.json").read_bytes())
    for name, field, identity in (
        ("occurrences", "occurrence", OWNER),
        ("identities", "identity", OWNER),
        ("sections", "section", pins["occurrence"]["section"]),
        ("routes", "capture", pins["roadmap"]["route"]),
    ):
        raw = (root / (name + ".json")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest["artifacts"][name + ".json"]
        assert json.loads(raw)[identity] == pins[field]
