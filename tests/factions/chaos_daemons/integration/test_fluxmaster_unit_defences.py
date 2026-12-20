"""December ordinary Fluxmaster/Blue Horrors. Staged Fight, no prior turn claim."""

import json
from dataclasses import replace

import msgspec
import pytest

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config, events, exact_restore
from tests.phase15c_fight_order_helpers import compact_test_unit_poses
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import declare, melee_payload, submit_move
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.abilities import AbilityCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
    geometry_models_are_physically_engaged,
    physical_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnitPayload,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import HitRollModifierContext
from warhammer40k_core.engine.shooting_targets import BENEFIT_OF_COVER_RULE_ID
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources, stealth_source_inventory
from warhammer40k_core.engine.unit_coherency import rules_unit_coherency_result
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_12 as december,
)

BASE: dict[str, object] = {
    "artifact_schema": "core-v2-player-army-list-v2-model-bearers",
    "battle_size": "strike_force",
    "dedicated_transport_manifests": [],
    "enhancement_assignments": [],
    "faction_id": "chaos-daemons",
    "provenance": {
        "app_version": "v2.9.0 (7)",
        "data_version": "v1,008",
        "points_source_package_id": "gw-11e-mfm-2026-12",
        "source_format": "derived-test-roster-v1008",
    },
}
LAYOUT = "take-and-hold-vs-purge-the-foe-layout-1"
STAFF = "000001120:staff-of-tzeentch:standard"


def _compact(attached: bool) -> GameConfig:
    config = december_config()
    catalog = config.army_catalog
    assert not config.allow_legacy_non_strict_rosters
    mission = config.mission_setup
    assert mission is not None
    assert mission.battlefield_layout_id == mission.terrain_layout_id == LAYOUT
    assert mission.mission_pool_entry_id == "mission-" + LAYOUT
    assert (mission.attacker_player_id, mission.defender_player_id) == ("player-a", "player-b")
    assert (
        december.LAYOUT_HASH == "84f62a288349587b1baa435f19988826deaa3f13eff4d55c9c09a99a05bb8a01"
    )
    requests: list[ArmyMusterRequest] = []
    for player, army, det, disposition, entries in (
        (
            "player-a",
            "army-alpha",
            "daemonic-incursion",
            "take-and-hold",
            (("leader", "000001464", 70), ("guard", "000002583", 115)),
        ),
        (
            "player-b",
            "army-beta",
            "shadow-legion",
            "purge-the-foe",
            (("caster", "000001120", 310),),
        ),
    ):
        assert mission.force_disposition_id_for_player(player) == disposition
        (allowed,) = [d for d in catalog.detachments if d.detachment_id == det]
        assert disposition in allowed.force_disposition_ids
        assert allowed.detachment_point_cost == (3 if player == "player-a" else 2)
        assert all(sheet in allowed.unit_datasheet_ids for _, sheet, _ in entries)
        units: list[PlayerArmyListUnitPayload] = []
        for key, sheet, cost in entries:
            (model,) = catalog.datasheet_by_id(sheet).model_profiles
            units.append(
                {
                    "declared_points": cost,
                    "selection": {
                        "datasheet_id": sheet,
                        "unit_selection_id": key,
                        "mustering_option_selections": [],
                        "wargear_selections": [],
                        "model_profile_selections": [
                            {
                                "model_count": 10 if key == "guard" else 1,
                                "model_profile_id": model.model_profile_id,
                            }
                        ],
                    },
                }
            )
        lead = units[0]["selection"]
        raw: dict[str, object] = {
            **BASE,
            "name": "Stock muster " + player,
            "army_list_id": army,
            "force_disposition_id": disposition,
            "attachment_declarations": [],
            "detachment_selection": {
                "detachment_ids": [det],
                "enhancement_ids": [],
                "faction_id": "chaos-daemons",
                "stratagem_ids": [],
            },
            "units": units,
            "declared_total_points": sum(x[2] for x in entries),
            "warlord_selection": {
                "model_index": 1,
                "unit_selection_id": lead["unit_selection_id"],
                "model_profile_id": lead["model_profile_selections"][0]["model_profile_id"],
                "source_id": "player-army-list:" + army + ":warlord",
            },
        }
        if attached and player == "player-a":
            raw["attachment_declarations"] = [
                {"bodyguard_unit_selection_id": "guard", "source_unit_selection_id": "leader"}
            ]
        req = army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=player_army_list_from_json_bytes(json.dumps(raw, sort_keys=True).encode()),
            army_id=army,
            player_id=player,
        )
        assert req.roster_legality_required
        assert req.force_disposition_id == disposition
        assert calculate_mfm_army_points(catalog=catalog, request=req).total_points == (
            185 if player == "player-a" else 310
        )
        requests.append(req)
    return replace(config, army_muster_requests=tuple(requests))


