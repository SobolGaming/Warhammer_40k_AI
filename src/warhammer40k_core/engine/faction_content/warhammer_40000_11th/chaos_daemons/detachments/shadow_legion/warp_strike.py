"""Warp Strike. Reuse the Fight-end boundary and the accepted reserve-entry transaction."""

from dataclasses import replace

from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.primary_historical_events import (
    primary_reserve_entry_source_terminal_bindings_payload,
    record_primary_reserve_entry_provider_terminal_event,
)
from warhammer40k_core.engine.primary_reserve_entry_provider import (
    PrimaryReserveEntryAbilityAuthorityKind,
    PrimaryReserveEntryAbilityProviderDefinition,
    primary_reserve_entry_provider_from_accepted_ability_decision,
)
from warhammer40k_core.engine.reserves import ReserveOrigin, ReserveStatus
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    current_rules_unit_views_for_identity,
    rules_unit_owner_player_id,
    rules_unit_views_for_state,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import (
    SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
    TurnEndHookBinding,
    TurnEndRequestContext,
    TurnEndResultContext,
)
from warhammer40k_core.engine.unit_destroyed_hooks import (
    unit_destruction_completion_events_for_phase,
)
from warhammer40k_core.engine.unit_proximity import unit_within_enemy_engagement_range
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import shadow_legion_allies_v1008

_SHEET = "csm-v1008:warp-talons"
_ABILITY = _SHEET + ":warp-strike"
_HOOK = _ABILITY + ":fight-end"
_SOURCE = "40k-app:v1008:chaos-space-marines:warp-talons"
_USED = "shadow_legion_warp_strike_used"
_DECLINED = "shadow_legion_warp_strike_declined"
PRIMARY_RESERVE_ENTRY_PROVIDER_DEFINITION = PrimaryReserveEntryAbilityProviderDefinition(
    provider_id=_HOOK,
    source_terminal_event_type=_USED,
    authority_kind=PrimaryReserveEntryAbilityAuthorityKind.DATASHEET_ABILITY,
    source_rule_id=_SOURCE,
    content_id=_ABILITY,
    terminal_static_identity=(("ability_id", _ABILITY), ("phase", BattlePhase.FIGHT.value)),
    terminal_request_identity_keys=(
        "destroyed_enemy_unit_instance_ids",
        "destruction_event_ids",
        "battle_round",
        "active_player_id",
    ),
    terminal_result_identity_keys=("ability_id", "target_unit_instance_id"),
)


def binding() -> TurnEndHookBinding:
    return TurnEndHookBinding(
        hook_id=_HOOK,
        source_id=_SOURCE,
        candidate_handler=_candidates,
        result_handler=_apply,
        trigger_kind=TimingTriggerKind.END_PHASE,
    )


def _owned(ctx: TurnEndRequestContext | TurnEndResultContext, view: RulesUnitView) -> bool:
    for component in view.rules_present_components:
        unit = component.unit
        if unit.datasheet_id != _SHEET:
            continue
        from .rule import army_uses_shadow_legion

        if not army_uses_shadow_legion(state=ctx.state, player_id=view.owner_player_id):
            return False
        (expected,) = tuple(
            a
            for c in shadow_legion_allies_v1008.assemblies().allies
            if c.sheet.datasheet_id == _SHEET
            for a in c.sheet.abilities
            if a.ability_id == _ABILITY and a.source_id == _SOURCE
        )
        if tuple(a for a in unit.datasheet_abilities if a.ability_id == _ABILITY) != (expected,):
            raise GameLifecycleError("Warp Strike datasheet authority drift.")
        active = active_ability_model_ids_for_unit(state=ctx.state, unit=unit)
        if any(m.model_instance_id in active for m in unit.alive_own_models()):
            return True
    return False


