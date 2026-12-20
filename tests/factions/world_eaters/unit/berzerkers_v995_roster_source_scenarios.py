"""Shared native berzerkers v995 roster source detachment scenarios."""

from dataclasses import replace
from functools import partial
from typing import Literal, cast

import pytest
from tests.support.section18_fixtures import section18_definitions as section18_definitions

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.engine.battlefield_state import (
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
    world_eaters_faction_pack_2026_09,
)


def place_rule_test_unit(
    state: GameState, *, unit_id: str, positions: tuple[tuple[float, float], ...]
) -> None:
    board = state.battlefield_state
    assert board is not None
    owner = next(
        army
        for army in state.army_definitions
        if any(unit.unit_instance_id == unit_id for unit in army.units)
    )
    unit = owner.unit_by_id(unit_id)
    placements = tuple(
        ModelPlacement(
            owner.army_id, owner.player_id, unit_id, model.model_instance_id, Pose.at(*position)
        )
        for model, position in zip(unit.own_models, positions, strict=True)
    )
    placement = UnitPlacement(owner.army_id, owner.player_id, unit_id, placements)
    if any(
        existing.unit_instance_id == unit_id
        for placed in board.placed_armies
        for existing in placed.unit_placements
    ):
        state.replace_battlefield_state(board.with_unit_placement(placement))
    else:
        state.replace_battlefield_state(board.with_added_unit_placement(placement))


def _cavalcade_vs_berzerkers_retreat_session(
    development_session: LocalGameSession,
) -> LocalGameSession:
    from tests.support.cavalcade_v995 import ROOT

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_cavalcade_2026_11,
    )

    world_eaters = development_session.lifecycle.config
    package = chaos_daemons_cavalcade_2026_11.catalog_package()
    daemons = package.army_catalog
    world_catalog = world_eaters.army_catalog
    assert world_catalog is not None
    assert world_eaters.model_geometries is not None
    catalog = replace(
        world_catalog,
        datasheets=(*world_catalog.datasheets, *daemons.datasheets),
        wargear=(*world_catalog.wargear, *daemons.wargear),
        factions=(*world_catalog.factions, *daemons.factions),
        army_rules=(*world_catalog.army_rules, *daemons.army_rules),
        detachments=(*world_catalog.detachments, *daemons.detachments),
        enhancements=(*world_catalog.enhancements, *daemons.enhancements),
        stratagems=(*world_catalog.stratagems, *daemons.stratagems),
        source_ids=tuple(dict.fromkeys((*world_catalog.source_ids, *daemons.source_ids))),
        model_keyword_assignments=(
            *world_catalog.model_keyword_assignments,
            *daemons.model_keyword_assignments,
        ),
    )
    daemon_list = load_player_army_list(
        ROOT / "data/army_lists/cavalcade-shadow-bloodthirster.json"
    )
    daemon_request = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=daemon_list,
        points_source_package=mfm_2026_10.source_package(),
        army_id="cavalcade-a",
        player_id="player-a",
    )
    session = LocalGameSession()
    session.start(
        replace(
            world_eaters,
            army_catalog=catalog,
            army_muster_requests=(daemon_request, world_eaters.army_muster_requests[1]),
            model_geometries=(*world_eaters.model_geometries, *package.model_geometries),
        )
    )
    assert session.advance_until_decision_or_terminal().status_kind is (
        LifecycleStatusKind.WAITING_FOR_DECISION
    )
    return session


