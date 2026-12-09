from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from functools import partial
from typing import cast

import pytest

from tests.critical_hit_helpers import hit_roll
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.factions.emperors_children.court_spectacle_v995 import faction_option_id
from tests.factions.emperors_children.mercurial_coterie_v995 import (
    COTERIE,
    MERCURIAL,
    mercurial_coterie_config,
)
from tests.fire_overwatch_helpers import pending_overwatch
from tests.order135_transport_helpers import (
    CARRIER,
    PASSENGER,
    submit_transport_choice,
    transport_config,
)
from tests.phase17n_primary_mission_helpers import append_authenticated_normal_move
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.secondary_destruction_helpers import record_current_turn_start_evidence_for_fixture
from tests.shared.category_migration.return_on_death import _placement_result
from tests.shared.category_migration.ws14_generic_ir_lifecycle_shared_lifecycle import (
    _grant_cp,
    _replace_unit_poses,
)
from tests.support.section04_fixtures import shooting_payload, weapon_rows
from tests.support.section12_fixtures import melee_payload, move_payload
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import public_decision_request_view
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.dice import DiceExpression, DiceRollResult, DiceRollSpec, DiceRollState
from warhammer40k_core.core.ruleset_descriptor import FightPhaseStepKind, RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import DamageProfile, RangeProfileKind, WeaponKeyword
from warhammer40k_core.engine import return_on_death as revival
from warhammer40k_core.engine.advance_hooks import AdvanceMoveContext
from warhammer40k_core.engine.army_mustering import WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_allocation_reaction import (
    validate_attack_allocation_stratagem_request,
)
from warhammer40k_core.engine.attack_sequence import (
    AttackSequence,
    attack_sequence_hit_roll_spec,
    attack_sequence_wound_roll_spec,
    resolve_attack_sequence_until_blocked,
)
from warhammer40k_core.engine.battle_round_flow import BattleRoundFlow
from warhammer40k_core.engine.battle_round_hooks import (
    SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
    BattleRoundStartRequestContext,
)
from warhammer40k_core.engine.battle_shock import BattleShockedUnitState
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.boundary_sequencing import (
    boundary_context,
    resolve_boundary_candidates,
    start_turn_context,
)
from warhammer40k_core.engine.catalog_modifier_ignore import (
    ModifierIgnoreKind,
    modifier_ignore_permissions_for_subject,
)
from warhammer40k_core.engine.catalog_prebattle_redeploy import (
    available_catalog_redeploy_permissions,
)
from warhammer40k_core.engine.command_stratagems import resolve_command_stratagems
from warhammer40k_core.engine.damage_allocation import (
    DECLINE_FEEL_NO_PAIN_OPTION_ID,
    SELECT_FEEL_NO_PAIN_DECISION_TYPE,
    DamageKind,
    FeelNoPainSource,
    MortalWoundApplicationProgress,
    apply_damage_to_model,
    destroy_model_by_rule,
    feel_no_pain_roll_spec,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import (
    PARAMETERIZED_DECISION_OPTION_ID,
    DecisionError,
    DecisionRequest,
)
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.dice_result_override_history import (
    validate_dice_result_override_history,
)
from warhammer40k_core.engine.dice_result_override_validation import (
    validate_dice_result_override_request,
)
from warhammer40k_core.engine.dice_result_overrides import apply_dice_result_override_decision
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.engaged_attack_target_restriction import (
    restrict_compelled_attack_targets,
)
from warhammer40k_core.engine.enhancement_dice_overrides import (
    EnhancementDiceOverrideOccurrence,
    enhancement_dice_override_request,
)
from warhammer40k_core.engine.enhancement_effects import apply_enhancement_effects
from warhammer40k_core.engine.event_log import EventLog, JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEvent,
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventHandlerRegistry,
    RuntimeContentEventIndex,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
    eternal_servitude,
    mortal_pain,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
    rule as coterie_rule,
)
from warhammer40k_core.engine.faction_rule_states import FactionRuleState
from warhammer40k_core.engine.fight_order import FightPhaseState, FightsFirstRegistry
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
    apply_fight_phase_start_result,
    request_fight_phase_start_rule_if_available,
)
from warhammer40k_core.engine.fight_resolution import _melee_target_unit_ids_for_model
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.generic_rule_attack_completion import (
    generic_attack_sequence_expiration_ids,
)
from warhammer40k_core.engine.generic_rule_attack_hooks import (
    generic_rule_reroll_permission_contexts_for_unit,
)
from warhammer40k_core.engine.hit_thresholds import resolve_hit_thresholds
from warhammer40k_core.engine.interaction_metadata import interaction_descriptor_for_request
from warhammer40k_core.engine.leadership_evaluation import leadership_for_model
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.modifier_permission_context import ModifierPermissionAttackContext
from warhammer40k_core.engine.mortal_wound_application_authority import (
    mortal_wound_application_authority_inventory,
    validate_mortal_wound_application_authority_closure,
)
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    STARTED,
    continue_rule_mortal_wound_application,
    pending_rule_mortal_wound_destructions,
    progress_from_destruction_start,
    queue_rule_mortal_wound_request,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHookRegistry,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE,
    continue_mortal_wound_application,
    resolve_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_stratagems import (
    MortalWoundStratagemRuntime,
    validate_mortal_wound_stratagem_request,
)
from warhammer40k_core.engine.mortal_wound_target_lineage import MortalWoundTargetLineage
from warhammer40k_core.engine.move_completed_stratagem_candidates import (
    enemy_move_range_stratagem_candidates,
)
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
    SetupStep,
)
from warhammer40k_core.engine.phases.fight import FightPhaseHandler
from warhammer40k_core.engine.phases.movement_state import MovementPhaseState
from warhammer40k_core.engine.phases.shooting_handler import ShootingPhaseHandler
from warhammer40k_core.engine.phases.shooting_model import ShootingPhaseState
from warhammer40k_core.engine.placement import create_deterministic_battlefield_scenario
from warhammer40k_core.engine.reaction_queue import ReactionQueue
from warhammer40k_core.engine.reserves import (
    ReserveKind,
    ReserveOrigin,
    ReserveState,
    ReserveStatus,
)
from warhammer40k_core.engine.return_on_death import (
    RETURN_ON_DEATH_ROLL_RESOLVED_EVENT_TYPE,
    apply_return_on_death_placement_decision,
    invalid_return_on_death_placement_status,
)
from warhammer40k_core.engine.rules_unit_effects import rules_unit_effect_applications
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_event_candidates import runtime_event_candidate
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionContext,
    HitRollMinimumUnmodifiedSuccessContext,
    HitRollModifierContext,
    ObjectiveControlModifierContext,
    RuntimeModifierRegistry,
    SaveOptionModifierContext,
    UnitCharacteristicModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.runtime_timing_sequencing import resolve_runtime_timing_window
from warhammer40k_core.engine.saves import SaveKind, SaveOption, saving_throw_roll_spec
from warhammer40k_core.engine.sequencing import (
    SEQUENCING_DECISION_TYPE,
    SequencingRequirement,
    is_select_next_sequencing_participant_request,
    sequencing_decision_event_from_request,
)
from warhammer40k_core.engine.shooting_phase_start_hooks import ShootingPhaseStartRequestContext
from warhammer40k_core.engine.shooting_types import ShootingType
from warhammer40k_core.engine.stratagem_timing_candidates import (
    validate_pending_timing_stratagem_request,
    validate_timing_stratagem_source,
)
from warhammer40k_core.engine.stratagems import (
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemTargetProposal,
    StratagemTargetProposalPayload,
    apply_stratagem_decision,
    create_stratagem_use_decision_request,
    is_stratagem_window_decline_result,
    stratagem_decline_option,
    stratagem_selection_from_decision_result,
    stratagem_use_options_from_index,
)
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionContext
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_window_events import record_timing_window_boundary
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext
from warhammer40k_core.engine.unit_destruction_sequencing import resolve_unit_destroyed_candidates
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
from warhammer40k_core.engine.unit_rule_effects import (
    movement_model_transit_permissions_from_effects,
)
from warhammer40k_core.engine.weapon_abilities import SNAP_SHOOTING_RULE_ID
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10


@pytest.mark.parametrize(
    ("index", "detachment", "disposition", "dp"),
    [(0, MERCURIAL, "reconnaissance", 2), (1, COTERIE, "priority-assets", 3)],
)
def test_strike_force_passes_october_mfm_muster(
    index: int, detachment: str, disposition: str, dp: int
) -> None:
    config = mercurial_coterie_config()
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[index]
    army = muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
    assert army.detachment_selection.detachment_ids == (detachment,)
    assert army.force_disposition_id == disposition
    assert (
        next(
            row.detachment_point_cost
            for row in catalog.detachments
            if row.detachment_id == detachment
        )
        == dp
    )
    assert (
        calculate_mfm_army_points(
            catalog=catalog, request=request, source_package=mfm_2026_10.source_package()
        ).total_points
        == 2000
    )
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "fulgrim"
    assert sum(unit.datasheet_id == "000004088" for unit in army.units) == 2


