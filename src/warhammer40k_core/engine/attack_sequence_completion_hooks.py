from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self, cast

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.attack_sequence import AttackSequence, AttackSequenceStep
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.generic_rule_attack_completion import (
    expire_attack_sequence_scoped_generic_effects,
)
from warhammer40k_core.engine.lifecycle_hooks import LifecycleHookEvent, validate_hook_bindings
from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
    parse_damage_application,
    parse_mortal_wound_application,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_weapon_selector_applies
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedHookRegistry

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


SELECT_FIGHT_COMPLETION_OPTION_DECISION_TYPE = "select_fight_completion_option"
SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE = "select_shooting_completion_option"


_EMPTY_DESTRUCTION_HOOKS = UnitDestroyedHookRegistry.empty()


type AttackSequenceCompletedHandler = Callable[
    ["AttackSequenceCompletedContext"],
    LifecycleStatus | None,
]


@dataclass(frozen=True, slots=True)
class AttackSequenceCompletedContext:
    state: GameState
    decisions: DecisionController
    dice_manager: DiceRollManager
    runtime_modifier_registry: RuntimeModifierRegistry
    source_phase: BattlePhase
    attack_sequence: AttackSequence
    attack_sequence_completed_event_id: str
    completed_model_instance_ids: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if self.completed_model_instance_ids is not None:
            if not self.completed_model_instance_ids:
                raise GameLifecycleError("Model completion requires participating models.")
            _validate_optional_identifier_tuple(
                "completed_model_instance_ids", self.completed_model_instance_ids
            )
        if type(self.state) is not GameState:
            raise GameLifecycleError("Attack sequence completion context requires GameState.")
        if type(self.decisions) is not DecisionController:
            raise GameLifecycleError(
                "Attack sequence completion context requires DecisionController."
            )
        if type(self.dice_manager) is not DiceRollManager:
            raise GameLifecycleError("Attack sequence completion context requires dice manager.")
        if type(self.runtime_modifier_registry) is not RuntimeModifierRegistry:
            raise GameLifecycleError(
                "Attack sequence completion context requires runtime modifier registry."
            )
        object.__setattr__(self, "source_phase", _battle_phase_from_token(self.source_phase))
        if type(self.attack_sequence) is not AttackSequence:
            raise GameLifecycleError("Attack sequence completion context requires sequence.")
        object.__setattr__(
            self,
            "attack_sequence_completed_event_id",
            _validate_identifier(
                "attack_sequence_completed_event_id",
                self.attack_sequence_completed_event_id,
            ),
        )


type AttackSequenceCompletedCandidateHandler = Callable[
    [AttackSequenceCompletedContext], tuple[TimingRuleCandidate, ...]
]


@dataclass(frozen=True, slots=True)
class AttackSequenceCompletedHookBinding:
    hook_id: str
    source_id: str
    handler: AttackSequenceCompletedHandler
    candidate_handler: AttackSequenceCompletedCandidateHandler | None = None
    requires_attacks: bool = True
    supports_model_completion: bool = False
    result_handler: (
        Callable[[AttackSequenceCompletedContext, DecisionResult], LifecycleStatus | None] | None
    ) = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if type(self.supports_model_completion) is not bool:
            raise GameLifecycleError("Model completion provider capability must be boolean.")
        if type(self.requires_attacks) is not bool:
            raise GameLifecycleError("Attack completion participation requirement must be boolean.")
        if not callable(self.handler):
            raise GameLifecycleError("Attack sequence completion hook handler is not callable.")
        if self.candidate_handler is not None and not callable(self.candidate_handler):
            raise GameLifecycleError("Attack completion candidate handler must be callable.")
        if self.result_handler is not None and (
            not callable(self.result_handler) or self.candidate_handler is None
        ):
            raise GameLifecycleError("Attack completion options require a candidate and a handler.")


