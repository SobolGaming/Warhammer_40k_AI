"""Scorn the Witch on a native Vessels of Wrath formation."""

from copy import deepcopy
from dataclasses import replace

import pytest
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.battlefield_state import ModelPlacement, UnitPlacement
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.damage_allocation import MortalWoundApplicationProgress, model_by_id
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mortal_wound_allocation_permissions import (
    mortal_wound_allocation_preventions,
)
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.shooting import ShootingPhaseHandler
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10


@pytest.fixture(scope="module")
def development_session() -> LocalGameSession:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    layout_id = "purge-the-foe-vs-purge-the-foe-layout-1"
    config = GameConfig(
        game_id="berzerkers-development-purge-the-foe",
        private_rng_seed="b4" * 32,  # Deterministic local test only.
        ruleset_descriptor=(
            RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                descriptor_version="berzerkers-development"
            )
        ),
        army_catalog=package.army_catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=package.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"berzerkers-{suffix}",
                player_id=f"player-{suffix}",
            )
            for suffix in ("a", "b")
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{layout_id}",
            terrain_layout_id=layout_id,
            attacker_player_id="player-a",
            attacker_force_disposition_id=roster.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=roster.force_disposition_id,
        ),
    )
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    return session


FORMATION = "attached-unit:berzerkers-a:exalted-eightbound-1"