@pytest.mark.parametrize(
    ("detachment", "stratagem", "phase", "window", "cost"),
    [
        (MERCURIAL, "000009999002", BattlePhase.FIGHT, TimingTriggerKind.DURING_PHASE, 1),
        (
            MERCURIAL,
            "000009999003",
            BattlePhase.FIGHT,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            2,
        ),
        (MERCURIAL, "000009999004", BattlePhase.MOVEMENT, TimingTriggerKind.START_PHASE, 1),
        (MERCURIAL, "000009999004", BattlePhase.MOVEMENT, TimingTriggerKind.DURING_PHASE, 1),
        (
            MERCURIAL,
            "000009999006",
            BattlePhase.SHOOTING,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
        (COTERIE, "000010015005", BattlePhase.FIGHT, TimingTriggerKind.DURING_PHASE, 1),
        (
            COTERIE,
            "000010015007",
            BattlePhase.SHOOTING,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
        (
            COTERIE,
            "000010015007",
            BattlePhase.FIGHT,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
    ],
)
def test_active_stratagem_variants_load_at_the_printed_timing(
    detachment: str,
    stratagem: str,
    phase: BattlePhase,
    window: TimingTriggerKind,
    cost: int,
    wave2_runtime: tuple[GameState, RuntimeContentBundle],
) -> None:
    state, runtime = wave2_runtime
    (army,) = (
        army
        for army in state.army_definitions
        if detachment in army.detachment_selection.detachment_ids
    )
    (record,) = (
        record
        for record in runtime.stratagem_indexes_by_player_id[army.player_id].records_for(window)
        if record.definition.stratagem_id == stratagem and record.definition.timing.phase is phase
    )
    assert record.definition.command_point_cost == cost
    assert record.definition.target_spec.required_faction_keywords == ("EMPEROR'S CHILDREN",)


@pytest.mark.parametrize("coterie", [False, True])
@pytest.mark.parametrize("accept", [False, True])
def test_fight_stratagem_grants_only_the_selected_unit_its_attack_effect(
    coterie: bool, accept: bool
) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    player, army, opponent = (
        ("player-b", "wave2-b", "wave2-a") if coterie else ("player-a", "wave2-a", "wave2-b")
    )
    label = "martial perfection" if coterie else "violent excess"
    state, runtime, descriptor = _phase_fixture(config, phase=BattlePhase.FIGHT, player_id=player)
    state.fight_phase_state = FightPhaseState.start(
        battle_round=1,
        active_player_id=player,
        policy=descriptor.fight_policy,
        engaged_at_fight_step_start_unit_ids=(),
        fights_first_registry=FightsFirstRegistry(),
    )
    _grant_cp(state, player_id=player, amount=1)
    decisions = DecisionController()
    target = f"{army}:daemon-prince-of-slaanesh"
    enemy = f"{opponent}:fulgrim"
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=player,
        trigger_kind=TimingTriggerKind.DURING_PHASE,
        timing_window_id="fight-stratagem-fixture",
        trigger_payload={"selected_to_fight_unit_instance_ids": []},
    )
    options = stratagem_use_options_from_index(
        state=state,
        index=runtime.stratagem_indexes_by_player_id[player],
        context=context,
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
    )
    (use,) = tuple(
        option
        for option in options
        if option.label.casefold().startswith(label) and target in option.option_id
    )
    assert all(enemy not in option.option_id for option in options)
    decline = stratagem_decline_option()
    request = create_stratagem_use_decision_request(
        state=state, context=context, options=(*options, decline)
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        result_id="fight-stratagem-result",
        request=request,
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id=f"ineligible:{enemy}"))

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (target,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
        assert game.command_point_total(player) == (0 if accept else 1)
        for unit_id in (target, f"{army}:fulgrim"):
            unit = rules_unit_view_by_id(state=game, unit_instance_id=unit_id)
            (model,) = unit.alive_models()
            applies = accept and unit_id == target
            if coterie:
                permissions = generic_rule_reroll_permission_contexts_for_unit(
                    state=game,
                    player_id=player,
                    unit_instance_id=unit_id,
                    model_instance_id=model.model_instance_id,
                    roll_type="attack_sequence.hit",
                    timing_window="attack_sequence.hit",
                    target_unit_instance_id=enemy,
                )
                assert bool(permissions) is applies
            else:
                profile = next(
                    item.weapon_profile
                    for item in equipped_weapon_profile_instances_for_model(
                        model=model, army_catalog=config.army_catalog
                    )
                    if item.weapon_profile.range_profile.kind is RangeProfileKind.MELEE
                )
                profile = replace(profile, keywords=(), abilities=(), ability_sources=())
                modified = runtime.runtime_modifier_registry.modified_weapon_profile(
                    WeaponProfileModifierContext(
                        state=game,
                        source_phase=BattlePhase.FIGHT,
                        attacking_unit_instance_id=unit_id,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=enemy,
                        weapon_profile=profile,
                    )
                )
                assert (WeaponKeyword.SUSTAINED_HITS in modified.keywords) is applies
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("active_player", ["player-a", "player-b"])
@pytest.mark.parametrize("accept", [False, True])
def test_embrace_the_pain_compels_only_the_engaged_model(active_player: str, accept: bool) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.FIGHT, player_id=active_player
    )
    attacking = "wave2-a:flawless-blades-2"
    selected = "wave2-b:flawless-blades-2"
    alternative = "wave2-b:flawless-blades-3"
    _replace_unit_poses(
        state,
        unit_instance_id=attacking,
        poses=(
            Pose.at(22.4, 20),
            Pose.at(27, 20),
            Pose.at(28, 18),
            Pose.at(29.5, 18),
            Pose.at(30, 19.5),
            Pose.at(31, 18),
        ),
    )
    _replace_unit_poses(
        state,
        unit_instance_id=selected,
        poses=(
            Pose.at(20, 20),
            Pose.at(19, 21.5),
            Pose.at(17.5, 21.5),
            Pose.at(15.5, 21.5),
            Pose.at(15.5, 20),
            Pose.at(17, 20),
        ),
    )
    _replace_unit_poses(
        state,
        unit_instance_id=alternative,
        poses=(
            Pose.at(24.8, 20),
            Pose.at(24.8, 22),
            Pose.at(24.8, 24),
            Pose.at(26.8, 23.5),
            Pose.at(28.8, 23.5),
            Pose.at(30.8, 23.5),
        ),
    )
    first, second, *_ = rules_unit_view_by_id(
        state=state, unit_instance_id=attacking
    ).alive_models()
    _grant_cp(state, player_id="player-b", amount=1)
    decisions = DecisionController()
    hooks = runtime.fight_phase_start_hook_registry
    prefix: list[tuple[str, str | None, str]] = []
    for _ in range(10):
        status = request_fight_phase_start_rule_if_available(
            registry=hooks,
            state=state,
            decisions=decisions,
            ruleset_descriptor=descriptor,
            army_catalog=config.army_catalog,
            runtime_modifier_registry=runtime.runtime_modifier_registry,
            battle_shock_hooks=runtime.battle_shock_hook_registry,
        )
        assert isinstance(status, LifecycleStatus)
        request = status.decision_request
        assert request is not None
        if request.decision_type == "use_stratagem":
            break
        if request.decision_type == SEQUENCING_DECISION_TYPE:
            option_id = next(
                option.option_id for option in request.options if "Euphoric Strikes" in option.label
            )
        else:
            assert (
                request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE
            )
            option_id = faction_option_id(request)
        prefix.append((request.decision_type, request.actor_id, option_id))
        response = DecisionResult.for_request(
            request=request,
            result_id=f"embrace-prefix:{request.request_id}",
            selected_option_id=option_id,
        )
        decisions.submit_result(response)
        if request.decision_type == SEQUENCING_DECISION_TYPE:
            event, payload = sequencing_decision_event_from_request(
                request=request, result=response
            )
            decisions.event_log.append(event, payload)
        else:
            assert (
                apply_fight_phase_start_result(
                    registry=hooks,
                    state=state,
                    decisions=decisions,
                    result=response,
                    battle_shock_hooks=runtime.battle_shock_hook_registry,
                    runtime_modifier_registry=runtime.runtime_modifier_registry,
                    ability_indexes_by_player_id=runtime.ability_indexes_by_player_id,
                )
                is None
            )
    else:
        raise AssertionError(f"Fight-start ordering did not reach the stratagem: {prefix!r}")
    assert request.actor_id == "player-b"
    (use,) = tuple(
        option
        for option in request.options
        if option.label.casefold().startswith("embrace the pain") and selected in option.option_id
    )
    assert all(
        "wave2-b:daemon-prince-of-slaanesh" not in option.option_id for option in request.options
    )
    qualified_use = DecisionResult.for_request(
        request=request, result_id="embrace-source-test", selected_option_id=use.option_id
    )
    selection = stratagem_selection_from_decision_result(qualified_use)
    assert selection is not None
    eligibility, definition, _, _ = selection
    assert isinstance(request.payload, dict)
    unsequenced = replace(
        request,
        payload={
            key: value for key, value in request.payload.items() if key != "timing_participant_id"
        },
    )
    with pytest.raises(GameLifecycleError, match="lacks its timing participant"):
        validate_timing_stratagem_source(
            request=unsequenced,
            record=definition,
            context=eligibility,
            events=(),
            decisions=(),
            requested_index=0,
        )
    decline = stratagem_decline_option()
    result = DecisionResult.for_request(
        request=request,
        result_id="embrace-fixture-result",
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id=f"ineligible:{attacking}"))

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        assert (
            validate_pending_timing_stratagem_request(
                decisions=controller,
                request=request,
                stratagem_indexes_by_player_id=runtime.stratagem_indexes_by_player_id,
            )
            is not None
        )
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (selected,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
        assert game.command_point_total("player-b") == (0 if accept else 1)
        scenario = battlefield_scenario_for_state(state=game)
        for model, legal in (
            (first, (selected,) if accept else (selected, alternative)),
            (second, (alternative,)),
        ):
            assert (
                _melee_target_unit_ids_for_model(
                    scenario=scenario,
                    ruleset_descriptor=descriptor,
                    unit_instance_id=attacking,
                    model_instance_id=model.model_instance_id,
                    state=game,
                    source_decision_result_id=None,
                )
                == legal
            )
            restrictions = runtime.shooting_target_restriction_hook_registry.restrictions_for(
                ShootingTargetRestrictionContext(
                    state=game,
                    player_id="player-a",
                    battle_round=1,
                    attacking_unit_instance_id=attacking,
                    target_unit_instance_id=alternative,
                    attacker_model_instance_id=model.model_instance_id,
                    shooting_type=ShootingType.NORMAL,
                )
            )
            assert any(
                restriction.violation_code == "compelled_attack_target_while_engaged"
                for restriction in restrictions
            ) is (accept and model == first)
        assert restrict_compelled_attack_targets(
            state=game,
            attacking_model_instance_id=first.model_instance_id,
            legal_target_ids=(alternative,),
        ) == (() if accept else (alternative,))
        game.battle_phase_index = game.battle_phase_sequence.index(BattlePhase.MOVEMENT)
        # Fire Overwatch uses the snap-shot target path in the next legal phase.
        snap_restrictions = runtime.shooting_target_restriction_hook_registry.restrictions_for(
            ShootingTargetRestrictionContext(
                state=game,
                player_id="player-a",
                battle_round=1,
                attacking_unit_instance_id=attacking,
                target_unit_instance_id=alternative,
                attacker_model_instance_id=first.model_instance_id,
                shooting_type=ShootingType.SNAP,
            )
        )
        assert not snap_restrictions
        assert not hit_roll(
            raw=4, mode="overwatch", status="minimum_unmodified_hit_success"
        ).successful
        assert hit_roll(
            raw=4, mode="overwatch", status="minimum_unmodified_hit_success", explicit_snap=True
        ).successful
        assert restrict_compelled_attack_targets(
            state=game,
            attacking_model_instance_id=first.model_instance_id,
            legal_target_ids=(selected, alternative),
        ) == (selected, alternative)
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


def test_embrace_the_pain_native_fight_and_fire_overwatch_declarations() -> None:
    config = mercurial_coterie_config()
    state, _, descriptor = _phase_fixture(
        config, phase=BattlePhase.FIGHT, player_id="player-b", with_mission=True
    )
    shooter = "wave2-a:daemon-prince-of-slaanesh"
    compelled = "wave2-b:flawless-blades-2"
    alternative = "wave2-b:fulgrim"
    for unit_id, x in ((shooter, 22), (alternative, 26)):
        _replace_unit_poses(state, unit_instance_id=unit_id, poses=(Pose.at(x, 30),))
    _replace_unit_poses(
        state,
        unit_instance_id=compelled,
        poses=tuple(Pose.at(19.5 - index * 1.8, 30) for index in range(6)),
    )
    _grant_cp(state, player_id="player-b", amount=1)
    _grant_cp(state, player_id="player-a", amount=1)
    (model,) = rules_unit_view_by_id(state=state, unit_instance_id=shooter).alive_models()
    assert {compelled, alternative} <= set(
        _melee_target_unit_ids_for_model(
            scenario=battlefield_scenario_for_state(state=state),
            ruleset_descriptor=descriptor,
            unit_instance_id=shooter,
            model_instance_id=model.model_instance_id,
            state=state,
            source_decision_result_id=None,
        )
    )
    fight = _native_coterie_session(config, state)
    movement = _submit_coterie_fight_declaration(fight, shooter, compelled, alternative)
    movement.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_end(
            battle_round=1, phase=BattlePhase.FIGHT, player_id="player-b"
        )
    )
    movement.battle_round = 2
    movement.active_player_id = "player-b"
    movement.battle_phase_index = movement.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    movement.fight_phase_state = None
    _replace_unit_poses(
        movement,
        unit_instance_id=compelled,
        poses=tuple(Pose.at(29 + index * 1.8, 29) for index in range(6)),
    )
    _replace_unit_poses(movement, unit_instance_id=alternative, poses=(Pose.at(18, 37),))
    overwatch = _native_coterie_session(config, movement)
    _submit_coterie_overwatch_declaration(overwatch, shooter, compelled, alternative)


def _native_coterie_session(config: GameConfig, state: GameState) -> LocalGameSession:
    lifecycle = GameLifecycle()
    lifecycle.start(config)
    lifecycle.state = state
    lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    record_current_turn_start_evidence_for_fixture(
        state=state, event_log=lifecycle.decision_controller.event_log
    )
    return LocalGameSession(lifecycle=lifecycle)