def _source(config: GameConfig) -> None:
    sheet = config.army_catalog.datasheet_by_id("000001464")
    (clause,) = [a for a in sheet.abilities if a.ability_id == "000001464:fluxmaster"]
    assert clause.source_id == "40k-app:v1008:chaos-daemons:fluxmaster:000001464:fluxmaster"
    assert clause.effect_description == (
        "This unit has Stealth.\nMelee attacks that target this unit have -1 to hit rolls."
    )
    # The Event Companion lists Large Flying Base. Both numeric dimensions are estimates.
    assert config.model_geometries is not None
    (record,) = [g for g in config.model_geometries if g.model_profile_id == "000001464:fluxmaster"]
    evidence = {e["measurement_kind"]: e for e in record.to_payload()["evidence"]}
    for key, measure, mm in (("footprint", "diameter", 60), ("height", "height", 65)):
        assert evidence[key]["source_dimensions"] == {measure: mm}
        assert evidence[key]["evidence_kind"] == "unverified_estimate"


def _defences(
    life: GameLifecycle, guard_id: str, leader_id: str, lord_id: str, attached: bool
) -> str:
    state = life.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.FIGHT
    view = rules_unit_view_by_id(state=state, unit_instance_id=guard_id)
    assert view.is_attached_rules_unit is attached
    assert set(view.component_unit_instance_ids) == (
        {leader_id, guard_id} if attached else {guard_id}
    )
    assert rules_unit_coherency_result(
        scenario=battlefield_scenario_for_state(state=state),
        ruleset_descriptor=life.config.ruleset_descriptor,
        rules_unit=view,
    ).is_coherent
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=lord_id
    ) == (view.unit_instance_id,)
    registry = runtime_content_bundle(life).runtime_modifier_registry
    _, covered, _ = stealth_source_inventory(
        state=state,
        target_unit_instance_id=view.unit_instance_id,
        runtime_modifier_registry=registry,
    )
    alive = {m.model_instance_id for m in view.alive_models()}
    assert len(alive) == (11 if attached else 10)
    assert covered == (alive if attached else set())
    assert (
        rules_unit_stealth_sources(
            state=state,
            target_unit_instance_id=view.unit_instance_id,
            runtime_modifier_registry=registry,
        )
        is not None
    ) is attached
    if not attached:
        assert (
            rules_unit_stealth_sources(
                state=state, target_unit_instance_id=leader_id, runtime_modifier_registry=registry
            )
            is not None
        )
    (lord,) = rules_unit_view_by_id(state=state, unit_instance_id=lord_id).alive_models()
    assert "000001120:staff-of-tzeentch" in lord.wargear_ids
    (staff,) = [
        p
        for w in life.config.army_catalog.wargear
        for p in w.weapon_profiles
        if p.profile_id == STAFF
    ]
    hit = HitRollModifierContext(
        state, lord_id, lord.model_instance_id, view.unit_instance_id, staff, BattlePhase.FIGHT
    )
    assert registry.hit_roll_modifier(hit) == (-1 if attached else 0)
    _verify_source(life, view.unit_instance_id, leader_id, lord_id, attached)
    return view.unit_instance_id