def _place(state: GameState, *, player: str, unit_id: str, x: int, y: int = 12) -> None:
    board = state.battlefield_state
    owner = state.army_definition_for_player(player)
    assert board is not None
    assert owner is not None
    unit = owner.unit_by_id(unit_id)
    models = tuple(
        ModelPlacement(
            owner.army_id,
            owner.player_id,
            unit_id,
            model.model_instance_id,
            Pose.at(x + (i // 4) * 2, y + (i % 4) * 3),
        )
        for i, model in enumerate(unit.own_models)
    )
    state.replace_battlefield_state(
        board.with_added_unit_placement(UnitPlacement(owner.army_id, player, unit_id, models))
    )


@pytest.mark.parametrize(("accept", "revive"), [(False, False), (True, False), (True, True)])
def test_scorn_the_witch_interrupts_native_mortal_wound_allocation(
    development_session: LocalGameSession, accept: bool, revive: bool
) -> None:
    from warhammer40k_core.engine.damage_allocation import (
        FeelNoPainSource,
        feel_no_pain_roll_spec,
    )
    from warhammer40k_core.engine.fight_model_authority_history import (
        battle_rules_unit_model_ids_before_event,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        continue_mortal_wound_application,
        resolve_mortal_wound_decision,
    )
    from warhammer40k_core.engine.mortal_wound_stratagems import (
        validate_mortal_wound_stratagem_request,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.stratagems import (
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        STRATAGEM_DECISION_TYPE,
        apply_stratagem_decision,
    )

    lifecycle = development_session.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    phase = BattlePhase.COMMAND if revive else BattlePhase.SHOOTING
    state.active_player_id = "player-a" if revive else "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="test-scorn-command-point",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    decisions = DecisionController()
    runtime = lifecycle.decision_controller.mortal_wound_stratagem_runtime
    assert runtime is not None
    decisions.mortal_wound_stratagem_runtime = runtime
    formation_id = FORMATION
    formation = rules_unit_view_by_id(state=state, unit_instance_id=formation_id)
    assert len(formation.alive_models()) == 4
    opponent = state.army_definition_for_player("player-b")
    assert opponent is not None
    source_unit = opponent.unit_by_id("berzerkers-b:angron")
    _place(state, player="player-a", unit_id="berzerkers-a:slaughterbound", x=15)
    _place(state, player="player-a", unit_id="berzerkers-a:exalted-eightbound-1", x=18)
    _place(state, player="player-b", unit_id=source_unit.unit_instance_id, x=24)
    _place(state, player="player-a", unit_id="berzerkers-a:angron", x=30)
    _place(state, player="player-a", unit_id="berzerkers-a:jakhals", x=36)
    removed = _stage_rage_eternal_casualty(state, decisions) if revive else None
    source_rule_id = "test-scorn:opposing-ability"
    progress = MortalWoundApplicationProgress.start(
        application_id="test-scorn:mortals",
        source_rule_id=source_rule_id,
        source_context={"source_kind": "ability", "source_rule_id": source_rule_id},
        target_unit_instance_id=formation_id,
        defender_player_id="player-a",
        mortal_wounds=1,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id="player-b",
            source_rules_unit_instance_id=source_unit.unit_instance_id,
            source_model_instance_id=source_unit.own_models[0].model_instance_id,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=phase,
            source_step=source_rule_id,
        ),
    )
    for ineligible in ("berzerkers-a:angron", "berzerkers-a:jakhals"):
        assert (
            runtime.request(
                state=state,
                request_id="negative-scorn",
                progress=replace(progress, target_unit_instance_id=ineligible),
            )
            is None
        )
    routed = continue_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
    )
    request = routed.request
    assert request is not None
    assert request.decision_type == STRATAGEM_DECISION_TYPE
    assert request.actor_id == "player-a"
    assert not any(
        e.event_type == "mortal_wound_model_allocated" for e in decisions.event_log.records
    )
    use_option = next(option for option in request.options if "scorn-the-witch" in option.option_id)
    decisions.request_decision(request)
    validate_mortal_wound_stratagem_request(state=state, decisions=decisions, request=request)
    result = DecisionResult.for_request(
        request=request,
        result_id="test-scorn-choice",
        selected_option_id=use_option.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    )
    decisions.submit_result(result)
    use = None
    if accept:
        use = apply_stratagem_decision(
            state=state,
            result=result,
            decisions=decisions,
            ruleset_descriptor=lifecycle.config.ruleset_descriptor,
            army_catalog=lifecycle.config.army_catalog,
            runtime_content_bundle=bundle,
        )
        assert use.targeted_unit_instance_ids == (formation_id,)
        assert use.command_point_cost == 1
        assert state.command_point_total("player-a") == 0
    else:
        assert state.command_point_total("player-a") == 1
        assert not state.stratagem_use_records
    if removed is not None:
        paid_at = next(
            index
            for index, event in enumerate(decisions.event_log.records)
            if event.event_type == "stratagem_used"
        )
        assert not model_by_id(state=state, model_instance_id=removed.model_instance_id).is_alive
        cohort = battle_rules_unit_model_ids_before_event(
            state=state,
            event_records=decisions.event_log.records,
            unit_instance_id=formation_id,
            event_index=paid_at,
        )
        assert cohort == tuple(sorted(model.model_instance_id for model in formation.own_models))
        _apply_rage_eternal(lifecycle, state, decisions, removed)
        formation = rules_unit_view_by_id(state=state, unit_instance_id=formation_id)
        assert removed.model_instance_id in {
            model.model_instance_id for model in formation.alive_models()
        }
        assert (
            battle_rules_unit_model_ids_before_event(
                state=state,
                event_records=decisions.event_log.records,
                unit_instance_id=formation_id,
                event_index=paid_at,
            )
            == cohort
        )
    routed = resolve_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=request,
        result=result,
        next_request_id=state.next_decision_request_id(),
    )
    allocation = routed.request
    assert allocation is not None
    assert allocation.decision_type == "select_mortal_wound_model"
    assert len(allocation.options) == 3
    assert all("slaughterbound" not in option.option_id for option in allocation.options)
    model_id = allocation.options[0].option_id if removed is None else removed.model_instance_id
    initial_wounds = model_by_id(state=state, model_instance_id=model_id).current_wounds
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    if use is not None:
        source_id = (
            f"{use.use_id}:mortal-feel-no-pain:{formation_id}:mortal-allocation-feel-no-pain"
        )
        spec = feel_no_pain_roll_spec(
            source=FeelNoPainSource(source_id, 4),
            player_id="player-a",
            model_instance_id=model_id,
            wound_index=1,
        )
        fixed = DiceRollManager("test-scorn").roll_fixed(spec, (4,)).original_result
        manager = DiceRollManager(
            state.private_rng_seed, event_log=decisions.event_log, injected_results=(fixed,)
        )
    decisions.request_decision(allocation)
    allocated = DecisionResult.for_request(
        request=allocation,
        result_id="test-scorn-allocation",
        selected_option_id=model_id,
    )
    decisions.submit_result(allocated)
    finished = resolve_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=allocation,
        result=allocated,
        next_request_id=state.next_decision_request_id(),
        dice_manager=manager,
    )
    assert finished.application is not None
    assert finished.application.ignored_mortal_wounds == int(accept)
    assert model_by_id(state=state, model_instance_id=model_id).current_wounds == (
        initial_wounds - int(not accept)
    )
    for model in formation.alive_models():
        sources = mortal_wound_allocation_preventions(
            state=state, model_instance_id=model.model_instance_id
        )
        assert tuple(source.source.threshold for source in sources) == ((4,) if accept else ())
        assert not state.feel_no_pain_sources_for_model(model_instance_id=model.model_instance_id)
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.CHARGE)
    assert not mortal_wound_allocation_preventions(state=state, model_instance_id=model_id)


