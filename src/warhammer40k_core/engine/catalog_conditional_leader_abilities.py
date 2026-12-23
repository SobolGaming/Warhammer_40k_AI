from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.abilities import (
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    ability_record_is_active_generic_rule_ir,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    CONDITIONAL_LEADER_ABILITY_DESCRIPTOR_ID,
    CONDITIONAL_LEADING_CHARGE_AFTER_MOVEMENT_ACTION_DESCRIPTOR_ID,
    CONDITIONAL_LEADING_ROLL_REROLL_DESCRIPTOR_ID,
    CONDITIONAL_LEADING_WEAPON_RANGE_DESCRIPTOR_ID,
    CONDITIONAL_NOT_LEADING_ABILITY_DESCRIPTOR_ID,
    FACTION_RESOURCE_REFUND_ROLL_DESCRIPTOR_ID,
    conditional_not_leading_source_applies,
)
from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
    conditional_leader_ability_grant_descriptor_for_clause,
    conditional_not_leading_ability_grant_descriptor_for_clause,
    faction_resource_refund_roll_descriptor_for_clause,
)
from warhammer40k_core.engine.catalog_datasheet_rule_extensions import (
    conditional_fight_move_for_clause,
    conditional_leading_charge_after_movement_action_descriptor_for_clause,
    conditional_leading_weapon_range_descriptor_for_clause,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clauses_from_record,
    catalog_rule_record_source_matches_unit,
)
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    PersistingEffect,
    generic_rule_persisting_effect,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    generic_rule_effect_payload,
    rule_ir_from_execution_payload,
)
from warhammer40k_core.engine.runtime_event_candidates import runtime_event_candidate
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.static_rule_source_identity import static_rule_source_keywords
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleIR,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import REROLL_PERMISSION_TEMPLATE_ID

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


@dataclass(frozen=True, slots=True)
class _ConditionalLeaderRuleSource:
    player_id: str
    record: AbilityCatalogRecord
    unit: UnitInstance
    clause: RuleClause
    rule_ir: RuleIR
    descriptor_id: str

    @property
    def effect_id(self) -> str:
        return (
            f"{self.rule_ir.source_id}:{self.unit.unit_instance_id}:"
            f"{self.clause.clause_id}:conditional-rule"
        )

    @property
    def event_handler_id(self) -> str:
        return f"{self.effect_id}:fight-phase-start-handler"

    @property
    def event_subscription_id(self) -> str:
        return f"{self.effect_id}:fight-phase-start-subscription"

    def event_subscription(self) -> RuntimeContentEventSubscription:
        return RuntimeContentEventSubscription(
            subscription_id=self.event_subscription_id,
            source_rule_id=self.rule_ir.source_id,
            trigger_kind=TimingTriggerKind.START_PHASE,
            handler_id=self.event_handler_id,
            filters={"phase": BattlePhaseKind.FIGHT.value, "player_id": self.player_id},
        )