def _submit_coterie_fight_declaration(
    session: LocalGameSession, shooter: str, compelled: str, alternative: str
) -> GameState:
    status = session.advance_until_decision_or_terminal()
    trace: list[tuple[str, str | None, str]] = []
    payload: JsonValue
    for _ in range(36):
        request = status.decision_request
        assert request is not None, status.to_payload()
        kind = request.decision_type
        if kind == "submit_melee_declaration":
            assert isinstance(request.payload, dict)
            proposal = cast(dict[str, JsonValue], request.payload["proposal_request"])
            if proposal["unit_instance_id"] == shooter:
                break
            payload = _complete_fixture_melee_declaration(request)
        elif kind == "submit_movement_proposal":
            payload = move_payload(request)
        elif kind == SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE:
            payload = {"submission_kind": kind, "quantity": 0}
        elif kind == "submit_stratagem_target_proposal":
            assert isinstance(request.payload, dict)
            stratagem = StratagemTargetProposal.from_payload(
                cast(StratagemTargetProposalPayload, request.payload["proposal_request"])
            )
            trace.append((kind, request.actor_id, stratagem.stratagem_id))
            payload = (
                validate_json_value(
                    {
                        "proposal": stratagem.with_binding(
                            StratagemTargetBinding(
                                StratagemTargetKind.FRIENDLY_UNIT, "player-b", compelled
                            )
                        ).to_payload()
                    }
                )
                if stratagem.stratagem_id == "000010015004"
                else {"submission_kind": "decline_stratagem_window"}
            )
        else:
            assert request.options[0].option_id != PARAMETERIZED_DECISION_OPTION_ID, kind
            if kind == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE:
                option_id = faction_option_id(request)
            elif kind == SEQUENCING_DECISION_TYPE:
                option_id = next(
                    (
                        option.option_id
                        for option in request.options
                        if "Euphoric Strikes" in option.label
                    ),
                    request.options[0].option_id,
                )
            else:
                preferred = next(
                    (
                        option
                        for option in request.options
                        if (
                            option.label.casefold().startswith("embrace the pain")
                            and compelled in option.option_id
                        )
                        or (
                            isinstance(option.payload, dict)
                            and option.payload.get("unit_instance_id") == shooter
                            and option.payload.get("fight_type") == "normal"
                        )
                    ),
                    None,
                )
                if preferred is None:
                    preferred = next(
                        (
                            option
                            for option in request.options
                            if "decline" in option.option_id or "pass" in option.option_id
                        ),
                        request.options[0],
                    )
                option_id = preferred.option_id
            trace.append((kind, request.actor_id, option_id))
            status = session.submit_option(
                request_id=request.request_id,
                option_id=option_id,
                result_id=f"use:{request.request_id}",
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
            continue
        trace.append((kind, request.actor_id, str(request.request_id)))
        status = session.submit_parameterized_payload(
            request_id=request.request_id, payload=payload, result_id=f"skip:{request.request_id}"
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    else:
        raise AssertionError(f"Compelled model did not reach melee declaration: {trace!r}")
    state = session.lifecycle.state
    assert state is not None
    assert any(
        use.stratagem_id == "000010015004" and use.targeted_unit_instance_ids == (compelled,)
        for use in state.stratagem_use_records
    ), "\n".join(str(entry) for entry in trace)
    assert all(
        row["engaged_target_unit_instance_ids"] == [compelled] for row in weapon_rows(request)
    ), (trace, weapon_rows(request))
    payload = cast(dict[str, JsonValue], melee_payload(request))
    allocation = cast(
        list[dict[str, JsonValue]],
        cast(list[dict[str, JsonValue]], payload["declarations"])[0]["target_allocations"],
    )
    assert allocation == [{"target_unit_instance_id": compelled}]
    invalid_payload = deepcopy(payload)
    invalid_allocation = cast(
        list[dict[str, JsonValue]],
        cast(list[dict[str, JsonValue]], invalid_payload["declarations"])[0]["target_allocations"],
    )
    invalid_allocation[0]["target_unit_instance_id"] = alternative
    before = session.lifecycle.to_payload()
    rejected = session.submit_parameterized_payload(
        request_id=request.request_id, payload=invalid_payload, result_id="invalid-compelled-target"
    )
    assert rejected.status_kind is LifecycleStatusKind.INVALID
    assert session.lifecycle.to_payload() == before
    checkpoint = GameState.from_payload(state.to_payload())
    accepted = session.submit_parameterized_payload(
        request_id=request.request_id, payload=payload, result_id="legal-compelled-target"
    )
    assert accepted.status_kind is not LifecycleStatusKind.INVALID, accepted.to_payload()
    assert any(
        event.event_type == "melee_declaration_accepted"
        and isinstance(event.payload, dict)
        and event.payload.get("result_id") == "legal-compelled-target"
        for event in session.lifecycle.decision_controller.event_log.records
    )
    return checkpoint


def _complete_fixture_melee_declaration(request: DecisionRequest) -> JsonValue:
    payload = cast(dict[str, JsonValue], melee_payload(request, attack=False))
    by_model: dict[str, dict[str, JsonValue]] = {}
    for row in weapon_rows(request):
        targets = cast(list[str], row["engaged_target_unit_instance_ids"])
        if not targets:
            continue
        by_model.setdefault(
            cast(str, row["model_instance_id"]),
            {
                "attacker_model_instance_id": row["model_instance_id"],
                "wargear_id": row["wargear_id"],
                "weapon_profile_id": row["weapon_profile_id"],
                "weapon_instance_id": row["weapon_instance_id"],
                "selected_weapon_ability_ids": [],
                "target_allocations": [{"target_unit_instance_id": targets[0]}],
            },
        )
    payload["declarations"] = list(by_model.values())
    return payload


def _submit_coterie_overwatch_declaration(
    session: LocalGameSession, shooter: str, compelled: str, alternative: str
) -> None:
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    state.movement_phase_state = MovementPhaseState(
        battle_round=state.battle_round,
        active_player_id="player-b",
        move_units_completed=True,
        selected_unit_ids=(compelled,),
        moved_unit_ids=(compelled,),
    )
    append_authenticated_normal_move(
        state=state,
        decisions=lifecycle.decision_controller,
        unit_instance_id=compelled,
        suffix="coterie-overwatch",
        pose_transform=lambda pose: Pose.at(pose.position.x + 0.1, pose.position.y),
    )
    reaction = session.advance_until_decision_or_terminal().decision_request
    assert reaction is not None
    assert reaction.decision_type == "use_stratagem"
    assert any("dark vigour" in option.label.casefold() for option in reaction.options)
    status = session.submit_option(
        request_id=reaction.request_id,
        option_id=stratagem_decline_option().option_id,
        result_id="coterie-decline-dark-vigour",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    request = pending_overwatch(session)
    assert isinstance(request.payload, dict)
    proposal = StratagemTargetProposal.from_payload(
        cast(StratagemTargetProposalPayload, request.payload["proposal_request"])
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="coterie-use-overwatch",
        payload=validate_json_value(
            {
                "proposal": proposal.with_binding(
                    StratagemTargetBinding(StratagemTargetKind.FRIENDLY_UNIT, "player-a", shooter)
                ).to_payload()
            }
        ),
    )
    declaration = status.decision_request
    assert declaration is not None, status.to_payload()
    assert declaration.decision_type == "submit_shooting_declaration"
    payload = cast(
        dict[str, JsonValue],
        shooting_payload(declaration, weapon_rows(declaration)[:1], [alternative]),
    )
    (weapon,) = cast(list[dict[str, JsonValue]], payload["declarations"])
    weapon["shooting_type"] = "snap"
    status = session.submit_parameterized_payload(
        request_id=declaration.request_id, payload=payload, result_id="coterie-snap-at-alternative"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    (event,) = tuple(
        event
        for event in lifecycle.decision_controller.event_log.records
        if event.event_type == "out_of_phase_shooting_declaration_accepted"
    )
    assert isinstance(event.payload, dict)
    pools = cast(list[dict[str, JsonValue]], event.payload["attack_pools"])
    assert pools
    assert all(pool["target_unit_instance_id"] == alternative for pool in pools)
    assert all(pool["shooting_type"] == "snap" for pool in pools)
    assert state.command_point_total("player-a") == 0


@pytest.mark.parametrize(
    ("stratagem", "phase", "cost"),
    [
        ("combat stimms", BattlePhase.FIGHT, 2),
        ("capricious reactions", BattlePhase.SHOOTING, 1),
        ("armour of abhorrence", BattlePhase.SHOOTING, 1),
        ("armour of abhorrence", BattlePhase.FIGHT, 1),
    ],
)
@pytest.mark.parametrize("accept", [False, True])
def test_defensive_stratagem_affects_the_printed_roll_or_characteristic(
    stratagem: str,
    phase: BattlePhase,
    cost: int,
    accept: bool,
) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    armour = stratagem == "armour of abhorrence"
    attacker, defender = ("player-a", "player-b") if armour else ("player-b", "player-a")
    state, runtime, descriptor = _phase_fixture(config, phase=phase, player_id=attacker)
    decisions = DecisionController()
    _grant_cp(state, player_id=defender, amount=cost)
    source_id = f"wave2-{attacker[-1]}:daemon-prince-of-slaanesh"
    other_attacker_id = f"wave2-{attacker[-1]}:fulgrim"
    target_id = f"wave2-{defender[-1]}:flawless-blades-2"
    unselected_id = f"wave2-{defender[-1]}:flawless-blades-3"
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=defender,
        trigger_kind=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
        timing_window_id="defence-stratagem-fixture",
        trigger_payload={
            "selected_target_unit_instance_ids": [target_id],
            "attacking_unit_instance_id": source_id,
            "attacking_player_id": attacker,
            "attack_sequence_id": "defence-attack",
        },
    )
    options = stratagem_use_options_from_index(
        state=state,
        index=runtime.stratagem_indexes_by_player_id[defender],
        context=context,
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
    )
    (use,) = tuple(
        option
        for option in options
        if option.label.casefold().startswith(stratagem) and target_id in option.option_id
    )
    assert all(unselected_id not in option.option_id for option in options)
    decline = stratagem_decline_option()
    request = create_stratagem_use_decision_request(
        state=state, context=context, options=(*options, decline)
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        request=request,
        result_id="defence-stratagem-choice",
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id=f"ineligible:{unselected_id}"))
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (target_id,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
        assert game.command_point_total(defender) == (0 if accept else cost)
        registry = runtime.runtime_modifier_registry
        for attacking, target in (
            (source_id, target_id),
            (source_id, unselected_id),
            (other_attacker_id, target_id),
        ):
            (model,) = rules_unit_view_by_id(state=game, unit_instance_id=attacking).alive_models()
            profile = next(
                item.weapon_profile
                for item in equipped_weapon_profile_instances_for_model(
                    model=model, army_catalog=config.army_catalog
                )
                if (item.weapon_profile.range_profile.kind is RangeProfileKind.MELEE)
                == (phase is BattlePhase.FIGHT)
            )
            applies = accept and target == target_id and (not armour or attacking == source_id)
            if armour:
                (save,) = registry.modified_save_options(
                    SaveOptionModifierContext(
                        state=game,
                        target_unit_instance_id=target,
                        save_options=(SaveOption(SaveKind.ARMOUR, 5, 3, -2),),
                        source_phase=phase,
                        attacking_unit_instance_id=attacking,
                        attacker_model_instance_id=model.model_instance_id,
                        weapon_profile=profile,
                    )
                )
                assert save.armor_penetration == (-1 if applies else -2)
            elif phase is BattlePhase.FIGHT:
                modifiers = registry.wound_roll_modifiers(
                    WoundRollModifierContext(
                        state=game,
                        source_phase=phase,
                        attacking_unit_instance_id=attacking,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=target,
                        weapon_profile=profile,
                        strength=8,
                        toughness=4,
                    )
                )
                assert sum(modifier.operand for modifier in modifiers) == (-1 if applies else 0)
            else:
                modifiers = registry.hit_roll_modifiers(
                    HitRollModifierContext(
                        state=game,
                        source_phase=phase,
                        attacking_unit_instance_id=attacking,
                        attacker_model_instance_id=model.model_instance_id,
                        target_unit_instance_id=target,
                        weapon_profile=profile,
                    )
                )
                assert sum(modifier.operand for modifier in modifiers) == (-1 if applies else 0)
        effects = tuple(game.persisting_effects)
        assert not generic_attack_sequence_expiration_ids(
            effects=effects,
            sequence_id="unrelated-attack",
        )
        assert bool(
            generic_attack_sequence_expiration_ids(
                effects=effects,
                sequence_id="defence-attack",
            )
        ) is (armour and accept)
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


def test_mercurial_redeploy_and_movement_enhancements_have_live_consumers() -> None:
    config = mercurial_coterie_config()
    state, runtime, _ = _phase_fixture(config, phase=BattlePhase.MOVEMENT, player_id="player-a")
    apply_enhancement_effects(
        state=state, registry=runtime.enhancement_effect_registry, decisions=DecisionController()
    )
    restored = GameState.from_payload(state.to_payload())
    for game in (state, restored):
        (redeploy,) = available_catalog_redeploy_permissions(state=game, player_id="player-a")
        assert redeploy.source_unit_instance_id == "wave2-a:lord-kakophonist-1"
        assert redeploy.maximum_units == 2
        assert redeploy.allow_strategic_reserves
        assert redeploy.ignore_strategic_reserves_limit
        assert not available_catalog_redeploy_permissions(state=game, player_id="player-b")
        for source_id, applies in (
            ("wave2-a:lord-exultant", True),
            ("wave2-a:lord-kakophonist-1", False),
        ):
            effects = tuple(item.effect for item in rules_unit_effect_applications(game, source_id))
            for mode in ("normal", "advance", "fall_back", "charge"):
                permissions = movement_model_transit_permissions_from_effects(
                    effects,
                    owner_player_id="player-a",
                    movement_mode=mode,
                    model_allegiance="enemy",
                )
                if applies and mode != "charge":
                    (permission,) = permissions
                    assert permission.enemy_engagement_range_transit
                    assert not permission.enemy_engagement_range_end_allowed
                    assert permission.desperate_escape_tests_auto_passed
                else:
                    assert not permissions


@pytest.mark.parametrize("target_state", ["full", "below_starting", "below_half"])
def test_mercurial_attack_enhancements_reach_the_native_dice_modifiers(target_state: str) -> None:
    config = mercurial_coterie_config(
        mercurial_assignments=(
            ("daemon-prince-of-slaanesh", "steeped-in-suffering"),
            ("lord-kakophonist-1", "intoxicating-musk"),
        ),
        mercurial_omitted_unit_ids=("maulerfiend",),
    )
    assert config.army_catalog is not None
    state, runtime, _ = _phase_fixture(config, phase=BattlePhase.FIGHT, player_id="player-a")
    apply_enhancement_effects(
        state=state, registry=runtime.enhancement_effect_registry, decisions=DecisionController()
    )
    mercurial = "wave2-a:daemon-prince-of-slaanesh"
    defender = "wave2-b:daemon-prince-of-slaanesh"
    (model,) = rules_unit_view_by_id(state=state, unit_instance_id=defender).alive_models()
    if target_state != "full":
        apply_damage_to_model(
            state=state,
            target_unit_instance_id=defender,
            model_instance_id=model.model_instance_id,
            damage=1 if target_state == "below_starting" else model.current_wounds - 1,
            damage_kind=DamageKind.NORMAL,
        )
    registry = runtime.runtime_modifier_registry
    for game in (state, GameState.from_payload(state.to_payload())):
        for attacker, victim, strength, expected in (
            (
                mercurial,
                defender,
                6,
                (int(target_state != "full"), int(target_state == "below_half")),
            ),
            (defender, "wave2-a:lord-kakophonist-1", 6, (0, -1)),
            (defender, "wave2-a:lord-kakophonist-1", 4, (0, 0)),
        ):
            (source,) = rules_unit_view_by_id(state=game, unit_instance_id=attacker).alive_models()
            victim = rules_unit_view_by_id(state=game, unit_instance_id=victim).unit_instance_id
            profile = next(
                weapon.weapon_profile
                for weapon in equipped_weapon_profile_instances_for_model(
                    model=source, army_catalog=config.army_catalog
                )
                if weapon.weapon_profile.range_profile.kind is RangeProfileKind.MELEE
            )
            hit = registry.hit_roll_modifiers(
                HitRollModifierContext(
                    state=game,
                    attacking_unit_instance_id=attacker,
                    attacker_model_instance_id=source.model_instance_id,
                    target_unit_instance_id=victim,
                    weapon_profile=profile,
                    source_phase=BattlePhase.FIGHT,
                )
            )
            wound = registry.wound_roll_modifiers(
                WoundRollModifierContext(
                    state=game,
                    source_phase=BattlePhase.FIGHT,
                    attacking_unit_instance_id=attacker,
                    attacker_model_instance_id=source.model_instance_id,
                    target_unit_instance_id=victim,
                    weapon_profile=profile,
                    strength=strength,
                    toughness=4,
                )
            )
            assert (
                sum(modifier.operand for modifier in hit),
                sum(modifier.operand for modifier in wound),
            ) == expected


@pytest.fixture(scope="module")
def wave2_runtime() -> tuple[GameState, RuntimeContentBundle]:
    config = mercurial_coterie_config()
    state = GameState.from_config(config)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    return state, build_runtime_content_bundle_for_armies(config=config, armies=armies)


@pytest.mark.parametrize(
    ("noise_unit", "operand"), [("noise-marines-1", -1), ("noise-marines-2", 0)]
)
def test_dark_glory_leadership_stays_with_the_assigned_leader(
    noise_unit: str, operand: int, wave2_runtime: tuple[GameState, RuntimeContentBundle]
) -> None:
    state, runtime = wave2_runtime
    army = state.army_definition_for_player("player-b")
    assert army is not None
    group = next(
        group
        for group in army.attached_units
        if group.bodyguard_unit_instance_id == f"{army.army_id}:{noise_unit}"
    )
    (leader_id,) = group.leader_unit_instance_ids
    (leader,) = army.unit_by_id(leader_id).own_models
    for bodyguard_alive in (True, False):
        unit_id = group.attached_unit_instance_id if bodyguard_alive else leader_id
        modifiers = runtime.runtime_modifier_registry.unit_characteristic_operations(
            UnitCharacteristicModifierContext(
                state=state,
                unit_instance_id=unit_id,
                characteristic=Characteristic.LEADERSHIP,
                base_value=6,
                current_value=6,
            )
        )
        assert sum(int(modifier.operand) for modifier in modifiers) == operand
        objective_control = runtime.runtime_modifier_registry.objective_control_operations(
            ObjectiveControlModifierContext(
                state=state,
                unit_instance_id=unit_id,
                model_instance_id=leader.model_instance_id,
                base_objective_control=1,
                current_objective_control=1,
            ),
            value=CharacteristicValue(Characteristic.OBJECTIVE_CONTROL, 1, 1, 1),
        )
        assert sum(int(modifier.operand) for modifier in objective_control) == -operand
        if bodyguard_alive:
            for model in army.unit_by_id(group.bodyguard_unit_instance_id).own_models:
                destroy_model_by_rule(
                    state=state,
                    model_instance_id=model.model_instance_id,
                    remove_from_battlefield=False,
                )


@pytest.mark.parametrize("battle_shocked", [False, True])
def test_mortal_pain_uses_bearer_geometry_and_resumes_the_native_selection(
    battle_shocked: bool,
) -> None:
    config = mercurial_coterie_config(
        coterie_assignments=(("lord-kakophonist-1", "pledge-of-mortal-pain"),)
    )
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config,
        phase=BattlePhase.SHOOTING,
        player_id="player-b",
        private_rng_seed=("c7" if battle_shocked else "01") * 32,
    )
    target_id = "wave2-a:maulerfiend"
    _replace_unit_poses(
        state, unit_instance_id="wave2-b:lord-kakophonist-1", poses=(Pose.at(28, 21),)
    )
    _replace_unit_poses(state, unit_instance_id=target_id, poses=(Pose.at(21, 21),))
    _replace_unit_poses(state, unit_instance_id="wave2-a:fulgrim", poses=(Pose.at(45, 21),))
    (model_before,) = state.army_definitions[0].unit_by_id(target_id).own_models
    if battle_shocked:
        state.replace_battle_shock_state(
            (
                [target_id],
                [
                    BattleShockedUnitState(
                        player_id="player-a",
                        unit_instance_id=target_id,
                        model_instance_ids=(model_before.model_instance_id,),
                        source_result_id="mortal-pain-fixture-failed-shock",
                        battle_round_started=1,
                    )
                ],
            )
        )

    handler = ShootingPhaseHandler(
        ruleset_descriptor=descriptor,
        army_catalog=config.army_catalog,
        ability_indexes_by_player_id=runtime.ability_indexes_by_player_id,
        shooting_phase_start_hooks=runtime.shooting_phase_start_hook_registry,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    decisions = DecisionController()
    status = handler.begin_phase(state=state, decisions=decisions)
    request = status.decision_request
    assert request is not None
    assert isinstance(request.payload, dict)
    assert request.payload["hook_id"] == mortal_pain.HOOK_ID
    valid = DecisionResult.for_request(
        result_id="mortal-pain-test-result",
        request=request,
        selected_option_id=f"target:{target_id}",
    )
    for invalid_option in ("target:wave2-a:fulgrim", "decline"):
        invalid = replace(valid, selected_option_id=invalid_option)
        assert (
            handler.invalid_shooting_phase_start_faction_rule_status(
                state=state, request=request, result=invalid, decisions=decisions
            )
            is not None
        )

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        assert (
            handler.invalid_shooting_phase_start_faction_rule_status(
                state=game, request=request, result=valid, decisions=controller
            )
            is None
        )
        controller.submit_result(valid)
        assert handler.apply_decision(state=game, result=valid, decisions=controller) is None
        assert (
            handler.shooting_phase_start_hooks.next_request_for(
                ShootingPhaseStartRequestContext(
                    state=game,
                    decisions=controller,
                    ruleset_descriptor=descriptor,
                    army_catalog=config.army_catalog,
                    shooting_target_restriction_hooks=handler.shooting_target_restriction_hooks,
                    runtime_modifier_registry=runtime.runtime_modifier_registry,
                )
            )
            is None
        )
        (event,) = (
            record
            for record in controller.event_log.records
            if record.event_type == mortal_pain.TEST_EVENT
        )
        assert isinstance(event.payload, dict)
        roll = event.payload["roll"]
        assert isinstance(roll, dict)
        unmodified = roll["unmodified"]
        assert isinstance(unmodified, dict)
        assert isinstance(unmodified["value"], int)
        assert roll["final_value"] == unmodified["value"] - (2 if battle_shocked else 0)
        (model_after,) = game.army_definitions[0].unit_by_id(target_id).own_models
        assert event.payload["passed"] is not battle_shocked, event.payload
        expected_damage = 3 if battle_shocked else 0
        assert model_after.current_wounds == model_before.current_wounds - expected_damage
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("accept", [False, True])
def test_honour_the_prince_sets_only_the_selected_units_advance(accept: bool) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.MOVEMENT, player_id="player-a"
    )
    state.movement_phase_state = MovementPhaseState(battle_round=1, active_player_id="player-a")
    _grant_cp(state, player_id="player-a", amount=1)
    decisions = DecisionController()
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="player-a",
        trigger_kind=TimingTriggerKind.DURING_PHASE,
        timing_window_id="honour-the-prince-fixture",
    )
    options = stratagem_use_options_from_index(
        state=state,
        index=runtime.stratagem_indexes_by_player_id["player-a"],
        context=context,
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
    )
    target = "wave2-a:flawless-blades-2"
    (use,) = tuple(
        option
        for option in options
        if option.label.casefold().startswith("honour the prince") and target in option.option_id
    )
    decline = stratagem_decline_option()
    request = create_stratagem_use_decision_request(
        state=state, context=context, options=(*options, decline)
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        result_id="honour-the-prince-result",
        request=request,
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id="invalid-enemy-target"))

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (target,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
            assert not game.stratagem_use_records
        assert game.command_point_total("player-a") == (0 if accept else 1)
        advance = AdvanceMoveContext(
            state=game,
            player_id="player-a",
            battle_round=1,
            unit_instance_id=target,
            movement_phase_action="advance",
            movement_request_id="fixture-advance-request",
            movement_result_id="fixture-advance-result",
        )
        grants = runtime.advance_move_hook_registry.grants_for(advance)
        actual = tuple(grant.fixed_advance_inches for grant in grants if grant.automatic)
        assert actual == ((6,) if accept else ())
        for ineligible in (
            replace(advance, movement_phase_action="normal_move"),
            replace(advance, unit_instance_id="wave2-a:flawless-blades-3"),
        ):
            assert all(
                grant.fixed_advance_inches is None
                for grant in runtime.advance_move_hook_registry.grants_for(ineligible)
            )
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize(
    ("phase", "active_player_id", "accept"),
    [
        (BattlePhase.SHOOTING, "player-a", False),
        (BattlePhase.SHOOTING, "player-b", False),
        (BattlePhase.SHOOTING, "player-b", True),
        (BattlePhase.FIGHT, "player-a", True),
    ],
)
def test_unbound_arrogance_is_paid_by_the_unit_that_destroys_the_enemy(
    phase: BattlePhase, active_player_id: str, accept: bool
) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=phase, player_id=active_player_id, private_rng_seed="01" * 32
    )
    decisions = DecisionController()
    _grant_cp(state, player_id="player-b", amount=2)
    friendly_id = "wave2-b:fulgrim"
    target_id = "wave2-a:daemon-prince-of-slaanesh"
    _replace_unit_poses(state, unit_instance_id=target_id, poses=(Pose.at(45, 35),))
    (source,) = rules_unit_view_by_id(state=state, unit_instance_id=friendly_id).alive_models()
    (target,) = rules_unit_view_by_id(state=state, unit_instance_id=target_id).alive_models()
    event = destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=target.model_instance_id,
        destroying_player_id="player-b",
        source_unit_id=friendly_id,
        source_model_id=source.model_instance_id,
    )
    assert isinstance(event.payload, dict)
    context = UnitDestroyedContext(
        state=state,
        decisions=decisions,
        completed_phase=phase,
        model_destroyed_event_id=event.event_id,
        model_destroyed_payload=event.payload,
        destroying_player_id="player-b",
        destroyed_unit_instance_id=target_id,
        destroyed_player_id="player-a",
        sequencing_active_player_id=active_player_id,
    )
    registry = runtime.unit_destroyed_hook_registry
    status = resolve_unit_destroyed_candidates(context=context, registry=registry)
    if phase is BattlePhase.SHOOTING and active_player_id == "player-a":
        assert status is None
        return

    assert status is not None
    request = status.decision_request
    assert request is not None
    (use,) = tuple(option for option in request.options if friendly_id in option.option_id)
    decline = stratagem_decline_option()
    result = DecisionResult.for_request(
        result_id="unbound-arrogance-result",
        request=request,
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id="invalid-uncredited-unit"))

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (friendly_id,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
            assert not game.stratagem_use_records
        assert game.command_point_total("player-b") == (1 if accept else 2)
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("active_player_id", ["player-a", "player-b"])
@pytest.mark.parametrize("accept", [False, True])
def test_unshakeable_opponents_grants_only_selected_units_attack_permissions(
    active_player_id: str, accept: bool
) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.COMMAND, player_id=active_player_id
    )
    decisions = DecisionController()
    _grant_cp(state, player_id="player-b", amount=1)
    status = resolve_command_stratagems(
        state=state,
        decisions=decisions,
        index=runtime.stratagem_indexes_by_player_id["player-b"],
        costs=runtime.stratagem_cost_modifier_registry,
    )
    assert status is not None
    assert status.decision_request is not None
    request = status.decision_request
    assert request.actor_id == "player-b"
    selected_unit = "wave2-b:fulgrim"
    (use,) = tuple(
        option
        for option in request.options
        if "unshakeable opponents" in option.label.casefold() and selected_unit in option.option_id
    )
    decline = stratagem_decline_option()
    result = DecisionResult.for_request(
        result_id="unshakeable-opponents-result",
        request=request,
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id="invalid-enemy-target"))

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (selected_unit,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
            assert not game.stratagem_use_records
        assert game.command_point_total("player-b") == (0 if accept else 1)
        game.battle_phase_index = game.battle_phase_sequence.index(BattlePhase.FIGHT)
        for unit_id in (selected_unit, "wave2-b:daemon-prince-of-slaanesh"):
            affects_attacks = unit_id == selected_unit and accept
            (model,) = rules_unit_view_by_id(state=game, unit_instance_id=unit_id).alive_models()
            equipped = equipped_weapon_profile_instances_for_model(
                model=model, army_catalog=config.army_catalog
            )
            weapon_profile = equipped[0].weapon_profile
            attack = ModifierPermissionAttackContext(
                attacking_unit_instance_id=unit_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id="wave2-a:fulgrim",
                subject_role="attacker",
                source_phase=BattlePhase.FIGHT,
                weapon_profile=weapon_profile,
                attack_strength=None,
                target_toughness=None,
            )
            for kind in (
                ModifierIgnoreKind.BALLISTIC_SKILL_CHARACTERISTIC,
                ModifierIgnoreKind.WEAPON_SKILL_CHARACTERISTIC,
                ModifierIgnoreKind.HIT_ROLL,
                ModifierIgnoreKind.WOUND_ROLL,
                ModifierIgnoreKind.DAMAGE_CHARACTERISTIC,
            ):
                permissions = modifier_ignore_permissions_for_subject(
                    state=game,
                    ability_index=runtime.ability_indexes_by_player_id["player-b"],
                    unit_instance_id=unit_id,
                    kind=kind,
                    model_instance_id=model.model_instance_id,
                    weapon_profile_id=weapon_profile.profile_id,
                    attack_context=attack,
                )
                assert bool(permissions) == (
                    affects_attacks and kind is not ModifierIgnoreKind.DAMAGE_CHARACTERISTIC
                )
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize(
    ("action", "accept"),
    [("normal_move", True), ("advance", False), ("fall_back", True), ("set_up", False)],
)
def test_dark_vigour_opens_only_for_an_enemy_move_and_grants_six_inches(
    action: str, accept: bool
) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.MOVEMENT, player_id="player-b"
    )
    state.movement_phase_state = MovementPhaseState(battle_round=1, active_player_id="player-b")
    _grant_cp(state, player_id="player-a", amount=1)
    decisions = DecisionController()
    friendly_id = "wave2-a:daemon-prince-of-slaanesh"
    enemy_id = "wave2-b:fulgrim"
    excluded_id = "wave2-a:maulerfiend"
    _replace_unit_poses(state, unit_instance_id=friendly_id, poses=(Pose.at(18, 35),))
    _replace_unit_poses(state, unit_instance_id=enemy_id, poses=(Pose.at(25, 35),))
    _replace_unit_poses(state, unit_instance_id=excluded_id, poses=(Pose.at(23, 41),))
    source = decisions.event_log.append(
        "fixture_move_completed", {"unit_instance_id": enemy_id, "action": action}
    )
    assert isinstance(source.payload, dict)
    context = UnitMoveCompletedContext(
        state=state,
        decisions=decisions,
        ruleset_descriptor=descriptor,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
        completed_phase=BattlePhase.MOVEMENT,
        trigger_event_id=source.event_id,
        trigger_event_payload=source.payload,
        triggering_unit_instance_id=enemy_id,
        triggering_player_id="player-b",
        movement_action=action,
    )
    discover = partial(
        enemy_move_range_stratagem_candidates,
        stratagem_index=runtime.stratagem_indexes_by_player_id["player-a"],
        cost_modifiers=runtime.stratagem_cost_modifier_registry,
    )
    candidates = discover(context)
    if action == "set_up":
        assert candidates == ()
        return
    (candidate,) = candidates
    status = candidate.activate()
    assert isinstance(status, LifecycleStatus)
    request = status.decision_request
    assert request is not None
    assert all(excluded_id not in option.option_id for option in request.options)
    (use,) = tuple(option for option in request.options if friendly_id in option.option_id)
    result = DecisionResult.for_request(
        result_id="dark-vigour-result",
        request=request,
        selected_option_id=use.option_id if accept else stratagem_decline_option().option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id=f"forbidden:{excluded_id}"))
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (friendly_id,)
            assert record.effects_resolved
            (movement,) = controller.queue.pending_requests
            assert isinstance(movement.payload, dict)
            evidence = movement.payload["descriptor"]
            assert isinstance(evidence, dict)
            assert evidence["max_distance_inches"] == 6.0
            assert not any(
                event.event_type == "dice_rolled" for event in controller.event_log.records
            )
        else:
            assert is_stratagem_window_decline_result(result)
            assert not game.stratagem_use_records
        assert game.command_point_total("player-a") == (0 if accept else 1)
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize(
    ("active_player_id", "accept"),
    [("player-a", False), ("player-b", False), ("player-b", True)],
)
def test_cruel_raiders_uses_opponents_fight_boundary_and_places_reserve(
    active_player_id: str, accept: bool
) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.FIGHT, player_id=active_player_id
    )
    decisions = DecisionController()
    _grant_cp(state, player_id="player-a", amount=1)
    policy = descriptor.fight_policy
    state.fight_phase_state = FightPhaseState.start(
        battle_round=1,
        active_player_id=active_player_id,
        policy=policy,
        engaged_at_fight_step_start_unit_ids=(),
        fights_first_registry=FightsFirstRegistry(),
    ).with_current_step(current_step=FightPhaseStepKind.END, policy=policy)
    target = "wave2-a:daemon-prince-of-slaanesh"
    near_enemy = "wave2-a:fulgrim"
    away_from_edge = "wave2-a:maulerfiend"
    _replace_unit_poses(state, unit_instance_id=target, poses=(Pose.at(5, 20),))
    _replace_unit_poses(state, unit_instance_id=near_enemy, poses=(Pose.at(5, 38),))
    _replace_unit_poses(state, unit_instance_id=away_from_edge, poses=(Pose.at(24, 30),))
    _replace_unit_poses(state, unit_instance_id="wave2-b:fulgrim", poses=(Pose.at(5, 41),))
    context = TurnEndRequestContext(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.FIGHT,
        trigger_kind=TimingTriggerKind.END_PHASE,
        ruleset_descriptor=descriptor,
        army_catalog=config.army_catalog,
    )
    status = resolve_boundary_candidates(
        state=state,
        decisions=decisions,
        trigger_kind=TimingTriggerKind.END_PHASE,
        discover=partial(runtime.turn_end_hook_registry.candidates_for, context),
    )
    if active_player_id == "player-a":
        assert status is None
        return

    assert isinstance(status, LifecycleStatus)
    request = status.decision_request
    assert request is not None
    assert all(
        near_enemy not in option.option_id and away_from_edge not in option.option_id
        for option in request.options
    )
    (use,) = tuple(
        option
        for option in request.options
        if "cruel raiders" in option.label.casefold() and target in option.option_id
    )
    result = DecisionResult.for_request(
        result_id="cruel-raiders-result",
        request=request,
        selected_option_id=use.option_id if accept else stratagem_decline_option().option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id=f"forbidden:{away_from_edge}"))
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (target,)
            assert record.effects_resolved
            reserve = game.reserve_state_for_unit(target)
            assert reserve is not None
            assert reserve.reserve_origin is ReserveOrigin.DURING_BATTLE_STRATAGEM
            assert reserve.status is ReserveStatus.IN_RESERVES
        else:
            assert is_stratagem_window_decline_result(result)
            assert not game.stratagem_use_records
            assert game.reserve_state_for_unit(target) is None
        assert game.command_point_total("player-a") == (0 if accept else 1)
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("passes", [False, True])
def test_eternal_servitude_uses_exact_bearer_leadership_and_restores_once(
    passes: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Exercise both native branches without selecting a build-dependent RNG seed.
    def scripted_revival_dice(seed: str, *, event_log: EventLog) -> DiceRollManager:
        if any(
            event.event_type == RETURN_ON_DEATH_ROLL_RESOLVED_EVENT_TYPE
            for event in event_log.records
        ):
            return DiceRollManager(seed, event_log=event_log)
        spec = DiceRollSpec(
            expression=DiceExpression(quantity=2, sides=6),
            reason="return_on_death_phase_end_gate",
            roll_type="leadership_test",
            actor_id="player-b",
            reroll_forbidden_rule_ids=(eternal_servitude.SOURCE_ID,),
        )
        dice = (6, 6) if passes else (1, 1)
        return DiceRollManager(
            seed,
            event_log=event_log,
            injected_results=(DiceRollResult("roll-000001", spec, dice, sum(dice), "injected"),),
        )

    monkeypatch.setattr(revival, "DiceRollManager", scripted_revival_dice)
    config = mercurial_coterie_config(
        coterie_assignments=(("lord-kakophonist-1", "pledge-of-eternal-servitude"),)
    )
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.SHOOTING, player_id="player-a"
    )
    decisions = DecisionController()
    bearer_id = "wave2-b:lord-kakophonist-1"
    _replace_unit_poses(state, unit_instance_id=bearer_id, poses=(Pose.at(35, 38),))
    assert state.battlefield_state is not None
    anchor = state.battlefield_state.unit_placement_by_id(bearer_id)
    army = state.army_definition_for_player("player-b")
    assert army is not None
    (bearer,) = army.unit_by_id(bearer_id).own_models
    source_id = "wave2-a:fulgrim"
    (source,) = rules_unit_view_by_id(state=state, unit_instance_id=source_id).alive_models()
    destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=bearer.model_instance_id,
        destroying_player_id="player-a",
        source_unit_id=source_id,
        source_model_id=source.model_instance_id,
    )
    context = TurnEndRequestContext(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.SHOOTING,
        trigger_kind=TimingTriggerKind.END_PHASE,
        ruleset_descriptor=descriptor,
        army_catalog=config.army_catalog,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    request = resolve_boundary_candidates(
        state=state,
        decisions=decisions,
        trigger_kind=TimingTriggerKind.END_PHASE,
        discover=partial(runtime.turn_end_hook_registry.candidates_for, context),
    )
    (roll,) = tuple(
        event.payload
        for event in decisions.event_log.records
        if event.event_type == RETURN_ON_DEATH_ROLL_RESOLVED_EVENT_TYPE
    )
    assert isinstance(roll, dict)
    assert roll["success_threshold"] == leadership_for_model(bearer)
    assert roll["success"] is passes, roll
    (pending,) = state.pending_return_on_death
    assert pending.destroyed_model_instance_id == bearer.model_instance_id
    assert pending.roll_expression == "2D6"
    assert runtime.turn_end_hook_registry.candidates_for(context) == ()
    if not passes:
        assert request is None
        assert pending.resolved
        return

    assert isinstance(request, DecisionRequest)
    decisions.request_decision(request)
    misplaced = replace(
        anchor, model_placements=(replace(anchor.model_placements[0], pose=Pose.at(22, 38)),)
    )
    bad = invalid_return_on_death_placement_status(
        state=state,
        request=request,
        result=_placement_result(request=request, placement=misplaced),
        ruleset_descriptor=descriptor,
    )
    assert bad is not None
    assert bad.status_kind is LifecycleStatusKind.INVALID
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    result = _placement_result(request=request, placement=anchor)
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        resolved = apply_return_on_death_placement_decision(
            state=game,
            decisions=controller,
            request=request,
            result=result,
            ruleset_descriptor=descriptor,
        )
        assert resolved.resolved
        owner = game.army_definition_for_player("player-b")
        assert owner is not None
        (returned,) = owner.unit_by_id(bearer_id).own_models
        assert 1 <= returned.current_wounds <= min(6, bearer.initial_wounds)
        assert (
            runtime.turn_end_hook_registry.candidates_for(
                replace(context, state=game, decisions=controller)
            )
            == ()
        )
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("accept", [False, True])
def test_protection_reacts_only_after_the_mortal_wound_model_choice(accept: bool) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, bundle, descriptor = _phase_fixture(
        config, phase=BattlePhase.SHOOTING, player_id="player-a"
    )
    runtime = MortalWoundStratagemRuntime(
        bundle.stratagem_indexes_by_player_id, bundle.stratagem_cost_modifier_registry
    )
    decisions = DecisionController()
    decisions.mortal_wound_stratagem_runtime = runtime
    _grant_cp(state, player_id="player-b", amount=1)
    target = rules_unit_view_by_id(state=state, unit_instance_id="wave2-b:noise-marines-2")
    packet = MortalWoundApplicationProgress.start(
        application_id="protection-fixture",
        source_rule_id="fixture:ability",
        source_context={"source_kind": "ability"},
        target_unit_instance_id=target.unit_instance_id,
        defender_player_id="player-b",
        mortal_wounds=1,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id="player-a",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
            source_step="fixture:ability",
        ),
    )
    route = continue_mortal_wound_application(
        state=state,
        decisions=decisions,
        progress=packet,
        request_id=state.next_decision_request_id(),
    )
    model_request = route.request
    assert model_request is not None
    assert model_request.decision_type == "select_mortal_wound_model"
    decisions.request_decision(model_request)
    model_id = model_request.options[0].option_id
    allocated = DecisionResult.for_request(
        request=model_request, result_id="protection-fixture-model", selected_option_id=model_id
    )
    decisions.submit_result(allocated)
    route = resolve_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=model_request,
        result=allocated,
        next_request_id=state.next_decision_request_id(),
    )
    request = route.request
    assert request is not None
    assert request.decision_type == "use_stratagem"
    assert not any(
        event.event_type == MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE
        for event in decisions.event_log.records
    )
    decisions.request_decision(request)
    (use,) = tuple(
        option
        for option in request.options
        if option.label.casefold() == "protection of the dark prince"
    )
    result = DecisionResult.for_request(
        request=request,
        result_id="protection-fixture-stratagem",
        selected_option_id=use.option_id if accept else stratagem_decline_option().option_id,
    )
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.mortal_wound_stratagem_runtime = runtime
        validate_mortal_wound_stratagem_request(state=game, decisions=controller, request=request)
        assert isinstance(request.payload, dict)
        assert isinstance(witness := request.payload["mortal_wound_stratagem_allocation"], dict)
        assert witness["model_id"] == model_id
        with pytest.raises(DecisionError):
            controller.submit_result(replace(result, selected_option_id="invalid-unit"))
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=bundle,
                stratagem_cost_modifier_registry=runtime.costs,
            )
            assert record.targeted_unit_instance_ids == (target.unit_instance_id,)
            assert record.effects_resolved
        resume = resolve_mortal_wound_decision(
            state=game,
            decisions=controller,
            request=request,
            result=result,
            next_request_id=game.next_decision_request_id(),
            dice_manager=DiceRollManager(game.private_rng_seed, event_log=controller.event_log),
        )
        if accept:
            choice = resume.request
            assert choice is not None
            assert choice.decision_type == "select_feel_no_pain"
            sources = game.feel_no_pain_sources_for_model(model_instance_id=model_id)
            assert any(source.threshold == 6 for source in sources)
        else:
            assert resume.request is None
            assert resume.application is not None
        (allocation,) = tuple(
            event.payload
            for event in controller.event_log.records
            if event.event_type == MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE
        )
        assert isinstance(allocation, dict)
        assert allocation["selected_model_id"] == model_id
        assert allocation["parent_result_id"] == allocated.result_id
        assert game.command_point_total("player-b") == (0 if accept else 1)
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("roll_type", ["hit", "wound", "save"])
@pytest.mark.parametrize("accept", [False, True])
def test_unholy_fortune_replaces_one_bearer_unit_die_per_turn(roll_type: str, accept: bool) -> None:
    config = mercurial_coterie_config(
        coterie_assignments=(("lord-kakophonist-1", "pledge-of-unholy-fortune"),),
        coterie_omitted_unit_ids=("maulerfiend",),
    )
    state, runtime, _ = _phase_fixture(config, phase=BattlePhase.SHOOTING, player_id="player-b")
    decisions = DecisionController()
    decisions.enhancement_dice_override_bindings = runtime.enhancement_dice_override_bindings
    for player_id in state.turn_order:
        state.active_player_id = player_id
        record_timing_window_boundary(
            decisions=decisions, window=start_turn_context(state).timing_window, completed=False
        )
    assert state.active_player_id == "player-b"
    formation = rules_unit_view_by_id(state=state, unit_instance_id="wave2-b:lord-kakophonist-1")
    other = rules_unit_view_by_id(state=state, unit_instance_id="wave2-b:fulgrim")
    model_id = formation.alive_models()[0].model_instance_id
    kind = "attack_sequence.save.armour" if roll_type == "save" else f"attack_sequence.{roll_type}"
    spec = DiceRollSpec(
        expression=DiceExpression(quantity=1, sides=6),
        reason="source-test:unholy-fortune",
        roll_type=kind,
        actor_id="player-b",
    )
    manager = DiceRollManager(
        state.private_rng_seed,
        event_log=decisions.event_log,
        injected_results=(
            DiceRollResult("roll-000001", spec, (2,), 2, "injected"),
            DiceRollResult("roll-000002", spec, (3,), 3, "injected"),
        ),
    )
    first, second = manager.roll(spec), manager.roll(spec)
    occurrence = EnhancementDiceOverrideOccurrence(
        roll_type,
        "fortune-fixture-sequence",
        "fortune-fixture-attack",
        formation.unit_instance_id,
        model_id,
        first,
    )
    nonbearer = replace(
        occurrence,
        unit_id=other.unit_instance_id,
        model_id=other.alive_models()[0].model_instance_id,
    )
    assert (
        enhancement_dice_override_request(
            state=state,
            decisions=decisions,
            occurrence=nonbearer,
        )
        is None
    )
    request = enhancement_dice_override_request(
        state=state, decisions=decisions, occurrence=occurrence
    )
    assert request is not None
    assert request.actor_id == "player-b"
    decisions.request_decision(request)
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    result = DecisionResult.for_request(
        request=request,
        result_id="fortune-fixture-result",
        selected_option_id="use" if accept else "decline",
    )
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.enhancement_dice_override_bindings = runtime.enhancement_dice_override_bindings
        with pytest.raises(DecisionError):
            controller.submit_result(replace(result, selected_option_id="change-to-7"))
        controller.submit_result(result)
        apply_dice_result_override_decision(
            state=game, decisions=controller, request=request, result=result
        )
        updated = latest_roll_state(decisions=controller, roll_id=first.original_result.roll_id)
        assert updated.current_total == (6 if accept else 2)
        with pytest.raises(GameLifecycleError, match="has no active attack"):
            validate_dice_result_override_history(state=game, decisions=controller)
        assert (
            enhancement_dice_override_request(
                state=game,
                decisions=controller,
                occurrence=occurrence,
            )
            is None
        )
        next_die = replace(occurrence, attack_context_id="fortune-fixture-next-attack", roll=second)
        next_offer = enhancement_dice_override_request(
            state=game, decisions=controller, occurrence=next_die
        )
        assert (next_offer is None) is accept
        game.battle_round = 2
        game.active_player_id = "player-a"
        record_timing_window_boundary(
            decisions=controller, window=start_turn_context(game).timing_window, completed=False
        )
        assert (
            enhancement_dice_override_request(
                state=game,
                decisions=controller,
                occurrence=next_die,
            )
            is not None
        )
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize(
    "protection_roll", [None, 1, 6], ids=["unholy-save", "fnp-fails", "fnp-passes"]
)
def test_paid_attack_allocation_and_unholy_save_use_the_native_attack_frontier(
    protection_roll: int | None,
) -> None:
    protection = protection_roll is not None
    config = (
        mercurial_coterie_config()
        if protection
        else mercurial_coterie_config(
            coterie_assignments=(("daemon-prince-of-slaanesh", "pledge-of-unholy-fortune"),),
            coterie_omitted_unit_ids=("maulerfiend",),
        )
    )
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.SHOOTING, player_id="player-a"
    )
    decisions = DecisionController()
    decisions.enhancement_dice_override_bindings = runtime.enhancement_dice_override_bindings
    record_timing_window_boundary(
        decisions=decisions, window=start_turn_context(state).timing_window, completed=False
    )
    attacker = rules_unit_view_by_id(state=state, unit_instance_id="wave2-a:lord-kakophonist-1")
    attack_model = next(
        model
        for model in attacker.alive_models()
        if model.model_instance_id.startswith("wave2-a:lord-kakophonist-1:")
    )
    defender_id = "wave2-b:daemon-prince-of-slaanesh"
    (defender,) = rules_unit_view_by_id(state=state, unit_instance_id=defender_id).alive_models()
    item = next(
        item
        for item in equipped_weapon_profile_instances_for_model(
            model=attack_model, army_catalog=config.army_catalog
        )
        if item.weapon_profile.range_profile.kind is not RangeProfileKind.MELEE
    )
    profile = replace(
        item.weapon_profile,
        armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, 0),
        damage_profile=DamageProfile.fixed(1),
        abilities=(),
        keywords=(),
        ability_sources=(),
    )
    pool = RangedAttackPool(
        weapon_instance_id=item.weapon_instance_id,
        attacker_model_instance_id=attack_model.model_instance_id,
        wargear_id=item.wargear_id,
        weapon_profile_id=profile.profile_id,
        weapon_profile=profile,
        target_unit_instance_id=defender_id,
        shooting_type=ShootingType.NORMAL,
        attacks=1,
        target_visible_model_ids=(defender.model_instance_id,),
        target_in_range_model_ids=(defender.model_instance_id,),
    )
    seq = AttackSequence.start(
        sequence_id="coterie-defence-fixture",
        attacker_player_id="player-a",
        attacking_unit_instance_id=attacker.unit_instance_id,
        attack_pools=(pool,),
    )
    assert state.battlefield_state is not None
    _replace_unit_poses(state, unit_instance_id=defender_id, poses=(Pose.at(25, 36),))
    if protection:
        _grant_cp(state, player_id="player-b", amount=1)
        apply_damage_to_model(
            state=state,
            target_unit_instance_id=defender_id,
            model_instance_id=defender.model_instance_id,
            damage=defender.current_wounds - 1,
            damage_kind=DamageKind.NORMAL,
        )
    attack_id = seq.attack_context_id()
    hit_spec = attack_sequence_hit_roll_spec(
        weapon_profile_id=profile.profile_id,
        attack_context_id=attack_id,
        attacker_player_id="player-a",
    )
    wound_spec = attack_sequence_wound_roll_spec(
        weapon_profile_id=profile.profile_id,
        attack_context_id=attack_id,
        attacker_player_id="player-a",
    )
    save_spec = saving_throw_roll_spec(
        save_kind=SaveKind.INVULNERABLE,
        player_id="player-b",
        allocated_model_id=defender.model_instance_id,
        attack_context_id=attack_id,
    )
    manager = DiceRollManager(
        state.private_rng_seed,
        event_log=decisions.event_log,
        injected_results=(
            DiceRollResult("roll-000001", hit_spec, (6,), 6, "injected"),
            DiceRollResult("roll-000002", wound_spec, (6,), 6, "injected"),
            DiceRollResult("roll-000003", save_spec, (1,), 1, "injected"),
        ),
    )
    index = runtime.stratagem_indexes_by_player_id["player-b"]
    remaining, allocated, status = resolve_attack_sequence_until_blocked(
        state=state,
        decisions=decisions,
        ruleset_descriptor=descriptor,
        attack_sequence=seq,
        already_allocated_model_ids=(),
        dice_manager=manager,
        stratagem_index=index,
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    assert remaining is not None
    assert status is not None
    request = status.decision_request
    assert request is not None
    assert request.decision_type == (
        "use_stratagem" if protection else "select_dice_result_override"
    )
    state.shooting_phase_state = ShootingPhaseState(
        battle_round=1,
        active_player_id="player-a",
        attack_pools=(pool,),
        attack_sequence=remaining,
        allocated_model_ids_this_phase=allocated,
    )
    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.enhancement_dice_override_bindings = runtime.enhancement_dice_override_bindings
        if protection:
            validate_attack_allocation_stratagem_request(
                state=game,
                decisions=controller,
                request=request,
                index=index,
                costs=runtime.stratagem_cost_modifier_registry,
            )
            (valid,) = tuple(
                option
                for option in request.options
                if option.label.casefold() == "protection of the dark prince"
            )
            use = DecisionResult.for_request(
                request=request,
                result_id="native-save-choice",
                selected_option_id=valid.option_id,
            )
            controller.submit_result(use)
            record = apply_stratagem_decision(
                state=game,
                decisions=controller,
                result=use,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (defender_id,)
            assert protection_roll is not None
            _finish_protected_attack(
                game,
                controller,
                runtime,
                descriptor,
                remaining,
                allocated,
                defender_id,
                defender.model_instance_id,
                protection_roll,
            )
        else:
            use = DecisionResult.for_request(
                request=request,
                result_id="native-save-choice",
                selected_option_id="use",
            )
            validate_dice_result_override_request(state=game, decisions=controller, request=request)
            controller.submit_result(use)
            validate_dice_result_override_request(
                state=game,
                decisions=controller,
                request=request,
                just_recorded=True,
            )
            apply_dice_result_override_decision(
                state=game, decisions=controller, request=request, result=use
            )
            validate_dice_result_override_history(state=game, decisions=controller)
            _, _, resumed = resolve_attack_sequence_until_blocked(
                state=game,
                decisions=controller,
                ruleset_descriptor=descriptor,
                attack_sequence=remaining,
                already_allocated_model_ids=allocated,
                stratagem_index=index,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
                runtime_modifier_registry=runtime.runtime_modifier_registry,
            )
            assert resumed is None
            validate_dice_result_override_history(state=game, decisions=controller)
            save = latest_roll_state(decisions=controller, roll_id="roll-000003")
            assert save.current_total == 6
            assert save.original_result.total == 1
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()
    if not protection:
        _assert_unholy_fortune_owning_turn(
            state, decisions, unit_id=defender_id, model_id=defender.model_instance_id
        )
        _assert_unholy_fortune_next_turn(
            restored_state, restored_decisions, runtime, descriptor, pool, seq
        )


def _finish_protected_attack(
    state: GameState,
    decisions: DecisionController,
    runtime: RuntimeContentBundle,
    descriptor: RulesetDescriptor,
    remaining: AttackSequence,
    allocated: tuple[str, ...],
    defender_id: str,
    defender_model_id: str,
    roll: int,
) -> None:
    (source,) = tuple(
        source
        for source in state.feel_no_pain_sources_for_model(model_instance_id=defender_model_id)
        if source.threshold == 6
    )
    assert state.command_point_total("player-b") == 0
    spec = feel_no_pain_roll_spec(
        source=source, player_id="player-b", model_instance_id=defender_model_id, wound_index=1
    )
    manager = DiceRollManager(
        state.private_rng_seed,
        event_log=decisions.event_log,
        injected_results=(DiceRollResult("roll-000004", spec, (roll,), roll, "injected"),),
    )
    sequence, _, status = resolve_attack_sequence_until_blocked(
        state=state,
        decisions=decisions,
        ruleset_descriptor=descriptor,
        attack_sequence=remaining,
        already_allocated_model_ids=allocated,
        dice_manager=manager,
        stratagem_index=runtime.stratagem_indexes_by_player_id["player-b"],
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    assert sequence is None
    assert latest_roll_state(decisions=decisions, roll_id="roll-000004").current_total == roll
    assert status is None
    remaining_models = rules_unit_view_by_id(
        state=state, unit_instance_id=defender_id
    ).alive_models()
    assert tuple(model.current_wounds for model in remaining_models) == ((1,) if roll == 6 else ())
    destroyed = tuple(
        event
        for event in decisions.event_log.records
        if event.event_type == "model_destroyed"
        and isinstance(event.payload, dict)
        and event.payload.get("model_instance_id") == defender_model_id
    )
    assert len(destroyed) == (roll != 6)


def _assert_unholy_fortune_owning_turn(
    state: GameState, decisions: DecisionController, *, unit_id: str, model_id: str
) -> None:
    for member, value, error in (
        ("unit_id", "wave2-b:fulgrim", "changed its owning unit or model"),
        ("turn_player_id", "player-b", "drifted from its active player turn"),
    ):
        payload = deepcopy(decisions.to_payload())
        _rewrite_unholy_fortune_history(payload, member=member, value=value)
        changed = DecisionController.from_payload(payload)
        changed.enhancement_dice_override_bindings = decisions.enhancement_dice_override_bindings
        with pytest.raises(GameLifecycleError, match=error):
            validate_dice_result_override_history(state=state, decisions=changed)

    restored = DecisionController.from_payload(decisions.to_payload())
    restored.enhancement_dice_override_bindings = decisions.enhancement_dice_override_bindings
    validate_dice_result_override_history(state=state, decisions=restored)
    rolled = latest_roll_state(decisions=restored, roll_id="roll-000003").original_result
    later_roll = DiceRollState.from_result(replace(rolled, roll_id="roll-next-turn-fixture"))
    occurrence = EnhancementDiceOverrideOccurrence(
        "save", "next-attack-sequence", "next-attack", unit_id, model_id, later_roll
    )
    assert (
        enhancement_dice_override_request(
            state=state, decisions=restored, occurrence=occurrence, request_id="same-turn"
        )
        is None
    )


def _assert_unholy_fortune_next_turn(
    state: GameState,
    decisions: DecisionController,
    runtime: RuntimeContentBundle,
    descriptor: RulesetDescriptor,
    pool: RangedAttackPool,
    previous: AttackSequence,
) -> None:
    state.active_player_id = "player-b"
    record_timing_window_boundary(
        decisions=decisions, window=start_turn_context(state).timing_window, completed=False
    )
    state.battle_round = 2
    state.active_player_id = "player-a"
    record_timing_window_boundary(
        decisions=decisions, window=start_turn_context(state).timing_window, completed=False
    )
    sequence = AttackSequence.start(
        sequence_id="next-turn-attack",
        attacker_player_id=previous.attacker_player_id,
        attacking_unit_instance_id=previous.attacking_unit_instance_id,
        attack_pools=(pool,),
    )
    attack_id = sequence.attack_context_id()
    rolls = (
        attack_sequence_hit_roll_spec(
            weapon_profile_id=pool.weapon_profile_id,
            attack_context_id=attack_id,
            attacker_player_id="player-a",
        ),
        attack_sequence_wound_roll_spec(
            weapon_profile_id=pool.weapon_profile_id,
            attack_context_id=attack_id,
            attacker_player_id="player-a",
        ),
        saving_throw_roll_spec(
            save_kind=SaveKind.INVULNERABLE,
            player_id="player-b",
            allocated_model_id=pool.target_visible_model_ids[0],
            attack_context_id=attack_id,
        ),
    )
    manager = DiceRollManager(
        state.private_rng_seed,
        event_log=decisions.event_log,
        injected_results=tuple(
            DiceRollResult(f"roll-{index:06d}", spec, (value,), value, "injected")
            for index, (spec, value) in enumerate(zip(rolls, (6, 6, 1), strict=True), start=4)
        ),
    )
    resolve = partial(
        resolve_attack_sequence_until_blocked,
        state=state,
        decisions=decisions,
        ruleset_descriptor=descriptor,
        stratagem_index=runtime.stratagem_indexes_by_player_id["player-b"],
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    remaining, allocated, status = resolve(
        attack_sequence=sequence, already_allocated_model_ids=(), dice_manager=manager
    )
    assert remaining is not None
    assert status is not None
    request = status.decision_request
    assert request is not None
    assert request.actor_id == "player-b"
    assert request.decision_type == "select_dice_result_override"
    state.shooting_phase_state = ShootingPhaseState(
        battle_round=2,
        active_player_id="player-a",
        attack_pools=(pool,),
        attack_sequence=remaining,
        allocated_model_ids_this_phase=allocated,
    )
    result = DecisionResult.for_request(
        request=request, result_id="second-turn-native-save", selected_option_id="use"
    )
    validate_dice_result_override_request(state=state, decisions=decisions, request=request)
    decisions.submit_result(result)
    apply_dice_result_override_decision(
        state=state, decisions=decisions, request=request, result=result
    )
    _, _, status = resolve(attack_sequence=remaining, already_allocated_model_ids=allocated)
    assert status is None
    assert latest_roll_state(decisions=decisions, roll_id="roll-000006").current_total == 6
    validate_dice_result_override_history(state=state, decisions=decisions)


def _rewrite_unholy_fortune_history(payload: object, *, member: str, value: str) -> None:
    if isinstance(payload, list):
        for item in cast(list[object], payload):
            _rewrite_unholy_fortune_history(item, member=member, value=value)
    elif isinstance(payload, dict):
        fields = cast(dict[str, object], payload)
        entitlement = fields.get("enhancement_override")
        if isinstance(entitlement, dict):
            if member == "turn_player_id":
                cast(dict[str, object], entitlement)[member] = value
            elif member in fields:
                fields[member] = value
        for item in fields.values():
            _rewrite_unholy_fortune_history(item, member=member, value=value)


def test_coterie_critical_hits_restore_requires_earned_pact_points() -> None:
    config = mercurial_coterie_config()
    state, runtime, _ = _phase_fixture(config, phase=BattlePhase.FIGHT, player_id="player-b")
    army = state.army_definition_for_player("player-b")
    assert army is not None
    forged = coterie_rule._critical_hit_effects(  # pyright: ignore[reportPrivateUsage]
        state=state, army=army, battle_round=1, active_player_id="player-b"
    )
    assert forged
    state.record_persisting_effect(forged[0])
    with pytest.raises(GameLifecycleError, match="Critical Hits bonus drifted"):
        runtime.battle_round_start_hook_registry.validate_history(
            state=GameState.from_payload(state.to_payload()), decisions=DecisionController()
        )


def test_coterie_critical_hits_survive_restore_after_a_real_seven_point_pledge() -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.COMMAND, player_id="player-a"
    )
    decisions = DecisionController()
    hooks = runtime.battle_round_start_hook_registry
    request = hooks.next_request_for(BattleRoundStartRequestContext(state, decisions))
    assert request is not None
    decisions.request_decision(request)
    result = DecisionResult(
        request_id=request.request_id,
        result_id="critical-hits-pledge",
        decision_type=request.decision_type,
        actor_id=request.actor_id,
        selected_option_id=PARAMETERIZED_DECISION_OPTION_ID,
        payload={"submission_kind": request.decision_type, "quantity": 7},
    )
    decisions.submit_result(result)
    BattleRoundFlow(phase_handlers={}, battle_round_start_hooks=hooks).apply_decision(
        state=state, decisions=decisions, result=result
    )
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    army = state.army_definition_for_player("player-a")
    assert army is not None
    enemies = {
        view.unit_instance_id: view
        for unit in army.units
        for view in (rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id),)
    }
    targets = sorted(enemies.values(), key=lambda view: len(view.alive_models()))[:7]
    assert len(targets) == 7
    for view in targets:
        for model in view.alive_models():
            destroy_rule_model_for_fixture(
                state=state,
                decisions=decisions,
                model_id=model.model_instance_id,
                destroying_player_id="player-b",
                source_unit_id=None,
                source_model_id=None,
            )

    restored = GameState.from_payload(state.to_payload())
    replay_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, journal in ((state, decisions), (restored, replay_decisions)):
        status = resolve_runtime_timing_window(
            state=game,
            decisions=journal,
            window=boundary_context(game, TimingTriggerKind.END_BATTLE_ROUND).timing_window,
            index=runtime.event_index,
            runtime_modifier_registry=runtime.runtime_modifier_registry,
            ruleset_descriptor=descriptor,
            army_catalog=config.army_catalog,
        )
        assert status is None
        assert coterie_rule.pact_points(game, "player-b") == 7
        _assert_coterie_pact_point_effects(game, config, runtime, 7)
        hooks.validate_history(state=GameState.from_payload(game.to_payload()), decisions=journal)

    assert restored.to_payload() == state.to_payload()
    assert replay_decisions.to_payload() == decisions.to_payload()
    payload = restored.to_payload()
    for owner, target in (("player-a", None), (None, "wave2-a:fulgrim")):
        changed = deepcopy(payload)
        row = next(
            effect
            for effect in changed["persisting_effects"]
            if effect["source_rule_id"] == coterie_rule.SOURCE_ID
        )
        if owner is not None:
            row["owner_player_id"] = owner
        if target is not None:
            row["target_unit_instance_ids"] = [target]
        with pytest.raises(GameLifecycleError, match="Critical Hits bonus drifted"):
            hooks.validate_history(
                state=GameState.from_payload(changed), decisions=replay_decisions
            )

    missing = deepcopy(payload)
    missing["persisting_effects"] = [
        effect
        for effect in missing["persisting_effects"]
        if effect["source_rule_id"] != coterie_rule.SOURCE_ID
    ]
    with pytest.raises(GameLifecycleError, match="Critical Hits bonus drifted"):
        hooks.validate_history(state=GameState.from_payload(missing), decisions=replay_decisions)

    restored.expire_persisting_effects_at_boundary(EffectExpirationBoundary.battle_end())
    restored.stage = GameLifecycleStage.COMPLETE
    hooks.validate_history(state=restored, decisions=replay_decisions)


@pytest.mark.parametrize(
    ("quantity", "previous_points", "warlord_presence"),
    [
        (0, 0, "placed"),
        (1, 0, "placed"),
        (1, 2, "placed"),
        (1, 4, "placed"),
        (1, 6, "placed"),
        (20, 0, "placed"),
        (20, 0, "destroyed"),
        (20, 0, "reserves"),
        (20, 0, "reserves_lethal"),
        (20, 0, "reserves_fnp"),
    ],
)
def test_coterie_round_pledge_validates_and_settles_after_restore(
    quantity: int, previous_points: int, warlord_presence: str
) -> None:
    config = mercurial_coterie_config()
    if warlord_presence == "reserves_lethal":
        config = _single_fulgrim_rosters(config)
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config,
        phase=BattlePhase.COMMAND,
        player_id="player-a",
        with_mission=warlord_presence == "reserves_lethal",
    )
    if previous_points:
        state.battle_round = 2
        state.record_faction_rule_state(
            FactionRuleState(
                state_id="previous-coterie-settlement",
                player_id="player-b",
                faction_id=coterie_rule.FACTION_ID,
                source_rule_id=coterie_rule.SOURCE_ID,
                state_kind=coterie_rule.SETTLEMENT_STATE_KIND,
                setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
                request_id="previous-coterie-request",
                result_id="previous-coterie-result",
                payload={
                    "battle_round": 1,
                    "quantity": previous_points,
                    "destruction_ids": [],
                    "passed": True,
                    "points": previous_points,
                },
            )
        )
    hooks = runtime.battle_round_start_hook_registry
    decisions = DecisionController()
    request = hooks.next_request_for(BattleRoundStartRequestContext(state, decisions))
    assert request is not None
    assert request.actor_id == "player-b"
    assert request.decision_type == SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE
    assert isinstance(request.payload, dict)
    assert "proposal_request" not in request.payload
    public_request = public_decision_request_view(
        request, viewer=ViewerContext.for_player("player-b")
    )
    assert public_request["is_parameterized"]
    assert public_request["payload"] == request.payload
    interaction = interaction_descriptor_for_request(request)
    assert public_request["interaction"] == interaction
    assert interaction["proposal_kind"] == "battle_round_quantity"
    assert interaction["required_inputs"] == ["quantity"]
    decisions.request_decision(request)
    flow = BattleRoundFlow(phase_handlers={}, battle_round_start_hooks=hooks)
    result = DecisionResult(
        request_id=request.request_id,
        result_id="coterie-quantity",
        decision_type=request.decision_type,
        actor_id=request.actor_id,
        selected_option_id=PARAMETERIZED_DECISION_OPTION_ID,
        payload={"submission_kind": request.decision_type, "quantity": quantity},
    )
    expected_state = state.to_payload()
    expected_decisions = decisions.to_payload()
    lifecycle = GameLifecycle(
        state=state,
        decision_controller=decisions,
        _battle_round_flow=flow,
    )
    for bad in ("2", True, -1):
        status = lifecycle.submit_decision(
            replace(result, payload={"submission_kind": request.decision_type, "quantity": bad})
        )
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert state.to_payload() == expected_state
        assert decisions.to_payload() == expected_decisions

    target_id = "wave2-b:fulgrim"
    game, controller = state, decisions
    assert flow.quantity_request_is_current(state=game, decisions=controller, request=request)
    controller.submit_result(result)
    flow.apply_decision(state=game, result=result, decisions=controller)
    assert hooks.next_request_for(BattleRoundStartRequestContext(game, controller)) is None
    game.active_player_id = "player-b"
    game.battle_phase_index = game.battle_phase_sequence.index(BattlePhase.FIGHT)
    if quantity == 1:
        enemy_id = "wave2-a:daemon-prince-of-slaanesh"
        _replace_unit_poses(game, unit_instance_id=enemy_id, poses=(Pose.at(26, 21),))
        (enemy_model,) = rules_unit_view_by_id(state=game, unit_instance_id=enemy_id).own_models
        event = destroy_rule_model_for_fixture(
            state=game,
            decisions=controller,
            model_id=enemy_model.model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=None,
            source_model_id=None,
        )
        assert game.mission_setup is None
        assert game.primary_unit_destruction_states == []
        assert event.event_type == "model_destroyed"
    view = rules_unit_view_by_id(state=game, unit_instance_id=target_id)
    model_id = view.own_models[0].model_instance_id
    if warlord_presence == "destroyed":
        destroy_model_by_rule(state=game, model_instance_id=model_id)
        view = rules_unit_view_by_id(state=game, unit_instance_id=target_id)
    if warlord_presence == "reserves_lethal":
        apply_damage_to_model(
            state=game,
            target_unit_instance_id=target_id,
            model_instance_id=model_id,
            damage=view.own_models[0].current_wounds - 1,
            damage_kind=DamageKind.MORTAL,
        )
    if warlord_presence.startswith("reserves"):
        assert game.battlefield_state is not None
        game.replace_battlefield_state(game.battlefield_state.without_unit_placement(target_id))
        game.record_reserve_state(
            ReserveState.entered_during_battle(
                player_id="player-b",
                unit_instance_id=target_id,
                reserve_kind=ReserveKind.STRATEGIC_RESERVES,
                battle_round=game.battle_round,
                phase=BattlePhase.FIGHT,
            )
        )
    if warlord_presence == "reserves_lethal":
        record_current_turn_start_evidence_for_fixture(state=game, event_log=controller.event_log)
    fnp = FeelNoPainSource(source_id="fixture:coterie-pledge-fnp", threshold=2)
    if warlord_presence == "reserves_fnp":
        game.record_model_feel_no_pain_sources(model_instance_id=model_id, sources=(fnp,))
    states = (game, GameState.from_payload(game.to_payload()))
    controllers = (controller, DecisionController.from_payload(controller.to_payload()))
    for game, controller in zip(states, controllers, strict=True):
        before = (
            rules_unit_view_by_id(state=game, unit_instance_id=target_id)
            .own_models[0]
            .current_wounds
        )
        context = RuntimeContentEventContext(
            event=RuntimeContentEvent(
                event_id="coterie-end-round",
                game_id=game.game_id,
                player_id="player-b",
                battle_round=game.battle_round,
                trigger_kind=TimingTriggerKind.END_BATTLE_ROUND,
                phase=BattlePhase.FIGHT,
                active_player_id="player-b",
            ),
            state=game,
            decisions=controller,
            ruleset_descriptor=descriptor,
            army_catalog=config.army_catalog,
            runtime_modifier_registry=runtime.runtime_modifier_registry,
        )
        if warlord_presence == "reserves_lethal":
            tail = BattleRoundFlow(
                phase_handlers={
                    BattlePhase.FIGHT: FightPhaseHandler(
                        ruleset_descriptor=descriptor, army_catalog=config.army_catalog
                    )
                },
                runtime_event_index=runtime.event_index,
                runtime_modifier_registry=runtime.runtime_modifier_registry,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
            )
            status = tail.advance(state=game, decisions=controller)
            assert game.battle_round == 2, status.to_payload()
            runtime.battle_round_start_hook_registry.validate_history(
                state=game, decisions=controller
            )
            for event_type in (
                "unplaced_rule_model_destroyed",
                "primary_battlefield_departure_recorded",
                "primary_unit_destruction_recorded",
            ):
                assert (
                    sum(event.event_type == event_type for event in controller.event_log.records)
                    == 1
                )
        else:
            (candidate,) = runtime.event_index.candidates_for(context)
            assert candidate.activate() is None
            assert runtime.event_index.candidates_for(context) == ()
        points = previous_points + (1 if quantity == 1 else 0)
        assert coterie_rule.pact_points(game, "player-b") == points
        if warlord_presence != "reserves_lethal":
            _assert_coterie_pact_point_effects(game, config, runtime, points)
        after = (
            rules_unit_view_by_id(state=game, unit_instance_id=target_id)
            .own_models[0]
            .current_wounds
        )
        events = controller.event_log.records
        if warlord_presence == "destroyed":
            assert not any(event.event_type == STARTED for event in events)
        if warlord_presence.startswith("reserves"):
            assert pending_rule_mortal_wound_destructions(events) == ()
            validate_mortal_wound_application_authority_closure(
                state=game,
                event_records=events,
                pending_decision_requests=(),
                inventory=mortal_wound_application_authority_inventory(
                    event_records=events, game_id=game.game_id
                ),
            )
        if warlord_presence == "reserves_lethal":
            assert (before, after) == (1, 0)
            reserve = game.reserve_state_for_unit(target_id)
            assert reserve is not None
            assert reserve.status is ReserveStatus.DESTROYED
            assert game.battlefield_state is not None
            assert model_id in game.battlefield_state.removed_model_ids
        elif warlord_presence == "reserves_fnp":
            (packet,) = (
                progress_from_destruction_start(e) for e in events if e.event_type == STARTED
            )
            assert packet.feel_no_pain_resolutions
            assert all(resolution.source == fnp for resolution in packet.feel_no_pain_resolutions)
            assert before - after == sum(
                resolution.remaining_wounds for resolution in packet.feel_no_pain_resolutions
            )
            assert sum(resolution.ignored_wounds for resolution in packet.feel_no_pain_resolutions)
        elif quantity == 20 and warlord_presence != "destroyed":
            assert 1 <= before - after <= 3
        else:
            assert before == after
        (settlement,) = tuple(
            record
            for record in game.faction_rule_states_for_player(
                player_id="player-b", state_kind=coterie_rule.SETTLEMENT_STATE_KIND
            )
            if record.request_id == request.request_id
        )
        assert isinstance(settlement.payload, dict)
        assert settlement.payload["quantity"] == quantity
        assert settlement.payload["passed"] is (quantity < 20)
    assert states[0].to_payload() == states[1].to_payload()
    assert controllers[0].to_payload() == controllers[1].to_payload()


def _single_fulgrim_rosters(config: GameConfig) -> GameConfig:
    return replace(
        config,
        army_muster_requests=tuple(
            replace(
                request,
                unit_selections=tuple(
                    unit for unit in request.unit_selections if unit.unit_selection_id == "fulgrim"
                ),
                unit_points=tuple(
                    points
                    for points in request.unit_points
                    if points.unit_selection_id == "fulgrim"
                ),
                detachment_selection=replace(request.detachment_selection, enhancement_ids=()),
                attachment_declarations=(),
                enhancement_assignments=(),
                enhancement_point_values=(),
            )
            for request in config.army_muster_requests
        ),
    )


def test_coterie_restore_rejects_eventless_pact_points_during_setup() -> None:
    session = LocalGameSession()
    session.start(_single_fulgrim_rosters(mercurial_coterie_config()))
    status = session.advance_until_decision_or_terminal()
    state = session.lifecycle.state
    assert state is not None
    assert state.stage is GameLifecycleStage.SETUP
    assert len(state.army_definitions) == 2, status.to_payload()
    payload = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(payload).to_payload() == payload
    forged_state = payload["state"]
    assert forged_state is not None
    forged_state["faction_rule_states"].append(
        FactionRuleState(
            state_id=f"{coterie_rule.PLEDGE_RUNTIME_ID}:settle:1:player-b",
            player_id="player-b",
            faction_id=coterie_rule.FACTION_ID,
            source_rule_id=coterie_rule.SOURCE_ID,
            state_kind=coterie_rule.SETTLEMENT_STATE_KIND,
            setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
            request_id="fixture:forged-request",
            result_id="fixture:forged-result",
            payload={
                "battle_round": 1,
                "quantity": 5,
                "destruction_ids": [],
                "passed": False,
                "points": 5,
            },
        ).to_payload()
    )
    with pytest.raises(GameLifecycleError, match="Coterie pledge"):
        GameLifecycle.from_payload(payload)


def test_unplaced_rule_wounds_destroy_a_warlord_in_native_cargo_after_restore() -> None:
    session, _ = _start_native_cargo_warlord_session()
    initial = session.lifecycle.to_payload()
    results = (session.lifecycle, GameLifecycle.from_payload(initial))
    _exercise_native_cargo_destruction(results)


def _start_native_cargo_warlord_session() -> tuple[LocalGameSession, GameConfig]:
    config = transport_config()
    alpha, beta = config.army_muster_requests
    warlord = WarlordSelection(
        model_profile_id="core-character-leader",
        model_index=1,
        unit_selection_id="passenger",
        source_id="fixture:cargo-warlord",
    )
    config = replace(config, army_muster_requests=(replace(alpha, warlord_selection=warlord), beta))
    session = LocalGameSession()
    session.start(config)
    for _ in range(28):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE:
            break
        request = status.decision_request
        assert request is not None, status.to_payload()
        if request.decision_type == "select_secondary_missions":
            submitted = session.submit_option(
                request_id=request.request_id,
                result_id=f"{request.request_id}:cargo-secondary",
                option_id="fixed:assassination:bring_it_down",
            )
            assert submitted.status_kind is not LifecycleStatusKind.INVALID, submitted.to_payload()
        else:
            submit_transport_choice(session, request)
    else:
        raise AssertionError("Native cargo fixture did not enter the battle.")
    return session, config


def _exercise_native_cargo_destruction(results: tuple[GameLifecycle, GameLifecycle]) -> None:
    for lifecycle in results:
        state = lifecycle.state
        assert state is not None
        decisions = lifecycle.decision_controller
        owner = "player-a"
        phase = state.current_battle_phase
        assert phase is not None
        (model,) = rules_unit_view_by_id(state=state, unit_instance_id=PASSENGER).own_models
        assert "WARLORD" in model.keyword_assignment.keywords
        assert model.model_instance_id in state.embarked_model_ids()
        frozen = MortalWoundTargetLineage.freeze_for_unplaced_rule(
            state=state, target_unit_instance_id=PASSENGER, owner_player_id=owner
        )
        progress = MortalWoundApplicationProgress.start(
            application_id="fixture:unplaced-warlord-penalty",
            source_rule_id="fixture:unplaced-warlord-rule",
            source_context={},
            target_unit_instance_id=PASSENGER,
            defender_player_id=owner,
            priority_model_ids=(model.model_instance_id,),
            mortal_wounds=model.current_wounds,
            spill_over=False,
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id=owner,
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=phase,
                source_step="fixture:unplaced-warlord-rule",
            ),
        )
        dice = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
        before = lifecycle.to_payload()
        with pytest.raises(GameLifecycleError, match="requires the named living model"):
            continue_rule_mortal_wound_application(
                state=state,
                decisions=decisions,
                request_id="fixture:unknown-warlord",
                progress=replace(progress, priority_model_ids=("missing-warlord",)),
                dice_manager=dice,
                unplaced_target=frozen,
            )
        assert lifecycle.to_payload() == before

        routed = continue_rule_mortal_wound_application(
            state=state,
            decisions=decisions,
            request_id=state.next_decision_request_id(),
            progress=progress,
            dice_manager=dice,
            unplaced_target=frozen,
        )
        assert routed.request is None
        assert state.transport_cargo_state_for_embarked_unit(PASSENGER) is None
        assert state.transport_cargo_state_for_transport(CARRIER) is not None
        assert state.battlefield_state is not None
        assert model.model_instance_id in state.battlefield_state.removed_model_ids
        (loss,) = state.primary_unit_destruction_states
        assert loss.destroyed_unit_instance_id == PASSENGER
        assert loss.destroying_player_id == owner
        assert (
            GameLifecycle.from_payload(lifecycle.to_payload()).to_payload()
            == lifecycle.to_payload()
        )
    assert results[0].to_payload() == results[1].to_payload()