def _stage_rage_eternal_casualty(state: GameState, decisions: DecisionController) -> ModelPlacement:
    from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
    from tests.setup_completion_helpers import (
        record_current_battlefield_placements_for_fixture,
        record_primary_turn_start_evidence_for_fixture,
    )

    from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
    from warhammer40k_core.engine.timing_window_events import record_timing_window_boundary

    board = state.battlefield_state
    assert board is not None
    state.reserve_states.clear()
    state.transport_cargo_states.clear()
    state.dedicated_transport_setup_consequences.clear()
    assert state.mission_setup is not None
    state.mission_setup = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:scorn-revival-deployment",
        terrain_layout_id="constructed:scorn-revival-terrain",
    )
    state.replace_battlefield_state(replace(board, terrain_features=()))
    undeployed = (
        (army.player_id, unit.unit_instance_id)
        for army in state.army_definitions
        for unit in army.units
        if board.unit_placement_or_none(unit.unit_instance_id) is None
    )
    for index, (player, unit_id) in enumerate(undeployed):
        _place(
            state, player=player, unit_id=unit_id, x=2 + 4 * (index % 13), y=24 + index // 13 * 10
        )
    record_current_battlefield_placements_for_fixture(state, decisions=decisions)
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    owner = state.army_definition_for_player("player-a")
    opponent = state.army_definition_for_player("player-b")
    assert owner is not None
    assert opponent is not None
    assert state.battlefield_state is not None
    bodyguard = owner.unit_by_id("berzerkers-a:exalted-eightbound-1")
    attacker = opponent.unit_by_id("berzerkers-b:angron")
    removed = state.battlefield_state.model_placement_by_id(
        bodyguard.own_models[-1].model_instance_id
    )
    destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=removed.model_instance_id,
        destroying_player_id="player-b",
        source_unit_id=attacker.unit_instance_id,
        source_model_id=attacker.own_models[0].model_instance_id,
    )
    record_timing_window_boundary(
        decisions=decisions, window=phase_start_context(state).timing_window, completed=False
    )
    return removed


def _apply_rage_eternal(
    lifecycle: GameLifecycle,
    state: GameState,
    decisions: DecisionController,
    removed: ModelPlacement,
) -> None:
    from tests.order83_revival_helpers import revival_proposal

    from warhammer40k_core.engine.command_phase_start_hooks import (
        CommandPhaseStartRequestContext,
        CommandPhaseStartResultContext,
    )
    from warhammer40k_core.engine.decision_request import PARAMETERIZED_DECISION_OPTION_ID
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
        rage_eternal,
    )
    from warhammer40k_core.engine.healing_decision_dispatch import apply_recorded_healing_decision

    bundle = lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    hook = next(
        row
        for row in bundle.command_phase_start_hook_registry.bindings
        if row.hook_id == rage_eternal.HOOK_ID
    )
    assert hook.request_handler is not None
    assert hook.result_handler is not None
    request = hook.request_handler(CommandPhaseStartRequestContext(state, decisions, "player-a"))
    assert request is not None
    result = DecisionResult.for_request(
        result_id="test-scorn:rage-eternal", request=request, selected_option_id="use"
    )
    decisions.request_decision(request)
    decisions.submit_result(result)
    assert hook.result_handler(
        CommandPhaseStartResultContext(state, decisions, request, result, "player-a")
    )
    placement = decisions.queue.peek_next()
    assert placement.decision_type == "submit_healing_revival_placement"
    result = DecisionResult(
        result_id="test-scorn:return",
        request_id=placement.request_id,
        decision_type=placement.decision_type,
        actor_id=placement.actor_id,
        selected_option_id=PARAMETERIZED_DECISION_OPTION_ID,
        payload=revival_proposal(placement, removed, removed.pose),
    )
    decisions.submit_result(result)
    apply_recorded_healing_decision(
        state=state,
        decisions=decisions,
        ruleset_descriptor=lifecycle.config.ruleset_descriptor,
        request=placement,
        result=result,
    )