@pytest.mark.parametrize("attached", [False, True], ids=["nearby", "leading"])
def test_fluxmaster_defences_follow_attachment(attached: bool) -> None:
    config = _compact(attached)
    _source(config)
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(27, 55),),
            "guard": compact_test_unit_poses(origin=Pose.at(30, 55), model_count=10),
            "caster": (Pose.at(38.55, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    guard, leader, lord = (units[k].unit_instance_id for k in ("guard", "leader", "caster"))
    target = _defences(life, guard, leader, lord, attached)
    assert _defences(exact_restore(life), guard, leader, lord, attached) == target
    session = formation_session(life)
    activation = begin(session)
    # Decline only a typed ordinary pile-in for one of the two engaged formations.
    moved: set[str] = set()
    for _ in range(2):
        if activation.decision_type != "submit_movement_proposal":
            break
        move = MovementProposalRequest.from_decision_request_payload(activation.payload)
        assert move.proposal_kind is ProposalKind.PILE_IN
        assert move.unit_instance_id not in moved
        assert {target: "player-a", lord: "player-b"}[move.unit_instance_id] == activation.actor_id
        moved.add(move.unit_instance_id)
        assert submit_move(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        activation = begin(session)
    # Core 12.04. A brings the sequence into Remaining Combats and acts first.
    assert life.pending_decision_request() == activation
    assert activation.request_id == f"decision-request-{FORMATION_DECISIONS + 3:06d}"
    assert activation.decision_type == "select_fight_activation"
    assert activation.actor_id == "player-a"
    assert target == ("attached-unit:army-alpha:guard" if attached else "army-alpha:guard")
    (first,) = activation.options
    assert first.option_id == f"fight:normal:{target}"
    first_data = payload_object(first.payload)
    assert first_data["ordering_band"] == "remaining_combats"
    assert first_data["unit_instance_id"] == target
    assert first_data["active_player_id"] == first_data["player_id"] == "player-a"
    assert exact_restore(life).pending_decision_request() == activation
    claws = choose(session, first.option_id, result_id="guard-fight")
    assert claws.actor_id == "player-a"
    assert claws.decision_type == "submit_melee_declaration"
    base = payload_object(melee_payload(claws, attack=False))
    assert base["source_decision_request_id"] == activation.request_id
    assert base["source_decision_result_id"] == "guard-fight"
    assert base["unit_instance_id"] == target
    # Core 03.04 and 04.02-03. One fixed Claws attack from each engaged Blue.
    assert life.state is not None
    assert life.state.battlefield_state is not None
    scenario = battlefield_scenario_for_state(state=life.state)
    geometry = physical_geometry_models_for_rules_unit
    enemy = geometry(scenario=scenario, unit_instance_id=lord)
    eligible = {
        m.model_id
        for m in geometry(scenario=scenario, unit_instance_id=target)
        if geometry_models_are_physically_engaged(
            first_models=(m,), second_models=enemy, ruleset_descriptor=config.ruleset_descriptor
        )
    }
    assert len(eligible) == 3
    assert eligible <= set(units["guard"].own_model_ids())
    rows = [r for r in weapon_rows(claws) if r["engaged_target_unit_instance_ids"]]
    assert len(rows) == 3
    assert {payload_text(r["model_instance_id"]) for r in rows} == eligible
    entries: list[JsonValue] = []
    for weapon in rows:
        assert weapon["weapon_profile_id"] == "000002583:blue-claws:1"
        assert weapon["engaged_target_unit_instance_ids"] == [lord]
        entries.append(
            {
                "attacker_model_instance_id": weapon["model_instance_id"],
                "wargear_id": weapon["wargear_id"],
                "weapon_instance_id": weapon["weapon_instance_id"],
                "weapon_profile_id": weapon["weapon_profile_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": lord}],
            }
        )
    status = session.submit_parameterized_payload(
        request_id=claws.request_id,
        result_id="guard-attacks",
        payload={**base, "declarations": entries},
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    second = begin(session)
    # If the native gatherer separates physical bearers, resolve just the
    # three declared Claws in model order. It resolves the last group itself.
    for index, mid in enumerate(sorted(eligible)[:2]):
        if second.decision_type != "select_attack_weapon_group":
            break
        assert second.actor_id == "player-a"
        assert life.pending_decision_request() == second
        group_request = payload_object(second.payload)
        assert group_request["attacking_unit_instance_id"] == target
        assert group_request["target_unit_instance_id"] == lord
        assert len(second.options) == 3 - index
        choices: dict[str, str] = {}
        for candidate in second.options:
            group = payload_object(payload_object(candidate.payload)["gathered_group"])
            assert candidate.option_id == group["group_id"]
            assert group["total_attacks"] == 1
            piece = _only_object(group["contributions"])
            assert piece["weapon_profile_id"] == "000002583:blue-claws:1"
            assert piece["target_unit_instance_id"] == lord
            choices[payload_text(piece["attacker_model_instance_id"])] = candidate.option_id
        assert set(choices) == set(sorted(eligible)[index:])
        second = choose(session, choices[mid], result_id=f"claw-{index}")
    assert second.decision_type == "select_fight_activation"
    assert second.actor_id == "player-b"
    assert life.pending_decision_request() == second
    assert second.request_id != activation.request_id
    (option,) = second.options
    assert option.option_id == f"fight:normal:{lord}"
    data = payload_object(option.payload)
    assert data["ordering_band"] == "remaining_combats"
    assert data["unit_instance_id"] == lord
    assert data["player_id"] == "player-b"
    assert data["active_player_id"] == "player-a"
    before = events(life, "attack_sequence_step")
    assert sum(payload_object(e.payload)["step"] == "hit" for e in before) == 3
    request = choose(session, option.option_id, result_id="staff")
    assert request.actor_id == "player-b"
    assert request.decision_type == "submit_melee_declaration"
    staff = payload_object(melee_payload(request, attack=False))
    assert staff["source_decision_request_id"] == second.request_id
    assert staff["source_decision_result_id"] == "staff"
    assert staff["unit_instance_id"] == lord
    (row,) = weapon_rows(request)
    assert row["weapon_profile_id"] == STAFF
    assert row["model_instance_id"] == units["caster"].own_model_ids()[0]
    assert row["engaged_target_unit_instance_ids"] == [target]
    assert declare(session).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    pending = begin(session)
    if attached:
        for i in range(5):
            pending = _keep(session, pending, row, target, STAFF, i)
    current = events(life, "attack_sequence_step")
    assert current[: len(before)] == before
    steps = [payload_object(e.payload) for e in current[len(before) :]]
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    assert len(hits) == 5
    assert all(h["modifier"] == (-1 if attached else 0) for h in hits)
    assert exact_restore(life).pending_decision_request() == pending
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="flux-defence")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


_DEFENCE = "40k-app:v1008:chaos-daemons:fluxmaster:000001464:fluxmaster"
_BOLT = "000001120:bolt-of-change:witchfire"


def _only_object(value: JsonValue) -> dict[str, JsonValue]:
    assert isinstance(value, list)
    (item,) = value
    return payload_object(item)


def _verify_source(
    life: GameLifecycle, target: str, leader: str, lord: str, attached: bool
) -> None:
    state = life.state
    assert state is not None
    bundle = runtime_content_bundle(life)
    indexes = bundle.ability_indexes_by_player_id

    def defence(records: tuple[AbilityCatalogRecord, ...]) -> list[AbilityCatalogRecord]:
        return [
            r
            for r in records
            if r.datasheet_id == "000001464" and r.definition.ability_id == "000001464:fluxmaster"
        ]

    assert not defence(indexes["player-b"].all_records())
    owner = indexes["player-a"]
    windows = {"passive_query": "001", "after_dice_roll": "002"}
    for record in defence(owner.all_records()):
        definition = record.definition
        kind = definition.timing.trigger_kind
        assert not record.disabled
        assert defence(owner.records_for(kind)) == [record]
        assert definition.source_id == _DEFENCE
        token = _DEFENCE + ":clause:" + windows.pop(kind.value)
        replay_payload = payload_object(definition.replay_payload)
        assert replay_payload["runtime_clause_id"] == token
        raw_ir = replay_payload["rule_ir"]
        ir_payload = msgspec.convert(raw_ir, type=RuleIRPayload, strict=True)
        assert ir_payload == raw_ir
        ir = RuleIR.from_payload(ir_payload)
        assert ir.source_id == _DEFENCE
        assert ir.ir_hash() == "23db2b91eace326fe048f470ef9cacdf0cdab1abbba5e9003e3a0538083a450a"
    assert not windows

    def stealth(uid: str) -> JsonValue:
        return rules_unit_stealth_sources(
            state=state,
            target_unit_instance_id=uid,
            runtime_modifier_registry=bundle.runtime_modifier_registry,
        )

    assert stealth(lord) is None
    if not attached:
        assert stealth(target) is None
    dest = target if attached else leader
    grant = _only_object(payload_object(stealth(dest))["sources"])
    assert grant["source_id"] == _DEFENCE
    assert _DEFENCE + ":clause:001" in payload_text(grant["binding_id"])
    view = rules_unit_view_by_id(state=state, unit_instance_id=dest)
    model_ids = grant["model_ids"]
    assert isinstance(model_ids, list)
    assert {payload_text(mid) for mid in model_ids} == {
        m.model_instance_id for m in view.alive_models()
    }


def _keep(
    session: LocalGameSession,
    request: DecisionRequest,
    row: dict[str, JsonValue],
    target: str,
    profile: str,
    index: int,
) -> DecisionRequest:
    assert request.actor_id == "player-b"
    assert request.decision_type == "select_psychic_attack_modifier_ignores"
    context = payload_object(request.payload)
    assert context["attacker_model_instance_id"] == row["model_instance_id"]
    assert context["target_unit_instance_id"] == target
    assert context["weapon_profile_id"] == profile
    snapshot = _only_object(context["modifiers"])
    modifier = payload_object(snapshot["modifier"])
    if profile == STAFF:
        assert snapshot["kind"] == "hit_roll"
        assert modifier["source_id"] == _DEFENCE
        assert _DEFENCE + ":clause:002" in payload_text(modifier["modifier_id"])
        assert context["hit_roll_modifier"] == -1
    else:
        assert profile == _BOLT
        assert snapshot["kind"] == "skill"
        assert modifier["source_id"] == BENEFIT_OF_COVER_RULE_ID
        assert context["skill_modifier"] == 1
        assert context["hit_roll_modifier"] == 0
    assert "keep-all-modifiers" in {o.option_id for o in request.options}
    return choose(session, "keep-all-modifiers", result_id=f"retain-{index}")


def test_fluxmaster_attached_stealth_gives_one_cover_adjustment() -> None:
    config = _compact(True)
    _source(config)
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(27, 55),),
            "guard": compact_test_unit_poses(origin=Pose.at(30, 55), model_count=10),
            "caster": (Pose.at(40.55, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    guard, leader, lord = (units[k].unit_instance_id for k in ("guard", "leader", "caster"))
    assert life.state is not None
    view = rules_unit_view_by_id(state=life.state, unit_instance_id=guard)
    assert view.is_attached_rules_unit
    assert len(view.alive_models()) == 11
    target = view.unit_instance_id
    (shooter,) = placed_alive_geometry_models_for_rules_unit(
        state=life.state, unit_instance_id=lord
    )
    victims = placed_alive_geometry_models_for_rules_unit(state=life.state, unit_instance_id=target)
    assert all(1 < shooter.range_to(model) < 18 for model in victims)
    session = formation_session(life)
    request = begin(session)
    assert request.actor_id == "player-b"
    assert request.decision_type == "select_faction_rule_shooting_phase_start_option"
    assert payload_object(request.payload)["source_rule_id"] == (
        "data-package:core-v2:chaos-daemons-roster-bridge:2026-07:Datasheets_abilities:000001120:5"
    )
    (spell,) = [o for o in request.options if o.option_id.endswith("_sustained_hits_d3")]
    request = choose(session, spell.option_id, result_id="magicks")
    assert request.decision_type == "select_shooting_unit"
    assert request.actor_id == "player-b"
    _verify_source(life, target, leader, lord, True)
    _verify_source(exact_restore(life), target, leader, lord, True)
    choose(session, lord, result_id="shooter")
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    (row,) = [w for w in weapon_rows(declaration) if w["weapon_profile_id"] == _BOLT]
    status = submit(session, [row], [target], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    (pool,) = accepted_pools(session)
    assert not pool["targeting_rule_ids"]
    assert pool["hit_roll_modifier"] == 0
    request = begin(session)
    for i in range(9):
        request = _keep(session, request, row, target, _BOLT, i)
    steps = [payload_object(e.payload) for e in events(life, "attack_sequence_step")]
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    assert [(h["target_number"], h["modifier"]) for h in hits] == [(3, 0)] * 9
    assert exact_restore(life).pending_decision_request() == request
    result = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ranged-attached")).run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
