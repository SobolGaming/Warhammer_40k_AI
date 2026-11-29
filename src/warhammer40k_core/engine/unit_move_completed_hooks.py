from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Self, cast

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplication,
    MortalWoundApplicationProgress,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.lifecycle_hooks import LifecycleHookEvent, validate_hook_bindings
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    EVIDENCE_KEY,
    continue_rule_mortal_wound_application,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
    validate_rule_mortal_wound_progress,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    is_mortal_wound_resolution_request,
    mortal_wound_resolution_progress,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
)
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.transport_disembark_state import (
    disembarked_unit_state_from_event_payload,
)
from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock import BattleShockTestReason
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookRegistry
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
    from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate


type UnitMoveCompletedMortalWoundHandler = Callable[
    ["UnitMoveCompletedContext"],
    tuple["UnitMoveCompletedMortalWoundEffect", ...],
]
type UnitMoveCompletedBattleShockHandler = Callable[
    ["UnitMoveCompletedContext"],
    tuple["UnitMoveCompletedBattleShockEffect", ...],
]

UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND = "unit_move_completed_mortal_wounds"
UNIT_MOVE_COMPLETED_BATTLE_SHOCK_SOURCE_KIND = "unit_move_completed_battle_shock"
UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT = "unit_move_completed_mortal_wounds_pending"
UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT = "unit_move_completed_mortal_wounds_resolved"
UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT = "unit_move_completed_mortal_wounds_rolled"
UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_IGNORED_EVENT = "unit_move_completed_mortal_wounds_ignored"
UNIT_MOVE_COMPLETED_BATTLE_SHOCK_RESOLVED_EVENT = "unit_move_completed_battle_shock_resolved"
UNIT_MOVE_COMPLETED_BATTLE_SHOCK_BASE_PAYLOAD_KEYS = frozenset(
    {
        "game_id",
        "battle_round",
        "active_player_id",
        "phase",
        "trigger_event_id",
        "movement_action",
        "hook_id",
        "effect_key",
        "source_kind",
        "source_rule_id",
        "target_unit_instance_id",
        "target_player_id",
        "replay_payload",
    }
)
_SETUP_COMPLETION_ACTION_BY_EVENT_TYPE = MappingProxyType(
    {
        "reinforcement_unit_arrived": "set_up",
        "unit_disembarked": "set_up",
    }
)
_DEFAULT_BATTLE_SHOCK_REASON: BattleShockTestReason = cast(
    "BattleShockTestReason",
    "forced_by_army_rule",
)


def is_active_player_movement(state: GameState, player_id: str) -> bool:
    return (
        state.current_battle_phase is BattlePhase.MOVEMENT and state.active_player_id == player_id
    )


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedContext:
    state: GameState
    ruleset_descriptor: RulesetDescriptor
    runtime_modifier_registry: RuntimeModifierRegistry
    completed_phase: BattlePhase
    trigger_event_id: str
    trigger_event_payload: dict[str, JsonValue]
    triggering_unit_instance_id: str
    triggering_player_id: str
    movement_action: str
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex] = MappingProxyType({})
    decisions: DecisionController | None = None

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState
        from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry

        if type(self.state) is not GameState:
            raise GameLifecycleError("Unit move completed context requires GameState.")
        if type(self.ruleset_descriptor) is not RulesetDescriptor:
            raise GameLifecycleError("Unit move completed context requires a RulesetDescriptor.")
        if type(self.runtime_modifier_registry) is not RuntimeModifierRegistry:
            raise GameLifecycleError(
                "Unit move completed context requires a RuntimeModifierRegistry."
            )
        object.__setattr__(self, "completed_phase", _battle_phase_from_token(self.completed_phase))
        object.__setattr__(
            self,
            "trigger_event_id",
            _validate_identifier("trigger_event_id", self.trigger_event_id),
        )
        object.__setattr__(
            self,
            "trigger_event_payload",
            _validate_json_object("trigger_event_payload", self.trigger_event_payload),
        )
        object.__setattr__(
            self,
            "triggering_unit_instance_id",
            _validate_identifier(
                "triggering_unit_instance_id",
                self.triggering_unit_instance_id,
            ),
        )
        object.__setattr__(
            self,
            "triggering_player_id",
            _validate_identifier("triggering_player_id", self.triggering_player_id),
        )
        object.__setattr__(
            self,
            "movement_action",
            _validate_identifier("movement_action", self.movement_action),
        )
        object.__setattr__(
            self,
            "ability_indexes_by_player_id",
            _validate_ability_index_mapping(self.ability_indexes_by_player_id),
        )
        if self.decisions is not None and type(self.decisions) is not DecisionController:
            raise GameLifecycleError(
                "Unit move completed context decisions must be a DecisionController."
            )


