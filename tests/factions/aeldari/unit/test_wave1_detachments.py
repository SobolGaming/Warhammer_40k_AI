"""Source-backed controls for the Corsair Coterie and Path of the Outcast."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.factions.aeldari.anvanth_v995 import (
    anvanth_mirror_config,
    component_detachment_definitions,
    detachment_checkpoint,
    pathstone_component_muster_requests,
)
from tests.factions.aeldari.anvanth_v995_game import (
    assert_eldritch_suppression_result,
    assert_later_veil_shot,
    assert_outcast_expiration,
    assert_post_shot_distance,
    commit_corsair_post_shot_movement,
    commit_pathstone_deep_strike,
    corsair_shooting_casualty_window,
    submit_pathstone_opening_decision,
)
from tests.movement_submission_helpers import (
    straight_line_witness_for_unit,
    submit_movement_proposal,
)
from tests.sequential_translation_helpers import leading_first_translation_paths
from tests.support.faction_batch01 import (
    Scene,
    anchor,
    events,
    locate,
    request,
    scene,
    selection,
    submit_translation,
    unit_placement,
)
from tests.support.section03_fixtures import grid
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine import (
    primary_mission_boundary_physical_authority as physical_authority,
)
from warhammer40k_core.engine.charge_eligibility import (
    charge_after_fall_back_allowed_by_effects,
    charge_forbidden_by_effects,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    EffectExpirationBoundary,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari.detachments.corsair_coterie import (  # noqa: E501
    manifest as corsair_manifest,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari.detachments.corsair_coterie import (  # noqa: E501
    rule as corsair_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari.detachments.path_of_the_outcast import (  # noqa: E501
    manifest as outcast_manifest,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari.detachments.path_of_the_outcast import (  # noqa: E501
    rule as outcast_rule,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.movement_end_surge_hooks import MovementEndSurgeHookRegistry
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
from warhammer40k_core.engine.phases.movement import FallBackModeKind, MovementPhaseActionKind
from warhammer40k_core.engine.phases.movement_completion_candidates import move_reaction_candidates
from warhammer40k_core.engine.phases.shooting_requests import (
    request_out_of_phase_shooting_declaration,
)
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.ranged_rule_effects import (
    detection_range_bonus_inches_for_effects,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserve_declarations import SELECT_RESERVE_DECLARATION_DECISION_TYPE
from warhammer40k_core.engine.reserves import ReserveKind, ReserveStatus
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
    scoped_rule_ir_from_execution_payload,
)
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.shooting_unit_selected_hooks import ShootingUnitSelectedContext
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
from warhammer40k_core.engine.sticky_objective_control import PhaseEndObjectiveControlContext
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.stratagems import (
    DESTROYED_ENEMY_UNIT_CONTEXT_KEY,
    DESTROYED_TARGET_UNIT_CONTEXT_KEY,
    HIT_TARGET_UNIT_CONTEXT_KEY,
    JUST_SHOT_UNIT_CONTEXT_KEY,
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    StratagemCatalogIndex,
    StratagemEligibilityContext,
    stratagem_use_options,
)
from warhammer40k_core.engine.timing_window_events import record_timing_window_boundary
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import (
    SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
from warhammer40k_core.engine.unit_rule_effects import embark_transport_forbidden_by_effects
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_corsair_coterie_ir_support_2026_27 as corsair_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_path_of_the_outcast_ir_support_2026_27 as outcast_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)


@pytest.mark.parametrize(
    ("detachment", "cost", "disposition", "enhancements", "stratagems"),
    [
        (
            "corsair-coterie",
            2,
            "priority-assets",
            {"archraider": 35, "infamy": 25, "voidstone": 15, "webway-pathstone": 25},
            {
                "pirates-due",
                "lethal-ruse",
                "outcast-ambush",
                "into-the-breach",
                "cloak-and-shadow",
                "vengeful-sorrow",
            },
        ),
        (
            "path-of-the-outcast",
            1,
            "reconnaissance",
            {"assassins-eye": 15, "camouflaged-snipers": 10},
            {"eldritch-suppression", "casting-back-the-veil", "nomads-of-the-hidden-way"},
        ),
    ],
)
def test_pinned_detachment_inventory_loads(
    detachment: str,
    cost: int,
    disposition: str,
    enhancements: dict[str, int],
    stratagems: set[str],
) -> None:
    faction = mfm_2026_10.source_package().faction_by_id("aeldari")
    (points,) = (row for row in faction.detachments if row.detachment_id == detachment)
    assert points.detachment_point_cost == cost
    assert points.allowed_force_disposition_ids == (disposition,)
    assert {row.enhancement_id: row.points for row in points.enhancements} == enhancements

    if detachment == "corsair-coterie":
        contribution = corsair_manifest.runtime_contribution()
        descriptor_ids = corsair_ir.supported_coverage_descriptor_ids()
    else:
        contribution = outcast_manifest.runtime_contribution()
        descriptor_ids = outcast_ir.supported_coverage_descriptor_ids()
    assert len(descriptor_ids) == len(enhancements) + len(stratagems)
    assert {
        row.definition.stratagem_id.rsplit(":", 1)[-1] for row in contribution.stratagem_records
    } == stratagems
    assert all(row.definition.command_point_cost == 1 for row in contribution.stratagem_records)
    assert all(row.definition.handler_id != "record_only" for row in contribution.stratagem_records)


@pytest.mark.parametrize(
    "choice",
    [
        "eldritch-suppression",
        "eldritch-suppression-no-casualty",
        "casting-back-the-veil",
        "nomads-of-the-hidden-way",
        "decline",
        "reactive-opponent-turn",
    ],
)
def test_outcast_post_shooting_cards_restore_and_replay(choice: str) -> None:
    veil = choice == "casting-back-the-veil"
    casualty_roll = choice == "eldritch-suppression"
    attached = not (veil or casualty_roll)
    definitions = component_detachment_definitions("path-of-the-outcast")
    battle = scene(
        definitions,
        (
            selection(definitions, "000000592", "rangers"),
            selection(definitions, "000002759", "spare", equipment=("reaper-launcher",))
            if veil
            else selection(definitions, "000000592", "spare"),
        ),
        (
            selection(definitions, "000002759" if veil else "000002531", "body"),
            selection(definitions, "000002759", "unhit"),
            *((selection(definitions, "000004194", "kharseth"),) if attached else ()),
        ),
        enemy_attachments=(AttachmentDeclaration("kharseth", "body"),) if attached else (),
        detachment_id_by_faction={"aeldari": "path-of-the-outcast"},
        phase=BattlePhase.SHOOTING,
        active="opponent" if choice == "reactive-opponent-turn" else "owner",
        seed="outcast-native-post-shot",
        rng_seed_label="outcast-eldritch-casualty" if casualty_roll else None,
    )
    shooter_id = "own:rangers"
    unhit_id = "foe:unhit"
    bodyguards = battle.units["foe:body"]
    enemy = rules_unit_view_by_id(state=battle.state, unit_instance_id=bodyguards.unit_instance_id)
    assert enemy.is_attached_rules_unit is attached
    locate(battle, shooter_id, grid(battle.units[shooter_id], 8, 10))
    spare = battle.units["own:spare"]
    locate(battle, spare.unit_instance_id, (Pose.at(2.5, 18),) if veil else grid(spare, 11, 19))
    locate(battle, bodyguards.unit_instance_id, grid(bodyguards, 18, 10))
    if attached:
        locate(battle, "foe:kharseth", (Pose.at(18, 8.5),))
    locate(battle, unhit_id, (Pose.at(22, 19),))
    battle.state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="outcast-post-shot:test:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)

    session = battle.session
    if choice == "reactive-opponent-turn":
        # Stage after a rule has granted a reactive shot during the opponent's Shooting phase.
        shot = request(
            request_out_of_phase_shooting_declaration(
                state=battle.state,
                decisions=session.lifecycle.decision_controller,
                ruleset_descriptor=battle.state.runtime_ruleset_descriptor(),
                army_catalog=session.lifecycle.config.army_catalog,
                player_id="owner",
                unit_instance_id=shooter_id,
                parent_phase=BattlePhase.SHOOTING,
                source_rule_id="test:outcast-granted-shot",
                source_decision_request_id="test:outcast-granted-shot:request",
                source_decision_result_id="test:outcast-granted-shot:result",
                source_context={},
                target_unit_ids=(enemy.unit_instance_id,),
            ),
            "submit_shooting_declaration",
        )
    else:
        request(session.advance_until_decision_or_terminal(), "select_shooting_unit")
        shot = shooting_request(session, shooter_id)
    rifles = [row for row in weapon_rows(shot) if row["wargear_id"] == "000000592:long-rifle"]
    assert rifles
    shot_count = 1 if veil or choice.endswith("no-casualty") else 3
    selected_rifles = rifles if casualty_roll else rifles[:shot_count]
    declare_shooting(
        session, shot, selected_rifles, (enemy.unit_instance_id,) * len(selected_rifles)
    )
    finish_attacks(session)
    if choice == "reactive-opponent-turn":
        assert events(session, "out_of_phase_shooting_completed")
        hit_results = [
            row["payload"]
            for row in events(session, "attack_sequence_step")
            if row["step"] == "hit"
        ]
        assert any(isinstance(row, dict) and row.get("successful") is True for row in hit_results)
        assert not events(session, "friendly_unit_has_shot_stratagem_window_opened")
        assert not events(session, "stratagem_used")
        assert battle.state.command_point_total("owner") == 1
        return
    window = session.lifecycle.pending_decision_request()
    assert window is not None
    assert window.decision_type == "resolve_sequencing_order"
    for stratagem in ("eldritch-suppression", "casting-back-the-veil", "nomads-of-the-hidden-way"):
        assert any(f":{stratagem}" in row.option_id for row in window.options)
    selected = (
        "eldritch-suppression"
        if choice in {"decline", "eldritch-suppression-no-casualty"}
        else choice
    )
    (timing_option,) = (row for row in window.options if f":{selected}" in row.option_id)
    window = request(
        session.submit_option(
            request_id=window.request_id,
            option_id=timing_option.option_id,
            result_id=f"outcast-sequence:{selected}",
        ),
        "use_stratagem",
    )
    (candidate,) = (row for row in window.options if f":{selected}:" in row.option_id)
    invalid_target = None
    if selected != "nomads-of-the-hidden-way":
        assert candidate.option_id.endswith(f":effect:hit_enemy_unit:{enemy.unit_instance_id}")
        invalid_target = candidate.option_id.replace(enemy.unit_instance_id, unhit_id)
    pending = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(pending)
    assert restored.to_persistence_payload() == pending
    assert restored.lifecycle.pending_decision_request() == window
    state = restored.lifecycle.state
    assert state is not None
    if invalid_target is not None:
        with pytest.raises(DecisionError, match="not in the finite action space"):
            restored.submit_option(
                request_id=window.request_id,
                option_id=invalid_target,
                result_id="outcast-unhit-target",
            )
        assert restored.to_persistence_payload() == pending
    option_id = "decline_stratagem_window" if choice == "decline" else candidate.option_id
    status = restored.submit_option(
        request_id=window.request_id,
        option_id=option_id,
        result_id=f"outcast-{choice}",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert len(events(restored, "stratagem_used")) == int(choice != "decline")
    assert state.command_point_total("owner") == int(choice == "decline")
    if selected == "eldritch-suppression" and choice != "decline":
        assert_eldritch_suppression_result(
            restored,
            enemy.unit_instance_id,
            len(enemy.alive_models()),
            expect_casualty=casualty_roll,
        )
    elif choice == "nomads-of-the-hidden-way":
        movement = request(status, "select_triggered_movement")
        cap = assert_post_shot_distance(restored, bonus=0)
        assert {row.option_id for row in movement.options} == {
            "decline_triggered_movement",
            f"triggered:{shooter_id}",
        }
        assert charge_forbidden_by_effects(state=state, unit_instance_id=shooter_id)
        assert embark_transport_forbidden_by_effects(
            state.persisting_effects_for_unit(shooter_id), owner_player_id="owner"
        )
        proposal = request(
            restored.submit_option(
                request_id=movement.request_id,
                option_id=f"triggered:{shooter_id}",
                result_id="nomads-movement-choice",
            ),
            "submit_movement_proposal",
        )
        assert state.battlefield_state is not None
        starts = state.battlefield_state.unit_placement_by_id(shooter_id)
        status = submit_translation(
            Scene(restored, state, battle.units), proposal, shooter_id, -float(cap)
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID
        assert state.battlefield_state is not None
        ends = state.battlefield_state.unit_placement_by_id(shooter_id)
        assert [p.pose.position.x for p in ends.model_placements] == [
            p.pose.position.x - cap for p in starts.model_placements
        ]
        assert len(events(restored, "triggered_movement_resolved")) == 1
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id=f"outcast-post-shot:{choice}",
            initial_lifecycle_payload=pending["lifecycle"],
            final_lifecycle=restored.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()
    if veil:
        assert_later_veil_shot(restored, shooter_id, enemy.unit_instance_id, unhit_id)
    if choice in {"casting-back-the-veil", "nomads-of-the-hidden-way"}:
        assert_outcast_expiration(state, choice, shooter_id, enemy.unit_instance_id)


def test_far_reaching_doom_grants_and_expires_on_canonical_rules_unit() -> None:
    state = detachment_checkpoint(phase=BattlePhase.SHOOTING)
    shooter_id = "anvanth-a:shroud-runners-1"
    enemy = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    assert enemy.is_attached_rules_unit
    context = ShootingUnitSelectedContext(
        state, "player-a", 1, shooter_id, "shot-request", "shot-result"
    )
    (grant,) = outcast_rule.apply_far_reaching_doom(context)
    assert grant.persisting_effect.target_unit_instance_ids == (enemy.unit_instance_id,)
    state.record_persisting_effect(grant.persisting_effect)
    effects = state.persisting_effects_for_unit(enemy.unit_instance_id)
    assert detection_range_bonus_inches_for_effects(effects) == 6
    assert (
        detection_range_bonus_inches_for_effects(effects, shot_source_unit_ids=(shooter_id,)) == 0
    )
    with pytest.raises(GameLifecycleError, match="not in the player's army"):
        outcast_rule.apply_far_reaching_doom(
            ShootingUnitSelectedContext(state, "player-a", 1, enemy.unit_instance_id, "bad", "bad")
        )


@pytest.mark.parametrize(
    ("movement", "qualifies"),
    [
        ("normal_move", True),
        ("advance", True),
        ("fall_back", True),
        ("charge_move", True),
        ("pile_in", False),
        ("consolidate", False),
        ("set_up", False),
        ("remain_stationary", False),
    ],
)
def test_relentless_raiders_requires_a_recorded_owner_and_qualifying_move(
    movement: str, qualifies: bool
) -> None:
    state = detachment_checkpoint(phase=BattlePhase.COMMAND)
    registry = RuntimeModifierRegistry.empty()
    shooter_id = "anvanth-a:shroud-runners-1"
    context = UnitMoveCompletedContext(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        runtime_modifier_registry=registry,
        completed_phase=BattlePhase.MOVEMENT,
        trigger_event_id="move-completed",
        trigger_event_payload={},
        triggering_unit_instance_id=shooter_id,
        triggering_player_id="player-a",
        movement_action=movement,
    )
    assert corsair_rule.relentless_raiders_mortal_wound_effects(context) == ()
    previous = state.record_objective_control_boundary(
        completed_phase=BattlePhase.COMMAND,
        timing=ObjectiveControlTiming.PHASE_END,
        runtime_modifier_registry=registry,
    )
    objective = previous.result_by_objective_id(
        "reconnaissance-vs-reconnaissance-layout-3-central-01"
    )
    assert objective.controlled_by_player_id == "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    assert state.battlefield_state is not None
    owner = state.army_definitions[0]
    moved = unit_placement(
        owner.army_id,
        owner.player_id,
        owner.unit_by_id(shooter_id),
        tuple(Pose.at(18.5, 32 + i * 2) for i in range(3)),
    )
    state.replace_battlefield_state(state.battlefield_state.with_unit_placement(moved))
    effects = corsair_rule.relentless_raiders_mortal_wound_effects(context)
    assert bool(effects) is qualifies
    assert all(effect.rolling_player_id == "player-b" for effect in effects)
    assert all(effect.roll_threshold == 2 for effect in effects)


def test_void_thieves_secures_an_objective_once_per_attached_rules_unit() -> None:
    state = detachment_checkpoint(phase=BattlePhase.COMMAND)
    enemy = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    (secured,) = corsair_rule.void_thieves_sticky_states(
        PhaseEndObjectiveControlContext(
            state=state,
            event_log=DecisionController().event_log,
            completed_phase=BattlePhase.COMMAND,
            runtime_modifier_registry=RuntimeModifierRegistry.empty(),
        )
    )
    assert secured.player_id == "player-b"
    assert secured.originating_unit_instance_id in enemy.component_unit_instance_ids
    assert isinstance(secured.replay_payload, dict)
    assert secured.replay_payload["rules_unit_instance_id"] == enemy.unit_instance_id
    assert secured.objective_id == "reconnaissance-vs-reconnaissance-layout-3-central-01"


@pytest.mark.parametrize(
    ("owner_recorded", "in_range", "was_selected", "opponent_turn", "eligible"),
    [
        (False, True, True, True, False),
        (True, False, True, True, False),
        (True, True, False, True, False),
        (True, True, True, True, True),
        (True, True, True, False, False),
    ],
)
def test_cloak_and_shadow_uses_recorded_owner_and_live_range(
    owner_recorded: bool, in_range: bool, was_selected: bool, opponent_turn: bool, eligible: bool
) -> None:
    state = detachment_checkpoint(phase=BattlePhase.COMMAND)
    defender = state.army_definitions[1]
    unit = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    if owner_recorded:
        record = state.record_objective_control_boundary(
            completed_phase=BattlePhase.COMMAND,
            timing=ObjectiveControlTiming.PHASE_END,
            runtime_modifier_registry=RuntimeModifierRegistry.empty(),
        )
        assert (
            record.result_by_objective_id(
                "reconnaissance-vs-reconnaissance-layout-3-central-01"
            ).controlled_by_player_id
            == defender.player_id
        )
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    if not opponent_turn:
        state.active_player_id = defender.player_id
    if not in_range:
        assert state.battlefield_state is not None
        field = state.battlefield_state
        for index, component_id in enumerate(unit.component_unit_instance_ids):
            component = defender.unit_by_id(component_id)
            moved = unit_placement(
                defender.army_id,
                defender.player_id,
                component,
                tuple(
                    Pose.at(35 + model_index * 1.5, 47 + index * 2)
                    for model_index in range(len(component.own_models))
                ),
            )
            field = field.with_unit_placement(moved)
        state.replace_battlefield_state(field)
    state.gain_command_points(
        player_id=defender.player_id,
        amount=1,
        source_id="cloak-and-shadow:test:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    options = stratagem_use_options(
        state=state,
        catalog_records=tuple(
            row
            for row in corsair_manifest.runtime_contribution().stratagem_records
            if row.definition.stratagem_id.endswith(":cloak-and-shadow")
        ),
        context=StratagemEligibilityContext.from_state(
            state=state,
            player_id=defender.player_id,
            trigger_kind=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            timing_window_id="cloak-and-shadow:test:shooting",
            trigger_payload={
                SELECTED_TARGET_UNIT_CONTEXT_KEY: [
                    unit.unit_instance_id if was_selected else "anvanth-a:shroud-runners-1"
                ]
            },
        ),
    )
    expected = (unit.unit_instance_id,) if eligible else ()
    assert tuple(option.option_id.rsplit(":target:", 1)[-1] for option in options) == expected
    assert state.command_point_total(defender.player_id) == 1


def test_cloak_and_shadow_native_offer_keeps_canonical_target_after_restore() -> None:
    definitions = component_detachment_definitions("corsair-coterie")
    battle = scene(
        definitions,
        (
            selection(definitions, "000002531", "body"),
            selection(definitions, "000004194", "kharseth"),
        ),
        (selection(definitions, "000002759", "firer"),),
        attachments=(AttachmentDeclaration("kharseth", "body"),),
        detachment_id_by_faction={"aeldari": "corsair-coterie"},
        phase=BattlePhase.MOVEMENT,
        active="opponent",
        seed="cloak-and-shadow-native",
    )
    state = battle.state
    assert state.mission_setup is not None
    marker = min(
        state.mission_setup.objective_markers,
        key=lambda row: abs(row.x_inches - 30) + abs(row.y_inches - 22),
    )
    group = rules_unit_view_by_id(state=state, unit_instance_id="own:body")
    assert group.is_attached_rules_unit
    x, y = marker.x_inches, marker.y_inches
    locate(battle, "own:body", grid(battle.units["own:body"], x - 1.5, y - 1.5))
    locate(battle, "own:kharseth", (Pose.at(x - 3, y - 1.5),))
    locate(battle, "foe:firer", (Pose.at(x + 9, y - 1.5),))
    state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="cloak-native:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    session = battle.session
    move = request(session.advance_until_decision_or_terminal(), "select_movement_unit")
    act = request(
        session.submit_option(
            request_id=move.request_id, option_id="foe:firer", result_id="cloak-native:pick"
        ),
        "select_movement_action",
    )
    overwatch = request(
        session.submit_option(
            request_id=act.request_id,
            option_id="remain_stationary",
            result_id="cloak-native:stationary",
        ),
        "submit_stratagem_target_proposal",
    )
    request(
        session.submit_parameterized_payload(
            request_id=overwatch.request_id,
            payload={"submission_kind": "decline_stratagem_window"},
            result_id="cloak-native:decline-overwatch",
        ),
        "select_shooting_unit",
    )
    control = state.objective_control_records[-1]
    assert control.timing is ObjectiveControlTiming.PHASE_END
    assert (
        control.result_by_objective_id(marker.objective_marker_id).controlled_by_player_id
        == "owner"
    )
    shoot = shooting_request(session, "foe:firer")
    available_weapons = weapon_rows(shoot)
    assert available_weapons
    declare_shooting(session, shoot, available_weapons[:1], (group.unit_instance_id,))
    window = session.lifecycle.pending_decision_request()
    assert window is not None
    if window.decision_type == "resolve_sequencing_order":
        (choice,) = (row for row in window.options if ":cloak-and-shadow" in row.option_id)
        window = request(
            session.submit_option(
                request_id=window.request_id,
                option_id=choice.option_id,
                result_id="cloak-native:sequence",
            )
        )
    assert window.decision_type == "use_stratagem"
    (option,) = (row for row in window.options if ":cloak-and-shadow:" in row.option_id)
    assert f":target:{group.unit_instance_id}:" in option.option_id + ":"
    assert all(
        f":target:{component}:" not in row.option_id + ":"
        for row in window.options
        for component in group.component_unit_instance_ids
    )
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert restored.lifecycle.pending_decision_request() == window
    forged = option.option_id.replace(group.unit_instance_id, group.component_unit_instance_ids[0])
    with pytest.raises(DecisionError, match="not in the finite action space"):
        restored.submit_option(
            request_id=window.request_id, option_id=forged, result_id="cloak-native:forged"
        )
    assert restored.to_persistence_payload() == saved
    status = restored.submit_option(
        request_id=window.request_id, option_id=option.option_id, result_id="cloak-native:accept"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    restored_state = restored.lifecycle.state
    assert restored_state is not None
    assert restored_state.command_point_total("owner") == 0
    (restriction,) = events(restored, "generic_stratagem_smokescreen_target_restriction_registered")
    effect = restriction["persisting_effect"]
    assert isinstance(effect, dict)
    assert effect["target_unit_instance_ids"] == [group.unit_instance_id]
    finish_attacks(restored)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="cloak-native")).run()
    assert replay.reproduced_exactly, replay.to_payload()


def test_cloak_and_shadow_uses_core_stealth_for_every_model_in_attached_unit() -> None:
    state = detachment_checkpoint(phase=BattlePhase.SHOOTING)
    unit = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    assert unit.is_attached_rules_unit
    assert (
        rules_unit_stealth_sources(state=state, target_unit_instance_id=unit.unit_instance_id)
        is None
    )
    (row,) = (
        record
        for record in corsair_manifest.runtime_contribution().stratagem_records
        if record.definition.stratagem_id.endswith(":cloak-and-shadow")
    )
    result = execute_rule_ir(
        rule_ir=scoped_rule_ir_from_execution_payload(row.definition.effect_payload),
        context=RuleExecutionContext(
            game_id=state.game_id,
            player_id=unit.owner_player_id,
            battle_round=state.battle_round,
            phase=BattlePhase.SHOOTING,
            active_player_id=state.active_player_id,
            source_unit_instance_id=unit.unit_instance_id,
            target_unit_instance_ids=(unit.unit_instance_id,),
            state=state,
            event_log=DecisionController().event_log,
        ),
    )
    assert result.status is RuleExecutionStatus.APPLIED
    stealth = rules_unit_stealth_sources(state=state, target_unit_instance_id=unit.unit_instance_id)
    assert isinstance(stealth, dict)
    grants = stealth["sources"]
    assert isinstance(grants, list)
    (grant,) = grants
    assert isinstance(grant, dict)
    assert grant["model_ids"] == sorted(model.model_instance_id for model in unit.alive_models())
    (_, contextual_effect) = result.effect_payloads
    restriction = contextual_effect["effect"]
    assert isinstance(restriction, dict)
    assert restriction["kind"] == "set_contextual_status"
    parameters = restriction["parameters"]
    assert isinstance(parameters, list)
    assert {"key": "hit_roll_modifier", "value": 0} in parameters
    assert {"key": "targeting_max_range_inches", "value": 18.0} in parameters
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_end(
            battle_round=state.battle_round,
            phase=BattlePhase.SHOOTING,
            player_id="player-a",
        )
    )
    assert (
        rules_unit_stealth_sources(state=state, target_unit_instance_id=unit.unit_instance_id)
        is None
    )


@pytest.mark.parametrize("stratagem", ["into-the-breach", "vengeful-sorrow"])
def test_corsair_casualty_stratagem_commits_attached_movement_after_restore(stratagem: str) -> None:
    friendly_shot = stratagem == "into-the-breach"
    battle, unit_id, window = corsair_shooting_casualty_window(friendly_shot=friendly_shot)
    session = battle.session
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert restored.lifecycle.pending_decision_request() == window
    initial = restored.lifecycle.to_payload()
    state = restored.lifecycle.state
    assert state is not None
    (choice,) = (row for row in window.options if f":{stratagem}:" in row.option_id)
    assert choice.option_id.endswith(f":target:{unit_id}")
    with pytest.raises(DecisionError, match="finite action space"):
        restored.submit_option(
            request_id=window.request_id,
            option_id=choice.option_id.replace(unit_id, "own:corsairs"),
            result_id="corsair:forged-component",
        )
    assert restored.to_persistence_payload() == saved
    status = restored.submit_option(
        request_id=window.request_id, option_id=choice.option_id, result_id="corsair:accept"
    )
    (use,) = state.stratagem_use_records
    assert use.targeted_unit_instance_ids == (unit_id,)
    assert use.command_point_cost == 1
    assert state.command_point_total("owner") == 0
    commit_corsair_post_shot_movement(restored, status, unit_id, surge=not friendly_shot)
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id=f"corsair-casualty:{stratagem}",
            initial_lifecycle_payload=initial,
            final_lifecycle=restored.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


@pytest.mark.parametrize(
    ("trigger_kind", "casualty", "opponent_turn"),
    [
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, "attached", True),
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, "standalone", True),
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, None, True),
        (TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET, "attached", True),
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, "attached", False),
    ],
)
def test_vengeful_sorrow_only_offers_the_formation_that_lost_a_model(
    trigger_kind: TimingTriggerKind, casualty: str | None, opponent_turn: bool
) -> None:
    state = detachment_checkpoint(phase=BattlePhase.SHOOTING)
    defender = state.army_definition_for_player("player-b")
    assert defender is not None
    if not opponent_turn:
        state.active_player_id = defender.player_id
    target = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    assert target.is_attached_rules_unit
    standalone = defender.unit_by_id("anvanth-b:rangers-1")
    unit_ids = {"attached": target.unit_instance_id, "standalone": standalone.unit_instance_id}
    casualty_id = unit_ids[casualty] if casualty is not None else None
    assert state.battlefield_state is not None
    state.replace_battlefield_state(
        state.battlefield_state.with_added_unit_placement(
            unit_placement(
                defender.army_id,
                defender.player_id,
                standalone,
                tuple(Pose.at(28 + i % 3 * 1.5, 32 + i // 3 * 1.5) for i in range(5)),
            )
        )
    )
    state.gain_command_points(
        player_id=defender.player_id,
        amount=1,
        source_id="vengeful-sorrow:test:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    options = stratagem_use_options(
        state=state,
        catalog_records=tuple(
            row
            for row in corsair_manifest.runtime_contribution().stratagem_records
            if row.definition.stratagem_id.endswith(":vengeful-sorrow")
        ),
        context=StratagemEligibilityContext.from_state(
            state=state,
            player_id=defender.player_id,
            trigger_kind=trigger_kind,
            timing_window_id="vengeful-sorrow:test:shooting",
            trigger_payload={
                JUST_SHOT_UNIT_CONTEXT_KEY: "anvanth-a:shroud-runners-1",
                HIT_TARGET_UNIT_CONTEXT_KEY: list(unit_ids.values()),
                DESTROYED_TARGET_UNIT_CONTEXT_KEY: [casualty_id] if casualty_id else [],
                "shooting_player_id": "player-a",
            },
        ),
    )
    offered_units: set[str] = set()
    for option in options:
        assert isinstance(option.payload, dict)
        binding = option.payload["target_binding"]
        assert isinstance(binding, dict)
        unit_id = binding["target_unit_instance_id"]
        assert isinstance(unit_id, str)
        offered_units.add(unit_id)
    if (
        opponent_turn
        and trigger_kind is TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT
        and casualty_id is not None
    ):
        assert offered_units == {casualty_id}
    else:
        assert not offered_units
    assert state.command_point_total(defender.player_id) == 1


@pytest.mark.parametrize("own_turn", [True, False])
def test_outcast_ambush_offers_only_on_own_shooting_turn(own_turn: bool) -> None:
    definitions = component_detachment_definitions("corsair-coterie")
    battle = scene(
        definitions,
        (selection(definitions, "000002533", "shrouds"),),
        (selection(definitions, "000002759", "firer"),),
        detachment_id_by_faction={"aeldari": "corsair-coterie"},
        phase=BattlePhase.SHOOTING,
        active="owner" if own_turn else "opponent",
    )
    state = battle.state
    state.gain_command_points(
        player_id="owner", amount=1, source_id="ambush:cp", source_kind=CommandPointSourceKind.OTHER
    )
    anchor(battle)
    wanted = "use_stratagem" if own_turn else "select_shooting_unit"
    pending = request(battle.session.advance_until_decision_or_terminal(), wanted)
    context = StratagemEligibilityContext.from_state(
        state=state, player_id="owner", trigger_kind=TimingTriggerKind.DURING_PHASE
    )
    records = tuple(
        record
        for record in corsair_manifest.runtime_contribution().stratagem_records
        if record.definition.stratagem_id.endswith(":outcast-ambush")
    )
    options = stratagem_use_options(state=state, catalog_records=records, context=context)
    if own_turn:
        (option,) = options
        assert ":target:own:shrouds" in option.option_id
        assert option.option_id in {row.option_id for row in pending.options}
    else:
        assert not options
    assert state.command_point_total("owner") == 1


@pytest.mark.parametrize(
    ("destroyed_unit", "own_turn"), [(True, True), (False, True), (True, False)]
)
def test_into_the_breach_accepts_the_attached_shooter_after_destroying_an_enemy_unit(
    destroyed_unit: bool,
    own_turn: bool,
) -> None:
    state = detachment_checkpoint(phase=BattlePhase.SHOOTING)
    if own_turn:
        state.active_player_id = "player-b"
    source = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    assert source.is_attached_rules_unit
    enemy_id = "anvanth-a:shroud-runners-1"
    state.gain_command_points(
        player_id=source.owner_player_id,
        amount=1,
        source_id="into-the-breach:test:cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=source.owner_player_id,
        trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
        timing_window_id="into-the-breach:test:shooting",
        trigger_payload={
            JUST_SHOT_UNIT_CONTEXT_KEY: source.unit_instance_id,
            HIT_TARGET_UNIT_CONTEXT_KEY: [enemy_id],
            DESTROYED_TARGET_UNIT_CONTEXT_KEY: [enemy_id],
            DESTROYED_ENEMY_UNIT_CONTEXT_KEY: [enemy_id] if destroyed_unit else [],
        },
    )
    (record,) = (
        row
        for row in corsair_manifest.runtime_contribution().stratagem_records
        if row.definition.stratagem_id.endswith(":into-the-breach")
    )
    options = stratagem_use_options(state=state, catalog_records=(record,), context=context)
    expected = (
        (f"use-stratagem:{record.definition.stratagem_id}:target:{source.unit_instance_id}",)
        if destroyed_unit and own_turn
        else ()
    )
    assert tuple(option.option_id for option in options) == expected
    assert state.command_point_total(source.owner_player_id) == 1


@pytest.mark.parametrize(
    "opening",
    ["engaged", "unengaged", "missing"],
)
def test_lethal_ruse_attached_offer_uses_movement_opening_engagement(
    monkeypatch: pytest.MonkeyPatch, opening: str
) -> None:
    state = detachment_checkpoint(phase=BattlePhase.MOVEMENT)
    state.active_player_id = "player-b"
    source = rules_unit_view_by_id(state=state, unit_instance_id="anvanth-b:kharseth")
    assert source.is_attached_rules_unit
    enemy = state.army_definition_for_player("player-a")
    assert enemy is not None
    opening_only = enemy.unit_by_id("anvanth-a:solitaire")
    late_only = enemy.unit_by_id("anvanth-a:shroud-runners-1")
    field = state.battlefield_state
    assert field is not None
    field = field.with_added_unit_placement(
        unit_placement(enemy.army_id, enemy.player_id, opening_only, (Pose.at(35, 38),))
    ).with_unit_placement(
        unit_placement(
            enemy.army_id,
            enemy.player_id,
            late_only,
            tuple(Pose.at(21.4, 31 + i * 2) for i in range(3)),
        )
    )
    state.replace_battlefield_state(field)
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=source.unit_instance_id
    ) == (late_only.unit_instance_id,)
    state.gain_command_points(
        player_id=source.owner_player_id,
        amount=1,
        source_id="lethal-ruse:opening-test",
        source_kind=CommandPointSourceKind.OTHER,
    )

    decisions = DecisionController()
    window = phase_start_context(state).timing_window
    if opening != "missing":
        record_timing_window_boundary(decisions=decisions, window=window, completed=False)
    completion_payload: dict[str, JsonValue] = {
        "unit_instance_id": source.unit_instance_id,
        "active_player_id": source.owner_player_id,
        "movement_phase_action": "fall_back",
        "request_id": "lethal-ruse:test:fall-back-request",
        "result_id": "lethal-ruse:test:fall-back-result",
        "start_engaged_enemy_unit_instance_ids": [late_only.unit_instance_id],
    }
    completed = decisions.event_log.append("movement_activation_completed", completion_payload)

    def opening_authority(
        *,
        state: GameState,
        event_records: tuple[EventRecord, ...],
        decision_records: tuple[DecisionRecord, ...],
        event_index: int,
    ) -> tuple[physical_authority.PhysicalModelAuthority, ...]:
        assert not decision_records
        assert event_index == 0
        assert event_records[event_index].event_type == "timing_window_opened"
        assert event_records[event_index].payload == {
            "timing_window": window.to_payload(),
            "resolution_order": [],
        }
        assert event_records[-1] == completed
        opening_poses = {
            model_id: Pose.at(12, 31 + i * 2)
            for i, model_id in enumerate(late_only.own_model_ids())
        }
        if opening == "engaged":
            (opening_model_id,) = opening_only.own_model_ids()
            opening_poses[opening_model_id] = Pose.at(23, 28.2)
        assert state.battlefield_state is not None
        # Supply the geometry at the authenticated history boundary. The native
        # Fall Back test also exercises the real physical-history reader.
        return tuple(
            physical_authority.PhysicalModelAuthority(
                placement.model_instance_id,
                "battlefield",
                opening_poses.get(placement.model_instance_id, placement.pose),
                1,
            )
            for army in state.battlefield_state.placed_armies
            for unit in army.unit_placements
            for placement in unit.model_placements
        )

    monkeypatch.setattr(
        physical_authority, "physical_model_authority_before_event", opening_authority
    )
    candidates = move_reaction_candidates(
        UnitMoveCompletedContext(
            state=state,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            runtime_modifier_registry=RuntimeModifierRegistry.empty(),
            completed_phase=BattlePhase.MOVEMENT,
            trigger_event_id=completed.event_id,
            trigger_event_payload=completion_payload,
            triggering_unit_instance_id=source.unit_instance_id,
            triggering_player_id=source.owner_player_id,
            movement_action="fall_back",
            decisions=decisions,
        ),
        surge_hooks=MovementEndSurgeHookRegistry.empty(),
        stratagem_index=StratagemCatalogIndex.from_records(
            corsair_manifest.runtime_contribution().stratagem_records
        ),
        cost_modifiers=StratagemCostModifierRegistry.empty(),
    )
    if opening == "missing":
        assert not candidates
        return
    (candidate,) = candidates
    status = candidate.activate()
    assert isinstance(status, LifecycleStatus)
    request = status.decision_request
    assert request is not None
    (option,) = (row for row in request.options if row.option_id.startswith("use-stratagem:"))
    target_option = (
        f"use-stratagem:aeldari:corsair-coterie:lethal-ruse:target:{source.unit_instance_id}"
    )
    expected_option = (
        f"{target_option}:effect:engaged_enemy_unit:{opening_only.unit_instance_id}"
        if opening == "engaged"
        else target_option
    )
    assert option.option_id == expected_option
    assert late_only.unit_instance_id not in option.option_id


@pytest.mark.parametrize(
    ("attached", "has_command_point", "opening_engaged"),
    [
        pytest.param(False, True, True, id="standalone"),
        pytest.param(True, True, True, id="attached"),
        pytest.param(True, False, True, id="attached-without-command-point"),
        pytest.param(True, True, False, id="attached-charge-only"),
    ],
)
def test_lethal_ruse_native_damage_and_charge_permission_replay_after_restore(
    monkeypatch: pytest.MonkeyPatch,
    attached: bool,
    has_command_point: bool,
    opening_engaged: bool,
) -> None:
    definitions = component_detachment_definitions("corsair-coterie")
    leader = (selection(definitions, "000004194", "kharseth"),) if attached else ()
    attachments = (AttachmentDeclaration("kharseth", "retreat"),) if attached else ()
    battle = scene(
        definitions,
        (
            selection(definitions, "000002531", "retreat"),
            selection(definitions, "000002531", "spare"),
            *leader,
        ),
        (selection(definitions, "000002759", "opening-target"),),
        attachments=attachments,
        detachment_id_by_faction={"aeldari": "corsair-coterie"},
        seed="lethal-ruse-native",
    )
    bodyguards = battle.units["own:retreat"]
    source = rules_unit_view_by_id(state=battle.state, unit_instance_id=bodyguards.unit_instance_id)
    assert source.is_attached_rules_unit is attached
    target = battle.units["foe:opening-target"]
    locate(battle, bodyguards.unit_instance_id, grid(bodyguards, 12, 10))
    if attached:
        locate(battle, "own:kharseth", (Pose.at(10.5, 10),))
    locate(battle, "own:spare", grid(battle.units["own:spare"], 29, 28))
    locate(battle, target.unit_instance_id, (Pose.at(13, 13.9),))
    if has_command_point:
        battle.state.gain_command_points(
            player_id="owner",
            amount=1,
            source_id="lethal-ruse:test:cp",
            source_kind=CommandPointSourceKind.OTHER,
        )
    anchor(battle)
    if not opening_engaged:
        read_opening = physical_authority.physical_model_authority_before_event
        (enemy_model_id,) = target.own_model_ids()

        def late_engagement(
            *,
            state: GameState,
            event_records: tuple[EventRecord, ...],
            decision_records: tuple[DecisionRecord, ...],
            event_index: int,
        ) -> tuple[physical_authority.PhysicalModelAuthority, ...]:
            history = read_opening(
                state=state,
                event_records=event_records,
                decision_records=decision_records,
                event_index=event_index,
            )
            if event_records[event_index].event_type != "timing_window_opened":
                return history
            # Stage late-only engagement at the opening boundary while using
            # the native Fall Back and subsequent Stratagem decisions.
            return tuple(
                replace(row, pose=Pose.at(30, 18))
                if row.model_instance_id == enemy_model_id
                else row
                for row in history
            )

        monkeypatch.setattr(
            physical_authority, "physical_model_authority_before_event", late_engagement
        )

    session = battle.session
    pick = request(session.advance_until_decision_or_terminal(), "select_movement_unit")
    action = request(
        session.submit_option(
            request_id=pick.request_id,
            option_id=source.unit_instance_id,
            result_id="ruse-select",
        ),
        "select_movement_action",
    )
    grant = request(
        session.submit_option(
            request_id=action.request_id,
            option_id="fall_back:ordered_retreat",
            result_id="ruse-fall-back",
        ),
        "select_movement_action_grant",
    )
    (flitting,) = (option for option in grant.options if "flitting_shadows" in option.option_id)
    proposal = request(
        session.submit_option(
            request_id=grant.request_id,
            option_id=flitting.option_id if attached else "decline_movement_action_grant",
            result_id="ruse-select-flitting" if attached else "ruse-decline-grant",
        ),
        "submit_movement_proposal",
    )
    if attached:
        assert any(
            isinstance(effect.effect_payload, dict)
            and effect.effect_payload.get("maneuver") == "flitting_shadows"
            and effect.effect_payload.get("unit_instance_id") == source.unit_instance_id
            for effect in battle.state.persisting_effects_for_unit(source.unit_instance_id)
        )
        field = battle.state.battlefield_state
        assert field is not None
        witness = PathWitness.for_paths(
            leading_first_translation_paths(
                tuple(
                    (
                        placement.model_instance_id,
                        (
                            placement.pose,
                            Pose.at(placement.pose.position.x, placement.pose.position.y - 4),
                        ),
                    )
                    for component in source.components
                    for placement in field.unit_placement_by_id(
                        component.unit.unit_instance_id
                    ).model_placements
                ),
                dx=0,
                dy=-4,
            )
        )
    else:
        witness = straight_line_witness_for_unit(
            session.lifecycle, unit_instance_id=source.unit_instance_id, dy=-4.0
        )
    following_fall_back = request(
        submit_movement_proposal(
            session.lifecycle,
            request=proposal,
            result_id="ruse-proposal",
            unit_instance_id=source.unit_instance_id,
            movement_phase_action=MovementPhaseActionKind.FALL_BACK,
            movement_mode=MovementMode.FALL_BACK,
            fall_back_mode=FallBackModeKind.ORDERED_RETREAT,
            witness=witness,
        ),
    )
    if not has_command_point:
        if following_fall_back.decision_type == "select_triggered_movement":
            following_fall_back = request(
                session.submit_option(
                    request_id=following_fall_back.request_id,
                    option_id="decline_triggered_movement",
                    result_id="ruse-unfunded-decline-opportunity-seized",
                )
            )
        assert following_fall_back.decision_type == "select_movement_unit"
        assert any(
            row["unit_instance_id"] == source.unit_instance_id
            and row["movement_phase_action"] == "fall_back"
            for row in events(session, "movement_activation_completed")
        )
        assert not charge_after_fall_back_allowed_by_effects(
            state=battle.state, unit_instance_id=source.unit_instance_id
        )
        assert not events(session, "generic_stratagem_roll_pool_mortal_wounds_resolved")
        return
    window = following_fall_back
    assert window.decision_type == "use_stratagem"
    (choice,) = (row for row in window.options if "lethal-ruse" in row.option_id)
    option_prefix = (
        f"use-stratagem:aeldari:corsair-coterie:lethal-ruse:target:{source.unit_instance_id}"
    )
    damage_option = f"{option_prefix}:effect:engaged_enemy_unit:{target.unit_instance_id}"
    assert choice.option_id == (damage_option if opening_engaged else option_prefix)
    pending = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(pending)
    assert restored.lifecycle.pending_decision_request() == window
    assert restored.to_persistence_payload() == pending
    with pytest.raises(DecisionError, match="finite action space"):
        restored.submit_option(
            request_id=window.request_id,
            option_id=option_prefix if opening_engaged else damage_option,
            result_id="ruse-forged",
        )
    assert restored.to_persistence_payload() == pending
    state = restored.lifecycle.state
    assert state is not None
    assert not charge_after_fall_back_allowed_by_effects(
        state=state, unit_instance_id=source.unit_instance_id
    )
    following = request(
        restored.submit_option(
            request_id=window.request_id,
            option_id=choice.option_id,
            result_id="ruse-accept",
        )
    )
    if following.decision_type == "select_triggered_movement":
        following = request(
            restored.submit_option(
                request_id=following.request_id,
                option_id="decline_triggered_movement",
                result_id="ruse-decline-opportunity-seized",
            )
        )
    assert following.decision_type == "select_movement_unit"
    assert state.command_point_total("owner") == 0
    assert charge_after_fall_back_allowed_by_effects(
        state=state, unit_instance_id=source.unit_instance_id
    )
    assert any(
        effect.expiration == EffectExpiration.end_turn(battle_round=1, player_id="owner")
        for effect in state.persisting_effects_for_unit(source.unit_instance_id)
    )

    wound_rolls = [
        spec
        for row in events(restored, "dice_rolled")
        if isinstance(spec := row["spec"], dict)
        and spec["roll_type"] == "generic_rule_ir.lethal_ruse_mortal_wounds"
    ]
    assert len(wound_rolls) == (6 if opening_engaged else 0)
    if not opening_engaged:
        assert not events(restored, "generic_stratagem_roll_pool_mortal_wounds_resolved")
    else:
        (damage,) = events(restored, "generic_stratagem_roll_pool_mortal_wounds_resolved")
        assert damage["target_unit_instance_id"] == target.unit_instance_id
        rolls = damage["rolls"]
        assert isinstance(rolls, list)
        assert len(rolls) == 6
        values: list[int] = []
        for roll in rolls:
            assert isinstance(roll, dict)
            current = roll["current_total"]
            assert isinstance(current, int)
            assert 1 <= current <= 6
            values.append(current)
        wounds = sum(value >= 4 for value in values)
        assert damage["mortal_wounds"] == wounds
        assert wounds > 0
        (enemy_model,) = rules_unit_view_by_id(
            state=state, unit_instance_id=target.unit_instance_id
        ).own_models
        assert enemy_model.current_wounds == max(0, target.own_models[0].current_wounds - wounds)

    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="lethal-ruse:native")
    ).run()
    assert replay.reproduced_exactly, replay.to_payload()


def _pathstone_component_config(*, player_without_pathstone: str | None = None) -> GameConfig:
    base = anvanth_mirror_config()
    return replace(
        base,
        game_id="anvanth-pathstone-component",
        army_muster_requests=pathstone_component_muster_requests(
            base, player_without_pathstone=player_without_pathstone
        ),
    )


def test_webway_pathstone_applies_at_native_attached_reserve_declaration() -> None:
    session = LocalGameSession()
    session.start(_pathstone_component_config(player_without_pathstone="player-b"))
    examined = set[str]()
    for number in range(7):
        status = session.advance_until_decision_or_terminal()
        request = status.decision_request
        assert request is not None, status.to_payload()
        if (
            request.decision_type != SELECT_RESERVE_DECLARATION_DECISION_TYPE
            or request.actor_id in examined
        ):
            submit_pathstone_opening_decision(session, request, f"pathstone-setup:{number}")
            continue
        player = request.actor_id
        assert player is not None
        state = session.lifecycle.state
        assert state is not None
        army = state.army_definition_for_player(player)
        assert army is not None
        leader_id = f"anvanth-{player[-1]}:kharseth"
        unit = rules_unit_view_by_id(state=state, unit_instance_id=leader_id)
        assert unit.is_attached_rules_unit
        assert not unit_has_deep_strike(army.unit_by_id(leader_id))

        option_id = f"declare_deep_strike:{unit.unit_instance_id}"
        option_ids = {option.option_id for option in request.options}
        if player == "player-a":
            assert option_id in option_ids
            result = session.submit_option(
                request_id=request.request_id,
                option_id=option_id,
                result_id="pathstone-setup:declare",
            )
            assert result.status_kind not in {
                LifecycleStatusKind.INVALID,
                LifecycleStatusKind.UNSUPPORTED,
            }
            reserve = state.reserve_state_for_unit(unit.unit_instance_id)
            assert reserve is not None
            assert reserve.reserve_kind is ReserveKind.DEEP_STRIKE
            restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
            assert restored.lifecycle.state is not None
            assert restored.lifecycle.state.reserve_state_for_unit(unit.unit_instance_id) == reserve
        else:
            assert option_id not in option_ids
            with pytest.raises(DecisionError, match="finite action space"):
                session.submit_option(
                    request_id=request.request_id,
                    option_id=option_id,
                    result_id="pathstone-setup:ineligible",
                )
            assert state.reserve_state_for_unit(unit.unit_instance_id) is None
            submit_pathstone_opening_decision(session, request, f"pathstone-setup:{number}")

        examined.add(player)
        if examined == {"player-a", "player-b"}:
            return
    raise AssertionError("The native reserve choices were not reached for both players.")


@pytest.fixture(scope="module")
def pathstone_window() -> JsonValue:
    """Reach the ordinary opponent-turn window with the two native Corsair formations."""
    config = _pathstone_component_config()
    session = LocalGameSession()
    status = session.start(config)
    for number in range(24):
        status = session.advance_until_decision_or_terminal()
        request = status.decision_request
        assert request is not None, status.to_payload()
        if request.decision_type == SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE:
            assert all("webway-pathstone" in option.option_id for option in request.options)
            return session.to_persistence_payload()
        status = submit_pathstone_opening_decision(session, request, f"pathstone:opening:{number}")
        assert status.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
    raise AssertionError("The native turn-end window was not reached within the opening fixture.")


@pytest.mark.parametrize("accept", [True, False])
def test_webway_pathstone_accept_decline_and_exact_replay(
    pathstone_window: JsonValue, accept: bool
) -> None:
    session = LocalGameSession.from_persistence_payload(pathstone_window)
    initial = session.lifecycle.to_payload()
    request = session.lifecycle.pending_decision_request()
    assert request is not None
    assert request.actor_id is not None
    owner_view = session.view(viewer_player_id=request.actor_id)
    pending = owner_view["pending_decision"]
    assert pending is not None
    opponent_id = next(player for player in ("player-a", "player-b") if player != request.actor_id)
    assert "private_rng_seed" not in json.dumps(owner_view)
    assert "private_rng_seed" not in json.dumps(session.view(viewer_player_id=opponent_id))
    count = session.decision_record_count()
    with pytest.raises(GameLifecycleError, match="does not own the pending decision"):
        session.submit_viewer_option(
            viewer=ViewerContext.for_player(opponent_id),
            request_id=pending["request_id"],
            option_id=pending["options"][0]["option_id"],
            result_id="pathstone:wrong-actor",
        )
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id="webway-pathstone:wrong-target",
            result_id="pathstone:invalid-target",
        )
    assert session.decision_record_count() == count
    assert session.lifecycle.pending_decision_request() == request

    suffix = ":use" if accept else ":decline"
    (option,) = (row for row in request.options if row.option_id.endswith(suffix))
    assert isinstance(option.payload, dict)
    target_id = option.payload["target_unit_instance_id"]
    assert isinstance(target_id, str)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    assert target.is_attached_rules_unit
    assert state.reserve_state_for_unit(target.unit_instance_id) is None
    source_placement = RulesUnitPlacement.from_battlefield(
        view=target, battlefield_state=state.battlefield_state
    )
    status = session.submit_option(
        request_id=request.request_id, option_id=option.option_id, result_id="pathstone:choice"
    )
    assert status.status_kind not in {LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED}
    reserve = state.reserve_state_for_unit(target.unit_instance_id)
    assert (reserve is not None) is accept
    assert state.battlefield_state is not None
    assert all(
        state.battlefield_state.is_unit_placed(unit_id) is not accept
        for unit_id in target.component_unit_instance_ids
    )
    if accept:
        commit_pathstone_deep_strike(session, source_placement)
        reserve = state.reserve_state_for_unit(target.unit_instance_id)
        assert reserve is not None
        assert reserve.status is ReserveStatus.ARRIVED
        assert state.battlefield_state is not None
        assert all(
            state.battlefield_state.is_unit_placed(i) for i in target.component_unit_instance_ids
        )
        (arrival,) = events(session, "reinforcement_unit_arrived")
        assert arrival["unit_instance_id"] == target.unit_instance_id
        assert arrival["placement_kind"] == "deep_strike"
    artifact = ReplayArtifact.capture(
        artifact_id="pathstone:accepted" if accept else "pathstone:declined",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    replay = ReplayRunner.from_payload(artifact.to_payload()).run()
    assert replay.reproduced_decision_count == session.decision_record_count() - count
    assert replay.reproduced_exactly, replay.to_payload()
