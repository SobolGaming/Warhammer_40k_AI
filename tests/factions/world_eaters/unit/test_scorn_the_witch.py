"""Scorn the Witch on a native Vessels of Wrath formation."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.unit.scorn_the_witch_scenarios import (
    FORMATION,
    exercise_scorn_resumes_native_hazardous_after_restore_and_replay,
    exercise_scorn_the_witch_interrupts_native_mortal_wound_allocation,
    place_scorn_unit,
)
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.shooting import ShootingPhaseHandler
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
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


@pytest.mark.parametrize(("accept", "revive"), [(False, False), (True, False), (True, True)])
def test_scorn_the_witch_interrupts_native_mortal_wound_allocation(
    development_session: LocalGameSession, accept: bool, revive: bool
) -> None:
    exercise_scorn_the_witch_interrupts_native_mortal_wound_allocation(
        development_session, accept, revive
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
    place_scorn_unit(state, player="player-a", unit_id="berzerkers-a:slaughterbound", x=14)
    place_scorn_unit(state, player="player-a", unit_id="berzerkers-a:exalted-eightbound-1", x=17)
    place_scorn_unit(state, player="player-b", unit_id=source_id, x=22)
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


@pytest.mark.parametrize(("accept", "competing_fnp"), [(False, False), (True, False), (True, True)])
def test_scorn_resumes_native_hazardous_after_restore_and_replay(
    accept: bool, competing_fnp: bool
) -> None:
    exercise_scorn_resumes_native_hazardous_after_restore_and_replay(accept, competing_fnp)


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
