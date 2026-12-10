"""Native mustering and source-backed runtime bindings for the Queue 6 rosters."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from referencing import Resource
from referencing.jsonschema import DRAFT202012, EMPTY_REGISTRY
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    declare_mirror_melee,
    staged_mirror_fight,
)
from tests.factions.world_eaters.gameplay_helpers import complete_activation, reach
from tests.factions.world_eaters.queue6_rosters import queue6_game_config
from tests.psychic_modifier_helpers import pending_request
from tests.sequential_translation_helpers import leading_first_translation_paths
from tests.support.fight_phase_reconstruction import submit_fight_movement_no_move
from tests.support.section04_fixtures import choose, declare_shooting, shooting_request, weapon_rows
from tests.support.section10_geometry import blocking_wall

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.external_contract import (
    FINITE_SUBMISSION_SCHEMA_NAME,
    FINITE_SUBMISSION_SCHEMA_VERSION,
    LIFECYCLE_STATUS_SCHEMA_VERSION,
    validate_external_request_payload,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.redaction import redacted_lifecycle_status
from warhammer40k_core.core.dice import (
    DiceRollResult,
    DiceRollResultPayload,
    DiceRollState,
    DiceRollStatePayload,
)
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.assault_disembark import assault_disembark_restriction_overrides
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
    geometry_model_for_placement,
)
from warhammer40k_core.engine.charge_eligibility import (
    charge_forbidden_by_effects,
    charge_unit_ineligibility_reason,
)
from warhammer40k_core.engine.charge_phase_state import ChargePhaseState
from warhammer40k_core.engine.combat_disembark_battle_shock import (
    COMBAT_DISEMBARK_BATTLE_SHOCK_EVENT,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.damage_allocation import DestructionReactionKind
from warhammer40k_core.engine.deadly_demise import effective_deadly_demise_descriptor
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.fights_first import FightsFirstRegistry
from warhammer40k_core.engine.fire_overwatch import fire_overwatch_target_unit_ids
from warhammer40k_core.engine.hit_thresholds import resolve_hit_thresholds
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    PlacementProposalPayload,
    ProposalKind,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phase_start_sequencing import phase_start_window
from warhammer40k_core.engine.phases.movement_model import (
    DECLINE_EMBARK_OPTION_ID,
    SELECT_EMBARK_TRANSPORT_DECISION_TYPE,
)
from warhammer40k_core.engine.phases.movement_reinforcements import INGRESS_PLACEMENT_KIND_KEY
from warhammer40k_core.engine.phases.movement_state import MovementPhaseState
from warhammer40k_core.engine.phases.shooting_declaration_validation import (
    _out_of_phase_allowed_target_unit_ids,
)
from warhammer40k_core.engine.phases.shooting_model import OutOfPhaseShootingState
from warhammer40k_core.engine.reactive_transport_disembark import (
    DECLINE_REACTIVE_DISEMBARK,
    SELECT_REACTIVE_DISEMBARK,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserves import ReserveKind, ReserveState, ReserveStatus
from warhammer40k_core.engine.rule_frequency import RULE_FREQUENCY_LIMIT_CONSUMED_EVENT
from warhammer40k_core.engine.rules_unit_effects import rules_unit_persisting_effects
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id, rules_unit_views_from_armies
from warhammer40k_core.engine.runtime_modifiers import (
    ChargeRollModifierContext,
    HitRollMinimumUnmodifiedSuccessContext,
    HitRollModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.scout_abilities import scout_ability_instances_for_rules_unit
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.shooting_surge_passive_distance import (
    PASSIVE_DISTANCE_EFFECT_KEY,
    passive_distance_for_surge,
)
from warhammer40k_core.engine.stratagems import (
    DECLINE_STRATAGEM_WINDOW_OPTION_ID,
)
from warhammer40k_core.engine.transport_disembark_state import (
    DisembarkedUnitState,
    DisembarkModeKind,
    TransportMovementStatus,
    TransportRestrictionOverride,
    TransportRestrictionOverridePayload,
)
from warhammer40k_core.engine.triggered_movement import (
    DECLINE_TRIGGERED_MOVEMENT_OPTION_ID,
    SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE,
)
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext
from warhammer40k_core.engine.unit_rule_effects import (
    movement_model_transit_permissions_from_effects,
    movement_transit_through_terrain_features_allowed,
)
from warhammer40k_core.engine.weapon_abilities import FIRE_OVERWATCH_RULE_ID
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import (
    TerrainFeatureDefinition,
    TerrainFeatureKind,
    TerrainFloorDefinition,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as faction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as goretrack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as slaughterband,
)


def _targeted_stratagem_options(request: DecisionRequest, *, stratagem_id: str) -> dict[str, str]:
    return {
        target_id: option.option_id
        for option in request.options
        if isinstance(option.payload, dict)
        and isinstance(record := option.payload.get("catalog_record"), dict)
        and isinstance(definition := record.get("definition"), dict)
        and definition.get("stratagem_id") == stratagem_id
        and isinstance(binding := option.payload.get("target_binding"), dict)
        and isinstance(target_id := binding.get("target_unit_instance_id"), str)
    }


def _assert_stratagem_can_be_declined(session: LocalGameSession, request: DecisionRequest) -> None:
    branch = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    state = branch.lifecycle.state
    assert state is not None
    assert request.actor_id is not None
    before = state.command_point_ledger_for_player(request.actor_id)
    uses = tuple(state.stratagem_use_records)
    choose(branch, pending_request(branch), DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    after = state.command_point_ledger_for_player(request.actor_id)
    previous_count = len(before.transactions)
    assert after.transactions[:previous_count] == before.transactions
    gained = after.transactions[previous_count:]
    assert all(
        transaction.source_kind is CommandPointSourceKind.COMMAND_PHASE_START
        for transaction in gained
    )
    assert after.command_points == before.command_points + sum(row.amount for row in gained)
    assert tuple(state.stratagem_use_records) == uses


def _advance_to_native_choice(
    session: LocalGameSession, matches: Callable[[DecisionRequest], bool]
) -> DecisionRequest:
    for _ in range(100):
        request = pending_request(session)
        if matches(request):
            return request
        assert request.decision_type not in {"select_shooting_unit", "submit_shooting_declaration"}
        option = next(
            (
                entry.option_id
                for entry in request.options
                if entry.option_id
                in {DECLINE_STRATAGEM_WINDOW_OPTION_ID, "decline", "keep", "keep_all_modifiers"}
            ),
            request.options[0].option_id,
        )
        choose(session, request, option)
    raise AssertionError("The native attack did not reach the expected response.")


@pytest.mark.parametrize(
    ("detachment_id", "stratagem_ids", "enhancement_ids"),
    [
        (
            goretrack.DETACHMENT_ID,
            {
                goretrack.ENDLESS_PURSUIT_ID,
                goretrack.SMASH_THROUGH_ID,
                goretrack.AGGRESSIVE_DISEMBARKATION_ID,
                goretrack.FULL_THROTTLE_ASSAULT_ID,
                goretrack.UNRELENTING_ADVANCE_ID,
                goretrack.FURY_UNLEASHED_ID,
            },
            {
                goretrack.MURDEROUS_ONSLAUGHT_ID,
                goretrack.AGGRESSIVE_DEPLOYMENT_ID,
                goretrack.UNLEASH_HELL_ID,
                goretrack.INFERNAL_INFUSION_ID,
            },
        ),
        (
            slaughterband.DETACHMENT_ID,
            {
                slaughterband.DAEMONIC_RESISTANCE_ID,
                slaughterband.DAEMONIC_STRENGTH_ID,
                slaughterband.IMMORTAL_FURY_ID,
                slaughterband.WARP_STALKERS_ID,
                slaughterband.RAPID_MANIFESTATION_ID,
                slaughterband.HORRIFYING_VIOLENCE_ID,
            },
            {
                slaughterband.MALICIOUS_VIGOUR_ID,
                slaughterband.KILLING_CLARITY_ID,
                slaughterband.FRENZIED_FOCUS_ID,
                slaughterband.VIOLENT_DEMISE_ID,
            },
        ),
    ],
)
def test_queue6_musters_strict_2000_point_rosters_and_loads_bindings(
    detachment_id: str, stratagem_ids: set[str], enhancement_ids: set[str]
) -> None:
    config = queue6_game_config(detachment_id)
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    state = session.lifecycle.state
    assert state is not None
    assert not config.allow_legacy_non_strict_rosters
    assert len(state.army_definitions) == 2
    for army in state.army_definitions:
        assert army.detachment_selection.detachment_ids == (detachment_id,)
        assert army.roster_legality_report.is_legal
        assert (
            sum(row.points for row in army.unit_points)
            + sum(row.points for row in army.enhancement_point_values)
            == 2000
        )

    (catalog_detachment,) = config.army_catalog.detachments
    assert set(catalog_detachment.enhancement_ids) == enhancement_ids
    assert set(catalog_detachment.stratagem_ids) == stratagem_ids
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    assert set(runtime.stratagem_indexes_by_player_id) == set(state.player_ids)
    for index in runtime.stratagem_indexes_by_player_id.values():
        assert stratagem_ids == {
            record.definition.stratagem_id
            for record in index.all_records()
            if record.detachment_id == detachment_id and not record.disabled
        }


@pytest.mark.parametrize(
    ("source_id", "expected_distance"),
    [(slaughterband.BRAZEN_FURY_SOURCE_ID, 6), (faction.BLOOD_SURGE_SOURCE_ID, None)],
    ids=("brazen-fury-only", "ordinary-blood-surge"),
)
def test_malicious_vigour_preserves_source_scope_through_restore(
    source_id: str, expected_distance: int | None
) -> None:
    config = queue6_game_config(
        slaughterband.DETACHMENT_ID,
        focused_bearer_enhancement=slaughterband.malicious_vigour_definition(),
    )
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved

    for candidate in (session, restored):
        state = candidate.lifecycle.state
        assert state is not None
        bearer = rules_unit_view_by_id(
            state=state, unit_instance_id="world-eaters-a:slaughterbound"
        )
        distance = passive_distance_for_surge(
            state=state,
            unit_id=bearer.unit_instance_id,
            player_id=bearer.owner_player_id,
            source_rule_id=source_id,
        )
        assert (None if distance is None else distance.inches) == expected_distance
        assert (
            passive_distance_for_surge(
                state=state,
                unit_id="world-eaters-a:exalted-eightbound-2",
                player_id=bearer.owner_player_id,
                source_rule_id=slaughterband.BRAZEN_FURY_SOURCE_ID,
            )
            is None
        )


@pytest.mark.parametrize("enhanced", [False, True], ids=["native-d6", "malicious-vigour"])
def test_brazen_fury_native_distance_roll_and_replay(enhanced: bool) -> None:
    opening = LocalGameSession()
    opening.start(
        queue6_game_config(
            slaughterband.DETACHMENT_ID,
            focused_bearer_enhancement=(
                slaughterband.malicious_vigour_definition()
                if enhanced
                else slaughterband.killing_clarity_definition()
            ),
        )
    )
    pending_request(opening)
    shooter_id = "world-eaters-a:forgefiend-1"
    bearer_id = "world-eaters-b:slaughterbound"
    bodyguard_id = "world-eaters-b:exalted-eightbound-1"
    protected_formation = f"attached-unit:{bodyguard_id}"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-brazen-fury",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((29.0, 41.0), (29.0, 42.5), (29.0, 44.0)),
            "world-eaters-a:slaughterbound": ((27.5, 41.0),),
            shooter_id: ((13.0, 4.0),),
            bodyguard_id: ((29.0, 5.0), (29.0, 6.5), (29.0, 8.0)),
            bearer_id: ((30.5, 5.0),),
        },
        command_points={},
        phase=BattlePhase.SHOOTING,
    )

    pending_request(session)
    request = shooting_request(session, shooter_id)
    weapons = [
        row for row in weapon_rows(request) if str(row["wargear_id"]).endswith(":hades-autocannon")
    ]
    assert len(weapons) == 2
    declare_shooting(session, request, weapons[:1], [protected_formation])
    request = _advance_to_native_choice(
        session, lambda offered: offered.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
    )

    history = session.lifecycle.decision_controller.event_log.records
    (trigger,) = (
        event.payload for event in history if event.event_type == "shooting_end_surge_triggered"
    )
    assert isinstance(trigger, dict)
    assert (PASSIVE_DISTANCE_EFFECT_KEY in trigger) is enhanced
    descriptor = trigger["descriptor"]
    assert isinstance(descriptor, dict)
    assert descriptor["source_rule_id"] == slaughterband.BRAZEN_FURY_SOURCE_ID
    surge_rolls = tuple(
        event
        for event in history
        if event.event_type == "dice_rolled"
        and isinstance(event.payload, dict)
        and isinstance(spec := event.payload.get("spec"), dict)
        and spec.get("roll_type") == "shooting_end_surge.distance"
    )
    if enhanced:
        assert trigger["surge_distance_roll"] is None
        assert descriptor["max_distance_inches"] == 6
        assert not surge_rolls
    else:
        (recorded,) = surge_rolls
        roll = DiceRollResult.from_payload(cast(DiceRollResultPayload, recorded.payload))
        assert trigger["surge_distance_roll"] is not None
        assert descriptor["max_distance_inches"] == roll.total
        assert 1 <= roll.total <= 6
    invalid_option = f"surge:{protected_formation}:target:unknown-enemy"
    count = session.decision_record_count()
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=invalid_option,
            result_id="queue6-brazen-fury-invalid-target",
        )
    assert session.decision_record_count() == count
    assert session.lifecycle.pending_decision_request() == request

    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    continuation = session.lifecycle.to_payload()
    choose(session, pending_request(session), DECLINE_TRIGGERED_MOVEMENT_OPTION_ID)
    replay = ReplayArtifact.capture(
        artifact_id="queue6-brazen-fury-passive-distance",
        initial_lifecycle_payload=continuation,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(replay).run().reproduced_exactly


def test_murderous_onslaught_filters_only_current_turn_fire_overwatch() -> None:
    opening = LocalGameSession()
    opening.start(
        queue6_game_config(
            goretrack.DETACHMENT_ID,
            focused_bearer_enhancement=goretrack.murderous_onslaught_definition(),
        )
    )
    pending_request(opening)
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-overwatch-scope",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={},
    )
    state = session.lifecycle.state
    assert state is not None
    bearer_unit_id = rules_unit_view_by_id(
        state=state, unit_instance_id="world-eaters-a:slaughterbound"
    ).unit_instance_id
    other_unit_id = "world-eaters-a:exalted-eightbound-2"
    player_id = "player-b"
    assert bearer_unit_id in fire_overwatch_target_unit_ids(state=state, player_id=player_id)
    state.record_disembarked_unit_state(
        DisembarkedUnitState.for_mode(
            player_id="player-a",
            battle_round=1,
            unit_instance_id=bearer_unit_id,
            transport_unit_instance_id="world-eaters-a:chaos-rhino",
            disembark_mode=DisembarkModeKind.TACTICAL_DISEMBARK,
            transport_movement_status=TransportMovementStatus.NOT_MOVED,
        )
    )
    # Exercise the target consumer with authoritative-shaped turn state. The fixture
    # stages that state directly; it does not submit a Rhino embark declaration.
    candidate = OutOfPhaseShootingState(
        battle_round=1,
        player_id=player_id,
        parent_phase=BattlePhase.MOVEMENT,
        source_rule_id=FIRE_OVERWATCH_RULE_ID,
        source_decision_request_id="overwatch-scope-request",
        source_decision_result_id="overwatch-scope-result",
        source_context=None,
        selected_unit_instance_id="world-eaters-b:forgefiend-1",
        target_unit_ids=(bearer_unit_id, other_unit_id),
    )
    assert _out_of_phase_allowed_target_unit_ids(state, candidate) == (other_unit_id,)
    assert _out_of_phase_allowed_target_unit_ids(
        state, replace(candidate, source_rule_id="other-shooting-permission")
    ) == tuple(sorted((bearer_unit_id, other_unit_id)))
    state.active_player_id = player_id
    assert bearer_unit_id in fire_overwatch_target_unit_ids(state=state, player_id=player_id)


def test_infernal_infusion_grants_fights_first_to_the_bearers_whole_unit() -> None:
    opening = LocalGameSession()
    opening.start(
        queue6_game_config(
            goretrack.DETACHMENT_ID,
            focused_bearer_enhancement=goretrack.infernal_infusion_definition(),
        )
    )
    pending_request(opening)
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-infernal-infusion",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((32.3, 32.0), (32.3, 33.5), (32.3, 35.0)),
            "world-eaters-b:slaughterbound": ((33.8, 32.0),),
        },
        command_points={},
    )
    request = pending_request(session)
    if request.decision_type == "resolve_sequencing_order":
        (first_option,) = (
            option.option_id
            for option in request.options
            if option.option_id.endswith(
                ":world-eaters-a:slaughterbound:000004103:slaughterbound:001"
            )
        )
        choose(session, request, first_option)
        request = pending_request(session)
    assert request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE
    assert isinstance(request.payload, dict)
    assert request.payload["hook_id"] == goretrack.INFERNAL_INFUSION_SOURCE_ID
    target_id = request.payload["target_unit_instance_id"]
    assert isinstance(target_id, str)
    assert target_id.startswith("attached-unit:")
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id="another-bearers-unit",
            result_id="queue6-infernal-invalid-unit",
        )
    saved = session.to_persistence_payload()
    initial = session.lifecycle.to_payload()

    for option in ("activate", "decline"):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.to_persistence_payload() == saved
        choose(branch, pending_request(branch), option)
        state = branch.lifecycle.state
        assert state is not None
        assert FightsFirstRegistry.from_state(state).has_unit(target_id) == (option == "activate")
        consumed = [
            event
            for event in branch.lifecycle.decision_controller.event_log.records
            if event.event_type == RULE_FREQUENCY_LIMIT_CONSUMED_EVENT
            and isinstance(event.payload, dict)
            and event.payload.get("source_id") == goretrack.INFERNAL_INFUSION_SOURCE_ID
        ]
        assert len(consumed) == (1 if option == "activate" else 0)
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-infernal-infusion-{option}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


@pytest.mark.parametrize("enhanced", [False, True], ids=("native", "violent-demise"))
def test_violent_demise_uses_its_bearers_native_reaction(enhanced: bool) -> None:
    enhancement = (
        slaughterband.violent_demise_definition()
        if enhanced
        else slaughterband.killing_clarity_definition()
    )
    session = LocalGameSession()
    session.start(
        queue6_game_config(
            slaughterband.DETACHMENT_ID,
            focused_bearer_enhancement=enhancement,
        )
    )
    pending_request(session)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for candidate in (session, restored):
        state = candidate.lifecycle.state
        assert state is not None
        model_id = "world-eaters-a:slaughterbound:000004103:slaughterbound:001"
        (reaction,) = (
            reaction
            for reaction in state.destruction_reaction_sources_for_model(model_instance_id=model_id)
            if reaction.reaction_kind is DestructionReactionKind.DEADLY_DEMISE
        )
        descriptor = effective_deadly_demise_descriptor(
            state=state,
            event_log=candidate.lifecycle.decision_controller.event_log,
            model_instance_id=model_id,
            source=reaction,
        )
        assert descriptor["trigger_roll_threshold"] == (2 if enhanced else 6)
        assert descriptor["mortal_wounds"] == (
            {"kind": "d3", "modifier": 1} if enhanced else {"kind": "d3"}
        )


def test_full_throttle_needs_a_normal_move_by_the_selected_rhino() -> None:
    opening = LocalGameSession()
    opening.start(
        queue6_game_config(
            goretrack.DETACHMENT_ID,
            focused_bearer_enhancement=goretrack.murderous_onslaught_definition(),
        )
    )
    pending_request(opening)
    rhino_id = "world-eaters-a:chaos-rhino"
    cargo_id = "attached-unit:world-eaters-a:khorne-berzerkers-1"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-full-throttle",
        positions={
            rhino_id: ((55.0, 55.0),),
            "world-eaters-b:chaos-rhino": ((56.0, 47.0),),
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={"player-a": 1},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    request = pending_request(session)
    assert request.decision_type == "use_stratagem"
    option_id = _targeted_stratagem_options(
        request, stratagem_id=goretrack.FULL_THROTTLE_ASSAULT_ID
    )[rhino_id]
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=f"{option_id}:unoffered-target",
            result_id="queue6-full-throttle-invalid-target",
        )
    assert session.lifecycle.pending_decision_request() == request
    assert not state.stratagem_use_records
    saved = session.to_persistence_payload()
    initial = session.lifecycle.to_payload()
    declined = LocalGameSession.from_persistence_payload(saved)
    choose(declined, pending_request(declined), DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    declined_state = declined.lifecycle.state
    assert declined_state is not None
    assert not declined_state.stratagem_use_records
    choose(session, request, option_id)
    (use,) = state.stratagem_use_records
    assert use.source_id == goretrack.FULL_THROTTLE_ASSAULT_SOURCE_ID
    assert use.targeted_unit_instance_ids == (rhino_id,)
    assert not assault_disembark_restriction_overrides(
        state=state,
        player_id="player-a",
        battle_round=1,
        rules_unit_instance_id=cargo_id,
        transport_unit_instance_id=rhino_id,
    )

    request = pending_request(session)
    while request.decision_type == "use_stratagem":
        choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        request = pending_request(session)
    assert request.decision_type == "select_movement_unit"
    choose(session, request, rhino_id)
    choose(session, pending_request(session), "normal_move")
    request = pending_request(session)
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert proposal.movement_phase_action is not None
    assert state.battlefield_state is not None
    (model,) = state.battlefield_state.unit_placement_by_id(rhino_id).model_placements
    pose = Pose.at(56.0, 55.0, facing_degrees=model.pose.facing.degrees)
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="queue6-full-throttle-rhino-normal-move",
        payload=validate_json_value(
            MovementProposalPayload(
                request.request_id,
                proposal.proposal_kind,
                rhino_id,
                proposal.movement_phase_action,
                PathWitness.for_paths(((model.model_instance_id, (model.pose, pose)),)),
                movement_mode="normal",
            ).to_payload()
        ),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    (permission,) = assault_disembark_restriction_overrides(
        state=state,
        player_id="player-a",
        battle_round=1,
        rules_unit_instance_id=cargo_id,
        transport_unit_instance_id=rhino_id,
    )
    assert permission.source_rule_id == goretrack.FULL_THROTTLE_ASSAULT_SOURCE_ID
    saved = session.to_persistence_payload()
    for mode in (DisembarkModeKind.RAPID_DISEMBARK, DisembarkModeKind.ASSAULT_DISEMBARK):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.to_persistence_payload() == saved
        request = pending_request(branch)
        if request.decision_type == SELECT_REACTIVE_DISEMBARK:
            choose(branch, request, DECLINE_REACTIVE_DISEMBARK)
        request = _advance_to_native_choice(
            branch, lambda offered: offered.decision_type == "select_movement_unit"
        )
        choose(branch, request, cargo_id)
        actions = pending_request(branch)
        (action,) = (
            option
            for option in actions.options
            if isinstance(option.payload, dict)
            and option.payload.get("disembark_mode") == mode.value
        )
        choose(branch, actions, action.option_id)
        request = pending_request(branch)
        placement = _rhino_disembarkation(
            branch,
            request,
            passenger_id=cargo_id,
            transport_id=rhino_id,
            player_id="player-a",
            mode=mode,
            transport_status=TransportMovementStatus.NORMAL_MOVE,
            infantry_origin=(53.25, 57.32),
            leader_position=(51.7, 57.1),
        )
        status = branch.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=f"queue6-full-throttle:{mode.value}",
            payload=validate_json_value(placement.to_payload()),
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
        branch_state = branch.lifecycle.state
        assert branch_state is not None
        disembarked = branch_state.disembarked_unit_state_for_unit(
            player_id="player-a", battle_round=1, unit_instance_id=cargo_id
        )
        assert disembarked is not None
        assert disembarked.disembark_mode is mode
        assert disembarked.can_declare_charge
        assert (
            charge_unit_ineligibility_reason(
                state=branch_state,
                unit_instance_id=cargo_id,
                ruleset_descriptor=branch_state.runtime_ruleset_descriptor(),
                charge_state=ChargePhaseState(battle_round=1, active_player_id="player-a"),
                ignore_already_selected=False,
                allowed_target_ids=("world-eaters-b:chaos-rhino",),
            )
            is None
        )
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-full-throttle-{mode.value}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


@pytest.mark.parametrize("embarked", [True, False], ids=("starting-cargo", "on-foot"))
def test_aggressive_deployment_only_grants_scouts_to_the_starting_transport(embarked: bool) -> None:
    config = queue6_game_config(
        goretrack.DETACHMENT_ID,
        focused_bearer_enhancement=goretrack.aggressive_deployment_definition(),
        starting_scout_bearer_embarked=embarked,
    )
    session = LocalGameSession()
    session.start(config)
    pending_request(session)
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for candidate in (session, restored):
        state = candidate.lifecycle.state
        assert state is not None
        rhino = rules_unit_view_by_id(state=state, unit_instance_id="world-eaters-a:chaos-rhino")
        cargo = state.transport_cargo_state_for_transport(rhino.unit_instance_id)
        assert cargo is not None
        assert cargo.contains_unit("world-eaters-a:master-of-executions") == embarked
        instances = scout_ability_instances_for_rules_unit(
            state=state, view=rhino, army_catalog=config.army_catalog
        )
        if embarked:
            (granted,) = instances
            assert granted.distance_inches == 9
            assert granted.source_id == goretrack.AGGRESSIVE_DEPLOYMENT_SOURCE_ID
        else:
            assert not instances


@pytest.mark.parametrize("immortal", [True, False], ids=["immortal-fury", "daemonic-resistance"])
def test_slaughterband_applies_only_the_paid_targeted_fight_reaction(immortal: bool) -> None:
    stratagem_id = (
        slaughterband.IMMORTAL_FURY_ID if immortal else slaughterband.DAEMONIC_RESISTANCE_ID
    )
    config = queue6_game_config(
        slaughterband.DETACHMENT_ID,
        focused_bearer_enhancement=slaughterband.killing_clarity_definition(),
    )
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-immortal-fury",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((32.3, 32.0), (32.3, 33.5), (32.3, 35.0)),
            "world-eaters-b:slaughterbound": ((33.8, 32.0),),
        },
        command_points={"player-a": 2, "player-b": 2},
    )
    declaration = reach(session, "submit_melee_declaration")
    defending_side = "b" if declaration.actor_id == "player-a" else "a"
    target = f"attached-unit:world-eaters-{defending_side}:exalted-eightbound-1"
    melee = MeleeDeclarationProposalRequest.from_decision_request(declaration)
    declare_mirror_melee(
        session,
        declaration,
        melee,
        lambda _model, targets: target if target in targets else targets[0],
        result_id="queue6-immortal-fury-declaration",
    )
    request = pending_request(session)
    assert request.decision_type == "use_stratagem"
    option_id = _targeted_stratagem_options(request, stratagem_id=stratagem_id)[target]
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=f"{option_id}:untargeted-unit",
            result_id=f"queue6-{stratagem_id}:invalid-target",
        )
    saved = session.to_persistence_payload()
    initial = session.lifecycle.to_payload()
    for selected in (option_id, DECLINE_STRATAGEM_WINDOW_OPTION_ID):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.to_persistence_payload() == saved
        choose(branch, pending_request(branch), selected)
        state = branch.lifecycle.state
        assert state is not None
        retained_option_ids: set[str] = set()
        if immortal:
            target_view = rules_unit_view_by_id(state=state, unit_instance_id=target)
            for model in target_view.alive_models():
                sources = [
                    item
                    for item in state.destruction_reaction_sources_for_model(
                        model_instance_id=model.model_instance_id
                    )
                    if item.source_rule_id == slaughterband.IMMORTAL_FURY_SOURCE_ID
                ]
                if selected == option_id:
                    (reaction,) = sources
                    assert reaction.reaction_kind is DestructionReactionKind.FIGHT_ON_DEATH
                    retained_option_ids.add(reaction.source_id)
                    assert isinstance(reaction.payload, dict)
                    assert reaction.payload["requires_not_shot_or_fought_this_phase"] is True
                    assert "trigger_roll_threshold" not in reaction.payload
                else:
                    assert not sources
        else:
            source_side = "a" if defending_side == "b" else "b"
            attacker_id = f"attached-unit:world-eaters-{source_side}:exalted-eightbound-1"
            model = rules_unit_view_by_id(state=state, unit_instance_id=attacker_id).alive_models()[
                0
            ]
            weapon = equipped_weapon_profile_instances_for_model(
                model=model, army_catalog=config.army_catalog
            )[0]
            bundle = build_runtime_content_bundle_for_armies(
                config=config, armies=tuple(state.army_definitions)
            )
            modifiers = bundle.runtime_modifier_registry.wound_roll_modifiers(
                WoundRollModifierContext(
                    state=state,
                    source_phase=BattlePhase.FIGHT,
                    attacking_unit_instance_id=attacker_id,
                    attacker_model_instance_id=model.model_instance_id,
                    target_unit_instance_id=target,
                    weapon_profile=weapon.weapon_profile,
                    strength=5,
                    toughness=5,
                )
            )
            penalties = [
                item.operand
                for item in modifiers
                if item.source_id == slaughterband.DAEMONIC_RESISTANCE_SOURCE_ID
            ]
            assert penalties == ([-1] if selected == option_id else [])
        if immortal and selected == option_id:
            retained = reach(branch, "select_destruction_reaction")
            (option,) = (
                option for option in retained.options if option.option_id in retained_option_ids
            )
            choose(branch, retained, option.option_id)
            retaliation = reach(branch, "submit_melee_declaration")
            melee = MeleeDeclarationProposalRequest.from_decision_request(retaliation)
            assert melee.unit_instance_id == target
            declare_mirror_melee(
                branch,
                retaliation,
                melee,
                lambda _model, targets: targets[0],
                result_id="queue6-immortal-fury-retained-melee",
            )
            complete_activation(branch, target)
            assert any(
                event.event_type == "fight_on_death_destruction_completed"
                for event in branch.lifecycle.decision_controller.event_log.records
            )
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-{stratagem_id}-fight-reaction",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def test_unrelenting_advance_offers_only_the_hit_vehicle_a_fixed_normal_move() -> None:
    opening = LocalGameSession()
    opening.start(
        queue6_game_config(
            goretrack.DETACHMENT_ID,
            focused_bearer_enhancement=goretrack.murderous_onslaught_definition(),
        )
    )
    pending_request(opening)
    shooter_id = "world-eaters-a:forgefiend-1"
    target_id = "world-eaters-b:chaos-rhino"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-unrelenting-advance",
        positions={
            shooter_id: ((13.0, 4.0),),
            target_id: ((29.0, 8.0),),
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={"player-b": 1},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    request = pending_request(session)
    while request.decision_type == "use_stratagem":
        choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        request = pending_request(session)
    request = shooting_request(session, shooter_id)
    weapons = [
        row for row in weapon_rows(request) if str(row["wargear_id"]).endswith(":hades-autocannon")
    ]
    assert len(weapons) == 2
    declare_shooting(session, request, weapons[:1], [target_id])
    request = _advance_to_native_choice(
        session,
        lambda offered: bool(
            _targeted_stratagem_options(offered, stratagem_id=goretrack.UNRELENTING_ADVANCE_ID)
        ),
    )
    options = _targeted_stratagem_options(request, stratagem_id=goretrack.UNRELENTING_ADVANCE_ID)
    assert set(options) == {target_id}
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=f"{options[target_id]}:unhit-vehicle",
            result_id="queue6-unrelenting-invalid-target",
        )
    saved = session.to_persistence_payload()
    declined = LocalGameSession.from_persistence_payload(saved)
    choose(declined, pending_request(declined), DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    declined_state = declined.lifecycle.state
    assert declined_state is not None
    assert not declined_state.stratagem_use_records
    choose(session, request, options[target_id])
    (use,) = state.stratagem_use_records
    assert use.targeted_unit_instance_ids == (target_id,)
    request = pending_request(session)
    assert request.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
    assert isinstance(request.payload, dict)
    descriptor = request.payload["descriptor"]
    assert isinstance(descriptor, dict)
    assert descriptor["max_distance_inches"] == 6
    assert descriptor["movement_mode"] == "normal"
    assert descriptor["source_rule_id"] == goretrack.UNRELENTING_ADVANCE_SOURCE_ID
    (issued,) = (
        event.payload
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "generic_stratagem_triggered_normal_move_requested"
    )
    assert isinstance(issued, dict)
    assert issued["distance_roll"] is None
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    initial = restored.lifecycle.to_payload()
    declined_move = LocalGameSession.from_persistence_payload(saved)
    choose(declined_move, pending_request(declined_move), DECLINE_TRIGGERED_MOVEMENT_OPTION_ID)

    selection = pending_request(restored)
    (move,) = (
        option
        for option in selection.options
        if option.option_id != DECLINE_TRIGGERED_MOVEMENT_OPTION_ID
    )
    choose(restored, selection, move.option_id)
    request = pending_request(restored)
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    movement_action = proposal.movement_phase_action
    assert movement_action is not None
    wire_movement_mode = (proposal.context or {}).get("movement_mode")
    assert wire_movement_mode is None or isinstance(wire_movement_mode, str)
    restored_state = restored.lifecycle.state
    assert restored_state is not None
    assert restored_state.battlefield_state is not None
    (model,) = restored_state.battlefield_state.unit_placement_by_id(target_id).model_placements

    def move_rhino(branch: LocalGameSession, distance: float) -> tuple[LifecycleStatus, Pose]:
        destination = Pose.at(
            model.pose.position.x + distance,
            model.pose.position.y,
            facing_degrees=model.pose.facing.degrees,
        )
        payload = MovementProposalPayload(
            request.request_id,
            proposal.proposal_kind,
            target_id,
            movement_action,
            PathWitness.for_paths(((model.model_instance_id, (model.pose, destination)),)),
            movement_mode=wire_movement_mode,
        )
        return (
            branch.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"queue6-unrelenting:{distance}",
                payload=validate_json_value(payload.to_payload()),
            ),
            destination,
        )

    too_far, _ = move_rhino(restored.fork(), 6.5)
    assert too_far.status_kind is LifecycleStatusKind.INVALID
    assert "movement_distance_exceeded" in str(too_far.payload)
    moved, destination = move_rhino(restored, 4.0)
    assert moved.status_kind is not LifecycleStatusKind.INVALID, moved.to_payload()
    assert restored_state.battlefield_state is not None
    (placed,) = restored_state.battlefield_state.unit_placement_by_id(target_id).model_placements
    assert placed.pose == destination

    for label, branch in (("move", restored), ("decline", declined_move)):
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-unrelenting-advance:{label}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def test_daemonic_strength_uses_the_allocated_models_keywords() -> None:
    config = queue6_game_config(slaughterband.DETACHMENT_ID)
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-daemonic-strength",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((32.3, 32.0), (32.3, 33.5), (32.3, 35.0)),
            "world-eaters-b:slaughterbound": ((33.8, 32.0),),
            **{
                f"world-eaters-{side}:khorne-berzerkers-2": tuple(
                    (13.0 + offset + 1.7 * (index % 5), 52.0 + 1.7 * (index // 5))
                    for index in range(10)
                )
                for side, offset in (("a", 0), ("b", 70))
            },
            "world-eaters-a:lord-invocatus": ((21.5, 52.0),),
            "world-eaters-b:lord-invocatus": ((91.5, 52.0),),
        },
        command_points={"player-a": 1, "player-b": 1},
    )
    for index in range(24):
        request = pending_request(session)
        options = _targeted_stratagem_options(
            request, stratagem_id=slaughterband.DAEMONIC_STRENGTH_ID
        )
        if request.decision_type == "use_stratagem" and options:
            break
        if request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE:
            (decline,) = (
                option.option_id
                for option in request.options
                if option.option_id.endswith(":decline") or option.option_id == "decline"
            )
            choose(session, request, decline)
        elif request.decision_type == "resolve_sequencing_order":
            choose(session, request, request.options[0].option_id)
        elif request.decision_type == "use_stratagem":
            choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        elif request.decision_type == "submit_movement_proposal":
            status = submit_fight_movement_no_move(
                session.lifecycle, request=request, result_id=f"queue6-daemonic-pile-in-{index}"
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status
        else:
            pytest.fail(f"Unexpected decision before the Daemonic Strength offer: {request!r}")
    else:
        pytest.fail("The native Fight phase did not offer Daemonic Strength.")
    side = "a" if request.actor_id == "player-a" else "b"
    enemy_side = "b" if side == "a" else "a"
    simple_id = f"world-eaters-{side}:eightbound-1"
    exalted_id = f"world-eaters-{side}:exalted-eightbound-2"
    attached_id = f"attached-unit:world-eaters-{side}:exalted-eightbound-1"
    assert {simple_id, exalted_id, attached_id} <= options.keys(), options
    assert f"world-eaters-{side}:exalted-eightbound-1" not in options
    assert f"world-eaters-{side}:slaughterbound" not in options
    _assert_stratagem_can_be_declined(session, request)
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=f"{options[simple_id]}:enemy-target",
            result_id="queue6-daemonic-strength-invalid-target",
        )
    initial = session.lifecycle.to_payload()
    saved = session.to_persistence_payload()
    for attacking_id in (simple_id, exalted_id, attached_id):
        branch = LocalGameSession.from_persistence_payload(saved)
        choose(branch, pending_request(branch), options[attacking_id])
        state = branch.lifecycle.state
        assert state is not None
        binding = build_runtime_content_bundle_for_armies(
            config=config, armies=tuple(state.army_definitions)
        ).runtime_modifier_registry
        attacker = rules_unit_view_by_id(state=state, unit_instance_id=attacking_id)
        attacker_model = attacker.alive_models()[0]
        weapon = equipped_weapon_profile_instances_for_model(
            model=attacker_model, army_catalog=config.army_catalog
        )[0]
        for target_slug, heavy in (("eightbound-2", False), ("chaos-rhino", True)):
            target_id = f"world-eaters-{enemy_side}:{target_slug}"
            target_model = rules_unit_view_by_id(
                state=state, unit_instance_id=target_id
            ).alive_models()[0]
            context = AllocatedAttackDamageModifierContext(
                state=state,
                source_phase=BattlePhase.FIGHT,
                attacking_unit_instance_id=attacking_id,
                attacker_model_instance_id=attacker_model.model_instance_id,
                target_unit_instance_id=target_id,
                allocated_model_instance_id=target_model.model_instance_id,
                weapon_profile=weapon.weapon_profile,
                current_value=2,
            )
            modifiers = binding.allocated_attack_damage_modifiers(context)
            if heavy == (attacking_id != simple_id):
                (added,) = modifiers
                assert added.source_id == slaughterband.DAEMONIC_STRENGTH_SOURCE_ID
                assert added.operand == 1
            else:
                assert not modifiers

        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-daemonic-strength:{attacking_id}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def test_endless_pursuit_embarks_the_paired_infantry_at_fight_end() -> None:
    config = queue6_game_config(
        goretrack.DETACHMENT_ID,
        focused_bearer_enhancement=goretrack.aggressive_deployment_definition(),
        starting_scout_bearer_embarked=False,
    )
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    infantry_id = "world-eaters-a:master-of-executions"
    transport_id = "world-eaters-a:chaos-rhino"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-endless-pursuit",
        positions={
            infantry_id: ((35.8, 45.0),),
            transport_id: ((30.0, 45.0),),
            "world-eaters-b:master-of-executions": ((92.0, 45.0),),
            "world-eaters-b:chaos-rhino": ((80.0, 45.0),),
            "world-eaters-a:exalted-eightbound-1": ((46.0, 36.0), (46.0, 37.5), (46.0, 39.0)),
            "world-eaters-a:slaughterbound": ((47.5, 36.0),),
            "world-eaters-b:exalted-eightbound-1": ((97.0, 36.0), (97.0, 37.5), (97.0, 39.0)),
            "world-eaters-b:slaughterbound": ((98.5, 36.0),),
        },
        command_points={"player-a": 1},
    )
    request = reach(session, "use_stratagem")
    options = _targeted_stratagem_options(request, stratagem_id=goretrack.ENDLESS_PURSUIT_ID)
    assert set(options) == {infantry_id}, request
    _assert_stratagem_can_be_declined(session, request)
    choose(session, request, options[infantry_id])
    request = pending_request(session)
    assert request.decision_type == SELECT_EMBARK_TRANSPORT_DECISION_TYPE
    assert {option.option_id for option in request.options} == {
        transport_id,
        DECLINE_EMBARK_OPTION_ID,
    }
    assert isinstance(request.payload, dict)
    assert request.payload["phase"] == "fight"
    context = request.payload["source_context"]
    assert isinstance(context, dict)
    assert context["wholly_within_inches"] == 6

    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id="world-eaters-b:chaos-rhino",
            result_id="queue6-endless-invalid-target",
        )

    saved = session.to_persistence_payload()
    for accept in (False, True):
        branch = LocalGameSession.from_persistence_payload(saved)
        initial = branch.lifecycle.to_payload()
        choose(
            branch, pending_request(branch), transport_id if accept else DECLINE_EMBARK_OPTION_ID
        )
        state = branch.lifecycle.state
        assert state is not None
        cargo = state.transport_cargo_state_for_transport(transport_id)
        assert cargo is not None
        assert cargo.contains_unit(infantry_id) is accept
        (use,) = state.stratagem_use_records
        assert use.targeted_unit_instance_ids == tuple(sorted((infantry_id, transport_id)))
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-endless-pursuit-{accept}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def test_unleash_hell_suppresses_only_a_unit_hit_by_the_selected_vehicle_model() -> None:
    config = queue6_game_config(
        goretrack.DETACHMENT_ID,
        focused_bearer_enhancement=goretrack.unleash_hell_definition(),
    )
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    shooter_id = "world-eaters-a:forgefiend-1"
    target_id = "world-eaters-b:chaos-rhino"
    other_id = "world-eaters-b:forgefiend-1"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-unleash-hell",
        positions={
            shooter_id: ((13.0, 4.0),),
            target_id: ((29.0, 8.0),),
            other_id: ((105.0, 40.0),),
            "world-eaters-a:exalted-eightbound-1": ((10.0, 11.5), (10.0, 13.0), (10.0, 14.5)),
            "world-eaters-a:slaughterbound": ((10.0, 10.0),),
            "world-eaters-b:exalted-eightbound-1": ((98.0, 32.0), (98.0, 33.5), (98.0, 35.0)),
            "world-eaters-b:slaughterbound": ((96.5, 32.0),),
        },
        command_points={},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    request = pending_request(session)
    assert request.decision_type == SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE
    (shooter,) = rules_unit_view_by_id(state=state, unit_instance_id=shooter_id).alive_models()
    assert shooter.model_instance_id in {option.option_id for option in request.options}
    declined = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    choose(declined, pending_request(declined), "decline")
    assert declined.lifecycle.state is not None
    assert not any(
        effect.source_rule_id == goretrack.UNLEASH_HELL_SOURCE_ID
        for effect in declined.lifecycle.state.persisting_effects
    )

    initial = session.lifecycle.to_payload()
    choose(session, request, shooter.model_instance_id)
    declaration = shooting_request(session, shooter_id)
    weapons = [
        row
        for row in weapon_rows(declaration)
        if str(row["wargear_id"]).endswith(":hades-autocannon")
    ]
    assert len(weapons) == 2
    declare_shooting(session, declaration, weapons[:1], [target_id])
    request = _advance_to_native_choice(
        session,
        lambda offered: offered.decision_type == SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
    )
    assert {option.option_id for option in request.options} == {target_id}
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=other_id,
            result_id="queue6-unleash-hell-unhit-target",
        )
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    owner = ViewerContext.for_player("player-a")
    opponent = ViewerContext.for_player("player-b")
    decision = restored.view_for_context(viewer=owner)["pending_decision"]
    observer = restored.view_for_context(viewer=opponent)["pending_decision"]
    assert decision is not None
    assert observer is not None
    assert decision["decision_type"] == SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE
    interaction = decision["interaction"]
    assert interaction is not None
    assert interaction["interaction_kind"] == "finite_option_list"
    assert observer["request_id"] != decision["request_id"]
    assert decision["request_id"] != request.request_id
    for view in (decision, observer):
        assert isinstance(view["payload"], dict)
        assert "attack_sequence_completed_event_id" not in view["payload"]
    contracts = Path(__file__).resolve().parents[4] / "contracts" / "schemas"
    schemas = {
        path.name: json.loads(path.read_text(encoding="utf-8"))
        for path in contracts.glob("*.schema.json")
    }
    registry = EMPTY_REGISTRY
    for schema in schemas.values():
        registry = registry.with_resource(
            schema["$id"], Resource.from_contents(schema, default_specification=DRAFT202012)
        )
    request_validator = cast(
        Validator,
        Draft202012Validator(schemas["decision-request-view.schema.json"], registry=registry),
    )
    request_validator.validate(validate_json_value(decision))
    request_validator.validate(validate_json_value(observer))
    (option,) = decision["options"]
    command = {
        "schema_version": FINITE_SUBMISSION_SCHEMA_VERSION,
        "actor_id": "player-a",
        "option_id": option["option_id"],
        "result_id": "queue6-unleash-hell-public-choice",
    }
    validate_external_request_payload(
        schema_name=FINITE_SUBMISSION_SCHEMA_NAME,
        payload=validate_json_value(command),
        payload_name="Unleash Hell target",
    )
    with pytest.raises(GameLifecycleError, match="does not own the pending decision"):
        restored.submit_viewer_option(
            viewer=opponent,
            request_id=observer["request_id"],
            option_id=option["option_id"],
            result_id="queue6-unleash-hell-opponent-submission",
        )
    response = restored.submit_viewer_option(
        viewer=owner,
        request_id=decision["request_id"],
        option_id=command["option_id"],
        result_id=command["result_id"],
    )
    assert response.status_kind is not LifecycleStatusKind.INVALID, response
    response_validator = cast(
        Validator, Draft202012Validator(schemas["lifecycle-status.schema.json"], registry=registry)
    )
    response_validator.validate(
        {
            "game_id": config.game_id,
            "schema_version": LIFECYCLE_STATUS_SCHEMA_VERSION,
            "status": validate_json_value(redacted_lifecycle_status(response, viewer=owner)),
        }
    )
    state = restored.lifecycle.state
    assert state is not None
    runtime_modifiers = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    ).runtime_modifier_registry
    for unit_id, applies in ((target_id, True), (other_id, False)):
        (model,) = rules_unit_view_by_id(state=state, unit_instance_id=unit_id).alive_models()
        weapon = equipped_weapon_profile_instances_for_model(
            model=model, army_catalog=config.army_catalog
        )[0]
        modifiers = runtime_modifiers.hit_roll_modifiers(
            HitRollModifierContext(
                state=state,
                attacking_unit_instance_id=unit_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=shooter_id,
                weapon_profile=weapon.weapon_profile,
                source_phase=BattlePhase.FIGHT,
            )
        )
        assert [
            entry.operand
            for entry in modifiers
            if entry.source_id == goretrack.UNLEASH_HELL_SOURCE_ID
        ] == ([-1] if applies else [])
    (suppression,) = state.persisting_effects_for_unit(target_id)
    assert suppression.expiration == EffectExpiration.start_turn(
        battle_round=2, player_id="player-a"
    )
    artifact = ReplayArtifact.capture(
        artifact_id="queue6-unleash-hell-suppression",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def test_horrifying_violence_tests_every_enemy_in_engagement_range() -> None:
    opening = LocalGameSession()
    opening.start(queue6_game_config(slaughterband.DETACHMENT_ID))
    pending_request(opening)
    source_id = "attached-unit:world-eaters-b:exalted-eightbound-1"
    first_target = "attached-unit:world-eaters-a:exalted-eightbound-1"
    second_target = "world-eaters-a:eightbound-2"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-horrifying-violence",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((32.3, 32.0), (32.3, 33.5), (32.3, 35.0)),
            "world-eaters-b:slaughterbound": ((33.8, 32.0),),
            second_target: ((34.6, 35.0), (34.6, 36.5), (34.6, 38.0)),
            **{
                f"world-eaters-{side}:khorne-berzerkers-2": tuple(
                    (13.0 + offset + 1.7 * (index % 5), 52.0 + 1.7 * (index // 5))
                    for index in range(10)
                )
                for side, offset in (("a", 0), ("b", 70))
            },
            "world-eaters-a:lord-invocatus": ((21.5, 52.0),),
            "world-eaters-b:lord-invocatus": ((91.5, 52.0),),
        },
        command_points={"player-b": 1},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.COMMAND)
    request = reach(session, "use_stratagem")
    options = _targeted_stratagem_options(
        request, stratagem_id=slaughterband.HORRIFYING_VIOLENCE_ID
    )
    assert request.actor_id == "player-b"
    assert state.current_battle_phase is BattlePhase.COMMAND
    assert source_id in options
    assert "world-eaters-b:forgefiend-1" not in options
    assert first_target not in options
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            option_id=f"{options[source_id]}:non-possessed",
            result_id="queue6-horrifying-invalid-target",
        )
    saved = session.to_persistence_payload()
    initial = session.lifecycle.to_payload()
    for accept in (False, True):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.to_persistence_payload() == saved
        choose(
            branch,
            pending_request(branch),
            options[source_id] if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        )
        tests = tuple(
            BattleShockResult.from_payload(cast(BattleShockResultPayload, result))
            for event in branch.lifecycle.decision_controller.event_log.records
            if event.event_type == "battle_shock_test_resolved"
            and isinstance(event.payload, dict)
            and isinstance(use := event.payload.get("source_stratagem_use"), dict)
            and use.get("stratagem_id") == slaughterband.HORRIFYING_VIOLENCE_ID
            and isinstance(result := event.payload.get("battle_shock_result"), dict)
        )
        assert tuple(test.request.unit_instance_id for test in tests) == (
            (first_target, second_target, "world-eaters-a:forgefiend-1") if accept else ()
        )
        for test in tests:
            assert [
                modifier.operand
                for modifier in test.modified_roll.modifiers
                if modifier.source_id == slaughterband.HORRIFYING_VIOLENCE_SOURCE_ID
            ] == [-1]
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-horrifying-violence-{accept}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def _rhino_disembarkation(
    session: LocalGameSession,
    request: DecisionRequest,
    *,
    passenger_id: str,
    transport_id: str,
    player_id: str,
    mode: DisembarkModeKind,
    transport_status: TransportMovementStatus,
    infantry_origin: tuple[float, float],
    leader_position: tuple[float, float],
) -> PlacementProposalPayload:
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player(player_id)
    assert army is not None
    offer = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert offer.context is not None
    raw_overrides = offer.context["restriction_overrides"]
    assert isinstance(raw_overrides, list)
    overrides = tuple(
        TransportRestrictionOverride.from_payload(cast(TransportRestrictionOverridePayload, row))
        for row in raw_overrides
    )
    passenger = rules_unit_view_by_id(state=state, unit_instance_id=passenger_id)
    x, y = infantry_origin
    placements: list[UnitPlacement] = []
    for component in passenger.living_components:
        unit = component.unit
        models = unit.alive_own_models()
        poses = (
            (Pose.at(*leader_position),)
            if component.role == "leader"
            else tuple(
                Pose.at(x + 1.4 * (index % 5), y + 1.37 * (index // 5))
                for index in range(len(models))
            )
        )
        placements.append(
            UnitPlacement(
                army.army_id,
                player_id,
                unit.unit_instance_id,
                tuple(
                    ModelPlacement(
                        army_id=army.army_id,
                        player_id=player_id,
                        unit_instance_id=unit.unit_instance_id,
                        model_instance_id=model.model_instance_id,
                        pose=pose,
                    )
                    for model, pose in zip(models, poses, strict=True)
                ),
            )
        )
    return PlacementProposalPayload(
        proposal_request_id=request.request_id,
        proposal_kind=ProposalKind.DISEMBARK,
        unit_instance_id=passenger_id,
        placement_kind=BattlefieldPlacementKind.DISEMBARK,
        attempted_rules_unit_placement=RulesUnitPlacement(passenger_id, tuple(placements)),
        transport_unit_instance_id=transport_id,
        disembark_mode=mode,
        transport_movement_status=transport_status,
        restriction_overrides=overrides,
    )


@pytest.mark.parametrize(
    ("fury", "combat"),
    [(False, False), (True, False), (True, True)],
    ids=["aggressive-disembarkation", "fury-tactical", "fury-combat"],
)
def test_paid_rhino_disembark_places_one_passenger_unit_and_replays(
    fury: bool, combat: bool
) -> None:
    config = queue6_game_config(
        goretrack.DETACHMENT_ID,
        focused_bearer_enhancement=goretrack.murderous_onslaught_definition(),
        bearer_in_starting_rhino=not fury,
    )
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    side = "b" if fury else "a"
    player_id = f"player-{side}"
    army_id = f"world-eaters-{side}"
    shooter_id = "world-eaters-a:forgefiend-1"
    rhino_id = f"{army_id}:chaos-rhino"
    enhanced_enemy_rhino = "world-eaters-b:chaos-rhino"
    passenger_id = f"attached-unit:{army_id}:khorne-berzerkers-1"
    stratagem_id = goretrack.FURY_UNLEASHED_ID if fury else goretrack.AGGRESSIVE_DISEMBARKATION_ID
    platform = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=29,
        center_y_inches=8,
        width_inches=20,
        depth_inches=16,
        display_template_id=None,
    )
    session = staged_mirror_fight(
        opening,
        fixture_id=f"queue6-paid-disembark-{fury}-{combat}",
        terrain_features=(
            TerrainFeatureDefinition(
                feature_id="queue6-combat-platform",
                feature_kind=TerrainFeatureKind.HILLS,
                footprint_center_x_inches=29,
                footprint_center_y_inches=8,
                footprint_width_inches=20,
                footprint_depth_inches=16,
                rules_footprint_polygon=platform.footprint_polygon,
                display_geometry=platform,
                floors=(
                    TerrainFloorDefinition(
                        floor_id="queue6-combat-platform-top",
                        center_x_inches=29,
                        center_y_inches=8,
                        bottom_z_inches=5.5,
                        width_inches=4.6,
                        depth_inches=3.1,
                        thickness_inches=0.12,
                    ),
                    TerrainFloorDefinition(
                        floor_id="queue6-combat-platform-overlook",
                        center_x_inches=29,
                        center_y_inches=8,
                        bottom_z_inches=9.4,
                        width_inches=4.3,
                        depth_inches=4.3,
                        thickness_inches=0.12,
                    ),
                ),
            ),
        )
        if combat
        else (),
        elevation_by_unit={rhino_id: 5.5, "world-eaters-a:angron": 9.4} if combat else None,
        positions={
            **({"world-eaters-a:angron": ((29.0, 8.0),)} if combat else {}),
            **({} if fury else {"world-eaters-a:chaos-rhino": ((22.0, 10.0),)}),
            enhanced_enemy_rhino: (((29.0, 8.0) if fury else (22.0, 18.55)),),
            shooter_id: (((13.0, 4.0) if fury else (12.0, 30.0)),),
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={player_id: 2},
    )
    state = session.lifecycle.state
    assert state is not None
    phase = BattlePhase.SHOOTING if fury else BattlePhase.MOVEMENT
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    if fury:
        request = pending_request(session)
        while request.decision_type == "use_stratagem":
            choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
            request = pending_request(session)
        request = shooting_request(session, shooter_id)
        weapons = [
            row
            for row in weapon_rows(request)
            if str(row["wargear_id"]).endswith(":hades-autocannon")
        ]
        assert len(weapons) == 2
        shots = weapons if combat else weapons[:1]
        declare_shooting(session, request, shots, [rhino_id] * len(shots))
    request = _advance_to_native_choice(
        session,
        lambda offered: bool(_targeted_stratagem_options(offered, stratagem_id=stratagem_id)),
    )
    options = _targeted_stratagem_options(request, stratagem_id=stratagem_id)
    assert set(options) == {rhino_id}
    _assert_stratagem_can_be_declined(session, request)
    choose(session, request, options[rhino_id])
    request = pending_request(session)
    assert request.decision_type == SELECT_REACTIVE_DISEMBARK
    assert {option.option_id for option in request.options} == {
        passenger_id,
        DECLINE_REACTIVE_DISEMBARK,
    }
    declined = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    choose(declined, pending_request(declined), DECLINE_REACTIVE_DISEMBARK)
    assert declined.lifecycle.state is not None
    cargo = declined.lifecycle.state.transport_cargo_state_for_transport(rhino_id)
    assert cargo is not None
    assert cargo.contains_unit(f"{army_id}:khorne-berzerkers-1")
    choose(session, request, passenger_id)

    request = pending_request(session)
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert proposal.phase == phase.value
    assert proposal.context is not None
    assert proposal.context["allowed_disembark_modes"] == (
        ["tactical_disembark", "combat_disembark"] if fury else ["tactical_disembark"]
    )
    submission = _rhino_disembarkation(
        session,
        request,
        passenger_id=passenger_id,
        transport_id=rhino_id,
        player_id=player_id,
        mode=(
            DisembarkModeKind.COMBAT_DISEMBARK if combat else DisembarkModeKind.TACTICAL_DISEMBARK
        ),
        transport_status=TransportMovementStatus.NOT_MOVED,
        infantry_origin=((26.3, 9.39) if combat else (26.25, 10.32)) if fury else (19.2, 14.5),
        leader_position=((25.25, 8.4) if combat else (24.7, 10.1)) if fury else (17.65, 14.2),
    )
    distances = tuple(
        override.wholly_within_inches for override in submission.restriction_overrides
    )
    assert distances == (() if fury else (6,))
    if not combat:
        placement = submission.attempted_rules_unit_placement
        assert placement is not None
        too_far = tuple(
            replace(
                component,
                model_placements=tuple(
                    replace(model, pose=Pose.at(model.pose.position.x, model.pose.position.y + 10))
                    for model in component.model_placements
                ),
            )
            for component in placement.component_unit_placements
        )
        invalid = session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id="queue6-rhino-cargo-out-of-range",
            payload=validate_json_value(
                replace(
                    submission,
                    attempted_rules_unit_placement=RulesUnitPlacement(passenger_id, too_far),
                ).to_payload()
            ),
        )
        assert invalid.status_kind is LifecycleStatusKind.INVALID
    initial = session.lifecycle.to_payload()
    restored = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    outcome = restored.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="queue6-rhino-cargo-valid-placement",
        payload=validate_json_value(submission.to_payload()),
    )
    assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.payload
    restored_state = restored.lifecycle.state
    assert restored_state is not None
    if combat:
        for _ in range(128):
            if any(
                event.event_type == COMBAT_DISEMBARK_BATTLE_SHOCK_EVENT
                for event in restored.lifecycle.decision_controller.event_log.records
            ):
                break
            request = pending_request(restored)
            choose(restored, request, request.options[0].option_id)
        else:
            raise AssertionError("Combat Disembark did not apply Battle-shock.")
    disembarked = restored_state.disembarked_unit_state_for_unit(
        player_id=player_id,
        battle_round=restored_state.battle_round,
        unit_instance_id=passenger_id,
    )
    assert disembarked is not None
    assert disembarked.disembark_mode is submission.disembark_mode
    (event,) = (
        event.payload
        for event in restored.lifecycle.decision_controller.event_log.records
        if event.event_type == "unit_disembarked"
    )
    assert isinstance(event, dict)
    assert event["unit_instance_id"] == passenger_id
    if combat:
        assert disembarked.battle_shocked_until == "until_cleared"
        assert not disembarked.can_declare_charge
        assert pending_request(restored).decision_type != SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
        assert restored_state.command_point_total(player_id) == 1
    elif fury:
        request = pending_request(restored)
        assert request.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
        assert any(
            option.option_id != DECLINE_TRIGGERED_MOVEMENT_OPTION_ID for option in request.options
        )
        assert isinstance(request.payload, dict)
        descriptor = request.payload["descriptor"]
        assert isinstance(descriptor, dict)
        assert descriptor["source_rule_id"] == goretrack.FURY_UNLEASHED_SOURCE_ID
        assert isinstance(distance := descriptor["max_distance_inches"], (int, float))
        (eligible,) = cast(list[dict[str, object]], request.payload["eligible_units"])
        raw_replay = eligible["replay_payload"]
        assert isinstance(raw_replay, dict)
        roll = DiceRollState.from_payload(cast(DiceRollStatePayload, raw_replay["distance_roll"]))
        assert distance == roll.original_result.total + 2
        choose(restored, request, DECLINE_TRIGGERED_MOVEMENT_OPTION_ID)
        assert restored_state.command_point_total(player_id) == 1
        next_request = pending_request(restored)
        assert not _targeted_stratagem_options(
            next_request, stratagem_id=goretrack.UNRELENTING_ADVANCE_ID
        )
    else:
        assert event["post_engaged_enemy_unit_instance_ids"] == [enhanced_enemy_rhino]
        overwatch_targets = fire_overwatch_target_unit_ids(
            state=restored_state, player_id="player-b"
        )
        assert passenger_id not in overwatch_targets
        assert shooter_id in overwatch_targets
        native = build_runtime_content_bundle_for_armies(
            config=config, armies=tuple(restored_state.army_definitions)
        ).runtime_modifier_registry
        assert [
            item.operand
            for item in native.charge_roll_modifiers(
                ChargeRollModifierContext(restored_state, passenger_id, ())
            )
            if item.source_id == goretrack.RUSH_TO_THE_FRAY_SOURCE_ID
        ] == [1]
        assert all(
            item.source_id != goretrack.RUSH_TO_THE_FRAY_SOURCE_ID
            for item in native.charge_roll_modifiers(
                ChargeRollModifierContext(restored_state, shooter_id, ())
            )
        )
        model = rules_unit_view_by_id(
            state=restored_state, unit_instance_id=passenger_id
        ).alive_models()[0]
        weapon = next(
            equipped.weapon_profile
            for equipped in equipped_weapon_profile_instances_for_model(
                model=model, army_catalog=config.army_catalog
            )
            if equipped.weapon_profile.range_profile.kind is RangeProfileKind.MELEE
        )
        assert (
            WeaponKeyword.LANCE
            in native.modified_weapon_profile(
                WeaponProfileModifierContext(
                    state=restored_state,
                    source_phase=BattlePhase.FIGHT,
                    attacking_unit_instance_id=passenger_id,
                    attacker_model_instance_id=model.model_instance_id,
                    target_unit_instance_id=enhanced_enemy_rhino,
                    weapon_profile=weapon,
                )
            ).keywords
        )
    artifact = ReplayArtifact.capture(
        artifact_id=f"queue6-paid-disembark-{fury}-{combat}",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


def _continue_stationary_until(
    session: LocalGameSession,
    matches: Callable[[DecisionRequest], bool],
) -> DecisionRequest:
    choices = ContinuationChoices()
    for index in range(100):
        request = pending_request(session)
        if matches(request):
            return request
        if request.is_parameterized_submission_request():
            assert request.decision_type == "submit_stratagem_target_proposal", request
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"queue6-phase-cargo-advance-{index}",
                payload=choices.generate_payload(request=request),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
        else:
            choose(session, request, choices.choose_option(request=request))
    raise AssertionError("The phase-cargo fixture did not reach the expected native choice.")


def test_fight_end_embark_is_starting_cargo_in_the_other_players_movement() -> None:
    config = queue6_game_config(
        goretrack.DETACHMENT_ID,
        focused_bearer_enhancement=goretrack.aggressive_deployment_definition(),
        berzerkers_on_foot=True,
    )
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    transport_id = "world-eaters-b:chaos-rhino"
    passenger_id = "world-eaters-b:khorne-berzerkers-1"
    starting_passenger_id = "world-eaters-b:master-of-executions"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-opposing-fight-end-cargo",
        positions={
            transport_id: ((96.0, 48.0),),
            passenger_id: tuple(
                (93.25 + 1.4 * (index % 5), 50.32 + 1.37 * (index // 5)) for index in range(10)
            ),
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={"player-b": 3},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    request = _continue_stationary_until(
        session,
        lambda offered: (
            offered.actor_id == "player-b"
            and passenger_id
            in _targeted_stratagem_options(offered, stratagem_id=goretrack.ENDLESS_PURSUIT_ID)
        ),
    )
    assert state.active_player_id == "player-a"
    assert state.current_battle_phase is BattlePhase.FIGHT
    cargo = state.transport_cargo_state_for_transport(transport_id)
    assert cargo is not None
    assert cargo.started_phase_embarked_unit_instance_ids == (starting_passenger_id,)
    assert cargo.phase_start_window_id is not None
    prior_window_id = cargo.phase_start_window_id
    choose(
        session,
        request,
        _targeted_stratagem_options(request, stratagem_id=goretrack.ENDLESS_PURSUIT_ID)[
            passenger_id
        ],
    )
    request = pending_request(session)
    assert request.decision_type == SELECT_EMBARK_TRANSPORT_DECISION_TYPE
    replay_start = session.lifecycle.to_payload()
    choose(session, request, transport_id)

    checkpoint = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    request = _continue_stationary_until(
        restored,
        lambda offered: (
            offered.actor_id == "player-b"
            and offered.decision_type == "use_stratagem"
            and restored.lifecycle.state is not None
            and restored.lifecycle.state.current_battle_phase is BattlePhase.MOVEMENT
        ),
    )
    state = restored.lifecycle.state
    assert state is not None
    assert state.battle_round == 1
    assert state.active_player_id == "player-b"
    cargo = state.transport_cargo_state_for_transport(transport_id)
    assert cargo is not None
    assert cargo.phase_start_window_id is not None
    assert cargo.phase_start_window_id != prior_window_id
    assert set(cargo.started_phase_embarked_unit_instance_ids) == {
        passenger_id,
        starting_passenger_id,
    }
    spatial_probe = restored.fork().lifecycle.state
    assert spatial_probe is not None
    spatial_hash = spatial_probe.physical_proposal_context_hash()
    spatial_probe.replace_transport_cargo_state(
        replace(cargo, phase_start_window_id=prior_window_id)
    )
    assert spatial_probe.physical_proposal_context_hash() == spatial_hash
    spatial_probe.replace_transport_cargo_state(cargo.with_disembarked_unit(passenger_id))
    assert spatial_probe.physical_proposal_context_hash() != spatial_hash

    pay = _targeted_stratagem_options(request, stratagem_id=goretrack.AGGRESSIVE_DISEMBARKATION_ID)

    for aggressive in (False, True):
        branch = restored.fork()
        request = pending_request(branch)
        if aggressive:
            choose(branch, request, pay[transport_id])
            request = pending_request(branch)
            assert request.decision_type == SELECT_REACTIVE_DISEMBARK
            choose(branch, request, passenger_id)
        else:
            request = _continue_stationary_until(
                branch, lambda offered: offered.decision_type == "select_movement_unit"
            )
            choose(branch, request, passenger_id)
            request = pending_request(branch)
            assert request.decision_type == "select_movement_action"
            choose(branch, request, "disembark")

        request = pending_request(branch)
        placement = _rhino_disembarkation(
            branch,
            request,
            passenger_id=passenger_id,
            transport_id=transport_id,
            player_id="player-b",
            mode=DisembarkModeKind.TACTICAL_DISEMBARK,
            transport_status=TransportMovementStatus.NOT_MOVED,
            infantry_origin=(93.25, 50.32),
            leader_position=(91.7, 50.1),
        )
        outcome = branch.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=f"queue6-next-turn-disembark:{aggressive}",
            payload=validate_json_value(placement.to_payload()),
        )
        assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.to_payload()
        state = branch.lifecycle.state
        assert state is not None
        cargo = state.transport_cargo_state_for_transport(transport_id)
        assert cargo is not None
        assert not cargo.contains_unit(passenger_id)
        assert cargo.unit_disembarked_this_phase(passenger_id)
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-opposing-fight-end-through-movement:{aggressive}",
            initial_lifecycle_payload=replay_start,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def test_reactive_rhino_passenger_eligibility_uses_each_actual_phase_start() -> None:
    config = replace(
        queue6_game_config(
            goretrack.DETACHMENT_ID,
            focused_bearer_enhancement=goretrack.aggressive_deployment_definition(),
            berzerkers_on_foot=True,
        ),
        turn_order=("player-b", "player-a"),
    )
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    transport_id = "world-eaters-b:chaos-rhino"
    passenger_id = "world-eaters-b:khorne-berzerkers-1"
    starting_passenger_id = "world-eaters-b:master-of-executions"
    shooter_id = "world-eaters-a:forgefiend-1"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-phase-cargo",
        positions={
            # Keep the shooting pair in autocannon range and outside Fire Overwatch range.
            transport_id: ((65.0, 8.0),),
            "world-eaters-a:chaos-rhino": ((7.0, 55.0),),
            passenger_id: tuple(
                (62.25 + 1.4 * (index % 5), 10.87 + 1.37 * (index // 5)) for index in range(10)
            ),
            shooter_id: ((33.0, 15.0),),
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={"player-b": 2},
        active_player="player-b",
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    request = _advance_to_native_choice(
        session, lambda offered: offered.decision_type == "select_movement_unit"
    )
    choose(session, request, passenger_id)
    choose(session, pending_request(session), "normal_move")
    request = pending_request(session)
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert proposal.movement_phase_action is not None
    assert state.battlefield_state is not None
    paths = tuple(
        (
            model.model_instance_id,
            (model.pose, Pose.at(model.pose.position.x, model.pose.position.y - 0.55)),
        )
        for model in state.battlefield_state.unit_placement_by_id(passenger_id).model_placements
    )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="queue6-phase-cargo-normal-move",
        payload=validate_json_value(
            MovementProposalPayload(
                request.request_id,
                proposal.proposal_kind,
                passenger_id,
                proposal.movement_phase_action,
                PathWitness.for_paths(leading_first_translation_paths(paths, dx=0, dy=-0.55)),
                movement_mode="normal",
            ).to_payload()
        ),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    request = pending_request(session)
    assert request.decision_type == SELECT_EMBARK_TRANSPORT_DECISION_TYPE
    choose(session, request, transport_id)
    cargo = state.transport_cargo_state_for_transport(transport_id)
    assert cargo is not None
    assert cargo.contains_unit(passenger_id)
    assert cargo.started_phase_embarked_unit_instance_ids == (starting_passenger_id,)
    initial = session.lifecycle.to_payload()
    aggressive = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    request = _advance_to_native_choice(
        aggressive,
        lambda r: (
            transport_id
            in _targeted_stratagem_options(r, stratagem_id=goretrack.AGGRESSIVE_DISEMBARKATION_ID)
        ),
    )
    choose(
        aggressive,
        request,
        _targeted_stratagem_options(request, stratagem_id=goretrack.AGGRESSIVE_DISEMBARKATION_ID)[
            transport_id
        ],
    )
    request = pending_request(aggressive)
    assert request.decision_type == SELECT_REACTIVE_DISEMBARK
    assert {option.option_id for option in request.options} == {
        starting_passenger_id,
        DECLINE_REACTIVE_DISEMBARK,
    }
    with pytest.raises(DecisionError, match="not in the finite action space"):
        aggressive.submit_option(
            request_id=request.request_id,
            option_id=passenger_id,
            result_id="queue6-aggressive-reject-current-phase-cargo",
        )

    _continue_stationary_until(
        session,
        lambda request: (
            state.current_battle_phase is BattlePhase.SHOOTING
            and state.active_player_id == "player-a"
            and request.decision_type == "select_shooting_unit"
        ),
    )
    assert state.battle_round == 1
    cargo = state.transport_cargo_state_for_transport(transport_id)
    assert cargo is not None
    assert cargo.contains_unit(passenger_id)
    assert cargo.unit_started_phase_embarked(passenger_id)
    assert (
        cargo.phase_start_window_id
        == phase_start_window(
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id="player-a",
            phase=BattlePhase.MOVEMENT,
        ).window_id
    )
    request = shooting_request(session, shooter_id)
    weapon = next(
        row for row in weapon_rows(request) if str(row["wargear_id"]).endswith(":hades-autocannon")
    )
    declare_shooting(session, request, [weapon], [transport_id])
    request = _advance_to_native_choice(
        session,
        lambda r: (
            transport_id in _targeted_stratagem_options(r, stratagem_id=goretrack.FURY_UNLEASHED_ID)
        ),
    )
    choose(
        session,
        request,
        _targeted_stratagem_options(request, stratagem_id=goretrack.FURY_UNLEASHED_ID)[
            transport_id
        ],
    )
    request = pending_request(session)
    assert request.decision_type == SELECT_REACTIVE_DISEMBARK
    assert {option.option_id for option in request.options} == {
        passenger_id,
        DECLINE_REACTIVE_DISEMBARK,
    }
    choose(session, request, passenger_id)
    assert pending_request(session).is_parameterized_submission_request()
    artifact = ReplayArtifact.capture(
        artifact_id="queue6-cross-phase-cargo",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


@pytest.mark.parametrize(
    ("enhanced", "threshold"), [(False, 6), (True, 5)], ids=["native", "frenzied-focus"]
)
def test_frenzied_focus_uses_the_native_hit_threshold(enhanced: bool, threshold: int) -> None:
    config = queue6_game_config(
        slaughterband.DETACHMENT_ID,
        focused_bearer_enhancement=(
            slaughterband.frenzied_focus_definition()
            if enhanced
            else slaughterband.killing_clarity_definition()
        ),
    )
    session = LocalGameSession()
    session.start(config)
    pending_request(session)
    persisted = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(persisted)
    state = restored.lifecycle.state
    assert state is not None
    unit_id = "attached-unit:world-eaters-a:exalted-eightbound-1"
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    model = unit.alive_models()[0]
    (weapon, *_) = equipped_weapon_profile_instances_for_model(
        model=model, army_catalog=config.army_catalog
    )
    hit = resolve_hit_thresholds(
        HitRollMinimumUnmodifiedSuccessContext(
            state=state,
            source_phase=BattlePhase.FIGHT,
            attacking_unit_instance_id=unit_id,
            attacker_model_instance_id=model.model_instance_id,
            target_unit_instance_id="world-eaters-b:chaos-rhino",
            weapon_profile=weapon.weapon_profile,
            targeting_rule_ids=(),
            current_minimum_unmodified_success=2,
        )
    )
    assert hit.critical_threshold == threshold
    source_id = (
        f"{slaughterband.FRENZIED_FOCUS_SOURCE_ID}:"
        "critical-hit-with-living-bearer:set_contextual_status"
    )
    assert (source_id in hit.source_ids) is enhanced


@pytest.mark.parametrize("warp", [False, True], ids=["smash-through", "warp-stalkers"])
def test_paid_terrain_and_enemy_model_transit_have_distinct_rules(warp: bool) -> None:
    opening = LocalGameSession()
    config = queue6_game_config(
        slaughterband.DETACHMENT_ID if warp else goretrack.DETACHMENT_ID,
        focused_bearer_enhancement=(
            slaughterband.killing_clarity_definition()
            if warp
            else goretrack.murderous_onslaught_definition()
        ),
    )
    opening.start(config)
    pending_request(opening)
    session = staged_mirror_fight(
        opening,
        fixture_id=f"queue6-paid-transit-{warp}",
        terrain_features=() if warp else (blocking_wall(),),
        positions={
            **({} if warp else {"world-eaters-a:chaos-rhino": ((15.0, 27.0),)}),
            "world-eaters-a:exalted-eightbound-1": ((30.0, 32.0), (30.0, 33.5), (30.0, 35.0)),
            "world-eaters-a:slaughterbound": ((28.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
        },
        command_points={"player-a": 1},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    card_id = slaughterband.WARP_STALKERS_ID if warp else goretrack.SMASH_THROUGH_ID
    unit_id = (
        "attached-unit:world-eaters-a:exalted-eightbound-1"
        if warp
        else "world-eaters-a:chaos-rhino"
    )
    request = _advance_to_native_choice(
        session, lambda offered: bool(_targeted_stratagem_options(offered, stratagem_id=card_id))
    )
    options = _targeted_stratagem_options(request, stratagem_id=card_id)
    assert unit_id in options
    wrong_type = "world-eaters-a:chaos-rhino" if warp else "world-eaters-a:exalted-eightbound-2"
    assert wrong_type not in options
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id="queue6-transit-invalid-target",
            option_id=f"{options[unit_id]}:wrong-model-type",
        )
    saved = session.to_persistence_payload()
    initial = session.lifecycle.to_payload()
    for accept in (False, True):
        branch = LocalGameSession.from_persistence_payload(saved)
        choose(
            branch,
            pending_request(branch),
            options[unit_id] if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        )
        state = branch.lifecycle.state
        assert state is not None
        unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        effects = tuple(effect for _, effect in rules_unit_persisting_effects(state, unit_id))
        for mode in ("normal", "advance"):
            assert movement_transit_through_terrain_features_allowed(
                effects, owner_player_id="player-a", movement_mode=mode, unit_keywords=unit.keywords
            ) is (accept and not warp)
            permissions = movement_model_transit_permissions_from_effects(
                effects, owner_player_id="player-a", movement_mode=mode, model_allegiance="enemy"
            )
            if accept and warp:
                (permission,) = permissions
                assert set(permission.excluded_model_keyword_any) == {"MONSTER", "VEHICLE"}
                assert permission.enemy_engagement_range_transit
                assert not permission.enemy_engagement_range_end_allowed
                assert permission.desperate_escape_tests_auto_passed
            else:
                assert not permissions
        assert not movement_transit_through_terrain_features_allowed(
            effects,
            owner_player_id="player-a",
            movement_mode="normal",
            unit_keywords=unit.keywords,
            nonlevel=True,
        )
        if not warp:
            movement = _advance_to_native_choice(
                branch, lambda offered: offered.decision_type == "select_movement_unit"
            )
            choose(branch, movement, unit_id)
            choose(branch, pending_request(branch), "normal_move")
            request = pending_request(branch)
            proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert proposal.movement_phase_action is not None
            assert state.battlefield_state is not None
            (model,) = state.battlefield_state.unit_placement_by_id(unit_id).model_placements
            destination = Pose.at(25.0, 27.0)
            outcome = branch.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"queue6-smash-through-wall-{accept}",
                payload=validate_json_value(
                    MovementProposalPayload(
                        request.request_id,
                        proposal.proposal_kind,
                        unit_id,
                        proposal.movement_phase_action,
                        PathWitness.for_paths(
                            ((model.model_instance_id, (model.pose, destination)),)
                        ),
                        movement_mode="normal",
                    ).to_payload()
                ),
            )
            if accept:
                assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.to_payload()
            else:
                assert outcome.status_kind is LifecycleStatusKind.INVALID
                assert "impassable" in str(outcome.payload) or "terrain" in str(outcome.payload)
        artifact = ReplayArtifact.capture(
            artifact_id=f"queue6-{card_id}-transit-{accept}",
            initial_lifecycle_payload=initial,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


@pytest.mark.parametrize("has_bearer", [False, True], ids=["other-unit", "bearers-unit"])
def test_killing_clarity_resolves_only_the_bearers_attributed_destruction(has_bearer: bool) -> None:
    config = queue6_game_config(slaughterband.DETACHMENT_ID)
    opening = LocalGameSession()
    opening.start(config)
    pending_request(opening)
    session = LocalGameSession.from_persistence_payload(opening.to_persistence_payload())
    state = session.lifecycle.state
    assert state is not None
    decisions = session.lifecycle.decision_controller
    attacker_id = (
        "attached-unit:world-eaters-a:exalted-eightbound-1"
        if has_bearer
        else "world-eaters-a:exalted-eightbound-2"
    )
    attacker = rules_unit_view_by_id(state=state, unit_instance_id=attacker_id)
    model = attacker.alive_models()[0]
    (weapon, *_) = equipped_weapon_profile_instances_for_model(
        model=model, army_catalog=config.army_catalog
    )
    target = rules_unit_view_by_id(state=state, unit_instance_id="world-eaters-b:chaos-rhino")
    attribution = ModelDestructionAttribution.for_attack(
        destroying_player_id="player-a",
        attacking_unit_instance_id=attacker_id,
        attacking_model_instance_id=model.model_instance_id,
        weapon_profile=weapon.weapon_profile,
        attack_context_id="queue6:killing-clarity:attack",
    )
    destruction = decisions.event_log.append(
        "model_destroyed",
        {
            **attribution.to_payload(),
            "target_unit_instance_id": target.unit_instance_id,
            "model_instance_id": target.alive_models()[0].model_instance_id,
        },
    )
    assert isinstance(destruction.payload, dict)
    context = UnitDestroyedContext(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.FIGHT,
        model_destroyed_event_id=destruction.event_id,
        model_destroyed_payload=destruction.payload,
        destroying_player_id="player-a",
        destroyed_unit_instance_id=target.unit_instance_id,
        destroyed_player_id="player-b",
        sequencing_active_player_id="player-a",
    )
    runtime = build_runtime_content_bundle_for_armies(
        config=config, armies=tuple(state.army_definitions)
    )
    hooks = runtime.unit_destroyed_hook_registry
    candidates = tuple(
        candidate
        for candidate in hooks.candidates_for(context)
        if candidate.participant.source_rule_id == slaughterband.KILLING_CLARITY_SOURCE_ID
    )
    if not has_bearer:
        assert not candidates
        return
    (candidate,) = candidates
    candidate.activate()
    (resolved,) = tuple(
        event
        for event in decisions.event_log.records
        if event.event_type == "killing_clarity_resolved"
    )
    assert isinstance(resolved.payload, dict)
    assert resolved.payload["model_destroyed_event_id"] == destruction.event_id
    assert resolved.payload["destroying_unit_instance_id"] == attacker_id
    (roll_event,) = (
        event
        for event in decisions.event_log.records
        if event.event_type == "dice_rolled"
        and isinstance(event.payload, dict)
        and event.payload.get("roll_id") == resolved.payload["roll_id"]
    )
    roll = DiceRollResult.from_payload(cast(DiceRollResultPayload, roll_event.payload))
    assert state.command_point_total("player-a") == int(roll.total >= 4)
    assert not any(
        candidate.participant.source_rule_id == slaughterband.KILLING_CLARITY_SOURCE_ID
        for candidate in hooks.candidates_for(context)
    )


def test_rapid_manifestation_uses_committed_deep_strike_and_prevents_charging() -> None:
    opening = LocalGameSession()
    opening.start(queue6_game_config(slaughterband.DETACHMENT_ID))
    pending_request(opening)
    arrival_id = "world-eaters-a:exalted-eightbound-2"
    enemy_id = "world-eaters-b:exalted-eightbound-2"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-rapid-manifestation",
        positions={
            "world-eaters-a:exalted-eightbound-1": ((27.0, 32.0), (27.0, 33.5), (27.0, 35.0)),
            "world-eaters-a:slaughterbound": ((25.5, 32.0),),
            "world-eaters-b:exalted-eightbound-1": ((101.0, 32.0), (101.0, 33.5), (101.0, 35.0)),
            "world-eaters-b:slaughterbound": ((99.5, 32.0),),
            enemy_id: ((95.0, 54.0), (95.0, 55.6), (95.0, 57.2)),
            "world-eaters-b:goremongers": tuple(
                (109.0 + 1.6 * (index // 2), 47.0 + 1.6 * (index % 2)) for index in range(8)
            ),
        },
        command_points={"player-a": 1},
        reserves=(
            ReserveState.declared_before_battle(
                player_id="player-a",
                unit_instance_id=arrival_id,
                reserve_kind=ReserveKind.DEEP_STRIKE,
            ),
        ),
    )
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    state.battle_round = 2
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    placed_units = {
        placement.unit_instance_id
        for army in state.battlefield_state.placed_armies
        if army.army_id == "world-eaters-a"
        for placement in army.unit_placements
    }
    board_units = tuple(
        view.unit_instance_id
        for view in rules_unit_views_from_armies(armies=tuple(state.army_definitions))
        if placed_units.intersection(view.component_unit_instance_ids)
    )
    state.movement_phase_state = MovementPhaseState(
        battle_round=2,
        active_player_id="player-a",
        selected_unit_ids=board_units,
        moved_unit_ids=board_units,
    )
    request = pending_request(session)
    while request.decision_type == "use_stratagem":
        choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        request = pending_request(session)
    choose(session, request, arrival_id)
    action = pending_request(session)
    (deep_strike,) = (
        option.option_id
        for option in action.options
        if isinstance(option.payload, dict)
        and option.payload.get(INGRESS_PLACEMENT_KIND_KEY) == BattlefieldPlacementKind.DEEP_STRIKE
    )
    choose(session, action, deep_strike)
    window = pending_request(session)
    options = _targeted_stratagem_options(window, stratagem_id=slaughterband.RAPID_MANIFESTATION_ID)
    assert tuple(options) == (arrival_id,)
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=window.request_id,
            option_id=f"{options[arrival_id]}:{enemy_id}",
            result_id="queue6-rapid:unoffered-unit",
        )
    saved = session.to_persistence_payload()
    initial = session.lifecycle.to_payload()
    declined = LocalGameSession.from_persistence_payload(saved)
    choose(declined, pending_request(declined), DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    restored = LocalGameSession.from_persistence_payload(saved)
    choose(restored, pending_request(restored), options[arrival_id])

    def arrive(branch: LocalGameSession, *, x: float, result_id: str) -> LifecycleStatus:
        request = pending_request(branch)
        proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
        branch_state = branch.lifecycle.state
        assert branch_state is not None
        unit = rules_unit_view_by_id(state=branch_state, unit_instance_id=arrival_id)
        placement = UnitPlacement(
            army_id="world-eaters-a",
            player_id="player-a",
            unit_instance_id=arrival_id,
            model_placements=tuple(
                ModelPlacement(
                    army_id="world-eaters-a",
                    player_id="player-a",
                    unit_instance_id=arrival_id,
                    model_instance_id=model.model_instance_id,
                    pose=Pose.at(x, 54.0 + index * 1.6),
                )
                for index, model in enumerate(unit.alive_models())
            ),
        )
        return branch.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload=validate_json_value(
                PlacementProposalPayload(
                    request.request_id,
                    proposal.proposal_kind,
                    arrival_id,
                    BattlefieldPlacementKind.DEEP_STRIKE,
                    placement,
                ).to_payload()
            ),
        )

    declined_status = arrive(declined, x=86.6, result_id="queue6-rapid:outside-six-inside-nine")
    assert declined_status.status_kind is LifecycleStatusKind.INVALID, declined_status.payload
    too_close_status = arrive(restored.fork(), x=88.0, result_id="queue6-rapid:inside-six")
    assert too_close_status.status_kind is LifecycleStatusKind.INVALID, too_close_status.payload
    paid_status = arrive(restored, x=86.6, result_id="queue6-rapid:outside-six")
    if paid_status.status_kind is LifecycleStatusKind.INVALID:
        assert isinstance(paid_status.payload, dict)
        pytest.fail(str(paid_status.payload.get("violations")))
    restored_state = restored.lifecycle.state
    assert restored_state is not None
    arrival = restored_state.reserve_state_for_unit(arrival_id)
    assert arrival is not None
    assert arrival.status is ReserveStatus.ARRIVED
    assert charge_forbidden_by_effects(state=restored_state, unit_instance_id=arrival_id)
    assert not charge_forbidden_by_effects(state=restored_state, unit_instance_id=enemy_id)
    artifact = ReplayArtifact.capture(
        artifact_id="queue6-rapid-manifestation",
        initial_lifecycle_payload=initial,
        final_lifecycle=restored.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


@pytest.mark.parametrize(
    ("paid", "vehicle", "valid"),
    [(False, False, False), (True, False, True), (True, True, False)],
    ids=["decline-infantry", "paid-infantry", "paid-vehicle-engagement"],
)
def test_warp_stalkers_resolves_normal_paths_against_the_physical_enemy(
    paid: bool, vehicle: bool, valid: bool
) -> None:
    opening = LocalGameSession()
    opening.start(
        queue6_game_config(
            slaughterband.DETACHMENT_ID,
            focused_bearer_enhancement=slaughterband.killing_clarity_definition(),
        )
    )
    pending_request(opening)
    own = "world-eaters-a:exalted-eightbound-1"
    leader = "world-eaters-a:slaughterbound"
    unit_id = f"attached-unit:{own}"
    enemy = "world-eaters-b:chaos-rhino" if vehicle else "world-eaters-b:exalted-eightbound-2"
    session = staged_mirror_fight(
        opening,
        fixture_id="queue6-warp-native-path",
        positions={
            own: ((50.0, 50.0), (50.0, 51.6), (50.0, 53.2)),
            leader: ((48.2, 53.2),),
            "world-eaters-b:exalted-eightbound-1": ((99.0, 32.0), (99.0, 33.5), (99.0, 35.0)),
            "world-eaters-b:slaughterbound": ((97.5, 32.0),),
            enemy: ((54.0, 46.0),) if vehicle else ((54.0, 48.8), (54.0, 47.2), (54.0, 45.6)),
        },
        command_points={"player-a": 1},
    )
    state = session.lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    window = _advance_to_native_choice(
        session,
        lambda issued: bool(
            _targeted_stratagem_options(issued, stratagem_id=slaughterband.WARP_STALKERS_ID)
        ),
    )
    option = _targeted_stratagem_options(window, stratagem_id=slaughterband.WARP_STALKERS_ID)
    initial = session.lifecycle.to_payload()
    session = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    choose(
        session,
        pending_request(session),
        option[unit_id] if paid else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    )
    movement = _advance_to_native_choice(
        session, lambda request: request.decision_type == "select_movement_unit"
    )
    choose(session, movement, unit_id)
    choose(session, pending_request(session), "normal_move")
    request = pending_request(session)
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    action = proposal.movement_phase_action
    assert action is not None
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    models = sorted(
        (
            model
            for component_id in (own, leader)
            for model in state.battlefield_state.unit_placement_by_id(component_id).model_placements
        ),
        key=lambda model: -model.pose.position.x,
    )
    if vehicle:
        nearest = min(models, key=lambda model: model.pose.position.y)
        (carrier_placement,) = state.battlefield_state.unit_placement_by_id(enemy).model_placements
        (carrier_model,) = rules_unit_view_by_id(state=state, unit_instance_id=enemy).alive_models()
        closest_pose = Pose.at(carrier_placement.pose.position.x, nearest.pose.position.y)
        moving_model = rules_unit_view_by_id(state=state, unit_instance_id=unit_id).model_by_id(
            nearest.model_instance_id
        )
        clearance = DistanceMeasurementContext.from_models(
            geometry_model_for_placement(
                model=moving_model, placement=replace(nearest, pose=closest_pose)
            ),
            geometry_model_for_placement(model=carrier_model, placement=carrier_placement),
        ).closest_distance_inches()
        assert (
            0 < clearance <= state.runtime_ruleset_descriptor().engagement_policy.horizontal_inches
        )

    witness = PathWitness.for_paths(
        tuple(
            (
                model.model_instance_id,
                (model.pose, Pose.at(model.pose.position.x + 8, model.pose.position.y)),
            )
            for model in models
        )
    )
    outcome = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"queue6-warp-path:{paid}:{vehicle}",
        payload=validate_json_value(
            MovementProposalPayload(
                request.request_id,
                proposal.proposal_kind,
                unit_id,
                action,
                witness,
                movement_mode="normal",
            ).to_payload()
        ),
    )
    if valid:
        assert outcome.status_kind is not LifecycleStatusKind.INVALID, outcome.to_payload()
        artifact = ReplayArtifact.capture(
            artifact_id="queue6-warp-native-path",
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly
    else:
        assert outcome.status_kind is LifecycleStatusKind.INVALID
        if vehicle:
            assert "enemy_engagement_range_transit_forbidden" in str(outcome.payload)
            assert "enemy_model_transit_forbidden" not in str(outcome.payload)
        else:
            assert "enemy_model_base_crossed" in str(outcome.payload)
