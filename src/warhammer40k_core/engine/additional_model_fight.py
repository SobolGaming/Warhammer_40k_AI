"""End-phase additional fights limited to one physical enhancement bearer."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from warhammer40k_core.core.ruleset_descriptor import (
    FightEligibilityKind,
    FightOrderingBandKind,
    FightPhaseStepKind,
    FightTypeKind,
)
from warhammer40k_core.engine.battlefield_state import geometry_model_for_placement
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.fight_order_records import FightActivationSelection
from warhammer40k_core.engine.fight_phase_end_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_END_OPTION_DECISION_TYPE as END_OPTION,
)
from warhammer40k_core.engine.fight_phase_end_hooks import (
    FightPhaseEndHookBinding,
    FightPhaseEndRequestContext,
    FightPhaseEndResultContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.unit_factory import ModelInstance

_SELECTED = "additional_model_fight_selected"
_DECLINED = "additional_model_fight_declined"


def engaged_enemies(state: GameState, player_id: str, bearer: ModelInstance) -> tuple[str, ...]:
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state

    board = state.battlefield_state
    if board is None:
        return ()
    scenario = battlefield_scenario_for_state(state=state)
    if not bearer.is_alive or not scenario.model_is_present_on_battlefield(
        bearer.model_instance_id
    ):
        return ()
    origin = geometry_model_for_placement(
        model=bearer, placement=board.model_placement_by_id(bearer.model_instance_id)
    )
    policy = state.runtime_ruleset_descriptor().engagement_policy
    return tuple(
        sorted(
            model.model_instance_id
            for army in state.army_definitions
            if army.player_id != player_id
            for unit in army.units
            for model in unit.own_models
            if model.is_alive
            and scenario.model_is_present_on_battlefield(model.model_instance_id)
            and origin.is_within_engagement_range(
                geometry_model_for_placement(
                    model=model, placement=board.model_placement_by_id(model.model_instance_id)
                ),
                horizontal_inches=policy.horizontal_inches,
                vertical_inches=policy.vertical_inches,
            )
        )
    )


@dataclass(frozen=True, slots=True)
class AdditionalModelFight:
    source_id: str
    detachment_id: str
    enhancement_id: str
    label: str
    minimum_enemies: int

    def binding(self) -> FightPhaseEndHookBinding:
        return FightPhaseEndHookBinding(
            hook_id=self.source_id,
            source_id=self.source_id,
            candidate_handler=self.candidates,
            result_handler=self,
        )

    def templates(self, context: FightPhaseEndRequestContext) -> tuple[DecisionRequest, ...]:
        state = context.state
        fight = state.fight_phase_state
        if (
            fight is None
            or fight.current_step is not FightPhaseStepKind.END
            or fight.phase_complete
            or fight.active_activation is not None
        ):
            return ()
        rows: list[DecisionRequest] = []
        for army in state.army_definitions:
            if self.detachment_id not in army.detachment_selection.detachment_ids:
                continue
            for assignment in army.enhancement_assignments:
                if assignment.enhancement_id != self.enhancement_id:
                    continue
                model = enhancement_bearer_model(army, assignment=assignment)
                mid = model.model_instance_id
                if any(
                    event.event_type in (_SELECTED, _DECLINED)
                    and isinstance(p := event.payload, dict)
                    and p.get("source_rule_id") == self.source_id
                    and p.get("source_model_instance_id") == mid
                    and (
                        event.event_type == _SELECTED
                        or (p.get("battle_round"), p.get("active_player_id"))
                        == (state.battle_round, state.active_player_id)
                    )
                    for event in context.decisions.event_log.records
                ):
                    continue
                enemies = engaged_enemies(state, army.player_id, model)
                if len(enemies) < self.minimum_enemies:
                    continue
                physical = enhancement_bearer_unit(army, assignment=assignment)
                uid = rules_unit_view_by_id(
                    state=state, unit_instance_id=physical.unit_instance_id
                ).unit_instance_id
                payload: dict[str, JsonValue] = {
                    "game_id": state.game_id,
                    "phase": BattlePhase.FIGHT.value,
                    "battle_round": state.battle_round,
                    "active_player_id": state.active_player_id,
                    "player_id": army.player_id,
                    "source_rule_id": self.source_id,
                    "hook_id": self.source_id,
                    "source_unit_instance_id": uid,
                    "source_model_instance_id": mid,
                    "engaged_enemy_models": list(enemies),
                }
                rows.append(
                    DecisionRequest(
                        request_id=f"{self.source_id}:{mid}",
                        decision_type=END_OPTION,
                        actor_id=army.player_id,
                        payload=payload,
                        options=(
                            DecisionOption(
                                "decline",
                                f"Decline {self.label}",
                                {**payload, "additional_fight": False},
                            ),
                            DecisionOption(
                                "fight", f"Use {self.label}", {**payload, "additional_fight": True}
                            ),
                        ),
                    )
                )
        return tuple(rows)

    def candidates(self, context: FightPhaseEndRequestContext) -> tuple[TimingRuleCandidate, ...]:
        return tuple(
            timing_candidate_for_request(
                template=r,
                participant_id=r.request_id,
                source_rule_id=self.source_id,
                requirement=SequencingRequirement.OPTIONAL,
                next_request_id=context.state.next_decision_request_id,
            )
            for r in self.templates(context)
        )

    def __call__(self, context: FightPhaseEndResultContext) -> bool:
        req = context.request
        if not isinstance(req.payload, dict) or req.payload.get("hook_id") != self.source_id:
            return False
        state = context.state
        fight = state.fight_phase_state
        if fight is None or not any(
            replace(template, request_id=req.request_id) == req
            for template in self.templates(FightPhaseEndRequestContext(state, context.decisions))
        ):
            raise GameLifecycleError("Additional fight bearer or engagement evidence drift.")
        record = context.decisions.record_for_result(context.result)
        record.result.validate_for_request(req)
        payload = {
            **req.payload,
            "request_id": req.request_id,
            "result_id": context.result.result_id,
        }
        if context.result.selected_option_id == "decline":
            context.decisions.event_log.append(_DECLINED, validate_json_value(payload))
            return True
        activation = additional_selection(record)
        # The ordinary selection list remains immutable, including its uniqueness invariant.
        state.replace_fight_phase_state(fight.with_active_activation(activation))
        context.decisions.event_log.append(
            _SELECTED,
            validate_json_value({**payload, "activation_selection": activation.to_payload()}),
        )
        return True


def additional_selection(record: DecisionRecord) -> FightActivationSelection:
    data = record.result.payload
    evidence = record.request.payload
    if (
        record.request.decision_type != END_OPTION
        or record.result.selected_option_id != "fight"
        or not isinstance(data, dict)
        or not isinstance(evidence, dict)
        or data != {**evidence, "additional_fight": True}
        or evidence.get("phase") != BattlePhase.FIGHT.value
        or evidence.get("hook_id") != evidence.get("source_rule_id")
        or data.get("additional_fight") is not True
        or type(player := data.get("player_id")) is not str
        or player != record.request.actor_id
        or type(number := data.get("battle_round")) is not int
        or type(uid := data.get("source_unit_instance_id")) is not str
        or type(mid := data.get("source_model_instance_id")) is not str
    ):
        raise GameLifecycleError("Missing additional fight source decision.")
    return FightActivationSelection(
        player_id=player,
        battle_round=number,
        unit_instance_id=uid,
        ordering_band=FightOrderingBandKind.REMAINING_COMBATS,
        fight_type=FightTypeKind.NORMAL,
        eligibility_reasons=(FightEligibilityKind.CURRENTLY_ENGAGED,),
        request_id=record.request.request_id,
        result_id=record.result.result_id,
        additional_model_instance_id=mid,
    )


def validate_additional_fights(
    state: GameState, events: tuple[EventRecord, ...], records: tuple[DecisionRecord, ...]
) -> None:
    from warhammer40k_core.engine.mutation_decision_authority import (
        validate_mutation_decision_closure,
    )

    fight = state.fight_phase_state
    active = None if fight is None else fight.active_activation
    pending: FightActivationSelection | None = None
    used: set[tuple[str, str]] = set()
    for index, event in enumerate(events):
        if event.event_type == _SELECTED:
            p = event.payload
            if (
                not isinstance(p, dict)
                or type(req := p.get("request_id")) is not str
                or type(result := p.get("result_id")) is not str
                or type(source := p.get("source_rule_id")) is not str
                or type(model := p.get("source_model_instance_id")) is not str
            ):
                raise GameLifecycleError("Malformed additional fight history.")
            record = validate_mutation_decision_closure(
                event_records=events,
                decision_records=records,
                mutation_index=index,
                request_id=req,
                result_id=result,
            )
            expected = additional_selection(record)
            if (
                pending is not None
                or p.get("game_id") != state.game_id
                or (source, model) in used
                or not isinstance(record.request.payload, dict)
                or p
                != {
                    **record.request.payload,
                    "request_id": req,
                    "result_id": result,
                    "activation_selection": expected.to_payload(),
                }
            ):
                raise GameLifecycleError("Additional fight source or frequency drift.")
            used.add((source, model))
            pending = expected
        elif event.event_type == "fight_activation_completed" and pending is not None:
            if event.payload != pending.to_payload():
                raise GameLifecycleError("Additional fight completion drift.")
            pending = None
    if pending is None and (active is None or active.additional_model_instance_id is None):
        return
    if (
        fight is None
        or fight.current_step is not FightPhaseStepKind.END
        or fight.phase_complete
        or active != pending
        or pending is None
        or pending.battle_round != state.battle_round
        or pending in fight.fight_order_state.activation_selections
    ):
        raise GameLifecycleError("Additional fight activation drift.")


def validate_additional_fight_sources(host: GameLifecycle) -> None:
    """Check closed selections against the restored registry, including late replay origins."""
    from warhammer40k_core.engine.rules_units import (
        current_rules_unit_views_for_canonical_identity,
    )

    for event in host.decision_controller.event_log.records:
        if event.event_type != _SELECTED:
            continue
        body = event.payload
        bundle = host._runtime_content_bundle
        if not isinstance(body, dict) or bundle is None:
            raise GameLifecycleError("Additional fight requires a registered source.")
        grants = [
            binding.result_handler
            for binding in bundle.fight_phase_end_hook_registry.all_bindings()
            if isinstance(binding.result_handler, AdditionalModelFight)
            and binding.hook_id == binding.source_id == binding.result_handler.source_id
            and binding.source_id == body.get("source_rule_id")
        ]
        if len(grants) != 1:
            raise GameLifecycleError("Additional fight requires a registered source.")
        (grant,) = grants
        state = host._require_state()
        player = body.get("player_id")
        uid = body.get("source_unit_instance_id")
        if not isinstance(player, str) or not isinstance(uid, str):
            raise GameLifecycleError("Additional fight origin lacks an army or unit.")
        army = state.army_definition_for_player(player)
        if army is None or grant.detachment_id not in army.detachment_selection.detachment_ids:
            raise GameLifecycleError("Additional fight detachment drift.")
        assignments = [
            a for a in army.enhancement_assignments if a.enhancement_id == grant.enhancement_id
        ]
        if len(assignments) != 1:
            raise GameLifecycleError("Additional fight enhancement assignment drift.")
        (assignment,) = assignments
        # Ownership survives casualties and attached-unit splits. Do not reconstruct
        # historical engagement from the current positions of surviving models.
        bearer = enhancement_bearer_model(army, assignment=assignment)
        component = enhancement_bearer_unit(army, assignment=assignment)
        if bearer.model_instance_id != body.get("source_model_instance_id") or not any(
            component.unit_instance_id in view.component_unit_instance_ids
            for view in current_rules_unit_views_for_canonical_identity(
                state=state, unit_instance_id=uid
            )
        ):
            raise GameLifecycleError("Additional fight enhancement bearer drift.")
