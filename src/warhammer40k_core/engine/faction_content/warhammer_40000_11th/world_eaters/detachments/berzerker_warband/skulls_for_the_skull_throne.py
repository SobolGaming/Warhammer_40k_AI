"""Warband's model-destruction opportunity and additional Blessings roll."""

from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec, DiceRollState
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.lifecycle_destruction_prevalidation import (
    SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.stratagems import (
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
    StratagemUseRecord,
    _stratagem_decision_option,
    _stratagem_unavailable_reason,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import ModelDestroyedContext
from warhammer40k_core.engine.unit_destruction_sequencing import model_destruction_timing_context
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

from ... import army_rule, blessings_reroll

SOURCE_ID = source.SKULLS_FOR_THE_SKULL_THRONE_SOURCE_ID
STRATAGEM_ID = source.SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID
HANDLER_ID = f"{SOURCE_ID}:additional-blessings-roll"
TRIGGER_EVENT_ID = "model_destroyed_event_id"
DESTROYING_UNITS = "destroying_unit_instance_ids"
_REROLL_ORDER = "select_blessings_reroll_source"
_SELECTION = "select_additional_blessing"
_RESOLVED_EVENT = "world_eaters_additional_blessings_resolved"
_TEMPLATE = "additional-blessings:template"


def stratagem_record() -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=SOURCE_ID,
        definition=StratagemDefinition(
            stratagem_id=STRATAGEM_ID,
            name="Skulls for the Skull Throne!",
            source_id=SOURCE_ID,
            command_point_cost=source.SKULLS_FOR_THE_SKULL_THRONE_CP,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor=(
                "Fight phase, just after a friendly World Eaters unit destroys "
                "a Character or Monster model."
            ),
            target_descriptor="The destroying World Eaters unit.",
            effect_descriptor=(
                "Roll Blessings of Khorne and activate one additional Blessing until round end."
            ),
            restrictions_descriptor="Berzerker Warband Stratagem.",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.AFTER_MODEL_DESTROYED, phase=BattlePhase.FIGHT
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                required_faction_keywords=(source.WORLD_EATERS_FACTION_KEYWORD,),
            ),
            handler_id=HANDLER_ID,
            effect_payload={
                REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [TRIGGER_EVENT_ID, DESTROYING_UNITS],
                TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: DESTROYING_UNITS,
            },
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.BERZERKER_WARBAND_ID,
    )


def _stratagem_context(
    context: ModelDestroyedContext,
) -> tuple[StratagemEligibilityContext, StratagemTargetBinding] | None:
    if context.phase is not BattlePhase.FIGHT:
        return None
    state = context.state
    payload = payload_object(context.event.payload)
    attribution = ModelDestructionAttribution.from_model_destroyed_payload(payload)
    player_id = attribution.destroying_player_id
    unit_id = attribution.source_rules_unit_instance_id
    if unit_id is None:
        return None
    army = state.army_definition_for_player(player_id)
    if army is None or source.BERZERKER_WARBAND_ID not in army.detachment_selection.detachment_ids:
        return None
    model_id = payload_string(payload, "model_instance_id")
    if {"CHARACTER", "MONSTER"}.isdisjoint(
        model_by_id(state=state, model_instance_id=model_id).keywords
    ):
        return None
    destroyer = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if (
        destroyer.owner_player_id != player_id
        or source.WORLD_EATERS_FACTION_KEYWORD not in destroyer.faction_keywords
    ):
        return None
    active = state.active_player_id
    if active is None:
        raise GameLifecycleError("Skulls requires its source Fight turn.")
    return (
        StratagemEligibilityContext(
            game_id=state.game_id,
            battle_round=state.battle_round,
            phase=context.phase,
            active_player_id=active,
            player_id=player_id,
            trigger_kind=TimingTriggerKind.AFTER_MODEL_DESTROYED,
            timing_window_id=model_destruction_timing_context(context).timing_window.window_id,
            trigger_payload={
                TRIGGER_EVENT_ID: context.event.event_id,
                "destroyed_model_instance_id": model_id,
                DESTROYING_UNITS: [unit_id],
            },
        ),
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id=player_id,
            target_unit_instance_id=unit_id,
        ),
    )