@pytest.mark.parametrize("late", [False, True], ids=["pre-checkpoint", "round-end"])
@pytest.mark.parametrize("protection_choice", [False, True])
def test_native_turn_end_scoring_freezes_cargo_casualties(
    late: bool, protection_choice: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, config = _start_native_cargo_warlord_session()
    state = session.lifecycle.state
    assert state is not None
    (model,) = rules_unit_view_by_id(state=state, unit_instance_id=PASSENGER).own_models
    if protection_choice:
        state.record_model_feel_no_pain_sources(
            model_instance_id=model.model_instance_id,
            sources=(FeelNoPainSource(source_id="fixture:pending-cargo-protection", threshold=6),),
            decline_allowed=True,
        )
    trigger = TimingTriggerKind.END_BATTLE_ROUND if late else TimingTriggerKind.START_PHASE
    index = _cargo_casualty_timing_index(trigger)
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    if not late:
        _inject_early_cargo_fight(monkeypatch, index, config)
    (protection,) = coterie_rule.runtime_contribution().mortal_wound_feel_no_pain_hook_bindings
    runtime = replace(
        runtime,
        event_index=index,
        mortal_wound_feel_no_pain_hook_registry=(
            MortalWoundFeelNoPainContinuationHookRegistry.from_bindings(
                (
                    *runtime.mortal_wound_feel_no_pain_hook_registry.all_bindings(),
                    replace(
                        protection,
                        hook_id="fixture:cargo-protection",
                        source_id="fixture:unplaced-warlord-rule",
                        source_kind="fixture:cargo-penalty",
                    ),
                )
            )
        ),
    )

    def restore(run: LocalGameSession) -> LocalGameSession:
        return LocalGameSession(
            lifecycle=GameLifecycle.from_payload(
                run.lifecycle.to_payload(), runtime_content_bundle=runtime
            )
        )

    session = restore(session)
    replay = restore(session)
    if protection_choice:
        pending = _advance_cargo_scoring_round(session, stop_at_protection=True)
        assert pending is not None
        restored = restore(session)
        assert restored.lifecycle.to_payload() == session.lifecycle.to_payload()
        assert restored.lifecycle.decision_controller.queue.pending_requests == (pending,)
    else:
        restored = restore(session)
    # The Core transport fixture injects its timing binding into every playthrough.
    for run in (session, restored, replay):
        assert _advance_cargo_scoring_round(run, stop_at_protection=False) is None
        _assert_cargo_scoring_round(run, late=late)
    terminal = session.lifecycle.to_payload()
    assert restored.lifecycle.to_payload() == terminal
    assert replay.lifecycle.to_payload() == terminal
    assert restore(session).lifecycle.to_payload() == terminal


def _cargo_casualty_timing_index(trigger: TimingTriggerKind) -> RuntimeContentEventIndex:
    subscription = RuntimeContentEventSubscription(
        subscription_id=f"fixture:native-cargo-casualty:{trigger.value}",
        source_rule_id="fixture:unplaced-warlord-rule",
        trigger_kind=trigger,
        handler_id="fixture:native-cargo-casualty-handler",
    )

    def apply(context: RuntimeContentEventContext) -> RuntimeContentEventResult:
        game, decisions = context.state, context.decisions
        phase = game.current_battle_phase
        assert phase is BattlePhase.FIGHT
        (model,) = rules_unit_view_by_id(state=game, unit_instance_id=PASSENGER).own_models
        frozen = MortalWoundTargetLineage.freeze_for_unplaced_rule(
            state=game, target_unit_instance_id=PASSENGER, owner_player_id=context.event.player_id
        )
        progress = MortalWoundApplicationProgress.start(
            application_id="fixture:paired-cargo-penalty",
            source_rule_id=subscription.source_rule_id,
            source_context={"source_kind": "fixture:cargo-penalty"},
            target_unit_instance_id=PASSENGER,
            defender_player_id=context.event.player_id,
            priority_model_ids=(model.model_instance_id,),
            mortal_wounds=model.current_wounds,
            spill_over=False,
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=game,
                destroying_player_id=context.event.player_id,
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=phase,
                source_step=subscription.source_rule_id,
            ),
        )
        routed = continue_rule_mortal_wound_application(
            state=game,
            decisions=decisions,
            request_id=game.next_decision_request_id(),
            progress=progress,
            dice_manager=DiceRollManager(game.private_rng_seed, event_log=decisions.event_log),
            unplaced_target=frozen,
        )
        if routed.request is not None:
            queue_rule_mortal_wound_request(decisions, routed.request)
        return RuntimeContentEventResult.applied(subscription)

    def candidates(context: RuntimeContentEventContext) -> tuple[TimingRuleCandidate, ...]:
        game, event = context.state, context.event
        if (
            event.battle_round != 1
            or event.player_id != "player-a"
            or game.active_player_id != game.turn_order[-1]
            or game.current_battle_phase is not BattlePhase.FIGHT
        ):
            return ()
        item = runtime_event_candidate(
            context,
            subscription,
            occurrence_id="fixture:paired-cargo-penalty",
            requirement=SequencingRequirement.MANDATORY,
            handler=apply,
        )
        return () if item is None else (item,)

    registry = RuntimeContentEventHandlerRegistry.from_bindings(
        (
            RuntimeContentEventHandlerBinding(
                handler_id=subscription.handler_id, handler=apply, candidate_handler=candidates
            ),
        )
    )
    return RuntimeContentEventIndex.from_subscriptions((subscription,), handler_registry=registry)