@dataclass(frozen=True, slots=True)
class AttackSequenceCompletedHookRegistry:
    bindings: tuple[AttackSequenceCompletedHookBinding, ...]
    destruction_hooks: UnitDestroyedHookRegistry = _EMPTY_DESTRUCTION_HOOKS

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_hook_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(
        cls,
        bindings: tuple[AttackSequenceCompletedHookBinding, ...],
        *,
        destruction_hooks: UnitDestroyedHookRegistry = _EMPTY_DESTRUCTION_HOOKS,
    ) -> Self:
        return cls(bindings=bindings, destruction_hooks=destruction_hooks)

    def all_bindings(self) -> tuple[AttackSequenceCompletedHookBinding, ...]:
        return self.bindings

    def candidates_for(
        self, context: AttackSequenceCompletedContext
    ) -> tuple[TimingRuleCandidate, ...]:
        from warhammer40k_core.engine.hazardous_completion import hazardous_candidates

        model_boundary = context.completed_model_instance_ids is not None
        candidates = (
            []
            if model_boundary
            else [
                *hazardous_candidates(context),
                *self.destruction_hooks.attack_completion_candidates(context),
            ]
        )
        for binding in self.bindings:
            if model_boundary and not binding.supports_model_completion:
                continue
            if binding.requires_attacks and not context.attack_sequence.attack_pools:
                continue
            if binding.candidate_handler is None:
                raise GameLifecycleError(
                    "Attack completion providers require pure candidate discovery."
                )
            before = (context.state.to_payload(), context.decisions.to_payload())
            discovered = binding.candidate_handler(context)
            if before != (context.state.to_payload(), context.decisions.to_payload()):
                raise GameLifecycleError("Attack completion candidate discovery mutated state.")
            if type(discovered) is not tuple or any(
                type(item) is not TimingRuleCandidate for item in discovered
            ):
                raise GameLifecycleError("Attack completion discovery requires typed candidates.")
            candidates.extend(discovered)
        return tuple(candidates)

    def completion_option(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
        request: DecisionRequest,
        runtime_modifiers: RuntimeModifierRegistry,
    ) -> tuple[
        AttackSequenceCompletedContext,
        Callable[[AttackSequenceCompletedContext, DecisionResult], LifecycleStatus | None],
    ]:
        from warhammer40k_core.engine.attack_completion_sequencing import (
            attack_completion_timing_context,
        )
        from warhammer40k_core.engine.attack_completion_triggers import attack_context_for_trigger
        from warhammer40k_core.engine.rule_trigger_state import (
            RuleTriggerKind,
            rule_trigger_history,
        )
        from warhammer40k_core.engine.timing_request_candidates import (
            selected_timing_request_is_current,
        )

        payload = request.payload
        phase = {
            SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE: BattlePhase.SHOOTING,
            SELECT_FIGHT_COMPLETION_OPTION_DECISION_TYPE: BattlePhase.FIGHT,
        }.get(request.decision_type)
        if (
            phase is None
            or state.current_battle_phase is not phase
            or not isinstance(payload, dict)
            or type(hook_id := payload.get("hook_id")) is not str
            or type(event_id := payload.get("attack_sequence_completed_event_id")) is not str
        ):
            raise GameLifecycleError("Attack completion option source has drifted.")
        bindings = tuple(binding for binding in self.bindings if binding.hook_id == hook_id)
        if len(bindings) != 1 or (handler := bindings[0].result_handler) is None:
            raise GameLifecycleError("Attack completion option has no loaded handler.")
        ready = tuple(
            trigger
            for trigger in rule_trigger_history(decisions).ready()
            if trigger.kind is RuleTriggerKind.ATTACK_COMPLETION
            and isinstance(trigger.context, dict)
            and trigger.context.get("trigger_event_id") == event_id
        )
        if len(ready) != 1:
            raise GameLifecycleError("Attack completion option lacks a live source occurrence.")
        context = attack_context_for_trigger(
            state=state, decisions=decisions, trigger=ready[0], runtime_modifiers=runtime_modifiers
        )
        if context.source_phase is not phase or not selected_timing_request_is_current(
            decisions=decisions,
            context=attack_completion_timing_context(context),
            request=request,
            candidates=self.candidates_for(context),
        ):
            raise GameLifecycleError(
                "Attack completion option does not match its timing authority."
            )
        return context, handler

    def resolve_completed_sequence(
        self,
        context: AttackSequenceCompletedContext,
        *,
        additional_candidates: Callable[[], tuple[TimingRuleCandidate, ...]] | None = None,
    ) -> LifecycleStatus | None:
        if type(context) is not AttackSequenceCompletedContext:
            raise GameLifecycleError("Attack sequence completion hooks require context.")
        from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence

        completed = completed_attack_sequence(
            event_records=context.decisions.event_log.records,
            sequence_id=context.attack_sequence.sequence_id,
        )
        if (
            completed.weapons_without_attacks != context.attack_sequence.weapons_without_attacks
            or completed.attack_pools != context.attack_sequence.attack_pools
            or completed.attacker_player_id != context.attack_sequence.attacker_player_id
            or completed.attacking_unit_instance_id
            != context.attack_sequence.attacking_unit_instance_id
            or completed.source_phase != context.attack_sequence.source_phase
        ):
            raise GameLifecycleError("Attack completion continuation source drift.")
        context = replace(context, attack_sequence=completed)
        expire_attack_sequence_scoped_generic_effects(
            state=context.state,
            decisions=context.decisions,
            source_phase=context.source_phase,
            attack_sequence=context.attack_sequence,
            attack_sequence_completed_event_id=context.attack_sequence_completed_event_id,
        )
        from warhammer40k_core.engine.attack_completion_sequencing import (
            resolve_attack_completion_candidates,
        )

        def discover() -> tuple[TimingRuleCandidate, ...]:
            before = (context.state.to_payload(), context.decisions.to_payload())
            additional = () if additional_candidates is None else additional_candidates()
            if before != (context.state.to_payload(), context.decisions.to_payload()):
                raise GameLifecycleError("Attack continuation discovery mutated state.")
            return (*self.candidates_for(context), *additional)

        return resolve_attack_completion_candidates(context, discover)