@dataclass(frozen=True, slots=True)
class MoveCompletedDamageTiers:
    """Damage expressions in ascending order for the successful D6 results."""

    expressions: tuple[DiceExpression | int, ...]

    def __post_init__(self) -> None:
        if type(self.expressions) is not tuple or not 1 <= len(self.expressions) <= 5:
            raise GameLifecycleError("Move-completed damage tiers require one outcome per success.")
        if any(
            type(value) not in {DiceExpression, int} or (type(value) is int and value <= 0)
            for value in self.expressions
        ):
            raise GameLifecycleError("Move-completed damage tiers require positive expressions.")

    def expression_for_success(self, roll: int) -> DiceExpression | int:
        index = roll - (7 - len(self.expressions))
        if not 0 <= index < len(self.expressions):
            raise GameLifecycleError("Move-completed damage tier requires a successful D6 result.")
        return self.expressions[index]


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedMortalWoundEffect:
    hook_id: str
    source_id: str
    source_rule_id: str
    target_unit_instance_id: str
    target_player_id: str
    rolling_player_id: str
    trigger_event_id: str
    roll_threshold: int
    mortal_wounds_expression: DiceExpression | int | MoveCompletedDamageTiers
    maximum_total_mortal_wounds: int | None = None
    mortal_wound_cap_group_id: str | None = None
    replay_payload: JsonValue = None
    source_rules_unit_instance_id: str | None = None
    source_model_instance_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(
            self,
            "source_rule_id",
            _validate_identifier("source_rule_id", self.source_rule_id),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        object.__setattr__(
            self,
            "target_player_id",
            _validate_identifier("target_player_id", self.target_player_id),
        )
        object.__setattr__(
            self,
            "rolling_player_id",
            _validate_identifier("rolling_player_id", self.rolling_player_id),
        )
        object.__setattr__(
            self,
            "trigger_event_id",
            _validate_identifier("trigger_event_id", self.trigger_event_id),
        )
        object.__setattr__(
            self,
            "roll_threshold",
            _validate_d6_threshold("roll_threshold", self.roll_threshold),
        )
        if type(self.mortal_wounds_expression) not in {
            DiceExpression,
            int,
            MoveCompletedDamageTiers,
        } or (type(self.mortal_wounds_expression) is int and self.mortal_wounds_expression <= 0):
            raise GameLifecycleError(
                "Unit move completed mortal wound effect requires positive damage expressions."
            )
        if isinstance(self.mortal_wounds_expression, MoveCompletedDamageTiers) and (
            self.roll_threshold != 7 - len(self.mortal_wounds_expression.expressions)
        ):
            raise GameLifecycleError("Move-completed damage tiers and trigger threshold differ.")
        if self.maximum_total_mortal_wounds is not None and (
            type(self.maximum_total_mortal_wounds) is not int
            or self.maximum_total_mortal_wounds <= 0
        ):
            raise GameLifecycleError("Unit move completed mortal wound maximum must be positive.")
        if (self.maximum_total_mortal_wounds is None) != (self.mortal_wound_cap_group_id is None):
            raise GameLifecycleError(
                "Unit move completed mortal wound cap requires a cap group ID."
            )
        if self.mortal_wound_cap_group_id is not None:
            object.__setattr__(
                self,
                "mortal_wound_cap_group_id",
                _validate_identifier("mortal_wound_cap_group_id", self.mortal_wound_cap_group_id),
            )
        object.__setattr__(self, "replay_payload", validate_json_value(self.replay_payload))


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedBattleShockEffect:
    hook_id: str
    source_id: str
    source_rule_id: str
    source_player_id: str
    target_unit_instance_id: str
    target_player_id: str
    trigger_event_id: str
    reason: BattleShockTestReason = _DEFAULT_BATTLE_SHOCK_REASON
    replay_payload: JsonValue = None

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.battle_shock import battle_shock_test_reason_from_token

        _validate_identifier("source_player_id", self.source_player_id)
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(
            self,
            "source_rule_id",
            _validate_identifier("source_rule_id", self.source_rule_id),
        )
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        object.__setattr__(
            self,
            "target_player_id",
            _validate_identifier("target_player_id", self.target_player_id),
        )
        object.__setattr__(
            self,
            "trigger_event_id",
            _validate_identifier("trigger_event_id", self.trigger_event_id),
        )
        object.__setattr__(
            self,
            "reason",
            battle_shock_test_reason_from_token(self.reason),
        )
        object.__setattr__(self, "replay_payload", validate_json_value(self.replay_payload))


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedMortalWoundHookBinding:
    hook_id: str
    source_id: str
    handler: UnitMoveCompletedMortalWoundHandler | None = None
    candidate_handler: (
        Callable[[UnitMoveCompletedContext], tuple[TimingRuleCandidate, ...]] | None
    ) = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if self.handler is not None and not callable(self.handler):
            raise GameLifecycleError(
                "UnitMoveCompletedMortalWoundHookBinding handler must be callable."
            )
        if self.candidate_handler is not None and not callable(self.candidate_handler):
            raise GameLifecycleError("Move-completion candidate handler must be callable.")
        if self.handler is None and self.candidate_handler is None:
            raise GameLifecycleError(
                "UnitMoveCompletedMortalWoundHookBinding requires an effect or candidate handler."
            )


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedBattleShockHookBinding:
    hook_id: str
    source_id: str
    handler: UnitMoveCompletedBattleShockHandler

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if not callable(self.handler):
            raise GameLifecycleError(
                "UnitMoveCompletedBattleShockHookBinding handler must be callable."
            )


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedMortalWoundHookRegistry:
    bindings: tuple[UnitMoveCompletedMortalWoundHookBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_hook_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(
        cls,
        bindings: tuple[UnitMoveCompletedMortalWoundHookBinding, ...],
    ) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[UnitMoveCompletedMortalWoundHookBinding, ...]:
        return self.bindings

    def effects_for(
        self,
        context: UnitMoveCompletedContext,
    ) -> tuple[UnitMoveCompletedMortalWoundEffect, ...]:
        if type(context) is not UnitMoveCompletedContext:
            raise GameLifecycleError("Unit move completed hooks require a context.")
        effects: list[UnitMoveCompletedMortalWoundEffect] = []
        for binding in self.bindings:
            if binding.handler is None:
                continue
            handler_effects = binding.handler(context)
            if type(handler_effects) is not tuple:
                raise GameLifecycleError(
                    "Unit move completed handlers must return an effect tuple."
                )
            for effect in handler_effects:
                if type(effect) is not UnitMoveCompletedMortalWoundEffect:
                    raise GameLifecycleError(
                        "Unit move completed handlers must return mortal wound effects."
                    )
                if effect.hook_id != binding.hook_id:
                    raise GameLifecycleError("Unit move completed handler returned hook_id drift.")
                if effect.source_id != binding.source_id:
                    raise GameLifecycleError(
                        "Unit move completed handler returned source_id drift."
                    )
                if effect.trigger_event_id != context.trigger_event_id:
                    raise GameLifecycleError(
                        "Unit move completed handler returned trigger event drift."
                    )
                effects.append(effect)
        return tuple(
            sorted(
                effects,
                key=lambda effect: (
                    effect.trigger_event_id,
                    effect.target_unit_instance_id,
                    effect.hook_id,
                    repr(effect.replay_payload),
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class UnitMoveCompletedBattleShockHookRegistry:
    bindings: tuple[UnitMoveCompletedBattleShockHookBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "bindings",
            _validate_battle_shock_hook_bindings(self.bindings),
        )

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(
        cls,
        bindings: tuple[UnitMoveCompletedBattleShockHookBinding, ...],
    ) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[UnitMoveCompletedBattleShockHookBinding, ...]:
        return self.bindings

    def effects_for(
        self,
        context: UnitMoveCompletedContext,
    ) -> tuple[UnitMoveCompletedBattleShockEffect, ...]:
        if type(context) is not UnitMoveCompletedContext:
            raise GameLifecycleError("Unit move completed Battle-shock hooks require a context.")
        effects: list[UnitMoveCompletedBattleShockEffect] = []
        for binding in self.bindings:
            handler_effects = binding.handler(context)
            if type(handler_effects) is not tuple:
                raise GameLifecycleError(
                    "Unit move completed Battle-shock handlers must return an effect tuple."
                )
            for effect in handler_effects:
                if type(effect) is not UnitMoveCompletedBattleShockEffect:
                    raise GameLifecycleError(
                        "Unit move completed Battle-shock handlers must return "
                        "Battle-shock effects."
                    )
                if effect.hook_id != binding.hook_id:
                    raise GameLifecycleError(
                        "Unit move completed Battle-shock handler returned hook_id drift."
                    )
                if effect.source_id != binding.source_id:
                    raise GameLifecycleError(
                        "Unit move completed Battle-shock handler returned source_id drift."
                    )
                if effect.trigger_event_id != context.trigger_event_id:
                    raise GameLifecycleError(
                        "Unit move completed Battle-shock handler returned trigger event drift."
                    )
                effects.append(effect)
        return tuple(
            sorted(
                effects,
                key=lambda effect: (
                    effect.trigger_event_id,
                    effect.target_unit_instance_id,
                    effect.hook_id,
                    repr(effect.replay_payload),
                ),
            )
        )


def resolve_unit_move_completed_hooks(
    *,
    state: GameState,
    decisions: DecisionController,
    registry: UnitMoveCompletedMortalWoundHookRegistry,
    battle_shock_move_hooks: UnitMoveCompletedBattleShockHookRegistry | None = None,
    battle_shock_hooks: BattleShockHookRegistry | None = None,
    additional_candidates: Callable[[UnitMoveCompletedContext], tuple[TimingRuleCandidate, ...]]
    | None = None,
    ruleset_descriptor: RulesetDescriptor,
    runtime_modifier_registry: RuntimeModifierRegistry,
    completed_phase: BattlePhase,
    event_type: str,
    movement_actions: tuple[str, ...],
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex] = MappingProxyType({}),
    trigger_event_id: str | None = None,
    expected_triggering_unit_instance_id: str | None = None,
    expected_triggering_player_id: str | None = None,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookRegistry

    if (
        battle_shock_move_hooks is not None
        and type(battle_shock_move_hooks) is not UnitMoveCompletedBattleShockHookRegistry
    ):
        raise GameLifecycleError("Unit move completed Battle-shock requires a registry.")
    if battle_shock_hooks is not None and type(battle_shock_hooks) is not BattleShockHookRegistry:
        raise GameLifecycleError("Unit move completed Battle-shock requires Battle-shock hooks.")
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Unit move completed hooks require a DecisionController.")
    if type(registry) is not UnitMoveCompletedMortalWoundHookRegistry:
        raise GameLifecycleError("Unit move completed hooks require a registry.")
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Unit move completed hooks require a RulesetDescriptor.")
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry

    if type(runtime_modifier_registry) is not RuntimeModifierRegistry:
        raise GameLifecycleError("Unit move completed hooks require a RuntimeModifierRegistry.")
    phase = _battle_phase_from_token(completed_phase)
    requested_event_type = _validate_identifier("event_type", event_type)
    requested_actions = _validate_identifier_tuple("movement_actions", movement_actions)
    requested_trigger_event_id = (
        None
        if trigger_event_id is None
        else _validate_identifier("trigger_event_id", trigger_event_id)
    )
    requested_triggering_unit_id = (
        None
        if expected_triggering_unit_instance_id is None
        else _validate_identifier(
            "expected_triggering_unit_instance_id",
            expected_triggering_unit_instance_id,
        )
    )
    requested_triggering_player_id = (
        None
        if expected_triggering_player_id is None
        else _validate_identifier(
            "expected_triggering_player_id",
            expected_triggering_player_id,
        )
    )
    if requested_trigger_event_id is None and (
        requested_triggering_unit_id is not None or requested_triggering_player_id is not None
    ):
        raise GameLifecycleError(
            "Expected move-completed trigger identity requires an exact trigger event."
        )
    if requested_trigger_event_id is not None and (
        requested_triggering_unit_id is None or requested_triggering_player_id is None
    ):
        raise GameLifecycleError(
            "Exact move-completed trigger event requires expected unit and player identities."
        )
    ability_indexes = _validate_ability_index_mapping(ability_indexes_by_player_id)
    events = _unprocessed_move_completion_events(
        state=state,
        decisions=decisions,
        completed_phase=phase,
        event_type=requested_event_type,
        movement_actions=requested_actions,
        trigger_event_id=requested_trigger_event_id,
        expected_triggering_unit_instance_id=requested_triggering_unit_id,
        expected_triggering_player_id=requested_triggering_player_id,
    )
    for event_id, payload in events:
        triggering_unit_id = _payload_string(payload, "unit_instance_id")
        triggering_player_id = _triggering_player_id_from_move_completion_payload(
            payload,
            event_type=requested_event_type,
        )
        movement_action = _movement_action_from_payload(
            payload,
            event_type=requested_event_type,
        )
        context = UnitMoveCompletedContext(
            state=state,
            ruleset_descriptor=ruleset_descriptor,
            runtime_modifier_registry=runtime_modifier_registry,
            completed_phase=phase,
            trigger_event_id=event_id,
            trigger_event_payload=payload,
            triggering_unit_instance_id=triggering_unit_id,
            triggering_player_id=triggering_player_id,
            movement_action=movement_action,
            ability_indexes_by_player_id=ability_indexes,
            decisions=decisions,
        )
        from warhammer40k_core.engine.move_completion_sequencing import resolve_move_completion

        status = resolve_move_completion(
            additional_candidates=additional_candidates,
            context=context,
            mortal_wound_hooks=registry,
            battle_shock_move_hooks=battle_shock_move_hooks,
            battle_shock_hooks=battle_shock_hooks,
        )
        if status is not None:
            return status
    return None


def is_unit_move_completed_battle_shock_reroll_request(request: DecisionRequest) -> bool:
    from warhammer40k_core.engine.battle_shock_resolution import is_battle_shock_reroll_request

    return is_battle_shock_reroll_request(
        request,
        source_kind=UNIT_MOVE_COMPLETED_BATTLE_SHOCK_SOURCE_KIND,
    )


def apply_unit_move_completed_battle_shock_reroll_decision(
    *,
    state: GameState,
    decisions: DecisionController,
    result: DecisionResult,
    battle_shock_hooks: BattleShockHookRegistry,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.battle_shock_resolution import (
        BattleShockPassedStatePolicy,
        apply_battle_shock_reroll_resolution_decision,
    )

    apply_battle_shock_reroll_resolution_decision(
        state=state,
        decisions=decisions,
        result=result,
        battle_shock_hooks=battle_shock_hooks,
        expected_source_kind=UNIT_MOVE_COMPLETED_BATTLE_SHOCK_SOURCE_KIND,
        expected_passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
    )
    return None


def unit_move_completed_mortal_wound_binding() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id="move-completed:mortal-wound-continuation",
        source_id=UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND,
        source_kind=UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND,
        handler=_apply_move_mortal_wound_decision,
        completion_handler=_complete_move_mortal_wounds,
        completion_source_matches=_matches_pending_move_mortal_wounds,
    )


def _apply_move_mortal_wound_decision(
    context: MortalWoundFeelNoPainContinuationContext,
) -> LifecycleStatus | None:
    return apply_unit_move_completed_mortal_wound_feel_no_pain_decision(
        state=context.state,
        result=context.result,
        decisions=context.decisions,
        dice_manager=context.dice_manager,
    )


def apply_unit_move_completed_mortal_wound_feel_no_pain_decision(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
    dice_manager: DiceRollManager | None = None,
) -> LifecycleStatus | None:
    if type(result) is not DecisionResult:
        raise GameLifecycleError("Move-completed Feel No Pain requires DecisionResult.")
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Move-completed Feel No Pain requires DecisionController.")
    request = decisions.record_for_result(result).request
    if not is_mortal_wound_resolution_request(request):
        raise GameLifecycleError("Move-completed Feel No Pain requires mortal wound context.")
    progress = mortal_wound_resolution_progress(request)
    source_context = progress.source_context
    if not isinstance(source_context, dict) or source_context.get("source_kind") != (
        UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND
    ):
        raise GameLifecycleError("Move-completed mortal wound source context is invalid.")
    validate_rule_mortal_wound_progress(progress)
    routed = resolve_rule_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=request,
        result=result,
        next_request_id=state.next_decision_request_id(),
        dice_manager=(
            DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
            if dice_manager is None
            else dice_manager
        ),
    )
    if routed.request is not None:
        return _pending_move_mortal_wounds(
            state=state,
            decisions=decisions,
            request=routed.request,
            source_context=source_context,
        )
    if routed.application is None:
        raise GameLifecycleError("Move-completed mortal wound decision did not finish routing.")
    _record_move_mortal_wounds(
        decisions=decisions,
        application=routed.application,
        source_context=source_context,
        result_id=result.result_id,
    )
    return None


def _matches_pending_move_mortal_wounds(
    context: MortalWoundApplicationCompletionContext,
) -> bool:
    progress = context.progress
    source = progress.source_context
    if not isinstance(source, dict) or (
        source.get("source_rule_id") != progress.source_rule_id
        or source.get("target_unit_instance_id") != progress.target_unit_instance_id
        or source.get("target_player_id") != progress.defender_player_id
        or source.get("mortal_wounds") != progress.mortal_wounds
    ):
        return False
    expected = {key: value for key, value in source.items() if key != EVIDENCE_KEY}
    pending = [
        {key: value for key, value in payload.items() if key != "request_id"}
        for event in context.decisions.event_log.records
        if (
            event.event_type == UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT
            and isinstance(payload := event.payload, dict)
            and payload.get("effect_key") == source.get("effect_key")
        )
    ]
    return pending == [expected]


def _complete_move_mortal_wounds(
    context: MortalWoundApplicationCompletionContext,
) -> LifecycleStatus | None:
    source_context = context.progress.source_context
    if not isinstance(source_context, dict) or source_context.get("source_kind") != (
        UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND
    ):
        raise GameLifecycleError("Move-completed mortal wound completion source drifted.")
    _record_move_mortal_wounds(
        decisions=context.decisions,
        application=context.application,
        source_context=source_context,
    )
    return None


def _record_move_mortal_wounds(
    *,
    decisions: DecisionController,
    application: MortalWoundApplication,
    source_context: dict[str, JsonValue],
    result_id: str | None = None,
) -> None:
    payload = _source_context_event_payload(source_context)
    if result_id is None:
        payload["source_kind"] = UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND
    else:
        payload["feel_no_pain_result_id"] = result_id
    decisions.event_log.append(
        UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT,
        {**payload, "mortal_application": application.to_payload()},
    )


def _pending_move_mortal_wounds(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    source_context: dict[str, JsonValue],
) -> LifecycleStatus:
    queue_rule_mortal_wound_request(decisions, request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage,
        decision_request=request,
        payload={
            "phase": source_context["phase"],
            "decision_type": request.decision_type,
            "source_rule_id": source_context["source_rule_id"],
            "trigger_event_id": source_context["trigger_event_id"],
            "target_unit_instance_id": source_context["target_unit_instance_id"],
        },
    )


def resolve_mortal_wound_effect(
    *,
    state: GameState,
    decisions: DecisionController,
    effect: UnitMoveCompletedMortalWoundEffect,
    completed_phase: BattlePhase,
    movement_action: str,
) -> LifecycleStatus | None:
    manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    roll_state = manager.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=(
                "Unit move completed mortal wound trigger "
                f"{effect.source_rule_id} for {effect.target_unit_instance_id}"
            ),
            roll_type="unit_move_completed_mortal_wounds.trigger",
            actor_id=effect.rolling_player_id,
        )
    )
    roll_payload = validate_json_value(roll_state.to_payload())
    base_payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": completed_phase.value,
        "active_player_id": state.active_player_id,
        "trigger_event_id": effect.trigger_event_id,
        "movement_action": movement_action,
        "hook_id": effect.hook_id,
        "effect_key": _effect_key(effect),
        "source_rule_id": effect.source_rule_id,
        "target_unit_instance_id": effect.target_unit_instance_id,
        "target_player_id": effect.target_player_id,
        "rolling_player_id": effect.rolling_player_id,
        "roll_threshold": effect.roll_threshold,
        "maximum_total_mortal_wounds": effect.maximum_total_mortal_wounds,
        "mortal_wound_cap_group_id": effect.mortal_wound_cap_group_id,
        "trigger_roll": roll_payload,
        "replay_payload": effect.replay_payload,
    }
    decisions.event_log.append(
        UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT,
        base_payload,
    )
    if roll_state.current_total < effect.roll_threshold:
        decisions.event_log.append(
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_IGNORED_EVENT,
            {
                **base_payload,
                "ignored_reason": "trigger_roll_failed",
            },
        )
        return None
    previous_mortal_wounds = _mortal_wounds_for_cap_group(
        decisions=decisions,
        cap_group_id=effect.mortal_wound_cap_group_id,
    )
    if (
        effect.maximum_total_mortal_wounds is not None
        and previous_mortal_wounds >= effect.maximum_total_mortal_wounds
    ):
        decisions.event_log.append(
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_IGNORED_EVENT,
            {**base_payload, "ignored_reason": "mortal_wound_cap_reached"},
        )
        return None
    damage_roll_payload: JsonValue = None
    mortal_wounds_expression = effect.mortal_wounds_expression
    if isinstance(mortal_wounds_expression, MoveCompletedDamageTiers):
        mortal_wounds_expression = mortal_wounds_expression.expression_for_success(
            roll_state.current_total
        )
    if isinstance(mortal_wounds_expression, int):
        mortal_wounds = mortal_wounds_expression
    else:
        damage_roll = manager.roll(
            DiceRollSpec(
                expression=mortal_wounds_expression,
                reason=(
                    "Unit move completed mortal wounds "
                    f"{effect.source_rule_id} for {effect.target_unit_instance_id}"
                ),
                roll_type="unit_move_completed_mortal_wounds.damage",
                actor_id=effect.rolling_player_id,
            )
        )
        mortal_wounds = damage_roll.current_total
        damage_roll_payload = validate_json_value(damage_roll.to_payload())
    if effect.maximum_total_mortal_wounds is not None:
        mortal_wounds = min(
            mortal_wounds,
            effect.maximum_total_mortal_wounds - previous_mortal_wounds,
        )
    source_context: dict[str, JsonValue] = {
        **base_payload,
        "source_kind": UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_SOURCE_KIND,
        "damage_roll": damage_roll_payload,
        "mortal_wounds": mortal_wounds,
        "maximum_total_mortal_wounds": effect.maximum_total_mortal_wounds,
        "mortal_wound_cap_group_id": effect.mortal_wound_cap_group_id,
    }
    progress = MortalWoundApplicationProgress.start(
        application_id=(
            f"unit-move-completed-mortal-wounds:{effect.trigger_event_id}:"
            f"{effect.hook_id}:{effect.target_unit_instance_id}:"
            f"{_effect_digest(effect)}"
        ),
        source_rule_id=effect.source_rule_id,
        source_context=source_context,
        target_unit_instance_id=effect.target_unit_instance_id,
        defender_player_id=effect.target_player_id,
        mortal_wounds=mortal_wounds,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=effect.rolling_player_id,
            source_rules_unit_instance_id=effect.source_rules_unit_instance_id,
            source_model_instance_id=effect.source_model_instance_id,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=completed_phase,
            source_step="unit_move_completed_mortal_wounds",
        ),
    )
    routed = continue_rule_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=manager,
    )
    if routed.request is not None:
        status = _pending_move_mortal_wounds(
            state=state, decisions=decisions, request=routed.request, source_context=source_context
        )
        decisions.event_log.append(
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT,
            {**source_context, "request_id": routed.request.request_id},
        )
        return status
    if routed.application is None:
        raise GameLifecycleError("Unit move completed mortal wounds did not resolve.")
    return _complete_move_mortal_wounds(
        MortalWoundApplicationCompletionContext(
            state=state,
            decisions=decisions,
            progress=routed.progress,
            application=routed.application,
        )
    )


