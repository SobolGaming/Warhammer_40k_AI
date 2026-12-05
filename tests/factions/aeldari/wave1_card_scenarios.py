"""Bounded native card scenarios for the two Wave 1 Aeldari detachments."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from typing import cast

import pytest

from tests.deployment_submission_helpers import submit_all_deployments_if_pending
from tests.factions.aeldari.anvanth_v995 import component_detachment_definitions, pinned_anvanth
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.support.faction_batch01 import anchor, events, locate, request, scene, selection
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import grid
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from tests.support.section12_fixtures import decline_moves, select_fight
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import EventLog, JsonValue
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari.detachments.corsair_coterie import (  # noqa: E501
    manifest as corsair_manifest,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari.detachments.path_of_the_outcast import (  # noqa: E501
    manifest as outcast_manifest,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.objective_control import model_objective_control_characteristic
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
    SetupStep,
)
from warhammer40k_core.engine.ranged_rule_effects import (
    unit_hidden_payload,
    unit_is_hidden_by_effects,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool, RangedAttackPoolPayload
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_corsair_coterie_ir_support_2026_27 as corsair_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_path_of_the_outcast_ir_support_2026_27 as outcast_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_execution_2026_27,
    mfm_2026_10,
)


def committed_rifle_pool(
    session: LocalGameSession, *, shooter: str, target: str
) -> RangedAttackPool:
    shot = shooting_request(session, shooter)
    rifle = next(row for row in weapon_rows(shot) if row["wargear_id"] == "000000592:long-rifle")
    declare_shooting(session, shot, [rifle], (target,))
    declaration = events(session, "shooting_declaration_accepted")[-1]
    assert declaration["unit_instance_id"] == shooter
    (pool,) = cast(list[RangedAttackPoolPayload], declaration["attack_pools"])
    return RangedAttackPool.from_payload(pool)


def assert_outcast_ambush_shot(choice: str) -> None:
    own_turn = choice != "opponent-turn"
    definitions = component_detachment_definitions("corsair-coterie")
    shooter, target = "own:rangers", "foe:firer"
    battle = scene(
        definitions,
        (selection(definitions, "000000592", "rangers"),),
        (selection(definitions, "000002759", "firer"),),
        detachment_id_by_faction={"aeldari": "corsair-coterie"},
        phase=BattlePhase.SHOOTING,
        active="owner" if own_turn else "opponent",
    )
    locate(battle, shooter, grid(battle.units[shooter], 8, 10))
    locate(battle, target, grid(battle.units[target], 18, 10))
    battle.state.gain_command_points(
        player_id="owner", amount=1, source_id="ambush:cp", source_kind=CommandPointSourceKind.OTHER
    )
    anchor(battle)
    session = battle.session
    wanted = "use_stratagem" if own_turn else "select_shooting_unit"
    pending = request(session.advance_until_decision_or_terminal(), wanted)
    options = [row for row in pending.options if ":outcast-ambush:" in row.option_id]
    if not own_turn:
        assert not options
        assert battle.state.command_point_total("owner") == 1
        return
    (option,) = options
    assert option.option_id.endswith(f":target:{shooter}")
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    accept = choice == "accept"
    request(
        restored.submit_option(
            request_id=pending.request_id,
            option_id=option.option_id if accept else "decline_stratagem_window",
            result_id=f"ambush:{choice}",
        ),
        "select_shooting_unit",
    )
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    assert len(state.persisting_effects_for_unit(shooter)) == (3 if accept else 0)
    pool = committed_rifle_pool(restored, shooter=shooter, target=target)
    profile = definitions.weapon("000000592:long-rifle")
    assert profile.attack_profile.fixed_attacks is not None
    assert pool.weapon_profile.armor_penetration.final == profile.armor_penetration.final - int(
        accept
    )
    assert (WeaponKeyword.IGNORES_COVER in pool.weapon_profile.keywords) is accept
    assert (WeaponKeyword.RAPID_FIRE in pool.weapon_profile.keywords) is accept
    assert pool.attacks == profile.attack_profile.fixed_attacks + int(accept)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="ambush")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def card_assignment(
    definitions: Section02Definitions,
    enhancement_id: str,
    unit: UnitMusterSelection,
) -> EnhancementAssignment:
    (enhancement,) = (
        row
        for row in definitions.package.army_catalog.enhancements
        if row.enhancement_id == enhancement_id
    )
    return EnhancementAssignment(
        enhancement_id=enhancement.enhancement_id,
        target_unit_selection_id=unit.unit_selection_id,
        model_profile_id=unit.model_profile_selections[0].model_profile_id,
        model_index=1,
        source_id=enhancement.source_id,
    )


def assert_outcast_upgrade_shot(choice: str) -> None:
    outcast = "path-of-the-outcast"
    definitions = component_detachment_definitions(outcast)
    rangers = selection(definitions, "000000592", "rangers")
    character = choice == "assassins-eye-character"
    assassination = choice.startswith("assassins-eye")
    camouflaged = choice == "camo"
    enemy = selection(definitions, "000002759" if character else "000002531", "target")
    upgrade = "assassins-eye" if assassination else "camouflaged-snipers"
    assignments = (
        (card_assignment(definitions, f"aeldari:{outcast}:{upgrade}-upgrade", rangers),)
        if assassination or camouflaged
        else ()
    )
    battle = scene(
        definitions,
        (rangers,),
        (enemy,),
        detachment_id_by_faction={"aeldari": outcast},
        own_enhancement_assignments=assignments,
        phase=BattlePhase.SHOOTING,
    )
    shooter, target = "own:rangers", "foe:target"
    locate(battle, shooter, grid(battle.units[shooter], 8, 10))
    locate(battle, target, grid(battle.units[target], 18, 10))
    if not assassination:
        battle.state.record_persisting_effect(
            PersistingEffect(
                effect_id="wave1:hidden",
                source_rule_id="wave1:prior-hidden-status",
                owner_player_id="owner",
                target_unit_instance_ids=(shooter,),
                started_battle_round=1,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload=unit_hidden_payload(source_rule_kind="prior-hidden-status"),
            )
        )
        assert unit_is_hidden_by_effects(battle.state.persisting_effects_for_unit(shooter))
    anchor(battle)
    pending = request(battle.session.advance_until_decision_or_terminal(), "select_shooting_unit")
    saved = json.loads(json.dumps(battle.session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert restored.lifecycle.pending_decision_request() == pending
    initial = restored.lifecycle.to_payload()
    pool = committed_rifle_pool(restored, shooter=shooter, target=target)
    profile = definitions.weapon("000000592:long-rifle")
    assert pool.weapon_profile.armor_penetration.final == profile.armor_penetration.final - int(
        character
    )
    if not assassination:
        state = restored.lifecycle.state
        assert state is not None
        assert unit_is_hidden_by_effects(state.persisting_effects_for_unit(shooter)) is camouflaged
        expected = "preserved" if camouflaged else "lost"
        (hidden,) = events(restored, f"unit_hidden_status_{expected}_after_shooting")
        assert hidden["unit_instance_id"] == shooter
    proof = ReplayArtifact.capture(
        artifact_id=f"wave1:{choice}",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    replay = ReplayRunner(proof).run()
    assert replay.reproduced_exactly, replay.to_payload()


def assert_veterans_native_muster(choice: str) -> None:
    detachment = "corsair-coterie"
    original = component_detachment_definitions(detachment)
    catalog, _ = pinned_anvanth(original.package.army_catalog)
    definitions = replace(original, package=replace(original.package, army_catalog=catalog))
    reavers = selection(definitions, "000002531", "reavers")
    spare = selection(definitions, "000002531", "spare")
    third = selection(definitions, "000002531", "third")
    warlord = selection(definitions, "000002759", "warlord")
    epic_hero = selection(definitions, "000004194", "epic")
    candidates = {
        "distinct": ("infamy", third),
        "duplicate": ("voidstone", third),
        "ineligible": ("infamy", warlord),
        "archraider-epic-hero": ("archraider", epic_hero),
        "ordinary-epic-hero": ("aeldari:path-of-the-outcast:assassins-eye-upgrade", epic_hero),
        "archraider-non-character": ("archraider", third),
    }
    enhancement_id, bearer = candidates[choice]
    assignments: tuple[EnhancementAssignment, ...] = (
        card_assignment(definitions, "voidstone", reavers),
        card_assignment(definitions, "webway-pathstone", spare),
        card_assignment(definitions, enhancement_id, bearer),
    )
    if choice == "distinct":
        assignments = (*assignments, card_assignment(definitions, "archraider", epic_hero))
    detachment_ids = (
        (detachment, "path-of-the-outcast") if choice == "ordinary-epic-hero" else (detachment,)
    )
    request = ArmyMusterRequest(
        army_id="veterans",
        player_id="owner",
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(
            "aeldari", detachment_ids, tuple(sorted({row.enhancement_id for row in assignments}))
        ),
        force_disposition_id="priority-assets",
        unit_selections=(reavers, spare, third, warlord, epic_hero),
        enhancement_assignments=assignments,
        warlord_selection=WarlordSelection(
            model_profile_id=warlord.model_profile_selections[0].model_profile_id,
            model_index=1,
            unit_selection_id=warlord.unit_selection_id,
            source_id="veterans:warlord",
        ),
        roster_legality_required=True,
    )
    points = mfm_2026_10.source_package()
    calculation = calculate_mfm_army_points(catalog=catalog, request=request, source_package=points)
    request = replace(
        request,
        points_source_package_id=points.source_package_id,
        unit_points=calculation.roster_unit_point_values(),
        enhancement_point_values=calculation.roster_enhancement_point_values(),
    )
    report = validate_roster_legality(
        catalog=catalog, request=request, model_geometries=definitions.package.model_geometries
    )
    expected = {
        "distinct": None,
        "duplicate": "enhancement_repeated_assignment_forbidden",
        "ineligible": "corsair_coterie_anhrathe_required",
        "archraider-epic-hero": None,
        "ordinary-epic-hero": "epic_hero_enhancement_forbidden",
        "archraider-non-character": "corsair_coterie_archraider_character_required",
    }[choice]
    if expected is None:
        assert report.is_legal, report.violations
        army = muster_army(
            catalog=catalog, request=request, model_geometries=definitions.package.model_geometries
        )
        assert army.enhancement_assignments == request.enhancement_assignments
        assert sum(row.points for row in army.enhancement_point_values) == (
            100 if choice == "distinct" else 75
        )
        assert ArmyDefinition.from_payload(army.to_payload()) == army
        shared_bearer = replace(
            assignments[-1], target_unit_selection_id=assignments[0].target_unit_selection_id
        )
        with pytest.raises(ArmyMusteringError, match="must not receive multiple Enhancements"):
            replace(request, enhancement_assignments=(*assignments[:-1], shared_bearer))
    else:
        assert expected in {row.violation_code for row in report.violations}, report.violations


def assert_infamy_objective_control() -> None:
    detachment = "corsair-coterie"
    definitions = component_detachment_definitions(detachment)
    corsairs = selection(definitions, "000002531", "corsairs")
    battle = scene(
        definitions,
        (corsairs,),
        (
            selection(definitions, "000002531", "near"),
            selection(definitions, "000002531", "far"),
            selection(definitions, "000002759", "floor"),
        ),
        detachment_id_by_faction={"aeldari": detachment},
        own_enhancement_assignments=(card_assignment(definitions, "infamy", corsairs),),
    )
    for unit_id, x, y in (
        ("own:corsairs", 8, 10),
        ("foe:near", 14, 10),
        ("foe:far", 25, 10),
        ("foe:floor", 8, 15),
    ):
        locate(battle, unit_id, grid(battle.units[unit_id], x, y))
    anchor(battle)
    saved = json.loads(json.dumps(battle.session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    bundle = restored.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    for unit_id, expected_base, delta in (
        ("own:corsairs", 2, 0),
        ("foe:near", 2, -1),
        ("foe:far", 2, 0),
        ("foe:floor", 1, 0),
    ):
        model = battle.units[unit_id].own_models[0]
        base = model_objective_control_characteristic(model, battle_shocked=False)
        assert base.final == expected_base
        live = model_objective_control_characteristic(
            model,
            battle_shocked=False,
            state=state,
            unit_instance_id=unit_id,
            runtime_modifier_registry=bundle.runtime_modifier_registry,
        )
        assert live.final == base.final + delta


def assert_voidstone_save(*, enhanced: bool) -> None:
    detachment = "corsair-coterie"
    definitions = component_detachment_definitions(detachment)
    corsairs = selection(definitions, "000002531", "corsairs")
    battle = scene(
        definitions,
        (corsairs, selection(definitions, "000002531", "spare")),
        (selection(definitions, "000000592", "rangers"),),
        detachment_id_by_faction={"aeldari": detachment},
        own_enhancement_assignments=(card_assignment(definitions, "voidstone", corsairs),),
        phase=BattlePhase.SHOOTING,
        active="opponent",
        seed="outcast-native-post-shot",
        rng_seed_label="outcast-eldritch-casualty",
    )
    shooter, target = "foe:rangers", "own:corsairs" if enhanced else "own:spare"
    for unit_id, x, y in (
        (shooter, 8, 10),
        ("own:corsairs", 18, 10),
        ("own:spare", 18, 19),
    ):
        locate(battle, unit_id, grid(battle.units[unit_id], x, y))
    anchor(battle)
    pending = request(battle.session.advance_until_decision_or_terminal(), "select_shooting_unit")
    saved = json.loads(json.dumps(battle.session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert restored.lifecycle.pending_decision_request() == pending
    initial = restored.lifecycle.to_payload()
    shot = shooting_request(restored, shooter)
    rifles = [row for row in weapon_rows(shot) if row["wargear_id"] == "000000592:long-rifle"]
    assert rifles
    declare_shooting(restored, shot, rifles, (target,) * len(rifles))
    finish_attacks(restored)
    saves = [
        row["payload"] for row in events(restored, "attack_sequence_step") if row["step"] == "save"
    ]
    assert saves
    for save in saves:
        assert isinstance(save, dict)
        options = save["save_options"]
        assert isinstance(options, list)
        invulnerable = [
            option["target_number"]
            for option in options
            if isinstance(option, dict) and option["save_kind"] == "invulnerable"
        ]
        assert invulnerable == ([5] if enhanced else [])
    proof = ReplayArtifact.capture(
        artifact_id=f"wave1:voidstone:{enhanced}",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    replay = ReplayRunner(proof).run()
    assert replay.reproduced_exactly, replay.to_payload()


def assert_pirates_due_fight(choice: str) -> None:
    detachment = "corsair-coterie"
    definitions = component_detachment_definitions(detachment)
    anhrathe = choice.startswith("anhrathe")
    accept = choice != "decline"
    battle = scene(
        definitions,
        (selection(definitions, "000002531" if anhrathe else "000000592", "fighters"),),
        (selection(definitions, "000000592", "defender"),),
        detachment_id_by_faction={"aeldari": detachment},
        phase=BattlePhase.FIGHT,
        seed=f"pirates-due:{choice}",
    )
    assert battle.state.mission_setup is not None
    marker = next(
        row
        for row in battle.state.mission_setup.objective_markers
        if row.objective_role.value == "central"
    )
    # Keep both front ranks engaged and the defender within the live marker's range.
    y = marker.y_inches - 1.5
    for unit_id, x in (
        ("own:fighters", marker.x_inches + 3.6),
        ("foe:defender", marker.x_inches + 2.2),
    ):
        models = battle.units[unit_id].own_models
        locate(battle, unit_id, tuple(Pose.at(x, y + 1.2 * i) for i in range(len(models))))
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="pirates:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    session = battle.session
    pending = decline_moves(session)
    assert pending.decision_type == "use_stratagem", pending
    (option,) = (row for row in pending.options if ":pirates-due:" in row.option_id)
    assert option.option_id.endswith(":target:own:fighters")
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    initial = restored.lifecycle.to_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        restored.submit_option(
            request_id=pending.request_id,
            option_id=option.option_id.replace("own:fighters", "foe:defender"),
            result_id="pirates:forged",
        )
    assert restored.to_persistence_payload() == saved
    request(
        restored.submit_option(
            request_id=pending.request_id,
            option_id=option.option_id if accept else "decline_stratagem_window",
            result_id=f"pirates:{choice}",
        ),
        "select_fight_activation",
    )
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == int(not accept)
    select_fight(restored, "own:fighters")
    rerolls: list[dict[str, JsonValue]] = []
    for _ in range(80):
        if events(restored, "attack_sequence_completed"):
            break
        current = request(restored.advance_until_decision_or_terminal())
        payload = current.payload
        if (
            current.decision_type == "select_dice_reroll"
            and isinstance(payload, dict)
            and payload.get("roll_type") == "attack_sequence.wound"
            and "pirates-due" in str(payload.get("source_rule_id"))
        ):
            rerolls.append(payload)
            option_id = next(row.option_id for row in current.options if row.option_id != "decline")
            restored.submit_option(
                request_id=current.request_id,
                option_id=option_id,
                result_id=f"pirates:{current.request_id}",
            )
        elif current.decision_type == "select_fight_activation_ability":
            restored.submit_option(
                request_id=current.request_id,
                option_id="decline_fight_activation_ability",
                result_id=f"pirates:{current.request_id}",
            )
        else:
            submit_fixture_request(restored, current)
    assert events(restored, "attack_sequence_completed")
    assert bool(rerolls) is accept
    for payload in rerolls:
        permission = payload["permission"]
        assert isinstance(permission, dict)
        assert permission["component_selection_policy"] == (
            "whole_roll" if anhrathe else "component_selection"
        )
        attack = payload["attack_context"]
        assert isinstance(attack, dict)
        wound = attack["wound_roll_state"]
        assert isinstance(wound, dict)
        if not anhrathe:
            assert wound["current_values"] == [1]
    if accept:
        assert len(events(restored, "dice_reroll_resolved")) >= len(rerolls)
    proof = ReplayArtifact.capture(
        artifact_id=f"wave1:pirates:{choice}",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    replay = ReplayRunner(proof).run()
    assert replay.reproduced_exactly, replay.to_payload()


def assert_detachment_inventory(
    detachment: str, cost: int, disposition: str, enhancements: dict[str, int], stratagems: set[str]
) -> None:
    faction = mfm_2026_10.source_package().faction_by_id("aeldari")
    (points,) = (row for row in faction.detachments if row.detachment_id == detachment)
    assert points.detachment_point_cost == cost
    assert points.allowed_force_disposition_ids == (disposition,)
    assert {row.enhancement_id: row.points for row in points.enhancements} == enhancements

    if detachment == "corsair-coterie":
        contribution = corsair_manifest.runtime_contribution()
        descriptor_ids = corsair_ir.supported_coverage_descriptor_ids()
        detachment_hooks = {
            binding.hook_id
            for binding in contribution.unit_move_completed_mortal_wound_hook_bindings
        } | {binding.hook_id for binding in contribution.phase_end_objective_control_hook_bindings}
    else:
        contribution = outcast_manifest.runtime_contribution()
        descriptor_ids = outcast_ir.supported_coverage_descriptor_ids()
        detachment_hooks = {
            binding.hook_id for binding in contribution.shooting_unit_selected_hook_bindings
        }
    (rule,) = (
        row
        for row in faction_execution_2026_27.execution_records()
        if row.detachment_id == detachment and row.coverage_kind.value == "detachment_rule"
    )
    assert (
        rule.execution_status
        is faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_NAMED_HANDLER
    )
    assert set(rule.runtime_consumer_ids) == detachment_hooks
    assert len(descriptor_ids) == len(enhancements) + len(stratagems)
    assert {
        row.definition.stratagem_id.rsplit(":", 1)[-1] for row in contribution.stratagem_records
    } == stratagems
    assert all(row.definition.command_point_cost == 1 for row in contribution.stratagem_records)
    assert all(row.definition.handler_id != "record_only" for row in contribution.stratagem_records)


def assert_archraider_native_decisions(choice: str) -> None:
    detachment = "corsair-coterie"
    definitions = component_detachment_definitions(detachment)
    kharseth = selection(definitions, "000004194", "kharseth")
    battle = scene(
        definitions,
        (kharseth,),
        (selection(definitions, "000000592", "rangers"),),
        detachment_id_by_faction={"aeldari": detachment},
        own_enhancement_assignments=(card_assignment(definitions, "archraider", kharseth),),
        setup=True,
        seed="wave1-archraider",
    )
    session = battle.session
    model_id = battle.units["own:kharseth"].own_model_ids()[0]
    enemy_x = 44.0 if choice == "distant" else 28.5

    def pose(index: int, player: str, _model: str) -> Pose:
        if player == "owner":
            return Pose.at(17, 14)
        return Pose.at(enemy_x + index % 3 * 1.5, 14 + index // 3 * 1.5)

    status = session.advance_until_decision_or_terminal()
    deploy_step = battle.state.current_setup_step
    assert deploy_step is SetupStep.DEPLOY_ARMIES
    assert request(status).decision_type == "select_deployment_unit"
    status = submit_all_deployments_if_pending(
        session.lifecycle, status, result_id_prefix="archraider:deploy", pose_factory=pose
    )
    prebattle = request(status, "select_prebattle_action")
    assert not events(session, "battle_started")
    offered = request(
        session.submit_option(
            request_id=prebattle.request_id,
            option_id="complete_prebattle_actions",
            result_id="archraider:complete-prebattle",
        ),
        "select_faction_rule_setup_option",
    )
    assert battle.state.current_setup_step is SetupStep.RESOLVE_PREBATTLE_ACTIONS
    assert not events(session, "battle_started")
    assert offered.actor_id == "owner"
    (option,) = offered.options
    assert isinstance(option.payload, dict)
    assert option.payload["selected_model_instance_id"] == model_id

    session = _restore_archraider_choice(session, offered)
    before_choice = session.lifecycle.to_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=offered.request_id,
            option_id=option.option_id.replace(model_id, "foe:rangers:forged"),
            result_id="archraider:forged-model",
        )
    assert session.lifecycle.to_payload() == before_choice
    status = session.submit_option(
        request_id=offered.request_id, option_id=option.option_id, result_id="archraider:model"
    )
    (selected,) = events(session, "aeldari_corsair_coterie_archraider_model_selected")
    assert selected["selected_model_instance_id"] == model_id
    assert events(session, "battle_started")
    _assert_archraider_replay(session, before_choice, "archraider:model")

    state = session.lifecycle.state
    assert state is not None
    status = _opponent_ambush_window(session, status)
    window = request(status, "use_stratagem")
    (ambush,) = (row for row in window.options if ":outcast-ambush:" in row.option_id)
    assert ambush.option_id.endswith(":target:foe:rangers")
    balance = state.command_point_total("opponent")
    assert balance >= 2
    status = session.submit_option(
        request_id=window.request_id,
        option_id=ambush.option_id,
        result_id="archraider:opponent-use",
    )

    if choice == "distant":
        request(status, "select_shooting_unit")
        assert state.command_point_total("opponent") == balance - 1
        assert not events(session, "aeldari_corsair_coterie_lord_of_deceit_used")
        return

    cost = request(status, "select_stratagem_cost_modifier_option")
    assert cost.actor_id == "owner"
    assert isinstance(cost.payload, dict)
    assert cost.payload["eligible_model_instance_ids"] == [model_id]
    assert state.command_point_total("opponent") == balance
    session = _restore_archraider_choice(session, cost)
    before_cost = session.lifecycle.to_payload()
    decision = "use" if choice == "accept" else "decline"
    (cost_option,) = (row for row in cost.options if row.option_id.endswith(f":{decision}"))
    resolved = session.submit_option(
        request_id=cost.request_id,
        option_id=cost_option.option_id,
        result_id=f"archraider:{decision}",
    )
    request(resolved, "select_shooting_unit")
    state = session.lifecycle.state
    assert state is not None
    modified_cost = 2 if choice == "accept" else 1
    assert state.command_point_total("opponent") == balance - modified_cost
    (use,) = state.stratagem_use_records
    assert use.command_point_cost == modified_cost
    assert use.targeted_unit_instance_ids == ("foe:rangers",)
    event = "used" if choice == "accept" else "declined"
    assert events(session, f"aeldari_corsair_coterie_lord_of_deceit_{event}")
    _assert_archraider_replay(session, before_cost, "archraider:cost")


def assert_simultaneous_archraider_and_piratical_raiders(first: str) -> None:
    detachment = "corsair-coterie"
    definitions = component_detachment_definitions(detachment)
    kharseth = selection(definitions, "000004194", "kharseth")
    voidscarred = UnitMusterSelection(
        unit_selection_id="voidscarred",
        datasheet_id="000002532",
        model_profile_selections=(
            ModelProfileSelection("000002532:corsair-voidscarred", 4),
            ModelProfileSelection("000002532:voidscarred-felarch", 1),
        ),
    )
    split = first == "split-owner"
    rangers = selection(definitions, "000000592", "rangers")
    battle = scene(
        definitions,
        (kharseth,) if split else (kharseth, voidscarred),
        (rangers, voidscarred) if split else (rangers,),
        detachment_id_by_faction={"aeldari": detachment},
        own_enhancement_assignments=(card_assignment(definitions, "archraider", kharseth),),
        setup=True,
        seed="wave1-start-battle",
    )
    session = battle.session

    def pose(index: int, player: str, model: str) -> Pose:
        if model.startswith("own:kharseth:"):
            return Pose.at(12, 19)
        origin = 12 if player == "owner" else 44
        y = 24 if model.startswith("foe:voidscarred:") else 14
        return Pose.at(origin + index % 3 * 1.5, y + index // 3 * 1.5)

    status = submit_all_deployments_if_pending(
        session.lifecycle,
        session.advance_until_decision_or_terminal(),
        result_id_prefix="start-battle:deploy",
        pose_factory=pose,
    )
    prebattle = request(status, "select_prebattle_action")
    replay_start = session.lifecycle.to_payload()
    status = session.submit_option(
        request_id=prebattle.request_id,
        option_id="complete_prebattle_actions",
        result_id="start-battle:complete-prebattle",
    )
    archraider = "select_faction_rule_setup_option"
    quarry = "select_tracked_target"
    if split:
        scout = request(status, "select_prebattle_action")
        assert scout.actor_id == "opponent"
        status = session.submit_option(
            request_id=scout.request_id,
            option_id="complete_prebattle_actions",
            result_id="start-battle:complete-opposing-prebattle",
        )
        first_choice = request(status, archraider)
        assert first_choice.actor_id == battle.state.turn_order[0] == "owner"
        _assert_start_battle_history_rejected(session, first_choice, "incomplete-population")
    else:
        order = request(status, "resolve_sequencing_order")
        assert order.actor_id == "owner"
        assert {option.label for option in order.options} == {
            "Archraider",
            "Piratical Raiders (own:voidscarred)",
        }
        if first == "archraider":
            _assert_start_battle_history_rejected(session, order, "missing-opening")
        session = _restore_archraider_choice(session, order)
        (first_option,) = (
            option
            for option in order.options
            if option.option_id.startswith("next:tracked-target:") == (first == "piratical-raiders")
        )
        status = session.submit_option(
            request_id=order.request_id,
            option_id=first_option.option_id,
            result_id="start-battle:choose-order",
        )

    resolution_order = (
        (quarry, archraider) if first == "piratical-raiders" else (archraider, quarry)
    )
    for decision_type in resolution_order:
        choice = request(status, decision_type)
        assert choice.actor_id == ("opponent" if split and decision_type == quarry else "owner")
        if first == "piratical-raiders" and decision_type == archraider:
            _assert_start_battle_history_rejected(session, choice, "missing-prior-issuance")
        assert not events(session, "battle_started")
        session = _restore_archraider_choice(session, choice)
        (option,) = choice.options
        status = session.submit_option(
            request_id=choice.request_id,
            option_id=option.option_id,
            result_id=f"start-battle:{decision_type}",
        )
    assert len(events(session, "battle_started")) == 1
    (model_selection,) = events(session, "aeldari_corsair_coterie_archraider_model_selected")
    model_id = battle.units["own:kharseth"].own_model_ids()[0]
    assert model_selection["selected_model_instance_id"] == model_id
    (tracked_selection,) = events(session, "tracked_target_selected")
    tracked = tracked_selection["tracked_target_record"]
    assert isinstance(tracked, dict)
    assert tracked["source_unit_instance_id"] == ("foe:voidscarred" if split else "own:voidscarred")
    assert tracked["target_unit_instance_id"] == ("own:kharseth" if split else "foe:rangers")
    _assert_archraider_replay(session, replay_start, f"start-battle:{first}")


def _assert_start_battle_history_rejected(
    session: LocalGameSession, pending: DecisionRequest, tamper: str
) -> None:
    payload = deepcopy(session.lifecycle.to_payload())
    events = payload["decisions"]["event_log"]
    transitions = [event for event in events if event["event_type"] == "timing_batch_transition"]
    assert transitions
    if tamper == "missing-opening":
        (opening,) = transitions
        events.remove(opening)
        reason = "requires a retained opening"
    elif tamper == "missing-prior-issuance":
        prior_request = payload["decisions"]["records"][-1]["request"]
        assert prior_request["decision_type"] == "select_tracked_target"
        (issued,) = (
            event
            for event in events
            if event["event_type"] == "decision_requested" and event["payload"] == prior_request
        )
        events.remove(issued)
        reason = "completion is out of retained decision order"
    else:
        assert tamper == "incomplete-population"
        opened, selected = transitions
        selected_payload = selected["payload"]
        assert isinstance(selected_payload, dict)
        selected_batch = selected_payload["batch"]
        assert isinstance(selected_batch, dict)
        identifier = selected_batch["selected_participant_id"]
        assert isinstance(identifier, str)
        for transition in (opened, selected):
            row = transition["payload"]
            assert isinstance(row, dict)
            batch = row["batch"]
            assert isinstance(batch, dict)
            participants = batch["participants"]
            assert isinstance(participants, list)
            assert len(participants) == 2
            (retained,) = (
                participant
                for participant in participants
                if isinstance(participant, dict) and participant["participant_id"] == identifier
            )
            batch["participants"] = [retained]
        reason = "opening source population drifted"

    for index, event in enumerate(events, start=1):
        event["event_id"] = f"event-{index:06d}"
    with pytest.raises(GameLifecycleError, match=reason):
        GameLifecycle.from_payload(payload)

    controller = session.lifecycle.decision_controller
    original_log = controller.event_log
    controller.event_log = EventLog.from_payload(events)
    try:
        forged_state = session.lifecycle.to_payload()
        rejected = session.submit_option(
            request_id=pending.request_id,
            option_id=pending.options[0].option_id,
            result_id=f"start-battle:{tamper}",
        )
        assert rejected.status_kind is LifecycleStatusKind.INVALID
        assert isinstance(rejected.payload, dict)
        assert reason in str(rejected.payload["detail"])
        assert session.lifecycle.to_payload() == forged_state
    finally:
        controller.event_log = original_log


def _restore_archraider_choice(
    session: LocalGameSession, pending: DecisionRequest
) -> LocalGameSession:
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert restored.lifecycle.pending_decision_request() == pending
    return restored


def _assert_archraider_replay(
    session: LocalGameSession, initial: GameLifecyclePayload, artifact_id: str
) -> None:
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id=artifact_id,
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _opponent_ambush_window(session: LocalGameSession, status: LifecycleStatus) -> LifecycleStatus:
    state = session.lifecycle.state
    assert state is not None
    for index in range(32):
        pending = request(status)
        if (
            pending.decision_type == "use_stratagem"
            and pending.actor_id == "opponent"
            and state.command_point_total("opponent") >= 2
            and any(":outcast-ambush:" in option.option_id for option in pending.options)
        ):
            return status
        if pending.decision_type == "submit_stratagem_target_proposal":
            status = session.submit_parameterized_payload(
                request_id=pending.request_id,
                payload={"submission_kind": "decline_stratagem_window"},
                result_id=f"archraider:prior:{index}",
            )
            continue
        option_id = {
            "select_movement_unit": pending.options[0].option_id,
            "select_movement_action": "remain_stationary",
            "select_shooting_unit": "complete_shooting_phase",
            "select_charging_unit": "complete_charge_phase",
            "use_stratagem": "decline_stratagem_window",
        }[pending.decision_type]
        status = session.submit_option(
            request_id=pending.request_id,
            option_id=option_id,
            result_id=f"archraider:prior:{index}",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
    raise AssertionError("Opponent Shooting Stratagem window did not open.")
