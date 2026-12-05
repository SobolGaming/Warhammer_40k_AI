"""Source-backed controls for the Corsair Coterie and Path of the Outcast."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.aeldari.anvanth_v995 import (
    anvanth_mirror_config,
    october_muster_request,
    pinned_anvanth,
)
from tests.support.faction_batch01 import unit_placement
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.event_log import JsonValue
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
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.ranged_rule_effects import detection_range_bonus_inches_for_effects
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserve_declarations import SELECT_RESERVE_DECLARATION_DECISION_TYPE
from warhammer40k_core.engine.reserves import ReserveKind
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
    scoped_rule_ir_from_execution_payload,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.shooting_unit_selected_hooks import ShootingUnitSelectedContext
from warhammer40k_core.engine.stealth import rules_unit_stealth_sources
from warhammer40k_core.engine.sticky_objective_control import PhaseEndObjectiveControlContext
from warhammer40k_core.engine.stratagems import (
    DESTROYED_ENEMY_UNIT_CONTEXT_KEY,
    DESTROYED_TARGET_UNIT_CONTEXT_KEY,
    HIT_TARGET_UNIT_CONTEXT_KEY,
    JUST_SHOT_UNIT_CONTEXT_KEY,
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    StratagemEligibilityContext,
    stratagem_use_options,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import (
    SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_corsair_coterie_ir_support_2026_27 as corsair_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_aeldari_path_of_the_outcast_ir_support_2026_27 as outcast_ir,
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


def _checkpoint(*, phase: BattlePhase) -> GameState:
    """Stage real mustered units for isolated rule queries."""
    config = anvanth_mirror_config()
    state = GameState.from_config(config)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    assert config.mission_setup is not None
    # The selected component query only needs one attached defender and one shooter.
    owner, enemy = armies
    shrouds = owner.unit_by_id("anvanth-a:shroud-runners-1")
    voidreavers = enemy.unit_by_id("anvanth-b:corsair-voidreavers-1")
    kharseth = enemy.unit_by_id("anvanth-b:kharseth")
    state.record_battlefield_state(
        BattlefieldRuntimeState(
            "aeldari-detachment-checkpoint",
            config.mission_setup.battlefield_width_inches,
            config.mission_setup.battlefield_depth_inches,
            placed_armies=(
                PlacedArmy(
                    owner.army_id,
                    owner.player_id,
                    (
                        unit_placement(
                            owner.army_id,
                            owner.player_id,
                            shrouds,
                            tuple(Pose.at(12, 31 + i * 2) for i in range(3)),
                        ),
                    ),
                ),
                PlacedArmy(
                    enemy.army_id,
                    enemy.player_id,
                    (
                        unit_placement(
                            enemy.army_id,
                            enemy.player_id,
                            voidreavers,
                            tuple(Pose.at(23 + i % 3 * 1.5, 30 + i // 3 * 1.5) for i in range(5)),
                        ),
                        unit_placement(
                            enemy.army_id, enemy.player_id, kharseth, (Pose.at(23, 33),)
                        ),
                    ),
                ),
            ),
            terrain_features=config.mission_setup.terrain_features,
        )
    )
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    state.battle_round = 1
    state.active_player_id = "player-a"
    return state


def test_far_reaching_doom_grants_and_expires_on_canonical_rules_unit() -> None:
    state = _checkpoint(phase=BattlePhase.SHOOTING)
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
    state = _checkpoint(phase=BattlePhase.COMMAND)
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
    state = _checkpoint(phase=BattlePhase.COMMAND)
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
    ("owner_recorded", "in_range", "was_selected", "eligible"),
    [
        (False, True, True, False),
        (True, False, True, False),
        (True, True, False, False),
        (True, True, True, True),
    ],
)
def test_cloak_and_shadow_uses_recorded_owner_and_live_range(
    owner_recorded: bool, in_range: bool, was_selected: bool, eligible: bool
) -> None:
    state = _checkpoint(phase=BattlePhase.COMMAND)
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
    assert bool(options) is eligible


def test_cloak_and_shadow_uses_core_stealth_for_every_model_in_attached_unit() -> None:
    state = _checkpoint(phase=BattlePhase.SHOOTING)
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


@pytest.mark.parametrize(
    ("trigger_kind", "casualty"),
    [
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, "attached"),
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, "standalone"),
        (TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT, None),
        (TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET, "attached"),
    ],
)
def test_vengeful_sorrow_only_offers_the_formation_that_lost_a_model(
    trigger_kind: TimingTriggerKind, casualty: str | None
) -> None:
    state = _checkpoint(phase=BattlePhase.SHOOTING)
    defender = state.army_definition_for_player("player-b")
    assert defender is not None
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
    if trigger_kind is TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT and casualty_id is not None:
        assert offered_units == {casualty_id}
    else:
        assert not offered_units


@pytest.mark.parametrize("destroyed_unit", [True, False])
def test_into_the_breach_accepts_the_attached_shooter_after_destroying_an_enemy_unit(
    destroyed_unit: bool,
) -> None:
    state = _checkpoint(phase=BattlePhase.SHOOTING)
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
        if destroyed_unit
        else ()
    )
    assert tuple(option.option_id for option in options) == expected


def _pathstone_component_config(*, player_without_pathstone: str | None = None) -> GameConfig:
    base = anvanth_mirror_config()
    _, roster = pinned_anvanth(court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog)
    selection_ids = {"autarch-wayleaper", "corsair-voidreavers-1", "kharseth"}
    units = tuple(row for row in roster.units if row.selection.unit_selection_id in selection_ids)
    roster = replace(
        roster,
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        detachment_selection=replace(
            roster.detachment_selection, enhancement_ids=("webway-pathstone",)
        ),
        attachment_declarations=tuple(
            row
            for row in roster.attachment_declarations
            if row.source_unit_selection_id == "kharseth"
        ),
        enhancement_assignments=tuple(
            row
            for row in roster.enhancement_assignments
            if row.enhancement_id == "webway-pathstone"
        ),
    )
    roster_by_player = dict.fromkeys(base.player_ids, roster)
    if player_without_pathstone is not None:
        (pathstone,) = roster.enhancement_assignments
        (enhancement,) = (
            row
            for row in base.army_catalog.enhancements
            if row.enhancement_id == "webway-pathstone"
        )
        assert enhancement.points is not None
        roster_by_player[player_without_pathstone] = replace(
            roster,
            units=tuple(
                replace(row, declared_points=row.declared_points - enhancement.points)
                if row.selection.unit_selection_id == pathstone.target_unit_selection_id
                else row
                for row in units
            ),
            declared_total_points=roster.declared_total_points - enhancement.points,
            detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
            enhancement_assignments=(),
        )
    return replace(
        base,
        game_id="anvanth-pathstone-component",
        army_muster_requests=tuple(
            october_muster_request(
                base.army_catalog,
                roster_by_player[player],
                army_id=f"anvanth-{player[-1]}",
                player_id=player,
            )
            for player in base.player_ids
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
            _submit_pathstone_opening_decision(session, request, f"pathstone-setup:{number}")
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
            _submit_pathstone_opening_decision(session, request, f"pathstone-setup:{number}")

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
        status = _submit_pathstone_opening_decision(session, request, f"pathstone:opening:{number}")
        assert status.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }
    raise AssertionError("The native turn-end window was not reached within the opening fixture.")


def _submit_pathstone_opening_decision(
    session: LocalGameSession, request: DecisionRequest, result_id: str
) -> LifecycleStatus:
    if request.decision_type == "submit_stratagem_target_proposal":
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            payload={"submission_kind": "decline_stratagem_window"},
            result_id=result_id,
        )
    if request.decision_type == "submit_deployment_placement":
        deployment = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
        attached = len(deployment.component_unit_instance_ids) > 1

        def pose(index: int, player_id: str, _model_id: str) -> Pose:
            x = 16 + (index % 3 - 1) * 1.6 if attached else 4
            y = 55 + index // 3 * 1.6
            return (
                Pose.at(x, y)
                if player_id == "player-a"
                else Pose.at(44 - x, 60 - y, facing_degrees=180)
            )

        return session.submit_parameterized_payload(
            request_id=request.request_id,
            payload=deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=pose
            ),
            result_id=result_id,
        )
    choice_by_request = {
        "select_secondary_missions": "fixed:assassination:bring_it_down",
        "select_reserve_declaration": "complete_reserve_declarations",
        "select_prebattle_action": "complete_prebattle_actions",
        "select_movement_action": "remain_stationary",
        "select_shooting_unit": "complete_shooting_phase",
        "select_charging_unit": "complete_charge_phase",
        "use_stratagem": "decline_stratagem_window",
    }
    if request.decision_type in {"select_deployment_unit", "select_movement_unit"}:
        option_id = request.options[0].option_id
    else:
        option_id = choice_by_request[request.decision_type]
    assert option_id in {option.option_id for option in request.options}
    return session.submit_option(
        request_id=request.request_id, option_id=option_id, result_id=result_id
    )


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
    artifact = ReplayArtifact.capture(
        artifact_id="pathstone:accepted" if accept else "pathstone:declined",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    replay = ReplayRunner.from_payload(artifact.to_payload()).run()
    assert replay.reproduced_decision_count == 1
    assert replay.reproduced_exactly, replay.to_payload()
