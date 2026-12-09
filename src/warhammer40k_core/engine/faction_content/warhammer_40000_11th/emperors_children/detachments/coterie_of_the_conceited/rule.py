from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.core.dice import (
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_round_hooks import (
    SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
    BattleRoundStartHookBinding,
    BattleRoundStartRequestContext,
    BattleRoundStartResultContext,
    battle_round_submitted_quantity,
)
from warhammer40k_core.engine.damage_allocation import MortalWoundApplicationProgress
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest, parameterized_decision_option
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    PersistingEffect,
    generic_rule_persisting_effect,
)
from warhammer40k_core.engine.event_log import EventLog, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.faction_rule_states import FactionRuleState
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    continue_rule_mortal_wound_application,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.mortal_wound_target_lineage import MortalWoundTargetLineage
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
    SetupStep,
)
from warhammer40k_core.engine.retained_model_presence import model_is_present_on_battlefield
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    generic_rule_effect_payload,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_event_candidates import runtime_event_candidate
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.stratagems_model import StratagemUseRecord
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import battle_round_unit_destruction_events
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
)

from .unbound_arrogance import DETACHMENT_ID
from .unbound_arrogance import STRATAGEM_ID as UNBOUND_ARROGANCE_ID

CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:coterie_of_the_conceited:rule:scaffold"
)
PLEDGE_RUNTIME_ID = "warhammer_40000_11th:emperors_children:coterie:pledges"
FACTION_ID = "emperors-children"
DETACHMENT_PACKAGE_ID = faction_detachments_2026_27.SOURCE_PACKAGE_ID
SOURCE_ID = f"{DETACHMENT_PACKAGE_ID}:detachment:{FACTION_ID}:{DETACHMENT_ID}"
HOOK_ID = f"{PLEDGE_RUNTIME_ID}:start"
PLEDGE_STATE_KIND = "emperors_children_coterie_pledge"
SETTLEMENT_STATE_KIND = "emperors_children_coterie_pledge_settlement"
PENALTY_SOURCE_KIND = "emperors_children_coterie_pledge_penalty"
_PLEDGED = "emperors_children_coterie_pledged"
_SETTLED = "emperors_children_coterie_pledge_settled"
_CRITICAL_HITS_EFFECT_PREFIX = f"{PLEDGE_RUNTIME_ID}:critical-hits:"
_CRITICAL_HITS_RULE_ID = f"{SOURCE_ID}:critical-hits"
_END_ROUND = RuntimeContentEventSubscription(
    subscription_id=f"{PLEDGE_RUNTIME_ID}:end-round",
    source_rule_id=SOURCE_ID,
    trigger_kind=TimingTriggerKind.END_BATTLE_ROUND,
    handler_id=f"{PLEDGE_RUNTIME_ID}:settle",
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        battle_round_start_hook_bindings=(
            BattleRoundStartHookBinding(
                hook_id=HOOK_ID,
                source_id=SOURCE_ID,
                request_handler=_next_request,
                candidate_handler=_pledge_candidates,
                result_handler=_record_pledge,
                history_validator=_validate_history,
            ),
        ),
        event_subscriptions=(_END_ROUND,),
        event_handler_bindings=(
            RuntimeContentEventHandlerBinding(
                handler_id=_END_ROUND.handler_id,
                handler=_settle_pledge,
                candidate_handler=_settlement_candidates,
            ),
        ),
        mortal_wound_feel_no_pain_hook_bindings=(
            MortalWoundFeelNoPainContinuationHookBinding(
                hook_id=f"{PLEDGE_RUNTIME_ID}:penalty",
                source_id=SOURCE_ID,
                source_kind=PENALTY_SOURCE_KIND,
                handler=_continue_penalty,
            ),
        ),
        attack_reroll_permission_bindings=(
            AttackRerollPermissionBinding(
                modifier_id=f"{PLEDGE_RUNTIME_ID}:reroll-ones",
                source_id=SOURCE_ID,
                handler=_reroll_ones,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=f"{PLEDGE_RUNTIME_ID}:melee-abilities",
                source_id=SOURCE_ID,
                handler=_melee_abilities,
            ),
        ),
    )


