"""Slaughterbound restoration through the ordinary Core model-return flow."""

from __future__ import annotations

from dataclasses import dataclass, replace

from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.command_phase_start_candidates import command_request_context
from warhammer40k_core.engine.command_phase_start_hooks import (
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
    CommandPhaseStartRequestContext,
    CommandPhaseStartResultContext,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.healing_geometry import (
    healing_opposing_player_id,
    healing_phase_start_model_ids,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_views_for_state
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

HOOK_ID = "world-eaters:rage-eternal"
_CHOICE_EVENT = "world_eaters_rage_eternal_selected"


@dataclass(frozen=True, slots=True)
class _Revival:
    group: RulesUnitView
    leader_model_id: str
    candidate_bodyguard_ids: tuple[str, ...]


def bindings(armies: tuple[ArmyDefinition, ...]) -> tuple[CommandPhaseStartHookBinding, ...]:
    if not any(
        item.ability_id == source.RAGE_ETERNAL_ABILITY_ID
        and item.source_id == source.RAGE_ETERNAL_SOURCE_ID
        for army in armies
        for unit in army.units
        for item in unit.datasheet_abilities
    ):
        return ()
    return (
        CommandPhaseStartHookBinding(
            hook_id=HOOK_ID,
            source_id=source.RAGE_ETERNAL_SOURCE_ID,
            request_handler=_next_request,
            candidate_handler=_candidates,
            result_handler=_apply,
        ),
    )


def _available(context: CommandPhaseStartRequestContext) -> tuple[_Revival, ...]:
    state = context.state
    board = state.battlefield_state
    if board is None:
        return ()
    available: list[_Revival] = []
    for view in rules_unit_views_for_state(state=state):
        if view.owner_player_id != context.active_player_id or not view.is_attached_rules_unit:
            continue
        bodyguards = tuple(
            model
            for component in view.living_components
            if component.role == "bodyguard"
            for model in component.unit.own_models
        )
        if not any(
            model.is_alive and board.model_placement_or_none(model.model_instance_id) is not None
            for model in bodyguards
        ):
            continue
        removed = set(board.removed_model_ids)
        candidates = tuple(
            sorted(
                m.model_instance_id
                for m in bodyguards
                if not m.is_alive and m.model_instance_id in removed
            )
        )
        if not candidates:
            continue
        for component in view.living_components:
            if component.role != "leader" or not any(
                item.ability_id == source.RAGE_ETERNAL_ABILITY_ID
                and item.source_id == source.RAGE_ETERNAL_SOURCE_ID
                for item in component.unit.datasheet_abilities
            ):
                continue
            for model in component.unit.alive_own_models():
                if board.model_placement_or_none(model.model_instance_id) is not None and not any(
                    event.event_type == _CHOICE_EVENT
                    and isinstance(event.payload, dict)
                    and event.payload.get("battle_round") == state.battle_round
                    and event.payload.get("source_model_instance_id") == model.model_instance_id
                    for event in context.decisions.event_log.records
                ):
                    available.append(_Revival(view, model.model_instance_id, candidates))
    return tuple(available)


def _template(context: CommandPhaseStartRequestContext, revival: _Revival) -> DecisionRequest:
    data: dict[str, JsonValue] = {
        "hook_id": HOOK_ID,
        "game_id": context.state.game_id,
        "active_player_id": context.active_player_id,
        "source_rule_id": source.RAGE_ETERNAL_SOURCE_ID,
        "source_model_instance_id": revival.leader_model_id,
        "target_unit_instance_id": revival.group.unit_instance_id,
        "eligible_revival_model_ids": list(revival.candidate_bodyguard_ids),
        "battle_round": context.state.battle_round,
        "phase": BattlePhase.COMMAND.value,
        "player_id": context.active_player_id,
    }
    return DecisionRequest(
        request_id="timing-request-template",
        decision_type=SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=context.active_player_id,
        payload=data,
        options=(
            DecisionOption("decline", "Decline Rage Eternal", {**data, "declined": True}),
            DecisionOption("use", "Use Rage Eternal", {**data, "declined": False}),
        ),
    )


def _next_request(context: CommandPhaseStartRequestContext) -> DecisionRequest | None:
    revivals = _available(context)
    if not revivals:
        return None
    return replace(_template(context, revivals[0]), request_id=context.issue_request_id())


def _candidates(context: CommandPhaseStartEffectContext) -> tuple[TimingRuleCandidate, ...]:
    request = command_request_context(context)
    return tuple(
        timing_candidate_for_request(
            template=_template(request, revival),
            participant_id=f"{HOOK_ID}:{revival.leader_model_id}",
            source_rule_id=source.RAGE_ETERNAL_SOURCE_ID,
            requirement=SequencingRequirement.MANDATORY,
            next_request_id=context.state.next_decision_request_id,
        )
        for revival in _available(request)
    )


def _apply(context: CommandPhaseStartResultContext) -> bool:
    payload = payload_object(context.request.payload)
    if payload.get("hook_id") != HOOK_ID:
        return False
    context.result.validate_for_request(context.request)
    request = CommandPhaseStartRequestContext(
        state=context.state,
        decisions=context.decisions,
        active_player_id=context.active_player_id,
    )
    model_id = payload_string(payload, "source_model_instance_id")
    revival = next((item for item in _available(request) if item.leader_model_id == model_id), None)
    if revival is None or _template(request, revival).payload != payload:
        raise GameLifecycleError("Rage Eternal's source or returning Bodyguard is unavailable.")
    declined = context.result.selected_option_id == "decline"
    evidence = {
        **payload,
        "request_id": context.request.request_id,
        "result_id": context.result.result_id,
        "declined": declined,
    }
    context.decisions.event_log.append(_CHOICE_EVENT, evidence)
    if not declined:
        effect = HealingEffect(
            effect_id=f"{HOOK_ID}:{context.result.result_id}",
            target_unit_instance_id=revival.group.unit_instance_id,
            amount=1,
            opposing_player_id=healing_opposing_player_id(
                state=context.state, player_id=context.active_player_id
            ),
            selection_actor_player_id=context.active_player_id,
            source_rule_id=source.RAGE_ETERNAL_SOURCE_ID,
            source_context={
                **evidence,
                "revive_destroyed_models_only": True,
                "revive_model_full_health": True,
            },
            phase_start_model_ids=healing_phase_start_model_ids(
                state=context.state,
                decisions=context.decisions,
                rules_unit=revival.group,
            ),
        )
        resolve_healing_until_blocked(
            state=context.state,
            decisions=context.decisions,
            ruleset_descriptor=context.state.runtime_ruleset_descriptor(),
            effect=effect,
        )
    return True
