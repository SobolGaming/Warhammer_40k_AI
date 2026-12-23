"""December Fight scene for successful-only Critical Wounds."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import december_config, events
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import decline_moves, melee_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose


def prince_scene(
    *,
    attached: bool,
    seed: str,
    with_cp: bool = False,
    shooting_x: float | None = None,
    mirror: bool = False,
) -> LocalGameSession:
    base = december_config()
    catalog = base.army_catalog
    assert catalog is not None
    ours, theirs = base.army_muster_requests
    package_id = ours.points_source_package_id
    assert package_id is not None
    assert theirs.points_source_package_id == package_id
    assert ours.warlord_selection is not None
    profile = "000001649:syllesske"
    own = replace(
        ours,
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id="syllesske",
                datasheet_id="000001649",
                model_profile_selections=(ModelProfileSelection(profile, 1),),
            ),
            UnitMusterSelection(
                unit_selection_id="daemonettes",
                datasheet_id="000001142",
                model_profile_selections=(
                    ModelProfileSelection("000001142:alluress", 1),
                    ModelProfileSelection("000001142:daemonettes", 9),
                ),
            ),
        ),
        warlord_selection=replace(
            ours.warlord_selection, unit_selection_id="syllesske", model_profile_id=profile
        ),
        attachment_declarations=(AttachmentDeclaration("syllesske", "daemonettes"),)
        if attached
        else (),
        points_source_package_id=None,
        unit_points=(),
        enhancement_assignments=(),
        enhancement_point_values=(),
        detachment_selection=replace(ours.detachment_selection, enhancement_ids=()),
    )
    foe = replace(
        theirs,
        unit_selections=tuple(
            u for u in theirs.unit_selections if u.unit_selection_id == "belakor"
        ),
        attachment_declarations=(),
        points_source_package_id=None,
        unit_points=(),
        enhancement_assignments=(),
        enhancement_point_values=(),
        detachment_selection=replace(theirs.detachment_selection, enhancement_ids=()),
    )
    enemy = {
        "belakor": (Pose.at(shooting_x, 54.1) if shooting_x is not None else Pose.at(24.45, 55),)
    }
    mission = base.mission_setup
    if mirror:
        from warhammer40k_core.engine.mission_setup import MissionSetup
        from warhammer40k_core.engine.tournament import current_tournament_muster

        mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
        layout = "take-and-hold-vs-take-and-hold-layout-1"
        mission = MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id=own.player_id,
            attacker_force_disposition_id=own.force_disposition_id,
            defender_player_id=theirs.player_id,
            defender_force_disposition_id=own.force_disposition_id,
        )
        assert theirs.warlord_selection is not None
        foe = replace(
            foe,
            force_disposition_id=own.force_disposition_id,
            detachment_selection=own.detachment_selection,
            unit_selections=(replace(own.unit_selections[0], unit_selection_id="opponent"),),
            warlord_selection=replace(
                theirs.warlord_selection, unit_selection_id="opponent", model_profile_id=profile
            ),
        )
        enemy = {"opponent": (Pose.at(30.2, 58.95),)}
    config = replace(
        base,
        private_rng_seed=seed,
        mission_setup=mission,
        army_muster_requests=tuple(
            replace(
                request,
                points_source_package_id=package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=catalog, request=request
                ).roster_unit_point_values(),
            )
            for request in (own, foe)
        ),
    )
    life, _ = formation_model_scene(
        config=config,
        poses={
            "syllesske": (Pose.at(27.8, 54.1),),
            "daemonettes": tuple(
                Pose.at((27.6 if attached else 32) + 1.30 * col, y)
                for y in (55.85, 57.15)
                for col in range(5)
            ),
            **enemy,
        },
        battle_phase=BattlePhase.SHOOTING if shooting_x is not None else BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    if with_cp:
        from tests.support.cavalcade_detachment_fixtures import grant_cp

        assert life.state is not None
        grant_cp(life.state, player_id="player-a", amount=1)
    return formation_session(life)


@pytest.mark.parametrize("attached", [True, False])
def test_prince_only_promotes_successful_melee_fives(attached: bool) -> None:
    session = prince_scene(attached=attached, seed="05" * 32)
    _check_live_source(session, attached=attached)
    activation = decline_moves(session)
    assert activation.decision_type == "select_fight_activation", activation.decision_type
    assert activation.actor_id == "player-a"
    uid = "attached-unit:mash:daemonettes" if attached else "mash:syllesske"
    assert "fight:normal:" + uid in {o.option_id for o in activation.options}, [
        o.option_id for o in activation.options
    ]
    request = choose(session, "fight:normal:" + uid, result_id="select-prince")
    assert request.decision_type == "submit_melee_declaration", request.decision_type
    axe = "000001649:axe-of-dominion:1"
    whip = "000001649:scourging-whip:2"
    claws = "000001142:slashing-claws:standard"
    expected = {axe, whip, claws} if attached else {axe, whip}
    rows = [r for r in weapon_rows(request) if r["engaged_target_unit_instance_ids"]]
    assert {payload_text(r["weapon_profile_id"]) for r in rows} == expected
    assert all(r["engaged_target_unit_instance_ids"] == ["cav:belakor"] for r in rows)
    payload = payload_object(melee_payload(request, attack=False))
    payload["declarations"] = [
        {
            "attacker_model_instance_id": row["model_instance_id"],
            "wargear_id": row["wargear_id"],
            "weapon_profile_id": row["weapon_profile_id"],
            "weapon_instance_id": row["weapon_instance_id"],
            "selected_weapon_ability_ids": [],
            "target_allocations": [{"target_unit_instance_id": "cav:belakor"}],
        }
        for row in rows
    ]
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="prince-strikes",
        payload=validate_json_value(payload),
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, str(status.payload)
    for i in range(6):
        decision = begin(session)
        if decision.decision_type not in (
            "select_attack_weapon_group",
            "select_resolve_target_unit",
            "select_attack_allocation_order",
        ):
            break
        choose(session, decision.options[0].option_id, result_id=f"order-{i}")
    wounds = [
        payload_object(data["payload"])
        for e in events(session.lifecycle, "attack_sequence_step")
        if (data := payload_object(e.payload))["step"] == "wound"
    ]
    observed = [
        (w["weapon_profile_id"], w["unmodified_roll"], w["critical"], w["successful"])
        for w in wounds
    ]
    assert {payload_text(w["weapon_profile_id"]) for w in wounds} == expected, (observed,)
    for w in wounds:
        heavy = w["weapon_profile_id"] == axe
        assert w["target_number"] == (5 if heavy else 6)
        assert w["capped_modifier"] == 0
        face = w["unmodified_roll"]
        assert isinstance(face, int)
        assert w["successful"] is (face >= (5 if heavy else 6))
        assert w["critical"] is (face == 6 or (attached and heavy and face == 5)), observed
    assert {axe, whip} <= {
        payload_text(w["weapon_profile_id"]) for w in wounds if w["unmodified_roll"] == 5
    }, observed
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="prince"))
        .run()
        .reproduced_exactly
    )


def test_success_only_wounds_preserve_anti_and_apply_effective_modifiers() -> None:
    from warhammer40k_core.engine.catalog_leading_wounds import effective_threshold
    from warhammer40k_core.engine.interpreted_dice import CriticalRollThreshold

    ordinary = CriticalRollThreshold()
    five = CriticalRollThreshold(5, True)
    anti = CriticalRollThreshold(4, True)
    assert effective_threshold(ordinary, (5,), target=5, capped_modifier=0) == five
    assert effective_threshold(ordinary, (5,), target=6, capped_modifier=0) == ordinary
    assert effective_threshold(ordinary, (5,), target=6, capped_modifier=1) == five
    assert effective_threshold(ordinary, (5,), target=5, capped_modifier=-1) == ordinary
    assert not effective_threshold(ordinary, (5,), target=5, capped_modifier=1).matches(4)
    assert effective_threshold(anti, (5,), target=6, capped_modifier=-1) == anti
    assert effective_threshold(ordinary, (), target=3, capped_modifier=1) == ordinary


def _check_live_source(session: LocalGameSession, *, attached: bool) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
    from warhammer40k_core.engine.catalog_leading_wounds import leading_wound_sources
    from warhammer40k_core.engine.phase import GameLifecycleError

    life = session.lifecycle
    catalog = life.config.army_catalog
    state = life.state
    assert catalog is not None
    assert state is not None
    leader = state.army_definitions[0].source_unit_by_id("mash:syllesske")
    (bearer,) = leader.own_model_ids()
    assert active_ability_model_ids_for_unit(state=state, unit=leader) == (bearer,)
    guards = state.army_definitions[0].source_unit_by_id("mash:daemonettes")
    indexes = runtime_content_bundle(life).runtime_modifier_registry.modifier_permission_indexes
    (record,) = (
        r
        for r in dict(indexes)["player-a"].all_records()
        if r.definition.ability_id == "000001649:prince-of-slaanesh"
    )
    assert (
        record.definition.source_id
        == "40k-app:v1008:chaos-daemons:syllesske:000001649:prince-of-slaanesh"
    )
    profiles = {p.profile_id: p for w in catalog.wargear for p in w.weapon_profiles}
    for model, profile in (
        (bearer, "000001649:axe-of-dominion:1"),
        (guards.own_model_ids()[0], "000001142:slashing-claws:standard"),
    ):
        sources = leading_wound_sources(
            state=state, attacker_model_id=model, profile=profiles[profile], ability_indexes=indexes
        )
        if attached:
            ((source, value),) = sources
            assert value == 5
            assert source == f"{record.record_id}:{record.definition.source_id}:clause:001:{bearer}"
        else:
            assert not sources
    assert not leading_wound_sources(
        state=state,
        attacker_model_id=bearer,
        profile=profiles["000001649:scourging-whip:1"],
        ability_indexes=indexes,
    )
    if attached:
        wrong = replace(record, definition=replace(record.definition, source_id="drifted:source"))
        with pytest.raises(GameLifecycleError, match="source drift"):
            leading_wound_sources(
                state=state,
                attacker_model_id=bearer,
                profile=profiles["000001649:axe-of-dominion:1"],
                ability_indexes=(("player-a", AbilityCatalogIndex.from_records((wrong,))),),
            )


def test_prince_critical_tracks_the_final_command_reroll() -> None:
    from tests.epic_challenge_helpers import submit_all_melee
    from warhammer40k_core.engine.stratagems import (
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        stratagem_window_context_from_request,
    )
    from warhammer40k_core.engine.stratagems_requests import stratagem_decline_payload

    session = prince_scene(attached=True, seed="05" * 32, with_cp=True)
    axe = "000001649:axe-of-dominion:1"
    rolled = False
    for i in range(72):
        request = decline_moves(session) if i == 0 else begin(session)
        kind = request.decision_type
        result_id = f"prince-command-{i}"
        if kind == "select_fight_activation":
            if events(session.lifecycle, "melee_declaration_accepted"):
                assert request.actor_id == "player-b"
                break
            assert request.actor_id == "player-a"
            choice = "fight:normal:attached-unit:mash:daemonettes"
        elif kind == "submit_stratagem_target_proposal":
            result = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=stratagem_decline_payload(),
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
            continue
        elif kind == "submit_melee_declaration":
            submit_all_melee(session, request)
            continue
        elif kind in (
            "select_attack_weapon_group",
            "select_attack_allocation_order",
            "select_resolve_target_unit",
        ):
            choice = request.options[0].option_id
        elif kind == "use_stratagem":
            choice = DECLINE_STRATAGEM_WINDOW_OPTION_ID
            context = stratagem_window_context_from_request(request)
            if (context.timing_window_id or "").startswith("command-reroll-"):
                trigger = payload_object(context.trigger_payload)
                if trigger["roll_type"] == "attack_sequence.wound":
                    dice = payload_object(trigger["dice_roll_state"])
                    original = payload_object(dice["original_result"])
                    reason = payload_object(original["spec"])["reason"]
                    assert isinstance(reason, str)
                    if axe in reason and dice["current_total"] == 5:
                        assert not rolled
                        assert request.actor_id == "player-a"
                        (choice,) = (
                            o.option_id for o in request.options if "command-reroll" in o.option_id
                        )
                        rolled = True
        else:
            break
        choose(session, choice, result_id=result_id)
    assert rolled
    (event,) = events(session.lifecycle, "command_reroll_resolved")
    updated = payload_object(payload_object(event.payload)["updated_roll_state"])
    (wound,) = (
        step
        for e in events(session.lifecycle, "attack_sequence_step")
        if (data := payload_object(e.payload))["step"] == "wound"
        and (step := payload_object(data["payload"]))["roll_state"] == updated
    )
    assert wound["weapon_profile_id"] == axe
    assert payload_object(updated["original_result"])["values"] == [5]
    face = updated["current_total"]
    assert isinstance(face, int)
    assert 1 <= face < 5
    assert wound["unmodified_roll"] == face
    assert wound["critical"] is (face >= 5)
    assert wound["successful"] is (face >= 5)
    assert session.lifecycle.state is not None
    assert session.lifecycle.state.command_point_total("player-a") == 0
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="prince-command"))
        .run()
        .reproduced_exactly
    )


def test_prince_does_not_promote_cacophonic_choir_wounds() -> None:
    _shoot_choir(focused=True)


def test_standard_choir_and_ranged_whip_fire_together() -> None:
    _shoot_choir(focused=False)


def _shoot_choir(*, focused: bool) -> None:
    from tests.support.section10_fixtures import accepted_pools, submit
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_component_unit as placed,
    )

    session = prince_scene(attached=True, seed="03" * 32, shooting_x=14.5 if focused else 20)
    _check_live_source(session, attached=True)
    state = session.lifecycle.state
    assert state is not None
    (caster,) = placed(state=state, component_unit_instance_id="mash:syllesske")
    (target,) = placed(state=state, component_unit_instance_id="cav:belakor")
    if focused:
        assert 9 < caster.range_to(target) <= 12
    else:
        assert 2 < caster.range_to(target) <= 9
    request = begin(session)
    assert request.decision_type == "select_shooting_unit", request.decision_type
    selected = choose(session, "attached-unit:mash:daemonettes", result_id="choir")
    if selected.decision_type == "select_shooting_unit_grant":
        choose(session, "decline_shooting_unit_grant", result_id="decline-grant")
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    standard = "000001649:cacophonic-choir:1"
    hazardous = "000001649:cacophonic-choir:2"
    whip = "000001649:scourging-whip:1"
    choir = hazardous if focused else standard
    rows = {payload_text(r["weapon_profile_id"]): r for r in weapon_rows(declaration)}
    assert rows[standard]["weapon_instance_id"] == rows[hazardous]["weapon_instance_id"]
    selected_rows = [rows[choir]]
    if not focused:
        assert rows[whip]["weapon_instance_id"] != rows[choir]["weapon_instance_id"]
        selected_rows.append(rows[whip])
    status = submit(session, selected_rows, ["cav:belakor"] * len(selected_rows), "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    pools = accepted_pools(session)
    profiles = [payload_object(pool["weapon_profile"]) for pool in pools]
    expected = {choir} if focused else {choir, whip}
    assert {payload_text(p["profile_id"]) for p in profiles} == expected
    (profile,) = (p for p in profiles if p["profile_id"] == choir)
    assert profile["keywords"] == [
        "Devastating Wounds",
        *(["Hazardous"] if focused else []),
        "Ignores Cover",
        "Psychic",
        "Torrent",
    ]
    if not focused:
        (ranged,) = (p for p in profiles if p["profile_id"] == whip)
        assert ranged["keywords"] == ["Assault"]
    for i in range(24):
        decision = begin(session)
        if decision.decision_type == "select_psychic_attack_modifier_ignores":
            option = "keep-all-modifiers"
        elif decision.decision_type in (
            "select_damage_allocation_model",
            "select_mortal_wound_model",
            "select_attack_weapon_group",
            "select_resolve_target_unit",
            "select_attack_allocation_order",
        ):
            option = decision.options[0].option_id
        else:
            break
        choose(session, option, result_id=f"choir-{i}")
    wounds = [
        payload_object(data["payload"])
        for e in events(session.lifecycle, "attack_sequence_step")
        if (data := payload_object(e.payload))["step"] == "wound"
    ]
    assert {payload_text(w["weapon_profile_id"]) for w in wounds} == expected
    faces: list[int] = []
    for wound in wounds:
        target_number = 5 if wound["weapon_profile_id"] == choir else 6
        assert wound["target_number"] == target_number
        assert wound["capped_modifier"] == 0
        face = wound["unmodified_roll"]
        assert isinstance(face, int)
        faces.append(face)
        assert wound["successful"] is (face >= target_number)
        assert wound["critical"] is (face == 6)
    assert begin(session).decision_type == "select_charging_unit"
    if focused:
        assert {5, 6} <= set(faces), str(faces)
    assert len(events(session.lifecycle, "hazardous_test_resolved")) == int(focused)
    (gathered,) = events(session.lifecycle, "ranged_attack_counts_gathered")
    counts = payload_object(gathered.payload)["counts"]
    assert isinstance(counts, list)
    (entry,) = counts
    count = payload_object(entry)
    assert count["pool_index"] == profiles.index(profile)
    (roll,) = (
        payload_object(event.payload)
        for event in events(session.lifecycle, "random_characteristic_rolled")
        if payload_object(event.payload)["characteristic"] == "attacks"
    )
    rolled = payload_object(roll["roll_state"])
    assert payload_object(rolled["original_result"])["roll_id"] == count["roll_id"]
    values = rolled["current_values"]
    assert isinstance(values, list)
    assert len(values) == (2 if focused else 1)
    assert all(type(v) is int for v in values)
    assert count["attacks"] == sum(v for v in values if type(v) is int)
    assert count["attacks"] == sum(w["weapon_profile_id"] == choir for w in wounds)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="choir"))
        .run()
        .reproduced_exactly
    )


def test_prince_bodyguard_five_deals_devastating_wound() -> None:
    from tests.epic_challenge_helpers import submit_all_melee

    session = prince_scene(attached=True, seed="05" * 32, mirror=True)
    _check_live_source(session, attached=True)
    state = session.lifecycle.state
    assert state is not None
    (victim,) = state.army_definitions[1].source_unit_by_id("cav:opponent").own_model_ids()
    assert decline_moves(session).decision_type == "select_fight_activation"
    request = choose(session, "fight:normal:attached-unit:mash:daemonettes", result_id="fight")
    assert request.decision_type == "submit_melee_declaration"
    claws = "000001142:slashing-claws:standard"
    rows = [r for r in weapon_rows(request) if r["engaged_target_unit_instance_ids"]]
    assert {payload_text(r["weapon_profile_id"]) for r in rows} == {claws}
    assert all(r["engaged_target_unit_instance_ids"] == ["cav:opponent"] for r in rows)
    submit_all_melee(session, request)
    fives = set[str]()
    for event in events(session.lifecycle, "attack_sequence_step"):
        step = payload_object(event.payload)
        if step["step"] != "wound":
            continue
        wound = payload_object(step["payload"])
        assert wound["weapon_profile_id"] == claws
        assert wound["target_number"] == 5
        assert wound["capped_modifier"] == 0
        if wound["unmodified_roll"] == 5:
            assert wound["successful"] is True
            assert wound["critical"] is True
            fives.add(payload_text(step["attack_context_id"]))
    assert fives, begin(session).decision_type
    applied = set[str]()
    for event in events(session.lifecycle, "devastating_wounds_mortal_wounds_applied"):
        data = payload_object(event.payload)
        assert data["target_unit_instance_id"] == "cav:opponent"
        assert data["source_rule_id"] == "weapon-ability:devastating-wounds"
        ids = data["attack_context_ids"]
        assert isinstance(ids, list)
        applications = payload_object(data["mortal_wound_application"])["applications"]
        assert isinstance(applications, list)
        assert len(applications) == len(ids)
        for application in applications:
            damage = payload_object(application)
            assert damage["model_instance_id"] == victim
            assert damage["wounds_lost"] == 1
        applied.update(payload_text(i) for i in ids)
    assert fives <= applied
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="bodyguard"))
        .run()
        .reproduced_exactly
    )
