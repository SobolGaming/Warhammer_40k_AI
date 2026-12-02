"""Blood Offering's source-bound optional unit-destruction choice."""

from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.decision_request import DecisionOption
from warhammer40k_core.engine.destroyed_unit_objective_evidence import (
    DESTRUCTION_OBJECTIVE_EVIDENCE_KEY,
    destroyed_unit_objective_evidence,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.stratagems import (
    DESTROYED_TARGET_UNIT_CONTEXT_KEY,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
    _stratagem_decision_option,
    _stratagem_unavailable_reason,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
    EFFECT_SELECTION_KIND_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    objective_marker_effect_selection,
)
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext
from warhammer40k_core.engine.unit_destruction_sequencing import unit_destruction_timing_context
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)


def blood_offering_record() -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=source.BLOOD_OFFERING_SOURCE_ID,
        definition=StratagemDefinition(
            stratagem_id=source.BLOOD_OFFERING_STRATAGEM_ID,
            name="Blood Offering",
            source_id=source.BLOOD_OFFERING_SOURCE_ID,
            command_point_cost=source.BLOOD_OFFERING_CP,
            category=StratagemCategory.EPIC_DEED,
            when_descriptor="Either player's turn, just after a friendly unit is destroyed.",
            target_descriptor="A destroyed friendly World Eaters unit in objective range.",
            effect_descriptor=(
                "Choose an objective you controlled at the preceding phase end. "
                "It remains secured until an opponent has greater OC at a phase end."
            ),
            restrictions_descriptor="Berzerker Warband Stratagem.",
            timing=StratagemTimingDescriptor(trigger_kind=TimingTriggerKind.AFTER_UNIT_DESTROYED),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id="friendly_unit",
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {
                    "rule_ir": source.blood_offering_rule_ir().to_payload(),
                    EFFECT_SELECTION_KIND_KEY: CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
                    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [DESTRUCTION_OBJECTIVE_EVIDENCE_KEY],
                    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: DESTROYED_TARGET_UNIT_CONTEXT_KEY,
                }
            ),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.BERZERKER_WARBAND_ID,
    )


def blood_offering_candidates(context: UnitDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    if state.mission_setup is None or state.battlefield_state is None:
        return ()
    player_id = context.destroyed_player_id
    army = next(army for army in state.army_definitions if army.player_id == player_id)
    if source.BERZERKER_WARBAND_ID not in army.detachment_selection.detachment_ids:
        return ()
    active = state.active_player_id
    model_id = context.model_destroyed_payload.get("model_instance_id")
    if active is None or type(model_id) is not str:
        raise GameLifecycleError("Blood Offering lacks its current turn or destroyed model.")
    if (
        source.WORLD_EATERS_FACTION_KEYWORD
        not in model_by_id(state=state, model_instance_id=model_id).faction_keywords
    ):
        return ()

    evidence = destroyed_unit_objective_evidence(
        state=state,
        event_records=context.decisions.event_log.records,
        model_destroyed_event_id=context.model_destroyed_event_id,
        destroyed_player_id=player_id,
    )
    if evidence is None or not evidence.objective_ids:
        return ()
    window_id = unit_destruction_timing_context(context).timing_window.window_id
    record = blood_offering_record()
    participant_id = f"stratagem:{window_id}:{player_id}:{record.record_id}"
    if any(
        isinstance(decision.request.payload, dict)
        and decision.request.payload.get("timing_participant_id") == participant_id
        for decision in context.decisions.records
    ):
        return ()
    stratagem_context = StratagemEligibilityContext(
        game_id=state.game_id,
        battle_round=state.battle_round,
        phase=context.completed_phase,
        active_player_id=active,
        player_id=player_id,
        trigger_kind=TimingTriggerKind.AFTER_UNIT_DESTROYED,
        timing_window_id=window_id,
        trigger_payload=validate_json_value(
            {
                DESTROYED_TARGET_UNIT_CONTEXT_KEY: [context.destroyed_unit_instance_id],
                DESTRUCTION_OBJECTIVE_EVIDENCE_KEY: evidence.to_context_payload(
                    context.model_destroyed_event_id
                ),
            }
        ),
    )
    target = StratagemTargetBinding(
        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
        target_player_id=player_id,
        target_unit_instance_id=context.destroyed_unit_instance_id,
    )
    options: list[DecisionOption] = []
    for objective_id in evidence.objective_ids:
        selection = objective_marker_effect_selection(objective_id)
        if (
            _stratagem_unavailable_reason(
                state=state,
                record=record,
                context=stratagem_context,
                target_binding=target,
                effect_selection=selection,
            )
            is None
        ):
            option = _stratagem_decision_option(
                record=record,
                context=stratagem_context,
                target_binding=target,
                effect_selection=selection,
            )
            objective_name = next(
                (
                    marker.name
                    for marker in state.mission_setup.objective_markers
                    if marker.objective_marker_id == objective_id
                ),
                objective_id,
            )
            options.append(replace(option, label=f"{record.definition.name} ({objective_name})"))
    if not options:
        return ()
    template = create_stratagem_use_decision_request(
        state=state,
        context=stratagem_context,
        options=(*options, stratagem_decline_option()),
        request_id="blood-offering:template",
        payload_extra={"timing_participant_id": participant_id},
    )
    return (
        timing_candidate_for_request(
            template=template,
            participant_id=participant_id,
            source_rule_id=record.definition.source_id,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=state.next_decision_request_id,
            label=record.definition.name,
            participant_payload=validate_json_value(
                {"catalog_record_id": record.record_id, "context": stratagem_context.to_payload()}
            ),
        ),
    )
