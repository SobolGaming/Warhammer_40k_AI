"""A leading model can offer a D3 Bodyguard return during its owner's Command phase."""

from __future__ import annotations

from dataclasses import dataclass

from warhammer40k_core.core.dice import D3RollResult, DiceExpression, DiceRollSpec
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_source_unit_applies,
)
from warhammer40k_core.engine.command_abilities import (
    command_abilities_window,
    is_command_abilities_event,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventResult,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.healing_geometry import (
    healing_opposing_player_id,
    healing_phase_start_model_ids,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id, rules_unit_views_for_state
from warhammer40k_core.engine.sequencing import SequencingConflictContext, SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import (
    selected_timing_request_is_current,
    timing_candidate_for_request,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_window_events import timing_window_boundary_state

SELECT_BODYGUARD_RETURN_DECISION_TYPE = "select_command_bodyguard_revival"
ROLL = "command_abilities.bodyguard_revival"


@dataclass(frozen=True, slots=True)
class RevivalOffer:
    effect_id: str
    target_unit_instance_id: str
    source: str
    bearer: str
    eligible: tuple[str, ...]
    owner: str

    def candidate(self, state: GameState) -> TimingRuleCandidate:
        template = DecisionRequest(
            request_id="timing-request-template",
            decision_type=SELECT_BODYGUARD_RETURN_DECISION_TYPE,
            actor_id=self.owner,
            payload=validate_json_value(
                {
                    "effect_id": self.effect_id,
                    "source_rule_id": self.source,
                    "source_model_instance_id": self.bearer,
                    "target_unit_instance_id": self.target_unit_instance_id,
                    "eligible_revival_model_ids": list(self.eligible),
                }
            ),
            options=(
                DecisionOption("decline", "Decline Bodyguard return"),
                DecisionOption("return", "Return D3 destroyed Bodyguard models"),
            ),
        )
        return timing_candidate_for_request(
            template=template,
            participant_id=self.effect_id,
            source_rule_id=self.source,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=state.next_decision_request_id,
        )


def _offers(
    state: GameState, decisions: DecisionController, source: str, *, recorded_id: str | None = None
) -> tuple[RevivalOffer, ...]:
    owner = state.active_player_id
    board = state.battlefield_state
    if owner is None or board is None or not board.removed_model_ids:
        return ()
    window = command_abilities_window(state)
    if timing_window_boundary_state(decisions=decisions, window=window) != (True, False):
        return ()
    used = {
        effect_id
        for r in decisions.records
        if r.request.decision_type == SELECT_BODYGUARD_RETURN_DECISION_TYPE
        and r.request.request_id != recorded_id
        and isinstance(r.request.payload, dict)
        and isinstance(effect_id := r.request.payload.get("effect_id"), str)
    }
    offers: list[RevivalOffer] = []
    for view in rules_unit_views_for_state(state=state):
        if view.owner_player_id != owner or not view.is_attached_rules_unit:
            continue
        eligible = tuple(
            i for i in view.bodyguard_model_ids(view.own_models) if i in board.removed_model_ids
        )
        if not eligible:
            continue
        for component in view.rules_present_components:
            unit = component.unit
            if component.role != "leader" or not any(
                a.source_id == source for a in unit.datasheet_abilities
            ):
                continue
            if not conditional_leading_source_unit_applies(
                state=state,
                rules_unit_instance_id=view.unit_instance_id,
                source_unit_instance_id=unit.unit_instance_id,
            ):
                continue
            for bearer in active_ability_model_ids_for_unit(state=state, unit=unit):
                identifier = (
                    f"{window.window_id}:{SELECT_BODYGUARD_RETURN_DECISION_TYPE}:{source}:{bearer}"
                )
                if identifier not in used:
                    offers.append(
                        RevivalOffer(
                            identifier, view.unit_instance_id, source, bearer, eligible, owner
                        )
                    )
    return tuple(offers)


@dataclass(frozen=True, slots=True)
class CommandBodyguardRevival:
    source_rule_id: str

    def candidates(self, context: RuntimeContentEventContext) -> tuple[TimingRuleCandidate, ...]:
        if (
            context.event.player_id != context.state.active_player_id
            or not is_command_abilities_event(context.event, context.state)
        ):
            return ()
        return tuple(
            o.candidate(context.state)
            for o in _offers(context.state, context.decisions, self.source_rule_id)
        )

    def direct_dispatch(self, context: RuntimeContentEventContext) -> RuntimeContentEventResult:
        raise GameLifecycleError("A Bodyguard return requires a selected Command ability.")


def current_offer(
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    *,
    recorded: bool = False,
) -> RevivalOffer | None:
    if (
        state.current_battle_phase is not BattlePhase.COMMAND
        or not isinstance(request.payload, dict)
        or request.actor_id != state.active_player_id
        or request.decision_type != SELECT_BODYGUARD_RETURN_DECISION_TYPE
    ):
        return None
    source = request.payload.get("source_rule_id")
    if not isinstance(source, str):
        return None
    window = command_abilities_window(state)
    context = SequencingConflictContext(
        conflict_id=window.window_id,
        game_id=state.game_id,
        timing_window=window,
        player_ids=state.player_ids,
        active_player_id=window.active_player_id,
    )
    for offer in _offers(
        state, decisions, source, recorded_id=request.request_id if recorded else None
    ):
        if selected_timing_request_is_current(
            decisions=decisions,
            context=context,
            request=request,
            candidates=(offer.candidate(state),),
        ):
            return offer
    return None


def apply_return(
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> tuple[HealingEffect | RevivalOffer, DecisionRequest | None]:
    record = decisions.record_for_result(result)
    offer = current_offer(state, decisions, request, recorded=True)
    if offer is None or record.request != request:
        raise GameLifecycleError("Bodyguard return lost its selected Command source.")
    if result.selected_option_id == "decline":
        return offer, None
    if result.selected_option_id != "return":
        raise GameLifecycleError("Unknown Bodyguard return option.")
    view = rules_unit_view_by_id(state=state, unit_instance_id=offer.target_unit_instance_id)
    anchors = healing_phase_start_model_ids(state=state, decisions=decisions, rules_unit=view)
    roll = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason="Return D3 destroyed Bodyguard models",
            roll_type=ROLL,
            actor_id=offer.bearer,
        )
    )
    amount = D3RollResult.from_source_d6_result(roll.original_result)
    effect = HealingEffect(
        effect_id=offer.effect_id,
        target_unit_instance_id=offer.target_unit_instance_id,
        source_rule_id=offer.source,
        amount=amount.value,
        selection_actor_player_id=offer.owner,
        opposing_player_id=healing_opposing_player_id(state=state, player_id=offer.owner),
        phase_start_model_ids=anchors,
        source_context=validate_json_value(
            {
                "source_kind": SELECT_BODYGUARD_RETURN_DECISION_TYPE,
                "request_id": request.request_id,
                "result_id": result.result_id,
                "source_model_instance_id": offer.bearer,
                "d3_result": amount.to_payload(),
                "revive_destroyed_models_only": True,
                "revive_model_full_health": True,
                "eligible_revival_model_ids": list(offer.eligible),
            }
        ),
    )
    return resolve_healing_until_blocked(
        state=state,
        decisions=decisions,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        effect=effect,
    )