def _advance_cargo_scoring_round(
    session: LocalGameSession,
    *,
    stop_at_protection: bool,
) -> DecisionRequest | None:
    lifecycle = session.lifecycle
    for _ in range(45):
        status = session.advance_until_decision_or_terminal()
        game = lifecycle.state
        assert game is not None
        if game.battle_round == 2:
            return None
        request = status.decision_request
        assert request is not None, status.to_payload()
        if request.decision_type == SELECT_FEEL_NO_PAIN_DECISION_TYPE:
            if stop_at_protection:
                return request
            option_id = DECLINE_FEEL_NO_PAIN_OPTION_ID
        elif request.decision_type == "select_movement_action":
            option_id = "remain_stationary"
        elif request.decision_type == "select_shooting_unit":
            option_id = "complete_shooting_phase"
        elif request.decision_type == "select_charging_unit":
            option_id = "complete_charge_phase"
        elif is_select_next_sequencing_participant_request(request):
            option_id = request.options[0].option_id
        elif request.decision_type == "use_stratagem":
            option_id = "decline_stratagem_window"
        else:
            submit_fixture_request(session, request)
            continue
        result = session.submit_option(
            request_id=request.request_id,
            result_id=f"{request.request_id}:cargo-round",
            option_id=option_id,
        )
        assert result.status_kind is not LifecycleStatusKind.INVALID, result.to_payload()
    raise AssertionError("Native cargo scoring did not complete the round.")


