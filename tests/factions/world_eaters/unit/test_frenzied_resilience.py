"""Native split-target Fight regression for stock v995 Frenzied Resilience."""

from dataclasses import replace
from typing import cast

from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
from tests.support.section04_fixtures import choose

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.game_state import SecondaryMissionChoice, SecondaryMissionMode
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

FIRST_ATTACKER = "attached-unit:berzerkers-a:exalted-eightbound-1"
LATER_ATTACKER = "berzerkers-a:eightbound-1"
PROTECTED = "attached-unit:berzerkers-b:exalted-eightbound-1"
UNPROTECTED = "berzerkers-b:exalted-eightbound-2"
DEFENDER = "player-b"
REACTION_PREFIX = f"use-stratagem:{source.FRENZIED_RESILIENCE_STRATAGEM_ID}:"
POSITIONS = {
    "berzerkers-a:slaughterbound": ((65.0, 30.0),),
    "berzerkers-a:exalted-eightbound-1": ((64.0, 31.75), (62.2, 31.75), (62.2, 29.95)),
    LATER_ATTACKER: ((71.5, 29.8), (71.5, 31.6), (70.8, 33.4)),
    "berzerkers-b:slaughterbound": ((68.4, 33.4),),
    "berzerkers-b:exalted-eightbound-1": ((67.5, 29.4), (69.3, 29.8), (69.3, 31.6)),
    UNPROTECTED: ((60.0, 29.95), (58.2, 29.95), (58.2, 31.75)),
}


def test_stock_frenzied_resilience_protects_both_fight_activations(
    development_session: LocalGameSession,
) -> None:
    session = _start_fight(development_session)
    bought = False
    checked_split = False

    for _ in range(60):
        request = pending_request(session)
        state = session.lifecycle.state
        assert state is not None
        assert state.current_battle_phase is BattlePhase.FIGHT
        records = session.lifecycle.decision_controller.event_log.records
        completed = {
            event.payload["attacking_unit_instance_id"]: event.payload["sequence_id"]
            for event in records
            if event.event_type == "attack_sequence_completed" and isinstance(event.payload, dict)
        }
        if FIRST_ATTACKER in completed and not checked_split:
            assert bought
            assert _normal_damage(records, completed[FIRST_ATTACKER], PROTECTED) == {1}, (
                "The triggering attack must apply the paid Damage reduction"
            )
            assert _normal_damage(records, completed[FIRST_ATTACKER], UNPROTECTED) == {2}
            checked_split = True
        if LATER_ATTACKER in completed:
            assert checked_split
            assert _normal_damage(records, completed[LATER_ATTACKER], PROTECTED) == {1}
            break

        # Inspect the raw options. A dict keyed by target would hide duplicate bindings.
        options = [
            option for option in request.options if option.option_id.startswith(REACTION_PREFIX)
        ]
        if options:
            assert not bought
            assert request.actor_id == DEFENDER
            assert sorted(option.option_id for option in options) == [
                f"{REACTION_PREFIX}target:{PROTECTED}",
                f"{REACTION_PREFIX}target:{UNPROTECTED}",
            ]
            target_ids: list[str] = []
            for option in options:
                payload = option.payload
                assert isinstance(payload, dict)
                binding = payload["target_binding"]
                assert isinstance(binding, dict)
                target_id = binding["target_unit_instance_id"]
                assert isinstance(target_id, str)
                target_ids.append(target_id)
            assert sorted(target_ids) == [PROTECTED, UNPROTECTED]
            assert state.command_point_total(DEFENDER) == 4
            choose(session, request, f"{REACTION_PREFIX}target:{PROTECTED}")
            assert state.command_point_total(DEFENDER) == 2
            bought = True
        else:
            _resolve_fight_request(session, request)
    else:
        raise AssertionError("Both enemy Fight activations must finish")

    (spend,) = [event.payload for event in records if event.event_type == "command_points_spent"]
    assert isinstance(spend, dict)
    assert (spend["player_id"], spend["applied_amount"]) == (DEFENDER, 2)


def _resolve_fight_request(session: LocalGameSession, request: DecisionRequest) -> None:
    if request.decision_type == "submit_melee_declaration":
        declaration = MeleeDeclarationProposalRequest.from_decision_request(request)
        if declaration.unit_instance_id in (FIRST_ATTACKER, LATER_ATTACKER):
            _declare_attacks(session, request, declaration)
            return

    option_ids = [option.option_id for option in request.options]
    if request.decision_type == "select_fight_activation":
        preferred: tuple[str, ...] = (FIRST_ATTACKER, LATER_ATTACKER)
        if request.actor_id == DEFENDER:
            preferred = (UNPROTECTED,)
        for unit in preferred:
            option = next((option for option in option_ids if option.endswith(unit)), None)
            if option is not None:
                choose(session, request, option)
                return
    if request.decision_type == "select_fight_unit_grant":
        ap_option = next((option for option in option_ids if option.endswith(":ap")), None)
        if ap_option is not None:
            choose(session, request, ap_option)
            return
    if request.decision_type == "select_damage_allocation_model" and request.actor_id == DEFENDER:
        # Keep a bodyguard in engagement for the second attacker.
        protected_model = "berzerkers-b:exalted-eightbound-1:000002631:exalted-eightbound:001"
        preferred_model = next((o for o in option_ids if o != protected_model), option_ids[0])
        choose(session, request, preferred_model)
    elif DECLINE_STRATAGEM_WINDOW_OPTION_ID in option_ids:
        choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    else:
        submit_fixture_request(session, request)


