"""Devastating Wounds in the December Daemon and Shadow Legion weapon profiles."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.slimux import slimux_config
from tests.support.section02_consumers import attack_pool, payload_object, payload_text
from tests.support.section04_fixtures import declare_shooting, weapon_rows
from tests.support.section11_fixtures import begin, choose, events
from tests.support.section12_fixtures import declare, decline_moves, select_fight
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_sequence_selection import identical_attack_signature
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.engine.weapon_abilities import (
    DevastatingWoundsResolution,
    devastating_wounds_resolution,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

APPENDAGES = "000001134:putrid-appendages:1"
GAZE = "000000938:infernal-gaze:"
STANDARD = GAZE + "witchfire"
FOCUSED = GAZE + "focused-witchfire"
TERMINATOR = "csm-v1008:sorcerer-in-terminator-armour:infernal-gaze:focused-witchfire"


@pytest.mark.parametrize("roster", ["monster-mash", "cavalcade-shadow-bloodthirster"])
@pytest.mark.parametrize("identity", [APPENDAGES, FOCUSED, STANDARD, TERMINATOR])
def test_printed_devastating_wounds(roster: str, identity: str) -> None:
    catalog, _ = mfm_2026_12.roster_catalog(roster)
    (profile,) = (p for w in catalog.wargear for p in w.weapon_profiles if p.profile_id == identity)
    if identity == STANDARD:
        assert profile.keywords == (WeaponKeyword.PSYCHIC,)
        assert not profile.abilities
        assert devastating_wounds_resolution(profile) is None
        return
    assert devastating_wounds_resolution(profile) is DevastatingWoundsResolution.MORTAL_WOUNDS
    assert profile.abilities == (AbilityDescriptor.devastating_wounds(),)
    assert set(profile.keywords) == (
        {WeaponKeyword.DEVASTATING_WOUNDS}
        if identity == APPENDAGES
        else {WeaponKeyword.DEVASTATING_WOUNDS, WeaponKeyword.PSYCHIC, WeaponKeyword.HAZARDOUS}
    )
    with pytest.raises(GameLifecycleError, match="requires a structured ability descriptor"):
        devastating_wounds_resolution(replace(profile, abilities=()))


def _config(shooting: bool, seed: str) -> GameConfig:
    config = replace(slimux_config(attached=shooting), private_rng_seed=seed * 32)
    if not shooting:
        return config
    ours, theirs = config.army_muster_requests
    caster = UnitMusterSelection(
        unit_selection_id="sorcerer",
        datasheet_id="000000938",
        model_profile_selections=(ModelProfileSelection("000000938:sorcerer", 1),),
    )
    pair = UnitMusterSelection(
        unit_selection_id="beasts-of-nurgle",
        datasheet_id="000001134",
        model_profile_selections=(ModelProfileSelection("000001134:beasts-of-nurgle", 2),),
    )

    def priced(
        request: ArmyMusterRequest, units: tuple[UnitMusterSelection, ...]
    ) -> ArmyMusterRequest:
        updated = replace(
            request, unit_selections=units, unit_points=(), points_source_package_id=None
        )
        cost = calculate_mfm_army_points(catalog=config.army_catalog, request=updated)
        return replace(
            updated,
            unit_points=cost.roster_unit_point_values(),
            points_source_package_id=request.points_source_package_id,
        )

    leader, beast = ours.unit_selections
    assert beast.unit_selection_id == pair.unit_selection_id
    return replace(
        config,
        army_muster_requests=(
            priced(ours, (leader, pair)),
            priced(theirs, (*theirs.unit_selections, caster)),
        ),
    )


def _resolve_shooting(
    session: LocalGameSession, identity: str, target: str, models: tuple[str, ...]
) -> LocalGameSession:
    current = begin(session)
    modifiers = 0
    for index in range(6):
        if current.decision_type != "select_psychic_attack_modifier_ignores":
            break
        current = choose(session, "keep-all-modifiers", result_id=f"keep-{index}")
        modifiers += 1
    assert current.decision_type == (
        "select_mortal_wound_model" if identity == FOCUSED else "select_damage_allocation_model"
    )
    assert current.actor_id == "player-a"
    assert {o.option_id for o in current.options} == set(models)
    session = resume(session)
    current = choose(session, models[0], result_id=f"alloc-{modifiers}")
    if identity == FOCUSED:
        assert current.decision_type == "resolve_sequencing_order"
        (hazard,) = (
            o.option_id
            for o in current.options
            if o.option_id.startswith("next:hazardous-completion:")
        )
        current = choose(session, hazard, result_id="hazard-first")
        (test,) = events(session, "hazardous_test_resolved")
        assert test["hazardous_weapon_profile_ids"] == [identity]
    else:
        assert not events(session, "hazardous_test_resolved")
    assert current.decision_type == "select_shooting_completion_option"
    assert choose(session, target, result_id="gift").decision_type == "select_shooting_unit"
    (gift,) = events(session, "shadow_legion_gift_of_chaos_tested")
    assert gift["target_unit_instance_id"] == target
    assert not events(session, "healing_resolved")
    choose(session, "complete_shooting_phase", result_id="end")
    (heal,) = events(session, "healing_resolved")
    effect = payload_object(heal["effect"])
    assert effect["target_unit_instance_id"] == target
    assert (
        effect["source_rule_id"]
        == "40k-app:v1008:chaos-daemons:beasts-of-nurgle:000001134:grotesque-regeneration"
    )
    state = session.lifecycle.state
    assert state is not None
    assert model_by_id(state=state, model_instance_id=models[0]).current_wounds == 7
    return session


@pytest.mark.parametrize(
    ("identity", "seed", "mortals"),
    [(APPENDAGES, "01", 0), (APPENDAGES, "04", 2), (FOCUSED, "05", 1), (STANDARD, "04", 0)],
)
def test_native_devastating_wounds(identity: str, seed: str, mortals: int) -> None:
    shooting = identity != APPENDAGES
    config = _config(shooting, seed)
    poses: dict[str, tuple[Pose, ...]] = {
        "horticulous-slimux": (Pose.at(29.5, 55),),
        "beasts-of-nurgle": (Pose.at(33, 55),),
        "belakor": (Pose.at(40.5 if shooting else 36.7, 55),),
    }
    if shooting:
        poses["sorcerer"] = (Pose.at(39, 51),)
        poses["beasts-of-nurgle"] = (Pose.at(33, 55), Pose.at(33, 52.5))
    life, units = formation_model_scene(
        config=config,
        poses=poses,
        battle_phase=BattlePhase.SHOOTING if shooting else BattlePhase.FIGHT,
        turn_player_id="player-b" if shooting else "player-a",
    )
    beast = units["beasts-of-nurgle"]
    source = units["sorcerer"] if shooting else beast
    target = beast if shooting else units["belakor"]
    state = life.state
    assert state is not None
    group = rules_unit_view_by_id(state=state, unit_instance_id=target.unit_instance_id)
    assert group.is_attached_rules_unit is shooting
    target_id = group.unit_instance_id
    (owner,) = source.own_models
    ((gear, profile),) = (
        (g.wargear_id, p)
        for g in config.army_catalog.wargear
        if g.wargear_id in owner.wargear_ids
        for p in g.weapon_profiles
        if p.profile_id == identity
    )
    assert profile.source_ids == (
        (
            "40k-app:v1008:chaos-space-marines:sorcerer"
            if shooting
            else "40k-app:v1008:chaos-daemons:beasts-of-nurgle"
        ),
    )
    # The signature check is independent of resolving the actual declaration below.
    pool = attack_pool(source, target, profile, gear)
    signature = identical_attack_signature(pool, target_has_character=True)
    assert signature.attacker_model_instance_id == owner.model_instance_id
    if identity != STANDARD:
        with pytest.raises(
            GameLifecycleError, match="structured ability descriptor for identical attacks"
        ):
            identical_attack_signature(
                replace(pool, weapon_profile=replace(profile, abilities=())),
                target_has_character=True,
            )
    session = formation_session(life)
    if shooting:
        assert begin(session).decision_type == "select_shooting_unit"
        choose(session, source.unit_instance_id, result_id="sorcerer")
        choose(session, "decline_shooting_unit_grant", result_id="decline")
        request = choose(session, "normal", result_id="normal")
    else:
        decline_moves(session)
        request = select_fight(session, source.unit_instance_id)
    (weapon,) = [w for w in weapon_rows(request) if w["weapon_profile_id"] == identity]
    assert weapon["model_instance_id"] == owner.model_instance_id
    assert weapon["wargear_id"] == gear
    if shooting:
        declare_shooting(session, request, [weapon], [target_id])
        session = _resolve_shooting(session, identity, target_id, beast.own_model_ids())
    else:
        session = resume(session)
        status = declare(session)
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    assert len(events(session, "attack_sequence_completed")) == 1
    steps = events(session, "attack_sequence_step")
    hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
    assert hits
    assert all(h["weapon_profile_id"] == identity for h in hits)
    if not shooting:
        assert len(hits) == 6
    wounds = {
        payload_text(s["attack_context_id"]): payload_object(s["payload"])
        for s in steps
        if s["step"] == "wound"
    }
    successful = {key for key, w in wounds.items() if w["successful"]}
    critical = {key for key, w in wounds.items() if w["critical"]}
    saves = {payload_text(s["attack_context_id"]) for s in steps if s["step"] == "save"}
    assert successful
    assert bool(critical) is (shooting or mortals > 0)
    deferred = events(session, "devastating_wounds_deferred")
    applied = events(session, "devastating_wounds_mortal_wounds_applied")
    if mortals:
        (attack,) = critical
        assert saves == successful - critical
        (packet,) = deferred
        assert packet["attack_context_id"] == attack
        assert packet["mortal_wounds"] == mortals
        (damage,) = [
            payload_object(s["payload"])
            for s in steps
            if s["step"] == "damage" and s["attack_context_id"] == attack
        ]
        assert damage["saving_throw"] is None
        origin = payload_object(damage["deferred_mortal_wounds"])
        assert origin["source_model_instance_id"] == owner.model_instance_id
        assert payload_object(origin["source_weapon_profile"])["profile_id"] == identity
        (result,) = applied
        assert result["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert result["attacking_unit_instance_id"] == source.unit_instance_id
        assert result["target_unit_instance_id"] == target_id
        assert result["attack_context_ids"] == [attack]
        assert result["mortal_wounds"] == mortals
        applications = payload_object(result["mortal_wound_application"])["applications"]
        assert isinstance(applications, list)
        assert [payload_object(p)["model_instance_id"] for p in applications] == [
            target.own_model_ids()[0]
        ] * mortals
    else:
        assert saves == successful
        assert not deferred
        assert not applied
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="devastating")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