def test_scorn_the_witch_resumes_core_explosives_through_the_session(
    development_session: LocalGameSession,
) -> None:
    from warhammer40k_core.engine.reserves import (
        ReserveDestructionTimingPolicy,
        ReserveKind,
        ReserveOrigin,
        ReserveState,
    )
    from warhammer40k_core.engine.rules_units import rules_unit_views_for_state
    from warhammer40k_core.engine.stratagem_catalog import eleventh_edition_core_stratagem_index
    from warhammer40k_core.engine.stratagems import (
        StratagemEligibilityContext,
        request_stratagem_use,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    snapshot = development_session.fork().lifecycle
    state = snapshot.state
    assert state is not None
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    assert state.mission_setup is not None
    state.mission_setup = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        deployment_map_id="constructed:scorn-deployment",
        terrain_layout_id="constructed:scorn-terrain",
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
    )
    board = state.battlefield_state
    assert board is not None
    state.replace_battlefield_state(replace(board, terrain_features=()))
    source_id = "berzerkers-b:goremongers"
    _place(state, player="player-a", unit_id="berzerkers-a:slaughterbound", x=14)
    _place(state, player="player-a", unit_id="berzerkers-a:exalted-eightbound-1", x=17)
    _place(state, player="player-b", unit_id=source_id, x=22)
    accounted = set(state.unavailable_model_ids())
    assert state.battlefield_state is not None
    accounted.update(state.battlefield_state.placed_model_ids())
    for unit in rules_unit_views_for_state(state=state):
        if any(model.model_instance_id in accounted for model in unit.alive_models()):
            continue
        state.record_reserve_state(
            ReserveState(
                unit.owner_player_id,
                unit.unit_instance_id,
                ReserveOrigin.DECLARE_BATTLE_FORMATIONS,
                ReserveKind.STRATEGIC_RESERVES,
                "declare_battle_formations",
                None,
                None,
                ReserveDestructionTimingPolicy.core_rules_default(),
            )
        )
    for player in state.player_ids:
        state.gain_command_points(
            player_id=player,
            amount=1,
            source_id="test-scorn:explosives-cp",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )

    config = snapshot.config
    lifecycle = GameLifecycle(
        state=state,
        _config=config,
        _shooting_phase_handler=ShootingPhaseHandler(
            ruleset_descriptor=config.ruleset_descriptor,
            army_catalog=config.army_catalog,
        ),
    )
    lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    session = LocalGameSession(lifecycle)
    decisions = lifecycle.decision_controller
    records = tuple(
        record
        for record in eleventh_edition_core_stratagem_index().all_records()
        if record.definition.stratagem_id == "explosives"
    )
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="player-b",
        trigger_kind=TimingTriggerKind.DURING_PHASE,
        timing_window_id="test-scorn:explosives-window",
    )
    offered = request_stratagem_use(
        state=state, decisions=decisions, catalog_records=records, context=context
    ).decision_request
    assert offered is not None
    status = session.submit_option(
        request_id=offered.request_id,
        option_id=offered.options[0].option_id,
        result_id="test-scorn:use-explosives",
    )
    reaction = status.decision_request
    assert reaction is not None
    assert reaction.actor_id == "player-a"
    use = next(option for option in reaction.options if "scorn-the-witch" in option.option_id)
    status = session.submit_option(
        request_id=reaction.request_id, option_id=use.option_id, result_id="test-scorn:use"
    )
    for n in range(6):
        if any(event.event_type == "explosives_resolved" for event in decisions.event_log.records):
            break
        allocation = status.decision_request
        assert allocation is not None
        assert allocation.decision_type == "select_mortal_wound_model"
        status = session.submit_option(
            request_id=allocation.request_id,
            option_id=allocation.options[0].option_id,
            result_id=f"test-scorn:allocate-{n}",
        )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    recorded = {use.stratagem_id: use for use in state.stratagem_use_records}
    assert recorded.keys() == {"explosives", "scorn-the-witch"}
    assert recorded["scorn-the-witch"].targeted_unit_instance_ids == (FORMATION,)
    assert state.command_point_total("player-a") == 0
    events = [event.event_type for event in decisions.event_log.records]
    assert events.count("explosives_resolved") == 1
    assert (
        events.index("generic_stratagem_mortal_feel_no_pain_registered")
        < events.index("mortal_wound_model_allocated")
        < events.index("explosives_resolved")
    )


