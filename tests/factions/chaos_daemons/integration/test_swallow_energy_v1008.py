"""Check Swallow Energy with ordinary December muster and real shot authority."""

from dataclasses import replace

import pytest

from tests.epic_challenge_helpers import epic_proposal, epic_request, submit_epic
from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events, exact_restore
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import PROFILE
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import submit
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import melee_payload, move_payload
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_ability_source_retention import (
    attack_ability_source_model_ids,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.faction_content.feel_no_pain_sources import (
    feel_no_pain_sources_for_damage,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    sorcerous_syphon,
    swallow_energy,
)
from warhammer40k_core.engine.feel_no_pain_conditions import (
    feel_no_pain_source_applies_to_attack,
    feel_no_pain_source_applies_to_mortal_wounds,
)
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("attached", [False, True])
def test_swallow_energy_affects_only_the_real_attached_formation(attached: bool) -> None:
    _witchfire(attached=attached, syphon=False)


def test_sorcerous_syphon_and_swallow_energy_resolve_in_one_volley() -> None:
    _witchfire(attached=True, syphon=True)


def _witchfire(*, attached: bool, syphon: bool) -> None:
    config = epitome_daemonettes_config(attached=attached)
    poses = {
        "epitome": (Pose.at(27.8, 55),),
        "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
        "belakor": (Pose.at(40.5, 55),),
    }
    if syphon:
        catalog = config.army_catalog
        assert catalog is not None
        ours, theirs = config.army_muster_requests
        package = ours.points_source_package_id
        assert package is not None
        scribes = UnitMusterSelection(
            unit_selection_id="scribes",
            datasheet_id=sorcerous_syphon.DATASHEET,
            model_profile_selections=(ModelProfileSelection(sorcerous_syphon.MODEL_PROFILE, 1),),
        )
        expanded = replace(
            ours,
            unit_selections=(*ours.unit_selections, scribes),
            points_source_package_id=None,
            unit_points=(),
        )
        cost = calculate_mfm_army_points(catalog=catalog, request=expanded)
        ours = replace(
            expanded, points_source_package_id=package, unit_points=cost.roster_unit_point_values()
        )
        config = replace(config, army_muster_requests=(ours, theirs))
        poses["scribes"] = (Pose.at(40.5, 45),)
    life, units = formation_model_scene(
        config=config,
        poses=poses,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    model_ids = (*units["epitome"].own_model_ids(), *units["daemonettes"].own_model_ids())
    for current in (life, exact_restore(life)):
        assert current.state is not None
        for model_id in (*model_ids, *units["belakor"].own_model_ids()):
            grants = tuple(
                source
                for source in feel_no_pain_sources_for_damage(
                    state=current.state, model_instance_id=model_id
                )
                if source.source_id == swallow_energy.SOURCE
            )
            if attached and model_id in model_ids:
                (source,) = grants
                assert source.threshold == 4
                assert feel_no_pain_source_applies_to_attack(source=source, is_psychic_attack=True)
                assert not feel_no_pain_source_applies_to_attack(
                    source=source, is_psychic_attack=False
                )
                assert feel_no_pain_source_applies_to_mortal_wounds(
                    source=source, destruction_evidence=None
                )
            else:
                assert not grants
    if not attached:
        return
    session = formation_session(life)
    opening = begin(session)
    assert opening.decision_type == "select_faction_rule_shooting_phase_start_option"
    assert opening.actor_id == "player-a"
    assert (
        payload_object(opening.payload)["source_rule_id"]
        == "40k-app:v1008:chaos-daemons:contorted-epitome:000001647:horrible-fascination"
    )
    assert (
        choose(session, "decline", result_id="decline-fascination").decision_type
        == "select_shooting_unit"
    )
    assert not events(life, "shooting_disruption_resolved")
    grant = choose(session, units["belakor"].unit_instance_id, result_id="select-attacker")
    assert grant.decision_type == "select_shooting_unit_grant"
    choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    declaration = choose(session, "normal", result_id="select-normal")
    row = next(
        item
        for item in weapon_rows(declaration)
        if item["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
    )
    attached_id = f"attached-unit:{units['daemonettes'].unit_instance_id}"
    assert (
        submit(session, [row], [attached_id], "normal").status_kind
        is not LifecycleStatusKind.INVALID
    )
    wounds = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "wound"
    ]
    assert wounds
    for wound in wounds:
        assert wound["weapon_profile_id"] == row["weapon_profile_id"]
        assert wound["modifier"] == (-1 if syphon else 0)
        assert wound["capped_modifier"] == wound["modifier"]
    guards = units["daemonettes"].own_model_ids()
    for index in range(12):
        rolls = [
            payload_object(event.payload)
            for event in events(life, "dice_rolled")
            if payload_object(payload_object(event.payload)["spec"])["roll_type"]
            == "attack_sequence.feel_no_pain"
        ]
        if rolls:
            break
        pending = begin(session)
        assert pending.actor_id == "player-a"
        if pending.decision_type == "select_feel_no_pain":
            option = swallow_energy.SOURCE
        else:
            assert pending.decision_type in {
                "select_damage_allocation_model",
                "select_mortal_wound_model",
            }
            option = next(o.option_id for o in pending.options if o.option_id in guards)
        choose(session, option, result_id=f"witchfire-{index}")
    else:
        pytest.fail("Witchfire did not produce a Feel No Pain roll")
    first = rolls[0]
    spec = payload_object(first["spec"])
    assert spec["actor_id"] == "player-a"
    assert spec["reason"] in {
        f"Feel No Pain {swallow_energy.SOURCE} for {guard} wound 1" for guard in guards
    }
    assert first["source"] == "rng"
    assert first["values"] in [[value] for value in range(1, 7)]
    damage = next(
        data
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "damage"
        and (data := payload_object(step["payload"]))["feel_no_pain"] is not None
    )
    assert damage["weapon_profile_id"] == row["weapon_profile_id"]
    resolution = payload_object(damage["feel_no_pain"])
    source_payload = payload_object(resolution["source"])
    assert source_payload["source_id"] == swallow_energy.SOURCE
    assert source_payload["threshold"] == 4
    results = resolution["rolls"]
    assert isinstance(results, list)
    assert results
    first_state = payload_object(payload_object(results[0])["roll_state"])
    assert payload_object(first_state["original_result"])["roll_id"] == first["roll_id"]
    assert first_state["current_values"] == first["values"]
    assert len(results) == resolution["requested_wounds"]
    ignored = 0
    for result in results:
        roll = payload_object(result)
        face = payload_object(roll["roll_state"])["current_total"]
        assert isinstance(face, int)
        assert roll["successful"] is (face >= 4)
        ignored += int(face >= 4)
    assert resolution["ignored_wounds"] == ignored
    assert resolution["remaining_wounds"] == len(results) - ignored
    exact_restore(life)
    artifact = session.replay_artifact(artifact_id="swallow-energy-shooting")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


def test_swallow_energy_retains_the_precision_casualty_only_until_its_attacks_finish() -> None:
    life, units = formation_model_scene(
        config=epitome_daemonettes_config(attached=True),
        poses={
            "epitome": (Pose.at(27.8, 55),),
            "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(24.4, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    assert life.state is not None
    life.state.gain_command_points(
        player_id="player-b",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    session = formation_session(life)
    bearer = units["epitome"].own_model_ids()[0]
    guards = units["daemonettes"].own_model_ids()
    attached_id = f"attached-unit:{units['daemonettes'].unit_instance_id}"

    offer = epic_request(session, player="player-b")
    submit_epic(session, offer, epic_proposal(offer, model_id=units["belakor"].own_model_ids()[0]))
    request = begin(session)
    assert request.decision_type == "submit_melee_declaration"
    payload = payload_object(melee_payload(request))
    declarations = payload["declarations"]
    assert isinstance(declarations, list)
    (declaration,) = declarations
    payload_object(declaration)["weapon_profile_id"] = "000001148:the-blade-of-shadows:strike"
    result = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="strike", payload=payload
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert begin(session).decision_type == "select_precision_allocation"
    allocation = choose(session, f"allocation-group:character:{bearer}", result_id="precision")
    assert allocation.decision_type == "select_damage_allocation_model"

    # This must be the real mid-sequence boundary; a seed that misses the kill
    # or finishes without this pause is not evidence for this control.
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    assert bearer in state.battlefield_state.removed_model_ids
    assert bearer in attack_ability_source_model_ids(
        state=state, rules_unit_instance_id=attached_id
    )
    (retained,) = (
        payload_object(event.payload)
        for event in events(life, "attack_ability_source_retained")
        if payload_object(payload_object(event.payload)["effect_payload"])["model_instance_id"]
        == bearer
    )
    lease = payload_object(retained["effect_payload"])
    assert lease["physical_unit_instance_id"] == units["epitome"].unit_instance_id
    survivor = next(
        model.model_instance_id
        for model in rules_unit_view_by_id(state=state, unit_instance_id=attached_id).alive_models()
        if model.model_instance_id in guards
    )
    restored = exact_restore(life)
    for current in (life, restored):
        assert current.state is not None
        grants = feel_no_pain_sources_for_damage(state=current.state, model_instance_id=survivor)
        assert sum(g.source_id == swallow_energy.SOURCE for g in grants) == 1

    choose(session, allocation.options[0].option_id, result_id="guard")
    for _ in range(30):
        if events(life, "attack_ability_sources_expired"):
            break
        submit_fixture_request(session, begin(session))
    else:
        pytest.fail("Destroying attack never closed the ordinary ability-source lease")
    assert life.state is not None
    (expired,) = (
        payload_object(event.payload)
        for event in events(life, "attack_ability_sources_expired")
        if payload_object(event.payload)["sequence_id"] == lease["sequence_id"]
    )
    effect_ids = expired["effect_ids"]
    assert isinstance(effect_ids, list)
    assert retained["effect_id"] in effect_ids
    assert not attack_ability_source_model_ids(state=life.state, rules_unit_instance_id=attached_id)
    living_guards = tuple(
        model.model_instance_id
        for model in rules_unit_view_by_id(
            state=life.state, unit_instance_id=attached_id
        ).alive_models()
        if model.model_instance_id in guards
    )
    assert living_guards
    for current in (life, exact_restore(life)):
        assert current.state is not None
        assert all(
            grant.source_id != swallow_energy.SOURCE
            for guard in living_guards
            for grant in feel_no_pain_sources_for_damage(
                state=current.state, model_instance_id=guard
            )
        )
    assert (
        ReplayRunner.from_payload(
            session.replay_artifact(artifact_id="swallow-energy-precision-lifetime")
        )
        .run()
        .reproduced_exactly
    )


def test_swallow_energy_rolls_only_for_deferred_mortals_from_non_psychic_claws() -> None:
    config = epitome_daemonettes_config(attached=True)
    catalog = config.army_catalog
    assert catalog is not None
    ours, theirs = config.army_muster_requests
    package = theirs.points_source_package_id
    assert package is not None
    harp = UnitMusterSelection(
        unit_selection_id="harp",
        datasheet_id="000001589",
        model_profile_selections=(ModelProfileSelection(PROFILE, 1),),
    )
    expanded = replace(
        theirs,
        unit_selections=(*theirs.unit_selections, harp),
        points_source_package_id=None,
        unit_points=(),
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=expanded)
    theirs = replace(
        expanded, points_source_package_id=package, unit_points=cost.roster_unit_point_values()
    )
    life, units = formation_model_scene(
        config=replace(config, private_rng_seed="01" * 32, army_muster_requests=(ours, theirs)),
        poses={
            "epitome": (Pose.at(27.8, 55),),
            "daemonettes": tuple(Pose.at(30 + i * 1.30, y) for y in (55, 56.3) for i in range(5)),
            "harp": (Pose.at(37.5, 55),),
            "belakor": (Pose.at(15, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    session = formation_session(life)
    target = f"attached-unit:{units['daemonettes'].unit_instance_id}"
    guards = units["daemonettes"].own_model_ids()
    for i in range(2):
        move = begin(session)
        assert move.decision_type == "submit_movement_proposal", move.decision_type
        status = session.submit_parameterized_payload(
            request_id=move.request_id, result_id=f"pile-{i}", payload=move_payload(move)
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    activation = begin(session)
    assert activation.decision_type == "select_fight_activation", activation.decision_type
    assert activation.actor_id == "player-b"
    assert payload_object(activation.payload)["ordering_band"] == "fights_first"
    declaration = choose(
        session, "fight:normal:" + units["harp"].unit_instance_id, result_id="harp"
    )
    assert declaration.decision_type == "submit_melee_declaration"
    (row,) = weapon_rows(declaration)
    assert row["model_instance_id"] == units["harp"].own_model_ids()[0]
    assert row["engaged_target_unit_instance_ids"] == [target]
    assert row["weapon_profile_id"] == "000001589:ravaging-claws:1"
    assert payload_object(row["weapon_profile"])["keywords"] == ["Devastating Wounds"]
    status = session.submit_parameterized_payload(
        request_id=declaration.request_id, result_id="claws", payload=melee_payload(declaration)
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    for index in range(16):
        if events(life, "devastating_wounds_mortal_wounds_applied"):
            break
        pending = begin(session)
        assert pending.actor_id == "player-a", pending.decision_type
        if pending.decision_type == "select_feel_no_pain":
            option = swallow_energy.SOURCE
        else:
            assert pending.decision_type in {
                "select_damage_allocation_model",
                "select_mortal_wound_model",
            }, pending.decision_type
            option = next(o.option_id for o in pending.options if o.option_id in guards)
        choose(session, option, result_id=f"claw-{index}")
    (deferred,) = events(life, "devastating_wounds_mortal_wounds_applied")
    packet = payload_object(deferred.payload)
    assert packet["target_unit_instance_id"] == target
    assert packet["source_rule_id"] == "weapon-ability:devastating-wounds"
    damage = [
        payload_object(step["payload"])
        for event in events(life, "attack_sequence_step")
        if (step := payload_object(event.payload))["step"] == "damage"
    ]
    ordinary = [d for d in damage if d["damage_application"] is not None]
    assert len(ordinary) == 3, damage
    for d in ordinary:
        assert d["weapon_profile_id"] == row["weapon_profile_id"]
        assert d["feel_no_pain"] == {
            "source": None,
            "requested_wounds": 1,
            "ignored_wounds": 0,
            "remaining_wounds": 1,
            "rolls": [],
        }
        direct = payload_object(d["damage_application"])
        assert direct["model_instance_id"] in guards
        assert direct["wounds_lost"] == 1
    (critical,) = (d for d in damage if d["damage_application"] is None)
    queued = payload_object(critical["deferred_mortal_wounds"])
    assert critical["saving_throw"] is None
    assert critical["feel_no_pain"] is None
    assert queued["source_model_instance_id"] == row["model_instance_id"]
    assert payload_object(queued["source_weapon_profile"])["profile_id"] == row["weapon_profile_id"]
    assert packet["mortal_wounds"] == 1
    application = payload_object(packet["mortal_wound_application"])
    resolutions = application["feel_no_pain_resolutions"]
    assert isinstance(resolutions, list)
    assert len(resolutions) == 1, application
    for result in resolutions:
        resolution = payload_object(result)
        source = payload_object(resolution["source"])
        assert source["source_id"] == swallow_energy.SOURCE
        assert source["threshold"] == 4
        rolls = resolution["rolls"]
        assert isinstance(rolls, list)
        assert len(rolls) == 1
        roll = payload_object(rolls[0])
        face = payload_object(roll["roll_state"])["current_total"]
        assert isinstance(face, int)
        assert 1 <= face <= 6
        assert roll["successful"] is (face >= 4)
        assert resolution["requested_wounds"] == 1
        assert (
            resolution["ignored_wounds"] == application["ignored_mortal_wounds"] == int(face >= 4)
        )
        assert resolution["remaining_wounds"] == int(face < 4)
        applications = application["applications"]
        assert isinstance(applications, list)
        assert len(applications) == int(face < 4)
        for applied in applications:
            wound = payload_object(applied)
            assert wound["model_instance_id"] in guards
            assert wound["damage_kind"] == "mortal"
            assert wound["wounds_lost"] == 1
    exact_restore(life)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="non-psychic-claws"))
        .run()
        .reproduced_exactly
    )
