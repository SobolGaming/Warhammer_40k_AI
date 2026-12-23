from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import partial
from types import MappingProxyType
from typing import cast

from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    AbilitySourceKind,
)
from warhammer40k_core.engine.ability_presence import (
    AbilitySpatialRelationship,
    ability_battlefield_conditions_apply,
    ability_spatial_relationship,
    active_ability_model_ids_for_unit,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldScenario,
    geometry_model_for_placement,
)
from warhammer40k_core.engine.catalog_command_point_support import (
    CATALOG_IR_COMMAND_POINT_GAIN_CONSUMER_ID,
    CATALOG_IR_STRATAGEM_COST_MODIFIER_CONSUMER_ID,
    clause_is_supported_destroyed_unit_command_point_gain,
    clause_is_supported_phase_command_point_gain,
    clause_is_supported_stratagem_cost_modifier,
    clause_requires_source_unit_enemy_destruction,
    command_point_effect_parameters,
    destroyed_model_gain_keyword,
)
from warhammer40k_core.engine.catalog_command_point_test_evaluation import (
    resolve_phase_command_point_gain as _resolve_phase_command_point_gain,
)
from warhammer40k_core.engine.catalog_command_point_test_evaluation import (
    with_command_point_modifier_preflight,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clauses_from_record,
    catalog_rule_record_current_wargear_bearer_model_ids,
    catalog_rule_record_source_matches_unit,
)
from warhammer40k_core.engine.command_points import CommandPointGainStatus, CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import (
    DestructionSourceKind,
    ModelDestructionAttribution,
)
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_unit
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
    RuntimeEventHandler,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import (
    current_rules_unit_views_for_identity,
    rules_unit_id_for_unit_id,
    rules_unit_owner_player_id,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_event_candidates import runtime_event_candidate
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
    StratagemCostChoiceHookBinding,
    StratagemCostChoiceRequestContext,
    StratagemCostChoiceResultContext,
    source_result_payload_for_cost_choice,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import (
    StratagemCostModifierBinding,
    StratagemCostModifierContext,
    StratagemCostModifierHandler,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import (
    ModelDestroyedContext,
    UnitDestroyedContext,
    UnitDestroyedHookBinding,
    unit_destruction_completion_events_for_phase,
)
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleTrigger,
    parameter_payload,
)

CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID = "catalog-ir:stratagem-cost-choice"
CATALOG_IR_STRATAGEM_COST_CHOICE_EVENT = "catalog_ir_stratagem_cost_choice_resolved"
CATALOG_IR_COMMAND_POINT_GAIN_EVENT = "catalog_ir_command_point_gain_resolved"
CATALOG_IR_COMMAND_POINT_PHASE_GAIN_EVENT = "catalog_ir_command_point_phase_gain_resolved"
CATALOG_IR_COMMAND_POINT_LEADERSHIP_TEST_EVENT = "catalog_ir_command_point_leadership_test_resolved"


@dataclass(frozen=True, slots=True)
class _CostSource:
    owner_player_id: str
    record: AbilityCatalogRecord
    clause: RuleClause
    source_unit_instance_id: str
    source_model_instance_id: str
    modifier_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_player_id",
            _validate_identifier("Cost source owner_player_id", self.owner_player_id),
        )
        if type(self.record) is not AbilityCatalogRecord:
            raise GameLifecycleError("Cost source record must be AbilityCatalogRecord.")
        if type(self.clause) is not RuleClause:
            raise GameLifecycleError("Cost source clause must be RuleClause.")
        object.__setattr__(
            self,
            "source_unit_instance_id",
            _validate_identifier(
                "Cost source source_unit_instance_id",
                self.source_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "source_model_instance_id",
            _validate_identifier(
                "Cost source source_model_instance_id",
                self.source_model_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "modifier_id",
            _validate_identifier("Cost source modifier_id", self.modifier_id),
        )

    @property
    def opportunity_id(self) -> str:
        return self.modifier_id


@dataclass(frozen=True, slots=True)
class _PhaseGainSource:
    owner_player_id: str
    record: AbilityCatalogRecord
    clause: RuleClause
    handler_id: str
    subscription_id: str


@dataclass(frozen=True, slots=True)
class CatalogCommandPointRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        indexes = _validate_ability_indexes(self.ability_indexes_by_player_id)
        armies = _validate_armies(self.armies)
        if set(indexes) != {army.player_id for army in armies}:
            raise GameLifecycleError(
                "Catalog CP runtime ability indexes must match army player IDs."
            )
        object.__setattr__(
            self,
            "ability_indexes_by_player_id",
            indexes,
        )
        object.__setattr__(self, "armies", armies)

    def unit_destroyed_hook_bindings(self) -> tuple[UnitDestroyedHookBinding, ...]:
        has_unit = self._has_destroyed_unit_gain_records()
        has_model = any(
            self._has_roster_source(player, record)
            for player, index in self.ability_indexes_by_player_id.items()
            for record, _, _ in _model_gain_records(index)
        )
        if not has_unit and not has_model:
            return ()
        return (
            UnitDestroyedHookBinding(
                hook_id=CATALOG_IR_COMMAND_POINT_GAIN_CONSUMER_ID,
                source_id=CATALOG_IR_COMMAND_POINT_GAIN_CONSUMER_ID,
                candidate_handler=self.unit_destroyed_candidates if has_unit else None,
                model_candidate_handler=self.model_destroyed_candidates if has_model else None,
                model_candidates_after_attack_sequence=has_model,
            ),
        )

    def stratagem_cost_choice_hook_bindings(self) -> tuple[StratagemCostChoiceHookBinding, ...]:
        if not any(_cost_source_is_optional(source) for source in self._cost_sources()):
            return ()
        return (
            StratagemCostChoiceHookBinding(
                hook_id=CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID,
                source_id=CATALOG_IR_STRATAGEM_COST_MODIFIER_CONSUMER_ID,
                request_handler=self.stratagem_cost_choice_request,
                result_handler=self.apply_stratagem_cost_choice_result,
            ),
        )

    def stratagem_cost_modifier_bindings(self) -> tuple[StratagemCostModifierBinding, ...]:
        return tuple(
            StratagemCostModifierBinding(
                modifier_id=source.modifier_id,
                source_id=source.record.definition.source_id,
                handler=self._stratagem_cost_modifier_handler(source),
                non_cumulative_increase=(
                    command_point_effect_parameters(source.clause).get("stacking")
                    == "non_cumulative_cost_increase"
                ),
            )
            for source in self._cost_sources()
        )

    def event_handler_bindings(self) -> tuple[RuntimeContentEventHandlerBinding, ...]:
        return tuple(
            RuntimeContentEventHandlerBinding(
                handler_id=source.handler_id,
                handler=self._phase_gain_handler(source),
                candidate_handler=partial(self._phase_gain_candidates, source),
            )
            for source in self._phase_gain_sources()
        )

    def event_subscriptions(self) -> tuple[RuntimeContentEventSubscription, ...]:
        subscriptions: list[RuntimeContentEventSubscription] = []
        for source in self._phase_gain_sources():
            phase = parameter_payload(_required_trigger(source.clause).parameters)["phase"]
            if type(phase) is not str:
                raise GameLifecycleError("Command-point phase source phase is malformed.")
            subscriptions.append(
                RuntimeContentEventSubscription(
                    subscription_id=source.subscription_id,
                    source_rule_id=source.record.definition.source_id,
                    trigger_kind=source.record.definition.timing.trigger_kind,
                    handler_id=source.handler_id,
                    filters=MappingProxyType({"phase": phase, "player_id": source.owner_player_id}),
                )
            )
        return tuple(subscriptions)

    def unit_destroyed_candidates(
        self, context: UnitDestroyedContext
    ) -> tuple[TimingRuleCandidate, ...]:
        if type(context) is not UnitDestroyedContext:
            raise GameLifecycleError("Catalog CP unit-destroyed runtime requires context.")
        attribution = ModelDestructionAttribution.from_model_destroyed_payload(
            context.model_destroyed_payload
        )
        if attribution.destruction_provenance.destruction_source_kind is not (
            DestructionSourceKind.ATTACK
        ):
            return ()
        attacking_model_id = attribution.attacking_model_instance_id
        if attacking_model_id is None:
            raise GameLifecycleError("Attack destruction attribution requires an attacking model.")
        attacking_component_unit_id = context.state.unit_instance_id_for_model(attacking_model_id)
        army = _army_for_player(self.armies, player_id=context.destroying_player_id)
        unit = _unit_in_army(army, unit_instance_id=attacking_component_unit_id)
        index = self.ability_indexes_by_player_id.get(context.destroying_player_id)
        if index is None:
            raise GameLifecycleError("Catalog CP unit-destroyed runtime is missing ability index.")
        destroyed_view = rules_unit_view_by_id(
            state=context.state,
            unit_instance_id=context.destroyed_unit_instance_id,
        )
        destroyed_keywords = {*destroyed_view.keywords, *destroyed_view.faction_keywords}
        candidates: list[TimingRuleCandidate] = []
        for record in index.records_for(TimingTriggerKind.AFTER_UNIT_DESTROYED):
            if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
                continue
            if not _record_source_matches_runtime_unit(
                record=record,
                army=army,
                unit=unit,
                current_model_instance_ids=unit.own_model_ids(),
            ):
                continue
            if not _record_source_model_matches(
                record=record,
                army=army,
                unit=unit,
                source_model_instance_id=attacking_model_id,
            ):
                continue
            for clause in catalog_rule_clauses_from_record(record):
                if not clause_is_supported_destroyed_unit_command_point_gain(clause):
                    continue
                if not _destroyed_keywords_match(clause, destroyed_keywords=destroyed_keywords):
                    continue
                resolution_id = (
                    f"{context.model_destroyed_event_id}:{record.record_id}:{clause.clause_id}:"
                    f"{attacking_model_id}"
                )
                if _command_point_resolution_exists(
                    context.decisions.event_log.records,
                    resolution_id=resolution_id,
                ):
                    continue
                candidates.append(
                    TimingRuleCandidate(
                        participant=SequencingParticipant(
                            participant_id=resolution_id,
                            player_id=context.destroying_player_id,
                            source_rule_id=record.definition.source_id,
                            requirement=SequencingRequirement.MANDATORY,
                        ),
                        activate=partial(
                            self._gain_command_points_from_destruction,
                            context=context,
                            record=record,
                            clause=clause,
                            player_id=context.destroying_player_id,
                            evidence={
                                "source_model_instance_id": attacking_model_id,
                                "destroyed_unit_instance_id": context.destroyed_unit_instance_id,
                            },
                            resolution_id=resolution_id,
                        ),
                    )
                )
        return tuple(candidates)

    def model_destroyed_candidates(
        self, context: ModelDestroyedContext
    ) -> tuple[TimingRuleCandidate, ...]:
        from warhammer40k_core.engine.damage_allocation import model_by_id
        from warhammer40k_core.engine.primary_destruction_evidence import (
            RulesUnitObjectiveProximityWitness,
        )

        raw = _payload_object(context.event.payload, label="model destruction")
        attribution = ModelDestructionAttribution.from_model_destroyed_payload(raw)
        source = attribution.source_rules_unit_instance_id
        killer = attribution.source_model_instance_id
        if source is None:
            return ()
        player = attribution.destroying_player_id
        witness = RulesUnitObjectiveProximityWitness.from_payload(
            raw["source_rules_unit_objective_proximity_witness"]
        )
        if witness.rules_unit_instance_id != source:
            raise GameLifecycleError("Destroyed-model CP source identity drift.")
        victim = model_by_id(
            state=context.state, model_instance_id=_payload_identifier(raw, key="model_instance_id")
        )
        army = context.state.army_definition_for_player(player)
        if army is None:
            raise GameLifecycleError("Destroyed-model CP source army is missing.")
        result: list[TimingRuleCandidate] = []
        for record, clause, keyword in _model_gain_records(
            self.ability_indexes_by_player_id[player]
        ):
            if keyword not in victim.keywords:
                continue
            for component in witness.component_unit_instance_ids:
                unit = army.source_unit_by_id(component)
                if unit.datasheet_id != record.datasheet_id:
                    continue
                if not any(
                    descriptor.ability_id == record.definition.ability_id
                    and descriptor.source_id == record.definition.source_id
                    and isinstance(record.definition.replay_payload, dict)
                    and descriptor.rule_ir_payload == record.definition.replay_payload["rule_ir"]
                    for descriptor in unit.datasheet_abilities
                ):
                    raise GameLifecycleError("Destroyed-model CP bearer descriptor drift.")
                for bearer in active_ability_model_ids_for_unit(state=context.state, unit=unit):
                    identity = (
                        f"{context.event.event_id}:{record.record_id}:{clause.clause_id}:{bearer}"
                    )
                    if _command_point_resolution_exists(
                        context.decisions.event_log.records, resolution_id=identity
                    ):
                        continue
                    result.append(
                        TimingRuleCandidate(
                            participant=SequencingParticipant(
                                participant_id=identity,
                                player_id=player,
                                source_rule_id=record.definition.source_id,
                                requirement=SequencingRequirement.MANDATORY,
                            ),
                            activate=partial(
                                self._gain_command_points_from_destruction,
                                context=context,
                                record=record,
                                clause=clause,
                                player_id=player,
                                resolution_id=identity,
                                evidence={
                                    "destroyed_model_instance_id": victim.model_instance_id,
                                    "source_rules_unit_instance_id": source,
                                    "source_model_instance_id": killer,
                                    "bearer_model_instance_id": bearer,
                                },
                            ),
                        )
                    )
        return tuple(result)

    def resolve_unit_destroyed(self, context: UnitDestroyedContext) -> LifecycleStatus | None:
        from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedHookRegistry

        return UnitDestroyedHookRegistry.from_bindings(self.unit_destroyed_hook_bindings()).resolve(
            context
        )

    def stratagem_cost_choice_request(
        self,
        context: StratagemCostChoiceRequestContext,
    ) -> DecisionRequest | None:
        if type(context) is not StratagemCostChoiceRequestContext:
            raise GameLifecycleError("Catalog Stratagem cost choice requires context.")
        for source in self._cost_sources():
            if not _cost_source_is_optional(source):
                continue
            if _cost_choice_answered(
                context,
                opportunity_id=source.opportunity_id,
            ):
                continue
            if not self._cost_source_is_eligible(source=source, context=context):
                continue
            return _cost_choice_request(context=context, source=source)
        return None

    def apply_stratagem_cost_choice_result(
        self,
        context: StratagemCostChoiceResultContext,
    ) -> bool:
        if type(context) is not StratagemCostChoiceResultContext:
            raise GameLifecycleError("Catalog Stratagem cost choice result requires context.")
        request_payload = _payload_object(context.request.payload, label="cost choice request")
        if request_payload.get("hook_id") != CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID:
            return False
        result_payload = _payload_object(context.result.payload, label="cost choice result")
        opportunity_id = _payload_identifier(result_payload, key="opportunity_id")
        source = self._cost_source_by_opportunity_id(opportunity_id)
        if (
            context.result.actor_id != context.request.actor_id
            or context.result.actor_id != source.owner_player_id
        ):
            raise GameLifecycleError("Catalog Stratagem cost choice actor drift.")
        if not self._cost_source_is_eligible(source=source, context=context):
            raise GameLifecycleError("Catalog Stratagem cost opportunity is no longer eligible.")
        _validate_cost_choice_result_context(
            context=context,
            source=source,
            result_payload=result_payload,
        )
        use_ability = _payload_bool(result_payload, key="use_ability")
        context.decisions.event_log.append(
            CATALOG_IR_STRATAGEM_COST_CHOICE_EVENT,
            {
                "game_id": context.state.game_id,
                "battle_round": context.state.battle_round,
                "active_player_id": context.eligibility_context.active_player_id,
                "phase": context.eligibility_context.phase.value,
                "player_id": source.owner_player_id,
                "source_rule_id": source.record.definition.source_id,
                "source_record_id": source.record.record_id,
                "source_clause_id": source.clause.clause_id,
                "hook_id": CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID,
                "modifier_id": source.modifier_id,
                "opportunity_id": source.opportunity_id,
                "source_unit_instance_id": source.source_unit_instance_id,
                "source_model_instance_id": source.source_model_instance_id,
                "stratagem_id": context.definition.stratagem_id,
                "stratagem_player_id": context.eligibility_context.player_id,
                "target_unit_instance_id": context.target_binding.target_unit_instance_id,
                "target_unit_instance_ids": list(_cost_choice_target_unit_ids(context=context)),
                "source_decision_request_id": context.source_request.request_id,
                "source_decision_result_id": context.source_result.result_id,
                "request_id": context.request.request_id,
                "result_id": context.result.result_id,
                "selected_option_id": context.result.selected_option_id,
                "use_ability": use_ability,
            },
        )
        return True

    def _gain_command_points_from_destruction(
        self,
        *,
        context: UnitDestroyedContext | ModelDestroyedContext,
        record: AbilityCatalogRecord,
        clause: RuleClause,
        player_id: str,
        evidence: dict[str, JsonValue],
        resolution_id: str,
    ) -> None:
        amount = _command_point_gain_amount(clause)
        gain = context.state.gain_command_points(
            player_id=player_id,
            amount=amount,
            source_id=record.definition.source_id,
            source_kind=CommandPointSourceKind.OTHER,
        )
        context.decisions.event_log.append(
            "command_points_gained"
            if gain.status is CommandPointGainStatus.APPLIED
            else "command_points_gain_capped",
            gain.to_payload(),
        )
        context.decisions.event_log.append(
            CATALOG_IR_COMMAND_POINT_GAIN_EVENT,
            {
                "resolution_id": resolution_id,
                "game_id": context.state.game_id,
                "battle_round": context.state.battle_round,
                "phase": context.completed_phase.value
                if isinstance(context, UnitDestroyedContext)
                else context.phase.value,
                "player_id": player_id,
                "source_rule_id": record.definition.source_id,
                "source_record_id": record.record_id,
                "source_clause_id": clause.clause_id,
                **evidence,
                "model_destroyed_event_id": context.model_destroyed_event_id
                if isinstance(context, UnitDestroyedContext)
                else context.event.event_id,
                "command_point_result": gain.to_payload(),
            },
        )

    def _stratagem_cost_modifier_handler(
        self,
        source: _CostSource,
    ) -> StratagemCostModifierHandler:
        def handler(context: StratagemCostModifierContext) -> ModifierTerm | None:
            if type(context) is not StratagemCostModifierContext:
                raise GameLifecycleError("Catalog Stratagem cost modifier requires context.")
            if not self._cost_source_is_eligible(source=source, context=context):
                return None
            parameters = command_point_effect_parameters(source.clause)
            delta = _mapping_int(parameters, key="delta")
            if _cost_source_is_optional(source) and (
                context.source_decision_result_id is None
                or not _cost_choice_was_accepted(context=context, source=source)
            ):
                return None
            return ModifierTerm(
                ModifierOperation.ADD if delta >= 0 else ModifierOperation.SUBTRACT, abs(delta)
            )

        return handler

    def _phase_gain_candidates(
        self,
        source: _PhaseGainSource,
        context: RuntimeContentEventContext,
    ) -> tuple[TimingRuleCandidate, ...]:
        candidates: list[TimingRuleCandidate] = []
        subscription = _phase_gain_subscription(source)
        for unit, model_id in self._phase_gain_targets(source, context):
            candidate = runtime_event_candidate(
                context,
                subscription,
                occurrence_id=model_id,
                requirement=SequencingRequirement.MANDATORY,
                handler=self._phase_gain_handler(source, selected_model_id=model_id),
                source_payload={
                    "source_unit_id": unit.unit_instance_id,
                    "source_model_id": model_id,
                    "clause_id": source.clause.clause_id,
                },
            )
            if candidate is not None:
                candidates.append(
                    with_command_point_modifier_preflight(
                        candidate,
                        context=context,
                        source=source,
                        unit=unit,
                        source_model_instance_id=model_id,
                        ability_index=self.ability_indexes_by_player_id[source.owner_player_id],
                    )
                )
        return tuple(candidates)

    def _phase_gain_targets(
        self,
        source: _PhaseGainSource,
        context: RuntimeContentEventContext,
    ) -> tuple[tuple[UnitInstance, str], ...]:
        if type(context) is not RuntimeContentEventContext:
            raise GameLifecycleError("Catalog CP phase runtime requires context.")
        owner = parameter_payload(_required_trigger(source.clause).parameters).get("owner")
        if owner == "active_player":
            if context.event.active_player_id != source.owner_player_id:
                return ()
        elif owner != "either_player":
            raise GameLifecycleError("Catalog CP phase trigger owner is unsupported.")
        targets: list[tuple[UnitInstance, str]] = []
        army = _army_for_player(self.armies, player_id=source.owner_player_id)
        for unit in army.units:
            current_model_ids = active_ability_model_ids_for_unit(state=context.state, unit=unit)
            if not current_model_ids or not _record_source_matches_runtime_unit(
                record=source.record,
                army=army,
                unit=unit,
                current_model_instance_ids=current_model_ids,
            ):
                continue
            source_model_ids = _source_model_ids_for_record(
                record=source.record,
                army=army,
                unit=unit,
                current_model_instance_ids=current_model_ids,
            )
            for model_id in source_model_ids:
                if not ability_battlefield_conditions_apply(
                    state=context.state,
                    clause=source.clause,
                    source_unit_instance_id=unit.unit_instance_id,
                    source_model_instance_id=model_id,
                ):
                    continue
                if clause_requires_source_unit_enemy_destruction(source.clause) and not (
                    _source_unit_destroyed_enemy_unit_this_phase(
                        context=context,
                        armies=self.armies,
                        source=source,
                        unit=unit,
                    )
                ):
                    continue
                targets.append((unit, model_id))
        return tuple(targets)

    def _phase_gain_handler(
        self,
        source: _PhaseGainSource,
        *,
        selected_model_id: str | None = None,
    ) -> RuntimeEventHandler:
        subscription = _phase_gain_subscription(source)

        def handler(context: RuntimeContentEventContext) -> RuntimeContentEventResult:
            resolutions: list[JsonValue] = []
            for unit, model_id in self._phase_gain_targets(source, context):
                if selected_model_id is not None and model_id != selected_model_id:
                    continue
                resolutions.append(
                    _resolve_phase_command_point_gain(
                        context=context,
                        source=source,
                        unit=unit,
                        source_model_instance_id=model_id,
                        ability_index=self.ability_indexes_by_player_id[source.owner_player_id],
                    )
                )
            return RuntimeContentEventResult.applied(
                subscription,
                replay_payload=validate_json_value({"resolutions": resolutions}),
            )

        return handler

    def _cost_source_is_eligible(
        self,
        *,
        source: _CostSource,
        context: StratagemCostChoiceRequestContext
        | StratagemCostChoiceResultContext
        | StratagemCostModifierContext,
    ) -> bool:
        if context.target_binding is None:
            return False
        target_unit_id = context.target_binding.target_unit_instance_id
        target_player_id = context.target_binding.target_player_id
        if target_unit_id is None or target_player_id is None:
            return False
        stratagem_player_id = context.eligibility_context.player_id
        if target_player_id != stratagem_player_id:
            return False
        if (
            rules_unit_owner_player_id(
                state=context.state,
                unit_instance_id=target_unit_id,
            )
            != stratagem_player_id
        ):
            return False
        target_unit_ids = tuple(
            unit_id
            for unit_id in _cost_choice_target_unit_ids(context=context)
            if rules_unit_owner_player_id(
                state=context.state,
                unit_instance_id=unit_id,
            )
            == stratagem_player_id
        )
        if not target_unit_ids:
            return False
        parameters = command_point_effect_parameters(source.clause)
        stratagem_id = parameters.get("stratagem_id")
        if stratagem_id is not None:
            if type(stratagem_id) is not str:
                raise GameLifecycleError("Catalog Stratagem cost stratagem_id is malformed.")
            if context.definition.stratagem_id != stratagem_id:
                return False
        affected_player = parameters.get("affected_player")
        if affected_player == "source_player":
            if source.owner_player_id != stratagem_player_id:
                return False
        elif affected_player == "opponent":
            if source.owner_player_id == stratagem_player_id:
                return False
        else:
            raise GameLifecycleError("Catalog Stratagem cost affected_player is malformed.")
        if not _source_model_is_available(context.state, source=source):
            return False
        if not ability_battlefield_conditions_apply(
            state=context.state,
            clause=source.clause,
            source_unit_instance_id=source.source_unit_instance_id,
            source_model_instance_id=source.source_model_instance_id,
        ):
            return False
        trigger_parameters = parameter_payload(_required_trigger(source.clause).parameters)
        relationship = trigger_parameters.get("source_relationship")
        if relationship == "stratagem_targets_source_unit":
            source_rules_unit_id = rules_unit_id_for_unit_id(
                armies=self.armies,
                unit_instance_id=source.source_unit_instance_id,
            )
            if source_rules_unit_id not in target_unit_ids:
                return False
        elif relationship == "stratagem_targets_unit_within_source_model_range":
            if not any(
                _source_model_is_within_target_range(
                    state=context.state,
                    source_model_instance_id=source.source_model_instance_id,
                    source_unit_instance_id=source.source_unit_instance_id,
                    target_unit_instance_id=target_id,
                    range_inches=_cost_source_range_inches(source.clause),
                )
                for target_id in target_unit_ids
            ):
                return False
        elif relationship != "stratagem_targets_friendly_unit":
            raise GameLifecycleError("Catalog Stratagem cost source relationship is malformed.")
        return not _cost_source_frequency_is_exhausted(source=source, context=context)

    def _cost_sources(self) -> tuple[_CostSource, ...]:
        sources: list[_CostSource] = []
        for army in self.armies:
            index = self.ability_indexes_by_player_id.get(army.player_id)
            if index is None:
                raise GameLifecycleError("Catalog CP runtime is missing player ability index.")
            for record in index.all_records():
                if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
                    continue
                for clause in catalog_rule_clauses_from_record(record):
                    if not clause_is_supported_stratagem_cost_modifier(clause):
                        continue
                    for unit in army.units:
                        if not _record_source_matches_runtime_unit(
                            record=record,
                            army=army,
                            unit=unit,
                            current_model_instance_ids=unit.own_model_ids(),
                        ):
                            continue
                        model_ids = _source_model_ids_for_record(
                            record=record,
                            army=army,
                            unit=unit,
                            current_model_instance_ids=unit.own_model_ids(),
                        )
                        relationship = parameter_payload(_required_trigger(clause).parameters).get(
                            "source_relationship"
                        )
                        if relationship == "stratagem_targets_source_unit":
                            model_ids = model_ids[:1]
                        for model_id in model_ids:
                            modifier_id = (
                                f"{CATALOG_IR_STRATAGEM_COST_MODIFIER_CONSUMER_ID}:"
                                f"{army.player_id}:{record.record_id}:{model_id}"
                            )
                            sources.append(
                                _CostSource(
                                    owner_player_id=army.player_id,
                                    record=record,
                                    clause=clause,
                                    source_unit_instance_id=unit.unit_instance_id,
                                    source_model_instance_id=model_id,
                                    modifier_id=modifier_id,
                                )
                            )
        return tuple(sorted(sources, key=lambda source: source.modifier_id))

    def _phase_gain_sources(self) -> tuple[_PhaseGainSource, ...]:
        sources: list[_PhaseGainSource] = []
        for player_id, index in self.ability_indexes_by_player_id.items():
            for trigger_kind in (
                TimingTriggerKind.START_PHASE,
                TimingTriggerKind.DURING_PHASE,
                TimingTriggerKind.END_PHASE,
            ):
                for record in index.records_for(trigger_kind):
                    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
                        continue
                    for clause in catalog_rule_clauses_from_record(record):
                        if not clause_is_supported_phase_command_point_gain(clause):
                            continue
                        if _phase_gain_trigger_kind(clause) is not trigger_kind:
                            raise GameLifecycleError(
                                "Catalog CP phase gain ability timing descriptor drift."
                            )
                        if not self._has_roster_source(player_id, record):
                            continue
                        digest = hashlib.sha256(
                            f"{player_id}:{record.record_id}:{clause.clause_id}".encode()
                        ).hexdigest()[:16]
                        sources.append(
                            _PhaseGainSource(
                                owner_player_id=player_id,
                                record=record,
                                clause=clause,
                                handler_id=f"catalog-ir:cp-phase:handler:{digest}",
                                subscription_id=f"catalog-ir:cp-phase:subscription:{digest}",
                            )
                        )
        return tuple(sorted(sources, key=lambda source: source.subscription_id))

    def _has_roster_source(self, player_id: str, record: AbilityCatalogRecord) -> bool:
        army = _army_for_player(self.armies, player_id=player_id)
        # Registration must survive casualties. Live eligibility is checked at dispatch.
        return any(
            _record_source_matches_runtime_unit(
                record=record, army=army, unit=unit, current_model_instance_ids=unit.own_model_ids()
            )
            for unit in army.units
        )

    def _has_destroyed_unit_gain_records(self) -> bool:
        return any(
            record.definition.handler_id == GENERIC_RULE_IR_ABILITY_HANDLER_ID
            and any(
                clause_is_supported_destroyed_unit_command_point_gain(clause)
                for clause in catalog_rule_clauses_from_record(record)
            )
            and self._has_roster_source(player_id, record)
            for player_id, index in self.ability_indexes_by_player_id.items()
            for record in index.records_for(TimingTriggerKind.AFTER_UNIT_DESTROYED)
        )

    def _cost_source_by_opportunity_id(self, opportunity_id: str) -> _CostSource:
        requested_id = _validate_identifier("opportunity_id", opportunity_id)
        matches = tuple(
            source for source in self._cost_sources() if source.opportunity_id == requested_id
        )
        if len(matches) != 1:
            raise GameLifecycleError("Catalog Stratagem cost opportunity is unknown.")
        return matches[0]


def _model_gain_records(
    index: AbilityCatalogIndex,
) -> Iterator[tuple[AbilityCatalogRecord, RuleClause, str]]:
    for record in index.records_for(TimingTriggerKind.AFTER_MODEL_DESTROYED):
        if (
            record.source_kind is not AbilitySourceKind.DATASHEET
            or record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID
        ):
            continue
        for clause in catalog_rule_clauses_from_record(record):
            keyword = destroyed_model_gain_keyword(clause)
            if keyword is not None:
                yield record, clause, keyword


def _cost_choice_request(
    *,
    context: StratagemCostChoiceRequestContext,
    source: _CostSource,
) -> DecisionRequest:
    return DecisionRequest(
        request_id=context.state.next_decision_request_id(),
        decision_type=SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
        actor_id=source.owner_player_id,
        payload={
            "game_id": context.state.game_id,
            "battle_round": context.state.battle_round,
            "active_player_id": context.eligibility_context.active_player_id,
            "phase": context.eligibility_context.phase.value,
            "source_rule_id": source.record.definition.source_id,
            "source_record_id": source.record.record_id,
            "source_clause_id": source.clause.clause_id,
            "hook_id": CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID,
            "modifier_id": source.modifier_id,
            "opportunity_id": source.opportunity_id,
            "source_unit_instance_id": source.source_unit_instance_id,
            "source_model_instance_id": source.source_model_instance_id,
            "stratagem_id": context.definition.stratagem_id,
            "stratagem_player_id": context.eligibility_context.player_id,
            "target_unit_instance_id": context.target_binding.target_unit_instance_id,
            "target_unit_instance_ids": list(_cost_choice_target_unit_ids(context=context)),
            "source_decision_request_id": context.source_request.request_id,
            "source_decision_result_id": context.source_result.result_id,
            "source_decision_result": source_result_payload_for_cost_choice(context.source_result),
        },
        options=(
            _cost_choice_option(context=context, source=source, use_ability=True),
            _cost_choice_option(context=context, source=source, use_ability=False),
        ),
    )


def _cost_choice_option(
    *,
    context: StratagemCostChoiceRequestContext,
    source: _CostSource,
    use_ability: bool,
) -> DecisionOption:
    action = "use" if use_ability else "decline"
    return DecisionOption(
        option_id=(
            f"catalog-ir:stratagem-cost:{context.source_result.result_id}:"
            f"{source.opportunity_id}:{action}"
        ),
        label="Use CP-altering ability" if use_ability else "Decline CP-altering ability",
        payload={
            "submission_kind": "catalog_ir_stratagem_cost_choice",
            "player_id": source.owner_player_id,
            "source_rule_id": source.record.definition.source_id,
            "source_record_id": source.record.record_id,
            "source_clause_id": source.clause.clause_id,
            "hook_id": CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID,
            "modifier_id": source.modifier_id,
            "opportunity_id": source.opportunity_id,
            "source_unit_instance_id": source.source_unit_instance_id,
            "source_model_instance_id": source.source_model_instance_id,
            "target_unit_instance_id": context.target_binding.target_unit_instance_id,
            "target_unit_instance_ids": list(_cost_choice_target_unit_ids(context=context)),
            "source_decision_request_id": context.source_request.request_id,
            "source_decision_result_id": context.source_result.result_id,
            "use_ability": use_ability,
        },
    )


def _validate_cost_choice_result_context(
    *,
    context: StratagemCostChoiceResultContext,
    source: _CostSource,
    result_payload: dict[str, JsonValue],
) -> None:
    expected = {
        "player_id": source.owner_player_id,
        "source_rule_id": source.record.definition.source_id,
        "source_record_id": source.record.record_id,
        "source_clause_id": source.clause.clause_id,
        "hook_id": CATALOG_IR_STRATAGEM_COST_CHOICE_HOOK_ID,
        "modifier_id": source.modifier_id,
        "opportunity_id": source.opportunity_id,
        "source_unit_instance_id": source.source_unit_instance_id,
        "source_model_instance_id": source.source_model_instance_id,
        "target_unit_instance_id": context.target_binding.target_unit_instance_id,
        "target_unit_instance_ids": list(_cost_choice_target_unit_ids(context=context)),
        "source_decision_request_id": context.source_request.request_id,
        "source_decision_result_id": context.source_result.result_id,
    }
    for key, expected_value in expected.items():
        if result_payload.get(key) != expected_value:
            raise GameLifecycleError(f"Catalog Stratagem cost choice {key} drift.")


def _cost_choice_target_unit_ids(
    *,
    context: StratagemCostChoiceRequestContext
    | StratagemCostChoiceResultContext
    | StratagemCostModifierContext,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.stratagems_eligibility import (
        _stratagem_affected_unit_ids,
    )

    return _stratagem_affected_unit_ids(
        state=context.state,
        definition=context.definition,
        context=context.eligibility_context,
        target_binding=context.target_binding,
        effect_selection=context.effect_selection,
    )


def _cost_choice_answered(
    context: StratagemCostChoiceRequestContext,
    *,
    opportunity_id: str,
) -> bool:
    for record in context.decisions.event_log.records:
        if record.event_type != CATALOG_IR_STRATAGEM_COST_CHOICE_EVENT:
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            raise GameLifecycleError("Catalog Stratagem cost choice event must be an object.")
        if (
            payload.get("source_decision_result_id") == context.source_result.result_id
            and payload.get("opportunity_id") == opportunity_id
        ):
            return True
    return False


def _cost_choice_was_accepted(
    *,
    context: StratagemCostModifierContext,
    source: _CostSource,
) -> bool:
    if context.decisions is None or context.source_decision_result_id is None:
        return False
    for record in context.decisions.event_log.records:
        if record.event_type != CATALOG_IR_STRATAGEM_COST_CHOICE_EVENT:
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            raise GameLifecycleError("Catalog Stratagem cost choice event must be an object.")
        if (
            payload.get("source_decision_result_id") == context.source_decision_result_id
            and payload.get("opportunity_id") == source.opportunity_id
            and payload.get("use_ability") is True
        ):
            return True
    return False


def _cost_source_frequency_is_exhausted(
    *,
    source: _CostSource,
    context: StratagemCostChoiceRequestContext
    | StratagemCostChoiceResultContext
    | StratagemCostModifierContext,
) -> bool:
    scope = _cost_frequency_scope(source.clause)
    if scope is None:
        return False
    usage_scope = parameter_payload(_required_trigger(source.clause).parameters).get("usage_scope")
    modifier_prefix = (
        f"{CATALOG_IR_STRATAGEM_COST_MODIFIER_CONSUMER_ID}:"
        f"{source.owner_player_id}:{source.record.record_id}:"
    )
    for use_record in context.state.stratagem_use_records:
        if not any(
            modifier_id == source.modifier_id
            if usage_scope == "source_model"
            else modifier_id.startswith(modifier_prefix)
            for modifier_id in use_record.command_point_modifier_ids
        ):
            continue
        if scope == "battle":
            return True
        if use_record.battle_round != context.state.battle_round:
            continue
        if scope == "battle round":
            return True
        if use_record.active_player_id != context.eligibility_context.active_player_id:
            continue
        if scope == "turn":
            return True
        if scope == "phase" and use_record.phase is context.eligibility_context.phase:
            return True
    return False


def _cost_frequency_scope(clause: RuleClause) -> str | None:
    frequencies = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.FREQUENCY_LIMIT
    )
    if not frequencies:
        return None
    if len(frequencies) != 1:
        raise GameLifecycleError("Catalog Stratagem cost frequency is ambiguous.")
    scope = parameter_payload(frequencies[0].parameters).get("scope")
    if type(scope) is not str:
        raise GameLifecycleError("Catalog Stratagem cost frequency scope is malformed.")
    return scope


def _cost_source_is_optional(source: _CostSource) -> bool:
    optional = command_point_effect_parameters(source.clause).get("optional")
    if type(optional) is not bool:
        raise GameLifecycleError("Catalog Stratagem cost optional flag is malformed.")
    return optional


def _cost_source_range_inches(clause: RuleClause) -> float:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.DISTANCE_PREDICATE:
            continue
        distance = parameter_payload(condition.parameters).get("distance_inches")
        if isinstance(distance, int | float) and type(distance) is not bool:
            return float(distance)
    raise GameLifecycleError("Catalog Stratagem cost range is missing.")


def _source_model_is_available(state: object, *, source: _CostSource) -> bool:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Catalog Stratagem cost source requires GameState.")
    unit = _unit_by_id(tuple(state.army_definitions), source.source_unit_instance_id)
    model = _model_in_unit(unit, model_instance_id=source.source_model_instance_id)
    return model.model_instance_id in active_ability_model_ids_for_unit(
        state=state,
        unit=unit,
    )


def _source_model_is_within_target_range(
    *,
    state: object,
    source_model_instance_id: str,
    source_unit_instance_id: str,
    target_unit_instance_id: str,
    range_inches: float,
) -> bool:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Catalog Stratagem cost range requires GameState.")
    source_view = rules_unit_view_by_id(state=state, unit_instance_id=source_unit_instance_id)
    target_view = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_instance_id)
    relationship = ability_spatial_relationship(
        state=state,
        source=source_view,
        target=target_view,
        source_model_instance_id=source_model_instance_id,
    )
    if relationship is AbilitySpatialRelationship.OWN_ABILITY:
        return True
    if relationship is not AbilitySpatialRelationship.BATTLEFIELD:
        return False
    if state.battlefield_state is None:
        raise GameLifecycleError("Active battlefield ability requires battlefield state.")
    source_placement = state.battlefield_state.model_placement_or_none(source_model_instance_id)
    if source_placement is None:
        return False
    scenario = BattlefieldScenario(
        armies=tuple(state.army_definitions),
        battlefield_state=state.battlefield_state,
    )
    source_model = geometry_model_for_placement(
        model=scenario.model_instance_for_placement(source_placement),
        placement=source_placement,
    )
    for model in target_view.alive_models():
        target_placement = state.battlefield_state.model_placement_or_none(model.model_instance_id)
        if target_placement is None:
            continue
        target_model = geometry_model_for_placement(model=model, placement=target_placement)
        if source_model.range_to(target_model) <= range_inches:
            return True
    return False


def _source_unit_destroyed_enemy_unit_this_phase(
    *,
    context: RuntimeContentEventContext,
    armies: tuple[ArmyDefinition, ...],
    source: _PhaseGainSource,
    unit: UnitInstance,
) -> bool:
    if context.event.phase is None:
        raise GameLifecycleError("Catalog CP destruction gate requires a battle phase.")
    source_rules_unit_id = rules_unit_id_for_unit_id(
        armies=armies,
        unit_instance_id=unit.unit_instance_id,
    )
    matching_source_views = tuple(
        view
        for view in current_rules_unit_views_for_identity(
            state=context.state,
            unit_instance_id=source_rules_unit_id,
        )
        if unit.unit_instance_id in view.component_unit_instance_ids
    )
    if len(matching_source_views) != 1:
        raise GameLifecycleError(
            "Catalog CP destruction source must resolve to one current rules unit."
        )
    source_view = matching_source_views[0]
    source_component_ids = set(source_view.component_unit_instance_ids)
    for _event_id, payload in unit_destruction_completion_events_for_phase(
        state=context.state,
        event_log=context.decisions.event_log,
        completed_phase=BattlePhase(context.event.phase.value),
    ):
        attribution = ModelDestructionAttribution.from_model_destroyed_payload(payload)
        if attribution.destroying_player_id != source.owner_player_id:
            continue
        target_unit_id = _payload_identifier(payload, key="target_unit_instance_id")
        if (
            rules_unit_owner_player_id(
                state=context.state,
                unit_instance_id=target_unit_id,
            )
            == source.owner_player_id
        ):
            continue
        source_identity_id = attribution.source_rules_unit_instance_id
        if source_identity_id is None:
            continue
        attributed_views = current_rules_unit_views_for_identity(
            state=context.state,
            unit_instance_id=source_identity_id,
        )
        if any(
            view.unit_instance_id == source_view.unit_instance_id
            or bool(source_component_ids.intersection(view.component_unit_instance_ids))
            for view in attributed_views
        ):
            return True
    return False


def _phase_gain_subscription(source: _PhaseGainSource) -> RuntimeContentEventSubscription:
    return RuntimeContentEventSubscription(
        subscription_id=source.subscription_id,
        source_rule_id=source.record.definition.source_id,
        trigger_kind=source.record.definition.timing.trigger_kind,
        handler_id=source.handler_id,
        filters=MappingProxyType({}),
    )


def phase_gain_dice_gate(clause: RuleClause) -> RuleCondition | None:
    gates = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.DICE_ROLL_GATE
    )
    if len(gates) > 1:
        raise GameLifecycleError("Catalog CP phase gain has ambiguous dice gates.")
    return None if not gates else gates[0]


