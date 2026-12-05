"""Shared native frenzied resilience detachment scenarios."""

from typing import cast

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    declare_mirror_melee,
    staged_mirror_fight,
)
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.support.section04_fixtures import choose

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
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


def exercise_stock_frenzied_resilience_protects_both_fight_activations(
    development_session: LocalGameSession, *, accept: bool = True
) -> None:
    session = staged_mirror_fight(
        development_session,
        fixture_id="frenzied-resilience",
        positions=POSITIONS,
        command_points={DEFENDER: 4},
    )
    checked_window = False
    checked_split = False
    protected_damage = {1 if accept else 2}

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
            assert checked_window
            assert _normal_damage(records, completed[FIRST_ATTACKER], PROTECTED) == protected_damage
            assert _normal_damage(records, completed[FIRST_ATTACKER], UNPROTECTED) == {2}
            checked_split = True
        if LATER_ATTACKER in completed:
            assert checked_split
            assert _normal_damage(records, completed[LATER_ATTACKER], PROTECTED) == protected_damage
            break

        # Inspect the raw options. A dict keyed by target would hide duplicate bindings.
        options = [
            option for option in request.options if option.option_id.startswith(REACTION_PREFIX)
        ]
        if options and checked_window:
            assert not accept
            choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        elif options:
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
            count = session.decision_record_count()
            with pytest.raises(DecisionError, match="not in the finite action space"):
                session.submit_option(
                    request_id=request.request_id,
                    result_id=f"{request.request_id}:invalid-target",
                    option_id=f"{REACTION_PREFIX}target:{FIRST_ATTACKER}",
                )
            assert session.lifecycle.pending_decision_request() == request
            assert session.decision_record_count() == count
            assert state.command_point_total(DEFENDER) == 4
            saved = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(saved)
            assert session.to_persistence_payload() == saved
            choose(
                session,
                request,
                f"{REACTION_PREFIX}target:{PROTECTED}"
                if accept
                else DECLINE_STRATAGEM_WINDOW_OPTION_ID,
            )
            restored_state = session.lifecycle.state
            assert restored_state is not None
            assert restored_state.command_point_total(DEFENDER) == (2 if accept else 4)
            checked_window = True
        else:
            _resolve_fight_request(session, request)
    else:
        raise AssertionError("Both enemy Fight activations must finish")

    spends = [event.payload for event in records if event.event_type == "command_points_spent"]
    if accept:
        (spend,) = spends
        assert isinstance(spend, dict)
        assert (spend["player_id"], spend["applied_amount"]) == (DEFENDER, 2)
    else:
        assert not spends
    artifact = session.replay_artifact(artifact_id="v995-frenzied-resilience")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


def _resolve_fight_request(session: LocalGameSession, request: DecisionRequest) -> None:
    if request.decision_type == "submit_melee_declaration":
        declaration = MeleeDeclarationProposalRequest.from_decision_request(request)
        if declaration.unit_instance_id in (FIRST_ATTACKER, LATER_ATTACKER):

            def target_for_model(model: str, targets: list[str]) -> str:
                if (
                    declaration.unit_instance_id == FIRST_ATTACKER
                    and UNPROTECTED in targets
                    and ":slaughterbound:" not in model
                ):
                    return UNPROTECTED
                return PROTECTED

            declare_mirror_melee(
                session,
                request,
                declaration,
                target_for_model,
                result_id=f"{request.request_id}:frenzied-resilience",
            )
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
