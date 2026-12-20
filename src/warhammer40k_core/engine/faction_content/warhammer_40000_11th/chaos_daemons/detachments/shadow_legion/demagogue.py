"""Demagogue uses the Apostle's physical base and the active rules unit's shock."""

from dataclasses import replace

from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookBinding
from warhammer40k_core.engine.battle_shock_rule_choices import (
    CHOICE_HOOK_ID_FIELD,
    SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
    BattleShockRuleChoice,
    BattleShockRuleChoiceContext,
)
from warhammer40k_core.engine.battle_shock_rule_clear import CLEAR_ACTION, apply_friendly_clear
from warhammer40k_core.engine.command_phase_start_hooks import (
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
    CommandPhaseStartRequestContext,
    CommandPhaseStartResultContext,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
    FightPhaseStartHookBinding,
    FightPhaseStartRequestContext,
    FightPhaseStartResultContext,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import selected_request_is_current
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartRequestContext,
    ShootingPhaseStartResultContext,
)
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import UnitInstance

from .stock_allies import StockAbility

_RULE = StockAbility("dark-apostle", "demagogue")
_HOOK = _RULE.ability + ":start"
_SOURCE = _RULE.source + ":demagogue"
_SPECIAL = {
    BattlePhase.COMMAND: SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    BattlePhase.SHOOTING: SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
    BattlePhase.FIGHT: SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
}
SUBSCRIPTION = RuntimeContentEventSubscription(
    subscription_id=_HOOK,
    source_rule_id=_SOURCE,
    trigger_kind=TimingTriggerKind.START_PHASE,
    handler_id=_HOOK,
)


def _template(state: GameState, unit: UnitInstance, request_id: str) -> DecisionRequest | None:
    phase = state.current_battle_phase
    if phase is None or not state.battle_shocked_unit_ids:
        return None
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id)
    root = view.unit_instance_id
    actor = view.owner_player_id
    if _RULE.component(state, actor, root) != unit.unit_instance_id:
        return None
    active = active_ability_model_ids_for_unit(state=state, unit=unit)
    bearer = next(
        (
            m.model_instance_id
            for m in unit.alive_own_models()
            if m.model_profile_id == _RULE.sheet + ":dark-apostle" and m.model_instance_id in active
        ),
        None,
    )
    if bearer is None:
        return None
    source = next(
        (
            m
            for m in placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=root)
            if m.model_id == bearer
        ),
        None,
    )
    if source is None:
        return None
    targets = tuple(
        t.unit_instance_id
        for t in placed_alive_rules_unit_views(state=state)
        if t.owner_player_id == actor
        and t.unit_instance_id in state.battle_shocked_unit_ids
        and "HERETIC ASTARTES" in t.faction_keywords
        and any(
            source.range_to(m) <= 12
            for m in placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=t.unit_instance_id
            )
        )
    )
    if not targets:
        return None
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "phase": phase.value,
        "battle_round": state.battle_round,
        "active_player_id": state.active_player_id,
        "actor_may_be_non_active": True,
        "hook_id": _HOOK,
        CHOICE_HOOK_ID_FIELD: _HOOK,
        "source_rule_id": _SOURCE,
        "source_model_instance_id": bearer,
        "source_unit_instance_id": unit.unit_instance_id,
        "player_id": actor,
    }
    return DecisionRequest(
        request_id=request_id,
        decision_type=_SPECIAL.get(phase, SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE),
        actor_id=actor,
        payload=payload,
        options=(
            DecisionOption("decline", "Decline Demagogue", {**payload, "action": "decline"}),
            *(
                DecisionOption(
                    "demagogue:" + t,
                    "Remove Battle-shock from " + t,
                    {**payload, "action": CLEAR_ACTION, "selected_unit_instance_id": t},
                )
                for t in targets
            ),
        ),
    )


def _choices(
    state: GameState, decisions: DecisionController, actor: str, *, pending: str | None = None
) -> tuple[TimingRuleCandidate, ...]:
    phase = state.current_battle_phase
    if phase is None or not state.battle_shocked_unit_ids:
        return ()
    army = state.army_definition_for_player(actor)
    if army is None:
        return ()
    offers: list[TimingRuleCandidate] = []
    for unit in army.units:
        if unit.datasheet_id != _RULE.sheet:
            continue
        # A decline closes just this window. A selected target spends this unit's use.
        if any(
            r.request.request_id != pending
            and isinstance(p := r.request.payload, dict)
            and p.get(CHOICE_HOOK_ID_FIELD) == _HOOK
            and p.get("source_unit_instance_id") == unit.unit_instance_id
            and (
                r.result.selected_option_id != "decline"
                or (
                    p.get("phase") == phase.value
                    and p.get("active_player_id") == state.active_player_id
                    and p.get("battle_round") == state.battle_round
                )
            )
            for r in decisions.records
        ):
            continue
        template = _template(state, unit, "template:" + _HOOK)
        if template is not None:
            offers.append(
                timing_candidate_for_request(
                    template=template,
                    participant_id=_HOOK + ":" + unit.unit_instance_id,
                    source_rule_id=_SOURCE,
                    requirement=SequencingRequirement.OPTIONAL,
                    next_request_id=state.next_decision_request_id,
                )
            )
    return tuple(offers)