def _coterie_army(state: GameState, player_id: str) -> ArmyDefinition | None:
    army = state.army_definition_for_player(player_id)
    if (
        army is None
        or army.detachment_selection.faction_id != FACTION_ID
        or DETACHMENT_ID not in army.detachment_selection.detachment_ids
    ):
        return None
    return army


def _living_warlord(army: ArmyDefinition) -> str | None:
    warlords = tuple(
        model
        for unit in army.units
        for model in unit.own_models
        if "WARLORD" in model.keyword_assignment.keywords
    )
    if not warlords:
        return None
    (warlord,) = warlords
    return warlord.model_instance_id if warlord.is_alive else None


def _present_warlord(state: GameState, army: ArmyDefinition) -> str | None:
    warlord_id = _living_warlord(army)
    if warlord_id is not None and model_is_present_on_battlefield(
        state=state, model_instance_id=warlord_id
    ):
        return warlord_id
    return None


def _round_record(state: GameState, player_id: str, state_kind: str) -> FactionRuleState | None:
    matches = tuple(
        record
        for record in state.faction_rule_states_for_player(
            player_id=player_id, state_kind=state_kind
        )
        if record.source_rule_id == SOURCE_ID
        and isinstance(record.payload, dict)
        and record.payload.get("battle_round") == state.battle_round
    )
    if not matches:
        return None
    (record,) = matches
    return record


def _pledge_templates(context: BattleRoundStartRequestContext) -> tuple[DecisionRequest, ...]:
    state = context.state
    requests: list[DecisionRequest] = []
    for player_id in state.player_ids:
        army = _coterie_army(state, player_id)
        if army is None or _round_record(state, player_id, PLEDGE_STATE_KIND) is not None:
            continue
        warlord_id = _present_warlord(state, army)
        if warlord_id is None:
            continue
        requests.append(
            DecisionRequest(
                request_id="timing-request-template",
                decision_type=SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
                actor_id=player_id,
                payload={
                    "game_id": state.game_id,
                    "battle_round": state.battle_round,
                    "source_rule_id": SOURCE_ID,
                    "hook_id": HOOK_ID,
                    "model_instance_id": warlord_id,
                    "label": "Pledge enemy units destroyed this battle round",
                },
                options=(parameterized_decision_option(),),
            )
        )
    return tuple(requests)


def _next_request(context: BattleRoundStartRequestContext) -> DecisionRequest | None:
    templates = _pledge_templates(context)
    if not templates:
        return None
    return replace(templates[0], request_id=context.issue_request_id())


def _pledge_candidates(context: BattleRoundStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        timing_candidate_for_request(
            template=template,
            participant_id=f"{HOOK_ID}:{template.actor_id}",
            source_rule_id=SOURCE_ID,
            requirement=SequencingRequirement.MANDATORY,
            next_request_id=context.issue_request_id,
            label="Pledges to the Dark Prince",
        )
        for template in _pledge_templates(context)
    )


def _record_pledge(context: BattleRoundStartResultContext) -> bool:
    payload = context.request.payload
    if not isinstance(payload, dict) or payload.get("hook_id") != HOOK_ID:
        return False
    if context.request.decision_type != SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE:
        raise GameLifecycleError("Pledge requires a battle-round quantity decision.")
    player_id = context.request.actor_id
    if player_id is None:
        raise GameLifecycleError("Pledge requires an owning player.")
    quantity = battle_round_submitted_quantity(context.result)
    state = context.state
    record = FactionRuleState(
        state_id=f"{HOOK_ID}:{state.battle_round}:{player_id}",
        player_id=player_id,
        faction_id=FACTION_ID,
        source_rule_id=SOURCE_ID,
        state_kind=PLEDGE_STATE_KIND,
        setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
        request_id=context.request.request_id,
        result_id=context.result.result_id,
        payload={
            "battle_round": state.battle_round,
            "warlord_model_instance_id": payload["model_instance_id"],
            "quantity": quantity,
        },
    )
    state.record_faction_rule_state(record)
    context.decisions.event_log.append(_PLEDGED, validate_json_value(record.to_payload()))
    return True


