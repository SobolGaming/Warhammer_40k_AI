"""December v1008, Blue Horrors p. 52. Native Split at the Fight selection boundary."""

from __future__ import annotations

from dataclasses import replace
from math import isclose

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import december_config, events
from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import melee_payload, move_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.catalog_model_materialization_runtime import (
    CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT,
    CATALOG_MODELS_MATERIALIZED_EVENT,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008 as admission,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

BLUE_UNIT_ID = "blue:blue-horrors"
TARGET_UNIT_ID = "foe:bloodletters"
_LAYOUT = "take-and-hold-vs-take-and-hold-layout-1"


def _scene(*, four_engaged: bool = False) -> LocalGameSession:
    config = december_config()
    catalog, geometry = admission.expanded_catalog()
    template = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    assert template.force_disposition_id == "take-and-hold"
    selection = template.warlord_selection
    assert selection
    assert not template.attachment_declarations
    assert not template.enhancement_assignments
    assert not template.dedicated_transport_manifests
    units = {unit.selection.unit_selection_id: unit for unit in template.units}
    warlord = units[selection.unit_selection_id]
    blue = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="blue-horrors",
            datasheet_id="000002583",
            model_profile_selections=(ModelProfileSelection("000002583:blue-horrors", 10),),
        ),
        declared_points=115,
    )

    def request(army_id: str, player_id: str, unit: PlayerArmyListUnit) -> ArmyMusterRequest:
        roster = replace(
            template,
            army_list_id=f"test-blue-horrors-{army_id}",
            provenance=replace(template.provenance, source_format="test-native-v1008-muster"),
            units=(
                replace(
                    warlord,
                    selection=replace(warlord.selection, unit_selection_id=army_id + "-leader"),
                ),
                unit,
            ),
            warlord_selection=replace(selection, unit_selection_id=army_id + "-leader"),
            declared_total_points=warlord.declared_points + unit.declared_points,
        )
        result = army_muster_request_from_player_army_list(
            catalog=catalog, army_list=roster, army_id=army_id, player_id=player_id
        )
        assert result.roster_legality_required
        return result

    owner, opponent = config.player_ids
    own = request("blue", owner, blue)
    foe = request("foe", opponent, units["bloodletters"])
    base = current_tournament_muster("monster-mash", army_id="blue", player_id=owner)
    mission = MissionSetup.from_mission_pack(
        mission_pack=base.mission_pack,
        mission_pool_entry_id=f"mission-{_LAYOUT}",
        terrain_layout_id=_LAYOUT,
        attacker_player_id=owner,
        attacker_force_disposition_id=own.force_disposition_id,
        defender_player_id=opponent,
        defender_force_disposition_id=foe.force_disposition_id,
    )

    config = replace(
        config,
        game_id="blue-split",
        private_rng_seed="01" * 32,
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=(own, foe),
        mission_setup=mission,
    )
    # Change the number of models in contact without changing the roster or seed.
    ranks = [(i // 4, i % 4) if four_engaged else (i % 5, i // 5) for i in range(10)]
    y = 52.5 if four_engaged else 54.0
    life, roster = formation_model_scene(
        config=config,
        battle_phase=BattlePhase.FIGHT,
        turn_player_id=opponent,
        poses={
            "blue-leader": (Pose.at(21, 46),),
            "foe-leader": (Pose.at(39, 47),),
            "blue-horrors": tuple(
                Pose.at(28 - 1.35 * column, y + 1.5 * row) for column, row in ranks
            ),
            "bloodletters": tuple(
                Pose.at(29.8 + 1.6 * column, y + 1.5 * row) for column, row in ranks
            ),
        },
    )
    horrors = roster["blue-horrors"]
    assert "40k-app:v1008:chaos-daemons:blue-horrors:000002583:exploding-horrors" in {
        ability.source_id for ability in horrors.datasheet_abilities
    }
    assert all(
        "horror-materialization:brimstone-horror" not in m.source_ids for m in horrors.own_models
    )
    assert horrors.own_model_ids() == tuple(_blue(i) for i in range(1, 11))
    return formation_session(life)


def _blue(i: int) -> str:
    return f"{BLUE_UNIT_ID}:000002583:blue-horrors:{i:03d}"


def _hellblades(s: LocalGameSession, *, engaged: tuple[int, ...] = (1, 6)) -> None:
    for i, player in enumerate(("player-b", "player-a")):
        req = begin(s)
        assert (req.actor_id, req.decision_type) == (player, "submit_movement_proposal")
        status = s.submit_parameterized_payload(
            request_id=req.request_id, payload=move_payload(req), result_id=f"blue-{i}"
        )
        assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION
    req = choose(s, "fight:normal:foe:bloodletters", result_id="blue-2")
    assert (req.actor_id, req.decision_type) == ("player-b", "submit_melee_declaration")
    rows = [r for r in weapon_rows(req) if r["engaged_target_unit_instance_ids"]]
    assert [
        (r["model_instance_id"], r["weapon_profile_id"], r["engaged_target_unit_instance_ids"])
        for r in rows
    ] == [
        (
            f"{TARGET_UNIT_ID}:000001114:bloodletters:{i:03d}",
            "000001114:hellblade:standard",
            [BLUE_UNIT_ID],
        )
        for i in engaged
    ]
    payload = payload_object(melee_payload(req, attack=False))
    payload["declarations"] = validate_json_value(
        [
            {
                "attacker_model_instance_id": r["model_instance_id"],
                "wargear_id": r["wargear_id"],
                "weapon_profile_id": r["weapon_profile_id"],
                "weapon_instance_id": r["weapon_instance_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": BLUE_UNIT_ID}],
            }
            for r in rows
        ]
    )
    status = s.submit_parameterized_payload(
        request_id=req.request_id, result_id="blue-3", payload=payload
    )
    assert status.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION


def test_failed_split_after_hellblades_leaves_no_brimstone_at_fight_selection() -> None:
    s = _scene()
    _hellblades(s)
    req = begin(s)
    assert (req.actor_id, req.decision_type) == ("player-a", "select_damage_allocation_model")
    assert not events(s.lifecycle, CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT)
    s = resume(s)
    activation = choose(s, _blue(10), result_id="blue-4")
    assert (activation.actor_id, activation.decision_type) == (
        "player-a",
        "select_fight_activation",
    )
    life = s.lifecycle
    (death,) = events(life, "model_destroyed")
    (completed,) = events(life, "attack_sequence_completed")
    (trigger,) = events(life, CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT)
    records = life.decision_controller.event_log.records
    assert records.index(death) < records.index(completed) < records.index(trigger)
    p = payload_object(trigger.payload)
    assert p["attack_sequence_completed_event_id"] == completed.event_id
    assert p["attack_sequence_id"] == "melee-sequence:blue-split:round-01:foe:bloodletters:blue-3"
    assert p["clause_id"] == "000002583-split-blue-into-brimstone"
    assert p["source_unit_instance_id"] == BLUE_UNIT_ID
    assert p["destroyed_model_instance_id"] == _blue(10)
    roll = payload_object(p["roll"])
    spec = payload_object(payload_object(roll["original_result"])["spec"])
    assert spec["actor_id"] == "player-a"
    assert spec["expression"] == {"quantity": 1, "sides": 6, "modifier": 0}
    assert p["success_threshold"] == 4
    assert roll["current_total"] == 1
    assert p["successful"] is False
    assert not events(life, CATALOG_MODELS_MATERIALIZED_EVENT)
    _assert_split_die_binding(s, trigger.event_id)
    state = life.state
    assert state is not None
    view = rules_unit_view_by_id(state=state, unit_instance_id=BLUE_UNIT_ID)
    assert {m.model_instance_id for m in view.alive_models()} == {_blue(i) for i in range(1, 10)}
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=BLUE_UNIT_ID
    ) == (TARGET_UNIT_ID,)
    # Engagement alone is insufficient. No Brimstone can be selected to explode.
    melee = choose(s, "fight:normal:blue:blue-horrors", result_id="blue-5")
    assert (melee.actor_id, melee.decision_type) == ("player-a", "submit_melee_declaration")
    assert [
        (r["model_instance_id"], r["weapon_profile_id"])
        for r in weapon_rows(melee)
        if r["engaged_target_unit_instance_ids"]
    ] == [(_blue(i), "000002583:blue-claws:1") for i in (1, 6)]
    assert_replay(s)