def _normal(context: RuntimeContentEventContext) -> tuple[TimingRuleCandidate, ...]:
    if context.state.current_battle_phase in _SPECIAL:
        return ()
    return _choices(context.state, context.decisions, context.event.player_id)


def _special(
    context: CommandPhaseStartEffectContext
    | ShootingPhaseStartRequestContext
    | FightPhaseStartRequestContext,
) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        c
        for actor in context.state.player_ids
        for c in _choices(context.state, context.decisions, actor)
    )


def _command_request(context: CommandPhaseStartRequestContext) -> DecisionRequest | None:
    # Keep the finite command provider and scheduler on exactly the same templates.
    for player in context.state.player_ids:
        for candidate in _choices(context.state, context.decisions, player):
            if candidate.request_template is not None:
                return replace(candidate.request_template, request_id=context.issue_request_id())
    return None


def _validate(context: BattleShockRuleChoiceContext) -> None:
    state, request = context.state, context.request
    options = _choices(state, context.decisions, request.actor_id or "", pending=request.request_id)
    if state.current_battle_phase is BattlePhase.COMMAND and state.active_player_id is not None:
        from warhammer40k_core.engine.command_phase_start_sequencing import (
            command_start_timing_context,
        )
        from warhammer40k_core.engine.timing_request_candidates import (
            selected_timing_request_is_current,
        )

        current = selected_timing_request_is_current(
            decisions=context.decisions,
            context=command_start_timing_context(
                state, battle_round=state.battle_round, active_player_id=state.active_player_id
            ),
            request=request,
            candidates=options,
        )
    else:
        current = selected_request_is_current(
            state=state, decisions=context.decisions, request=request, candidates=options
        )
    if not current:
        raise GameLifecycleError(
            "Demagogue requires the Apostle and a shocked friendly target within 12 inches."
        )


def _apply(context: BattleShockRuleChoiceContext, result: DecisionResult) -> None:
    if result.selected_option_id != "decline":
        apply_friendly_clear(context, result)


def _special_result(
    context: CommandPhaseStartResultContext
    | ShootingPhaseStartResultContext
    | FightPhaseStartResultContext,
) -> bool:
    data = context.request.payload
    if not isinstance(data, dict) or data.get(CHOICE_HOOK_ID_FIELD) != _HOOK:
        return False
    choice = BattleShockRuleChoiceContext(context.state, context.decisions, context.request)
    _validate(choice)
    context.result.validate_for_request(context.request)
    _apply(choice, context.result)
    return True


def _direct(_context: RuntimeContentEventContext) -> RuntimeContentEventResult:
    return RuntimeContentEventResult.unsupported(
        SUBSCRIPTION, reason="phase_start_requires_sequencing"
    )


def event_handler() -> RuntimeContentEventHandlerBinding:
    return RuntimeContentEventHandlerBinding(
        handler_id=_HOOK, handler=_direct, candidate_handler=_normal
    )


def binding() -> BattleShockHookBinding:
    return BattleShockHookBinding(
        hook_id=_HOOK, source_id=_SOURCE, rule_choice=BattleShockRuleChoice(_validate, _apply)
    )


def command() -> CommandPhaseStartHookBinding:
    return CommandPhaseStartHookBinding(
        request_handler=_command_request,
        hook_id=_HOOK,
        source_id=_SOURCE,
        candidate_handler=_special,
        result_handler=_special_result,
    )


def shooting() -> ShootingPhaseStartHookBinding:
    return ShootingPhaseStartHookBinding(
        hook_id=_HOOK, source_id=_SOURCE, candidate_handler=_special, result_handler=_special_result
    )


def fight() -> FightPhaseStartHookBinding:
    return FightPhaseStartHookBinding(
        hook_id=_HOOK, source_id=_SOURCE, candidate_handler=_special, result_handler=_special_result
    )