def _template(
    ctx: TurnEndRequestContext | TurnEndResultContext, view: RulesUnitView
) -> DecisionRequest | None:
    state = ctx.state
    if state.current_battle_phase is not BattlePhase.FIGHT or not _owned(ctx, view):
        return None
    target = view.unit_instance_id
    actor = view.owner_player_id
    reserve = state.reserve_state_for_unit(target)
    if reserve is not None and reserve.status is not ReserveStatus.ARRIVED:
        return None
    if (
        state.battlefield_state is None
        or not state.battlefield_state.is_unit_placed(target)
        or unit_within_enemy_engagement_range(state=state, unit_instance_id=target)
    ):
        return None
    common: dict[str, JsonValue] = {
        "player_id": actor,
        "source_rule_id": _SOURCE,
        "hook_id": _HOOK,
        "ability_id": _ABILITY,
        "target_unit_instance_id": target,
    }
    identity: dict[str, JsonValue] = {
        **common,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "active_player_id": state.active_player_id,
        "phase": BattlePhase.FIGHT.value,
    }
    for event in ctx.decisions.event_log.records:
        if event.event_type not in {_USED, _DECLINED}:
            continue
        prior = event.payload
        if isinstance(prior, dict) and all(prior.get(k) == v for k, v in identity.items()):
            return None
    victims: list[JsonValue] = []
    occurrences: list[JsonValue] = []
    for event_id, payload in unit_destruction_completion_events_for_phase(
        state=state, event_log=ctx.decisions.event_log, completed_phase=BattlePhase.FIGHT
    ):
        cause = ModelDestructionAttribution.from_model_destroyed_payload(payload)
        origin = cause.source_rules_unit_instance_id
        if origin is None or cause.destroying_player_id != actor:
            continue
        destroyed = payload.get("target_unit_instance_id")
        if not isinstance(destroyed, str):
            raise GameLifecycleError("Warp Strike requires unit destruction identity.")
        if rules_unit_owner_player_id(state=state, unit_instance_id=destroyed) == actor:
            continue
        if not any(
            v.unit_instance_id == target
            for v in current_rules_unit_views_for_identity(state=state, unit_instance_id=origin)
        ):
            continue
        victims.append(destroyed)
        occurrences.append(event_id)
    if not occurrences:
        return None
    return DecisionRequest(
        request_id="template:turn-end-rule",
        decision_type=SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
        actor_id=actor,
        payload={
            **identity,
            "destroyed_enemy_unit_instance_ids": victims,
            "destruction_event_ids": occurrences,
        },
        options=tuple(
            DecisionOption(
                option_id=f"{_HOOK}:{target}:{action}",
                label=action.title() + " Warp Strike",
                payload={
                    **common,
                    "submission_kind": "shadow_legion_warp_strike",
                    "use_ability": action == "use",
                },
            )
            for action in ("use", "decline")
        ),
    )


def _candidates(ctx: TurnEndRequestContext) -> tuple[TimingRuleCandidate, ...]:
    if (
        ctx.trigger_kind is not TimingTriggerKind.END_PHASE
        or ctx.completed_phase is not BattlePhase.FIGHT
    ):
        return ()
    return tuple(
        timing_candidate_for_request(
            template=request,
            participant_id=f"{_HOOK}:{view.unit_instance_id}",
            source_rule_id=_SOURCE,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=ctx.state.next_decision_request_id,
        )
        for view in rules_unit_views_for_state(state=ctx.state)
        if (request := _template(ctx, view)) is not None
    )


def _apply(ctx: TurnEndResultContext) -> bool:
    request = ctx.request
    payload = request.payload
    if not isinstance(payload, dict) or payload.get("hook_id") != _HOOK:
        return False
    unit = payload.get("target_unit_instance_id")
    owner = request.actor_id
    if (
        not isinstance(unit, str)
        or owner is None
        or ctx.result.actor_id != owner
        or ctx.result.request_id != request.request_id
    ):
        raise GameLifecycleError("Warp Strike owner or request drift.")
    matches = tuple(
        v for v in rules_unit_views_for_state(state=ctx.state) if v.unit_instance_id == unit
    )
    if len(matches) != 1:
        raise GameLifecycleError("Warp Strike requires one current rules unit.")
    view = matches[0]
    expected = _template(ctx, view)
    if expected is None or replace(expected, request_id=request.request_id) != request:
        raise GameLifecycleError("Warp Strike phase, victim, source or engagement drift.")
    selected = request.option_by_id(ctx.result.selected_option_id)
    if ctx.result.payload != selected.payload or not isinstance(selected.payload, dict):
        raise GameLifecycleError("Warp Strike option drift.")
    used = selected.payload["use_ability"] is True
    terminal: dict[str, JsonValue] = {
        **payload,
        "request_id": request.request_id,
        "result_id": ctx.result.result_id,
        "selected_option_id": selected.option_id,
        "use_ability": used,
        "reserve_state": None,
    }
    if not used:
        ctx.decisions.event_log.append(_DECLINED, terminal)
        return True
    provider = primary_reserve_entry_provider_from_accepted_ability_decision(
        state=ctx.state,
        decisions=ctx.decisions,
        result=ctx.result,
        provider_id=_HOOK,
        source_rule_id=_SOURCE,
        target_rules_unit_instance_id=unit,
        source_terminal_event_type=_USED,
    )
    entry = ctx.state.reposition_unit_to_strategic_reserves(
        decisions=ctx.decisions,
        player_id=owner,
        unit_instance_id=unit,
        provider=provider,
        reserve_origin=ReserveOrigin.DURING_BATTLE_ABILITY,
        source_rule_ids=(_SOURCE,),
    )
    terminal["reserve_state"] = validate_json_value(entry.to_payload())
    terminal.update(primary_reserve_entry_source_terminal_bindings_payload(((provider, entry),)))
    event = ctx.decisions.event_log.append(_USED, terminal)
    record_primary_reserve_entry_provider_terminal_event(
        event_log=ctx.decisions.event_log,
        provider=provider,
        reserve_state=entry,
        source_terminal_event=event,
    )
    return True