def _settlement_candidates(context: RuntimeContentEventContext) -> tuple[TimingRuleCandidate, ...]:
    state, player_id = context.state, context.event.player_id
    if (
        _coterie_army(state, player_id) is None
        or _round_record(state, player_id, SETTLEMENT_STATE_KIND) is not None
        or (
            _round_record(state, player_id, PLEDGE_STATE_KIND) is None
            and _unbound_use(state, player_id) is None
        )
    ):
        return ()
    candidate = runtime_event_candidate(
        context,
        _END_ROUND,
        occurrence_id=f"pledge:{player_id}:{state.battle_round}",
        requirement=SequencingRequirement.MANDATORY,
        handler=_settle_pledge,
    )
    return () if candidate is None else (candidate,)


def _unbound_use(state: GameState, player_id: str) -> StratagemUseRecord | None:
    matches = tuple(
        use
        for use in state.stratagem_use_records_for_player(player_id)
        if use.stratagem_id == UNBOUND_ARROGANCE_ID
        and use.battle_round == state.battle_round
        and use.effects_resolved
    )
    if not matches:
        return None
    (use,) = matches
    return use


def _settle_pledge(context: RuntimeContentEventContext) -> RuntimeContentEventResult:
    state, player_id = context.state, context.event.player_id
    army = _coterie_army(state, player_id)
    pledge = _round_record(state, player_id, PLEDGE_STATE_KIND)
    unbound = _unbound_use(state, player_id)
    if army is None or (pledge is None and unbound is None):
        raise GameLifecycleError("Pledge settlement has no source declaration.")
    if _round_record(state, player_id, SETTLEMENT_STATE_KIND) is not None:
        raise GameLifecycleError("Pledge was already settled this battle round.")
    amount = (0 if pledge is None else _record_quantity(pledge, "quantity")) + int(
        unbound is not None
    )
    casualties = _enemy_destructions(
        state=state,
        event_log=context.decisions.event_log,
        player_id=player_id,
        battle_round=state.battle_round,
    )
    passed = len(casualties) >= amount
    warlord_id = None if passed else _living_warlord(army)
    unplaced_target = None
    if warlord_id is not None and not model_is_present_on_battlefield(
        state=state, model_instance_id=warlord_id
    ):
        target = rules_unit_view_by_id(
            state=state, unit_instance_id=state.unit_instance_id_for_model(warlord_id)
        )
        unplaced_target = MortalWoundTargetLineage.freeze_for_unplaced_rule(
            state=state,
            target_unit_instance_id=target.unit_instance_id,
            owner_player_id=player_id,
        )
    choice = unbound if pledge is None else pledge
    assert choice is not None
    settlement = FactionRuleState(
        state_id=f"{PLEDGE_RUNTIME_ID}:settle:{state.battle_round}:{player_id}",
        player_id=player_id,
        faction_id=FACTION_ID,
        source_rule_id=SOURCE_ID,
        state_kind=SETTLEMENT_STATE_KIND,
        setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
        request_id=choice.request_id,
        result_id=choice.result_id,
        payload={
            "battle_round": state.battle_round,
            "quantity": amount,
            "destruction_ids": list(casualties),
            "passed": passed,
            "points": amount if passed else 0,
        },
    )
    state.record_faction_rule_state(settlement)
    context.decisions.event_log.append(_SETTLED, validate_json_value(settlement.to_payload()))
    total = pact_points(state, player_id)
    if passed and total - amount < 7 <= total:
        for effect in _critical_hit_effects(
            state=state,
            army=army,
            battle_round=state.battle_round,
            active_player_id=state.turn_order[-1],
        ):
            state.record_persisting_effect(effect)
    if warlord_id is not None:
        _apply_penalty(
            context,
            settlement=settlement,
            model_instance_id=warlord_id,
            unplaced_target=unplaced_target,
        )
    return RuntimeContentEventResult.applied(
        _END_ROUND, replay_payload=validate_json_value(settlement.to_payload())
    )


def _enemy_destructions(
    *, state: GameState, event_log: EventLog, player_id: str, battle_round: int
) -> tuple[str, ...]:
    return tuple(
        event_id
        for event_id, owner in battle_round_unit_destruction_events(
            state=state, event_log=event_log, battle_round=battle_round
        )
        if owner != player_id
    )