@dataclass(frozen=True, slots=True)
class CatalogConditionalLeaderAbilityRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        if not isinstance(cast(object, self.ability_indexes_by_player_id), Mapping):
            raise GameLifecycleError("Conditional leader ability indexes must be a mapping.")
        if type(self.armies) is not tuple or not all(
            type(army) is ArmyDefinition for army in self.armies
        ):
            raise GameLifecycleError("Conditional leader abilities require ArmyDefinition values.")
        player_ids = {army.player_id for army in self.armies}
        if set(self.ability_indexes_by_player_id) != player_ids:
            raise GameLifecycleError("Conditional leader ability indexes must match armies.")
        if not all(
            type(index) is AbilityCatalogIndex
            for index in self.ability_indexes_by_player_id.values()
        ):
            raise GameLifecycleError("Conditional leader ability indexes are invalid.")

    def record_static_effects(self, *, state: GameState) -> tuple[PersistingEffect, ...]:
        _require_game_state(state)
        effects: list[PersistingEffect] = []
        for source in self._sources():
            if source.descriptor_id == CONDITIONAL_NOT_LEADING_ABILITY_DESCRIPTOR_ID:
                continue
            effect = _persisting_effect_for_source(state=state, source=source)
            _record_effect_once(state=state, effect=effect)
            effects.append(effect)
        return tuple(sorted(effects, key=lambda effect: effect.effect_id))

    def event_handler_bindings(self) -> tuple[RuntimeContentEventHandlerBinding, ...]:
        return tuple(
            RuntimeContentEventHandlerBinding(
                handler_id=source.event_handler_id,
                handler=self._not_leading_fight_phase_start_handler(source),
                candidate_handler=partial(self._event_candidates, source),
            )
            for source in self._not_leading_sources()
        )

    def event_subscriptions(self) -> tuple[RuntimeContentEventSubscription, ...]:
        return tuple(source.event_subscription() for source in self._not_leading_sources())

    def _not_leading_sources(self) -> tuple[_ConditionalLeaderRuleSource, ...]:
        return tuple(
            source
            for source in self._sources()
            if source.descriptor_id == CONDITIONAL_NOT_LEADING_ABILITY_DESCRIPTOR_ID
        )

    def _event_candidates(
        self,
        source: _ConditionalLeaderRuleSource,
        context: RuntimeContentEventContext,
    ) -> tuple[TimingRuleCandidate, ...]:
        if not conditional_not_leading_source_applies(
            state=context.state,
            source_unit_instance_id=source.unit.unit_instance_id,
        ):
            return ()
        candidate = runtime_event_candidate(
            context,
            source.event_subscription(),
            occurrence_id=source.unit.unit_instance_id,
            requirement=SequencingRequirement.MANDATORY,
            handler=self._not_leading_fight_phase_start_handler(source),
            source_payload={"source_unit_id": source.unit.unit_instance_id},
        )
        return () if candidate is None else (candidate,)

    def _not_leading_fight_phase_start_handler(
        self,
        source: _ConditionalLeaderRuleSource,
    ) -> Callable[[RuntimeContentEventContext], RuntimeContentEventResult]:
        def handler(context: RuntimeContentEventContext) -> RuntimeContentEventResult:
            if type(context) is not RuntimeContentEventContext:
                raise GameLifecycleError("Conditional not-leading runtime event requires context.")
            subscription = source.event_subscription()
            if not conditional_not_leading_source_applies(
                state=context.state,
                source_unit_instance_id=source.unit.unit_instance_id,
            ):
                return RuntimeContentEventResult.applied(
                    subscription,
                    replay_payload={
                        "granted": False,
                        "reason": "source_is_unavailable_or_leading",
                        "source_unit_instance_id": source.unit.unit_instance_id,
                    },
                )
            effect = _fight_phase_not_leading_effect_for_source(context=context, source=source)
            _record_effect_once(state=context.state, effect=effect)
            return RuntimeContentEventResult.applied(
                subscription,
                replay_payload={
                    "granted": True,
                    "persisting_effect": validate_json_value(effect.to_payload()),
                },
            )

        return handler

    def _sources(self) -> tuple[_ConditionalLeaderRuleSource, ...]:
        sources: list[_ConditionalLeaderRuleSource] = []
        for army in self.armies:
            index = self.ability_indexes_by_player_id[army.player_id]
            for record in index.all_records():
                if not ability_record_is_active_generic_rule_ir(record):
                    continue
                rule_ir = rule_ir_from_execution_payload(record.definition.replay_payload)
                for unit in army.units:
                    if not catalog_rule_record_source_matches_unit(
                        record=record,
                        unit=unit,
                        current_model_instance_ids=unit.own_model_ids(),
                    ):
                        continue
                    for clause in catalog_rule_clauses_from_record(record):
                        descriptor_id = _conditional_descriptor_id_for_clause(clause)
                        if descriptor_id is None:
                            continue
                        sources.append(
                            _ConditionalLeaderRuleSource(
                                player_id=army.player_id,
                                record=record,
                                unit=unit,
                                clause=clause,
                                rule_ir=rule_ir,
                                descriptor_id=descriptor_id,
                            )
                        )
        return tuple(sorted(sources, key=lambda source: source.effect_id))


