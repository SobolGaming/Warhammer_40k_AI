"""Changecaster, v1008. Real phase decisions after the compact formation checkpoint."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import december_config, events, exact_restore
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    pending,
    shooting_request,
    weapon_rows,
)
from tests.support.section11_fixtures import begin
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.battle_shock import battle_shock_leadership_target_for_rules_unit
from warhammer40k_core.engine.battlefield_state import ModelPlacement
from warhammer40k_core.engine.catalog_selected_target_effects import (
    SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE as CHOICE,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnitPayload,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit,
    present_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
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

STORM = "40k-app:v1008:chaos-daemons:changecaster:000001462:storm-of-mutating-sorcery"
FIREBALL = "000001462:arcane-fireball:1"
FLAMES = "000002583:coruscating-blue-flames:1"


def _config(attached: bool, *, syll_leading: bool | None = None) -> GameConfig:
    cfg = december_config()
    assert not cfg.allow_legacy_non_strict_rosters
    entries = (
        (("leader", "000001462", 60), ("guard", "000002583", 115)),
        (("anchor", "000001148", 390), ("infantry", "000001142", 90)),
    )
    reqs: list[ArmyMusterRequest] = []
    for idx, (det, disp, items) in enumerate(
        zip(
            ("daemonic-incursion", "shadow-legion"),
            ("take-and-hold", "purge-the-foe"),
            entries,
            strict=True,
        )
    ):
        pid = cfg.player_ids[idx]
        aid = f"storm-{idx}"
        units: list[PlayerArmyListUnitPayload] = []
        roster = list(items)
        if idx == 1 and syll_leading is not None:
            det, disp = "daemonic-incursion", "take-and-hold"
            roster[0] = ("syll", "000001649", 120)
        for key, did, pts in roster:
            ds = cfg.army_catalog.datasheet_by_id(did)
            units.append(
                {
                    "declared_points": pts,
                    "selection": {
                        "datasheet_id": did,
                        "unit_selection_id": key,
                        "mustering_option_selections": [],
                        "wargear_selections": [],
                        "model_profile_selections": [
                            {"model_profile_id": p.model_profile_id, "model_count": k.min_models}
                            for p, k in zip(ds.model_profiles, ds.composition, strict=True)
                        ],
                    },
                }
            )
        lead = units[0]["selection"]
        raw: dict[str, object] = {
            **BASE,
            "name": aid,
            "army_list_id": aid,
            "force_disposition_id": disp,
            "attachment_declarations": [
                {"bodyguard_unit_selection_id": "guard", "source_unit_selection_id": "leader"}
            ]
            if attached and not idx
            else [{"bodyguard_unit_selection_id": "infantry", "source_unit_selection_id": "syll"}]
            if idx == 1 and syll_leading
            else [],
            "detachment_selection": {
                "detachment_ids": [det],
                "enhancement_ids": [],
                "faction_id": "chaos-daemons",
                "stratagem_ids": [],
            },
            "units": units,
            "declared_total_points": sum(u["declared_points"] for u in units),
            "warlord_selection": {
                "model_index": 1,
                "unit_selection_id": lead["unit_selection_id"],
                "model_profile_id": lead["model_profile_selections"][0]["model_profile_id"],
                "source_id": f"player-army-list:{aid}:warlord",
            },
        }
        reqs.append(
            army_muster_request_from_player_army_list(
                catalog=cfg.army_catalog,
                army_list=player_army_list_from_json_bytes(json.dumps(raw).encode()),
                army_id=aid,
                player_id=pid,
            )
        )
    if syll_leading is not None:
        # Shadow Legion excludes Epic Heroes other than Be'lakor.
        from warhammer40k_core.engine.mission_setup import MissionSetup
        from warhammer40k_core.engine.tournament import current_tournament_muster

        mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
        layout = "take-and-hold-vs-take-and-hold-layout-1"
        return replace(
            cfg,
            army_muster_requests=tuple(reqs),
            mission_setup=MissionSetup.from_mission_pack(
                mission_pack=mash.mission_pack,
                mission_pool_entry_id=f"mission-{layout}",
                terrain_layout_id=layout,
                attacker_player_id=reqs[0].player_id,
                attacker_force_disposition_id=reqs[0].force_disposition_id,
                defender_player_id=reqs[1].player_id,
                defender_force_disposition_id=reqs[1].force_disposition_id,
            ),
        )
    return replace(cfg, army_muster_requests=tuple(reqs))


def _formation(
    attached: bool, *, rear_guard: bool = False, syll_leading: bool | None = None
) -> GameLifecycle:
    cfg = _config(attached, syll_leading=syll_leading)
    page = (
        sources.source_package(sources.BOUNDED_ID)
        .source_catalog.source_text_by_id("faction-app:chaos-daemons:datasheet:changecaster")
        .raw_text
    )
    ds = cfg.army_catalog.datasheet_by_id("000001462")
    abilities = [a for a in ds.abilities if a.ability_id.startswith(ds.datasheet_id + ":")]
    assert len(abilities) == 2
    assert all(a.effect_description in page for a in abilities)
    poses = {
        "leader": (Pose.at(12.1, 3),),
        "guard": tuple(Pose.at(13.8 + 1.2 * (i % 5), 2 + 1.3 * (i // 5)) for i in range(10)),
        "anchor": (Pose.at(30, 5.25),),
        "infantry": tuple(Pose.at(23 + 1.5 * (i % 5), 2 + 1.5 * (i // 5)) for i in range(10)),
    }
    if syll_leading is not None:
        del poses["anchor"]
        poses["syll"] = (Pose.at(23.2, 5.25),)
    if syll_leading is False:
        # Keep the unrelated infantry outside the caster's fire lane.
        poses["infantry"] = tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5))
    if rear_guard:
        # Mirror the Blue ranks behind the stationary caster, preserving his fire lane.
        poses["guard"] = tuple(Pose.at(10.4 - 1.2 * (i % 5), 2 + 1.3 * (i // 5)) for i in range(10))
    life, us = formation_model_scene(
        config=cfg, poses=poses, battle_phase=BattlePhase.SHOOTING, turn_player_id="player-a"
    )

    assert {a.source_id for a in abilities} == {
        STORM,
        STORM.removesuffix("storm-of-mutating-sorcery") + "changecaster",
    }
    state = life.state
    assert state is not None
    model = us["guard"].own_models[0]
    (weapon,) = (
        p
        for g in cfg.army_catalog.wargear
        if g.wargear_id in model.wargear_ids
        for p in g.weapon_profiles
        if p.profile_id == FLAMES
    )
    assert WeaponKeyword.SUSTAINED_HITS not in weapon.keywords
    actor = rules_unit_view_by_id(state=state, unit_instance_id=us["guard"].unit_instance_id)
    modified = runtime_content_bundle(life).runtime_modifier_registry.modified_weapon_profile(
        WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.SHOOTING,
            attacking_unit_instance_id=actor.unit_instance_id,
            attacker_model_instance_id=model.model_instance_id,
            target_unit_instance_id=us["infantry"].unit_instance_id,
            weapon_profile=weapon,
        )
    )
    assert (WeaponKeyword.SUSTAINED_HITS in modified.keywords) is attached
    return life


def _advance(s: LocalGameSession, q: DecisionRequest) -> None:
    preference = {
        "continue_to_shooting",
        "decline",
        "keep",
        "keep_all_modifiers",
        "keep-all-modifiers",
        "keep-all-rerolls",
    }
    assert q.options
    choose(
        s,
        q,
        next((o.option_id for o in q.options if o.option_id in preference), q.options[0].option_id),
    )


def _shoot(life: GameLifecycle, *, bearer: bool, target: str, sullen: bool = True) -> None:
    session = formation_session(life)
    q = begin(session)
    for _ in range(10):
        if q.decision_type == "select_shooting_unit":
            break
        _advance(session, q)
        q = pending(session)
    state = life.state
    assert state is not None
    guard = rules_unit_view_by_id(state=state, unit_instance_id="storm-0:guard").unit_instance_id
    q = shooting_request(session, guard)
    profile = FIREBALL if bearer else FLAMES
    count = 1 if bearer else 2
    selected = [i for i in weapon_rows(q) if i["weapon_profile_id"] == profile][:count]
    assert len(selected) == count
    declare_shooting(session, q, selected, [target] * count)
    for _ in range(80):
        q = pending(session)
        if q.decision_type in (CHOICE, "select_shooting_unit", "select_charging_unit"):
            break
        _advance(session, q)
    else:
        raise AssertionError("Shooting did not resolve")
    steps = [payload_object(e.payload) for e in events(life, "attack_sequence_step")]
    hits = [payload_object(step["payload"]) for step in steps if step["step"] == "hit"]
    assert any(h["successful"] for h in hits)
    if not bearer or target not in {"storm-1:infantry", "attached-unit:storm-1:infantry"}:
        assert q.decision_type != CHOICE
        assert not events(life, "catalog_post_shoot_hit_target_effect_requested")
        assert not events(life, "battle_shock_test_resolved")
        if not bearer:
            critical = [h for h in hits if h["critical"]]
            assert critical
            assert all(h["generated_hits"] == 2 for h in critical)
        if target == "storm-1:syll":
            restored = exact_restore(life)
            assert restored.state is not None
            assert rules_unit_view_by_id(
                state=restored.state, unit_instance_id=target
            ).alive_models()
            assert (
                ReplayRunner.from_payload(
                    session.replay_artifact(artifact_id="storm-monster-alone")
                )
                .run()
                .reproduced_exactly
            )
        return
    assert q.decision_type == CHOICE
    assert payload_object(q.payload)["available_target_unit_instance_ids"] == [target]
    assert exact_restore(life).pending_decision_request() == q
    # Measure after the volley, since casualties can remove the nearest targets.
    state = life.state
    assert state is not None
    victims = rules_unit_view_by_id(state=state, unit_instance_id=target)
    survivors = present_geometry_models_for_rules_unit(state=state, unit_instance_id=target)
    for component, in_range in (("storm-0:guard", sullen), ("storm-0:leader", False)):
        models = placed_alive_geometry_models_for_component_unit(
            state=state, component_unit_instance_id=component
        )
        distance = min(
            shapely_backend.base_footprint_distance(a.base, a.pose, b.base, b.pose)
            for a in models
            for b in survivors
        )
        assert (distance <= 6) is in_range
    base = battle_shock_leadership_target_for_rules_unit(
        victims,
        current_model_ids=tuple(model.model_instance_id for model in victims.alive_models()),
        ability_index=runtime_content_bundle(life).ability_indexes_by_player_id[
            victims.owner_player_id
        ],
        state=None,
    )
    (option,) = q.options
    choose(session, q, option.option_id)
    (shock,) = events(life, "battle_shock_test_resolved")
    evidence = payload_object(shock.payload)
    assert evidence["target_unit_instance_id"] == target
    assert evidence["selection_clause_id"] == f"{STORM}:clause:001"
    assert evidence["effect_clause_id"] == f"{STORM}:clause:002"
    result = payload_object(evidence["battle_shock_result"])
    request = payload_object(result["request"])
    assert request["unit_instance_id"] == target
    threshold = base + int(sullen)
    assert request["leadership_target"] == result["leadership_target"] == threshold
    total = result["total"]
    assert type(total) is int
    assert result["passed"] is (total >= threshold)
    exact_restore(life)
    stats = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="changecaster-storm-native")
    ).run()
    assert stats.reproduced_exactly


def test_unled_blue_horrors_have_no_changecaster_grant() -> None:
    _formation(False)


def test_storm_requires_the_bearer_to_hit_infantry() -> None:
    start = _formation(True).to_payload()
    for bearer, target in ((True, "infantry"), (False, "infantry"), (True, "anchor")):
        _shoot(GameLifecycle.from_payload(start), bearer=bearer, target="storm-1:" + target)


def test_storm_outside_sullen_range_uses_unmodified_leadership() -> None:
    _shoot(_formation(True, rear_guard=True), bearer=True, target="storm-1:infantry", sullen=False)


@pytest.mark.parametrize("leading", [False, True])
def test_storm_checks_the_hit_rules_unit_infantry_keyword(leading: bool) -> None:
    life = _formation(True, syll_leading=leading)
    state = life.state
    assert state is not None
    view = rules_unit_view_by_id(state=state, unit_instance_id="storm-1:syll")
    assert view.unit_instance_id == (
        "attached-unit:storm-1:infantry" if leading else "storm-1:syll"
    )
    (prince,) = (c.unit for c in view.components if c.unit.unit_instance_id == "storm-1:syll")
    assert prince.datasheet_id == "000001649"
    assert "MONSTER" in prince.keywords
    assert "INFANTRY" not in prince.keywords
    assert ("INFANTRY" in view.keywords) is leading
    assert "MONSTER" in view.keywords
    _shoot(life, bearer=True, target=view.unit_instance_id)


@pytest.mark.parametrize("attached", [False, True], ids=["blue-alone", "with-changecaster"])
def test_blue_infiltration_requires_every_component(attached: bool) -> None:
    from tests.deployment_submission_helpers import deployment_placement_payload_for_request
    from tests.support.section02_consumers import payload_text
    from warhammer40k_core.engine.phase import LifecycleStatusKind

    session = LocalGameSession()
    session.start(_config(attached))
    for kind, option in (
        ("select_secondary_missions", "fixed:assassination:bring_it_down"),
        ("select_reserve_declaration", "complete_reserve_declarations"),
    ):
        for actor in ("player-a", "player-b"):
            q = begin(session)
            assert q.decision_type == kind
            assert q.actor_id == actor
            choose(session, q, option)
    q = begin(session)
    assert q.decision_type == "select_deployment_unit"
    assert q.actor_id == "player-b"
    choose(session, q, "deploy:storm-1:anchor")
    q = begin(session)
    placed = session.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="defender",
        payload=deployment_placement_payload_for_request(
            session.lifecycle, request=q, pose_factory=lambda _i, _p, _m: Pose.at(40.8, 2.4)
        ),
    )
    assert placed.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, placed
    q = begin(session)
    assert q.actor_id == "player-a"
    assert q.decision_type == "select_deployment_unit"
    state = session.lifecycle.state
    assert state is not None
    blue = rules_unit_view_by_id(state=state, unit_instance_id="storm-0:guard")
    assert blue.is_attached_rules_unit is attached
    assert len(blue.alive_models()) == 10 + int(attached)
    choose(session, q, "deploy:" + blue.unit_instance_id)
    q = begin(session)
    assert q.actor_id == "player-a"
    assert q.decision_type == "submit_deployment_placement"
    saved = session.to_persistence_payload()
    resumed = LocalGameSession.from_persistence_payload(saved)
    assert resumed.to_persistence_payload() == saved
    assert begin(resumed) == q

    def place(index: int, _player: str, _model: str) -> Pose:
        return Pose.at(2 + 1.4 * (index % 5), 37 + 1.4 * (index // 5))

    midfield = deployment_placement_payload_for_request(
        resumed.lifecycle, request=q, pose_factory=place
    )
    result = resumed.submit_parameterized_payload(
        request_id=q.request_id, result_id="midfield", payload=midfield
    )
    expected = midfield
    if attached:
        assert result.status_kind is LifecycleStatusKind.INVALID, result
        details = payload_object(result.payload)
        assert details["invalid_reason"] == "deployment_placement_invalid"
        violations = details["violations"]
        assert isinstance(violations, list)
        assert [payload_object(item)["violation_code"] for item in violations] == [
            *(["deployment_zone_violation"] * 12),
            "infiltrators_keyword_required",
        ]
        assert {
            payload_text(payload_object(item)["model_instance_id"]) for item in violations[:-2]
        } == {model.model_instance_id for model in blue.alive_models()}
        assert resumed.to_persistence_payload() == saved
        assert begin(resumed) == q
        expected = deployment_placement_payload_for_request(
            resumed.lifecycle,
            request=q,
            pose_factory=lambda i, _p, _m: Pose.at(3 + 1.4 * (i % 5), 55 + 1.4 * (i // 5)),
        )
        result = resumed.submit_parameterized_payload(
            request_id=q.request_id, result_id="home", payload=expected
        )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
    defender, deployment = events(resumed.lifecycle, "deployment_unit_placed")
    assert payload_object(defender.payload)["player_id"] == "player-b"
    data = payload_object(deployment.payload)
    assert data["player_id"] == "player-a"
    assert data["unit_instance_id"] == blue.unit_instance_id
    assert payload_object(data["resolution"])["proposal"] == expected
    assert payload_object(data["resolution"])["violations"] == []
    exact_restore(resumed.lifecycle)
    replay = ReplayRunner.from_payload(
        resumed.replay_artifact(artifact_id="blue-infiltration")
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == resumed.decision_record_count()


@pytest.mark.parametrize(
    "scene",
    ["vacancy", "split-refilled", "wounded-herald", "wounded-after-split", "heal-or-return"],
)
def test_storm_rechecks_manifestation_capacity_after_split(scene: str) -> None:
    """A dead original can coexist with a full unit when Split succeeds."""
    from tests.factions.chaos_daemons.enrapturess import assert_replay, psychic_melee_config, resume
    from tests.factions.chaos_daemons.horror_leaders import BLUE, CASTER, horror_roster
    from tests.order89_healing_helpers import wound_models_with_recorded_priority
    from tests.support.section02_consumers import payload_text
    from tests.support.section11_fixtures import choose as select_option
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        army_rule,
    )
    from warhammer40k_core.engine.movement_proposals import PlacementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import LifecycleStatusKind

    after_split = scene == "wounded-after-split"
    mixed = scene == "heal-or-return"
    wounded = scene == "wounded-herald" or after_split or mixed
    refilled = scene == "split-refilled" or after_split
    config = horror_roster(CASTER, BLUE, attached=wounded, seed="01")
    ours, opponent = config.army_muster_requests
    theirs = replace(
        psychic_melee_config(friendly=False).army_muster_requests[0],
        player_id=opponent.player_id,
        army_id=opponent.army_id,
        force_disposition_id=opponent.force_disposition_id,
        detachment_selection=opponent.detachment_selection,
    )
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(ours, theirs)),
        poses={
            "leader": (Pose.at(26.9, 55.7) if wounded else Pose.at(18, 55),),
            "guard": tuple(Pose.at(29 + i * 1.4, y) for y in (55, 56.4) for i in range(5)),
            "caster": (Pose.at(40.5, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert life.state is not None
    uid = rules_unit_view_by_id(
        state=life.state, unit_instance_id=units["guard"].unit_instance_id
    ).unit_instance_id
    (leader,) = units["leader"].own_model_ids()
    if wounded:
        wound_models_with_recorded_priority(life, uid, (leader,))
        life = exact_restore(life)
    s = formation_session(life)
    assert life.state is not None
    field = life.state.battlefield_state
    assert field is not None
    assert army_rule.unit_within_shadow_of_chaos(
        state=life.state, player_id="player-a", unit_instance_id=uid
    )
    if wounded:
        (before,) = [
            m
            for m in rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
            if m.model_instance_id == leader
        ]
        assert before.current_wounds == before.initial_wounds - 1
    assert begin(s).decision_type == "select_shooting_unit"
    q = shooting_request(s, units["caster"].unit_instance_id)
    (row,) = [w for w in weapon_rows(q) if w["weapon_profile_id"] == "000001462:arcane-fireball:1"]
    if after_split or mixed:
        from tests.support.section04_fixtures import shooting_payload

        shot = s.submit_parameterized_payload(
            request_id=q.request_id,
            result_id="arcane-fireball",
            payload=shooting_payload(q, [row], [uid]),
        )
        assert shot.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    else:
        declare_shooting(s, q, [row], [uid])
    allocations = 1 if wounded else 3
    for i in range(allocations):
        q = begin(s)
        assert q.decision_type == "select_damage_allocation_model"
        assert q.actor_id == "player-a"
        selected = q.options[-1 if refilled and i == 2 else 0]
        result_id = f"defend-{i}" if after_split or mixed else f"step-{i}"
        select_option(s, selected.option_id, result_id=result_id)
    q = begin(s)
    assert q.decision_type == CHOICE
    (storm,) = q.options
    q = select_option(
        s,
        storm.option_id,
        result_id="test" if mixed else "storm" if after_split else f"step-{allocations}",
    )
    (test,) = events(life, "battle_shock_test_resolved")
    result = payload_object(payload_object(test.payload)["battle_shock_result"])
    assert result["passed"] is True
    rolls = events(life, "catalog_model_materialization_roll_resolved")
    lost = None
    if scene == "wounded-herald":
        assert not rolls
    else:
        (roll,) = rolls
        info = payload_object(roll.payload)
        assert info["successful"] is refilled
        lost = payload_text(info["destroyed_model_instance_id"])
        assert lost in units["guard"].own_model_ids()
        assert q.actor_id == "player-a"
    if mixed:
        assert lost is not None
        _assert_manifestation_alternatives(
            s, uid, field.model_placement_by_id(leader), field.model_placement_by_id(lost)
        )
        return
    if refilled:
        assert lost is not None
        assert q.decision_type == "submit_catalog_model_materialization_placement"
        ids = payload_object(q.payload)["model_instance_ids"]
        assert isinstance(ids, list)
        (mid,) = ids
        slot = field.model_placement_by_id(lost)
        proposal = PlacementProposalPayload(
            proposal_request_id=q.request_id,
            proposal_kind=ProposalKind.MODEL_MATERIALIZATION,
            unit_instance_id=slot.unit_instance_id,
            placement_kind=BattlefieldPlacementKind.SPLIT_UNIT,
            attempted_placement=UnitPlacement(
                army_id=slot.army_id,
                player_id=slot.player_id,
                unit_instance_id=slot.unit_instance_id,
                model_placements=(replace(slot, model_instance_id=payload_text(mid)),),
            ),
        )
        s = resume(s)
        life = s.lifecycle
        status = s.submit_parameterized_payload(
            request_id=q.request_id,
            result_id="split-0" if after_split else "split-4",
            payload=validate_json_value(proposal.to_payload()),
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert life.state is not None
        live = rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
        expected = (set(units["guard"].own_model_ids()) - {lost}) | {payload_text(mid)}
        if wounded:
            expected.add(leader)
        assert {m.model_instance_id for m in live} == expected
    if wounded:
        assert not events(life, "chaos_daemons_daemonic_manifestation_revival_pending")
        (healing,) = events(life, "chaos_daemons_daemonic_manifestation_healing_resolved")
        heal = payload_object(healing.payload)
        assert heal["battle_shock_result_id"] == result["result_id"]
        assert heal["unit_instance_id"] == uid
        if after_split:
            (birth,) = events(life, "catalog_models_materialized")
            history = life.decision_controller.event_log.records
            assert history.index(test) < history.index(birth) < history.index(healing)
        assert life.state is not None
        living = rules_unit_view_by_id(state=life.state, unit_instance_id=uid).alive_models()
        (restored,) = [m for m in living if m.model_instance_id == leader]
        assert restored.current_wounds == restored.initial_wounds
        assert len(living) == 11
        assert begin(s).decision_type == "select_charging_unit"
        assert_replay(s)
        return
    assert lost is not None
    (roll,) = rolls
    if refilled:
        assert not events(life, "chaos_daemons_daemonic_manifestation_revival_pending")
        (outcome,) = events(life, "chaos_daemons_daemonic_manifestation_no_effect")
        reason = payload_object(outcome.payload)
        assert reason["no_effect_reason"] == "battleline_unit_at_or_above_starting_strength"
        assert reason["battle_shock_result_id"] == result["result_id"]
        assert begin(s).decision_type == "select_charging_unit"
    else:
        assert q.decision_type == "select_healing_model"
        (outcome,) = events(life, "chaos_daemons_daemonic_manifestation_revival_pending")
        reason = payload_object(outcome.payload)
        assert reason["eligible_destroyed_model_ids"] == [lost]
        assert reason["battle_shock_result_id"] == result["result_id"]
        s = resume(s)
        finish = next(o.option_id for o in q.options if o.option_id.endswith(":finish"))
        assert select_option(s, finish, result_id="decline").decision_type == "select_charging_unit"
    history = life.decision_controller.event_log.records
    assert history.index(test) < history.index(roll) < history.index(outcome)
    proof = payload_object(reason["d3_result"])
    die = payload_object(proof["source_d6_result"])
    assert die["source"] == "rng"
    assert proof["value"] in (1, 2, 3)
    assert_replay(s)


def _assert_manifestation_alternatives(
    session: LocalGameSession, uid: str, herald_slot: ModelPlacement, slot: ModelPlacement
) -> None:
    from copy import deepcopy

    from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
    from tests.support.section11_fixtures import choose as select_option
    from warhammer40k_core.engine.battlefield_state import UnitPlacement
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind

    request = begin(session)
    assert request.decision_type == "select_healing_model"
    assert request.actor_id == "player-a"
    leader = herald_slot.model_instance_id
    lost = slot.model_instance_id
    from tests.support.section02_consumers import payload_text

    options = {
        payload_text(payload_object(o.payload)["selection_kind"]): o for o in request.options
    }
    assert set(options) == {"heal_wound", "revive_model", "finish"}
    assert len(request.options) == 3
    for kind, model in (("heal_wound", leader), ("revive_model", lost), ("finish", None)):
        choice = payload_object(options[kind].payload)
        assert choice["model_instance_id"] == model
        assert choice["target_unit_instance_id"] == uid
        assert choice["legal_model_ids"] == ([leader] if kind == "heal_wound" else [lost])
    assert payload_object(
        payload_object(payload_object(request.payload)["effect"])["source_context"]
    )["alternative_heal_model_ids"] == [leader]
    session = resume(session)
    life = session.lifecycle
    before = deepcopy(life.to_payload())
    heal = DecisionResult.for_request(
        request=request, selected_option_id=options["heal_wound"].option_id, result_id="heal"
    )

    forged = deepcopy(heal.payload)
    ctx = payload_object(payload_object(forged)["source_context"])
    assert ctx["revive_model_full_health"] is True
    ctx["revive_model_full_health"] = 1
    assert (
        payload_object(payload_object(forged)["source_context"])["revive_model_full_health"]
        is not True
    )
    for bad in (
        replace(heal, payload=forged),
        replace(heal, actor_id="player-b"),
        replace(heal, payload=options["revive_model"].payload),
    ):
        denied = life.submit_decision(bad)
        assert denied.status_kind is LifecycleStatusKind.INVALID
        assert life.to_payload() == before
    changed = deepcopy(life.to_payload())
    (offer,) = changed["decisions"]["queue"]["pending_requests"]
    offer["options"] = [
        o
        for o in offer["options"]
        if payload_object(o["payload"])["selection_kind"] != "heal_wound"
    ]
    with pytest.raises(GameLifecycleError):
        GameLifecycle.from_payload(changed)
    for kind in ("heal_wound", "revive_model", "finish"):
        branch = session.fork()
        q = select_option(branch, options[kind].option_id, result_id=kind)
        if kind == "revive_model":
            assert q.decision_type == "submit_healing_revival_placement"
            assert q.actor_id == "player-a"
            assert payload_object(q.payload)["component_unit_instance_id"] == slot.unit_instance_id
            branch = resume(branch)
            altered = deepcopy(branch.lifecycle.to_payload())
            history = altered["decisions"]
            record = history["records"][-1]
            assert record["request"]["request_id"] == request.request_id
            record["request"]["options"] = offer["options"]
            for event in history["event_log"]:
                if (
                    event["event_type"] == "decision_requested"
                    and payload_object(event["payload"])["request_id"] == request.request_id
                ):
                    event["payload"] = validate_json_value(record["request"])
                if (
                    event["event_type"] == "decision_recorded"
                    and payload_object(event["payload"])["record_id"] == record["record_id"]
                ):
                    event["payload"] = validate_json_value(record)
            with pytest.raises(
                GameLifecycleError,
                match=r"Daemonic Manifestation (initial request|revival selection) drifted",
            ):
                GameLifecycle.from_payload(altered)
            for place in (herald_slot, slot):
                snapshot = branch.lifecycle.to_payload()
                status = branch.submit_parameterized_payload(
                    request_id=q.request_id,
                    result_id="return-" + place.model_instance_id,
                    payload={
                        "proposal_request_id": q.request_id,
                        "proposal_kind": "healing_revival_placement",
                        "unit_instance_id": slot.unit_instance_id,
                        "placement_kind": "return_to_battlefield",
                        "attempted_placement": validate_json_value(
                            UnitPlacement(
                                army_id=slot.army_id,
                                player_id=slot.player_id,
                                unit_instance_id=place.unit_instance_id,
                                model_placements=(place,),
                            ).to_payload()
                        ),
                    },
                )
                if place != slot:
                    assert status.status_kind is LifecycleStatusKind.INVALID
                    assert branch.lifecycle.to_payload() == snapshot
                else:
                    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        assert begin(branch).decision_type == "select_charging_unit"
        current = branch.lifecycle.state
        assert current is not None
        live = rules_unit_view_by_id(state=current, unit_instance_id=uid).alive_models()
        (herald,) = [m for m in live if m.model_instance_id == leader]
        assert herald.current_wounds == herald.initial_wounds - int(kind != "heal_wound")
        assert (lost in {m.model_instance_id for m in live}) == (kind == "revive_model")
        assert len(live) == 10 + int(kind == "revive_model")
        (done,) = events(branch.lifecycle, "healing_resolved")
        effect = payload_object(payload_object(done.payload)["effect"])
        assert effect["amount"] == 3
        steps = effect["resolved_steps"]
        assert isinstance(steps, list)
        assert [payload_object(step)["step_kind"] for step in steps] == (
            [kind] if kind == "finish" else [kind, "no_effect", "no_effect"]
        )
        assert (
            len(events(branch.lifecycle, "chaos_daemons_daemonic_manifestation_revival_pending"))
            == 1
        )
        if kind == "heal_wound":
            altered = deepcopy(branch.lifecycle.to_payload())
            history = altered["decisions"]
            record = history["records"][-1]
            assert record["request"]["request_id"] == request.request_id
            record["result"]["selected_option_id"] = options["finish"].option_id
            record["result"]["payload"] = options["finish"].payload
            with pytest.raises(
                GameLifecycleError, match="Daemonic Manifestation selection ledger drifted"
            ):
                GameLifecycle.from_payload(altered)
            for event in history["event_log"]:
                if (
                    event["event_type"] == "decision_recorded"
                    and payload_object(event["payload"])["record_id"] == record["record_id"]
                ):
                    event["payload"] = validate_json_value(record)
            with pytest.raises(
                GameLifecycleError, match="Daemonic Manifestation healing step drifted"
            ):
                GameLifecycle.from_payload(altered)
            (marker,) = [
                event
                for event in history["event_log"]
                if event["event_type"] == "chaos_daemons_daemonic_manifestation_revival_pending"
            ]
            original = payload_object(payload_object(marker["payload"])["healing_effect"])
            assert payload_object(original["source_context"]).pop("alternative_heal_model_ids") == [
                leader
            ]
            with pytest.raises(
                GameLifecycleError, match="Daemonic Manifestation pending evidence drifted"
            ):
                GameLifecycle.from_payload(altered)
        assert_replay(branch)
