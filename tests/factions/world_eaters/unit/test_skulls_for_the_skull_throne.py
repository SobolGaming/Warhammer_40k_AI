"""Native Fight casualty and additional round-long Blessings."""

from dataclasses import replace
from typing import cast

import pytest
from tests.destruction_occurrence_fixture_helpers import (
    begin_rule_model_destruction_for_fixture,
    destroy_rule_model_for_fixture,
)
from tests.factions.world_eaters.gameplay_helpers import (
    ENEMY,
    SOURCE,
    complete_activation,
    events,
    gameplay_session,
    reach,
    select_blessings,
    submit_gameplay_request,
)
from tests.factions.world_eaters.world_eaters_helpers import _unit_by_id
from tests.phase15c_fight_order_helpers import fight_config, fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tools.generate_berzerkers_development_catalog import (
    CHAOS_TERMINATORS,
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    EnhancementAssignment,
    WarlordSelection,
    muster_army,
)
from warhammer40k_core.engine.battlefield_state import geometry_model_for_placement
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.core_ability_materialization import (
    record_core_deadly_demise_sources_for_unit,
)
from warhammer40k_core.engine.damage_allocation import DamageKind, apply_damage_to_model
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    EffectExpirationKind,
    PersistingEffect,
)
from warhammer40k_core.engine.faction_content.common import (
    payload_object,
    payload_string,
    payload_string_tuple,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    blessings_reroll,
    reborn_in_blood,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
    skulls_for_the_skull_throne as skulls,
)
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.interaction_metadata import interaction_descriptor_for_request
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.lifecycle_destruction_prevalidation import (
    SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.list_validation import (
    AttachmentDeclaration,
    UnitMusterSelection,
    resolve_wargear_selections,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.engine.unit_factory import UnitFactoryError
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearBearerAssignment,
    WargearSelection,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.shapely_backend import base_footprint_within_bounds
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_favoured_of_khorne_v995 as favoured,
)

_PREFIX = f"use-stratagem:{skulls.STRATAGEM_ID}:target:"


@pytest.mark.parametrize("accept", [True, False])
def test_fight_casualty_offers_skulls_to_its_destroying_unit(accept: bool) -> None:
    session = gameplay_session(game_id="we-icon-outcome-0", lethal=True, skulls=True)
    state = session.lifecycle.state
    assert state is not None
    decisions = session.lifecycle.decision_controller
    state.gain_command_points(
        player_id="player-a",
        amount=3,
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
        source_id="fixture:initial-cp",
    )
    existing = army_rule.BlessingOfKhorne.UNBRIDLED_BLOODLUST
    select_blessings(session, existing)
    initial = session.lifecycle.to_payload()
    for _ in range(35):
        request = pending_request(session)
        if any(option.option_id.startswith(_PREFIX) for option in request.options):
            break
        submit_gameplay_request(session, request)
    else:
        raise AssertionError(
            ("Character death did not offer Skulls.", events(session, "model_destroyed"))
        )

    assert request.actor_id == "player-a"
    assert {option.option_id for option in request.options} == {
        f"{_PREFIX}{SOURCE}",
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    }
    context = payload_object(payload_object(request.payload)["stratagem_context"])
    trigger = payload_object(context["trigger_payload"])
    assert trigger[skulls.DESTROYING_UNITS] == [SOURCE]
    (victim,) = _unit_by_id(state, ENEMY).own_models
    assert trigger["destroyed_model_instance_id"] == victim.model_instance_id
    assert not victim.is_alive
    assert state.current_battle_phase is BattlePhase.FIGHT

    option_id = f"{_PREFIX}{SOURCE}" if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID
    status = session.submit_option(
        request_id=request.request_id,
        result_id="choose-skulls",
        option_id=option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert state.command_point_total("player-a") == (2 if accept else 3)
    additional_roll_id = None
    if accept:
        pending = pending_request(session)
        assert pending.decision_type == SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE
        (rolled,) = events(session, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
        checkpoint = session.lifecycle.to_payload()
        assert GameLifecycle.from_payload(checkpoint).to_payload() == checkpoint
        wrong_actor = replace(
            DecisionResult.for_request(
                request=pending,
                result_id="wrong-actor",
                selected_option_id=pending.options[0].option_id,
            ),
            actor_id="player-b",
        )
        status = session.lifecycle.submit_decision(wrong_actor)
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert session.lifecycle.to_payload() == checkpoint
        additional_roll_id = rolled["roll_id"]
        assert rolled[skulls.TRIGGER_EVENT_ID] == trigger[skulls.TRIGGER_EVENT_ID]
        assert rolled["bloodshed_points_spent"] == 1
        assert not any("reborn" in option.option_id for option in pending.options)
        assert all(
            payload_object(option.payload)["selected_blessing_ids"] != [existing.value]
            for option in pending.options
        )
        option = pending.options[0]
        selected = payload_object(option.payload)["selected_blessing_ids"]
        assert isinstance(selected, list)
        assert len(selected) == 1
        (selected_id,) = selected
        assert isinstance(selected_id, str)
        status = session.submit_option(
            request_id=pending.request_id,
            result_id="choose-additional-blessing",
            option_id=option.option_id,
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
        assert set(army_rule.active_blessings_for_player(state, player_id="player-a")) == {
            existing,
            selected_id,
        }
        assert (
            army_rule.bloodshed_points_available(
                state, event_log=decisions.event_log, player_id="player-a"
            )
            == 0
        )
        active = [
            effect
            for effect in state.persisting_effects
            if effect.effect_id.endswith(":additional-blessing")
        ]
        assert len(active) == 1
        assert active[0].expiration.expiration_kind is EffectExpirationKind.END_BATTLE_ROUND
        assert active[0].expiration.battle_round == state.battle_round
        assert active[0].started_phase is not None
        assert active[0].started_phase.value == "fight"
    else:
        assert not events(session, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
        assert army_rule.active_blessings_for_player(state, player_id="player-a") == (existing,)

    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id="skulls-native-fight",
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay
    if accept:
        next_roll = reach(session, "select_faction_rule_battle_round_option", limit=80)
        assert state.battle_round == 2
        assert not army_rule.active_blessings_for_player(state, player_id="player-a")
        next_pool = payload_object(payload_object(next_roll.payload)["roll_state"])
        original_result = payload_object(next_pool["original_result"])
        assert original_result["roll_id"] != additional_roll_id


def test_skulls_waits_for_both_targets_of_a_split_melee_sequence() -> None:
    session = gameplay_session(
        game_id="we-icon-outcome-0",
        lethal=True,
        melee_attacks=6,
        extra_enemy_x=8,
        skulls=True,
    )
    lifecycle = session.lifecycle
    state = lifecycle.state
    assert state is not None
    state.gain_command_points(
        player_id="player-a",
        amount=3,
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
        source_id="fixture:initial-cp",
    )
    existing = army_rule.BlessingOfKhorne.UNBRIDLED_BLOODLUST
    select_blessings(session, existing)
    initial = lifecycle.to_payload()
    declared = reach(session, "submit_melee_declaration")
    melee = MeleeDeclarationProposalRequest.from_decision_request(declared)
    (weapon,) = map(payload_object, melee.available_weapons)
    targets = (ENEMY, "army-beta:next-enemy")
    engaged_targets = weapon["engaged_target_unit_instance_ids"]
    assert isinstance(engaged_targets, list)
    assert set(engaged_targets) == set(targets)
    status = session.submit_parameterized_payload(
        request_id=declared.request_id,
        result_id="split-three-attacks-per-character",
        payload={
            "proposal_request_id": melee.request_id,
            "proposal_kind": melee.proposal_kind,
            "player_id": melee.actor_id,
            "battle_round": melee.battle_round,
            "unit_instance_id": melee.unit_instance_id,
            "source_decision_request_id": melee.source_decision_request_id,
            "source_decision_result_id": melee.source_decision_result_id,
            "declarations": [
                {
                    "attacker_model_instance_id": weapon["model_instance_id"],
                    "weapon_instance_id": weapon["weapon_instance_id"],
                    "wargear_id": weapon["wargear_id"],
                    "weapon_profile_id": weapon["weapon_profile_id"],
                    "target_allocations": [
                        {"target_unit_instance_id": target, "attacks": 3} for target in targets
                    ],
                }
            ],
        },
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    log = lifecycle.decision_controller.event_log
    for _ in range(35):
        order = pending_request(session)
        if order.decision_type == "resolve_sequencing_order" and all(
            skulls.SOURCE_ID in option.option_id for option in order.options
        ):
            break
        assert not any(option.option_id.startswith(_PREFIX) for option in order.options)
        assert not events(session, "attack_sequence_completed")
        assert state.command_point_total("player-a") == 3
        assert army_rule.active_blessings_for_player(state, player_id="player-a") == (existing,)
        submit_gameplay_request(session, order)
    else:
        raise AssertionError("Expected two Skulls destruction occurrences after the split attack.")

    (first, second) = (event for event in log.records if event.event_type == "model_destroyed")
    (complete,) = (
        event for event in log.records if event.event_type == "attack_sequence_completed"
    )
    assert {
        payload_string(payload_object(event.payload), "target_unit_instance_id")
        for event in (first, second)
    } == set(targets)
    sequence_id = payload_object(complete.payload)["sequence_id"]
    assert all(
        payload_object(event.payload)["sequence_id"] == sequence_id for event in (first, second)
    )
    first_prefix = log.records[: log.records.index(complete)]
    assert first in first_prefix
    assert second in first_prefix
    assert not any(
        event.event_type
        in (
            army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT,
            "world_eaters_additional_blessings_resolved",
            "command_points_spent",
        )
        or (event.event_type == "decision_requested" and skulls.SOURCE_ID in str(event.payload))
        for event in first_prefix
    )
    assert len(order.options) == 2
    ordered_first = next(option for option in order.options if first.event_id in option.option_id)
    status = session.submit_option(
        request_id=order.request_id,
        result_id="select-first-casualty",
        option_id=ordered_first.option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    offer = reach(session, "use_stratagem")
    assert offer.actor_id == "player-a"
    eligibility = payload_object(payload_object(offer.payload)["stratagem_context"])
    assert payload_object(eligibility["trigger_payload"]) == {
        skulls.TRIGGER_EVENT_ID: first.event_id,
        "destroyed_model_instance_id": payload_object(first.payload)["model_instance_id"],
        skulls.DESTROYING_UNITS: [SOURCE],
    }
    pending_offer = lifecycle.to_payload()
    assert GameLifecycle.from_payload(pending_offer).to_payload() == pending_offer
    status = session.submit_option(
        request_id=offer.request_id, result_id="use-split-skulls", option_id=f"{_PREFIX}{SOURCE}"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    selection = pending_request(session)
    interaction = interaction_descriptor_for_request(selection)
    assert interaction["interaction_kind"] == "opportunity_window"
    assert interaction["submission_kind"] == "finite"
    assert interaction["constraints"]["candidate_option_ids"] == [
        option.option_id for option in selection.options
    ]
    martial_excellence = army_rule.BlessingOfKhorne.MARTIAL_EXCELLENCE
    option = next(
        option
        for option in selection.options
        if payload_object(option.payload)["selected_blessing_ids"] == [martial_excellence.value]
    )
    status = session.submit_option(
        request_id=selection.request_id,
        result_id="add-martial-excellence",
        option_id=option.option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.to_payload()
    assert state.command_point_total("player-a") == 2
    assert set(army_rule.active_blessings_for_player(state, player_id="player-a")) == {
        existing,
        martial_excellence,
    }
    complete_activation(session, SOURCE)
    (rolled,) = events(session, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
    assert rolled[skulls.TRIGGER_EVENT_ID] == first.event_id
    assert len(events(session, "command_points_spent")) == 1
    assert (
        len(
            [
                event
                for event in log.records
                if event.event_type == "decision_requested"
                and payload_object(event.payload)["decision_type"] == "use_stratagem"
                and _PREFIX in str(event.payload)
            ]
        )
        == 1
    )
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id="skulls-split-melee",
            initial_lifecycle_payload=initial,
            final_lifecycle=lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay


def test_fight_destruction_of_vehicle_model_never_offers_skulls() -> None:
    session = gameplay_session(
        game_id="we-icon-outcome-0", lethal=True, skulls=True, infantry_target=False
    )
    state = session.lifecycle.state
    assert state is not None
    state.gain_command_points(
        player_id="player-a",
        amount=3,
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
        source_id="fixture:initial-cp",
    )
    complete_activation(session, SOURCE)
    assert len(events(session, "model_destroyed")) == 1
    assert not events(session, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)
    assert all(
        not option.option_id.startswith(_PREFIX)
        for decision in session.lifecycle.decision_controller.records
        for option in decision.request.options
    )


def test_nonterminal_character_in_opponents_fight_and_phase_limit() -> None:
    session = gameplay_session(
        game_id="skulls-opponent-fight",
        skulls=True,
        enemy_bodyguards=True,
        extra_enemy_x=35,
        turn_player_id="player-b",
    )
    state = session.lifecycle.state
    assert state is not None
    decisions = session.lifecycle.decision_controller
    state.gain_command_points(
        player_id="player-a",
        amount=3,
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
        source_id="fixture:initial-cp",
    )
    (attacker,) = _unit_by_id(state, SOURCE).own_models
    first = destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=_unit_by_id(state, ENEMY).own_models[0].model_instance_id,
        destroying_player_id="player-a",
        source_unit_id=SOURCE,
        source_model_id=attacker.model_instance_id,
    )
    assert (
        army_rule.bloodshed_points_available(
            state, event_log=decisions.event_log, player_id="player-a"
        )
        == 0
    )
    second = destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=_unit_by_id(state, "army-beta:next-enemy").own_models[0].model_instance_id,
        destroying_player_id="player-a",
        source_unit_id=SOURCE,
        source_model_id=attacker.model_instance_id,
    )
    assert (
        army_rule.bloodshed_points_available(
            state, event_log=decisions.event_log, player_id="player-a"
        )
        == 1
    )
    assert all(
        model.is_alive for model in _unit_by_id(state, "army-beta:enemy-bodyguard").own_models
    )
    for _ in range(20):
        request = pending_request(session)
        if any(option.option_id.startswith(_PREFIX) for option in request.options):
            break
        assert state.current_battle_phase is BattlePhase.FIGHT
        submit_gameplay_request(session, request)
    else:
        raise AssertionError("Nonterminal Character death did not offer Skulls.")
    assert request.actor_id == "player-a"
    context = payload_object(payload_object(request.payload)["stratagem_context"])
    assert context["active_player_id"] == "player-b"
    assert payload_object(context["trigger_payload"])[skulls.TRIGGER_EVENT_ID] == first.event_id
    assert [
        option.option_id for option in request.options if option.option_id.startswith(_PREFIX)
    ] == [
        f"{_PREFIX}{SOURCE}",
    ]
    status = session.submit_option(
        request_id=request.request_id,
        result_id="opponent-fight-skulls",
        option_id=f"{_PREFIX}{SOURCE}",
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    selection = pending_request(session)
    pool = latest_roll_state(decisions=decisions, roll_id=_roll_id(selection))
    assert len(pool.current_values) == 9
    status = session.submit_option(
        request_id=selection.request_id,
        result_id="opponent-fight-blessing",
        option_id=selection.options[0].option_id,
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    used = [use for use in state.stratagem_use_records if use.stratagem_id == skulls.STRATAGEM_ID]
    assert len(used) == 1
    from warhammer40k_core.engine.rule_trigger_state import rule_trigger_history

    history = rule_trigger_history(decisions)
    (second_trigger,) = (
        trigger
        for trigger in history.observed
        if trigger.conflict_id == f"model-destruction:{second.event_id}"
    )
    for _ in range(20):
        if second_trigger.trigger_id in rule_trigger_history(decisions).completed:
            break
        request = pending_request(session)
        assert all(not option.option_id.startswith(_PREFIX) for option in request.options)
        assert state.current_battle_phase is BattlePhase.FIGHT
        submit_gameplay_request(session, request)
    else:
        raise AssertionError("The second model destruction did not complete.")
    assert state.command_point_total("player-a") == 2


_WARBAND = ("berzerker-warband",)
_SL = "slaughterbound"
_BODYGUARD = "exalted-eightbound-1"
_ANGRON = "angron"
_INVOCATUS = "lord-invocatus"
_ANGRON_REROLL = pack.WRATHFUL_PRESENCE_MODES[pack.BLOOD_GODS_FAVOUR_MODE].source_id


@pytest.fixture(scope="module")
def skulls_roster() -> tuple[PlayerArmyList, CanonicalCatalogPackage]:
    roster = load_player_army_list(ROSTER_PATH)
    assert roster.declared_total_points == 1985
    return roster, build_catalog_package(roster, retained_source_rows(roster))


def _roster_slice(
    stock: tuple[PlayerArmyList, CanonicalCatalogPackage],
    *,
    player_a: dict[str, str],
    phase: BattlePhase,
    poses: dict[str, tuple[Pose, ...]],
    game_id: str,
    include_favoured: bool = False,
    enemy_wounds: int | None = None,
    seed: str | None = None,
) -> LocalGameSession:
    roster, package = stock
    stock_selections = {row.selection.unit_selection_id: row.selection for row in roster.units}
    catalog = package.army_catalog
    if enemy_wounds is not None:
        invocatus = catalog.datasheet_by_id(stock_selections[_INVOCATUS].datasheet_id)
        wounded = replace(
            invocatus,
            model_profiles=tuple(
                replace(
                    profile,
                    characteristics=tuple(
                        CharacteristicValue.from_raw(Characteristic.WOUNDS, enemy_wounds)
                        if characteristic.characteristic is Characteristic.WOUNDS
                        else characteristic
                        for characteristic in profile.characteristics
                    ),
                )
                for profile in invocatus.model_profiles
            ),
        )
        catalog = replace(
            catalog,
            datasheets=tuple(wounded if row == invocatus else row for row in catalog.datasheets),
        )
    config = fight_config(
        game_id=game_id,
        alpha_unit_ids=("killer",),
        enemy_unit_ids=("enemy",),
        datasheet_id="000004103",
        model_profile_id="000004103:slaughterbound",
        model_count=1,
        catalog=catalog,
        alpha_faction_id="world-eaters",
        alpha_detachment_ids=_WARBAND,
        enemy_faction_id="world-eaters",
        enemy_detachment_ids=_WARBAND,
    )
    alpha, beta = config.army_muster_requests
    alpha = replace(
        alpha,
        unit_selections=tuple(
            replace(stock_selections[stock_id], unit_selection_id=selection)
            for selection, stock_id in player_a.items()
        ),
        attachment_declarations=(AttachmentDeclaration("killer", "bodyguard"),)
        if "bodyguard" in player_a
        else (),
        warlord_selection=roster.warlord_selection if _ANGRON in player_a else None,
    )
    if include_favoured:
        alpha = replace(
            alpha,
            detachment_selection=replace(
                alpha.detachment_selection, enhancement_ids=(favoured.ENHANCEMENT_ID,)
            ),
            enhancement_assignments=(
                EnhancementAssignment(
                    enhancement_id=favoured.ENHANCEMENT_ID,
                    target_unit_selection_id="killer",
                    model_profile_id="000004103:slaughterbound",
                    model_index=1,
                    source_id=favoured.SOURCE_ID,
                ),
            ),
        )
    beta = replace(
        beta,
        unit_selections=(replace(stock_selections[_INVOCATUS], unit_selection_id="enemy"),),
    )
    config = replace(
        config,
        army_muster_requests=(alpha, beta),
        model_geometries=package.model_geometries,
        private_rng_seed=config.private_rng_seed if seed is None else seed,
    )
    lifecycle, _ = fight_lifecycle(
        game_id=game_id,
        alpha_unit_ids=tuple(player_a),
        enemy_unit_ids=("enemy",),
        origins={},
        poses_by_unit_key=poses,
        config=config,
        battle_phase=phase,
        record_deployment=True,
    )
    return LocalGameSession(lifecycle)


def _choose(session: LocalGameSession, request: DecisionRequest, option_id: str) -> None:
    assert any(option.option_id == option_id for option in request.options), request
    status = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:{option_id}",
        option_id=option_id,
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status


def _ready_skulls(session: LocalGameSession) -> DecisionRequest:
    for _ in range(50):
        request = pending_request(session)
        if request.actor_id == "player-a" and any(
            option.option_id.startswith(_PREFIX) for option in request.options
        ):
            return request
        if request.decision_type == "select_faction_rule_battle_round_option":
            _choose(session, request, "world_eaters:blessings:none")
            continue
        _submit_or_complete_phase(session, request)
    raise AssertionError(("No Skulls choice.", events(session, "model_destroyed")))


def _submit_or_complete_phase(session: LocalGameSession, request: DecisionRequest) -> None:
    passed = next(
        (
            option
            for option in request.options
            if option.option_id
            in {
                "complete_charge_phase",
                "complete_shooting_phase",
                "complete_movement_phase",
                DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            }
        ),
        None,
    )
    if passed is not None:
        _choose(session, request, passed.option_id)
    else:
        submit_gameplay_request(session, request)


def _roll_id(request: DecisionRequest) -> str:
    roll_id = payload_object(request.payload)["roll_id"]
    assert isinstance(roll_id, str)
    return roll_id


def _reroll_one(session: LocalGameSession, *, source_id: str, index: int) -> str:
    request = pending_request(session)
    payload = payload_object(request.payload)
    assert payload["submission_kind"] == blessings_reroll.SUBMISSION_KIND
    assert payload["source_rule_id"] == source_id
    roll_id = _roll_id(request)
    _choose(session, request, f"add-die-{index}")
    _choose(session, pending_request(session), "finish")
    roll = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    assert len(roll.rerolls) >= 1
    assert index in roll.rerolled_indices()
    return roll_id


def test_slaughterbound_deadly_demise_qualifies_friendly_character(
    skulls_roster: tuple[PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    session = _roster_slice(
        skulls_roster,
        player_a={"killer": _SL, "bodyguard": _BODYGUARD, "victim": _INVOCATUS},
        phase=BattlePhase.FIGHT,
        game_id="skulls-friendly-demise",
        seed=f"{2:064x}",
        poses={
            "killer": (Pose.at(10, 10),),
            "bodyguard": (Pose.at(12, 10), Pose.at(13.9, 10), Pose.at(12.9, 11.9)),
            "victim": (Pose.at(10, 14.5),),
            "enemy": (Pose.at(40, 40),),
        },
    )
    state = session.lifecycle.state
    assert state is not None
    killer = _unit_by_id(state, "army-alpha:killer")
    victim_unit = _unit_by_id(state, "army-alpha:victim")
    victim = victim_unit.own_models[0]
    assert victim.wounds_remaining is not None
    apply_damage_to_model(
        state=state,
        target_unit_instance_id=victim_unit.unit_instance_id,
        model_instance_id=victim.model_instance_id,
        damage=victim.wounds_remaining - 1,
        damage_kind=DamageKind.NORMAL,
    )
    rows = record_core_deadly_demise_sources_for_unit(state=state, unit=killer)
    assert len(rows) == 1
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_kind=CommandPointSourceKind.OTHER,
        source_id="fixture:skulls-demise-cp",
    )
    enemy = _unit_by_id(state, "army-beta:enemy")
    formation_id = "attached-unit:army-alpha:bodyguard"
    fixture_kill = "fixture:skulls-trigger-slaughterbound-demise"
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=fixture_kill,
            source_rule_id=fixture_kill,
            owner_player_id="player-b",
            target_unit_instance_ids=(formation_id,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhase.FIGHT,
            expiration=EffectExpiration.end_battle_round(battle_round=state.battle_round),
            effect_payload={"effect_kind": "fixture_casualties"},
        )
    )
    # Stage the first death through the Core rule-destruction host. Its native
    # Deadly Demise can pause for allocation among the remaining Bodyguards.
    destroy_model_with_rule_reactions(
        state=state,
        decisions=session.lifecycle.decision_controller,
        model_instance_id=killer.own_model_ids()[0],
        rules_unit_instance_id=formation_id,
        destroying_player_id="player-b",
        source_rule_id=fixture_kill,
        source_effect_ids=(fixture_kill,),
        source_phase=BattlePhase.FIGHT,
        source_step="ability_resolution",
        source_result_id=f"{fixture_kill}:result",
        completion_event_type="fixture_casualty_resolved",
        completion_event_payload={"model_instance_id": killer.own_model_ids()[0]},
        source_rules_unit_instance_id=enemy.unit_instance_id,
        source_model_instance_id=enemy.own_model_ids()[0],
    )
    request = _ready_skulls(session)
    (casualty,) = [
        event
        for event in events(session, "model_destroyed")
        if event["model_instance_id"] == victim.model_instance_id
    ]
    assert casualty["destroying_player_id"] == "player-a"
    assert casualty["source_model_instance_id"] == killer.own_model_ids()[0]
    assert (
        payload_object(casualty["destruction_provenance"])["destruction_source_kind"]
        == "deadly_demise"
    )
    target_id = casualty["source_rules_unit_instance_id"]
    assert target_id == "attached-unit:army-alpha:bodyguard"
    assert request.actor_id == "player-a"
    trigger = payload_object(payload_object(request.payload)["stratagem_context"])
    assert payload_object(trigger["trigger_payload"])["destroyed_model_instance_id"] == (
        victim.model_instance_id
    )
    assert f"{_PREFIX}{target_id}" in {option.option_id for option in request.options}
    assert any(model.is_alive for model in _unit_by_id(state, "army-alpha:bodyguard").own_models)
    _choose(session, request, f"{_PREFIX}{target_id}")
    assert state.command_point_total("player-a") == 0


@pytest.mark.parametrize(
    "first",
    [favoured.SOURCE_ID, _ANGRON_REROLL],
    ids=[
        "favoured-first",
        "blood-gods-favour-first",
    ],
)
def test_native_favoured_rerolls_round_start_and_skulls_in_same_round(
    skulls_roster: tuple[PlayerArmyList, CanonicalCatalogPackage],
    first: str,
) -> None:
    session = _roster_slice(
        skulls_roster,
        player_a={"killer": _SL, _ANGRON: _ANGRON},
        phase=BattlePhase.COMMAND,
        poses={
            "killer": (Pose.at(10, 10),),
            "enemy": (Pose.at(13, 10),),
            _ANGRON: (Pose.at(30, 30),),
        },
        game_id="skulls-reroll-native",
        include_favoured=True,
        enemy_wounds=1,
    )
    state = session.lifecycle.state
    assert state is not None
    initial = session.lifecycle.to_payload()
    request = pending_request(session)
    if request.actor_id == "player-b":
        _choose(session, request, "world_eaters:blessings:none")
        request = pending_request(session)
    _choose(session, request, pack.BLOOD_GODS_FAVOUR_MODE)
    order = pending_request(session)
    (first_round_choice,) = [
        option for option in order.options if option.option_id.endswith(f":{favoured.SOURCE_ID}")
    ]
    _choose(session, order, first_round_choice.option_id)
    round_roll_id = _reroll_one(session, source_id=favoured.SOURCE_ID, index=0)
    request = pending_request(session)
    assert payload_object(request.payload)["source_rule_id"] == _ANGRON_REROLL
    _choose(session, request, "finish")
    _choose(session, pending_request(session), "world_eaters:blessings:none")

    request = _ready_skulls(session)
    assert state.battle_round == 1
    assert state.current_battle_phase is BattlePhase.FIGHT
    _choose(session, request, f"{_PREFIX}army-alpha:killer")
    order = pending_request(session)
    assert {option.option_id for option in order.options} == {
        _ANGRON_REROLL,
        favoured.SOURCE_ID,
    }
    _choose(session, order, first)

    skulls_roll_id = _reroll_one(session, source_id=first, index=0)
    checkpoint = session.lifecycle.to_payload()
    session = LocalGameSession(GameLifecycle.from_payload(checkpoint))
    assert session.lifecycle.to_payload() == checkpoint
    pending = pending_request(session)
    assert "add-die-0" not in {option.option_id for option in pending.options}
    second = favoured.SOURCE_ID if first == _ANGRON_REROLL else _ANGRON_REROLL
    assert _reroll_one(session, source_id=second, index=1) == skulls_roll_id

    assert round_roll_id != skulls_roll_id
    roll = latest_roll_state(
        decisions=session.lifecycle.decision_controller, roll_id=skulls_roll_id
    )
    assert roll.rerolled_indices() == (0, 1)
    selection = pending_request(session)
    assert reborn_in_blood.OPTION_ID not in {option.option_id for option in selection.options}
    _choose(session, selection, selection.options[0].option_id)
    final = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(final).to_payload() == final
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id="skulls-native-rerolls",
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay


def test_skulls_triple_six_cannot_return_destroyed_angron(
    skulls_roster: tuple[PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    session = _roster_slice(
        skulls_roster,
        player_a={"killer": _SL, _ANGRON: _ANGRON},
        phase=BattlePhase.FIGHT,
        game_id="skulls-reborn-scope",
        seed=f"{3:064x}",
        poses={
            "killer": (Pose.at(10, 10),),
            _ANGRON: (Pose.at(30, 30),),
            "enemy": (Pose.at(40, 40),),
        },
    )
    state = session.lifecycle.state
    assert state is not None
    decisions = session.lifecycle.decision_controller
    killer = _unit_by_id(state, "army-alpha:killer")
    enemy = _unit_by_id(state, "army-beta:enemy")
    angron = _unit_by_id(state, "army-alpha:angron")
    state.clear_model_destruction_reaction_sources(model_instance_id=angron.own_model_ids()[0])
    destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=angron.own_model_ids()[0],
        destroying_player_id="player-b",
        source_unit_id=enemy.unit_instance_id,
        source_model_id=enemy.own_model_ids()[0],
    )
    destroy_rule_model_for_fixture(
        state=state,
        decisions=decisions,
        model_id=enemy.own_model_ids()[0],
        destroying_player_id="player-a",
        source_unit_id=killer.unit_instance_id,
        source_model_id=killer.own_model_ids()[0],
    )
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_kind=CommandPointSourceKind.OTHER,
        source_id="fixture:skulls-reborn-cp",
    )
    _choose(session, _ready_skulls(session), f"{_PREFIX}{killer.unit_instance_id}")
    selection = pending_request(session)
    roll = latest_roll_state(decisions=decisions, roll_id=_roll_id(selection))
    assert roll.current_values.count(6) >= 3
    army = state.army_definition_for_player("player-a")
    assert army is not None
    assert reborn_in_blood.destroyed_source_unit(state=state, army=army) is not None
    assert reborn_in_blood.OPTION_ID not in {option.option_id for option in selection.options}


_LORD_OF_SKULLS = "lord-of-skulls"
_DEFAULT_LORD_POSE = Pose.at(37, 30)
_LORD_PROFILE = f"{pack.KHORNE_LORD_OF_SKULLS_DATASHEET_ID}:khorne-lord-of-skulls"


def _stock_lord_of_skulls() -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id=_LORD_OF_SKULLS,
            datasheet_id=pack.KHORNE_LORD_OF_SKULLS_DATASHEET_ID,
            model_profile_selections=(ModelProfileSelection(_LORD_PROFILE, 1),),
        ),
        declared_points=505,
    )


@pytest.fixture(scope="module")
def avalanche_rosters() -> tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage]:
    return _avalanche_rosters(include_idol=False)


@pytest.fixture(scope="module")
def idol_rosters() -> tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage]:
    return _avalanche_rosters(include_idol=True)


def _avalanche_rosters(
    *, include_idol: bool
) -> tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage]:
    submitted = load_player_army_list(ROSTER_PATH)
    stock = {unit.selection.unit_selection_id: unit for unit in submitted.units}
    terminators = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            unit_selection_id="terminators",
            datasheet_id=CHAOS_TERMINATORS,
            model_profile_selections=(
                ModelProfileSelection(f"{CHAOS_TERMINATORS}:terminator-champion", 1),
                ModelProfileSelection(f"{CHAOS_TERMINATORS}:chaos-terminators", 4),
            ),
        ),
        declared_points=175,
    )
    (price,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record("world-eaters").detachments
        if detachment.detachment_id == pack.BERZERKER_WARBAND_ID
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == "favoured-of-khorne"
    )
    assert price.points == 20
    assert submitted.warlord_selection is not None
    alpha = replace(
        submitted,
        army_list_id="avalanche-favoured-stock",
        name="Adamantine Avalanche stock fixture",
        detachment_selection=replace(
            submitted.detachment_selection,
            detachment_ids=(*_WARBAND, pack.BUTCHERS_OF_KHORNE_ID),
            enhancement_ids=(favoured.ENHANCEMENT_ID,),
        ),
        units=(
            stock[_ANGRON],
            replace(stock[_SL], declared_points=110),
            terminators,
            replace(
                terminators, selection=replace(terminators.selection, unit_selection_id="rear")
            ),
        ),
        declared_total_points=790,
        attachment_declarations=(),
        enhancement_assignments=(
            EnhancementAssignment(
                enhancement_id=favoured.ENHANCEMENT_ID,
                target_unit_selection_id=_SL,
                model_profile_id="000004103:slaughterbound",
                model_index=1,
                source_id=price.source_id,
            ),
        ),
        dedicated_transport_manifests=(),
    )
    enemy = stock[_INVOCATUS]
    (jakhals,) = (unit for unit in submitted.units if unit.selection.datasheet_id == "000002628")
    beta = replace(
        alpha,
        army_list_id="avalanche-enemy-stock",
        name="Lord Invocatus and Jakhals stock fixture",
        detachment_selection=replace(
            alpha.detachment_selection,
            detachment_ids=_WARBAND,
            enhancement_ids=(),
        ),
        units=(
            replace(enemy, selection=replace(enemy.selection, unit_selection_id="enemy")),
            replace(jakhals, selection=replace(jakhals.selection, unit_selection_id="survivors")),
        ),
        declared_total_points=enemy.declared_points + jakhals.declared_points,
        enhancement_assignments=(),
        warlord_selection=WarlordSelection(
            model_profile_id=enemy.selection.model_profile_selections[0].model_profile_id,
            model_index=1,
            unit_selection_id="enemy",
            source_id="avalanche-stock-fixture:warlord",
        ),
    )
    if include_idol:
        lord = _stock_lord_of_skulls()
        alpha = replace(
            alpha,
            units=(*alpha.units, lord),
            declared_total_points=alpha.declared_total_points + lord.declared_points,
        )
    # The battle shares a catalog for both actual rosters.
    catalog_inventory = replace(
        alpha,
        units=(*alpha.units, *beta.units),
        declared_total_points=alpha.declared_total_points + beta.declared_total_points,
    )
    rows = retained_source_rows(catalog_inventory)
    return alpha, beta, build_catalog_package(catalog_inventory, rows)


def _avalanche_session(
    rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
    *,
    phase: BattlePhase,
    engaged: bool,
    icon: bool = False,
    turn_player_id: str = "player-a",
    game_id: str = "we-stock-avalanche",
    idol_pose: Pose = _DEFAULT_LORD_POSE,
) -> LocalGameSession:
    alpha, beta, package = rosters
    if icon:
        (jakhals,) = (
            unit for unit in beta.units if unit.selection.unit_selection_id == "survivors"
        )
        alpha = replace(
            alpha,
            units=(
                *alpha.units,
                replace(jakhals, selection=replace(jakhals.selection, unit_selection_id="icon")),
            ),
            declared_total_points=alpha.declared_total_points + jakhals.declared_points,
        )
    alpha_ids = tuple(unit.selection.unit_selection_id for unit in alpha.units)
    config = fight_config(
        game_id=game_id,
        alpha_unit_ids=(_SL,),
        enemy_unit_ids=("enemy",),
        datasheet_id="000004103",
        model_profile_id="000004103:slaughterbound",
        model_count=1,
        catalog=package.army_catalog,
        alpha_faction_id="world-eaters",
        alpha_detachment_ids=_WARBAND,
        enemy_faction_id="world-eaters",
        enemy_detachment_ids=_WARBAND,
    )
    config = replace(
        config,
        allow_legacy_non_strict_rosters=False,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=package.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=army_id,
                player_id=player_id,
            )
            for roster, army_id, player_id in (
                (alpha, "army-alpha", "player-a"),
                (beta, "army-beta", "player-b"),
            )
        ),
        model_geometries=package.model_geometries,
    )
    start = 13.0 if engaged else 20.0
    lifecycle, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=alpha_ids,
        enemy_unit_ids=("enemy", "survivors"),
        origins={},
        poses_by_unit_key={
            _ANGRON: (Pose.at(6, 10),),
            _SL: (Pose.at(9, 19),),
            "enemy": (Pose.at(10, 10),),
            "survivors": _jakhal_poses(47, 33),
            "terminators": tuple(Pose.at(start, y) for y in (10, 12, 14, 16, 18)),
            "rear": tuple(Pose.at(28, y) for y in (10, 12, 14, 16, 18)),
            **({"icon": _jakhal_poses(47, 29)} if icon else {}),
            **({_LORD_OF_SKULLS: (idol_pose,)} if _LORD_OF_SKULLS in alpha_ids else {}),
        },
        config=config,
        battle_phase=phase,
        record_deployment=True,
        turn_player_id=turn_player_id,
    )
    return LocalGameSession(lifecycle)