def _persisting_effect_for_source(
    *,
    state: GameState,
    source: _ConditionalLeaderRuleSource,
) -> PersistingEffect:
    effect = source.clause.effects[0]
    context = RuleExecutionContext(
        game_id=state.game_id,
        player_id=source.player_id,
        battle_round=1,
        phase=None,
        active_player_id=None,
        source_unit_instance_id=source.unit.unit_instance_id,
        source_model_instance_id=_source_model_instance_id(source),
        source_keywords=static_rule_source_keywords(source.unit),
        state=state,
        record_persisting_effects=False,
    )
    payload = generic_rule_effect_payload(
        rule_ir=source.rule_ir,
        clause=source.clause,
        effect=effect,
        context=context,
        target_unit_instance_ids=(source.unit.unit_instance_id,),
        effect_index=0,
    )
    payload["descriptor_id"] = source.descriptor_id
    payload["template_id"] = source.clause.template_id
    if source.descriptor_id == CONDITIONAL_LEADER_ABILITY_DESCRIPTOR_ID:
        descriptor = conditional_leader_ability_grant_descriptor_for_clause(source.clause)
        if descriptor is None:
            raise GameLifecycleError("Conditional leader ability descriptor drifted.")
        payload["required_bodyguard_keyword"] = descriptor.required_bodyguard_keyword
    return generic_rule_persisting_effect(
        effect_id=source.effect_id,
        source_rule_id=source.rule_ir.source_id,
        owner_player_id=source.player_id,
        target_unit_instance_ids=(source.unit.unit_instance_id,),
        started_battle_round=1,
        expiration=EffectExpiration.end_of_battle(),
        effect_payload=validate_json_value(payload),
    )


def _fight_phase_not_leading_effect_for_source(
    *,
    context: RuntimeContentEventContext,
    source: _ConditionalLeaderRuleSource,
) -> PersistingEffect:
    event = context.event
    if event.phase is not BattlePhaseKind.FIGHT or event.active_player_id is None:
        raise GameLifecycleError("Conditional not-leading event requires a Fight phase owner.")
    effect = source.clause.effects[0]
    execution_context = RuleExecutionContext(
        game_id=context.state.game_id,
        player_id=source.player_id,
        battle_round=event.battle_round,
        phase=BattlePhaseKind.FIGHT,
        active_player_id=event.active_player_id,
        timing_window_id=event.event_id,
        source_unit_instance_id=source.unit.unit_instance_id,
        source_model_instance_id=_source_model_instance_id(source),
        source_keywords=tuple(sorted({*source.unit.keywords, *source.unit.faction_keywords})),
        state=context.state,
        event_log=context.decisions.event_log,
        record_persisting_effects=False,
    )
    payload = generic_rule_effect_payload(
        rule_ir=source.rule_ir,
        clause=source.clause,
        effect=effect,
        context=execution_context,
        target_unit_instance_ids=(source.unit.unit_instance_id,),
        effect_index=0,
    )
    payload["descriptor_id"] = source.descriptor_id
    payload["template_id"] = source.clause.template_id
    payload["condition_snapshot"] = {
        "event_id": event.event_id,
        "not_leading": True,
    }
    return generic_rule_persisting_effect(
        effect_id=f"{source.effect_id}:{event.event_id}:grant",
        source_rule_id=source.rule_ir.source_id,
        owner_player_id=source.player_id,
        target_unit_instance_ids=(source.unit.unit_instance_id,),
        started_battle_round=event.battle_round,
        started_phase=BattlePhaseKind.FIGHT,
        expiration=EffectExpiration.end_phase(
            battle_round=event.battle_round,
            phase=BattlePhaseKind.FIGHT,
            player_id=event.active_player_id,
        ),
        effect_payload=validate_json_value(payload),
    )