def attack_sequence_completed_event_id(
    *,
    decisions: DecisionController,
    attack_sequence: AttackSequence,
) -> str:
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Attack sequence completion lookup requires decisions.")
    if type(attack_sequence) is not AttackSequence:
        raise GameLifecycleError("Attack sequence completion lookup requires sequence.")
    for event in reversed(decisions.event_log.records):
        if event.event_type != "attack_sequence_completed":
            continue
        payload = cast(dict[str, JsonValue], event.payload)
        if payload.get("sequence_id") == attack_sequence.sequence_id:
            return event.event_id
    from warhammer40k_core.engine.shooting_selection_completion import selection_completion_origin

    origin = selection_completion_origin(
        events=decisions.event_log.records, sequence_id=attack_sequence.sequence_id
    )
    if origin is not None and origin[1] == attack_sequence:
        return origin[0].event_id
    raise GameLifecycleError("Completed attack sequence event is missing.")


def successful_hit_target_unit_ids_for_sequence(
    *,
    decisions: DecisionController,
    sequence: AttackSequence,
    attacker_model_instance_id: str | None = None,
    wargear_ids: tuple[str, ...] = (),
    weapon_profile_ids: tuple[str, ...] = (),
    weapon_names: tuple[str, ...] = (),
) -> tuple[str, ...]:
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Attack sequence hit target lookup requires decisions.")
    return successful_hit_target_unit_ids_from_events(
        events=decisions.event_log.records,
        sequence=sequence,
        attacker_model_instance_id=attacker_model_instance_id,
        wargear_ids=wargear_ids,
        weapon_profile_ids=weapon_profile_ids,
        weapon_names=weapon_names,
    )