def _assert_pool_size(session: LocalGameSession, *, roll_id: str, count: int) -> None:
    roll = latest_roll_state(decisions=session.lifecycle.decision_controller, roll_id=roll_id)
    assert len(roll.current_values) == count


def _jakhal_poses(x: float, y: float) -> tuple[Pose, ...]:
    return tuple(Pose.at(x + 2 * (index % 5), y + 2 * (index // 5)) for index in range(10))


def test_stock_avalanche_bloodshed_die_is_eligible_for_favoured(
    avalanche_rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    session = _avalanche_session(
        avalanche_rosters,
        phase=BattlePhase.FIGHT,
        engaged=True,
        icon=True,
        turn_player_id="player-b",
    )
    state = session.lifecycle.state
    assert state is not None
    decisions = session.lifecycle.decision_controller
    source = _unit_by_id(state, "army-alpha:icon")
    targets = _unit_by_id(state, "army-beta:survivors").own_models
    for victim in targets:
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=victim.model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=source.unit_instance_id,
            source_model_id=source.own_models[0].model_instance_id,
        )

    request = pending_request(session)
    assert request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE
    assert payload_object(request.payload)["source_rule_id"] == favoured.SOURCE_ID
    roll_id = _roll_id(request)
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    assert len(roll.current_values) == 9
    assert _reroll_one(session, source_id=favoured.SOURCE_ID, index=8) == roll_id
    selection = pending_request(session)
    assert payload_object(selection.payload)["bloodshed_points_spent"] == 1
    assert payload_object(selection.payload)["active_player_id"] == "player-b"
    _choose(session, selection, selection.options[0].option_id)
    (effect,) = (
        effect
        for effect in state.persisting_effects
        if effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
        and payload_object(effect.effect_payload).get("effect_kind")
        == army_rule.BLESSINGS_OF_KHORNE_EFFECT_KIND
    )
    assert effect.owner_player_id == "player-a"
    assert effect.expiration.player_id == "player-b"
    assert (
        army_rule.bloodshed_points_available(
            state, event_log=decisions.event_log, player_id="player-a"
        )
        == 0
    )


def test_stock_avalanche_requires_an_engaged_terminator_squad(
    avalanche_rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    session = _avalanche_session(avalanche_rosters, phase=BattlePhase.FIGHT, engaged=False)
    request = pending_request(session)
    assert payload_object(request.payload).get("hook_id") != pack.ADAMANTINE_AVALANCHE_SOURCE_ID
    assert not events(session, army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT)


@pytest.mark.parametrize("points", [790, 1295])
def test_stock_avalanche_list_retains_unattached_leader_dependencies(
    request: pytest.FixtureRequest, points: int
) -> None:
    fixture = "idol_rosters" if points == 1295 else "avalanche_rosters"
    alpha, _, _ = cast(
        tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
        request.getfixturevalue(fixture),
    )
    assert alpha.declared_total_points == points
    selected = {unit.selection.datasheet_id for unit in alpha.units}
    rows = retained_source_rows(alpha)
    assert set(rows.datasheet_ids) - selected == {"000002630", "000002631"}
    package = build_catalog_package(alpha, rows)
    muster_request = army_muster_request_from_player_army_list(
        catalog=package.army_catalog,
        army_list=alpha,
        points_source_package=mfm_2026_10.source_package(),
        army_id="intake-alpha",
        player_id="intake-player",
    )
    army = muster_army(
        catalog=package.army_catalog,
        request=muster_request,
        model_geometries=package.model_geometries,
    )
    assert {unit.datasheet_id for unit in army.units} == selected


def test_stock_terminator_paired_replacement_uses_one_bearer(
    avalanche_rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    alpha, beta, package = avalanche_rosters
    profile = f"{CHAOS_TERMINATORS}:chaos-terminators"
    paired = f"{CHAOS_TERMINATORS}:paired-accursed-weapons"
    fist = f"{CHAOS_TERMINATORS}:power-fist"
    combi = f"{CHAOS_TERMINATORS}:combi-weapon"
    sheet = package.army_catalog.datasheet_by_id(CHAOS_TERMINATORS)
    by_weapon = {
        item: WargearSelection(option.option_id, profile, (item,))
        for option in sheet.wargear_options
        if option.model_profile_id == profile
        for item in option.allowed_wargear_ids
        if item in (paired, fist, combi)
    }
    (squad,) = (unit for unit in alpha.units if unit.selection.unit_selection_id == "terminators")

    def roster_with(selections: tuple[WargearSelection, ...]) -> PlayerArmyList:
        updated = replace(squad, selection=replace(squad.selection, wargear_selections=selections))
        return replace(
            alpha, units=tuple(updated if unit is squad else unit for unit in alpha.units)
        )

    def model_loadouts(selections: tuple[WargearSelection, ...]) -> tuple[tuple[str, ...], ...]:
        session = _avalanche_session(
            (roster_with(selections), beta, package), phase=BattlePhase.FIGHT, engaged=True
        )
        state = session.lifecycle.state
        assert state is not None
        return tuple(
            tuple(sorted(model.wargear_ids))
            for model in _unit_by_id(state, "army-alpha:terminators").own_models
            if model.model_profile_id == profile
        )

    paired_first = replace(
        by_weapon[paired], bearer_assignments=(WargearBearerAssignment(paired, 1, 1),)
    )
    explicit_fist = replace(
        by_weapon[fist], bearer_assignments=(WargearBearerAssignment(fist, 2, 1),)
    )
    implicit = model_loadouts((by_weapon[fist], paired_first))
    assert implicit == model_loadouts((paired_first, explicit_fist))
    assert implicit[0] == (paired,)
    assert set(implicit[1]) == {fist, f"{CHAOS_TERMINATORS}:combi-bolter"}
    combi_fourth = replace(
        by_weapon[combi], bearer_assignments=(WargearBearerAssignment(combi, 4, 1),)
    )
    three_fists = replace(by_weapon[fist], selection_count=3)
    explicit_three_fists = replace(
        three_fists,
        bearer_assignments=tuple(
            WargearBearerAssignment(fist, ordinal, 1) for ordinal in (1, 2, 4)
        ),
    )
    pair_third = replace(
        by_weapon[paired], bearer_assignments=(WargearBearerAssignment(paired, 3, 1),)
    )
    mixed = model_loadouts((three_fists, by_weapon[paired], combi_fourth))
    assert mixed == model_loadouts((explicit_three_fists, pair_third, combi_fourth))
    assert mixed[2] == (paired,)
    assert set(mixed[3]) == {combi, fist}

    illegal_fist = replace(
        by_weapon[fist], bearer_assignments=(WargearBearerAssignment(fist, 1, 1),)
    )
    with pytest.raises(ArmyMusteringError, match="invalid") as conflicting:
        model_loadouts((paired_first, illegal_fist))
    assert isinstance(conflicting.value.__cause__, UnitFactoryError)
    assert "capacity" in str(conflicting.value.__cause__)

    invalid = replace(by_weapon[paired], wargear_ids=(f"{CHAOS_TERMINATORS}:unknown-item",))
    with pytest.raises(ListValidationError, match="not allowed"):
        resolve_wargear_selections(
            catalog=package.army_catalog,
            datasheet=sheet,
            requested_selections=(invalid,),
            model_profile_selections=squad.selection.model_profile_selections,
        )

    arbitrary_row = replace(by_weapon[paired], option_id=f"{CHAOS_TERMINATORS}:invented-option")
    with pytest.raises(ListValidationError, match="unknown datasheet option"):
        resolve_wargear_selections(
            catalog=package.army_catalog,
            datasheet=sheet,
            requested_selections=(arbitrary_row,),
            model_profile_selections=squad.selection.model_profile_selections,
        )


@pytest.mark.parametrize("idol_status", ["placed", "off-board", "destroyed"])
def test_stock_round_start_idol_and_bloodshed_share_one_pool(
    idol_rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
    idol_status: str,
) -> None:
    session = _avalanche_session(idol_rosters, phase=BattlePhase.COMMAND, engaged=True, icon=True)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    decisions = session.lifecycle.decision_controller
    source = _unit_by_id(state, "army-alpha:icon")
    for victim in _unit_by_id(state, "army-beta:survivors").own_models:
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=victim.model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=source.unit_instance_id,
            source_model_id=source.own_models[0].model_instance_id,
        )

    lord = _unit_by_id(state, f"army-alpha:{_LORD_OF_SKULLS}")
    (idol,) = lord.own_models
    if idol_status == "off-board":
        state.replace_battlefield_state(
            state.battlefield_state.without_unit_placement(lord.unit_instance_id)
        )
        assert idol.is_alive
    elif idol_status == "destroyed":
        enemy = _unit_by_id(state, "army-beta:enemy")
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=idol.model_instance_id,
            destroying_player_id="player-b",
            source_unit_id=enemy.unit_instance_id,
            source_model_id=enemy.own_models[0].model_instance_id,
        )
        assert (
            not idol.is_alive
            or not _unit_by_id(state, lord.unit_instance_id).own_models[0].is_alive
        )

    request = pending_request(session)
    if request.actor_id == "player-b":
        _choose(session, request, "world_eaters:blessings:none")
        request = pending_request(session)
    _choose(session, request, pack.BLOOD_GODS_FAVOUR_MODE)
    request = pending_request(session)
    option = next(o for o in request.options if o.option_id.endswith(f":{favoured.SOURCE_ID}"))
    _choose(session, request, option.option_id)
    request = pending_request(session)
    roll_id = _roll_id(request)
    has_idol = idol_status == "placed"
    assert ("add-die-9" in {option.option_id for option in request.options}) is has_idol
    assert "add-die-8" in {option.option_id for option in request.options}
    _assert_pool_size(session, roll_id=roll_id, count=9 + int(has_idol))
    index = 9 if has_idol else 8
    assert _reroll_one(session, source_id=favoured.SOURCE_ID, index=index) == roll_id
    request = pending_request(session)
    assert f"add-die-{index}" not in {option.option_id for option in request.options}
    if has_idol:
        assert _reroll_one(session, source_id=_ANGRON_REROLL, index=8) == roll_id
    else:
        _choose(session, request, "finish")

    selection = pending_request(session)
    payload = payload_object(selection.payload)
    assert payload["bloodshed_points_spent"] == 1
    assert payload.get("idol_source_model_ids") == ([idol.model_instance_id] if has_idol else None)
    assert [
        event["roll_id"]
        for event in events(session, "dice_rolled")
        if (spec := payload_object(event["spec"]))["actor_id"] == "player-a"
        and spec["roll_type"] == blessings_reroll.BLESSINGS_ROLL_TYPE
    ] == [roll_id]
    _assert_pool_size(session, roll_id=roll_id, count=9 + int(has_idol))


def test_stock_lord_deadly_demise_adds_two_and_restores(
    idol_rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    session = _avalanche_session(
        idol_rosters,
        phase=BattlePhase.COMMAND,
        engaged=False,
        game_id="we-stock-demise-1",
        idol_pose=Pose.at(31, 24),
    )
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    battlefield = state.battlefield_state
    (lord,) = _unit_by_id(state, f"army-alpha:{_LORD_OF_SKULLS}").own_models
    geometry = geometry_model_for_placement(
        model=lord, placement=battlefield.model_placement_by_id(lord.model_instance_id)
    )
    board = (0.0, 0.0, battlefield.battlefield_width_inches, battlefield.battlefield_depth_inches)
    assert base_footprint_within_bounds(geometry.base, geometry.pose, board)
    assert not base_footprint_within_bounds(geometry.base, Pose.at(1, 24), board)
    assert geometry.volume.height == 6.0

    (source,) = state.destruction_reaction_sources_for_model(
        model_instance_id=lord.model_instance_id
    )
    assert payload_object(source.payload)["mortal_wounds"] == {"kind": "d6", "modifier": 2}
    target_id = "army-alpha:rear"
    before = sum(model.current_wounds for model in _unit_by_id(state, target_id).own_models)
    enemy = _unit_by_id(state, "army-beta:enemy")
    destruction = begin_rule_model_destruction_for_fixture(
        state=state,
        decisions=session.lifecycle.decision_controller,
        model_id=lord.model_instance_id,
        destroying_player_id="player-b",
        source_unit_id=enemy.unit_instance_id,
        source_model_id=enemy.own_models[0].model_instance_id,
    )
    assert destruction.status is not None
    assert destruction.status.decision_request is not None
    pending_checkpoint = session.lifecycle.to_payload()
    session = LocalGameSession(GameLifecycle.from_payload(pending_checkpoint))
    assert session.lifecycle.to_payload() == pending_checkpoint
    assert pending_request(session) == destruction.status.decision_request
    for _ in range(3):
        request = pending_request(session)
        assert request.decision_type == SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE
        _choose(session, request, request.options[0].option_id)
        if events(session, "deadly_demise_mortal_wounds_applied"):
            break

    (resolution,) = events(session, "destruction_reaction_resolved")
    demise = payload_object(resolution["deadly_demise"])
    assert demise["triggered"] is True
    trigger = payload_object(demise["trigger_roll"])
    assert trigger["current_values"] == [6]
    assert trigger["current_total"] == 6
    (applied,) = events(session, "deadly_demise_mortal_wounds_applied")
    assert applied["target_unit_instance_id"] == target_id
    roll = payload_object(applied["mortal_wound_roll"])
    result = payload_object(roll["original_result"])
    assert payload_object(result["spec"])["expression"] == {
        "quantity": 1,
        "sides": 6,
        "modifier": 2,
    }
    faces = result["values"]
    assert isinstance(faces, list)
    (face,) = faces
    assert isinstance(face, int)
    assert 1 <= face <= 6
    assert roll["current_total"] == applied["mortal_wounds"] == face + 2
    resumed_state = session.lifecycle.state
    assert resumed_state is not None
    after = sum(model.current_wounds for model in _unit_by_id(resumed_state, target_id).own_models)
    assert before - after == face + 2

    checkpoint = session.lifecycle.to_payload()
    restored = LocalGameSession(GameLifecycle.from_payload(checkpoint))
    assert restored.lifecycle.to_payload() == checkpoint
    assert events(restored, "deadly_demise_mortal_wounds_applied") == [applied]
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id="stock-lord-deadly-demise",
            initial_lifecycle_payload=pending_checkpoint,
            final_lifecycle=session.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay


def test_stock_favoured_rerolls_round_avalanche_and_skulls_with_exact_replay(
    idol_rosters: tuple[PlayerArmyList, PlayerArmyList, CanonicalCatalogPackage],
) -> None:
    session = _avalanche_session(idol_rosters, phase=BattlePhase.COMMAND, engaged=True)
    initial = session.lifecycle.to_payload()
    request = pending_request(session)
    if request.actor_id == "player-b":
        _choose(session, request, "world_eaters:blessings:none")
        request = pending_request(session)
    _choose(session, request, pack.BLOOD_GODS_FAVOUR_MODE)
    order = pending_request(session)
    round_favoured = next(
        option for option in order.options if option.option_id.endswith(f":{favoured.SOURCE_ID}")
    )
    _choose(session, order, round_favoured.option_id)
    round_checkpoint = session.lifecycle.to_payload()
    session = LocalGameSession(GameLifecycle.from_payload(round_checkpoint))
    assert session.lifecycle.to_payload() == round_checkpoint
    round_id = _reroll_one(session, source_id=favoured.SOURCE_ID, index=8)
    _assert_pool_size(session, roll_id=round_id, count=9)
    request = pending_request(session)
    assert "add-die-8" not in {option.option_id for option in request.options}
    _choose(session, request, "finish")
    _choose(
        session,
        pending_request(session),
        "world_eaters:blessings:unbridled_bloodlust",
    )

    for _ in range(45):
        request = pending_request(session)
        if request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE:
            break
        _submit_or_complete_phase(session, request)
    else:
        raise AssertionError("Fight-start Avalanche was not offered.")
    assert payload_object(request.payload)["hook_id"] == pack.ADAMANTINE_AVALANCHE_SOURCE_ID
    avalanche_id = _roll_id(request)
    _assert_pool_size(session, roll_id=avalanche_id, count=8)
    _choose(session, request, _ANGRON_REROLL)
    assert _reroll_one(session, source_id=_ANGRON_REROLL, index=0) == avalanche_id
    request = pending_request(session)
    assert payload_object(request.payload)["source_rule_id"] == favoured.SOURCE_ID
    assert "add-die-0" not in {option.option_id for option in request.options}
    _choose(session, request, "add-die-1")
    _choose(session, pending_request(session), "add-die-2")
    request = pending_request(session)
    assert {option.option_id for option in request.options} == {"finish"}

    checkpoint = session.lifecycle.to_payload()
    wrong_actor = replace(
        DecisionResult.for_request(
            request=request, result_id="wrong-avalanche-actor", selected_option_id="finish"
        ),
        actor_id="player-b",
    )
    status = session.lifecycle.submit_decision(wrong_actor)
    assert status.status_kind is LifecycleStatusKind.INVALID
    assert session.lifecycle.to_payload() == checkpoint
    session = LocalGameSession(GameLifecycle.from_payload(checkpoint))
    assert session.lifecycle.to_payload() == checkpoint
    _choose(session, pending_request(session), "finish")
    selection = pending_request(session)
    option = selection.options[0]
    (phase_blessing,) = payload_string_tuple(
        payload_object(option.payload), key="selected_blessing_ids"
    )
    _choose(session, selection, option.option_id)
    state = session.lifecycle.state
    assert state is not None
    assert state.battle_round == 1
    assert state.current_battle_phase is BattlePhase.FIGHT
    assert [
        event["roll_id"] for event in events(session, army_rule.PHASE_BLESSING_SELECTED_EVENT)
    ] == [avalanche_id]
    for recipient in ("army-alpha:terminators", "army-alpha:rear"):
        assert set(army_rule.active_blessings_for_unit(state, unit_instance_id=recipient)) == {
            "unbridled_bloodlust",
            phase_blessing,
        }
    assert army_rule.active_blessings_for_unit(state, unit_instance_id=f"army-alpha:{_SL}") == (
        army_rule.BlessingOfKhorne.UNBRIDLED_BLOODLUST,
    )

    request = _ready_skulls(session)
    assert state.battle_round == 1
    assert state.active_player_id == "player-a"
    _choose(
        session,
        request,
        next(o.option_id for o in request.options if o.option_id.startswith(_PREFIX)),
    )
    request = pending_request(session)
    skulls_id = _roll_id(request)
    _assert_pool_size(session, roll_id=skulls_id, count=8)
    _choose(session, request, favoured.SOURCE_ID)
    assert _reroll_one(session, source_id=favoured.SOURCE_ID, index=0) == skulls_id
    request = pending_request(session)
    assert "add-die-0" not in {option.option_id for option in request.options}
    _choose(session, request, "finish")
    assert len({round_id, avalanche_id, skulls_id}) == 3
    selection = pending_request(session)
    assert reborn_in_blood.OPTION_ID not in {option.option_id for option in selection.options}
    assert all(
        phase_blessing
        not in payload_string_tuple(payload_object(option.payload), key="selected_blessing_ids")
        for option in selection.options
    )
    (round_blessing,) = payload_string_tuple(
        payload_object(selection.options[0].payload), key="selected_blessing_ids"
    )
    _choose(session, selection, selection.options[0].option_id)

    for _ in range(70):
        request = pending_request(session)
        end_state = session.lifecycle.state
        assert end_state is not None
        if end_state.current_battle_phase is not BattlePhase.FIGHT:
            break
        submit_gameplay_request(session, request)
    else:
        raise AssertionError("Fight never ended")
    state = end_state
    assert state.battle_round == 1
    assert set(
        army_rule.active_blessings_for_unit(state, unit_instance_id="army-alpha:terminators")
    ) == {
        "unbridled_bloodlust",
        round_blessing,
    }
    assert phase_blessing in army_rule.activated_blessings_this_round(
        state, event_log=session.lifecycle.decision_controller.event_log, player_id="player-a"
    )
    final = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(final).to_payload() == final
    replay = ReplayRunner(
        ReplayArtifact.capture(
            artifact_id="favoured-round-avalanche-skulls",
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        )
    ).run()
    assert replay.reproduced_exactly, replay