def exercise_punish_the_craven_native_fall_back(
    development_session: LocalGameSession,
    variant: str,
    enemy_name: str,
    shocked: bool,
    expected_mortals: int | None,
) -> None:
    from tests.setup_completion_helpers import (
        ensure_army_mustered_events_for_fixture,
        record_completed_command_occurrences_for_fixture,
    )
    from tests.support.private_randomness import fixture_private_rng_seed
    from tests.support.section09_fixtures import events, propose

    from warhammer40k_core.core.datasheet import (
        CatalogAbilitySourceKind,
        CatalogAbilitySupport,
        CatalogJsonObject,
        DatasheetAbilityDescriptor,
    )
    from warhammer40k_core.engine.battle_shock import (
        BattleShockResult,
        BattleShockResultPayload,
        BattleShockTestReason,
    )
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldPlacementKind,
        BattlefieldTransitionBatch,
        ModelPlacementRecord,
    )
    from warhammer40k_core.engine.catalog_fight_start_battle_shock import (
        TARGETS_EVENT,
    )
    from warhammer40k_core.engine.catalog_fight_start_battle_shock import (
        bindings as fight_start_battle_shock_bindings,
    )
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplication,
        MortalWoundApplicationPayload,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.fight_phase_start_hooks import (
        FightPhaseStartHookRegistry,
        request_fight_phase_start_rule_if_available,
    )
    from warhammer40k_core.engine.forced_desperate_escape_history_authority import (
        validate_paid_escape_proposal_history,
    )
    from warhammer40k_core.engine.game_state import SecondaryMissionChoice, SecondaryMissionMode
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        is_mortal_wound_resolution_request,
    )
    from warhammer40k_core.engine.movement_proposals import (
        MOVEMENT_PROPOSAL_DECISION_TYPE,
        MovementProposalPayload,
        MovementProposalRequest,
    )
    from warhammer40k_core.engine.phase import LifecycleStatus
    from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
    from warhammer40k_core.engine.phases.movement import (
        DesperateEscapeRoll,
        DesperateEscapeRollPayload,
        FellBackUnitState,
    )
    from warhammer40k_core.engine.phases.movement_handler import MovementPhaseHandler
    from warhammer40k_core.engine.physical_engagement import (
        current_physically_engaged_enemy_rules_unit_ids,
    )
    from warhammer40k_core.engine.rule_trigger_runtime import advance_rule_triggers
    from warhammer40k_core.engine.rule_trigger_state import RuleTriggerKind, rule_trigger_history
    from warhammer40k_core.engine.stratagems import (
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        FALL_BACK_UNIT_CONTEXT_KEY,
        STRATAGEM_DECISION_TYPE,
        stratagem_window_context_from_request,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind
    from warhammer40k_core.geometry.pathing import PathWitness
    from warhammer40k_core.rules.fight_start_battle_shock_parser import (
        compile_fight_start_engaged_enemy_battle_shock,
    )
    from warhammer40k_core.rules.rule_ir import RuleIR

    attached_enemy = enemy_name == "exalted-eightbound-1"
    kickoff = (
        _cavalcade_vs_berzerkers_retreat_session(development_session)
        if variant == "cavalcade"
        else development_session.fork()
    )
    config = kickoff.lifecycle.config
    if shocked:
        catalog = config.army_catalog
        assert catalog is not None
        # This catalog grant exists only to establish the shocked premise. An automatic
        # Fight-start test keeps the complete rules unit available for Desperate Escape.
        source_id = "fixture:punish-the-craven:prior-battle-shock"
        text = (
            "At the start of the Fight phase, each enemy unit within Engagement Range "
            "of one or more units from your army with this ability must take a Battle-shock test."
        )
        clauses = compile_fight_start_engaged_enemy_battle_shock(
            source_id=source_id, normalized_text=text
        )
        assert clauses is not None
        rule = RuleIR(
            rule_id=f"{source_id}:rule-ir",
            source_id=source_id,
            normalized_text=text,
            parser_version="fixture:punish-the-craven",
            clauses=clauses,
        )
        ability = DatasheetAbilityDescriptor(
            ability_id="test-craven-prior-battle-shock",
            name="Prior Battle-shock fixture",
            source_id=source_id,
            support=CatalogAbilitySupport.GENERIC_RULE_IR,
            source_kind=CatalogAbilitySourceKind.DATASHEET,
            effect_description=text,
            rule_ir_payload=cast(CatalogJsonObject, rule.to_payload()),
        )
        invocatus = catalog.datasheet_by_id("000002623")
        fixture_sheet = replace(invocatus, abilities=(*invocatus.abilities, ability))
        catalog = replace(
            catalog,
            datasheets=tuple(
                fixture_sheet if sheet.datasheet_id == invocatus.datasheet_id else sheet
                for sheet in catalog.datasheets
            ),
        )
        config = replace(config, army_catalog=catalog)
        kickoff = LocalGameSession()
        kickoff.start(config)
        assert kickoff.advance_until_decision_or_terminal().status_kind is (
            LifecycleStatusKind.WAITING_FOR_DECISION
        )
    state = kickoff.lifecycle.state
    assert state is not None
    seed: int | None = {"chaos-rhino": 5, "angron": 3}.get(enemy_name)
    if shocked:
        seed = {"chaos-rhino": 3802, "angron": 2845, "goremongers": 18}.get(enemy_name)
    if attached_enemy:
        seed = 454
        if shocked:
            seed = 93583 if expected_mortals is None else 996933
        elif variant == "paid":
            seed = 2452
    if seed is not None:
        state.private_rng_seed = fixture_private_rng_seed(f"craven-heavy:{seed}")
        config = replace(config, private_rng_seed=state.private_rng_seed)
    from tests.formation_setup_helpers import through_formations

    prefix = through_formations(config) if variant == "cavalcade" else None
    if prefix is not None:
        state = prefix.state
        assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    assert state.mission_setup is not None
    mission = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:punish-the-craven-deployment",
        terrain_layout_id="constructed:punish-the-craven-terrain",
    )
    config = replace(config, mission_setup=mission)
    state.mission_setup = mission
    assert state.battlefield_state is not None
    state.replace_battlefield_state(replace(state.battlefield_state, terrain_features=()))
    if variant == "no_detachment":
        army = state.army_definitions[0]
        assert army.player_id == "player-a"
        detachment = replace(army.detachment_selection, detachment_ids=("berzerker-warband",))
        state.army_definitions[0] = replace(army, detachment_selection=detachment)
        config = replace(
            config,
            army_muster_requests=tuple(
                replace(request, detachment_selection=detachment)
                if request.player_id == army.player_id
                else request
                for request in config.army_muster_requests
            ),
        )
    from warhammer40k_core.engine.decision_controller import DecisionController

    lifecycle = GameLifecycle(
        state=state,
        decision_controller=prefix.decision_controller
        if prefix is not None
        else DecisionController(),
        _config=config,
        _movement_phase_handler=MovementPhaseHandler(
            ruleset_descriptor=config.ruleset_descriptor, army_catalog=config.army_catalog
        ),
    )
    lifecycle._refresh_runtime_content_bundle_if_armies_mustered()  # pyright: ignore[reportPrivateUsage]
    session = LocalGameSession(lifecycle)
    ensure_army_mustered_events_for_fixture(state, decisions=lifecycle.decision_controller)
    if variant != "no_cp":
        gained = state.gain_command_points(
            player_id="player-a",
            amount=1,
            source_id="craven-fixture-cp",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
        lifecycle.decision_controller.event_log.append("command_points_gained", gained.to_payload())
    leader_id = "berzerkers-a:lord-invocatus"
    guard_id = "berzerkers-a:khorne-berzerkers-2"
    formation_id = f"attached-unit:{guard_id}"
    enemy_component_id = f"berzerkers-b:{enemy_name}"
    enemy_id = f"attached-unit:{enemy_component_id}" if attached_enemy else enemy_component_id
    enemy_component_ids = {enemy_component_id}
    enemy_leader_id = "berzerkers-b:slaughterbound"
    enemy_army = state.army_definition_for_player("player-b")
    assert enemy_army is not None
    enemy = enemy_army.unit_by_id(enemy_component_id)
    enemy_positions = tuple(
        (21.0 + 1.5 * (i % 4), 16.0 - 1.5 * (i // 4)) for i, _ in enumerate(enemy.own_models)
    )
    if attached_enemy:
        enemy_positions = ((21.0, 16.0), (22.8, 16.0), (24.6, 16.0))
        enemy_component_ids.add(enemy_leader_id)
        place_rule_test_unit(state, unit_id=enemy_leader_id, positions=((22.8, 14.0),))
    place_rule_test_unit(state, unit_id=enemy_component_id, positions=enemy_positions)
    bloodcrushers_id = "cavalcade-a:bloodcrushers-1"
    if variant == "cavalcade":
        place_rule_test_unit(
            state,
            unit_id=bloodcrushers_id,
            positions=tuple((19.5 + 3.5 * (i % 3), 19.6 + 3.5 * (i // 3)) for i in range(6)),
        )
        friendly_ids = {bloodcrushers_id}
    else:
        # Engagement is with a bodyguard model. The attached Epic Hero supplies CHARACTER.
        front_y = 18.8 if enemy_name == "goremongers" or attached_enemy else 19.3
        formation_x = 4.0 if variant in ("no_character", "no_engaged_character") else 17.6
        place_rule_test_unit(
            state, unit_id=leader_id, positions=((formation_x + 3.4, front_y + 4.4),)
        )
        place_rule_test_unit(
            state,
            unit_id=guard_id,
            positions=tuple(
                (formation_x + 1.7 * (i % 5), front_y + 1.7 * (i // 5)) for i in range(10)
            ),
        )
        jakhals_id = "berzerkers-a:jakhals"
        jakhals_x = 18.0 if variant == "no_character" else 28.0
        place_rule_test_unit(
            state,
            unit_id=jakhals_id,
            positions=tuple((jakhals_x + 1.5 * (i % 5), 19.1 + 1.5 * (i // 5)) for i in range(10)),
        )
        friendly_ids = {leader_id, guard_id, jakhals_id}
    # Translate the coherent mirror Fight formations away from the Fall Back lane.
    spectator_positions: dict[str, tuple[tuple[float, float], ...]] = {}
    if variant != "cavalcade":
        spectator_positions.update(
            {
                "berzerkers-a:slaughterbound": ((5.0, 29.0),),
                "berzerkers-a:exalted-eightbound-1": ((7.0, 29.0), (8.8, 29.0), (8.8, 30.8)),
            }
        )
    if not attached_enemy:
        spectator_positions.update(
            {
                "berzerkers-b:slaughterbound": ((15.0, 29.0),),
                "berzerkers-b:exalted-eightbound-1": ((17.0, 29.0), (18.8, 29.0), (18.8, 30.8)),
            }
        )
    spectator_positions.update(
        {
            "berzerkers-b:lord-invocatus": ((23.0, 29.0),),
            "berzerkers-b:khorne-berzerkers-2": tuple(
                (32.0 - 1.6 * (i // 2), 29.0 + 1.6 * (i % 2)) for i in range(10)
            ),
        }
    )
    for unit_id, positions in spectator_positions.items():
        place_rule_test_unit(state, unit_id=unit_id, positions=positions)

    already_placed = friendly_ids | enemy_component_ids | spectator_positions.keys()
    embarked_model_ids = set(state.embarked_model_ids())
    other_units = (
        unit
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id not in already_placed
        and not embarked_model_ids.intersection(unit.own_model_ids())
    )
    for slot, unit in enumerate(other_units):
        x, y = 8.0 + 8.2 * (slot % 5), 36.0 + 7.0 * (slot // 5)
        place_rule_test_unit(
            state,
            unit_id=unit.unit_instance_id,
            positions=tuple(
                (x - 1.6 * (i // 2), y + 1.6 * (i % 2)) for i, _ in enumerate(unit.own_models)
            ),
        )
    # Supply the physical history normally recorded when deployment is accepted.
    # Starting cargo stays embarked, so only models on the board are recorded.
    board = state.battlefield_state
    assert board is not None
    placements = sorted(
        (
            ModelPlacementRecord(
                model.model_instance_id,
                BattlefieldPlacementKind.DEPLOYMENT,
                model.pose,
                "setup",
                "deploy_armies",
            )
            for army in board.placed_armies
            for unit in army.unit_placements
            for model in unit.model_placements
        ),
        key=lambda record: record.model_instance_id,
    )
    transition = BattlefieldTransitionBatch(placements=tuple(placements))
    lifecycle.decision_controller.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placement_kind": BattlefieldPlacementKind.DEPLOYMENT.value,
            "placed_model_count": len(placements),
            "transition_batch": transition.to_payload(),
        },
    )
    if shocked:
        state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
        state.active_player_id = "player-a"
        decisions = lifecycle.decision_controller
        for player_id in state.player_ids:
            state.record_secondary_mission_choice(
                SecondaryMissionChoice(
                    player_id=player_id,
                    mode=SecondaryMissionMode.FIXED,
                    fixed_mission_ids=("assassination", "bring_it_down"),
                )
            )
        # Build A's native Command history before the Fight-start test.
        record_completed_command_occurrences_for_fixture(state, decisions=decisions, config=config)
        fight_phase = state.current_battle_phase
        assert fight_phase is BattlePhase.FIGHT
        bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
        registry = FightPhaseStartHookRegistry(
            fight_start_battle_shock_bindings(bundle.ability_indexes_by_player_id)
        )
        fight_start = partial(
            request_fight_phase_start_rule_if_available,
            registry=registry,
            state=state,
            decisions=decisions,
            ruleset_descriptor=config.ruleset_descriptor,
            army_catalog=config.army_catalog,
            runtime_modifier_registry=bundle.runtime_modifier_registry,
            battle_shock_hooks=bundle.battle_shock_hook_registry,
        )
        fight_status = fight_start()
        expected = LifecycleStatus.advanced(
            stage=GameLifecycleStage.BATTLE,
            payload={
                "phase_body_status": "deferred_rules_ready",
                "conflict_id": phase_start_context(state).conflict_id,
            },
        )
        assert fight_status == expected, (
            fight_status,
            tuple(request.to_payload() for request in decisions.queue.pending_requests),
            events(session, TARGETS_EVENT),
        )
        (outcome_trigger,) = rule_trigger_history(decisions).ready()
        assert outcome_trigger.kind is RuleTriggerKind.BATTLE_SHOCK_OUTCOME, outcome_trigger
        shooting_handler = lifecycle._shooting_phase_handler  # pyright: ignore[reportPrivateUsage]
        drain_rule_triggers = partial(
            advance_rule_triggers,
            state=state,
            decisions=decisions,
            runtime_bundle_provider=lambda: bundle,
            shooting_handler_provider=lambda: shooting_handler,
        )
        # The native lifecycle drains the child outcome before re-entering Fight start.
        trigger_status = drain_rule_triggers()
        assert trigger_status is None, (
            trigger_status,
            tuple(request.to_payload() for request in decisions.queue.pending_requests),
        )
        assert outcome_trigger.trigger_id in rule_trigger_history(decisions).completed
        fight_status = fight_start()
        assert fight_status is None, (
            fight_status,
            tuple(request.to_payload() for request in decisions.queue.pending_requests),
        )
        assert not decisions.queue.pending_requests
        target_batches = events(session, TARGETS_EVENT)
        assert [(batch["source_player_id"], batch["targets"]) for batch in target_batches] == [
            ("player-a", [enemy_id])
        ], target_batches
        assert state.battle_shocked_unit_ids == [enemy_id], events(
            session, "battle_shock_test_resolved"
        )
        state.active_player_id = "player-b"
        state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.COMMAND)
        # The required retest leaves its outcome ready before Command can end.
        command_status = lifecycle._advance_once()  # pyright: ignore[reportPrivateUsage]
        assert command_status == LifecycleStatus.advanced(
            stage=GameLifecycleStage.BATTLE,
            payload={"phase_body_status": "deferred_rules_ready"},
        ), (
            command_status,
            tuple(request.to_payload() for request in decisions.queue.pending_requests),
            events(session, "battle_shock_test_resolved"),
        )
        command_phase = state.current_battle_phase
        assert command_phase is BattlePhase.COMMAND
        (command_outcome,) = rule_trigger_history(decisions).ready()
        assert command_outcome.kind is RuleTriggerKind.BATTLE_SHOCK_OUTCOME, command_outcome
        trigger_status = drain_rule_triggers()
        assert trigger_status is None, (
            trigger_status,
            tuple(request.to_payload() for request in decisions.queue.pending_requests),
        )
        assert command_outcome.trigger_id in rule_trigger_history(decisions).completed
        boundary_status = lifecycle._advance_once()  # pyright: ignore[reportPrivateUsage]
        assert boundary_status == LifecycleStatus.advanced(
            stage=GameLifecycleStage.BATTLE,
            payload={
                "completed_phase": "command",
                "phase_body_status": "command_phase_complete",
                "battle_round": state.battle_round,
                "active_player_id": "player-b",
                "current_phase": "movement",
            },
        ), (
            boundary_status,
            tuple(request.to_payload() for request in decisions.queue.pending_requests),
            events(session, "battle_shock_test_resolved"),
        )
        assert state.current_battle_phase is BattlePhase.MOVEMENT
        assert not decisions.queue.pending_requests
        fight_event, command_event = events(session, "battle_shock_test_resolved")
        assert (fight_event["phase"], command_event["phase"]) == ("fight", "command")
        fight_test, command_test = (
            BattleShockResult.from_payload(
                cast(BattleShockResultPayload, payload["battle_shock_result"])
            )
            for payload in (fight_event, command_event)
        )
        assert fight_test.request.reason is BattleShockTestReason.FORCED_BY_ARMY_RULE
        assert command_test.request.reason is BattleShockTestReason.COMMAND_PHASE_REQUIRED
        for result in (fight_test, command_test):
            assert result.request.unit_instance_id == enemy_id
            assert not result.passed, result
            assert len(result.roll_state.original_result.values) == 2
            assert result.roll_state.original_result.source == "rng"
            assert not result.roll_state.rerolls
            assert result.roll_state.result_override is None
        assert state.battle_shocked_unit_ids == [enemy_id]
        (shock_state,) = state.battle_shocked_unit_states
        assert shock_state.unit_instance_id == enemy_id
        assert shock_state.source_result_id == fight_test.result_id
    prior_battle_shock_requests = tuple(events(session, "battle_shock_test_requested"))
    lifecycle._movement_phase_handler.begin_phase(  # pyright: ignore[reportPrivateUsage]
        state=state, decisions=lifecycle.decision_controller
    )
    status = session.advance_until_decision_or_terminal()
    request = status.decision_request
    assert request is not None
    assert request.actor_id == "player-b"
    if prefix is not None:
        from tests.order130_helpers import session_from_casualty_checkpoint

        session = session_from_casualty_checkpoint(lifecycle)
    # Validate the captured initial lifecycle through production replay ingress.
    session.replay_artifact(artifact_id="punish-the-craven-preflight")
    status = session.submit_option(
        request_id=request.request_id, option_id=enemy_id, result_id="craven-select"
    )
    request = status.decision_request
    assert request is not None
    if variant == "no_engaged_character":
        assert all(not choice.option_id.startswith("fall_back") for choice in request.options)
        return
    status = session.submit_option(
        request_id=request.request_id,
        option_id=f"fall_back:{'desperate_escape' if shocked else 'ordered_retreat'}",
        result_id="craven-fall-back",
    )
    request = status.decision_request
    assert request is not None, status
    cp_before = state.command_point_total("player-a")
    if variant == "cavalcade":
        if attached_enemy:
            assert request.decision_type == STRATAGEM_DECISION_TYPE
            assert request.actor_id == "player-a"
            window = stratagem_window_context_from_request(request)
            assert window.phase is BattlePhase.MOVEMENT
            assert window.active_player_id == "player-b"
            assert (
                window.trigger_kind is TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_SELECTED_TO_FALL_BACK
            )
            assert isinstance(window.trigger_payload, dict)
            assert window.trigger_payload[FALL_BACK_UNIT_CONTEXT_KEY] == enemy_id
            assert bloodcrushers_id in current_physically_engaged_enemy_rules_unit_ids(
                state=state, unit_instance_id=enemy_id
            )
            assert {choice.option_id for choice in request.options} == {
                "use-stratagem:chaos-daemons:cavalcade-of-chaos:inescapable-manifestations"
                f":target:{bloodcrushers_id}",
                DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            }
            status = session.submit_option(
                request_id=request.request_id,
                option_id=DECLINE_STRATAGEM_WINDOW_OPTION_ID,
                result_id="craven-decline-inescapable-manifestations",
            )
            proposal = status.decision_request
            assert proposal is not None, status
            assert proposal.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
            assert proposal.actor_id == "player-b"
            movement = MovementProposalRequest.from_decision_request_payload(proposal.payload)
            assert movement.unit_instance_id == enemy_id
            assert movement.movement_phase_action == "fall_back"
            assert movement.context is not None
            assert movement.context["fall_back_mode"] == "ordered_retreat"
            assert state.command_point_total("player-a") == cp_before == 1
            assert not state.stratagem_use_records
        else:
            assert request.decision_type == STRATAGEM_DECISION_TYPE
            assert request.actor_id == "player-a"
            assert {choice.option_id for choice in request.options} == {
                "use-stratagem:chaos-daemons:cavalcade-of-chaos:inescapable-manifestations"
                f":target:{bloodcrushers_id}",
                DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            }
        return
    source = world_eaters_faction_pack_2026_09
    if variant in ("paid", "decline"):
        assert request.decision_type == STRATAGEM_DECISION_TYPE
        assert request.actor_id == "player-a"
        option = f"use-stratagem:{source.PUNISH_THE_CRAVEN_STRATAGEM_ID}:target:{formation_id}"
        assert {choice.option_id for choice in request.options} == {
            option,
            DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        }
        count = session.decision_record_count()
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id,
                option_id=f"use-stratagem:{source.PUNISH_THE_CRAVEN_STRATAGEM_ID}:target:{enemy_id}",
                result_id="craven-illegal-target",
            )
        assert session.decision_record_count() == count
        assert state.command_point_total("player-a") == cp_before
        assert lifecycle.pending_decision_request() == request
        status = session.submit_option(
            request_id=request.request_id,
            option_id=option if variant == "paid" else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            result_id="craven-choice",
        )
        request = status.decision_request
        assert request is not None, status
    assert request.decision_type != STRATAGEM_DECISION_TYPE
    assert request.actor_id == "player-b"
    movement = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert movement.movement_phase_action == "fall_back"
    assert movement.unit_instance_id == enemy_id
    context = movement.context
    assert context is not None
    assert state.command_point_total("player-a") == cp_before - (variant == "paid")
    if variant != "paid":
        assert context["fall_back_mode"] == "ordered_retreat"
        assert "forced_desperate_escape_sources" not in context
        if variant == "no_character":
            assert cp_before == 1
            assert not state.stratagem_use_records
        if variant == "decline":
            saved = session.to_persistence_payload()
            restored = LocalGameSession.from_persistence_payload(saved)
            assert restored.to_persistence_payload() == saved
        return

    assert context["fall_back_mode"] == "desperate_escape"
    assert context["forced_desperate_escape_source_rule_ids"] == [
        source.PUNISH_THE_CRAVEN_SOURCE_ID
    ]
    (use,) = state.stratagem_use_records
    assert use.targeted_unit_instance_ids == (formation_id,)
    if enemy_name == "chaos-rhino" and not shocked:
        validate_paid_escape_proposal_history(
            state=state,
            event_records=lifecycle.decision_controller.event_log.records,
            decision_records=lifecycle.decision_controller.records,
            runtime_content_bundle=lifecycle._require_runtime_content_bundle(),  # pyright: ignore[reportPrivateUsage]
        )
    if attached_enemy:
        assert movement.movement_phase_action == "fall_back"
        assert state.battlefield_state is not None
        retreat_placements = tuple(
            model
            for component_id in sorted(enemy_component_ids)
            for model in state.battlefield_state.unit_placement_by_id(component_id).model_placements
        )
        witness = PathWitness.for_paths(
            tuple(
                (
                    model.model_instance_id,
                    (model.pose, Pose.at(model.pose.position.x, model.pose.position.y - 5.0)),
                )
                for model in retreat_placements
            )
        )
        outcome = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id="craven-path",
            payload=validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=request.request_id,
                    proposal_kind=movement.proposal_kind,
                    unit_instance_id=enemy_id,
                    movement_phase_action="fall_back",
                    movement_mode="fall_back",
                    fall_back_mode="desperate_escape",
                    witness=witness,
                ).to_payload()
            ),
        )
    else:
        ends = tuple(Pose.at(x, y - 5.0) for x, y in enemy_positions)
        outcome = propose(session, request, enemy, ends, result_id="craven-path")
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome
    count = 0
    while (hazard_request := outcome.decision_request) is not None and (
        is_mortal_wound_resolution_request(hazard_request)
    ):
        count += 1
        assert count <= 30
        outcome = session.submit_option(
            request_id=hazard_request.request_id,
            option_id=hazard_request.options[0].option_id,
            result_id=f"hazard-choice-{count}",
        )
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome
    rolls = [
        DesperateEscapeRoll.from_payload(
            cast(DesperateEscapeRollPayload, event["desperate_escape_roll"])
        )
        for event in events(session, "desperate_escape_roll_resolved")
    ]
    model_owners = {
        model.model_instance_id: component_id
        for component_id in enemy_component_ids
        for model in enemy_army.unit_by_id(component_id).own_models
    }
    assert {
        roll.requirement.model_instance_id: roll.requirement.unit_instance_id for roll in rolls
    } == model_owners
    fell_back = state.fell_back_unit_state_for_unit(
        player_id="player-b", battle_round=1, unit_instance_id=enemy_id
    )
    assert fell_back is not None
    assert set(fell_back.desperate_escape_rolls) == set(rolls)
    assert FellBackUnitState.from_payload(fell_back.to_payload()) == fell_back
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert not events(session, "forced_desperate_escape_battle_shock_requested")
    if not shocked:
        game_events = lifecycle.decision_controller.event_log.records
        moved = next(
            i for i, e in enumerate(game_events) if e.event_type == "fall_back_move_applied"
        )
        test = next(
            i for i, e in enumerate(game_events) if e.event_type == "battle_shock_test_requested"
        )
        assert moved < test
        request_payload = game_events[test].payload
        assert isinstance(request_payload, dict)
        assert request_payload["unit_instance_id"] == enemy_id
    else:
        assert prior_battle_shock_requests
        assert tuple(events(session, "battle_shock_test_requested")) == prior_battle_shock_requests
    raw_values = tuple(roll.roll_state.original_result.values[0] for roll in rolls)
    if not (attached_enemy and expected_mortals == 0):
        assert 3 in raw_values, raw_values
    assert [roll.is_failed for roll in rolls] == [
        raw <= (3 if shocked else 2) for raw in raw_values
    ]
    (army,) = (a for a in state.army_definitions if a.player_id == "player-b")
    remaining = army.unit_by_id(enemy_component_id)
    wounds_lost = sum(model.current_wounds for model in enemy.own_models) - sum(
        model.current_wounds for model in remaining.own_models
    )
    if attached_enemy:
        original_leader = enemy_army.unit_by_id(enemy_leader_id)
        current_leader = army.unit_by_id(enemy_leader_id)
        assert current_leader.own_models == original_leader.own_models
        if shocked and expected_mortals is None:
            (hazard,) = events(session, "desperate_escape_hazard_mortals_resolved")
            application = MortalWoundApplication.from_payload(
                cast(MortalWoundApplicationPayload, hazard["mortal_application"])
            )
            assert application.target_unit_instance_id == enemy_id
            assert application.applications
            for damage in application.applications:
                assert damage.target_unit_instance_id == enemy_id
                assert model_owners[damage.model_instance_id] == enemy_component_id
                assert damage.wounds_lost > 0
    if expected_mortals is None:
        assert wounds_lost == sum(roll.is_failed for roll in rolls)
    else:
        assert wounds_lost == expected_mortals


HACK_AND_SLASH_OPTION_PREFIX = (
    f"use-stratagem:{world_eaters_faction_pack_2026_09.HACK_AND_SLASH_STRATAGEM_ID}:target:"
)


def hack_and_slash_session(
    development_package: CanonicalCatalogPackage, *, scenario: Literal["charge", "heroic", "pass"]
) -> LocalGameSession:
    from tests.factions.world_eaters.world_eaters_helpers import _world_eaters_catalog
    from tests.phase15c_fight_order_helpers import fight_lifecycle

    from warhammer40k_core.core.weapon_profiles import AttackProfile

    source = world_eaters_faction_pack_2026_09
    heroic = scenario == "heroic"
    fight_pass = scenario == "pass"
    mirror = heroic or fight_pass
    catalog = _world_eaters_catalog()
    character = catalog.datasheet_by_id("core-character-leader")
    world_eater = replace(
        character,
        datasheet_id="test-warband-character",
        keywords=DatasheetKeywordSet(keywords=("CHARACTER",), faction_keywords=("WORLD EATERS",)),
    )
    catalog = replace(
        catalog,
        datasheets=(*catalog.datasheets, world_eater),
        detachments=tuple(
            replace(
                detachment,
                unit_datasheet_ids=(*detachment.unit_datasheet_ids, world_eater.datasheet_id),
                force_disposition_ids=("purge-the-foe",),
                stratagem_ids=(source.HACK_AND_SLASH_STRATAGEM_ID,),
            )
            if detachment.detachment_id == source.BERZERKER_WARBAND_ID
            else detachment
            for detachment in catalog.detachments
        ),
        stratagems=(
            *catalog.stratagems,
            next(
                rule
                for rule in development_package.army_catalog.stratagems
                if rule.stratagem_id == source.HACK_AND_SLASH_STRATAGEM_ID
            ),
        ),
        wargear=tuple(
            replace(
                gear,
                weapon_profiles=tuple(
                    replace(
                        weapon,
                        attack_profile=AttackProfile.fixed(5),
                        skill=CharacteristicValue.from_raw(Characteristic.WEAPON_SKILL, 2),
                        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 12),
                        armor_penetration=CharacteristicValue.from_raw(
                            Characteristic.ARMOR_PENETRATION, 0
                        ),
                    )
                    for weapon in gear.weapon_profiles
                ),
            )
            if gear.wargear_id == "core-leader-blade"
            else gear
            for gear in catalog.wargear
        ),
    )
    warband = {
        "charger": (world_eater.datasheet_id, "core-character-leader", 1),
        "first": (world_eater.datasheet_id, "core-character-leader", 1),
        "uncharged": (world_eater.datasheet_id, "core-character-leader", 1),
    }
    lifecycle, _ = fight_lifecycle(
        game_id={
            "charge": "hack-and-slash",
            "heroic": "hack-and-slash-two-chargers",
            "pass": "hack-and-slash-fight-pass",
        }[scenario],
        alpha_unit_ids=("first",) if mirror else tuple(warband),
        enemy_unit_ids={
            "charge": ("defender", "first-target"),
            "heroic": ("charger", "first-target"),
            "pass": ("charger",),
        }[scenario],
        origins={
            "first": Pose.at(10, 10),
            "first-target": Pose.at(14, 10),
            "charger": Pose.at(14 - 40 / 25.4, 14) if heroic else Pose.at(10, 20),
            "defender": Pose.at(14, 20),
            "uncharged": Pose.at(10, 30),
        },
        catalog=catalog,
        datasheet_id=character.datasheet_id,
        model_profile_id="core-character-leader",
        model_count=1,
        alpha_unit_specs=warband,
        enemy_unit_specs={**warband, "first-target": warband["first"]} if mirror else None,
        alpha_faction_id="world-eaters",
        enemy_faction_id="world-eaters" if mirror else "core-marine-force",
        alpha_detachment_ids=(source.BERZERKER_WARBAND_ID,),
        enemy_detachment_ids=(source.BERZERKER_WARBAND_ID,) if mirror else ("core-combined-arms",),
        battle_phase=BattlePhase.FIGHT if fight_pass else BattlePhase.CHARGE,
        charge_fights_first_unit_keys=("first", "charger") if fight_pass else (),
        record_deployment=True,
    )
    state = lifecycle.state
    assert state is not None
    funded_players = {
        "charge": ("player-a",),
        "heroic": state.player_ids,
        "pass": ("player-b",),
    }[scenario]
    for player_id in funded_players:
        gained = state.gain_command_points(
            player_id=player_id,
            amount=4,
            source_kind=CommandPointSourceKind.OTHER,
            source_id="test-hack-and-slash",
            cap_exempt=True,
        )
        lifecycle.decision_controller.event_log.append("command_points_gained", gained.to_payload())
    return LocalGameSession(lifecycle)


def complete_hack_and_slash_charge(
    session: LocalGameSession, *, unit_id: str, target_id: str, endpoint: Pose | None = None
) -> None:
    from tests.charge_distance_helpers import select_targets
    from tests.psychic_modifier_helpers import pending_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.core.ruleset_descriptor import MovementMode
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import ProposalKind
    from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
    from warhammer40k_core.geometry.pathing import PathWitness

    request = pending_request(session)
    assert request.decision_type == "select_charging_unit"
    choose(session, request, unit_id)
    request = select_targets(
        session, pending_request(session), (target_id,), result_id=f"charge-targets:{unit_id}"
    )
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    (model,) = state.battlefield_state.unit_placement_by_id(unit_id).model_placements
    # The two 40 mm bases finish in contact.
    contact = endpoint or Pose.at(14 - 40 / 25.4, model.pose.position.y)
    proposal = ChargeMoveProposal(
        proposal_request_id=request.request_id,
        proposal_kind=ProposalKind.CHARGE_MOVE,
        unit_instance_id=unit_id,
        movement_phase_action="charge_move",
        movement_mode=MovementMode.CHARGE,
        charge_target_unit_instance_ids=(target_id,),
        witness=PathWitness.for_paths(((model.model_instance_id, (model.pose, contact)),)),
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"charge-move:{unit_id}",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status


def hack_and_slash_options(request: DecisionRequest) -> tuple[str, ...]:
    return tuple(
        option.option_id
        for option in request.options
        if option.option_id.startswith(HACK_AND_SLASH_OPTION_PREFIX)
    )


def exercise_hack_and_slash_later_fight_window_changes_armour_saves_and_expires(
    development_package: CanonicalCatalogPackage,
) -> None:
    from tests.factions.world_eaters.gameplay_helpers import events
    from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.engine.saves import SavingThrowPayload
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    session = hack_and_slash_session(development_package, scenario="charge")
    state = session.lifecycle.state
    assert state is not None
    player_id = "player-a"
    first, charger = "army-alpha:first", "army-alpha:charger"
    first_use = f"{HACK_AND_SLASH_OPTION_PREFIX}{first}"
    charger_use = f"{HACK_AND_SLASH_OPTION_PREFIX}{charger}"
    complete_hack_and_slash_charge(session, unit_id=first, target_id="army-beta:first-target")
    complete_hack_and_slash_charge(session, unit_id=charger, target_id="army-beta:defender")
    assert [row["unit_instance_id"] for row in events(session, "charge_move_completed")] == [
        first,
        charger,
    ]
    choose(session, pending_request(session), "complete_charge_phase")
    for _ in range(35):
        request = pending_request(session)
        if hack_and_slash_options(request):
            break
        submit_fixture_request(session, request)
    else:
        raise AssertionError("First native pre-selection window was never offered")
    assert set(hack_and_slash_options(request)) == {first_use, charger_use}
    choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert state.command_point_total(player_id) == 4
    request = pending_request(session)
    assert request.decision_type == "select_fight_activation"
    first_activation = next(o.option_id for o in request.options if o.option_id.endswith(first))
    choose(session, request, first_activation)
    for _ in range(45):
        request = pending_request(session)
        if hack_and_slash_options(request):
            break
        assert not events(session, "command_points_spent")
        submit_fixture_request(session, request)
    else:
        raise AssertionError("Later native pre-selection window was never offered")
    assert events(session, "fight_activation_completed")[0]["unit_instance_id"] == first
    assert hack_and_slash_options(request) == (charger_use,)
    for forbidden_option in (first_use, f"{HACK_AND_SLASH_OPTION_PREFIX}army-alpha:uncharged"):
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=request.request_id,
                option_id=forbidden_option,
                result_id=f"illegal:{forbidden_option}",
            )
        assert state.command_point_total(player_id) == 4
        assert pending_request(session) == request
    assert not events(session, "command_points_spent")

    saved = session.to_persistence_payload()
    control = LocalGameSession.from_persistence_payload(saved)
    assert control.to_persistence_payload() == saved
    for branch, option, expected_ap in (
        (session, charger_use, -1),
        (control, DECLINE_STRATAGEM_WINDOW_OPTION_ID, 0),
    ):
        branch_state = branch.lifecycle.state
        assert branch_state is not None
        choose(branch, pending_request(branch), option)
        assert branch_state.command_point_total(player_id) == 4 + expected_ap
        source_id = world_eaters_faction_pack_2026_09.HACK_AND_SLASH_SOURCE_ID
        active_effects = tuple(
            effect.expiration
            for effect in branch_state.persisting_effects
            if effect.source_rule_id == source_id
        )
        assert active_effects == (
            (
                EffectExpiration.end_phase(
                    battle_round=1, phase=BattlePhase.FIGHT, player_id=player_id
                ),
            )
            if expected_ap == -1
            else ()
        )
        for _ in range(90):
            request = pending_request(branch)
            if branch_state.current_battle_phase is not BattlePhase.FIGHT:
                break
            assert not hack_and_slash_options(request)
            submit_fixture_request(branch, request)
        else:
            raise AssertionError("Fight phase failed to finish")
        sequences = events(branch, "attack_sequence_completed")
        (sequence,) = (
            row["sequence_id"] for row in sequences if row["attacking_unit_instance_id"] == charger
        )
        saves = [
            cast(SavingThrowPayload, raw_save)
            for row in events(branch, "attack_sequence_step")
            if row["sequence_id"] == sequence
            and isinstance(step := row["payload"], dict)
            and isinstance(raw_save := step.get("saving_throw"), dict)
        ]
        assert saves
        for save in saves:
            assert save["save_kind"] == "armour"
            assert save["target_number"] == 3
            assert save["option"]["armor_penetration"] == expected_ap
            assert save["option"]["target_number"] == 3 - expected_ap
            assert save["final_roll"] == max(1, save["unmodified_roll"] + expected_ap)
            assert save["successful"] is (save["unmodified_roll"] >= 3 - expected_ap)
        assert all(e.source_rule_id != source_id for e in branch_state.persisting_effects)
        artifact = branch.replay_artifact(artifact_id=f"hack-and-slash:{option}")
        assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


def exercise_hack_and_slash_reopens_after_an_eligible_fight_pass(
    development_package: CanonicalCatalogPackage,
) -> None:
    from tests.factions.world_eaters.gameplay_helpers import events
    from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
    from tests.support.section04_fixtures import choose

    from warhammer40k_core.engine.fight_order import ELIGIBLE_TO_FIGHT_PASS_OPTION_ID
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    # Construct the Fight boundary after the charged units lost their nearby targets.
    session = hack_and_slash_session(development_package, scenario="pass")
    intervener = "army-beta:charger"
    option = f"{HACK_AND_SLASH_OPTION_PREFIX}{intervener}"
    for _ in range(20):
        window = pending_request(session)
        assert window.decision_type != "select_fight_activation"
        if hack_and_slash_options(window):
            break
        submit_fixture_request(session, window)
    else:
        raise AssertionError("The first defensive Stratagem window was never offered")
    assert window.actor_id == "player-b"
    assert hack_and_slash_options(window) == (option,)

    already_used = session.fork()
    for branch, answer in (
        (session, DECLINE_STRATAGEM_WINDOW_OPTION_ID),
        (already_used, option),
    ):
        state = branch.lifecycle.state
        assert state is not None
        assert state.command_point_total("player-b") == 4
        choose(branch, pending_request(branch), answer)
        assert state.command_point_total("player-b") == (4 if branch is session else 3)

        active_selection = pending_request(branch)
        assert active_selection.decision_type == "select_fight_activation"
        assert active_selection.actor_id == "player-a"
        choose(branch, active_selection, ELIGIBLE_TO_FIGHT_PASS_OPTION_ID)
        assert len(events(branch, "eligible_to_fight_pass_recorded")) == 1
        assert not events(branch, "fight_activation_selected")

        if branch is session:
            renewed_window = pending_request(branch)
            assert renewed_window.decision_type == "use_stratagem"
            assert renewed_window.actor_id == "player-b"
            assert hack_and_slash_options(renewed_window) == (option,)
            window_events = events(branch, "active_fight_phase_stratagem_window_opened")
            assert len(window_events) == 2
            opening, renewed = (
                cast(dict[str, JsonValue], event["stratagem_context"]) for event in window_events
            )
            assert opening["timing_window_id"] != renewed["timing_window_id"]
            for context, next_player in ((opening, "player-a"), (renewed, "player-b")):
                trigger = cast(dict[str, JsonValue], context["trigger_payload"])
                assert trigger["ordering_band"] == "fights_first"
                assert trigger["selected_to_fight_unit_instance_ids"] == []
                assert trigger["next_player_id"] == next_player
            choose(branch, renewed_window, option)

        opponent_selection = pending_request(branch)
        assert opponent_selection.decision_type == "select_fight_activation"
        assert opponent_selection.actor_id == "player-b"
        assert state.command_point_total("player-b") == 3
        assert len(events(branch, "stratagem_used")) == 1
        activation = next(
            o.option_id for o in opponent_selection.options if o.option_id.endswith(intervener)
        )
        choose(branch, opponent_selection, activation)
        fight_state = state.fight_phase_state
        assert fight_state is not None
        assert fight_state.fight_order_state.selected_to_fight_unit_ids == (intervener,)