def _inject_early_cargo_fight(
    monkeypatch: pytest.MonkeyPatch, index: RuntimeContentEventIndex, config: GameConfig
) -> None:
    original_begin = FightPhaseHandler.begin_phase
    army_catalog = config.army_catalog
    assert army_catalog is not None

    def begin_phase(
        self: FightPhaseHandler,
        *,
        state: GameState,
        decisions: DecisionController,
        reaction_queue: ReactionQueue | None = None,
    ) -> LifecycleStatus:
        assert state.active_player_id is not None
        early = index.candidates_for(
            RuntimeContentEventContext(
                event=RuntimeContentEvent(
                    event_id="fixture:pre-checkpoint-cargo-fight",
                    game_id=state.game_id,
                    battle_round=state.battle_round,
                    player_id="player-a",
                    active_player_id=state.active_player_id,
                    phase=BattlePhase.FIGHT,
                    trigger_kind=TimingTriggerKind.START_PHASE,
                ),
                state=state,
                decisions=decisions,
                ruleset_descriptor=config.ruleset_descriptor,
                army_catalog=army_catalog,
                runtime_modifier_registry=RuntimeModifierRegistry.empty(),
            )
        )
        if early:
            (candidate,) = early
            status = candidate.activate()
            if status is not None:
                assert isinstance(status, LifecycleStatus)
                return status
        return original_begin(self, state=state, decisions=decisions, reaction_queue=reaction_queue)

    monkeypatch.setattr(FightPhaseHandler, "begin_phase", begin_phase)