def _declare_attacks(
    session: LocalGameSession, request: DecisionRequest, melee: MeleeDeclarationProposalRequest
) -> None:
    attacks: list[JsonValue] = []
    models: set[str] = set()
    for raw in melee.available_weapons:
        row = cast(dict[str, JsonValue], raw)
        model = cast(str, row["model_instance_id"])
        targets = cast(list[str], row["engaged_target_unit_instance_ids"])
        if not targets or model in models or row["is_extra_attacks"]:
            continue
        target = PROTECTED
        if (
            melee.unit_instance_id == FIRST_ATTACKER
            and UNPROTECTED in targets
            and ":slaughterbound:" not in model
        ):
            target = UNPROTECTED
        assert target in targets
        models.add(model)
        attacks.append(
            {
                "attacker_model_instance_id": model,
                "weapon_instance_id": row["weapon_instance_id"],
                "wargear_id": row["wargear_id"],
                "weapon_profile_id": row["weapon_profile_id"],
                "target_allocations": [{"target_unit_instance_id": target}],
                "selected_weapon_ability_ids": [
                    family["options"][0]["option_id"]
                    for family in cast(
                        list[dict[str, list[dict[str, JsonValue]]]],
                        row.get("required_weapon_ability_selections", []),
                    )
                ],
            }
        )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"{request.request_id}:frenzied-resilience",
        payload={
            "proposal_request_id": melee.request_id,
            "proposal_kind": melee.proposal_kind,
            "player_id": melee.actor_id,
            "battle_round": melee.battle_round,
            "unit_instance_id": melee.unit_instance_id,
            "source_decision_request_id": melee.source_decision_request_id,
            "source_decision_result_id": melee.source_decision_result_id,
            "declarations": attacks,
        },
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status


def _normal_damage(events: tuple[EventRecord, ...], sequence: JsonValue, target: str) -> set[int]:
    amounts: set[int] = set()
    for event in events:
        payload = event.payload
        if (
            event.event_type != "attack_sequence_step"
            or not isinstance(payload, dict)
            or payload["sequence_id"] != sequence
            or payload["step"] != "damage"
        ):
            continue
        step = cast(dict[str, JsonValue], payload["payload"])
        damage = step["damage_application"]
        if isinstance(damage, dict) and damage["target_unit_instance_id"] == target:
            assert damage["damage_kind"] == "normal"
            amount = damage["requested_damage"]
            assert type(amount) is int
            amounts.add(amount)
    assert amounts, (sequence, target)
    return amounts


def _start_fight(opening: LocalGameSession) -> LocalGameSession:
    lifecycle = opening.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.mission_setup is not None
    mission = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        battlefield_width_inches=120.0,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:frenzied-resilience-deployment",
        terrain_layout_id="constructed:frenzied-resilience-terrain",
    )
    board = replace(state.battlefield_state, battlefield_width_inches=120.0, terrain_features=())
    embarked = set(state.embarked_model_ids())
    for army in state.army_definitions:
        offset = 7.0 if army.player_id == "player-a" else 80.0
        for index, unit in enumerate(army.units):
            if set(unit.own_model_ids()) <= embarked:
                continue
            x, y = offset + 9 * (index % 4), 5.0 + 14 * (index // 4)
            fixed = POSITIONS.get(unit.unit_instance_id)
            locations = fixed or tuple(
                (x - 1.6 * (i // 2), y + 1.6 * (i % 2)) for i in range(len(unit.own_models))
            )
            board = board.with_added_unit_placement(
                UnitPlacement(
                    army.army_id,
                    army.player_id,
                    unit.unit_instance_id,
                    tuple(
                        ModelPlacement(
                            army.army_id,
                            army.player_id,
                            unit.unit_instance_id,
                            model.model_instance_id,
                            Pose.at(*location),
                        )
                        for model, location in zip(unit.own_models, locations, strict=True)
                    ),
                )
            )

    state.mission_setup = mission
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-a"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    decisions = DecisionController()
    for player in state.player_ids:
        state.record_secondary_mission_choice(
            SecondaryMissionChoice(
                player_id=player,
                mode=SecondaryMissionMode.FIXED,
                fixed_mission_ids=("assassination", "bring_it_down"),
            )
        )
    placed = sorted(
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
        key=lambda row: row.model_instance_id,
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placement_kind": "deployment",
            "placed_model_count": len(placed),
            "transition_batch": BattlefieldTransitionBatch(placements=tuple(placed)).to_payload(),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    gained = state.gain_command_points(
        player_id=DEFENDER,
        amount=4,
        source_id="fixture:frenzied-resilience-cp",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    decisions.event_log.append("command_points_gained", gained.to_payload())
    initial = lifecycle.to_payload()
    config = initial["config"]
    assert config is not None
    config["mission_setup"] = mission.to_payload()
    initial["decisions"] = decisions.to_payload()
    return LocalGameSession(GameLifecycle.from_payload(initial))
