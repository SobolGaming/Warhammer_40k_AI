"""Optional Fight-start RuleIR grants with physical-bearer use limits."""

from dataclasses import dataclass

from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
    FightPhaseStartHookBinding,
    FightPhaseStartRequestContext,
    FightPhaseStartResultContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
from warhammer40k_core.engine.retained_model_presence import model_is_present_on_battlefield
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
)
from warhammer40k_core.engine.rule_frequency import optional_ability_frequency_unavailable_reason
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.rule_ir import RuleIR

DECISION_TYPE = SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE


@dataclass(frozen=True, slots=True)
class FightStartBearerGrant:
    detachment_id: str
    enhancement_id: str
    label: str
    rule: RuleIR
    resolved_event: str

    def binding(self) -> FightPhaseStartHookBinding:
        return FightPhaseStartHookBinding(
            hook_id=self.rule.source_id,
            source_id=self.rule.source_id,
            candidate_handler=self._candidates,
            result_handler=self._resolve,
        )

    def _candidates(
        self, context: FightPhaseStartRequestContext
    ) -> tuple[TimingRuleCandidate, ...]:
        state = context.state
        rule = self.rule
        (clause,) = rule.clauses
        window = phase_start_context(state).timing_window
        candidates: list[TimingRuleCandidate] = []
        for army in state.army_definitions:
            if self.detachment_id not in army.detachment_selection.detachment_ids:
                continue
            for assignment in army.enhancement_assignments:
                if assignment.enhancement_id != self.enhancement_id:
                    continue
                bearer = enhancement_bearer_model(army, assignment=assignment)
                bearer_id = bearer.model_instance_id
                if not bearer.is_alive or not model_is_present_on_battlefield(
                    state=state, model_instance_id=bearer_id
                ):
                    continue
                source_unit_id = enhancement_bearer_unit(
                    army, assignment=assignment
                ).source_unit_instance_id
                if optional_ability_frequency_unavailable_reason(
                    rule_ir=rule,
                    clause=clause,
                    event_log=context.decisions.event_log,
                    player_id=army.player_id,
                    source_unit_instance_id=source_unit_id,
                    source_model_instance_id=bearer_id,
                ):
                    continue
                participant_id = f"{self.rule.source_id}:{window.window_id}:{bearer_id}"
                if any(
                    event.event_type == self.resolved_event
                    and payload_object(event.payload).get("timing_participant_id") == participant_id
                    for event in context.decisions.event_log.records
                ):
                    continue
                target = rules_unit_view_by_id(
                    state=state, unit_instance_id=state.unit_instance_id_for_model(bearer_id)
                )
                payload: dict[str, JsonValue] = {
                    "game_id": state.game_id,
                    "battle_round": state.battle_round,
                    "phase": BattlePhase.FIGHT.value,
                    "active_player_id": state.active_player_id,
                    "player_id": army.player_id,
                    "hook_id": self.rule.source_id,
                    "timing_window_id": window.window_id,
                    "timing_participant_id": participant_id,
                    "source_unit_instance_id": source_unit_id,
                    "source_model_instance_id": bearer_id,
                    "target_unit_instance_id": target.unit_instance_id,
                }
                request = DecisionRequest(
                    request_id=f"{participant_id}:template",
                    decision_type=DECISION_TYPE,
                    actor_id=army.player_id,
                    payload=payload,
                    options=(
                        DecisionOption("decline", f"Decline {self.label}", payload),
                        DecisionOption("activate", f"Use {self.label}", payload),
                    ),
                )
                candidates.append(
                    timing_candidate_for_request(
                        template=request,
                        participant_id=participant_id,
                        source_rule_id=self.rule.source_id,
                        requirement=SequencingRequirement.OPTIONAL,
                        next_request_id=context.issue_request_id,
                        label=self.label,
                    )
                )
        return tuple(candidates)

    def _resolve(self, context: FightPhaseStartResultContext) -> bool:
        payload = payload_object(context.request.payload)
        if payload.get("hook_id") != self.rule.source_id:
            return False
        state, result = context.state, context.result
        player_id = payload_string(payload, "player_id")
        if result.actor_id != player_id or result.selected_option_id not in ("activate", "decline"):
            raise GameLifecycleError(f"{self.label} resolved with an invalid selection.")
        rule_execution: JsonValue = None
        if result.selected_option_id == "activate":
            execution = execute_rule_ir(
                rule_ir=self.rule,
                context=RuleExecutionContext(
                    game_id=state.game_id,
                    player_id=player_id,
                    battle_round=state.battle_round,
                    phase=BattlePhase.FIGHT,
                    active_player_id=state.active_player_id,
                    timing_window_id=payload_string(payload, "timing_window_id"),
                    source_unit_instance_id=payload_string(payload, "source_unit_instance_id"),
                    source_model_instance_id=payload_string(payload, "source_model_instance_id"),
                    target_unit_instance_ids=(payload_string(payload, "target_unit_instance_id"),),
                    target_player_id=player_id,
                    trigger_payload={
                        "enhancement_id": self.enhancement_id,
                        "request_id": result.request_id,
                        "result_id": result.result_id,
                    },
                    state=state,
                    event_log=context.decisions.event_log,
                ),
            )
            if execution.status is not RuleExecutionStatus.APPLIED:
                raise GameLifecycleError(f"{self.label} failed to apply.")
            rule_execution = validate_json_value(execution.to_payload())
        context.decisions.event_log.append(
            self.resolved_event,
            {
                **payload,
                "request_id": result.request_id,
                "result_id": result.result_id,
                "selection": result.selected_option_id,
                "rule_execution": rule_execution,
            },
        )
        return True