def _assert_cargo_scoring_round(session: LocalGameSession, *, late: bool) -> None:
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    events = lifecycle.decision_controller.event_log.records
    assert state.transport_cargo_state_for_embarked_unit(PASSENGER) is None
    assert state.transport_cargo_state_for_transport(CARRIER) is not None
    (turn_end,) = (
        row
        for row in state.objective_control_records
        if row.timing is ObjectiveControlTiming.TURN_END
        and row.battle_round == 1
        and row.active_player_id == state.turn_order[-1]
    )
    (boundary_index,) = (
        index
        for index, event in enumerate(events)
        if event.event_type == "end_boundary_objective_control_determined"
        and isinstance(event.payload, dict)
        and event.payload.get("record_ids") == [turn_end.record_id]
    )
    for event_type in (
        "unplaced_rule_model_destroyed",
        "primary_battlefield_departure_recorded",
        "primary_unit_destruction_recorded",
    ):
        (index,) = (index for index, event in enumerate(events) if event.event_type == event_type)
        assert (index > boundary_index) is late
    evidence = tuple(
        row
        for row in state.secondary_scoring_state_evidence_records
        if row.secondary_mission_id == "assassination"
    )
    assert len(evidence) == int(not late)
    if evidence:
        (row,) = evidence
        assert row.objective_control_record_id == turn_end.record_id
        assert len(row.model_destruction_states) == 1
        assert row.scoring_player_id == "player-b"
    awards = tuple(
        transaction
        for transaction in state.victory_point_ledger_for_player("player-b").transactions
        if transaction.source_id == "assassination"
    )
    assert len(awards) == int(not late)
    if awards:
        assert awards[0].amount >= 3
    (destruction,) = state.primary_unit_destruction_states
    (departure,) = state.primary_battlefield_departure_states
    primary_evidence = tuple(
        row
        for row in state.primary_scoring_state_evidence_records
        if row.objective_control_record_id == turn_end.record_id
    )
    assert primary_evidence
    for commit_evidence in primary_evidence:
        assert (
            destruction.destruction_id in commit_evidence.primary_unit_destruction_state_ids
        ) is not late
        assert (departure in commit_evidence.primary_battlefield_departure_states) is not late
    commits = tuple(
        event.payload
        for event in events
        if event.event_type == "primary_scoring_commit_checkpoint_recorded"
        and isinstance(event.payload, dict)
        and event.payload.get("objective_control_record_id") == turn_end.record_id
    )
    assert len(commits) == len(primary_evidence)


