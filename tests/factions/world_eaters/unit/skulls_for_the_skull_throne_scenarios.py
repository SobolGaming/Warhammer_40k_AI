"""Shared native skulls for the skull throne detachment scenarios."""

from dataclasses import replace

import pytest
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
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import (
    EffectExpirationKind,
)
from warhammer40k_core.engine.faction_content.common import (
    payload_object,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import (
    army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
    skulls_for_the_skull_throne as skulls,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.lifecycle_destruction_prevalidation import (
    SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID

SKULLS_OPTION_PREFIX = f"use-stratagem:{skulls.STRATAGEM_ID}:target:"


def exercise_fight_casualty_offers_skulls_to_its_destroying_unit(accept: bool) -> None:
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
        if any(option.option_id.startswith(SKULLS_OPTION_PREFIX) for option in request.options):
            break
        submit_gameplay_request(session, request)
    else:
        raise AssertionError(
            ("Character death did not offer Skulls.", events(session, "model_destroyed"))
        )

    assert request.actor_id == "player-a"
    assert {option.option_id for option in request.options} == {
        f"{SKULLS_OPTION_PREFIX}{SOURCE}",
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
    }
    context = payload_object(payload_object(request.payload)["stratagem_context"])
    trigger = payload_object(context["trigger_payload"])
    assert trigger[skulls.DESTROYING_UNITS] == [SOURCE]
    (victim,) = _unit_by_id(state, ENEMY).own_models
    assert trigger["destroyed_model_instance_id"] == victim.model_instance_id
    assert not victim.is_alive
    assert state.current_battle_phase is BattlePhase.FIGHT

    count = session.decision_record_count()
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id="skulls:illegal-target",
            option_id=f"{SKULLS_OPTION_PREFIX}{ENEMY}",
        )
    assert pending_request(session) == request
    assert session.decision_record_count() == count
    option_id = f"{SKULLS_OPTION_PREFIX}{SOURCE}" if accept else DECLINE_STRATAGEM_WINDOW_OPTION_ID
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
        session = LocalGameSession(GameLifecycle.from_payload(checkpoint))
        assert session.lifecycle.to_payload() == checkpoint
        state = session.lifecycle.state
        assert state is not None
        decisions = session.lifecycle.decision_controller
        assert pending_request(session) == pending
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


def exercise_fight_destruction_of_vehicle_model_never_offers_skulls() -> None:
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
        not option.option_id.startswith(SKULLS_OPTION_PREFIX)
        for decision in session.lifecycle.decision_controller.records
        for option in decision.request.options
    )
