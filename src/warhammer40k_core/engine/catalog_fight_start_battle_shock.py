"""Resolve each mandatory Fight-start test once per eligible enemy rules unit."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    AbilitySourceKind,
)
from warhammer40k_core.engine.battle_shock import BattleShockTestReason, BattleShockTestRequest
from warhammer40k_core.engine.battle_shock_hooks import BattleShockModifierApplication
from warhammer40k_core.engine.battle_shock_resolution import BattleShockPassedStatePolicy
from warhammer40k_core.engine.battle_shock_test_service import (
    BattleShockTestRuntime,
    resolve_battle_shock_test,
)
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.catalog_fight_start_battle_shock_support import (
    CONSUMER_ID,
    SOURCE_KIND,
    FightStartBattleShockSpec,
    fight_start_battle_shock_spec,
)
from warhammer40k_core.engine.catalog_rule_consumption import catalog_rule_clauses_from_record
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.fight_phase_start_hooks import (
    FightPhaseStartHookBinding,
    FightPhaseStartRequestContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
from warhammer40k_core.engine.physical_engagement import (
    geometry_models_are_physically_engaged,
    physical_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    rules_unit_view_by_id,
    rules_unit_views_from_armies,
)
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext
from warhammer40k_core.geometry.volume import Model as GeometryModel

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.game_state import GameState


TARGETS_EVENT = "catalog_fight_start_battle_shock_targets"
RESOLVED_EVENT_TYPES = ("battle_shock_test_resolved",)


@dataclass(frozen=True, slots=True)
class FightStartBattleShock:
    record: AbilityCatalogRecord
    spec: FightStartBattleShockSpec
    bearer_model_id: str | None = None

    @property
    def source_id(self) -> str:
        return self.record.definition.source_id


def descriptors(index: AbilityCatalogIndex) -> tuple[FightStartBattleShock, ...]:
    return tuple(
        FightStartBattleShock(record, spec)
        for record in index.records_for(TimingTriggerKind.START_PHASE)
        if record.source_kind is AbilitySourceKind.DATASHEET
        and record.definition.handler_id == GENERIC_RULE_IR_ABILITY_HANDLER_ID
        and not record.disabled
        for clause in catalog_rule_clauses_from_record(record)
        if (spec := fight_start_battle_shock_spec(clause)) is not None
    )


def bindings(
    indexes: Mapping[str, AbilityCatalogIndex],
) -> tuple[FightPhaseStartHookBinding, ...]:
    by_player = {
        player_id: admitted
        for player_id, index in indexes.items()
        if (admitted := descriptors(index))
    }
    if not by_player:
        return ()
    return (
        FightPhaseStartHookBinding(
            hook_id=CONSUMER_ID,
            source_id=CONSUMER_ID,
            candidate_handler=partial(_candidates, indexes, by_player),
        ),
    )


def _instances(
    rule: FightStartBattleShock, player_id: str, units: tuple[RulesUnitView, ...]
) -> tuple[FightStartBattleShock, ...]:
    if not rule.spec.individual_bearer:
        return (rule,)
    definition = rule.record.definition
    bearers = sorted(
        model.model_instance_id
        for unit in units
        if unit.owner_player_id == player_id
        for component in unit.components
        if component.unit.datasheet_id == rule.record.datasheet_id
        and any(
            ability.ability_id == definition.ability_id
            and ability.source_id == definition.source_id
            for ability in component.unit.datasheet_abilities
        )
        for model in component.unit.own_models
        if model.is_alive
    )
    if len(bearers) != len(set(bearers)):
        raise GameLifecycleError("Duplicate Fight-start Battle-shock bearer.")
    return tuple(replace(rule, bearer_model_id=model_id) for model_id in bearers)


def _candidates(
    indexes: Mapping[str, AbilityCatalogIndex],
    by_player: Mapping[str, tuple[FightStartBattleShock, ...]],
    context: FightPhaseStartRequestContext,
) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    scenario = battlefield_scenario_for_state(state=state)
    units = rules_unit_views_from_armies(armies=tuple(state.army_definitions))
    window_id = phase_start_context(state).timing_window.window_id
    candidates: list[TimingRuleCandidate] = []
    for player_id, rules in sorted(by_player.items()):
        for rule in (
            instance
            for descriptor in rules
            for instance in _instances(descriptor, player_id, units)
        ):
            key = _batch_key(window_id, player_id, rule)
            recorded = _batch_event(context.decisions.event_log.records, key)
            targets = (
                _targets_for_rule(
                    rule,
                    player_id,
                    units,
                    lambda target_id: physical_geometry_models_for_rules_unit(
                        scenario=scenario, unit_instance_id=target_id
                    ),
                    state.runtime_ruleset_descriptor(),
                )
                if recorded is None
                else _target_ids(recorded)
            )
            if targets:
                candidates.append(
                    TimingRuleCandidate(
                        participant=SequencingParticipant(
                            participant_id=key,
                            player_id=player_id,
                            source_rule_id=rule.source_id,
                            requirement=SequencingRequirement.MANDATORY,
                        ),
                        activate=partial(_resolve, context, indexes, rule, player_id, key, targets),
                    )
                )
    return tuple(candidates)


def _targets_for_rule(
    rule: FightStartBattleShock,
    player_id: str,
    units: tuple[RulesUnitView, ...],
    geometry: Callable[[str], tuple[GeometryModel, ...]],
    ruleset: RulesetDescriptor,
) -> tuple[str, ...]:
    bearer_range = rule.spec.bearer_range_inches
    excluded_keywords = frozenset(rule.spec.excluded_keywords)
    sources: list[tuple[GeometryModel, ...]] = []
    for unit in units:
        if unit.owner_player_id != player_id:
            continue
        bearer_ids = {
            model.model_instance_id
            for component in unit.components
            if component.unit.datasheet_id == rule.record.datasheet_id
            for model in component.unit.own_models
            if model.is_alive
            and (not rule.spec.individual_bearer or model.model_instance_id == rule.bearer_model_id)
        }
        if not bearer_ids:
            continue
        models = geometry(unit.unit_instance_id)
        if bearer_range is not None or rule.spec.individual_bearer:
            models = tuple(model for model in models if model.model_id in bearer_ids)
        if models:
            sources.append(models)
    if not sources:
        return ()

    return tuple(
        sorted(
            unit.unit_instance_id
            for unit in units
            if unit.owner_player_id != player_id
            and (not excluded_keywords or excluded_keywords.isdisjoint(unit.keywords))
            and (target := geometry(unit.unit_instance_id))
            and _is_in_range(sources, target, unit, ruleset, bearer_range)
        )
    )


def _is_in_range(
    sources: list[tuple[GeometryModel, ...]],
    target: tuple[GeometryModel, ...],
    unit: RulesUnitView,
    ruleset: RulesetDescriptor,
    bearer_range: int | None,
) -> bool:
    if bearer_range is None:
        return any(
            geometry_models_are_physically_engaged(
                first_models=source, second_models=target, ruleset_descriptor=ruleset
            )
            for source in sources
        )
    alive_model_ids = {model.model_instance_id for model in unit.alive_models()}
    return any(
        origin.is_within_range(model, bearer_range)
        for model in target
        if model.model_id in alive_model_ids
        for source in sources
        for origin in source
    )


def _resolve(
    context: FightPhaseStartRequestContext,
    indexes: Mapping[str, AbilityCatalogIndex],
    rule: FightStartBattleShock,
    player_id: str,
    key: str,
    targets: tuple[str, ...],
) -> LifecycleStatus | None:
    state = context.state
    decisions = context.decisions
    active_player_id = state.effective_active_player_id()
    if active_player_id is None:
        raise GameLifecycleError("Fight-start Battle-shock requires an active player.")
    window_id = phase_start_context(state).timing_window.window_id
    bearer = (
        {"source_model_instance_id": rule.bearer_model_id} if rule.spec.individual_bearer else {}
    )
    evidence = {
        **bearer,
        "batch_id": key,
        "timing_window_id": window_id,
        "source_player_id": player_id,
        "source_rule_id": rule.source_id,
        "catalog_record_id": rule.record.record_id,
        "targets": list(targets),
    }
    phase_start_ids = phase_start_shock_ids(
        state,
        decisions.event_log.records,
        decisions.records,
        window_id,
        opening_before=len(decisions.event_log.records),
    )
    if _batch_event(decisions.event_log.records, key) is None:
        decisions.event_log.append(TARGETS_EVENT, validate_json_value(evidence))
    completed = set(_completed_targets(decisions.event_log.records, key))
    runtime = BattleShockTestRuntime(
        indexes, context.runtime_modifier_registry, context.battle_shock_hooks
    )
    for target_id in targets:
        if target_id in completed:
            continue
        target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
        strength = BelowHalfStrengthContext.from_rules_unit(
            rules_unit=target,
            starting_strength=state.starting_strength_record_for_unit(target_id),
            current_model_ids=tuple(model.model_instance_id for model in target.alive_models()),
        )
        request_id = _test_id(key, target_id)
        execution = resolve_battle_shock_test(
            runtime=runtime,
            state=state,
            decisions=decisions,
            request_id=request_id,
            target_unit_instance_id=target_id,
            reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
            active_player_id=active_player_id,
            phase=BattlePhase.FIGHT,
            phase_start_battle_shocked_unit_ids=phase_start_ids,
            passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
            source_kind=SOURCE_KIND,
            source_payload={
                **bearer,
                "batch_id": key,
                "target_unit_instance_id": target_id,
            },
            resolved_event_types=RESOLVED_EVENT_TYPES,
            pending_phase_body_status="fight_start_battle_shock_pending",
            additional_modifier_applications=modifier_applications(rule, request_id, strength),
        )
        if execution.resolution.pending_status is not None:
            return execution.resolution.pending_status
    return None


def phase_start_shock_ids(
    state: GameState,
    events: tuple[EventRecord, ...],
    decisions: tuple[DecisionRecord, ...],
    window_id: str,
    *,
    opening_before: int,
) -> tuple[str, ...]:
    """Recover the same shock inventory when Fight-start sequencing resumes."""
    from warhammer40k_core.engine.battle_shock_state_history import (
        battle_shock_state_authority_before_event,
    )

    # Only an earlier opening can authorize this batch. Physical reconstruction
    # must also see subsequent events to check the current model state.
    openings = tuple(
        index
        for index, event in enumerate(events[:opening_before])
        if event.event_type == "timing_window_opened"
        and isinstance(event.payload, dict)
        and isinstance(window := event.payload.get("timing_window"), dict)
        and window.get("window_id") == window_id
    )
    if len(openings) != 1:
        raise GameLifecycleError("Fight-start Battle-shock lacks its unique timing window opening.")
    return battle_shock_state_authority_before_event(
        state=state, event_records=events, decision_records=decisions, event_index=openings[0]
    ).battle_shocked_unit_ids


def modifier_applications(
    rule: FightStartBattleShock, request_id: str, strength: BelowHalfStrengthContext
) -> tuple[BattleShockModifierApplication, ...]:
    delta = rule.spec.below_half_strength_delta
    if delta == 0 or not strength.is_below_half_strength:
        return ()
    return (
        BattleShockModifierApplication(
            hook_id=CONSUMER_ID,
            source_id=rule.source_id,
            modifiers=(
                RollModifier(
                    modifier_id=f"{request_id}:below-half-strength",
                    operand=delta,
                    source_id=rule.source_id,
                ),
            ),
        ),
    )


def validate_occurrence(
    prior_events: tuple[EventRecord, ...],
    request: BattleShockTestRequest,
    base: dict[str, JsonValue],
) -> dict[str, JsonValue]:
    key = base.get("batch_id")
    target_id = request.unit_instance_id
    if (
        set(base)
        != {
            "source_kind",
            "game_id",
            "battle_round",
            "active_player_id",
            "phase",
            "batch_id",
            "target_unit_instance_id",
            *({"source_model_instance_id"} if "source_model_instance_id" in base else set()),
        }
        or type(key) is not str
        or base.get("phase") != BattlePhase.FIGHT.value
        or request.reason is not BattleShockTestReason.FORCED_BY_ARMY_RULE
        or base.get("target_unit_instance_id") != target_id
        or request.request_id != _test_id(key, target_id)
    ):
        raise GameLifecycleError("Fight-start Battle-shock occurrence drifted.")
    batch = _batch_event(prior_events, key)
    if batch is None:
        raise GameLifecycleError("Fight-start Battle-shock target lacks batch authority.")
    if "source_model_instance_id" in base or "source_model_instance_id" in batch:
        bearer = batch.get("source_model_instance_id")
        if (
            type(bearer) is not str
            or not bearer
            or base.get("source_model_instance_id") != bearer
            or not key.endswith(f":bearer:{bearer}")
        ):
            raise GameLifecycleError("Fight-start Battle-shock bearer identity drifted.")
    targets = _target_ids(batch)
    completed = _completed_targets(prior_events, key)
    if len(completed) >= len(targets) or targets[: len(completed) + 1] != (*completed, target_id):
        raise GameLifecycleError("Fight-start Battle-shock target order or count drifted.")
    return batch


def validate_loaded_rule(
    batch: dict[str, JsonValue],
    request: BattleShockTestRequest,
    historical: HistoricalBattleShockAuthorityContext,
    indexes: Mapping[str, AbilityCatalogIndex],
) -> tuple[BattleShockModifierApplication, ...]:
    player_id = batch.get("source_player_id")
    if type(player_id) is not str or player_id == request.player_id or player_id not in indexes:
        raise GameLifecycleError("Fight-start Battle-shock source army drifted.")
    matches = tuple(
        rule
        for rule in descriptors(indexes[player_id])
        if rule.source_id == batch.get("source_rule_id")
        and rule.record.record_id == batch.get("catalog_record_id")
    )
    if len(matches) != 1:
        raise GameLifecycleError("Fight-start Battle-shock lacks its loaded descriptor.")
    descriptor = matches[0]
    units = historical.all_rules_units()
    if descriptor.spec.individual_bearer != ("source_model_instance_id" in batch):
        raise GameLifecycleError("Fight-start Battle-shock bearer scope drifted.")
    instances = tuple(
        instance
        for instance in _instances(descriptor, player_id, units)
        if instance.bearer_model_id == batch.get("source_model_instance_id")
    )
    if len(instances) != 1:
        raise GameLifecycleError("Fight-start Battle-shock bearer lacks historical authority.")
    rule = instances[0]
    window_id = (
        f"timing-window:{request.game_id}:round-{request.battle_round:02d}:"
        f"turn:{historical.active_player_id}:phase:fight:start"
    )
    if (
        batch.get("timing_window_id") != window_id
        or batch.get("batch_id") != _batch_key(window_id, player_id, rule)
        or _target_ids(batch)
        != _targets_for_rule(
            rule,
            player_id,
            units,
            historical.geometry_models,
            historical.ruleset_descriptor,
        )
    ):
        raise GameLifecycleError("Fight-start Battle-shock physical eligibility drifted.")
    return modifier_applications(rule, request.request_id, request.below_half_strength_context)


def _batch_event(events: tuple[EventRecord, ...], key: str) -> dict[str, JsonValue] | None:
    matches = tuple(
        event.payload
        for event in events
        if event.event_type == TARGETS_EVENT
        and isinstance(event.payload, dict)
        and event.payload.get("batch_id") == key
    )
    if len(matches) > 1:
        raise GameLifecycleError("Fight-start Battle-shock duplicated its target batch.")
    return matches[0] if matches else None


def _completed_targets(events: tuple[EventRecord, ...], key: str) -> tuple[str, ...]:
    completed: list[str] = []
    for event in events:
        payload = event.payload
        if (
            event.event_type != "battle_shock_test_resolved"
            or not isinstance(payload, dict)
            or payload.get("batch_id") != key
        ):
            continue
        target = payload.get("target_unit_instance_id")
        if type(target) is not str:
            raise GameLifecycleError("Fight-start Battle-shock completed target drifted.")
        completed.append(target)
    return tuple(completed)


def _target_ids(batch: dict[str, JsonValue]) -> tuple[str, ...]:
    raw = batch.get("targets")
    if not isinstance(raw, list) or any(type(target) is not str for target in raw):
        raise GameLifecycleError("Fight-start Battle-shock targets must be an identity list.")
    targets = tuple(cast(list[str], raw))
    if not targets or targets != tuple(sorted(set(targets))):
        raise GameLifecycleError("Fight-start Battle-shock target order drifted.")
    return targets


def _batch_key(window_id: str, player_id: str, rule: FightStartBattleShock) -> str:
    key = f"{window_id}:{CONSUMER_ID}:{player_id}:{rule.record.record_id}"
    if not rule.spec.individual_bearer:
        return key
    if not rule.bearer_model_id:
        raise GameLifecycleError("Fight-start Battle-shock requires a bearer.")
    return f"{key}:bearer:{rule.bearer_model_id}"


def _test_id(key: str, target_id: str) -> str:
    return f"{key}:test:{target_id}"