def successful_hit_target_unit_ids_from_events(
    *,
    events: tuple[EventRecord, ...],
    sequence: AttackSequence,
    attacker_model_instance_id: str | None = None,
    wargear_ids: tuple[str, ...] = (),
    weapon_profile_ids: tuple[str, ...] = (),
    weapon_names: tuple[str, ...] = (),
) -> tuple[str, ...]:
    if type(sequence) is not AttackSequence:
        raise GameLifecycleError("Attack sequence hit target lookup requires sequence.")
    requested_model_id = (
        None
        if attacker_model_instance_id is None
        else _validate_identifier("attacker_model_instance_id", attacker_model_instance_id)
    )
    requested_wargear_ids = _validate_optional_identifier_tuple("wargear_ids", wargear_ids)
    requested_weapon_profile_ids = _validate_optional_identifier_tuple(
        "weapon_profile_ids",
        weapon_profile_ids,
    )
    requested_weapon_names = _validate_optional_identifier_tuple("weapon_names", weapon_names)
    target_ids: set[str] = set()
    for record in events:
        if record.event_type != "attack_sequence_step":
            continue
        payload = record.payload
        if type(payload) is not dict:
            raise GameLifecycleError("Attack sequence step event payload must be an object.")
        if payload.get("sequence_id") != sequence.sequence_id:
            continue
        if payload.get("step") != AttackSequenceStep.HIT.value:
            continue
        step_payload = payload.get("payload")
        if type(step_payload) is not dict:
            raise GameLifecycleError("Attack sequence hit payload must be an object.")
        if step_payload.get("successful") is not True:
            continue
        pool_index = payload.get("pool_index")
        if type(pool_index) is not int:
            raise GameLifecycleError("Attack sequence hit event pool_index must be an int.")
        if pool_index < 0 or pool_index >= len(sequence.attack_pools):
            raise GameLifecycleError("Attack sequence hit event pool_index is out of range.")
        pool = sequence.attack_pools[pool_index]
        if requested_model_id is not None and pool.attacker_model_instance_id != requested_model_id:
            continue
        if requested_wargear_ids and pool.wargear_id not in requested_wargear_ids:
            continue
        if (
            requested_weapon_profile_ids
            and pool.weapon_profile_id not in requested_weapon_profile_ids
        ):
            continue
        if requested_weapon_names and not rule_ir_weapon_selector_applies(
            parameters={"weapon_names": requested_weapon_names},
            profile=pool.weapon_profile,
        ):
            continue
        target_ids.add(pool.target_unit_instance_id)
    return tuple(sorted(target_ids))


def wound_loss_target_unit_ids_for_sequence(
    *,
    decisions: DecisionController,
    sequence: AttackSequence,
) -> tuple[str, ...]:
    """Report units that lost wounds to the attacks in this sequence."""
    target_ids: set[str] = set()
    for record in decisions.event_log.records:
        payload = record.payload
        if not isinstance(payload, dict) or payload.get("sequence_id") != sequence.sequence_id:
            continue
        if record.event_type == "attack_sequence_step":
            if payload.get("step") != AttackSequenceStep.DAMAGE.value:
                continue
            detail = payload.get("payload")
            if not isinstance(detail, dict):
                raise GameLifecycleError("Attack sequence damage payload must be an object.")
            raw_damage = detail.get("damage_application")
            if raw_damage is not None:
                damage = parse_damage_application(raw_damage)
                if damage.wounds_lost > 0:
                    target_ids.add(damage.target_unit_instance_id)
        elif record.event_type in {
            "devastating_wounds_mortal_wounds_applied",
            "additional_attack_mortal_wounds_applied",
        }:
            application = parse_mortal_wound_application(payload.get("mortal_wound_application"))
            if any(damage.wounds_lost > 0 for damage in application.applications):
                target_ids.add(application.target_unit_instance_id)
    return tuple(sorted(target_ids))


def _validate_hook_bindings(
    value: object,
) -> tuple[AttackSequenceCompletedHookBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.ATTACK_SEQUENCE_COMPLETED,
        binding_type=AttackSequenceCompletedHookBinding,
        registry_name="AttackSequenceCompletedHookRegistry",
        invalid_binding_message=(
            "AttackSequenceCompletedHookRegistry bindings must contain "
            "AttackSequenceCompletedHookBinding values."
        ),
    )


_validate_identifier = IdentifierValidator(GameLifecycleError)


def _validate_optional_identifier_tuple(
    field_name: str,
    value: object,
) -> tuple[str, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError(f"Attack sequence completion hook {field_name} must be a tuple.")
    validated: list[str] = []
    seen: set[str] = set()
    for item in cast(tuple[object, ...], value):
        identifier = _validate_identifier(field_name, item)
        if identifier in seen:
            raise GameLifecycleError(
                f"Attack sequence completion hook {field_name} must not duplicate IDs."
            )
        seen.add(identifier)
        validated.append(identifier)
    return tuple(sorted(validated))


def _battle_phase_from_token(token: object) -> BattlePhase:
    if type(token) is BattlePhase:
        return token
    if type(token) is not str:
        raise GameLifecycleError("Attack sequence completion hook phase is invalid.")
    try:
        return BattlePhase(token)
    except ValueError as exc:
        raise GameLifecycleError(f"Unsupported attack sequence completion phase: {token}.") from exc
