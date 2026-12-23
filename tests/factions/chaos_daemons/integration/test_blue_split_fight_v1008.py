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
    assert_replay(s)