def resolve_battle_shock_effect(
    *,
    state: GameState,
    decisions: DecisionController,
    battle_shock_hooks: BattleShockHookRegistry,
    runtime_modifier_registry: RuntimeModifierRegistry,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    effect: UnitMoveCompletedBattleShockEffect,
    completed_phase: BattlePhase,
    movement_action: str,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.battle_shock import (
        BattleShockTestRequest,
        battle_shock_leadership_target_for_rules_unit,
    )
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockDiceExpressionContext
    from warhammer40k_core.engine.battle_shock_resolution import (
        BattleShockPassedStatePolicy,
    )

    target_rules_unit = rules_unit_view_by_id(
        state=state, unit_instance_id=effect.target_unit_instance_id
    )
    if (
        target_rules_unit.unit_instance_id != effect.target_unit_instance_id
        or target_rules_unit.owner_player_id != effect.target_player_id
    ):
        raise GameLifecycleError("Unit move completed Battle-shock target player drift.")
    current_model_ids = tuple(
        sorted(
            model.model_id
            for model in placed_alive_geometry_models_for_rules_unit(
                state=state,
                unit_instance_id=target_rules_unit.unit_instance_id,
            )
        )
    )
    if not current_model_ids:
        raise GameLifecycleError("Unit move completed Battle-shock target is not placed.")
    ability_index = _ability_index_for_player(
        ability_indexes_by_player_id,
        player_id=effect.target_player_id,
    )
    phase_start_battle_shocked_unit_ids = tuple(state.battle_shocked_unit_ids)
    below_half_context = BelowHalfStrengthContext.from_rules_unit(
        rules_unit=target_rules_unit,
        starting_strength=state.starting_strength_record_for_unit(
            target_rules_unit.unit_instance_id
        ),
        current_model_ids=current_model_ids,
    )
    dice_expression = battle_shock_hooks.dice_expression_for(
        BattleShockDiceExpressionContext(
            state=state,
            player_id=effect.target_player_id,
            unit_instance_id=effect.target_unit_instance_id,
            reason=effect.reason,
            active_player_id=_active_player_id(state),
            phase=completed_phase,
            default_expression=DiceExpression(quantity=2, sides=6),
            phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
        )
    )
    from warhammer40k_core.core.attributes import Characteristic
    from warhammer40k_core.engine.random_profile_evaluation import (
        evaluate_unit_profile_characteristics,
    )

    random_profile_scope = unit_move_completed_battle_shock_request_id(
        battle_round=state.battle_round,
        effect=effect,
    )
    evaluate_unit_profile_characteristics(
        state=state,
        decisions=decisions,
        unit_instance_id=effect.target_unit_instance_id,
        scope_id=random_profile_scope,
        characteristics=(Characteristic.LEADERSHIP,),
        model_instance_ids=current_model_ids,
    )
    target_rules_unit = rules_unit_view_by_id(
        state=state, unit_instance_id=effect.target_unit_instance_id
    )
    request = BattleShockTestRequest.for_unit(
        request_id=unit_move_completed_battle_shock_request_id(
            battle_round=state.battle_round,
            effect=effect,
        ),
        game_id=state.game_id,
        battle_round=state.battle_round,
        player_id=effect.target_player_id,
        unit_instance_id=effect.target_unit_instance_id,
        reason=effect.reason,
        leadership_target=battle_shock_leadership_target_for_rules_unit(
            target_rules_unit,
            current_model_ids=current_model_ids,
            ability_index=ability_index,
            state=state,
            runtime_modifier_registry=runtime_modifier_registry,
        ),
        below_half_strength_context=below_half_context,
        dice_expression=dice_expression,
    )
    base_payload = unit_move_completed_battle_shock_base_payload(
        game_id=state.game_id,
        battle_round=state.battle_round,
        active_player_id=_active_player_id(state),
        completed_phase=completed_phase,
        movement_action=movement_action,
        effect=effect,
    )
    from warhammer40k_core.engine.battle_shock_modifier_continuation import (
        resolve_battle_shock_after_modifier_choices,
    )

    resolution = resolve_battle_shock_after_modifier_choices(
        state=state,
        decisions=decisions,
        battle_shock_hooks=battle_shock_hooks,
        request=request,
        ability_index=ability_index,
        runtime_modifier_registry=runtime_modifier_registry,
        active_player_id=_active_player_id(state),
        phase=completed_phase,
        phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
        passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
        source_kind=UNIT_MOVE_COMPLETED_BATTLE_SHOCK_SOURCE_KIND,
        base_payload=base_payload,
        resolved_event_types=(
            "battle_shock_test_resolved",
            UNIT_MOVE_COMPLETED_BATTLE_SHOCK_RESOLVED_EVENT,
        ),
        pending_phase_body_status="unit_move_completed_battle_shock_reroll_pending",
    )
    if resolution.pending_status is not None:
        return resolution.pending_status
    if resolution.resolved_payload is None:
        raise GameLifecycleError("Unit move completed Battle-shock did not resolve.")
    return None


def _unprocessed_move_completion_events(
    *,
    state: GameState,
    decisions: DecisionController,
    completed_phase: BattlePhase,
    event_type: str,
    movement_actions: tuple[str, ...],
    trigger_event_id: str | None = None,
    expected_triggering_unit_instance_id: str | None = None,
    expected_triggering_player_id: str | None = None,
) -> tuple[tuple[str, dict[str, JsonValue]], ...]:
    requested_event_id = (
        None
        if trigger_event_id is None
        else _validate_identifier("trigger_event_id", trigger_event_id)
    )
    requested_unit_id = (
        None
        if expected_triggering_unit_instance_id is None
        else _validate_identifier(
            "expected_triggering_unit_instance_id",
            expected_triggering_unit_instance_id,
        )
    )
    requested_player_id = (
        None
        if expected_triggering_player_id is None
        else _validate_identifier(
            "expected_triggering_player_id",
            expected_triggering_player_id,
        )
    )
    events: list[tuple[str, dict[str, JsonValue]]] = []
    records = decisions.event_log.records
    for index, record in enumerate(records):
        if requested_event_id is not None and record.event_id != requested_event_id:
            continue
        if record.event_type != event_type:
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            continue
        if payload.get("game_id") != state.game_id:
            continue
        if payload.get("battle_round") != state.battle_round:
            continue
        if payload.get("phase") != completed_phase.value:
            continue
        if record.event_type == "charge_move_completed":
            from warhammer40k_core.engine.interrupted_charge import charge_interruption_at_event

            source = charge_interruption_at_event(event_records=records, event_index=index)
            if source is not None and source.host_phase is not completed_phase:
                # The canonical Charge action event may be hosted by Movement.
                continue
        if requested_unit_id is not None and payload.get("unit_instance_id") != requested_unit_id:
            continue
        if requested_player_id is not None and (
            _triggering_player_id_from_move_completion_payload(
                payload,
                event_type=event_type,
            )
            != requested_player_id
        ):
            continue
        if _movement_action_from_payload(payload, event_type=event_type) not in movement_actions:
            continue
        events.append((record.event_id, payload))
    if requested_event_id is not None and not events:
        raise GameLifecycleError(
            "Move-completed hook trigger occurrence is missing or has drifted context."
        )
    return tuple(events)


def _triggering_player_id_from_move_completion_payload(
    payload: dict[str, JsonValue],
    *,
    event_type: str,
) -> str:
    if event_type == "reinforcement_unit_arrived":
        return _payload_string(payload, "player_id")
    if event_type != "unit_disembarked":
        return _payload_string(payload, "active_player_id")
    disembarked_state = disembarked_unit_state_from_event_payload(payload)
    if payload.get("active_player_id") != disembarked_state.turn_player_id:
        raise GameLifecycleError("unit_disembarked move-completed turn player drift.")
    if (
        payload.get("battle_round") != disembarked_state.battle_round
        or payload.get("unit_instance_id") != disembarked_state.unit_instance_id
    ):
        raise GameLifecycleError("unit_disembarked move-completed state context drift.")
    return disembarked_state.player_id


def processed_effect_keys(decisions: DecisionController) -> set[str]:
    processed: set[str] = set()
    for record in decisions.event_log.records:
        if record.event_type not in {
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT,
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT,
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_IGNORED_EVENT,
        }:
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            continue
        effect_key = payload.get("effect_key")
        if type(effect_key) is str:
            processed.add(effect_key)
    return processed


def _mortal_wounds_for_cap_group(
    *,
    decisions: DecisionController,
    cap_group_id: str | None,
) -> int:
    if cap_group_id is None:
        return 0
    requested_group_id = _validate_identifier("mortal_wound_cap_group_id", cap_group_id)
    mortal_wounds_by_effect_key: dict[str, int] = {}
    for record in decisions.event_log.records:
        if record.event_type not in {
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT,
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT,
        }:
            continue
        payload = record.payload
        if not isinstance(payload, dict) or payload.get("mortal_wound_cap_group_id") != (
            requested_group_id
        ):
            continue
        effect_key = payload.get("effect_key")
        mortal_wounds = payload.get("mortal_wounds")
        if type(effect_key) is not str or type(mortal_wounds) is not int or mortal_wounds < 0:
            raise GameLifecycleError("Move-completed mortal wound cap payload is malformed.")
        mortal_wounds_by_effect_key[effect_key] = mortal_wounds
    return sum(mortal_wounds_by_effect_key.values())


def processed_battle_shock_effect_keys(decisions: DecisionController) -> set[str]:
    processed: set[str] = set()
    for record in decisions.event_log.records:
        if record.event_type != UNIT_MOVE_COMPLETED_BATTLE_SHOCK_RESOLVED_EVENT:
            continue
        payload = record.payload
        if not isinstance(payload, dict):
            continue
        effect_key = payload.get("effect_key")
        if type(effect_key) is str:
            processed.add(effect_key)
    return processed


def _effect_key(effect: UnitMoveCompletedMortalWoundEffect) -> str:
    payload = {
        "trigger_event_id": effect.trigger_event_id,
        "hook_id": effect.hook_id,
        "source_id": effect.source_id,
        "source_rule_id": effect.source_rule_id,
        "target_unit_instance_id": effect.target_unit_instance_id,
        "target_player_id": effect.target_player_id,
        "rolling_player_id": effect.rolling_player_id,
        "replay_payload": effect.replay_payload,
    }
    return canonical_json(payload)


def unit_move_completed_battle_shock_effect_key(
    effect: UnitMoveCompletedBattleShockEffect,
) -> str:
    if type(effect) is not UnitMoveCompletedBattleShockEffect:
        raise GameLifecycleError("Unit move completed Battle-shock effect key requires an effect.")
    payload = {
        "trigger_event_id": effect.trigger_event_id,
        "hook_id": effect.hook_id,
        "source_id": effect.source_id,
        "source_rule_id": effect.source_rule_id,
        "source_player_id": effect.source_player_id,
        "target_unit_instance_id": effect.target_unit_instance_id,
        "target_player_id": effect.target_player_id,
        "reason": effect.reason.value,
        "replay_payload": effect.replay_payload,
    }
    return canonical_json(payload)


def unit_move_completed_battle_shock_base_payload(
    *,
    game_id: str,
    battle_round: int,
    active_player_id: str,
    completed_phase: BattlePhase,
    movement_action: str,
    effect: UnitMoveCompletedBattleShockEffect,
) -> dict[str, JsonValue]:
    """Build the one canonical source payload retained for this effect family."""

    requested_game_id = _validate_identifier("game_id", game_id)
    if type(battle_round) is not int or battle_round <= 0:
        raise GameLifecycleError(
            "Unit move completed Battle-shock source battle_round must be positive."
        )
    player_id = _validate_identifier("active_player_id", active_player_id)
    phase = _battle_phase_from_token(completed_phase)
    action = _validate_identifier("movement_action", movement_action)
    if type(effect) is not UnitMoveCompletedBattleShockEffect:
        raise GameLifecycleError(
            "Unit move completed Battle-shock source payload requires an effect."
        )
    payload: dict[str, JsonValue] = {
        "game_id": requested_game_id,
        "battle_round": battle_round,
        "active_player_id": player_id,
        "phase": phase.value,
        "trigger_event_id": effect.trigger_event_id,
        "movement_action": action,
        "hook_id": effect.hook_id,
        "effect_key": unit_move_completed_battle_shock_effect_key(effect),
        "source_kind": UNIT_MOVE_COMPLETED_BATTLE_SHOCK_SOURCE_KIND,
        "source_rule_id": effect.source_rule_id,
        "target_unit_instance_id": effect.target_unit_instance_id,
        "target_player_id": effect.target_player_id,
        "replay_payload": effect.replay_payload,
    }
    if frozenset(payload) != UNIT_MOVE_COMPLETED_BATTLE_SHOCK_BASE_PAYLOAD_KEYS:
        raise GameLifecycleError("Unit move completed Battle-shock source schema drifted.")
    return cast(dict[str, JsonValue], validate_json_value(payload))


def _effect_digest(effect: UnitMoveCompletedMortalWoundEffect) -> str:
    return hashlib.sha256(_effect_key(effect).encode("utf-8")).hexdigest()[:16]


def _battle_shock_effect_digest(effect: UnitMoveCompletedBattleShockEffect) -> str:
    return hashlib.sha256(
        unit_move_completed_battle_shock_effect_key(effect).encode("utf-8")
    ).hexdigest()[:16]


def unit_move_completed_battle_shock_request_id(
    *,
    battle_round: int,
    effect: UnitMoveCompletedBattleShockEffect,
) -> str:
    if type(battle_round) is not int or battle_round <= 0:
        raise GameLifecycleError(
            "Unit move completed Battle-shock request battle_round must be positive."
        )
    if type(effect) is not UnitMoveCompletedBattleShockEffect:
        raise GameLifecycleError(
            "Unit move completed Battle-shock request identity requires an effect."
        )
    return (
        f"unit-move-completed-battle-shock:{battle_round:02d}:"
        f"{effect.trigger_event_id}:{effect.hook_id}:{effect.target_unit_instance_id}:"
        f"{_battle_shock_effect_digest(effect)}"
    )


def _movement_action_from_payload(
    payload: dict[str, JsonValue],
    *,
    event_type: str,
) -> str:
    requested_event_type = _validate_identifier("event_type", event_type)
    movement_action = payload.get("movement_phase_action")
    payload_action = (
        None
        if movement_action is None
        else _validate_identifier("movement_phase_action", movement_action)
    )
    setup_action = _SETUP_COMPLETION_ACTION_BY_EVENT_TYPE.get(requested_event_type)
    if setup_action is not None:
        if payload_action is not None and payload_action != setup_action:
            raise GameLifecycleError("Setup completion event movement action drifted.")
        return setup_action
    if payload_action is not None:
        return payload_action
    phase = payload.get("phase")
    if phase == BattlePhase.CHARGE.value:
        return "charge_move"
    raise GameLifecycleError("Move completion event missing movement action.")


def _payload_string(payload: dict[str, JsonValue], key: str) -> str:
    value = payload.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Move completion event missing string {key}.")
    return _validate_identifier(key, value)


def _source_context_event_payload(source_context: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return {
        "game_id": source_context["game_id"],
        "battle_round": source_context["battle_round"],
        "phase": source_context["phase"],
        "active_player_id": source_context["active_player_id"],
        "trigger_event_id": source_context["trigger_event_id"],
        "movement_action": source_context["movement_action"],
        "hook_id": source_context["hook_id"],
        "effect_key": source_context["effect_key"],
        "source_rule_id": source_context["source_rule_id"],
        "target_unit_instance_id": source_context["target_unit_instance_id"],
        "target_player_id": source_context["target_player_id"],
        "rolling_player_id": source_context["rolling_player_id"],
        "roll_threshold": source_context["roll_threshold"],
        "trigger_roll": source_context["trigger_roll"],
        "damage_roll": source_context["damage_roll"],
        "mortal_wounds": source_context["mortal_wounds"],
        "maximum_total_mortal_wounds": source_context.get("maximum_total_mortal_wounds"),
        "mortal_wound_cap_group_id": source_context.get("mortal_wound_cap_group_id"),
        "replay_payload": source_context["replay_payload"],
    }


def _active_player_id(state: GameState) -> str:
    if state.active_player_id is None:
        raise GameLifecycleError("Unit move completed Battle-shock requires active player.")
    return _validate_identifier("active_player_id", state.active_player_id)


def _ability_index_for_player(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    *,
    player_id: str,
) -> AbilityCatalogIndex:
    requested_player_id = _validate_identifier("player_id", player_id)
    ability_index = ability_indexes_by_player_id.get(requested_player_id)
    if ability_index is None:
        raise GameLifecycleError("Unit move completed Battle-shock missing target ability index.")
    return ability_index


def _validate_ability_index_mapping(
    value: object,
) -> Mapping[str, AbilityCatalogIndex]:
    if not isinstance(value, Mapping):
        raise GameLifecycleError("Unit move completed ability indexes must be a mapping.")
    indexes: dict[str, AbilityCatalogIndex] = {}
    for raw_player_id, raw_index in cast(Mapping[object, object], value).items():
        player_id = _validate_identifier("ability_indexes_by_player_id key", raw_player_id)
        if player_id in indexes:
            raise GameLifecycleError("Unit move completed ability indexes duplicate player.")
        if type(raw_index) is not AbilityCatalogIndex:
            raise GameLifecycleError(
                "Unit move completed ability indexes must contain AbilityCatalogIndex values."
            )
        indexes[player_id] = raw_index
    return MappingProxyType(indexes)


def _validate_hook_bindings(
    value: object,
) -> tuple[UnitMoveCompletedMortalWoundHookBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.UNIT_MOVE_COMPLETED_MORTAL_WOUND,
        binding_type=UnitMoveCompletedMortalWoundHookBinding,
        registry_name="Unit move completed hook",
        invalid_binding_message="Unit move completed hook registry requires hook bindings.",
        duplicate_hook_id_message="Unit move completed hook IDs must be unique.",
    )


def _validate_battle_shock_hook_bindings(
    value: object,
) -> tuple[UnitMoveCompletedBattleShockHookBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.UNIT_MOVE_COMPLETED_BATTLE_SHOCK,
        binding_type=UnitMoveCompletedBattleShockHookBinding,
        registry_name="Unit move completed Battle-shock hook",
        invalid_binding_message=(
            "Unit move completed Battle-shock hook registry requires hook bindings."
        ),
        duplicate_hook_id_message="Unit move completed Battle-shock hook IDs must be unique.",
    )


def _battle_phase_from_token(token: object) -> BattlePhase:
    if type(token) is BattlePhase:
        return token
    if type(token) is not str:
        raise GameLifecycleError("Battle phase token must be a string.")
    try:
        return BattlePhase(token)
    except ValueError as exc:
        raise GameLifecycleError(f"Unsupported battle phase token: {token}.") from exc


def _validate_json_object(field_name: str, value: object) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise GameLifecycleError(f"{field_name} must be an object.")
    raw_object = cast(dict[str, object], value)
    return cast(dict[str, JsonValue], validate_json_value(raw_object))


def _validate_d6_threshold(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise GameLifecycleError(f"{field_name} must be an int.")
    if value < 2 or value > 6:
        raise GameLifecycleError(f"{field_name} must be between 2 and 6.")
    return value


def _validate_identifier_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    return tuple(
        sorted(
            _validate_identifier(f"{field_name} entry", value)
            for value in cast(tuple[object, ...], values)
        )
    )


_validate_identifier = IdentifierValidator(GameLifecycleError)