def _phase_gain_trigger_kind(clause: RuleClause) -> TimingTriggerKind:
    edge = parameter_payload(_required_trigger(clause).parameters).get("edge")
    if edge == "start":
        return TimingTriggerKind.START_PHASE
    if edge == "end":
        return TimingTriggerKind.END_PHASE
    if (
        edge == "during"
        and parameter_payload(_required_trigger(clause).parameters).get("phase") == "command"
    ):
        return TimingTriggerKind.DURING_PHASE
    raise GameLifecycleError("Catalog CP phase gain trigger edge is malformed.")


def _command_point_gain_amount(clause: RuleClause) -> int:
    return _mapping_positive_int(command_point_effect_parameters(clause), key="delta")


def _destroyed_keywords_match(clause: RuleClause, *, destroyed_keywords: set[str]) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.KEYWORD_GATE:
            continue
        parameters = parameter_payload(condition.parameters)
        if parameters.get("gate_subject") != "destroyed_unit":
            continue
        required = parameters.get("required_keyword_any")
        if type(required) is not tuple:
            raise GameLifecycleError("Destroyed-unit CP keyword gate is malformed.")
        return bool(set(required) & destroyed_keywords)
    raise GameLifecycleError("Destroyed-unit CP gain is missing keyword gate.")


def _record_source_model_matches(
    *,
    record: AbilityCatalogRecord,
    army: ArmyDefinition,
    unit: UnitInstance,
    source_model_instance_id: str,
) -> bool:
    if record.source_kind is AbilitySourceKind.DATASHEET:
        return source_model_instance_id in unit.own_model_ids()
    if record.source_kind is AbilitySourceKind.WARGEAR:
        return source_model_instance_id in catalog_rule_record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=unit.own_model_ids(),
        )
    if record.source_kind is AbilitySourceKind.ENHANCEMENT:
        return source_model_instance_id in _source_model_ids_for_record(
            record=record,
            army=army,
            unit=unit,
            current_model_instance_ids=unit.own_model_ids(),
        )
    return False