def candidates(context: ModelDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
    source_context = _stratagem_context(context)
    if source_context is None:
        return ()
    eligibility, target = source_context
    state = context.state
    decisions = context.decisions
    record = stratagem_record()
    participant_id = (
        f"stratagem:{eligibility.timing_window_id}:{eligibility.player_id}:{record.record_id}"
    )
    used = _use_for_window(context, eligibility)
    if used is not None:
        if not used.effects_resolved or _finished(context, use_id=used.use_id):
            return ()
        template = _continuation(context, use=used)
    else:
        if any(
            isinstance(decision.request.payload, dict)
            and decision.request.payload.get("timing_participant_id") == participant_id
            for decision in decisions.records
        ):
            return ()
        if (
            _stratagem_unavailable_reason(
                state=state, record=record, context=eligibility, target_binding=target
            )
            is not None
        ):
            return ()
        template = create_stratagem_use_decision_request(
            state=state,
            context=eligibility,
            options=(
                _stratagem_decision_option(
                    record=record, context=eligibility, target_binding=target
                ),
                stratagem_decline_option(),
            ),
            request_id=_TEMPLATE,
            payload_extra={"timing_participant_id": participant_id},
        )
    return (
        timing_candidate_for_request(
            template=template,
            participant_id=participant_id,
            source_rule_id=SOURCE_ID,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=state.next_decision_request_id,
            label=record.definition.name,
            participant_payload=validate_json_value(
                {"catalog_record_id": record.record_id, "context": eligibility.to_payload()}
            ),
        ),
    )


def _use_for_window(
    context: ModelDestroyedContext, eligibility: StratagemEligibilityContext
) -> StratagemUseRecord | None:
    return next(
        (
            use
            for use in context.state.stratagem_use_records_for_player(eligibility.player_id)
            if use.stratagem_id == STRATAGEM_ID
            and use.timing_window_id == eligibility.timing_window_id
        ),
        None,
    )


def start_roll(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    state = context.state
    decisions = context.decisions
    use = context.use_record
    bloodshed = army_rule.bloodshed_points_available(
        state, event_log=decisions.event_log, player_id=use.player_id
    )
    roll = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=army_rule.BLESSINGS_DICE_COUNT + bloodshed, sides=6),
            reason=f"Additional Blessings of Khorne roll ({use.use_id})",
            roll_type=blessings_reroll.BLESSINGS_ROLL_TYPE,
            actor_id=use.player_id,
        )
    )
    data: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "player_id": use.player_id,
        "battle_round": state.battle_round,
        "source_rule_id": SOURCE_ID,
        "use_id": use.use_id,
        "roll_id": roll.original_result.roll_id,
        "bloodshed_points_spent": bloodshed,
        TRIGGER_EVENT_ID: payload_string(
            payload_object(context.eligibility_context.trigger_payload), TRIGGER_EVENT_ID
        ),
    }
    decisions.event_log.append(army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT, data)
    source_event = next(
        event for event in decisions.event_log.records if event.event_id == data[TRIGGER_EVENT_ID]
    )
    _queue_continuation(
        ModelDestroyedContext(
            state=state, decisions=decisions, phase=use.phase, event=source_event
        ),
        use=use,
    )
    return StratagemHandlerExecutionResult.applied(handler_id=HANDLER_ID, replay_payload=data)


def _roll(
    context: ModelDestroyedContext, *, use: StratagemUseRecord
) -> tuple[dict[str, JsonValue], DiceRollState, int]:
    roll_events = tuple(
        payload_object(event.payload)
        for event in context.decisions.event_log.records
        if event.event_type == army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT
        and payload_object(event.payload).get("use_id") == use.use_id
    )
    if len(roll_events) != 1:
        raise GameLifecycleError(
            "Additional Blessings require a unique roll for the Stratagem use."
        )
    (data,) = roll_events
    roll = latest_roll_state(decisions=context.decisions, roll_id=payload_string(data, "roll_id"))
    bloodshed = data.get("bloodshed_points_spent")
    if (
        data.get("game_id") != context.state.game_id
        or data.get(TRIGGER_EVENT_ID) != context.event.event_id
        or data.get("source_rule_id") != SOURCE_ID
        or data.get("battle_round") != context.state.battle_round
        or data.get("player_id") != use.player_id
        or type(bloodshed) is not int
        or bloodshed < 0
        or roll.original_result.spec.actor_id != use.player_id
        or roll.original_result.spec.roll_type != blessings_reroll.BLESSINGS_ROLL_TYPE
        or roll.original_result.spec.reason != f"Additional Blessings of Khorne roll ({use.use_id})"
        or len(roll.current_values) != army_rule.BLESSINGS_DICE_COUNT + bloodshed
    ):
        raise GameLifecycleError(
            "Additional Blessings roll does not match its destruction and use."
        )
    return data, roll, bloodshed


def _finished(context: ModelDestroyedContext, *, use_id: str) -> bool:
    return any(
        event.event_type == _RESOLVED_EVENT
        and payload_object(event.payload).get("use_id") == use_id
        for event in context.decisions.event_log.records
    )


