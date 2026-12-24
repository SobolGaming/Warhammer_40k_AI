"""Mandatory tests before an enemy unit may select a protected model for attacks."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_batch import (
    BattleShockBatchCompletionContext,
    BattleShockBatchSourceContext,
)
from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookBinding
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_unit_effects import rules_unit_effect_applications
from warhammer40k_core.engine.target_restriction_hooks import (
    ShootingTargetRestrictionContext,
    ShootingTargetRestrictionHookBinding,
    TargetRestriction,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_batch import BattleShockBatch
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState

_KIND = "failed_attack_target_test"
RESOLVED = "attack_target_test_resolved"


def protected_targets(
    state: GameState, attacker: str, source: str | None = None
) -> tuple[str, ...]:
    if not state.persisting_effects:
        return ()
    ids: list[str] = []
    for application in rules_unit_effect_applications(state, attacker):
        effect = application.effect
        data = effect.effect_payload
        if (
            not isinstance(data, dict)
            or data.get("effect_kind") != _KIND
            or (source is not None and source != effect.source_rule_id)
        ):
            continue
        target = data.get("protected_unit_instance_id")
        if not isinstance(target, str) or not target:
            raise GameLifecycleError("Target prohibition lacks protected unit identity.")
        ids.append(target)
    return tuple(ids)


@dataclass(frozen=True, slots=True)
class AttackTargetTest:
    """A source carried by a single-model unit, tested once per declaration."""

    sheet: str
    profile: str
    source: str
    descriptor: Callable[[], DatasheetAbilityDescriptor]

    @property
    def hook(self) -> str:
        return self.source + ":attack-target"

    def binding(self) -> BattleShockHookBinding:
        return BattleShockHookBinding(
            hook_id=self.hook,
            source_id=self.source,
            batch_source_validator=self,
            batch_completion_handler=self.complete,
        )

    def restriction(self) -> ShootingTargetRestrictionHookBinding:
        return ShootingTargetRestrictionHookBinding(self.hook, self.source, self.restrict)

    def restrict(self, context: ShootingTargetRestrictionContext) -> TargetRestriction | None:
        if context.target_unit_instance_id not in protected_targets(
            context.state, context.attacking_unit_instance_id, self.source
        ):
            return None
        return TargetRestriction(
            self.hook,
            self.source,
            "failed_attack_target_test",
            "The attacking unit failed its target Battle-shock test.",
            {"protected_unit_instance_id": context.target_unit_instance_id},
        )

    def bearer(
        self,
        state: GameState,
        targets: tuple[str, ...],
        actor: str,
        historical: HistoricalBattleShockAuthorityContext | None = None,
    ) -> tuple[str, str, str] | None:
        for army in state.army_definitions:
            if army.player_id == actor:
                continue
            for unit in army.units:
                if unit.unit_instance_id not in targets or unit.datasheet_id != self.sheet:
                    continue
                ability = self.descriptor()
                if (
                    ability.source_id != self.source
                    or tuple(
                        a for a in unit.datasheet_abilities if a.ability_id == ability.ability_id
                    )
                    != (ability,)
                    or len(unit.own_models) != 1
                ):
                    raise GameLifecycleError(
                        "Attack target test descriptor or physical bearer drifted."
                    )
                (model,) = unit.own_models
                if model.model_profile_id != self.profile:
                    raise GameLifecycleError("Attack target test profile drifted.")
                active = (
                    active_ability_model_ids_for_unit(state=state, unit=unit)
                    if historical is None
                    else historical.component_active_ability_model_ids(unit.unit_instance_id)
                )
                if model.model_instance_id in active:
                    return unit.unit_instance_id, model.model_instance_id, army.player_id
        return None

    def __call__(self, context: BattleShockBatchSourceContext) -> None:
        from warhammer40k_core.engine.attack_target_commitment import selection

        batch = context.batch
        record = _intent(context.decision_records, batch.occurrence_id)
        validate_mutation_decision_closure(
            event_records=context.event_records,
            decision_records=context.decision_records,
            mutation_index=context.activation_event_index,
            request_id=record.request.request_id,
            result_id=record.result.result_id,
        )
        attacker, targets = selection(record)
        history = context.historical
        from warhammer40k_core.engine.attack_target_commitment import validate_replacement_origin
        from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

        validate_replacement_origin(record, context.event_records[: context.activation_event_index])
        actor_unit = (
            rules_unit_view_by_id(state=context.state, unit_instance_id=attacker)
            if history is None
            else history.rules_unit(attacker)
        )
        if actor_unit.owner_player_id != intent_actor(record):
            raise GameLifecycleError("Target test attacker does not belong to declarer.")
        shocked = (
            tuple(sorted(context.state.battle_shocked_unit_ids))
            if history is None
            else history.battle_shocked_unit_ids
        )
        bearer = self.bearer(context.state, targets, intent_actor(record), history)
        if (
            bearer is None
            or batch.hook_id != self.hook
            or batch.source_id != self.source
            or batch.player_id != bearer[2]
            or batch.reason is not BattleShockTestReason.FORCED_BY_ARMY_RULE
            or batch.target_unit_ids != (attacker,)
            or batch.phase_start_shocked_ids != shocked
            or batch.below_half_strength_penalty != 0
        ):
            raise GameLifecycleError("Attack target Battle-shock authorization drifted.")

    def complete(self, context: BattleShockBatchCompletionContext) -> LifecycleStatus | None:
        evidence, effect = self.receipt(
            context.state,
            context.decisions.records,
            context.decisions.event_log.records,
            context.batch,
            context.batch_event_id,
        )
        if effect is not None:
            context.state.record_persisting_effect(effect)
        context.decisions.event_log.append(RESOLVED, evidence)
        return None

    def receipt(
        self,
        state: GameState,
        records: tuple[DecisionRecord, ...],
        events: tuple[EventRecord, ...],
        batch: BattleShockBatch,
        batch_event_id: str,
    ) -> tuple[dict[str, JsonValue], PersistingEffect | None]:
        # The batch validator checks the source's ability presence at activation.
        # A model destroyed by later attacks still owns that historical identity.
        from warhammer40k_core.engine.attack_target_commitment import selection

        record = _intent(records, batch.occurrence_id)
        attacker, targets = selection(record)
        matches = tuple(
            (unit.unit_instance_id, m.model_instance_id)
            for army in state.army_definitions
            if army.player_id == batch.player_id
            for unit in army.units
            if unit.unit_instance_id in targets and unit.datasheet_id == self.sheet
            for m in unit.own_models
            if m.model_profile_id == self.profile
        )
        if (
            len(matches) != 1
            or batch.target_unit_ids != (attacker,)
            or intent_actor(record) == batch.player_id
        ):
            raise GameLifecycleError("Attack target test lost its source or attacker.")
        (bearer,) = matches
        resolutions = tuple(
            e
            for e in events
            if e.event_type == "battle_shock_test_resolved"
            and isinstance(e.payload, dict)
            and e.payload.get("batch_event_id") == batch_event_id
        )
        if len(resolutions) != 1 or not isinstance(resolutions[0].payload, dict):
            raise GameLifecycleError("Attack target test requires one result.")
        result = resolutions[0].payload.get("battle_shock_result")
        if not isinstance(result, dict) or type(result.get("passed")) is not bool:
            raise GameLifecycleError("Attack target test lacks its outcome.")
        evidence: dict[str, JsonValue] = {
            "batch_event_id": batch_event_id,
            "test_resolved_event_id": resolutions[0].event_id,
            "source_id": self.source,
            "request_id": record.request.request_id,
            "result_id": record.result.result_id,
            "attacker_unit_instance_id": attacker,
            "protected_unit_instance_id": bearer[0],
            "protected_model_instance_id": bearer[1],
            "passed": result["passed"],
        }
        effect = None
        if not result["passed"]:
            effect = PersistingEffect(
                effect_id=self.hook + ":" + batch.occurrence_id,
                source_rule_id=self.source,
                owner_player_id=batch.player_id,
                target_unit_instance_ids=(attacker,),
                started_battle_round=batch.battle_round,
                started_phase=batch.phase,
                expiration=EffectExpiration.end_phase(
                    battle_round=batch.battle_round,
                    phase=batch.phase,
                    player_id=batch.active_player_id,
                ),
                effect_payload={**evidence, "effect_kind": _KIND},
            )
            evidence["persisting_effect"] = validate_json_value(effect.to_payload())
        return evidence, effect


def _intent(records: tuple[DecisionRecord, ...], occurrence: str) -> DecisionRecord:
    choices = tuple(r for r in records if r.request.request_id == occurrence)
    if len(choices) != 1:
        raise GameLifecycleError("Attack target test lacks a unique prior decision.")
    return choices[0]


def intent_actor(record: DecisionRecord) -> str:
    actor = record.request.actor_id
    if actor is None or actor != record.result.actor_id:
        raise GameLifecycleError("Attack intent actor drifted.")
    return actor


def uncommitted_intents(events: tuple[EventRecord, ...]) -> set[str]:
    """Batch activation and completion are authenticated by validate_target_history."""
    from warhammer40k_core.engine.battle_shock_batch import BattleShockBatch

    requests: set[str] = set()
    for event in events:
        if event.event_type == "battle_shock_batch_started":
            batch = BattleShockBatch.from_event(event)
            if batch.hook_id == batch.source_id + ":attack-target":
                requests.add(batch.occurrence_id)
        elif (
            event.event_type == RESOLVED
            and isinstance(event.payload, dict)
            and event.payload.get("passed") is True
        ):
            request_id = event.payload.get("request_id")
            if isinstance(request_id, str):
                requests.discard(request_id)
    return requests


def validate_target_history(
    state: GameState,
    records: tuple[DecisionRecord, ...],
    events: tuple[EventRecord, ...],
    bindings: tuple[BattleShockHookBinding, ...],
) -> None:
    from warhammer40k_core.engine.battle_shock_batch import BattleShockBatch
    from warhammer40k_core.engine.event_log import canonical_json

    providers = {
        (p.hook, p.source): p
        for b in bindings
        if isinstance(p := b.batch_source_validator, AttackTargetTest)
    }
    expected: dict[str, PersistingEffect] = {}
    receipts: set[str] = set()
    continuations: set[str] = set()
    starts: dict[str, BattleShockBatch] = {}
    attempted: set[str] = set()
    committed: dict[str, list[int]] = {}
    for index, row in enumerate(events):
        if row.event_type not in (
            "melee_declaration_accepted",
            "shooting_declaration_accepted",
            "out_of_phase_shooting_declaration_accepted",
            "target_replacement_resolved",
        ) or not isinstance(row.payload, dict):
            continue
        key = (
            "source_decision_request_id"
            if row.event_type == "target_replacement_resolved"
            else "request_id"
        )
        identifier = row.payload.get(key)
        if isinstance(identifier, str):
            committed.setdefault(identifier, []).append(index)
    for i, event in enumerate(events):
        data = event.payload
        if event.event_type == "battle_shock_batch_started":
            batch = BattleShockBatch.from_event(event)
            if batch.hook_id == batch.source_id + ":attack-target":
                if (batch.hook_id, batch.source_id) not in providers:
                    raise GameLifecycleError("Attack intent is not bound to a loaded source.")
                record = _intent(records, batch.occurrence_id)
                if (
                    batch.occurrence_id in attempted
                    or i == 0
                    or events[i - 1].event_type != "decision_recorded"
                    or canonical_json(events[i - 1].payload) != record.history_token()
                ):
                    raise GameLifecycleError("Attack target test lacks its immediate declaration.")
                attempted.add(batch.occurrence_id)
                starts[event.event_id] = batch
        elif event.event_type == "battle_shock_batch_completed" and isinstance(data, dict):
            source_event = data.get("batch_event_id")
            if not isinstance(source_event, str) or source_event not in starts:
                continue
            batch = starts.pop(source_event)
            rule = providers[batch.hook_id, batch.source_id]
            evidence, effect = rule.receipt(state, records, events[:i], batch, source_event)
            if i == 0 or i + 1 >= len(events):
                raise GameLifecycleError("Attack target test continuation is incomplete.")
            witness, continued = events[i - 1], events[i + 1]
            link = {"request_id": batch.occurrence_id, "resolution_event_id": witness.event_id}
            if (
                witness.event_type != RESOLVED
                or canonical_json(witness.payload) != canonical_json(evidence)
                or continued.event_type != "attack_target_test_continued"
                or continued.payload != link
            ):
                raise GameLifecycleError("Attack target test resolution drifted.")
            accepted = committed.get(batch.occurrence_id, [])
            if (effect is None and (len(accepted) != 1 or accepted[0] <= i + 1)) or (
                effect is not None and accepted
            ):
                raise GameLifecycleError("Target test and declaration commitment disagree.")
            receipts.add(witness.event_id)
            continuations.add(continued.event_id)
            if (
                effect is not None
                and state.current_battle_phase is batch.phase
                and state.active_player_id == batch.active_player_id
                and state.battle_round == batch.battle_round
            ):
                expected[effect.effect_id] = effect
    if any(batch.occurrence_id in committed for batch in starts.values()):
        raise GameLifecycleError("Pending attack target test has a committed declaration.")
    sources = {r.source for r in providers.values()}
    actual = {
        e.effect_id: e
        for e in state.persisting_effects
        if (isinstance(e.effect_payload, dict) and e.effect_payload.get("effect_kind") == _KIND)
        or e.source_rule_id in sources
    }
    if (
        receipts != {e.event_id for e in events if e.event_type == RESOLVED}
        or continuations
        != {e.event_id for e in events if e.event_type == "attack_target_test_continued"}
        or set(expected) != set(actual)
        or any(
            canonical_json(validate_json_value(effect.to_payload()))
            != canonical_json(validate_json_value(actual[key].to_payload()))
            for key, effect in expected.items()
        )
    ):
        raise GameLifecycleError("Attack target test history or prohibition drifted.")
