"""One immediate ordinary Shooting or Fight preparation. Derive the authorizing roll again."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import (
    DiceExpression,
    DiceRollSpec,
    DiceRollState,
    RerollComponentSelectionPolicy,
)
from warhammer40k_core.engine import unit_grant_preparation as flow
from warhammer40k_core.engine.decision import DICE_REROLL_DECISION_TYPE, DiceRollManager
from warhammer40k_core.engine.event_log import EventLog, canonical_json
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    DECLINE_FIGHT_UNIT_GRANT_OPTION_ID,
    SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE,
    FightUnitSelectedGrantRegistry,
    FightUnitSelectedHookRegistry,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    DECLINE_SHOOTING_UNIT_GRANT_OPTION_ID,
    SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE,
    ShootingUnitSelectedGrantRegistry,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.fight_unit_selected_hooks import FightUnitSelectedGrant
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.shooting_unit_selected_hooks import ShootingUnitSelectedGrant


def marked(request: DecisionRequest) -> bool:
    return (
        request.decision_type == DICE_REROLL_DECISION_TYPE
        and isinstance(request.payload, dict)
        and (
            "preparation_result_id" in request.payload
            or "preparation_request_id" in request.payload
        )
    )


def verify(
    state: GameState,
    decisions: DecisionController,
    registry: ShootingUnitSelectedGrantRegistry | FightUnitSelectedGrantRegistry,
    choice: DecisionResult | None = None,
    *,
    fight_hooks: FightUnitSelectedHookRegistry | None = None,
) -> tuple[DecisionResult, DiceRollState] | None:
    from warhammer40k_core.engine.phases.fight import _fight_unit_selected_context
    from warhammer40k_core.engine.phases.shooting_unit_selection import (
        _shooting_unit_selected_context,
    )

    is_fight = fight_hooks is not None
    phase = BattlePhase.FIGHT if is_fight else BattlePhase.SHOOTING
    decision_type = (
        SELECT_FIGHT_UNIT_GRANT_DECISION_TYPE
        if is_fight
        else SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE
    )
    decline = (
        DECLINE_FIGHT_UNIT_GRANT_OPTION_ID if is_fight else DECLINE_SHOOTING_UNIT_GRANT_OPTION_ID
    )
    pending = decisions.queue.pending_requests
    if choice is None:
        requested = any(marked(q) for q in pending)
        if not requested and state.current_battle_phase is not phase:
            return None
    else:
        requested = True
    records = decisions.records
    if (
        choice is None
        and not requested
        and (not records or not flow.is_commitment_request(records[-1].request))
    ):
        return None
    events = decisions.event_log.records
    if choice is not None:
        if (
            pending
            or not records
            or records[-1].result != choice
            or not events
            or events[-1].event_type != "decision_recorded"
            or canonical_json(events[-1].payload) != canonical_json(records[-1].to_payload())
            or any(r.result.result_id == choice.result_id for r in records[:-1])
        ):
            raise GameLifecycleError("Leadership choice lacks one current result.")
        pending = (records[-1].request,)
        records = records[:-1]
        events = events[:-1]
    shooting = state.shooting_phase_state
    fight = state.fight_phase_state
    activation = fight.active_activation if fight and is_fight else None
    shot = shooting.active_selection if shooting else None
    selection = activation if is_fight else shot
    if (
        not records
        or not selection
        or state.out_of_phase_shooting_state is not None
        or state.current_battle_phase is not phase
        or records[-1].request.decision_type != decision_type
        or not flow.is_commitment_request(records[-1].request)
        or records[-1].result.selected_option_id == decline
    ):
        if requested:
            raise GameLifecycleError("Leadership reroll lacks a current commitment.")
        return None
    grants: tuple[FightUnitSelectedGrant, ...] | tuple[ShootingUnitSelectedGrant, ...]
    context = None
    if is_fight:
        if not isinstance(registry, FightUnitSelectedGrantRegistry):
            raise GameLifecycleError("Leadership requires the Fight grant registry.")
        if (
            activation is None
            or fight is None
            or fight.forced_activation_context is not None
            or activation.interrupt_id is not None
            or activation.additional_model_instance_id is not None
            or activation.fight_type.value != "normal"
        ):
            if requested:
                raise GameLifecycleError("Leadership requires an ordinary Fight selection.")
            return None
        context = _fight_unit_selected_context(state=state, activation=activation)
        grants = registry.grants_for(context)
    else:
        if shot is None or not isinstance(registry, ShootingUnitSelectedGrantRegistry):
            raise GameLifecycleError("Leadership requires the Shooting grant registry.")
        grants = registry.grants_for(_shooting_unit_selected_context(state=state, selection=shot))
    prep = flow.preparation_for(grants)
    providers = {
        g.leadership_permissions
        for g in grants
        if g.preparation is not None and g.leadership_permissions is not None
    }
    if len(providers) > 1:
        raise GameLifecycleError("Competing preparation providers.")
    actor = selection.player_id
    unit = selection.unit_instance_id
    permissions = (
        next(iter(providers))(state, actor, unit, prep)
        if providers and prep and not prep.auto_pass
        else ()
    )
    if not permissions or prep is None:
        if requested:
            raise GameLifecycleError("Leadership reroll lacks a live source.")
        return None
    if len(permissions) != 1 or len(records) < 2 or len(events) < 6 or len(pending) != 1:
        raise GameLifecycleError("Leadership reroll requires one source and one pending request.")
    if fight_hooks is not None:
        if context is None:
            raise GameLifecycleError("Leadership requires Fight context.")
        effects = fight_hooks.grants_for(context)
    else:
        effects = ()
    width = 6 + len(effects)
    if tuple(e.event_type for e in events[-width:]) != (
        "decision_recorded",
        "fight_activation_selected" if is_fight else "shooting_unit_selected",
        *(g.event_type for g in effects),
        "decision_requested",
        "decision_recorded",
        "dice_rolled",
        "decision_requested",
    ):
        raise GameLifecycleError("Leadership reroll requires the original ordered first roll.")
    (source,) = permissions
    permit = source.permission
    selected, commit = records[-2:]
    if (
        selection.battle_round != state.battle_round
        or (not is_fight and state.active_player_id != actor)
        or (is_fight and (fight is None or fight.active_player_id != state.active_player_id))
        or selected.request.decision_type
        != ("select_fight_activation" if is_fight else "select_shooting_unit")
        or selected.request.actor_id != actor
        or selected.result.actor_id != actor
        or selected.request.request_id != selection.request_id
        or selected.result.result_id != selection.result_id
        or not isinstance(selected.result.payload, dict)
        or selected.result.payload.get("unit_instance_id") != unit
        or permit.owning_player_id != actor
        or permit.mandatory
        or permit.eligible_roll_type != prep.leadership_roll_type
        or permit.timing_window != prep.leadership_roll_type
        or permit.component_selection_policy is not RerollComponentSelectionPolicy.WHOLE_ROLL
    ):
        raise GameLifecycleError("Leadership selection or permission drift.")
    if any(
        r.result.result_id == commit.result.result_id
        or r.request.request_id == commit.request.request_id
        for r in records[:-1]
    ):
        raise GameLifecycleError("Duplicate Leadership commitment.")
    expected = flow.commitment_decision(
        state=state,
        request_id=f"decision-request-{state.decision_request_count - 1:06d}",
        decision_type=decision_type,
        actor_id=actor,
        phase=phase,
        unit_id=unit,
        selection_request_id=selection.request_id,
        selection_result_id=selection.result_id,
        preparation=prep,
        decline_option_id=decline,
    )
    if commit.request != expected or not flow.accepted_commitment(prep, commit.result):
        raise GameLifecycleError("Leadership commitment drift.")
    commit.result.validate_for_request(expected)
    selected.result.validate_for_request(selected.request)
    # Derive the first roll only from the accepted prefix. Never consume the live RNG twice.
    prior = EventLog.from_payload([e.to_payload() for e in events[:-width]])
    prior.append("decision_recorded", selected.to_payload())
    if activation is not None:
        choice_payload = selected.result.payload
        if (
            choice_payload.get("ordering_band") != activation.ordering_band.value
            or choice_payload.get("fight_type") != activation.fight_type.value
            or choice_payload.get("player_id") != actor
            or choice_payload.get("active_player_id") != state.active_player_id
        ):
            raise GameLifecycleError("Leadership Fight selection differs from activation.")
        prior.append(
            "fight_activation_selected",
            {
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "phase": phase.value,
                "phase_body_status": "fight_activation_recorded",
                "activation_selection": activation.to_payload(),
            },
        )
        for effect in effects:
            if state.persisting_effects.count(effect.persisting_effect) != 1:
                raise GameLifecycleError("Leadership Fight selection effect no longer matches.")
            prior.append(
                effect.event_type,
                {
                    "game_id": state.game_id,
                    "battle_round": state.battle_round,
                    "phase": phase.value,
                    "active_player_id": state.active_player_id,
                    "player_id": actor,
                    "unit_instance_id": unit,
                    "request_id": selection.request_id,
                    "result_id": selection.result_id,
                    "grant": effect.to_payload(),
                    "persisting_effect": effect.persisting_effect.to_payload(),
                },
            )
    else:
        prior.append(
            "shooting_unit_selected",
            {
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "active_player_id": actor,
                "phase": BattlePhase.SHOOTING.value,
                "unit_instance_id": unit,
                "request_id": selection.request_id,
                "result_id": selection.result_id,
                "phase_body_status": "unit_selected",
            },
        )
    prior.append("decision_requested", expected.to_payload())
    prior.append("decision_recorded", commit.to_payload())
    dice = DiceRollManager(state.private_rng_seed, event_log=prior)
    roll = dice.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=2, sides=6),
            reason=f"{prep.label} Leadership test for {unit}",
            roll_type=prep.leadership_roll_type,
            actor_id=unit,
        )
    )
    request = dice.build_reroll_request(
        roll,
        request_id=f"decision-request-{state.decision_request_count:06d}",
        actor_id=actor,
        permission=permit,
        extra_payload={
            "preparation_request_id": expected.request_id,
            "preparation_result_id": commit.result.result_id,
            "origin": expected.payload,
            "original_event_id": prior.records[-1].event_id,
            "source": source.source_payload,
        },
    )
    prior.append("decision_requested", request.to_payload())
    if canonical_json([e.to_payload() for e in prior.records[-width:]]) != canonical_json(
        [e.to_payload() for e in events[-width:]]
    ) or canonical_json(pending[0].to_payload()) != canonical_json(request.to_payload()):
        raise GameLifecycleError("Leadership selection, RNG or source history drift.")
    if choice is not None:
        choice.validate_for_request(request)
    return commit.result, roll
