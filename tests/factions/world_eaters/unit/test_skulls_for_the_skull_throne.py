"""Native Fight casualty and additional round-long Blessings."""

from dataclasses import replace

import pytest
from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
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
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.engine.army_mustering import EnhancementAssignment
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
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
    blessings_reroll,
    reborn_in_blood,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
    skulls_for_the_skull_throne as skulls,
)
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.interaction_metadata import interaction_descriptor_for_request
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.lifecycle_destruction_prevalidation import (
    SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import PlayerArmyList, load_player_army_list
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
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
    first, second = tuple(
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=_unit_by_id(state, unit_id).own_models[0].model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=SOURCE,
            source_model_id=attacker.model_instance_id,
        )
        for unit_id in (ENEMY, "army-beta:next-enemy")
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
    raise AssertionError(("No Skulls choice.", events(session, "model_destroyed")))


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