def _assert_coterie_pact_point_effects(
    state: GameState, config: GameConfig, runtime: RuntimeContentBundle, points: int
) -> None:
    assert config.army_catalog is not None
    attacker = rules_unit_view_by_id(
        state=state, unit_instance_id="wave2-b:daemon-prince-of-slaanesh"
    )
    (model,) = attacker.alive_models()
    target_id = "wave2-a:fulgrim"
    for roll_type, required in (("attack_sequence.hit", 1), ("attack_sequence.wound", 3)):
        permissions = runtime.runtime_modifier_registry.attack_reroll_permission_contexts(
            AttackRerollPermissionContext(
                state=state,
                player_id="player-b",
                attacking_unit_instance_id=attacker.unit_instance_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=target_id,
                source_phase=BattlePhase.FIGHT,
                roll_type=roll_type,
                timing_window=roll_type,
            )
        )
        assert any(
            context.permission.source_id == coterie_rule.SOURCE_ID for context in permissions
        ) is (points >= required)

    weapon = next(
        item.weapon_profile
        for item in equipped_weapon_profile_instances_for_model(
            model=model, army_catalog=config.army_catalog
        )
        if item.weapon_profile.range_profile.kind is RangeProfileKind.MELEE
    )
    weapon = replace(weapon, keywords=(), abilities=(), ability_sources=())
    modified = runtime.runtime_modifier_registry.modified_weapon_profile(
        WeaponProfileModifierContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id=attacker.unit_instance_id,
            attacker_model_instance_id=model.model_instance_id,
            target_unit_instance_id=target_id,
            weapon_profile=weapon,
        )
    )
    assert {WeaponKeyword.LETHAL_HITS, WeaponKeyword.SUSTAINED_HITS}.issubset(
        modified.keywords
    ) is (points >= 5)
    hits = HitRollMinimumUnmodifiedSuccessContext(
        state=state,
        source_phase=BattlePhase.FIGHT,
        attacking_unit_instance_id=attacker.unit_instance_id,
        attacker_model_instance_id=model.model_instance_id,
        target_unit_instance_id=target_id,
        weapon_profile=modified,
        targeting_rule_ids=(),
        current_minimum_unmodified_success=2,
    )
    assert resolve_hit_thresholds(hits).critical_threshold == (5 if points >= 7 else 6)
    snap = resolve_hit_thresholds(
        replace(
            hits, targeting_rule_ids=(SNAP_SHOOTING_RULE_ID,), source_phase=BattlePhase.SHOOTING
        )
    )
    assert snap.critical_threshold == 6
    assert snap.success_requires_exact


def _phase_fixture(
    config: GameConfig,
    *,
    phase: BattlePhase,
    player_id: str,
    private_rng_seed: str = "12" * 32,
    with_mission: bool = False,
) -> tuple[GameState, RuntimeContentBundle, RulesetDescriptor]:
    assert config.army_catalog is not None
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    runtime = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    descriptor = (
        config.ruleset_descriptor if with_mission else RulesetDescriptor.warhammer_40000_eleventh()
    )
    state = GameState.from_config(
        replace(
            config,
            mission_setup=config.mission_setup if with_mission else None,
            ruleset_descriptor=descriptor,
            private_rng_seed=private_rng_seed,
        )
    )
    for army in armies:
        state.record_army_definition(army)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = player_id
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    battlefield = create_deterministic_battlefield_scenario(
        battlefield_id="queue8-phase-test", armies=armies
    ).battlefield_state
    if state.mission_setup is not None:
        mission = state.mission_setup
        battlefield = replace(
            battlefield,
            battlefield_width_inches=mission.battlefield_width_inches,
            battlefield_depth_inches=mission.battlefield_depth_inches,
            terrain_features=mission.terrain_features,
        )
    state.battlefield_state = battlefield
    return state, runtime, descriptor