def _continuation(context: ModelDestroyedContext, *, use: StratagemUseRecord) -> DecisionRequest:
    data, roll, bloodshed = _roll(context, use=use)
    binding: dict[str, JsonValue] = {"use_id": use.use_id, TRIGGER_EVENT_ID: context.event.event_id}
    sources = blessings_reroll.reroll_sources(context.state, player_id=use.player_id)
    reroll_requests = {
        item.source_rule_id: template
        for item in sources
        if (
            template := blessings_reroll.component_request(
                decisions=context.decisions,
                roll_state=roll,
                hook_id=SOURCE_ID,
                reroll_source=item,
                decision_type=SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
                request_id=_TEMPLATE,
                binding=binding,
            )
        )
        is not None
    }
    if len(reroll_requests) == 1:
        return next(iter(reroll_requests.values()))
    if reroll_requests:
        chosen = next(
            (
                payload_string(result, "reroll_source_id")
                for decision in reversed(context.decisions.records)
                if isinstance(result := decision.result.payload, dict)
                and result.get("use_id") == use.use_id
                and result.get("submission_kind") == _REROLL_ORDER
            ),
            None,
        )
        if chosen is not None:
            return reroll_requests[chosen]
        order_data: dict[str, JsonValue] = {**data, "submission_kind": _REROLL_ORDER}
        return _request(
            use,
            order_data,
            tuple(
                DecisionOption(
                    option_id=item.source_rule_id,
                    label=item.label,
                    payload={**order_data, "reroll_source_id": item.source_rule_id},
                )
                for item in sources
                if item.source_rule_id in reroll_requests
            ),
        )
    options = army_rule.blessings_selection_options(
        player_id=use.player_id,
        battle_round=context.state.battle_round,
        dice_values=tuple(roll.current_values),
        bloodshed_points=bloodshed,
        excluded=army_rule.active_blessings_for_player(context.state, player_id=use.player_id),
        maximum_blessings=1,
    )
    request_data: dict[str, JsonValue] = {
        **data,
        "submission_kind": _SELECTION,
        "roll_state": validate_json_value(roll.to_payload()),
    }
    return _request(
        use,
        request_data,
        tuple(
            replace(
                option,
                payload={**payload_object(option.payload), **request_data},
            )
            for option in options
        ),
    )


def _queue_continuation(context: ModelDestroyedContext, *, use: StratagemUseRecord) -> None:
    template = _continuation(context, use=use)
    context.decisions.request_decision(
        replace(template, request_id=context.state.next_decision_request_id())
    )


def _request(
    use: StratagemUseRecord, data: dict[str, JsonValue], options: tuple[DecisionOption, ...]
) -> DecisionRequest:
    return DecisionRequest(
        request_id=_TEMPLATE,
        decision_type=SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
        actor_id=use.player_id,
        payload=data,
        options=options,
    )


def apply_result(context: ModelDestroyedContext, decision: DecisionRecord) -> None:
    source_context = _stratagem_context(context)
    if source_context is None or (use := _use_for_window(context, source_context[0])) is None:
        raise GameLifecycleError("Additional Blessings choice lost its Stratagem use.")
    data, roll, _ = _roll(context, use=use)
    payload = payload_object(decision.result.payload)
    kind = payload["submission_kind"]
    if kind == blessings_reroll.SUBMISSION_KIND:
        if use.timing_window_id is None:
            raise GameLifecycleError("Additional Blessings reroll requires its destruction window.")
        blessings_reroll.apply_component_result(
            state=context.state,
            decisions=context.decisions,
            request=decision.request,
            result=decision.result,
            timing_window=use.timing_window_id,
        )
        _queue_continuation(context, use=use)
        return
    if kind == _REROLL_ORDER:
        _queue_continuation(context, use=use)
        return
    if kind != _SELECTION:
        raise GameLifecycleError("Additional Blessings choice has an unknown kind.")
    effect = None
    if payload["selected_blessing_ids"]:
        effect = army_rule.record_additional_blessing(
            context.state,
            player_id=use.player_id,
            source_id=SOURCE_ID,
            effect_id=f"{use.use_id}:additional-blessing",
            roll_id=roll.original_result.roll_id,
            result_id=decision.result.result_id,
            selection=decision.result.payload,
        )
    context.decisions.event_log.append(
        _RESOLVED_EVENT,
        {
            **data,
            "request_id": decision.request.request_id,
            "result_id": decision.result.result_id,
            "persisting_effect": None
            if effect is None
            else validate_json_value(effect.to_payload()),
        },
    )