def _hazardous_checkpoint(*, competing_fnp: bool) -> LocalGameSession:
    from tests.factions.world_eaters.world_eaters_helpers import (
        WORLD_EATERS_DATASHEET_ID,
        _world_eaters_catalog,
    )
    from tests.phase13b_shooting_declaration_helpers import (
        _build_shooting_lifecycle,  # pyright: ignore[reportPrivateUsage]
    )

    from warhammer40k_core.core.detachment import StratagemDefinition
    from warhammer40k_core.core.weapon_profiles import AttackProfile, WeaponKeyword
    from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_faction_pack_2026_09 as source,
    )

    # Keep the genuine Vessels of Wrath record and native weapon handling.
    # A one-model Character with one Hazardous weapon isolates the continuation.
    catalog = _world_eaters_catalog()
    warband = next(row for row in catalog.detachments if row.detachment_id == "berzerker-warband")
    vessels = replace(
        warband,
        canonical_detachment_id=source.VESSELS_OF_WRATH_ID,
        detachment_id=source.VESSELS_OF_WRATH_ID,
        name="Vessels of Wrath",
        force_disposition_ids=("purge-the-foe",),
        stratagem_ids=(source.SCORN_THE_WITCH_STRATAGEM_ID,),
    )
    catalog = replace(
        catalog,
        detachments=(*catalog.detachments, vessels),
        stratagems=(
            *catalog.stratagems,
            StratagemDefinition(
                stratagem_id=source.SCORN_THE_WITCH_STRATAGEM_ID,
                name="Scorn the Witch",
                source_id=source.SCORN_THE_WITCH_SOURCE_ID,
                command_point_cost=source.SCORN_THE_WITCH_CP,
                timing_tags=("any_phase",),
            ),
        ),
        datasheets=tuple(
            replace(
                row,
                keywords=replace(row.keywords, keywords=("INFANTRY", "CHARACTER")),
                composition=tuple(
                    replace(composition, min_models=1, max_models=1)
                    for composition in row.composition
                ),
                max_unit_models=1,
            )
            if row.datasheet_id == WORLD_EATERS_DATASHEET_ID
            else row
            for row in catalog.datasheets
        ),
        wargear=tuple(
            replace(
                row,
                weapon_profiles=tuple(
                    replace(
                        profile,
                        attack_profile=AttackProfile.fixed(1),
                        keywords=(WeaponKeyword.HAZARDOUS,),
                        abilities=(),
                    )
                    for profile in row.weapon_profiles
                ),
            )
            if row.wargear_id == "core-bolt-rifle"
            else row
            for row in catalog.wargear
        ),
    )
    lifecycle, units = _build_shooting_lifecycle(
        game_id="scorn-hazard-0",
        alpha_unit_ids=("shooter", "waiting-unit"),
        alpha_unit_specs=(
            ("shooter", WORLD_EATERS_DATASHEET_ID, "core-intercessor-like", 1),
            ("waiting-unit", WORLD_EATERS_DATASHEET_ID, "core-intercessor-like", 1),
        ),
        alpha_faction_id=source.WORLD_EATERS_FACTION_ID,
        alpha_detachment_ids=(source.VESSELS_OF_WRATH_ID,),
        catalog=catalog,
        enemy_pose=Pose.at(20, 35),
    )
    state = lifecycle.state
    assert state is not None
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="test-scorn:hazardous-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    if competing_fnp:
        state.record_model_feel_no_pain_sources(
            model_instance_id=units["shooter"].own_models[0].model_instance_id,
            sources=(FeelNoPainSource("test-scorn:competing-fnp", 6),),
        )
    return LocalGameSession(GameLifecycle.from_payload(lifecycle.to_payload()))


