"""December stock Fluxmaster and Blue Horrors in staged Shooting and Fight phases."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256

import msgspec
import pytest

from tests.epic_challenge_helpers import epic_proposal, epic_request, submit_epic
from tests.factions.chaos_daemons.altered_reality import check_opposing_save, check_round_frequency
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
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.abilities import AbilityCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.boundary_sequencing import start_turn_context
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.enhancement_dice_overrides import (
    validate_enhancement_dice_override_history,
)
from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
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
from warhammer40k_core.engine.timing_window_events import record_timing_window_boundary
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


def _compact(attached: bool, *, challenge: bool = False, pink: bool = False) -> GameConfig:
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
            (
                ("leader", "000001464", 70),
                ("guard", "000002584", 150) if pink else ("guard", "000002583", 115),
            ),
        ),
        (
            "player-b",
            "army-beta",
            "shadow-legion",
            "purge-the-foe",
            (("caster", "000001148", 390),) if challenge else (("caster", "000001120", 310),),
        ),
    ):
        assert mission.force_disposition_id_for_player(player) == disposition
        (allowed,) = [d for d in catalog.detachments if d.detachment_id == det]
        assert disposition in allowed.force_disposition_ids
        assert allowed.detachment_point_cost == (3 if player == "player-a" else 2)
        assert all(sheet in allowed.unit_datasheet_ids for _, sheet, _ in entries)
        units: list[PlayerArmyListUnitPayload] = []
        for key, sheet, cost in entries:
            (model,) = catalog.datasheet_by_id(sheet).composition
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
            (220 if pink else 185) if player == "player-a" else 390 if challenge else 310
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


def _shoot_fluxmaster(
    *, attached: bool, seed: str | None = None
) -> tuple[GameLifecycle, LocalGameSession, str, str, dict[str, JsonValue]]:
    config = _compact(attached)
    if seed is not None:
        config = replace(config, private_rng_seed=seed * 32, turn_order=("player-b", "player-a"))
    _source(config)
    life, units = formation_model_scene(
        config=config,
        poses={
            # Keep the unrelated, unattached guard outside the firing lane and weapon range.
            "leader": (Pose.at(27 if attached else 34.25, 55),),
            "guard": compact_test_unit_poses(
                origin=Pose.at(30, 55 if attached else 4), model_count=10
            ),
            "caster": (Pose.at(40.55, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    guard, leader, lord = (units[k].unit_instance_id for k in ("guard", "leader", "caster"))
    assert life.state is not None
    view = rules_unit_view_by_id(state=life.state, unit_instance_id=guard if attached else leader)
    assert view.is_attached_rules_unit is attached
    assert len(view.alive_models()) == (11 if attached else 1)
    (bearer,) = units["leader"].own_model_ids()
    assert bearer in {model.model_instance_id for model in view.alive_models()}
    target = view.unit_instance_id
    (shooter,) = placed_alive_geometry_models_for_rules_unit(
        state=life.state, unit_instance_id=lord
    )
    victims = placed_alive_geometry_models_for_rules_unit(state=life.state, unit_instance_id=target)
    assert all(1 < shooter.range_to(model) < 18 for model in victims)
    if not attached:
        assert len(victims) == 1
        assert shooter.range_to(victims[0]) > 2
    if not attached:
        # Staged first turn. Retain the engine timing owner in the replay prefix.
        assert life.state.turn_order[0] == "player-b"
        window = start_turn_context(life.state).timing_window
        for completed in (False, True):
            record_timing_window_boundary(
                decisions=life.decision_controller, window=window, completed=completed
            )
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
    guard_target = target if attached else guard
    _verify_source(life, guard_target, leader, lord, attached)
    _verify_source(exact_restore(life), guard_target, leader, lord, attached)
    choose(session, lord, result_id="shooter")
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    (row,) = [w for w in weapon_rows(declaration) if w["weapon_profile_id"] == _BOLT]
    status = submit(session, [row], [target], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    (pool,) = accepted_pools(session)
    assert not pool["targeting_rule_ids"]
    assert pool["hit_roll_modifier"] == 0
    assert pool["target_unit_instance_id"] == target
    return life, session, target, bearer, row


def test_fluxmaster_attached_stealth_gives_one_cover_adjustment() -> None:
    life, session, target, bearer, row = _shoot_fluxmaster(attached=True)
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

    # Shared Stealth does not transfer the leader's personal save replacement.
    assert life.state is not None
    view = rules_unit_view_by_id(state=life.state, unit_instance_id=target)
    assert view.is_attached_rules_unit
    living = {model.model_instance_id for model in view.alive_models()}
    assert bearer in living
    guards = living - {bearer}
    assert len(guards) == 10
    army = life.state.army_definition_for_player("player-a")
    assert army is not None
    source = "40k-app:v1008:chaos-daemons:fluxmaster:000001464:altered-reality"
    (binding,) = (
        item
        for item in life.decision_controller.enhancement_dice_override_bindings
        if item.source_rule_id == source
    )
    assert binding.enhancement_id is None
    assert "save" in binding.roll_types
    assert binding.bearers(army, bearer) == (bearer,)
    assert all(binding.bearers(army, mid) == () for mid in guards)
    assert request.decision_type == "select_damage_allocation_model"
    assert request.actor_id == "player-a"
    assert {option.option_id for option in request.options} == guards
    allocation = payload_object(request.payload)
    pending_die = payload_object(allocation["save_die"])
    group = payload_object(allocation["allocation_group"])
    checkpoint = session.to_persistence_payload()
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id, option_id=bearer, result_id="divert-to-leader"
        )
    assert session.to_persistence_payload() == checkpoint
    chosen = request.options[0].option_id
    following = choose(session, chosen, result_id="guard-save")
    assert following.decision_type != "select_dice_result_override"
    saves = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "save"
    ]
    assert saves
    assert saves[0]["allocated_model_id"] == chosen
    assert saves[0]["weapon_profile_id"] == _BOLT
    assert saves[0]["allocation_group_id"] == group["group_id"]
    assert saves[0]["roll_state"] == pending_die["roll_state"]
    natural = saves[0]["unmodified_roll"]
    assert natural == pending_die["value"]
    assert type(natural) is int
    assert 1 <= natural < 6
    assert not events(life, "dice_result_overridden")
    assert exact_restore(life).pending_decision_request() == following
    suffix = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="ranged-attached-guard")
    ).run()
    assert suffix.reproduced_exactly
    assert suffix.reproduced_decision_count == result.reproduced_decision_count + 1


@pytest.mark.parametrize("seed", ["a1", "02"])
def test_unattached_fluxmaster_stealth_and_invulnerable_save_are_model_scoped(seed: str) -> None:
    life, session, target, bearer, row = _shoot_fluxmaster(attached=False, seed=seed)
    assert life.state is not None
    stealth = rules_unit_stealth_sources(
        state=life.state,
        target_unit_instance_id=target,
        runtime_modifier_registry=runtime_content_bundle(life).runtime_modifier_registry,
    )
    assert stealth is not None
    inventory: JsonValue = {"effects": [], "obscuring_models": None, "stealth": stealth}
    expected = (
        BENEFIT_OF_COVER_RULE_ID + ":" + sha256(canonical_json(inventory).encode()).hexdigest()
    )
    request = begin(session)
    for i in range(9):
        entry = _only_object(payload_object(request.payload)["modifiers"])
        assert payload_object(entry["modifier"])["modifier_id"] == expected
        request = _keep(session, request, row, target, _BOLT, i)
        if request.decision_type == "select_dice_result_override":
            break
        if any(
            payload_object(e.payload)["step"] == "save"
            for e in events(life, "attack_sequence_step")
        ):
            break
    declined: set[str] = set()
    for index in range(30):
        if request.decision_type != "select_dice_result_override":
            break
        assert request.actor_id == "player-a"
        offer = payload_object(request.payload)
        assert offer["model_id"] == bearer
        assert offer["roll_type"] == "save"
        roll_id = payload_text(offer["roll_id"])
        assert roll_id not in declined
        declined.add(roll_id)
        request = choose(session, "decline", result_id=f"keep-save-{index}")
    assert declined
    assert request.decision_type != "select_dice_result_override"
    steps = [payload_object(e.payload) for e in events(life, "attack_sequence_step")]
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    assert hits
    assert all((h["target_number"], h["modifier"]) == (3, 0) for h in hits)
    saves = [payload_object(s["payload"]) for s in steps if s["step"] == "save"]
    assert saves
    assert len(declined) == sum(save["unmodified_roll"] != 6 for save in saves)
    assert not events(life, "dice_result_overridden")
    for save in saves:
        assert save["allocated_model_id"] == bearer
        assert save["weapon_profile_id"] == _BOLT
        options = save["save_options"]
        assert isinstance(options, list)
        assert [
            (payload_object(o)["save_kind"], payload_object(o)["target_number"]) for o in options
        ] == [("armour", 7), ("invulnerable", 4)]
        roll = save["unmodified_roll"]
        assert type(roll) is int
        assert 1 <= roll <= 6
        assert save["successful"] is (roll >= 4)
        if roll >= 4:
            assert (save["save_kind"], save["target_number"], save["resolution_rule"]) == (
                "invulnerable",
                4,
                "invulnerable_save",
            )
        else:
            # Failed saves record the last checked option, even for a natural one.
            assert (save["save_kind"], save["target_number"]) == ("armour", 6)
            assert save["resolution_rule"] == ("unmodified_1" if roll == 1 else "failed")
    if seed == "a1":
        assert any(save["resolution_rule"] == "unmodified_1" for save in saves)
    else:
        assert [save["unmodified_roll"] for save in saves] == [2, 4, 4]
    assert exact_restore(life).pending_decision_request() == request
    result = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ranged-solo")).run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


def test_altered_reality_offer_follows_physical_save() -> None:
    life, session, target, bearer, row = _shoot_fluxmaster(attached=False, seed="02")
    request = begin(session)
    for i in range(9):
        if request.decision_type != "select_psychic_attack_modifier_ignores":
            break
        request = _keep(session, request, row, target, _BOLT, i)
    assert request.decision_type == "select_dice_result_override"
    assert request.actor_id == "player-a"
    assert {o.option_id for o in request.options} == {"decline", "use"}
    context = payload_object(request.payload)
    assert context["model_id"] == bearer
    assert context["roll_type"] == "save"
    assert payload_object(context["model_override"])["bearer_model_id"] == bearer
    assert payload_object(context["roll_state"])["current_total"] == 2
    assert exact_restore(life).pending_decision_request() == request
    for player in ("player-a", "player-b"):
        visible = session.view_for_context(viewer=ViewerContext.for_player(player))[
            "pending_decision"
        ]
        assert visible is not None
        assert visible["actor_id"] == "player-a"
        assert visible["decision_type"] == request.decision_type
        assert payload_object(visible["payload"])["model_override"] == context["model_override"]
        assert "private_rng_seed" not in canonical_json(visible["payload"])
    before = life.to_payload()
    with pytest.raises(GameLifecycleError, match="does not own"):
        session.submit_viewer_option(
            viewer=ViewerContext.for_player("player-b"),
            request_id=request.request_id,
            option_id="use",
            result_id="wrong-owner",
        )
    assert life.to_payload() == before
    assert life.state is not None
    cp = life.state.command_point_total("player-a")
    resources = [item.to_payload() for item in life.state.unit_resource_ledgers]
    nxt = choose(session, "use", result_id="use-reality")
    assert life.state.command_point_total("player-a") == cp
    assert [item.to_payload() for item in life.state.unit_resource_ledgers] == resources
    (event,) = events(life, "dice_result_overridden")
    override = payload_object(event.payload)
    assert override["roll_id"] == context["roll_id"]
    assert override["model_override"] == context["model_override"]
    assert nxt.decision_type != "select_dice_result_override"
    saves = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "save"
    ]
    assert saves[0]["allocated_model_id"] == bearer
    assert saves[0]["unmodified_roll"] == 6
    assert saves[0]["successful"] is True
    assert saves[0]["save_kind"] == "invulnerable"
    assert len(saves) > 1
    restored = exact_restore(life)
    assert restored.pending_decision_request() == nxt
    for field in ("ability_id", "source_rule_id", "bearer_model_id", "actor_id", "both"):
        history = deepcopy(life.decision_controller.to_payload())
        (record,) = [
            r for r in history["records"] if r["request"]["request_id"] == request.request_id
        ]
        data = payload_object(record["request"]["payload"])
        if field == "actor_id":
            record["request"]["actor_id"] = "player-b"
            record["result"]["actor_id"] = "player-b"
        elif field == "both":
            data["enhancement_override"] = data["model_override"]
        else:
            payload_object(data["model_override"])[field] = "wrong-owner"
        controller = DecisionController.from_payload(history)
        controller.enhancement_dice_override_bindings = (
            life.decision_controller.enhancement_dice_override_bindings
        )
        with pytest.raises(
            GameLifecycleError, match="one source" if field == "both" else "entitlement"
        ):
            validate_enhancement_dice_override_history(state=life.state, decisions=controller)
    check_round_frequency(restored, target, bearer)
    result = ReplayRunner.from_payload(session.replay_artifact(artifact_id="reality")).run()
    assert result.reproduced_exactly

    assert result.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize("step", ["hit", "wound"])
def test_altered_reality_applies_to_the_attackers_die(step: str) -> None:
    config = replace(
        _compact(False), private_rng_seed="02" * 32, turn_order=("player-a", "player-b")
    )
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(34.25, 55),),
            "guard": compact_test_unit_poses(origin=Pose.at(30, 4), model_count=10),
            "caster": (Pose.at(40.55, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    if step == "hit":
        from tests.factions.chaos_daemons.december_game import assert_selected_datasheet_binding
        from warhammer40k_core.engine.faction_content.runtime_evidence import (
            RuntimeEvidenceProvider,
        )

        ability = "000001464:altered-reality"
        source = "40k-app:v1008:chaos-daemons:fluxmaster:" + ability
        bundle = runtime_content_bundle(life)
        bindings = bundle.enhancement_dice_override_bindings
        (override,) = (item for item in bindings if item.source_rule_id == source)
        assert override.enhancement_id is None
        rest = tuple(item for item in bindings if item != override)
        assert_selected_datasheet_binding(
            config,
            bundle,
            datasheet_id="000001464",
            ability_id=ability,
            source=source,
            provider=RuntimeEvidenceProvider.DATASHEET_DICE_OVERRIDE,
            invalid=tuple(
                replace(bundle, enhancement_dice_override_bindings=changed)
                for changed in (
                    rest,
                    (*rest, replace(override, source_rule_id=source + ":drift")),
                    (*rest, replace(override, datasheet_id="000002583")),
                    (*rest, replace(override, ability_id=ability + ":drift")),
                    (*rest, replace(override, roll_types=("hit", "save"))),
                    (*rest, replace(override, replacement_value=5)),
                    (*rest, override, override),
                )
            ),
        )
    assert life.state is not None
    window = start_turn_context(life.state).timing_window
    for completed in (False, True):
        record_timing_window_boundary(
            decisions=life.decision_controller, window=window, completed=completed
        )
    session = formation_session(life)
    request = begin(session)
    assert request.decision_type == "select_shooting_unit", request
    choose(session, units["leader"].unit_instance_id, result_id="shooter")
    declaration = choose(session, "normal", result_id="normal")
    (row,) = [
        r
        for r in weapon_rows(declaration)
        if r["weapon_profile_id"] == "000001464:arcane-fireball:1"
    ]
    status = submit(session, [row], [units["caster"].unit_instance_id], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    request = begin(session)
    (bearer,) = units["leader"].own_model_ids()
    for index in range(6):
        assert request.decision_type == "select_dice_result_override", request
        assert request.actor_id == "player-a"
        offer = payload_object(request.payload)
        assert offer["model_id"] == bearer
        if offer["roll_type"] == step:
            break
        request = choose(session, "decline", result_id=f"decline-{index}")
    offer = payload_object(request.payload)
    assert offer["roll_type"] == step
    assert exact_restore(life).pending_decision_request() == request
    nxt = choose(session, "use", result_id=f"reality-{step}")
    assert nxt.decision_type != "select_dice_result_override"
    (event,) = events(life, "dice_result_overridden")
    assert payload_object(event.payload)["roll_id"] == offer["roll_id"]
    (resolved,) = [
        payload_object(s["payload"])
        for e in events(life, "attack_sequence_step")
        if (s := payload_object(e.payload))["step"] == step
        and s["attack_context_id"] == offer["attack_context_id"]
    ]
    assert resolved["unmodified_roll"] == 6
    assert exact_restore(life).pending_decision_request() == nxt
    result = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"fireball-{step}")
    ).run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
    if step == "hit":
        _next_round_reality(session, offer, units["caster"].unit_instance_id)


def _next_round_reality(
    original: LocalGameSession, first: dict[str, JsonValue], target: str
) -> None:
    from tests.support.sorcerer_native import native_choice

    saved = original.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    life = session.lifecycle
    paid = payload_object(first["model_override"])
    assert paid["battle_round"] == 1
    assert paid["turn_player_id"] == "player-a"
    assert paid["bearer_model_id"] == first["model_id"]
    assert paid["ability_id"] == "000001464:altered-reality"
    assert paid["source_rule_id"] == (
        "40k-app:v1008:chaos-daemons:fluxmaster:000001464:altered-reality"
    )
    saw_opponent = False
    for _ in range(48):
        q = begin(session)
        state = life.state
        assert state is not None
        turn = (state.battle_round, state.active_player_id)
        assert turn in {(1, "player-a"), (1, "player-b"), (2, "player-a")}
        if q.decision_type == "select_shooting_unit":
            assert q.actor_id == state.active_player_id
            if turn == (2, "player-a"):
                break
            if turn == (1, "player-b"):
                if not saw_opponent:
                    check_opposing_save(
                        session,
                        target,
                        payload_text(first["unit_id"]),
                        payload_text(first["model_id"]),
                    )
                saw_opponent = True
        assert q.decision_type in {
            "select_faction_rule_battle_round_option",
            "select_faction_rule_shooting_phase_start_option",
            "resolve_sequencing_order",
            "select_movement_unit",
            "select_movement_action",
            "select_shooting_unit",
            "select_charging_unit",
            "use_stratagem",
            "submit_stratagem_target_proposal",
        }, q
        native_choice(session)
    else:
        pytest.fail("Missing second-round shooting selection")
    assert saw_opponent
    assert life.state is not None
    assert life.state.current_battle_phase is BattlePhase.SHOOTING
    assert len(events(life, "shooting_declaration_accepted")) == 1
    assert len(events(life, "dice_result_overridden")) == 1
    choose(session, payload_text(first["unit_id"]), result_id="round-two-shooter")
    declaration = choose(session, "normal", result_id="round-two-normal")
    profile = "000001464:arcane-fireball:1"
    (weapon,) = [r for r in weapon_rows(declaration) if r["weapon_profile_id"] == profile]
    status = submit(session, [weapon], [target], "normal", result_id="round-two-declare")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    (pool,) = accepted_pools(session)
    assert pool["attacker_model_instance_id"] == first["model_id"]
    assert pool["weapon_instance_id"] == weapon["weapon_instance_id"]
    assert pool["target_unit_instance_id"] == target
    printed = payload_object(pool["weapon_profile"])
    assert printed["profile_id"] == profile
    assert printed["source_ids"] == ["40k-app:v1008:chaos-daemons:fluxmaster"]
    assert printed["keywords"] == ["Psychic"]
    assert payload_object(printed["attack_profile"])["fixed_attacks"] == 3
    assert payload_object(printed["skill"])["base"] == 3
    assert payload_object(printed["range_profile"])["distance_inches"] == 18
    assert payload_object(printed["strength"])["base"] == 5
    assert payload_object(printed["armor_penetration"])["base"] == -1
    damage = payload_object(printed["damage_profile"])
    assert damage["dice_expression"] == {"quantity": 1, "sides": 3, "modifier": 0}
    request = begin(session)
    for index in range(6):
        if request.decision_type != "use_stratagem":
            break
        assert "decline_stratagem_window" in {o.option_id for o in request.options}
        request = choose(session, "decline_stratagem_window", result_id=f"before-use-{index}")
    assert request.decision_type == "select_dice_result_override", request
    assert request.actor_id == "player-a"
    offer = payload_object(request.payload)
    assert offer["model_override"] == {**paid, "battle_round": 2}
    assert offer["model_id"] == first["model_id"]
    assert offer["unit_id"] == first["unit_id"]
    assert offer["sequence_id"] != first["sequence_id"]
    assert offer["roll_id"] != first["roll_id"]
    assert offer["roll_type"] in ("hit", "wound")
    assert payload_object(offer["roll_state"])["current_total"] != 6
    assert exact_restore(life).pending_decision_request() == request
    nxt = choose(session, "use", result_id="round-two-reality")
    for index in range(16):
        if nxt.decision_type != "use_stratagem":
            break
        assert "decline_stratagem_window" in {o.option_id for o in nxt.options}
        nxt = choose(session, "decline_stratagem_window", result_id=f"after-use-{index}")
    assert nxt.decision_type == "select_shooting_unit", nxt
    assert nxt.decision_type != "select_dice_result_override"
    assert exact_restore(life).pending_decision_request() == nxt
    one, two = (payload_object(e.payload) for e in events(life, "dice_result_overridden"))
    assert one["roll_id"] == first["roll_id"]
    assert two["roll_id"] == offer["roll_id"]
    assert two["model_override"] == offer["model_override"]
    (resolved,) = [
        payload_object(row["payload"])
        for event in events(life, "attack_sequence_step")
        if (row := payload_object(event.payload))["sequence_id"] == offer["sequence_id"]
        and row["step"] == offer["roll_type"]
        and row["attack_context_id"] == offer["attack_context_id"]
    ]
    assert resolved["weapon_profile_id"] == profile
    assert resolved["unmodified_roll"] == 6
    assert resolved["critical"] is True
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="round-two")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize("pink", [False, True], ids=["blue", "pink"])
def test_fluxmaster_defences_expire_after_precision_kill(pink: bool) -> None:
    spacing = 1.4 if pink else 1.15
    config = replace(
        _compact(True, challenge=True, pink=pink),
        private_rng_seed="01" * 32,
        turn_order=("player-b", "player-a"),
    )
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(27.8, 55),),
            "guard": tuple(
                Pose.at(30 + i * spacing, y) for y in (55, 55 + spacing) for i in range(5)
            ),
            "caster": (Pose.at(24.4, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    assert life.state is not None
    window = start_turn_context(life.state).timing_window
    for completed in (False, True):
        record_timing_window_boundary(
            decisions=life.decision_controller, window=window, completed=completed
        )
    life.state.gain_command_points(
        player_id="player-b",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    session = formation_session(life)
    req = epic_request(session, player="player-b")
    (caster,) = units["caster"].own_model_ids()
    before = life.state.command_point_total("player-b")
    submit_epic(session, req, epic_proposal(req, model_id=caster))
    (epic,) = life.state.stratagem_use_records
    assert (epic.player_id, epic.stratagem_id) == ("player-b", "epic-challenge")
    assert epic.command_point_cost == 1
    assert life.state.command_point_total("player-b") == before - 1
    shot = begin(session)
    assert shot.decision_type == "submit_melee_declaration"
    payload = payload_object(melee_payload(shot))
    entry = _only_object(payload["declarations"])
    entry["weapon_profile_id"] = "000001148:the-blade-of-shadows:strike"
    result = session.submit_parameterized_payload(
        request_id=shot.request_id, result_id="strike", payload=payload
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    request = begin(session)
    (leader,) = units["leader"].own_model_ids()
    assert (request.actor_id, request.decision_type) == ("player-b", "select_precision_allocation")
    request = choose(session, "allocation-group:character:" + leader, result_id="precision")
    declined: set[str] = set()
    for i in range(6):
        if request.decision_type != "select_dice_result_override":
            break
        context = payload_object(request.payload)
        assert (context["model_id"], context["roll_type"]) == (leader, "save")
        die = payload_text(context["roll_id"])
        assert die not in declined
        assert request.actor_id == "player-a"
        if not declined:
            assert payload_object(context["model_override"])["bearer_model_id"] == leader
            assert payload_object(context["roll_state"])["current_total"] != 6
            fork = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
            assert fork.lifecycle.pending_decision_request() == request
            after = choose(fork, "use", result_id="change-attached-save")
            assert after.decision_type != "select_dice_result_override"
            assert fork.lifecycle.state is not None
            assert fork.lifecycle.state.command_point_ledgers == life.state.command_point_ledgers
            (changed,) = events(fork.lifecycle, "dice_result_overridden")
            replacement = payload_object(changed.payload)
            assert replacement["roll_id"] == die
            assert replacement["model_override"] == context["model_override"]
            (saved,) = [
                row
                for event in events(fork.lifecycle, "attack_sequence_step")
                if (step := payload_object(event.payload))["step"] == "save"
                and (row := payload_object(step["payload"]))["allocated_model_id"] == leader
                and payload_object(payload_object(row["roll_state"])["original_result"])["roll_id"]
                == die
            ]
            assert saved["unmodified_roll"] == 6
            assert saved["successful"] is True
            assert exact_restore(fork.lifecycle).pending_decision_request() == after
            brief = ReplayRunner.from_payload(fork.replay_artifact(artifact_id="save")).run()
            assert brief.reproduced_exactly
            count = fork.decision_record_count() - FORMATION_DECISIONS
            assert brief.reproduced_decision_count == count
            assert life.pending_decision_request() == request
        declined.add(die)
        request = choose(session, "decline", result_id=f"retain-save-{i}")
    assert declined
    assert life.state.battlefield_state is not None
    assert leader in life.state.battlefield_state.removed_model_ids, request
    assert request.decision_type == "select_damage_allocation_model"
    assert request.actor_id == "player-a"
    # 19.04 retains the grant for the remainder of this attacking unit's attacks.
    middle = exact_restore(life)
    assert middle.state is not None
    snapshot = middle.to_payload()
    (retained,) = (
        item
        for item in snapshot["state"]["persisting_effects"]
        if isinstance(item["effect_payload"], dict)
        and item["effect_payload"].get("model_instance_id") == leader
        and payload_object(item["effect_payload"]).get("effect_kind")
        == "attack_scoped_attached_ability_source"
    )
    missing = deepcopy(snapshot)
    missing["state"]["persisting_effects"].remove(retained)
    with pytest.raises(GameLifecycleError, match="Attack ability source inventory drift"):
        GameLifecycle.from_payload(missing)
    # Dropping both copies cannot hide the pending casualty itself.
    (receipt,) = (
        row
        for row in missing["decisions"]["event_log"]
        if row["event_type"] == "attack_ability_source_retained" and row["payload"] == retained
    )
    receipt["event_type"] = "unrelated_receipt"
    with pytest.raises(GameLifecycleError, match="Attack ability source inventory drift"):
        GameLifecycle.from_payload(missing)
    during = rules_unit_view_by_id(
        state=middle.state, unit_instance_id=units["guard"].unit_instance_id
    )
    _, granted, _ = stealth_source_inventory(
        state=middle.state,
        target_unit_instance_id=during.unit_instance_id,
        runtime_modifier_registry=runtime_content_bundle(middle).runtime_modifier_registry,
    )
    assert granted == {m.model_instance_id for m in during.alive_models()}
    assert leader not in granted
    for i in range(6):
        if request.decision_type != "select_damage_allocation_model":
            break
        assert request.actor_id == "player-a"
        request = choose(session, request.options[0].option_id, result_id=f"allocate-guard-{i}")
    assert events(life, "melee_attack_sequence_completed"), request
    saves = [
        payload_object(part["payload"])
        for event in events(life, "attack_sequence_step")
        if (part := payload_object(event.payload))["step"] == "save"
    ]
    guards = set(units["guard"].own_model_ids())
    assert any(payload_text(save["allocated_model_id"]) in guards for save in saves)
    assert declined == {
        payload_text(payload_object(roll["original_result"])["roll_id"])
        for save in saves
        if save["allocated_model_id"] == leader
        and (roll := payload_object(save["roll_state"]))["current_total"] != 6
    }
    assert not events(life, "dice_result_overridden")
    assert events(life, "attack_ability_sources_expired")
    restored = exact_restore(life)
    revived = deepcopy(restored.to_payload())
    revived["state"]["persisting_effects"].append(retained)
    with pytest.raises(GameLifecycleError, match="Attack ability source inventory drift"):
        GameLifecycle.from_payload(revived)
    assert restored.state is not None
    view = rules_unit_view_by_id(
        state=restored.state, unit_instance_id=units["guard"].unit_instance_id
    )
    assert view.alive_models()
    _, covered, _ = stealth_source_inventory(
        state=restored.state,
        target_unit_instance_id=view.unit_instance_id,
        runtime_modifier_registry=runtime_content_bundle(restored).runtime_modifier_registry,
    )
    assert not covered
    (blade,) = [
        profile
        for item in config.army_catalog.wargear
        for profile in item.weapon_profiles
        if profile.profile_id == entry["weapon_profile_id"]
    ]
    for checkpoint, defender, modifier in ((middle, during, -1), (restored, view, 0)):
        assert checkpoint.state is not None
        hit = HitRollModifierContext(
            checkpoint.state,
            units["caster"].unit_instance_id,
            caster,
            defender.unit_instance_id,
            blade,
            BattlePhase.FIGHT,
        )
        registry = runtime_content_bundle(checkpoint).runtime_modifier_registry
        assert registry.hit_roll_modifier(hit) == modifier
    origin = session.replay_artifact(artifact_id="precision-expiry")
    replay = ReplayRunner.from_payload(origin).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


@pytest.mark.parametrize("melee", [False, True], ids=["focused", "combat"])
def test_fluxmaster_stock_attack_profiles_and_physical_replacement(melee: bool) -> None:
    from tests.support.section12_fixtures import decline_moves, select_fight

    config = replace(
        _compact(False), private_rng_seed="02" * 32, turn_order=("player-a", "player-b")
    )
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(34.25, 55),),
            "guard": compact_test_unit_poses(origin=Pose.at(30, 4), model_count=10),
            "caster": (Pose.at(38.55 if melee else 40.55, 55),),
        },
        battle_phase=BattlePhase.FIGHT if melee else BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    turn = start_turn_context(state).timing_window
    for closed in (False, True):
        record_timing_window_boundary(
            decisions=life.decision_controller, window=turn, completed=closed
        )
    source = units["leader"]
    (model,) = source.own_models
    bearer = model.model_instance_id
    target = units["caster"].unit_instance_id
    assert source.datasheet_id == "000001464"
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=source.unit_instance_id
    ) == ((target,) if melee else ())
    session = formation_session(life)
    gear = "000001464:" + ("herald-combat-weapon" if melee else "arcane-fireball")
    profile = gear + (":1" if melee else ":2")
    assert model.wargear_ids.count(gear) == 1
    if melee:
        start = decline_moves(session)
        assert start.actor_id == "player-a"
        request = select_fight(session, source.unit_instance_id)
        if request.decision_type == "select_fight_unit_grant":
            assert request.actor_id == "player-a"
            request = choose(session, "decline_fight_unit_grant", result_id="no-grant")
        assert request.decision_type == "submit_melee_declaration"
        (weapon,) = weapon_rows(request)
        assert weapon["engaged_target_unit_instance_ids"] == [target]
    else:
        start = begin(session)
        assert start.decision_type == "select_shooting_unit"
        assert start.actor_id == "player-a"
        choose(session, source.unit_instance_id, result_id="shooter")
        request = choose(session, "normal", result_id="normal")
        assert request.decision_type == "submit_shooting_declaration"
        modes = weapon_rows(request)
        assert {payload_text(row["weapon_profile_id"]) for row in modes} == {gear + ":1", profile}
        (weapon,) = [row for row in modes if row["weapon_profile_id"] == profile]
        assert all(row["weapon_instance_id"] == weapon["weapon_instance_id"] for row in modes)
    assert request.actor_id == "player-a"
    assert weapon["model_instance_id"] == bearer
    assert weapon["wargear_id"] == gear
    assert weapon["weapon_profile_id"] == profile
    assert exact_restore(life).pending_decision_request() == request
    if melee:
        status = declare(session)
        (accepted,) = events(life, "melee_declaration_accepted")
        receipt = payload_object(accepted.payload)
        assert receipt["request_id"] == request.request_id
        declarations = payload_object(receipt["proposal"])["declarations"]
        assert isinstance(declarations, list)
        (item,) = declarations
        declared = payload_object(item)
        assert declared["target_allocations"] == [{"target_unit_instance_id": target}]
        printed = payload_object(weapon["weapon_profile"])
    else:
        status = submit(session, [weapon], [target], "normal")
        (declared,) = accepted_pools(session)
        assert declared["target_unit_instance_id"] == target
        printed = payload_object(declared["weapon_profile"])
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    assert declared["attacker_model_instance_id"] == bearer
    assert declared["weapon_instance_id"] == weapon["weapon_instance_id"]
    assert declared["weapon_profile_id"] == profile
    assert printed["profile_id"] == profile
    assert printed["source_ids"] == ["40k-app:v1008:chaos-daemons:fluxmaster"]
    assert printed["keywords"] == (
        ["Psychic"] if melee else ["Devastating Wounds", "Hazardous", "Psychic"]
    )
    assert payload_object(printed["attack_profile"])["fixed_attacks"] == 3
    assert payload_object(printed["skill"])["base"] == (4 if melee else 3)
    assert payload_object(printed["strength"])["base"] == (4 if melee else 6)
    assert payload_object(printed["armor_penetration"])["base"] == (-1 if melee else -2)
    damage = payload_object(printed["damage_profile"])
    if melee:
        assert damage["fixed_damage"] == 1
    else:
        assert damage["dice_expression"] == {"quantity": 1, "sides": 3, "modifier": 0}

    psychic_contexts: list[str] = []

    def retain_melee_penalty(menu: DecisionRequest) -> DecisionRequest:
        assert melee
        assert menu.actor_id == "player-a"
        assert menu.decision_type == "select_psychic_attack_modifier_ignores"
        context = payload_object(menu.payload)
        assert context["attacker_model_instance_id"] == bearer
        assert context["weapon_profile_id"] == profile
        assert context["target_unit_instance_id"] == target
        assert context["source_phase"] == "fight"
        assert context["hit_roll_modifier"] == -1
        modifier = _only_object(context["modifiers"])
        assert modifier["kind"] == "hit_roll"
        assert payload_object(modifier["modifier"])["source_id"] == (
            "gw-11e-phase17e-faction-coverage-2026-27:phase17e:chaos-daemons:shadow-legion:rule:source-text"
        )
        psychic_contexts.append(payload_text(context["attack_context_id"]))
        assert "keep-all-modifiers" in {o.option_id for o in menu.options}
        return choose(session, "keep-all-modifiers", result_id=f"retain-{len(psychic_contexts)}")

    step = "hit" if melee else "wound"
    for index in range(6):
        pending = begin(session)
        if pending.decision_type == "select_psychic_attack_modifier_ignores":
            retain_melee_penalty(pending)
            continue
        assert pending.decision_type == "select_dice_result_override", pending
        assert pending.actor_id == "player-a"
        offer = payload_object(pending.payload)
        assert offer["model_id"] == bearer
        entitlement = payload_object(offer["model_override"])
        assert entitlement["bearer_model_id"] == bearer
        assert entitlement["datasheet_id"] == source.datasheet_id
        assert entitlement["ability_id"] == "000001464:altered-reality"
        assert entitlement["source_rule_id"] == (
            "40k-app:v1008:chaos-daemons:fluxmaster:000001464:altered-reality"
        )
        assert entitlement["replacement_value"] == 6
        assert "enhancement_id" not in entitlement
        if offer["roll_type"] == step:
            break
        assert offer["roll_type"] == "hit"
        choose(session, "decline", result_id=f"decline-{index}")
    else:
        pytest.fail(f"No issued Fluxmaster {step} option")
    assert exact_restore(life).pending_decision_request() == pending
    nxt = choose(session, "use", result_id=f"reality-{step}")
    assert nxt.decision_type != "select_dice_result_override"
    for _ in range(2):
        if nxt.decision_type != "select_psychic_attack_modifier_ignores":
            break
        nxt = retain_melee_penalty(nxt)
    (override,) = events(life, "dice_result_overridden")
    assert payload_object(override.payload)["roll_id"] == offer["roll_id"]
    (completed,) = events(life, "attack_sequence_completed")
    assert payload_object(completed.payload)["sequence_id"] == offer["sequence_id"]
    steps = [payload_object(event.payload) for event in events(life, "attack_sequence_step")]
    assert all(item["sequence_id"] == offer["sequence_id"] for item in steps)
    hits = [payload_object(row["payload"]) for row in steps if row["step"] == "hit"]
    assert len(hits) == 3
    assert all(hit["weapon_profile_id"] == profile for hit in hits)
    (changed,) = (
        payload_object(row["payload"])
        for row in steps
        if row["attack_context_id"] == offer["attack_context_id"] and row["step"] == step
    )
    assert changed["weapon_profile_id"] == profile
    assert changed["unmodified_roll"] == 6
    assert changed["critical"] is True
    hazards = events(life, "hazardous_test_resolved")
    effects = events(life, "devastating_wounds_mortal_wounds_applied")
    if melee:
        assert psychic_contexts == [
            row["attack_context_id"] for row in steps if row["step"] == "hit"
        ]
        assert all(hit["modifier"] == -1 for hit in hits)
        assert not hazards
        assert not effects
        assert any(
            row["step"] == "wound" and row["attack_context_id"] == offer["attack_context_id"]
            for row in steps
        )
    else:
        (hazard,) = hazards
        checked = payload_object(hazard.payload)
        assert checked["sequence_id"] == offer["sequence_id"]
        assert checked["attacking_unit_instance_id"] == source.unit_instance_id
        assert checked["hazardous_weapon_instance_ids"] == [weapon["weapon_instance_id"]]
        assert checked["hazardous_weapon_profile_ids"] == [profile]
        dice = payload_object(checked["roll_state"])["current_values"]
        assert isinstance(dice, list)
        (die,) = dice
        assert type(die) is int
        assert 1 <= die <= 6
        assert checked["successful"] is (die > 2)
        assert checked["mortal_wounds"] == int(die <= 2)
        (application,) = (
            payload_object(row["payload"])
            for row in steps
            if row["step"] == "damage" and row["attack_context_id"] == offer["attack_context_id"]
        )
        assert application["saving_throw"] is None
        packet = payload_object(application["deferred_mortal_wounds"])
        assert packet["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert packet["source_model_instance_id"] == bearer
        assert packet["target_unit_instance_id"] == target
        assert payload_object(packet["source_weapon_profile"])["profile_id"] == profile
        damage_count = packet["mortal_wounds"]
        assert type(damage_count) is int
        assert 1 <= damage_count <= 3
        applied_ids: list[str] = []
        for effect in effects:
            body = payload_object(effect.payload)
            assert body["sequence_id"] == offer["sequence_id"]
            assert body["target_unit_instance_id"] == target
            ids = body["attack_context_ids"]
            assert isinstance(ids, list)
            applied_ids.extend(payload_text(i) for i in ids)
        assert applied_ids.count(payload_text(offer["attack_context_id"])) == 1
    assert exact_restore(life).pending_decision_request() == nxt
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="flux-weapons")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS


def test_shocked_fluxmaster_can_still_replace_its_own_hit() -> None:
    from tests.factions.chaos_daemons.altered_reality import check_shocked_bearer

    config = replace(
        _compact(False), private_rng_seed="0e" * 32, turn_order=("player-a", "player-b")
    )
    life, units = formation_model_scene(
        config=config,
        poses={
            "leader": (Pose.at(27, 55),),
            "guard": compact_test_unit_poses(origin=Pose.at(30, 4), model_count=10),
            "caster": (Pose.at(40.55, 55),),
        },
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-a",
    )
    check_shocked_bearer(life, units["leader"], units["caster"].unit_instance_id)