def _critical_hit_effects(
    *,
    state: GameState,
    army: ArmyDefinition,
    battle_round: int,
    active_player_id: str,
) -> tuple[PersistingEffect, ...]:
    text = "At seven Pact points this unit scores Critical Hits on unmodified Hit rolls of 5+."
    span = TextSpan(text=text, start=0, end=len(text))
    effect = RuleEffectSpec(
        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
        source_span=span,
        parameters=(
            RuleParameter(key="status", value="critical_hit_threshold"),
            RuleParameter(key="attack_role", value="attacker"),
            RuleParameter(key="roll_type", value="hit"),
            RuleParameter(key="critical_threshold", value=5),
        ),
    )
    clause = RuleClause(
        clause_id=f"{SOURCE_ID}:seven-pact-points",
        source_span=span,
        target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=span),
        effects=(effect,),
    )
    rule_ir = RuleIR(
        rule_id=_CRITICAL_HITS_RULE_ID,
        source_id=SOURCE_ID,
        normalized_text=text,
        parser_version="manual",
        clauses=(clause,),
    )
    effects: list[PersistingEffect] = []
    for unit in army.units:
        if "EMPEROR'S CHILDREN" not in unit.faction_keywords:
            continue
        target = (unit.unit_instance_id,)
        context = RuleExecutionContext(
            game_id=state.game_id,
            player_id=army.player_id,
            battle_round=battle_round,
            phase=BattlePhase.FIGHT,
            active_player_id=active_player_id,
            source_unit_instance_id=unit.unit_instance_id,
        )
        payload = generic_rule_effect_payload(
            rule_ir=rule_ir,
            clause=clause,
            effect=effect,
            context=context,
            target_unit_instance_ids=target,
        )
        effects.append(
            generic_rule_persisting_effect(
                effect_id=f"{_CRITICAL_HITS_EFFECT_PREFIX}{unit.unit_instance_id}",
                source_rule_id=SOURCE_ID,
                owner_player_id=army.player_id,
                target_unit_instance_ids=target,
                started_battle_round=battle_round,
                started_phase=BattlePhase.FIGHT,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload=payload,
            )
        )
    return tuple(effects)


def _apply_penalty(
    context: RuntimeContentEventContext,
    *,
    settlement: FactionRuleState,
    model_instance_id: str,
    unplaced_target: MortalWoundTargetLineage | None,
) -> None:
    state, decisions = context.state, context.decisions
    phase = state.current_battle_phase
    if phase is None:
        raise GameLifecycleError("Pledge penalty requires a battle phase.")
    player_id = settlement.player_id
    target = rules_unit_view_by_id(
        state=state, unit_instance_id=state.unit_instance_id_for_model(model_instance_id)
    )
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    roll = manager.roll_d3(
        reason=f"Failed pledge for {model_instance_id}",
        roll_type=PENALTY_SOURCE_KIND,
        actor_id=player_id,
    )
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{settlement.state_id}:mortal-wounds",
        source_rule_id=SOURCE_ID,
        source_context={
            "source_kind": PENALTY_SOURCE_KIND,
            "settlement_id": settlement.state_id,
            "model_instance_id": model_instance_id,
            "battle_round": state.battle_round,
        },
        target_unit_instance_id=target.unit_instance_id,
        defender_player_id=player_id,
        priority_model_ids=(model_instance_id,),
        mortal_wounds=roll.value,
        spill_over=False,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=player_id,
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=phase,
            source_step=PENALTY_SOURCE_KIND,
        ),
    )
    routed = continue_rule_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=manager,
        unplaced_target=unplaced_target,
    )
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)