def _reach_hazardous_scorn(session: LocalGameSession) -> DecisionRequest:
    from tests.support.section04_fixtures import (
        declare_shooting,
        pending,
        shooting_request,
        weapon_rows,
    )

    from warhammer40k_core.engine.hazardous_completion import is_hazardous_request
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    status = session.advance_until_decision_or_terminal()
    assert status.decision_request is not None
    request = shooting_request(session, "army-alpha:shooter")
    rows = [row for row in weapon_rows(request) if row["wargear_id"] == "core-bolt-rifle"]
    assert len(rows) == 1
    declare_shooting(session, request, rows, ["army-beta:enemy"])
    for _ in range(20):
        request = pending(session)
        if is_hazardous_request(request):
            return request
        assert not request.is_parameterized_submission_request()
        assert request.decision_type != "select_shooting_unit", (
            "The fixed test seed must fail the native Hazardous roll."
        )
        choice = next(
            (
                option
                for option in request.options
                if option.option_id in (DECLINE_STRATAGEM_WINDOW_OPTION_ID, "decline")
            ),
            request.options[0],
        )
        status = session.submit_option(
            request_id=request.request_id,
            result_id=f"{request.request_id}:initial",
            option_id=choice.option_id,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
    raise AssertionError("Native Hazardous continuation did not reach Scorn the Witch.")


@pytest.mark.parametrize(("accept", "competing_fnp"), [(False, False), (True, False), (True, True)])
def test_scorn_resumes_native_hazardous_after_restore_and_replay(
    accept: bool, competing_fnp: bool
) -> None:
    from tests.core_clause_evidence_helpers import assert_persistence_viewers_replay
    from tests.support.section04_fixtures import pending

    from warhammer40k_core.engine.phases.shooting_model import COMPLETE_SHOOTING_PHASE_OPTION_ID
    from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

    original = _hazardous_checkpoint(competing_fnp=competing_fnp)
    offered = _reach_hazardous_scorn(original)
    saved = original.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert all(
        session.lifecycle.state is not None
        and session.lifecycle.state.shooting_phase_state is not None
        and session.lifecycle.state.shooting_phase_state.attack_sequence is None
        for session in (original, restored)
    )
    option = next(value for value in offered.options if "scorn-the-witch" in value.option_id)
    option_id = option.option_id if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID
    for session in (original, restored):
        status = session.submit_option(
            request_id=offered.request_id, option_id=option_id, result_id="test-scorn:hazard-choice"
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        if competing_fnp:
            prevention = status.decision_request
            assert prevention is not None
            assert prevention.decision_type == "select_feel_no_pain"
            assert len(prevention.options) == 2
            scorn = next(
                option for option in prevention.options if "mortal-feel-no-pain" in option.option_id
            )
            status = session.submit_option(
                request_id=prevention.request_id,
                option_id=scorn.option_id,
                result_id="test-scorn:hazard-fnp",
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
        state = session.lifecycle.state
        assert state is not None
        assert state.command_point_total("player-a") == int(not accept)
        log = session.lifecycle.decision_controller.event_log.records
        assert [event.event_type for event in log].count("hazardous_test_resolved") == 1
    assert restored.to_persistence_payload() == original.to_persistence_payload()
    assert_persistence_viewers_replay(original)
    if accept and not competing_fnp:
        _assert_restored_grant_authority(original.lifecycle)
        selection = pending(original)
        status = original.submit_option(
            request_id=selection.request_id,
            option_id=COMPLETE_SHOOTING_PHASE_OPTION_ID,
            result_id="test-scorn:end-phase",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        expired = original.lifecycle.to_payload()
        assert not any(
            ":mortal-feel-no-pain:" in effect["effect_id"]
            for effect in expired["state"]["persisting_effects"]
        )
        assert GameLifecycle.from_payload(expired).to_payload() == expired


def _assert_restored_grant_authority(lifecycle: GameLifecycle) -> None:
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.stratagems_generic_persisted import (
        MORTAL_FEEL_NO_PAIN_REGISTERED_EVENT,
    )

    payload = lifecycle.to_payload()
    assert GameLifecycle.from_payload(payload).to_payload() == payload
    missing = deepcopy(payload)
    missing["state"]["persisting_effects"] = [
        effect
        for effect in missing["state"]["persisting_effects"]
        if ":mortal-feel-no-pain:" not in effect["effect_id"]
    ]
    with pytest.raises(GameLifecycleError, match="Active mortal-wound Feel No Pain grants drifted"):
        GameLifecycle.from_payload(missing)
    missing["state"]["stratagem_use_records"] = []
    with pytest.raises(GameLifecycleError, match="Feel No Pain use history is missing"):
        GameLifecycle.from_payload(missing)

    unregistered = deepcopy(payload)
    registration = next(
        event
        for event in unregistered["decisions"]["event_log"]
        if event["event_type"] == MORTAL_FEEL_NO_PAIN_REGISTERED_EVENT
    )
    registration["event_type"] = "test-scorn-unrelated-event"
    with pytest.raises(GameLifecycleError, match="registration authority drift"):
        GameLifecycle.from_payload(unregistered)

    def grant_parameters(
        checkpoint: GameLifecyclePayload,
    ) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
        stored = next(
            effect["effect_payload"]
            for effect in checkpoint["state"]["persisting_effects"]
            if ":mortal-feel-no-pain:" in effect["effect_id"]
        )
        recorded = next(
            event["payload"]
            for event in checkpoint["decisions"]["event_log"]
            if event["event_type"] == MORTAL_FEEL_NO_PAIN_REGISTERED_EVENT
        )
        assert isinstance(stored, dict)
        assert isinstance(recorded, dict)
        permission = recorded["permission"]
        assert isinstance(permission, dict)
        parameters = permission["effect_payload"]
        assert isinstance(parameters, dict)
        return stored, parameters

    contradicting = deepcopy(payload)
    stored, recorded = grant_parameters(contradicting)
    assert stored["threshold"] == 4
    stored["threshold"] = 5
    with pytest.raises(GameLifecycleError, match="Active mortal-wound Feel No Pain grants drifted"):
        GameLifecycle.from_payload(contradicting)
    recorded["threshold"] = 5
    with pytest.raises(GameLifecycleError, match="grant source authority drift"):
        GameLifecycle.from_payload(contradicting)

    redirected = deepcopy(payload)
    stored, recorded = grant_parameters(redirected)
    state = lifecycle.state
    assert state is not None
    owner = state.army_definition_for_player("player-a")
    assert owner is not None
    unrelated_ids: list[JsonValue] = list(
        owner.unit_by_id("army-alpha:waiting-unit").own_model_ids()
    )
    assert unrelated_ids != stored["target_model_instance_ids"]
    stored["target_model_instance_ids"] = unrelated_ids
    recorded["target_model_instance_ids"] = unrelated_ids
    with pytest.raises(GameLifecycleError, match="grant source authority drift"):
        GameLifecycle.from_payload(redirected)


def test_paid_cohort_survives_later_catalog_materialization_and_handoff() -> None:
    from tests.shared.category_migration.horror_split_materialization import (
        CATALOG_MODELS_MATERIALIZED_EVENT,
        _authenticated_materialization_evidence,
        resolve_horror_completion,
    )

    from warhammer40k_core.engine.fight_model_authority_history import (
        battle_rules_unit_model_ids_before_event,
    )

    scenario, _, _ = _authenticated_materialization_evidence(destruction_kind="attack")
    assert resolve_horror_completion(scenario.runtime, scenario.context) is None
    state = GameState.from_payload(scenario.state.to_payload())
    events = scenario.decisions.event_log.records
    before_materialization = next(
        index
        for index, event in enumerate(events)
        if event.event_type == CATALOG_MODELS_MATERIALIZED_EVENT
    )
    formation = next(
        record
        for record in state.starting_attached_unit_records
        if record.attached_unit_instance_id == scenario.attached_unit_instance_id
    )
    assert (
        battle_rules_unit_model_ids_before_event(
            state=state,
            event_records=events,
            unit_instance_id=formation.attached_unit_instance_id,
            event_index=before_materialization,
        )
        == formation.starting_model_instance_ids()
    )
