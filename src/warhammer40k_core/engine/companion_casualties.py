"""Mandatory post-destruction grants scoped to a single physical component."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from warhammer40k_core.engine.damage_allocation import unit_by_id
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.model_destruction_cause_authority import (
    consumed_model_destruction_cause_authority_for_event,
    model_destruction_cause_authority_by_id_or_none,
)
from warhammer40k_core.engine.model_destruction_cause_payload_validation import event_index
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_destroyed_hooks import (
    ModelDestroyedContext,
    UnitDestroyedHookBinding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.linked_companions_v1008 import (
    CompanionRule,
    companion_rule,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.model_destruction_cause_authority import (
        ModelDestructionCauseAuthority,
    )
    from warhammer40k_core.engine.phase import LifecycleStatus

_STEP = "linked_model_destruction"
_COMPLETE = "linked_model_destruction_resolved"


def _result(event_id: str, model_id: str) -> str:
    return f"{_STEP}:{event_id}:{model_id}"


@dataclass(frozen=True, slots=True)
class _Link:
    unit_id: str
    owner: str
    rule: CompanionRule

    def remaining(self, ctx: ModelDestroyedContext) -> tuple[str, ...]:
        parent = consumed_model_destruction_cause_authority_for_event(
            state=ctx.state, event=ctx.event
        )
        if parent.physical_unit_instance_id != self.unit_id:
            return ()
        unit = unit_by_id(state=ctx.state, unit_instance_id=self.unit_id)
        principal = unit.own_model_by_id(parent.model_instance_id)
        if principal.model_profile_id != self.rule.principal:
            return ()
        if principal.is_alive:
            raise GameLifecycleError("Companion trigger requires a destroyed principal.")
        return tuple(
            sorted(
                m.model_instance_id
                for m in unit.own_models
                if m.model_profile_id in self.rule.linked and m.is_alive
            )
        )

    def candidates(self, ctx: ModelDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
        if not self.remaining(ctx):
            return ()
        return (
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=f"{self.rule.rule}:{ctx.event.event_id}",
                    player_id=self.owner,
                    source_rule_id=self.rule.rule,
                    requirement=SequencingRequirement.MANDATORY,
                ),
                activate=partial(self.resolve, ctx),
            ),
        )

    def resolve(self, ctx: ModelDestroyedContext) -> LifecycleStatus | None:
        from warhammer40k_core.engine.rule_model_destruction import (
            destroy_model_with_rule_reactions,
        )

        parent = consumed_model_destruction_cause_authority_for_event(
            state=ctx.state, event=ctx.event
        )
        for mid in self.remaining(ctx):
            effect_id = f"{_STEP}:{parent.cause_id}:{mid}"
            ctx.state.record_persisting_effect(
                PersistingEffect(
                    effect_id=effect_id,
                    source_rule_id=self.rule.rule,
                    owner_player_id=self.owner,
                    target_unit_instance_ids=(parent.rules_unit_instance_id,),
                    started_battle_round=ctx.state.battle_round,
                    started_phase=ctx.phase,
                    expiration=EffectExpiration.end_of_battle(),
                    effect_payload={
                        "effect_kind": _STEP,
                        "principal_event_id": ctx.event.event_id,
                        "model_instance_id": mid,
                    },
                )
            )
            outcome = destroy_model_with_rule_reactions(
                state=ctx.state,
                decisions=ctx.decisions,
                model_instance_id=mid,
                rules_unit_instance_id=parent.rules_unit_instance_id,
                destroying_player_id=self.owner,
                source_rule_id=self.rule.rule,
                source_effect_ids=(effect_id,),
                source_phase=ctx.phase,
                source_step=_STEP,
                source_result_id=_result(ctx.event.event_id, mid),
                completion_event_type=_COMPLETE,
                completion_event_payload={
                    "principal_event_id": ctx.event.event_id,
                    "principal_cause_id": parent.cause_id,
                    "model_instance_id": mid,
                },
                source_rules_unit_instance_id=parent.rules_unit_instance_id,
                source_model_instance_id=parent.model_instance_id,
            )
            if outcome.status is not None:
                return outcome.status
        return None


def companion_bindings(armies: tuple[ArmyDefinition, ...]) -> tuple[UnitDestroyedHookBinding, ...]:
    result: list[UnitDestroyedHookBinding] = []
    for army in armies:
        for unit in army.units:
            rule = companion_rule(unit.datasheet_id, unit.datasheet_source_ids)
            if rule is None:
                continue
            link = _Link(unit.unit_instance_id, army.player_id, rule)
            result.append(
                UnitDestroyedHookBinding(
                    hook_id=f"{_STEP}:{link.unit_id}",
                    source_id=rule.rule,
                    model_candidate_handler=link.candidates,
                    includes_self_destruction=True,
                )
            )
    return tuple(result)


def validate_companion_origin(
    state: GameState, authority: ModelDestructionCauseAuthority, events: tuple[EventRecord, ...]
) -> None:
    """An activation follows a completed removal, outside the pre-removal damage tree."""
    info = authority.producer_context
    if (
        info.get("source_step") != _STEP
        and info.get("completion_event_type") != _COMPLETE
        and not authority.producer_id.startswith(_STEP + ":")
    ):
        return
    unit = unit_by_id(state=state, unit_instance_id=authority.physical_unit_instance_id)
    rule = companion_rule(unit.datasheet_id, unit.datasheet_source_ids)
    payload = info.get("completion_event_payload")
    cause = payload.get("principal_cause_id") if isinstance(payload, dict) else None
    if rule is None or not isinstance(cause, str):
        raise GameLifecycleError("Companion destruction lacks its principal cause.")
    parent = model_destruction_cause_authority_by_id_or_none(state=state, cause_id=cause)
    if (
        parent is None
        or parent.model_destroyed_event is None
        or parent.physical_unit_instance_id != unit.unit_instance_id
    ):
        raise GameLifecycleError("Companion principal must belong to the same physical unit.")
    origin = parent.model_destroyed_event
    mid = authority.model_instance_id
    if (
        parent.sequence_number >= authority.sequence_number
        or event_index(events, origin) >= event_index(events, authority.logical_death_event)
        or info.get("source_effect_ids") != [f"{_STEP}:{cause}:{mid}"]
        or parent.rules_unit_instance_id != authority.rules_unit_instance_id
        or info.get("source_model_instance_id") != parent.model_instance_id
        or info.get("source_rules_unit_instance_id") != parent.rules_unit_instance_id
        or unit.own_model_by_id(parent.model_instance_id).model_profile_id != rule.principal
        or unit.own_model_by_id(mid).model_profile_id not in rule.linked
        or info.get("source_step") != _STEP
        or info.get("source_rule_id") != rule.rule
        or info.get("completion_event_type") != _COMPLETE
        or info.get("completion_event_payload")
        != {
            "principal_event_id": origin.event_id,
            "principal_cause_id": cause,
            "model_instance_id": mid,
        }
        or authority.producer_id != _result(origin.event_id, mid)
    ):
        raise GameLifecycleError("Companion destruction origin drift.")