def _source_model_ids_for_record(
    *,
    record: AbilityCatalogRecord,
    army: ArmyDefinition,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if record.source_kind is AbilitySourceKind.DATASHEET:
        return current_model_instance_ids
    if record.source_kind is AbilitySourceKind.WARGEAR:
        return catalog_rule_record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
        )
    if record.source_kind is AbilitySourceKind.ENHANCEMENT:
        if not _enhancement_assignment_matches_unit(record=record, army=army, unit=unit):
            return ()
        if len(current_model_instance_ids) != 1:
            raise GameLifecycleError(
                "Catalog CP Enhancement bearer unit must resolve to exactly one current model."
            )
        return current_model_instance_ids
    return ()


def _record_source_matches_runtime_unit(
    *,
    record: AbilityCatalogRecord,
    army: ArmyDefinition,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> bool:
    if record.source_kind is AbilitySourceKind.ENHANCEMENT:
        return _enhancement_assignment_matches_unit(record=record, army=army, unit=unit)
    return catalog_rule_record_source_matches_unit(
        record=record,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
    )


def _enhancement_assignment_matches_unit(
    *,
    record: AbilityCatalogRecord,
    army: ArmyDefinition,
    unit: UnitInstance,
) -> bool:
    if record.source_kind is not AbilitySourceKind.ENHANCEMENT:
        return False
    enhancement_id = record.definition.ability_id
    return any(
        assignment.enhancement_id == enhancement_id
        and enhancement_bearer_unit(army, assignment=assignment).unit_instance_id
        == unit.unit_instance_id
        for assignment in army.enhancement_assignments
    )


def _command_point_resolution_exists(
    records: tuple[EventRecord, ...],
    *,
    resolution_id: str,
) -> bool:
    for record in records:
        if record.event_type != CATALOG_IR_COMMAND_POINT_GAIN_EVENT:
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            raise GameLifecycleError("Catalog CP gain event payload must be an object.")
        if payload.get("resolution_id") == resolution_id:
            return True
    return False


def _required_trigger(clause: RuleClause) -> RuleTrigger:
    if clause.trigger is None:
        raise GameLifecycleError("Catalog CP supported clause is missing its trigger.")
    return clause.trigger


def _army_for_player(armies: tuple[ArmyDefinition, ...], *, player_id: str) -> ArmyDefinition:
    requested_player = _validate_identifier("player_id", player_id)
    for army in armies:
        if army.player_id == requested_player:
            return army
    raise GameLifecycleError("Catalog CP runtime player army is unknown.")


def _unit_in_army(army: ArmyDefinition, *, unit_instance_id: str) -> UnitInstance:
    requested_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for unit in army.units:
        if unit.unit_instance_id == requested_id:
            return unit
    raise GameLifecycleError("Catalog CP runtime unit is unknown.")


def _unit_by_id(armies: tuple[ArmyDefinition, ...], unit_instance_id: str) -> UnitInstance:
    requested_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for army in armies:
        for unit in army.units:
            if unit.unit_instance_id == requested_id:
                return unit
    raise GameLifecycleError("Catalog CP runtime unit is unknown.")


def _model_in_unit(unit: UnitInstance, *, model_instance_id: str) -> ModelInstance:
    requested_id = _validate_identifier("model_instance_id", model_instance_id)
    for model in unit.own_models:
        if model.model_instance_id == requested_id:
            return model
    raise GameLifecycleError("Catalog CP runtime model is unknown.")


def _validate_ability_indexes(value: object) -> Mapping[str, AbilityCatalogIndex]:
    if not isinstance(value, Mapping):
        raise GameLifecycleError("Catalog CP runtime ability indexes must be a mapping.")
    indexes: dict[str, AbilityCatalogIndex] = {}
    for raw_player_id, raw_index in cast(Mapping[object, object], value).items():
        player_id = _validate_identifier("ability index player_id", raw_player_id)
        if type(raw_index) is not AbilityCatalogIndex:
            raise GameLifecycleError("Catalog CP runtime indexes must contain ability indexes.")
        indexes[player_id] = raw_index
    return MappingProxyType(dict(sorted(indexes.items())))


def _validate_armies(value: object) -> tuple[ArmyDefinition, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError("Catalog CP runtime armies must be a tuple.")
    armies: list[ArmyDefinition] = []
    for army in cast(tuple[object, ...], value):
        if type(army) is not ArmyDefinition:
            raise GameLifecycleError("Catalog CP runtime armies must contain ArmyDefinition.")
        armies.append(army)
    return tuple(sorted(armies, key=lambda army: army.player_id))


def _payload_object(value: JsonValue, *, label: str) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise GameLifecycleError(f"Catalog Stratagem {label} payload must be an object.")
    return value


def _payload_identifier(payload: Mapping[str, JsonValue], *, key: str) -> str:
    if key not in payload:
        raise GameLifecycleError(f"Catalog CP payload is missing {key}.")
    return _validate_identifier(key, payload[key])


def _payload_bool(payload: Mapping[str, JsonValue], *, key: str) -> bool:
    value = payload.get(key)
    if type(value) is not bool:
        raise GameLifecycleError(f"Catalog CP payload {key} must be a boolean.")
    return value


def _mapping_int(payload: Mapping[str, object], *, key: str) -> int:
    value = payload.get(key)
    if type(value) is not int:
        raise GameLifecycleError(f"Catalog CP parameter {key} must be an integer.")
    return value


def _mapping_positive_int(payload: Mapping[str, object], *, key: str) -> int:
    value = _mapping_int(payload, key=key)
    if value < 1:
        raise GameLifecycleError(f"Catalog CP parameter {key} must be positive.")
    return value


_validate_identifier = IdentifierValidator(GameLifecycleError)