def _source_model_instance_id(source: _ConditionalLeaderRuleSource) -> str | None:
    if source.clause.target is None or source.clause.target.kind is not RuleTargetKind.THIS_MODEL:
        return None
    if len(source.unit.own_models) != 1:
        raise GameLifecycleError("Conditional model grant requires one explicit source model.")
    return source.unit.own_models[0].model_instance_id


def _record_effect_once(*, state: GameState, effect: PersistingEffect) -> None:
    for existing in state.persisting_effects:
        if existing.effect_id != effect.effect_id:
            continue
        if existing != effect:
            raise GameLifecycleError("Conditional leader rule effect conflicts with state.")
        return
    state.record_persisting_effect(effect)


def _conditional_descriptor_id_for_clause(clause: RuleClause) -> str | None:
    if conditional_leader_ability_grant_descriptor_for_clause(clause) is not None:
        return CONDITIONAL_LEADER_ABILITY_DESCRIPTOR_ID
    if conditional_not_leading_ability_grant_descriptor_for_clause(clause) is not None:
        return CONDITIONAL_NOT_LEADING_ABILITY_DESCRIPTOR_ID
    if conditional_fight_move_for_clause(clause) is not None:
        return "catalog-ir:conditional-leading-fight-move"
    if conditional_leading_reroll_roll_type(clause) is not None:
        return CONDITIONAL_LEADING_ROLL_REROLL_DESCRIPTOR_ID
    if faction_resource_refund_roll_descriptor_for_clause(clause) is not None:
        return FACTION_RESOURCE_REFUND_ROLL_DESCRIPTOR_ID
    if conditional_leading_weapon_range_descriptor_for_clause(clause) is not None:
        return CONDITIONAL_LEADING_WEAPON_RANGE_DESCRIPTOR_ID
    if conditional_leading_charge_after_movement_action_descriptor_for_clause(clause) is not None:
        return CONDITIONAL_LEADING_CHARGE_AFTER_MOVEMENT_ACTION_DESCRIPTOR_ID
    return None


def conditional_leading_reroll_roll_type(clause: RuleClause) -> str | None:
    if (
        not clause.is_supported
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.SELECTED_UNIT
        or len(clause.effects) != 1
        or not _has_leading_relationship(clause)
    ):
        return None
    effect = clause.effects[0]
    effect_parameters = parameter_payload(effect.parameters)
    # The single charge permission has no separate dice trigger. Only this
    # exact unconditional-on-the-roll shape grants the whole roll while leading.
    if clause.trigger is None:
        if (
            clause.template_id == REROLL_PERMISSION_TEMPLATE_ID
            and clause.duration is None
            and len(clause.conditions) == 1
            and not clause.target.parameters
            and effect.kind is RuleEffectKind.REROLL_PERMISSION
            and effect_parameters == {"roll_type": "charge"}
        ):
            return "charge_roll"
        return None
    if clause.trigger.kind is not RuleTriggerKind.DICE_ROLL:
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    roll_type = trigger.get("roll_type")
    if (
        trigger.get("edge") != "after"
        or trigger.get("subject") != "selected_unit"
        or type(roll_type) is not str
        or effect.kind is not RuleEffectKind.REROLL_PERMISSION
        or effect_parameters != {"roll_type": roll_type, "selection": "whole_roll"}
    ):
        return None
    return roll_type


def _has_leading_relationship(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters) == {"relationship": "this_model_leading_unit"}
        for condition in clause.conditions
    )


def _require_game_state(state: object) -> None:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Conditional leader rule runtime requires GameState.")