def _continue_penalty(context: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    state, decisions = context.state, context.decisions
    routed = resolve_rule_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=context.request,
        result=context.result,
        next_request_id=state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    if routed.request is None:
        return None
    queue_rule_mortal_wound_request(decisions, routed.request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage, decision_request=routed.request, payload={"source_rule_id": SOURCE_ID}
    )


def _validate_history(state: GameState, decisions: DecisionController) -> None:
    events = decisions.event_log.records
    pledge_rows: dict[tuple[str, int], tuple[FactionRuleState, int]] = {}
    settlements: dict[tuple[str, int], tuple[FactionRuleState, int]] = {}
    for row in state.faction_rule_states:
        if row.state_kind not in (PLEDGE_STATE_KIND, SETTLEMENT_STATE_KIND):
            continue
        round_number = _record_quantity(row, "battle_round")
        key = (row.player_id, round_number)
        event_type = _PLEDGED if row.state_kind == PLEDGE_STATE_KIND else _SETTLED
        rows = pledge_rows if row.state_kind == PLEDGE_STATE_KIND else settlements
        expected_id = (
            f"{HOOK_ID}:{round_number}:{row.player_id}"
            if row.state_kind == PLEDGE_STATE_KIND
            else f"{PLEDGE_RUNTIME_ID}:settle:{round_number}:{row.player_id}"
        )
        if (
            key in rows
            or not 1 <= round_number <= state.battle_round
            or _coterie_army(state, row.player_id) is None
            or row.faction_id != FACTION_ID
            or row.source_rule_id != SOURCE_ID
            or row.setup_step is not SetupStep.DECLARE_BATTLE_FORMATIONS
            or row.state_id != expected_id
        ):
            raise GameLifecycleError("Coterie pledge row has no valid round authority.")
        (row_index,) = _history_positions(decisions, event_type, row.to_payload())
        rows[key] = (row, row_index)
    if sum(event.event_type == _PLEDGED for event in events) != len(pledge_rows) or sum(
        event.event_type == _SETTLED for event in events
    ) != len(settlements):
        raise GameLifecycleError("Coterie pledge events and saved rows do not match.")

    verified: set[tuple[str, int]] = set()
    for decision in decisions.records:
        request, result = decision.request, decision.result
        if (
            request.decision_type != SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE
            or not isinstance(payload := request.payload, dict)
            or payload.get("hook_id") != HOOK_ID
        ):
            continue
        player_id = request.actor_id
        request_round = payload.get("battle_round")
        if type(player_id) is not str or type(request_round) is not int:
            raise GameLifecycleError("Coterie pledge choice lacks an actor and round.")
        key = (player_id, request_round)
        entry = pledge_rows.get(key)
        army = _coterie_army(state, player_id)
        if entry is None or army is None or key in verified:
            raise GameLifecycleError("Coterie pledge choice has no unique saved row.")
        row, row_index = entry
        (issued,) = _history_positions(decisions, "decision_requested", request.to_payload())
        (accepted,) = _history_positions(decisions, "decision_recorded", decision.to_payload())
        warlord = payload.get("model_instance_id")
        if (
            not issued < accepted < row_index
            or payload.get("source_rule_id") != SOURCE_ID
            or payload.get("game_id") != state.game_id
            or not any(
                model.model_instance_id == warlord
                and "WARLORD" in model.keyword_assignment.keywords
                for unit in army.units
                for model in unit.own_models
            )
            or (row.request_id, row.result_id) != (request.request_id, result.result_id)
            or row.payload
            != {
                "battle_round": request_round,
                "warlord_model_instance_id": warlord,
                "quantity": battle_round_submitted_quantity(result),
            }
        ):
            raise GameLifecycleError("Coterie pledge row drifted from its accepted choice.")
        verified.add(key)
    if verified != set(pledge_rows):
        raise GameLifecycleError("Coterie pledge row has no accepted choice.")

    validated_points: dict[str, int] = {}
    critical_hits_round: dict[str, int] = {}
    for (player_id, round_number), (settlement, index) in sorted(
        settlements.items(), key=lambda pair: pair[1][1]
    ):
        entry = pledge_rows.get((player_id, round_number))
        unbound = tuple(
            use
            for use in state.stratagem_use_records_for_player(player_id)
            if use.stratagem_id == UNBOUND_ARROGANCE_ID
            and use.battle_round == round_number
            and use.effects_resolved
        )
        if len(unbound) > 1:
            raise GameLifecycleError("Coterie settlement has duplicate Unbound Arrogance uses.")
        if unbound:
            (use_index,) = _history_positions(decisions, "stratagem_used", unbound[0].to_payload())
            if use_index >= index:
                raise GameLifecycleError("Coterie Unbound Arrogance occurred after settlement.")
        choice: FactionRuleState | StratagemUseRecord
        if entry is None:
            if not unbound:
                raise GameLifecycleError("Coterie settlement has no authenticated pledge.")
            choice = unbound[0]
            amount = 1
        else:
            choice = entry[0]
            amount = _record_quantity(entry[0], "quantity") + len(unbound)
        prefix = EventLog.from_payload([event.to_payload() for event in events[:index]])
        casualties = _enemy_destructions(
            state=state, event_log=prefix, player_id=player_id, battle_round=round_number
        )
        passed = len(casualties) >= amount
        if (
            (entry is not None and entry[1] >= index)
            or (settlement.request_id, settlement.result_id)
            != (choice.request_id, choice.result_id)
            or not isinstance(settlement.payload, dict)
            or type(settlement.payload.get("passed")) is not bool
            or _record_quantity(settlement, "points") != (amount if passed else 0)
            or _record_quantity(settlement, "quantity") != amount
            or settlement.payload.get("passed") is not passed
            or settlement.payload.get("destruction_ids") != list(casualties)
        ):
            raise GameLifecycleError("Coterie settlement drifted from its earned Pact points.")
        _validate_settlement_boundary(state, decisions, settlement, round_number, index)
        previous = validated_points.get(player_id, 0)
        total = previous + (amount if passed else 0)
        if previous < 7 <= total:
            critical_hits_round[player_id] = round_number
        validated_points[player_id] = total

    expected: dict[str, PersistingEffect] = {}
    if state.stage is GameLifecycleStage.BATTLE:
        for player_id, earned_round in critical_hits_round.items():
            army = _coterie_army(state, player_id)
            if army is None:
                raise GameLifecycleError("Coterie Critical Hits bonus has no owning army.")
            for effect in _critical_hit_effects(
                state=state,
                army=army,
                battle_round=earned_round,
                active_player_id=state.turn_order[-1],
            ):
                expected[effect.effect_id] = effect
    actual = {
        effect.effect_id: effect
        for effect in state.persisting_effects
        if (
            effect.source_rule_id == SOURCE_ID
            or effect.effect_id.startswith(_CRITICAL_HITS_EFFECT_PREFIX)
            or (
                isinstance(payload := effect.effect_payload, dict)
                and (
                    payload.get("source_id") == SOURCE_ID
                    or payload.get("rule_id") == _CRITICAL_HITS_RULE_ID
                )
            )
        )
    }
    if actual != expected:
        raise GameLifecycleError("Coterie Critical Hits bonus drifted from earned Pact points.")


def _history_positions(
    decisions: DecisionController, event_type: str, payload: object
) -> tuple[int]:
    expected = validate_json_value(payload)
    positions = tuple(
        index
        for index, event in enumerate(decisions.event_log.records)
        if event.event_type == event_type and event.payload == expected
    )
    if len(positions) != 1:
        raise GameLifecycleError("Coterie pledge history requires exactly one matching event.")
    return (positions[0],)


def _validate_settlement_boundary(
    state: GameState,
    decisions: DecisionController,
    settlement: FactionRuleState,
    round_number: int,
    settlement_index: int,
) -> None:
    expected = validate_json_value(
        RuntimeContentEventResult.applied(
            _END_ROUND, replay_payload=validate_json_value(settlement.to_payload())
        ).to_payload()
    )
    matches = [
        (index, event.payload)
        for index, event in enumerate(decisions.event_log.records)
        if event.event_type == "runtime_content_event_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("result") == expected
    ]
    if len(matches) != 1:
        raise GameLifecycleError("Coterie settlement lacks its exact runtime result.")
    ((resolution_index, payload),) = matches
    runtime_event = payload.get("runtime_event")
    window_id = f"timing-window:{state.game_id}:round-{round_number:02d}:battle-round:end"
    runtime_event_id = f"{window_id}:runtime:{settlement.player_id}"
    participant_id = (
        f"{runtime_event_id}:{_END_ROUND.subscription_id}:"
        f"pledge:{settlement.player_id}:{round_number}"
    )
    if (
        resolution_index <= settlement_index
        or payload.get("game_id") != state.game_id
        or payload.get("battle_round") != round_number
        or payload.get("player_id") != settlement.player_id
        or payload.get("trigger_kind") != TimingTriggerKind.END_BATTLE_ROUND.value
        or not isinstance(runtime_event, dict)
        or not isinstance(boundary := runtime_event.get("event_payload"), dict)
        or not isinstance(window := boundary.get("timing_window"), dict)
        or not isinstance(descriptor := window.get("descriptor"), dict)
        or window.get("game_id") != state.game_id
        or window.get("battle_round") != round_number
        or window.get("active_player_id") != state.turn_order[0]
        or window.get("window_id") != window_id
        or window.get("phase") is not None
        or descriptor.get("trigger_kind") != TimingTriggerKind.END_BATTLE_ROUND.value
        or runtime_event.get("game_id") != state.game_id
        or runtime_event.get("battle_round") != round_number
        or runtime_event.get("player_id") != settlement.player_id
        or runtime_event.get("active_player_id") != state.turn_order[0]
        or runtime_event.get("trigger_kind") != TimingTriggerKind.END_BATTLE_ROUND.value
        or runtime_event.get("phase") is not None
        or runtime_event.get("event_id") != runtime_event_id
        or payload.get("timing_participant_id") != participant_id
    ):
        raise GameLifecycleError("Coterie settlement round-end boundary drifted.")
    (opened,) = _history_positions(decisions, "timing_window_opened", boundary)
    if opened >= settlement_index or any(
        event.event_type == "timing_window_resolved" and event.payload == boundary
        for event in decisions.event_log.records[:resolution_index]
    ):
        raise GameLifecycleError("Coterie settlement occurred outside the round-end window.")


def _record_quantity(record: FactionRuleState, key: str) -> int:
    payload = record.payload
    value = payload.get(key) if isinstance(payload, dict) else None
    if type(value) is not int or value < 0:
        raise GameLifecycleError("Coterie pledge history has an invalid quantity.")
    return value


def pact_points(state: GameState, player_id: str) -> int:
    return sum(
        _record_quantity(record, "points")
        for record in state.faction_rule_states_for_player(
            player_id=player_id, state_kind=SETTLEMENT_STATE_KIND
        )
        if record.source_rule_id == SOURCE_ID
    )


def _attacking_points(state: GameState, unit_instance_id: str, model_instance_id: str) -> int:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if (
        _coterie_army(state, unit.owner_player_id) is None
        or "EMPEROR'S CHILDREN" not in unit.model_by_id(model_instance_id).faction_keywords
    ):
        return 0
    return pact_points(state, unit.owner_player_id)


def _reroll_ones(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    if (
        context.attacker_model_instance_id is None
        or _coterie_army(context.state, context.player_id) is None
        or context.timing_window != context.roll_type
    ):
        return None
    points = _attacking_points(
        context.state, context.attacking_unit_instance_id, context.attacker_model_instance_id
    )
    if points < 1:
        return None
    if context.roll_type == "attack_sequence.hit":
        key = "conditional_hit_reroll"
    elif context.roll_type == "attack_sequence.wound" and points >= 3:
        key = "conditional_wound_reroll"
    else:
        return None
    return SourceBackedRerollPermissionContext(
        permission=RerollPermission(
            source_id=SOURCE_ID,
            timing_window=context.timing_window,
            owning_player_id=context.player_id,
            eligible_roll_type=context.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        source_payload={key: {"reroll_unmodified_values": [1]}, "pact_points": points},
    )


def _melee_abilities(context: WeaponProfileModifierContext) -> WeaponProfile:
    weapon = context.weapon_profile
    if (
        weapon.range_profile.kind is not RangeProfileKind.MELEE
        or _attacking_points(
            context.state, context.attacking_unit_instance_id, context.attacker_model_instance_id
        )
        < 5
    ):
        return weapon
    for keyword, ability in (
        (WeaponKeyword.LETHAL_HITS, AbilityDescriptor.lethal_hits()),
        (WeaponKeyword.SUSTAINED_HITS, AbilityDescriptor.sustained_hits(1)),
    ):
        weapon = grant_weapon_ability(
            weapon,
            keyword=keyword,
            ability=ability,
            source_id=SOURCE_ID,
            source_instance_id=f"{SOURCE_ID}:{keyword.value}",
        )
    return weapon