def _split_placement(request: DecisionRequest, mid: str, pose: Pose) -> JsonValue:
    placement = ModelPlacement(
        army_id="blue",
        player_id="player-a",
        unit_instance_id=BLUE_UNIT_ID,
        model_instance_id=mid,
        pose=pose,
    )
    return validate_json_value(
        PlacementProposalPayload(
            proposal_request_id=request.request_id,
            proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
            unit_instance_id=BLUE_UNIT_ID,
            placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
            attempted_placement=UnitPlacement(
                army_id="blue",
                player_id="player-a",
                unit_instance_id=BLUE_UNIT_ID,
                model_placements=(placement,),
            ),
        ).to_payload()
    )


def test_successful_split_uses_configured_geometry_for_placement_restore_and_replay() -> None:
    s = _scene(four_engaged=True)
    _hellblades(s, engaged=(1, 2, 3, 4))
    for i, casualty in enumerate((None, 10, None, None, 9, 8, 7), start=4):
        req = begin(s)
        if casualty is None:
            assert (req.actor_id, req.decision_type) == ("player-b", "select_attack_weapon_group")
            option = req.options[0].option_id
        else:
            assert (req.actor_id, req.decision_type) == (
                "player-a",
                "select_damage_allocation_model",
            )
            option = _blue(casualty)
        choose(s, option, result_id=f"blue-{i}")
    records = s.lifecycle.config.model_geometries
    assert records is not None
    (record,) = (r for r in records if r.model_profile_id == "000002583:blue-horrors")
    geometry = ModelGeometry.from_catalog_record(record)
    (part,) = geometry.parts
    assert isclose(part.radius_x_inches * 2 * 25.4, 25)
    assert isclose(part.radius_y_inches * 2 * 25.4, 25)
    descriptor = "horror-materialization:brimstone-horror"
    # Casualty 007 fails, then each of 008 to 010 needs its own valid placement.
    for i, pose in enumerate((Pose.at(26.65, 55.5), Pose.at(26.65, 57), Pose.at(25.3, 54))):
        request = begin(s)
        assert request.decision_type == "submit_catalog_model_materialization_placement"
        assert request.actor_id == "player-a"
        data = payload_object(request.payload)
        assert data["source_unit_instance_id"] == BLUE_UNIT_ID
        rolls = events(s.lifecycle, CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT)
        assert len(rolls) == i + 2
        trigger = rolls[-1]
        assert data["roll_event_id"] == trigger.event_id
        mid = f"{BLUE_UNIT_ID}:materialized:{trigger.event_id}:01"
        assert data["model_instance_ids"] == [mid]
        assert data["materialization_descriptor_id"] == descriptor
        if i == 0:
            s = resume(s)
            snapshot = s.lifecycle.to_payload()
            _assert_split_die_binding(s, trigger.event_id)
            # Also reject a live proposal before consuming the request or changing the board.
            broken = s.fork()
            log = broken.lifecycle.decision_controller.event_log
            tampered = payload_object(trigger.payload).copy()
            tampered["roll"] = payload_object(tampered["roll"]).copy()
            wrong = payload_object(tampered["roll"])
            wrong["original_result"] = payload_object(wrong["original_result"]).copy()
            previous = payload_object(payload_object(rolls[0].payload)["roll"])
            payload_object(wrong["original_result"])["roll_id"] = payload_object(
                previous["original_result"]
            )["roll_id"]
            log.replace_records(
                tuple(
                    replace(row, payload=tampered) if row.event_id == trigger.event_id else row
                    for row in log.records
                )
            )
            before = broken.lifecycle.to_payload()
            denied = broken.submit_parameterized_payload(
                request_id=request.request_id,
                result_id="unrelated-roll",
                payload=_split_placement(request, mid, pose),
            )
            assert denied.status_kind is LifecycleStatusKind.INVALID
            assert broken.lifecycle.to_payload() == before
            for j, (identity, where) in enumerate(((mid, Pose.at(28, 54)), (_blue(1), pose))):
                bad = s.submit_parameterized_payload(
                    request_id=request.request_id,
                    result_id=f"invalid-{j}",
                    payload=_split_placement(request, identity, where),
                )
                assert bad.status_kind == LifecycleStatusKind.INVALID
                assert s.lifecycle.to_payload() == snapshot
        result = s.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=f"place-{i}",
            payload=_split_placement(request, mid, pose),
        )
        assert result.status_kind == LifecycleStatusKind.WAITING_FOR_DECISION, result.message
        if i == 0:
            # Restore the first addition while the next successful Split is pending.
            s = resume(s)
        added = events(s.lifecycle, CATALOG_MODELS_MATERIALIZED_EVENT)[i]
        assert payload_object(added.payload)["model_instance_ids"] == [mid]
        state = s.lifecycle.state
        assert state is not None
        assert state.battlefield_state is not None
        view = rules_unit_view_by_id(state=state, unit_instance_id=BLUE_UNIT_ID)
        model = view.model_by_id(mid)
        assert model.is_alive
        assert model.name == "Brimstone Horror"
        assert descriptor in model.source_ids
        assert set(model.wargear_ids) == {
            "000002583:coruscating-yellow-flames",
            "000002583:yellow-claws",
        }
        assert [model.to_payload()] == data["models"]
        blue = view.model_by_id(_blue(1))
        assert descriptor not in blue.source_ids
        assert blue.base_size.diameter_mm == model.base_size.diameter_mm == 25
        assert model.geometry == blue.geometry == geometry
        placed = state.battlefield_state.model_placement_or_none(mid)
        assert placed
        assert placed.pose == pose
    assert begin(s).decision_type == "select_fight_activation"
    s = resume(s)
    rolls = events(s.lifecycle, CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT)
    for n, (event, total) in enumerate(zip(rolls, (1, 6, 5, 6), strict=True), start=7):
        payload = payload_object(event.payload)
        assert payload["destroyed_model_instance_id"] == _blue(n)
        assert payload_object(payload["roll"])["current_total"] == total
        assert payload["successful"] is (total >= 4)
    assert len(events(s.lifecycle, CATALOG_MODELS_MATERIALIZED_EVENT)) == 3
    _assert_split_die_binding(s, rolls[-1].event_id)
    assert_replay(s)

    # This group has three Brimstones only because of the recorded attack and Split.
    q = begin(s)
    assert q.actor_id == "player-a"
    grant = choose(s, "fight:normal:" + BLUE_UNIT_ID, result_id="fight-back")
    assert grant.decision_type == "submit_fight_model_sacrifice"
    assert grant.actor_id == "player-a"
    offered = payload_object(grant.payload)
    assert offered["activation_request_id"] == q.request_id
    assert offered["activation_result_id"] == "fight-back"
    assert offered["unit_instance_id"] == BLUE_UNIT_ID
    assert offered["eligible_target_unit_instance_ids"] == [TARGET_UNIT_ID]
    ids = [f"{BLUE_UNIT_ID}:materialized:{roll.event_id}:01" for roll in rolls[1:]]
    assert offered["eligible_model_instance_ids"] == ids
    _assert_sacrifice_viewers(s.fork(), grant, ids)

    s = resume(s)
    assert begin(s) == grant
    commitment: dict[str, JsonValue] = {
        "proposal_kind": "fight_model_sacrifice",
        "proposal_request_id": grant.request_id,
        "target_unit_instance_id": TARGET_UNIT_ID,
        "model_instance_ids": [ids[2], ids[0], ids[1]],
    }
    snapshot = s.lifecycle.to_payload()
    invalid: tuple[dict[str, JsonValue], ...] = (
        {"proposal_request_id": q.request_id},
        {"target_unit_instance_id": None},
        {"target_unit_instance_id": BLUE_UNIT_ID},
        {"model_instance_ids": []},
        {"model_instance_ids": [_blue(1)]},
        {"model_instance_ids": [ids[0], ids[0]]},
        {"model_instance_ids": ids[0]},
        {"unexpected": True},
    )
    for n, change in enumerate(invalid):
        status = s.submit_parameterized_payload(
            request_id=grant.request_id, result_id=f"denied-{n}", payload={**commitment, **change}
        )
        assert status.status_kind is LifecycleStatusKind.INVALID, (n, status)
        assert s.lifecycle.to_payload() == snapshot
    declined = s.fork()
    status = declined.submit_parameterized_payload(
        request_id=grant.request_id,
        result_id="decline",
        payload={**commitment, "target_unit_instance_id": None, "model_instance_ids": []},
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    assert begin(declined).decision_type == "submit_melee_declaration"
    assert not events(declined.lifecycle, "fight_model_sacrifice_rolled")
    failed = s.fork()
    status = failed.submit_parameterized_payload(
        request_id=grant.request_id, result_id="commit", payload=commitment
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    assert begin(failed).decision_type == "submit_melee_declaration"
    assert [
        payload_object(r.payload)["d6"]
        for r in events(failed.lifecycle, "fight_model_sacrifice_rolled")
    ] == [3, 2, 2]
    assert not events(failed.lifecycle, "fight_model_sacrifice_destroyed")
    assert not events(failed.lifecycle, "fight_model_sacrifice_damage")
    status = s.submit_parameterized_payload(
        request_id=grant.request_id,
        result_id="commit",
        payload={**commitment, "model_instance_ids": list(ids)},
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    allocated: list[str] = []
    for n, face in enumerate((5, 6, 4)):
        step = begin(s)
        assert step.decision_type == "select_mortal_wound_model"
        assert step.actor_id == "player-b"
        incoming = payload_object(step.payload)
        assert incoming["target_unit_instance_id"] == TARGET_UNIT_ID
        assert incoming["source_rule_id"] == offered["source_rule_id"]
        assert incoming["remaining_mortal_wounds"] == 1
        rolled = events(s.lifecycle, "fight_model_sacrifice_rolled")
        assert len(rolled) == n + 1
        shot = payload_object(rolled[-1].payload)
        assert shot["d6"] == face
        assert shot["model_index"] == n
        assert shot["source_model_instance_id"] == ids[n]
        assert shot["successful"] is True
        assert shot["success_threshold"] == 4
        assert shot["activation_result_id"] == "fight-back"
        assert shot["activation_request_id"] == q.request_id
        assert shot["request_id"] == grant.request_id
        assert shot["result_id"] == "commit"
        assert shot["target_unit_instance_id"] == TARGET_UNIT_ID
        assert payload_object(shot["ability_damage_source"])["classification"] == "other"
        assert len(events(s.lifecycle, "fight_model_sacrifice_destroyed")) == n + 1
        assert len(events(s.lifecycle, "fight_model_sacrifice_damage")) == n
        s = resume(s)
        assert begin(s) == step
        allocated.append(step.options[0].option_id)
        choose(s, allocated[-1], result_id=f"allocate-{n}")
    assert begin(s).decision_type == "submit_melee_declaration"
    assert len(events(s.lifecycle, "fight_model_sacrifice_damage")) == 3
    assert len(events(s.lifecycle, "fight_model_sacrifice_completed")) == 1
    assert len(events(s.lifecycle, CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT)) == 4
    assert s.lifecycle.state is not None
    root = rules_unit_view_by_id(state=s.lifecycle.state, unit_instance_id=BLUE_UNIT_ID)
    assert {m.model_instance_id for m in root.alive_models()} == {_blue(i) for i in range(1, 7)}
    enemy = rules_unit_view_by_id(state=s.lifecycle.state, unit_instance_id=TARGET_UNIT_ID)
    assert len(set(allocated)) == 3
    assert all(not enemy.model_by_id(mid).is_alive for mid in allocated)
    _assert_sacrifice_integrity(s)
    assert_replay(s)


def _assert_sacrifice_integrity(s: LocalGameSession) -> None:
    from copy import deepcopy

    import pytest

    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    saved = s.lifecycle.to_payload()
    for event_type, key, value, reason in (
        ("rolled", "model_index", False, "Fight sacrifice rolled evidence"),
        (
            "destroyed",
            "model_destroyed_event_id",
            "wrong",
            "Rule destruction mode completion event",
        ),
        ("completed", "model_instance_ids", None, "Fight sacrifice completion"),
    ):
        changed = deepcopy(saved)
        event = next(
            e
            for e in changed["decisions"]["event_log"]
            if e["event_type"] == "fight_model_sacrifice_" + event_type
        )
        data = event["payload"]
        assert isinstance(data, dict)
        data[key] = value
        with pytest.raises(GameLifecycleError, match=f"{reason} drift"):
            GameLifecycle.from_payload(changed)

    # A later successful sacrifice can have no application only after target loss.
    changed = deepcopy(saved)
    first_damage = next(
        e["payload"]
        for e in changed["decisions"]["event_log"]
        if e["event_type"] == "fight_model_sacrifice_damage"
    )
    assert isinstance(first_damage, dict)
    assert first_damage["application"] is not None
    first_damage["application"] = None
    with pytest.raises(GameLifecycleError, match="Sacrifice skipped a live target"):
        GameLifecycle.from_payload(changed)


def _assert_sacrifice_viewers(
    session: LocalGameSession, grant: DecisionRequest, ids: list[str]
) -> None:
    import json

    import pytest

    from tests.support.section02_consumers import payload_text
    from warhammer40k_core.adapters.access_control import (
        ROLE_POLICY_BY_ROLE,
        PrincipalRole,
        ViewerContext,
    )
    from warhammer40k_core.adapters.event_stream import EventStreamCursor
    from warhammer40k_core.adapters.session_protocol import AuthoritativeSession
    from warhammer40k_core.adapters.session_revision import (
        SessionNonCommandOrigin,
        SessionRevisionOrigin,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus

    owner = ViewerContext.for_player("player-a")
    opponent = ViewerContext.for_player("player-b")
    role = PrincipalRole.DELAYED_SPECTATOR
    spectator = ViewerContext("watch", role, None, ROLE_POLICY_BY_ROLE[role])
    viewers = owner, opponent, spectator
    stamp = "2026-12-23T00:00:00Z"
    authority = AuthoritativeSession.create(
        session_id="exploding",
        adapter_session=session,
        config=session.lifecycle.config,
        lifecycle_status=session.advance_until_decision_or_terminal(),
        created_at=stamp,
        started=True,
    )
    before = session.to_persistence_payload()
    views = [session.view_for_context(viewer=v) for v in viewers]
    aliases: list[str] = []
    choices: list[str] = []
    activations: list[str] = []
    models: list[list[str]] = []
    for view in views:
        request = view["pending_decision"]
        assert request is not None
        assert request["actor_id"] == "player-a"
        assert request["decision_type"] == grant.decision_type
        interaction = request["interaction"]
        assert interaction is not None
        assert interaction["interaction_kind"] == "entity_selection"
        constraints = interaction["constraints"]
        assert constraints["entity_kinds"] == ["target_unit", "model"]
        assert constraints["minimum_selections"] == 0
        assert constraints["maximum_selections"] == len(ids)
        assert constraints["exact_model_count"] is None
        aliases.append(request["request_id"])
        data = payload_object(request["payload"])
        assert view["pending_proposal"] == {
            **data,
            "request_id": request["request_id"],
            "actor_id": request["actor_id"],
            "decision_type": request["decision_type"],
        }
        assert data["proposal_kind"] == "fight_model_sacrifice"
        assert data["eligible_target_unit_instance_ids"] == [TARGET_UNIT_ID]
        choices.append(payload_text(data["activation_result_id"]))
        activations.append(payload_text(data["activation_request_id"]))
        eligible = data["eligible_model_instance_ids"]
        assert isinstance(eligible, list)
        projected = [payload_text(mid) for mid in eligible]
        assert len(set(projected)) == len(projected) == len(ids)
        assert all(mid in view["model_display_by_id"] for mid in projected)
        models.append(projected)
    assert (
        len(
            {
                *aliases,
                *activations,
                grant.request_id,
                payload_text(payload_object(grant.payload)["activation_request_id"]),
            }
        )
        == 8
    )
    assert len({*choices, "fight-back"}) == 4
    assert len(set(ids).union(*models)) == 4 * len(ids)

    def submit(
        viewer: ViewerContext,
        alias: str,
        mid: str,
        *,
        inner: str | None = None,
        host: LocalGameSession = session,
    ) -> LifecycleStatus:
        return host.submit_viewer_parameterized_payload(
            viewer=viewer,
            request_id=alias,
            result_id="one-brimstone",
            payload={
                "proposal_kind": "fight_model_sacrifice",
                "proposal_request_id": alias if inner is None else inner,
                "target_unit_instance_id": TARGET_UNIT_ID,
                "model_instance_ids": [mid],
            },
        )

    for v, alias, mid, text in (
        (opponent, aliases[1], models[1][0], "Viewer does not own"),
        (spectator, aliases[2], models[2][0], "Viewer is not permitted"),
        (owner, activations[0], models[0][0], "stale or unissued"),
    ):
        with pytest.raises(GameLifecycleError, match=text):
            submit(v, alias, mid)
        assert session.to_persistence_payload() == before
    stale = submit(owner, aliases[0], models[0][0], inner=activations[0])
    assert stale.status_kind is LifecycleStatusKind.INVALID
    assert stale.payload == {"invalid_reason": "invalid_fight_model_sacrifice"}
    assert session.to_persistence_payload() == before
    denied = submit(owner, aliases[0], models[1][0])
    assert denied.status_kind is LifecycleStatusKind.INVALID
    assert denied.payload == {"viewer_identity_validation": "unissued_or_stale_identity"}
    assert session.to_persistence_payload() == before
    assert [session.view_for_context(viewer=v) for v in viewers] == views
    status = submit(owner, aliases[0], models[0][0])
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    (recorded,) = [
        record
        for record in session.lifecycle.decision_controller.records
        if record.request.request_id == grant.request_id
    ]
    assert recorded.request == grant
    assert payload_object(recorded.result.payload)["model_instance_ids"] == ids[:1]
    authority.commit_status(
        status,
        timestamp=stamp,
        origin=SessionRevisionOrigin.noncommand(
            SessionNonCommandOrigin.LEGACY_PARAMETERIZED_DECISION
        ),
    )
    checkpoint = authority.to_persistence_payload()
    recovered = AuthoritativeSession.from_persistence_payload(
        checkpoint, session_recovery_factory=LocalGameSession.from_persistence_payload
    )
    assert recovered.to_persistence_payload() == checkpoint
    # A command that succeeded is no longer eligible after the authority is restored.
    current = recovered.adapter_session
    assert isinstance(current, LocalGameSession)
    next_request = current.lifecycle.pending_decision_request()
    assert next_request is not None
    assert next_request.request_id != grant.request_id
    error = "stale or unissued" if next_request.actor_id == "player-a" else "Viewer does not own"
    with pytest.raises(GameLifecycleError, match=error):
        submit(owner, aliases[0], models[0][0], host=current)
    assert recovered.to_persistence_payload() == checkpoint
    pending = recovered.snapshot_for_viewer(spectator)
    assert pending.session_revision == 0
    assert pending.adapter_session.view_for_context(viewer=spectator) == views[2]
    for i, player in enumerate((owner, opponent)):
        live = recovered.snapshot_for_viewer(player)
        assert live.session_revision == 1
        stream = live.adapter_session.events_since_for_context(EventStreamCursor(), viewer=player)[
            "events"
        ]
        public_events = json.dumps(stream)
        assert all(mid not in public_events for mid in ids)
        (outcome,) = [
            payload_object(e["payload"])
            for e in stream
            if e["event_type"] == "fight_model_sacrifice_rolled"
        ]
        assert outcome["request_id"] == aliases[i]
        assert outcome["source_model_instance_id"] == models[i][0]
        assert outcome["target_unit_instance_id"] == TARGET_UNIT_ID
        (die,) = [
            payload_object(e["payload"])
            for e in stream
            if e["event_type"] == "dice_rolled"
            and payload_object(e["payload"])["roll_id"] == outcome["roll_id"]
        ]
        assert payload_object(die["spec"])["actor_id"] == "player-a"
        assert die["total"] == outcome["d6"]
        (decision,) = [
            payload_object(e["payload"])
            for e in stream
            if e["event_type"] == "decision_recorded"
            and payload_object(payload_object(e["payload"])["request"])["request_id"] == aliases[i]
        ]
        offer = payload_object(payload_object(decision["request"])["payload"])
        assert offer["activation_request_id"] == activations[i]
        assert offer["activation_result_id"] == choices[i]
        assert offer["eligible_model_instance_ids"] == models[i]
        result = payload_object(decision["result"])
        assert result["request_id"] == aliases[i]
        assert result["result_id"] == outcome["result_id"]
        accepted = payload_object(result["payload"])
        assert accepted["proposal_request_id"] == aliases[i]
        assert accepted["target_unit_instance_id"] == TARGET_UNIT_ID
        assert accepted["model_instance_ids"] == [models[i][0]]
    assert_replay(session)


def _assert_split_die_binding(session: LocalGameSession, event_id: str) -> None:
    """A placement or failed Split cannot borrow another casualty's roll."""
    from copy import deepcopy

    import pytest

    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    checkpoint = session.lifecycle.to_payload()
    history = checkpoint["decisions"]["event_log"]
    (index,) = (i for i, row in enumerate(history) if row["event_id"] == event_id)
    assert history[index]["event_type"] == CATALOG_MODEL_MATERIALIZATION_ROLL_EVENT
    assert history[index - 1]["event_type"] == "dice_rolled"
    trigger = payload_object(history[index]["payload"])
    result = payload_object(payload_object(trigger["roll"])["original_result"])
    assert result == history[index - 1]["payload"]
    prior = next(
        payload_object(r["payload"])
        for r in reversed(history[: index - 1])
        if r["event_type"] == "dice_rolled"
    )
    assert result["roll_id"] != prior["roll_id"]
    changed = deepcopy(checkpoint)
    reported = payload_object(changed["decisions"]["event_log"][index]["payload"])
    payload_object(payload_object(reported["roll"])["original_result"])["roll_id"] = prior[
        "roll_id"
    ]
    with pytest.raises(GameLifecycleError, match="materialization physical roll drift"):
        GameLifecycle.from_payload(changed)
    if trigger["successful"] is False:
        changed = deepcopy(checkpoint)
        reported = payload_object(changed["decisions"]["event_log"][index]["payload"])
        assert reported["battle_round"] == 1
        reported["battle_round"] = 2
        with pytest.raises(GameLifecycleError, match="materialization roll timing drift"):
            GameLifecycle.from_payload(changed)
    assert session.lifecycle.to_payload() == checkpoint
